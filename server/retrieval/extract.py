"""Turning PDFs, article XML and HTML into passages."""
from __future__ import annotations

import html
import io
import re
import threading
import zipfile

import pypdfium2 as pdfium
from defusedxml import ElementTree

from ..models import Passage
from .passages import split_passages

MAX_PAGES = 400
MAX_CHARS = 2_000_000
MAX_DOCX_XML = 60_000_000  # unpacked; a small file can expand enormously
REFERENCES_RE = re.compile(r"^\W*(?:\d+\.?\s*)?(references|bibliography|works cited|literature cited)\W*$", re.I)
_pdfium_lock = threading.Lock()  # PDFium is not thread-safe


class UnreadableDocumentError(ValueError):
    """The message is written for the person who supplied the document."""


def is_pdf(data: bytes) -> bool:
    return b"%PDF-" in data[:1024]


def html_to_text(raw: str) -> str:
    text = re.sub(r"<script[^>]*>.*?</script>|<style[^>]*>.*?</style>|<!--.*?-->", " ", raw, flags=re.I | re.S)
    text = re.sub(r"</?(?:i|b|em|strong|sub|sup|span|a)\b[^>]*>", "", text, flags=re.I)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    return re.sub(r"\s+", " ", text).strip()


def _clean_pdf_text(text: str) -> str:
    text = text.replace("\r\n", "\n").replace("\x00", "")
    return re.sub(r"(?:\ufffe|\u00ad)\n?|(?<=[a-z])-\n(?=[a-z])", "", text)


def pdf_pages(data: bytes) -> list[str]:
    """The text of each page, in order."""
    try:
        with _pdfium_lock:
            document = pdfium.PdfDocument(data)
            try:
                if len(document) > MAX_PAGES:
                    raise UnreadableDocumentError(f"This PDF has more than {MAX_PAGES} pages.")
                pages = [_clean_pdf_text(document[index].get_textpage().get_text_bounded()) for index in range(len(document))]
            finally:
                document.close()
    except pdfium.PdfiumError as exc:
        raise UnreadableDocumentError("This PDF is damaged or password-protected.") from exc
    if sum(len(page.strip()) for page in pages) < 100:
        raise UnreadableDocumentError("No text was found in this PDF. It may be a scan, which isn't supported yet.")
    return pages


def pdf_passages(data: bytes) -> list[Passage]:
    pages = pdf_pages(data)
    passages: list[Passage] = []
    total = 0
    for number, page in enumerate(pages, start=1):
        lines = page.split("\n")
        # Reference lists match queries well but are not evidence. Ignore an
        # early heading, which is more likely to be a table of contents.
        end = next((i for i, line in enumerate(lines) if number > len(pages) / 2 and REFERENCES_RE.match(line)), None)
        text = "\n".join(lines[:end])
        total += len(text)
        if total > MAX_CHARS:
            break
        passages.extend(split_passages(text, page=number))
        if end is not None:
            break
    return passages


def article_xml_passages(data: bytes) -> list[Passage]:
    """Body text of a JATS article, labelled with its top-level section titles."""
    body = ElementTree.fromstring(data).find(".//body")
    if body is None:
        return []
    passages: list[Passage] = []
    for block in body:
        title = block.find("title") if block.tag == "sec" else None
        heading = re.sub(r"\s+", " ", "".join(title.itertext())).strip() if title is not None else None
        parts = ["".join(p.itertext()) for p in block.iter("p")]
        passages.extend(split_passages(" ".join(parts), section=heading or None))
    return passages


WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
# Text boxes repeat their contents, and a fallback repeats the drawing it stands in for.
_DOCX_SKIP = ("}txbxContent", "}Fallback")
_SUPERSCRIPT_CITATION = re.compile(r"\s*\d{1,3}(?:\s*[,;\u2013\u2014-]\s*\d{1,3})*\s*")


def is_docx(data: bytes) -> bool:
    return data[:4] == b"PK\x03\x04" and b"word/" in data


def docx_paragraphs(data: bytes) -> list[tuple[str, bool]]:
    """(text, is heading) for each paragraph. Raised citation numbers become [1]."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as package:
            if package.getinfo("word/document.xml").file_size > MAX_DOCX_XML:
                raise UnreadableDocumentError("This Word document is too large to read.")
            with package.open("word/document.xml") as part:
                xml = part.read(MAX_DOCX_XML + 1)  # the declared size can be false
        if len(xml) > MAX_DOCX_XML:
            raise UnreadableDocumentError("This Word document is too large to read.")
        root = ElementTree.fromstring(xml)
    except UnreadableDocumentError:
        raise
    except Exception as exc:
        raise UnreadableDocumentError("This Word document is damaged or password-protected.") from exc
    paragraphs = []
    for paragraph in root.iter(f"{WORD}p"):
        style = paragraph.find(f"{WORD}pPr/{WORD}pStyle")
        name = (style.get(f"{WORD}val") or "") if style is not None else ""
        text = re.sub(r"[ \t\xa0]+", " ", _docx_text(paragraph)).strip()
        if text:
            paragraphs.append((text, bool(re.match(r"heading|title", name, re.I))))
    return paragraphs


def _docx_text(paragraph) -> str:  # type: ignore[no-untyped-def]
    pieces: list[str] = []

    def visit(node) -> None:  # type: ignore[no-untyped-def]
        for child in node:
            if child.tag.endswith(_DOCX_SKIP):
                continue
            if child.tag == f"{WORD}r":
                align = child.find(f"{WORD}rPr/{WORD}vertAlign")
                start = len(pieces)
                visit(child)
                raised = align is not None and align.get(f"{WORD}val") == "superscript"
                text = "".join(pieces[start:])
                # A number raised after a short word is a power, as in cm2.
                before = "".join(pieces[max(0, start - 4):start])
                if raised and _SUPERSCRIPT_CITATION.fullmatch(text) and re.search(r"(?:[^\W\d_]{4}|[.,;:)\]\"\u201d\u2019])\s*$", before):
                    pieces[start:] = [f"[{text.strip()}]"]
            elif child.tag == f"{WORD}t":
                pieces.append(child.text or "")
            elif child.tag in (f"{WORD}tab", f"{WORD}br", f"{WORD}cr"):
                pieces.append(" ")
            elif child.tag == f"{WORD}noBreakHyphen":
                pieces.append("-")
            else:
                visit(child)

    visit(paragraph)
    return re.sub(r"\]\[(?=[,;\u2013-])|(?<=[,;\u2013-])\]\[", "", "".join(pieces))


def docx_passages(data: bytes) -> list[Passage]:
    """Body text of a Word document, labelled with the heading it is under."""
    sections: list[tuple[str | None, list[str]]] = [(None, [])]
    for text, heading in docx_paragraphs(data):
        if REFERENCES_RE.match(text):
            break
        if heading:
            sections.append((text[:200], []))
        else:
            sections[-1][1].append(text)
    passages = [passage for title, parts in sections for passage in split_passages(" ".join(parts), section=title)]
    if sum(len(passage.text) for passage in passages) > MAX_CHARS:
        raise UnreadableDocumentError("This Word document is too long to read.")
    return passages
