"""Reading a draft: its running text, where each part is, and its reference list."""
from __future__ import annotations

import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass, field
from statistics import median

from ..retrieval.extract import (
    MAX_CHARS, REFERENCES_RE, UnreadableDocumentError, docx_paragraphs, is_docx, is_pdf, pdf_pages,
)

AFTER_REFERENCES = re.compile(r"^\W*(?:appendix|appendices|annex|acknowledge?ments?|supplementary)\b", re.I)
NUMBERED = re.compile(r"^\s*(?:\[(\d{1,3})\]|(\d{1,3})[.)])\s+")
YEAR = re.compile(r"\b(?:1[89]|20)\d{2}[a-z]?\b|\bn\.d\.|\bin press\b", re.I)
# "Smith, J." or "Smith J," or "World Health Organization." at the start of a line.
STARTS_ENTRY = re.compile(r"^(?:[^\W\d_a-z][\w'’-]+|(?:van|von|de|der|den|del|di|da|la|le|el|al)\s)[\w'’ -]{0,40}(?:,|\s[A-Z]{1,3}[,.]|\.)")


@dataclass
class Draft:
    text: str
    entries: list[str]  # the reference list, one string each
    marks: list[tuple[int, str]] = field(default_factory=list)  # (offset, name of the page or heading starting there)

    def place(self, offset: int) -> str:
        index = bisect_right(self.marks, offset, key=lambda mark: mark[0]) - 1
        return self.marks[index][1] if index >= 0 else ""


def read_draft(data: bytes) -> Draft:
    """Raises UnreadableDocumentError with a message for the user."""
    if is_pdf(data):
        draft = _from_pages(pdf_pages(data))
    elif is_docx(data):
        draft = _from_paragraphs(docx_paragraphs(data))
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = "\x00"
        if "\x00" in text:
            raise UnreadableDocumentError("Only Word (.docx), PDF and plain-text drafts can be read.")
        lines = [re.sub(r"^#+\s*", "", line).strip() for line in text.splitlines()]
        draft = _from_paragraphs([(line, raw.startswith("#")) for line, raw in zip(lines, text.splitlines()) if line])
    if len(draft.text) > MAX_CHARS:
        raise UnreadableDocumentError("This draft is too long. Check one chapter at a time.")
    if not re.search(r"\w", draft.text):
        raise UnreadableDocumentError("No text was found before the reference list.")
    return draft


def _reference_heading(lines: list[str]) -> int | None:
    """The last references heading, because a table of contents can contain an earlier one."""
    return next((i for i in range(len(lines) - 1, -1, -1) if REFERENCES_RE.match(lines[i])), None)


def _from_paragraphs(paragraphs: list[tuple[str, bool]]) -> Draft:
    texts = [text for text, _ in paragraphs]
    heading = _reference_heading(texts)
    end = len(texts) if heading is None else heading
    pieces, marks, offset = [], [], 0
    for text, is_heading in paragraphs[:end]:
        if is_heading:
            marks.append((offset, text[:120]))
        pieces.append(text)
        offset += len(text) + 2
    after = texts[end + 1:]
    stop = next((i for i, text in enumerate(after) if AFTER_REFERENCES.match(text)), len(after))
    return Draft("\n\n".join(pieces), _entries(after[:stop]), marks)


def _from_pages(pages: list[str]) -> Draft:
    split = [[line.strip() for line in page.split("\n") if line.strip()] for page in pages]
    # Running heads and page numbers would otherwise land in the middle of sentences.
    edge = Counter(key for lines in split for key in {_edge_key(line) for line in lines[:2] + lines[-2:]})
    repeated = {key for key, count in edge.items() if count >= max(3, len(pages) * .3)}
    tagged = []
    for number, lines in enumerate(split, start=1):
        for index, line in enumerate(lines):
            at_edge = index < 2 or index >= len(lines) - 2
            if at_edge and (_edge_key(line) in repeated or re.fullmatch(r"\W*(?:page\s*)?(?:\d{1,4}|[ivxl]+)\W*", line, re.I)):
                continue
            tagged.append((number, line))
    lines = [line for _, line in tagged]
    heading = _reference_heading(lines)
    end = len(lines) if heading is None else heading
    typical = median(map(len, lines[:end])) if end else 0
    text, marks, page = "", [], 0
    for index, (number, line) in enumerate(tagged[:end]):
        if number != page:
            marks.append((len(text), f"Page {number}"))
            page = number
        following = lines[index + 1] if index + 1 < end else ""
        is_heading = len(line) < typical * .6 and line[-1] not in ".,;:?!)]-" and following[:1].isupper()
        text += line + ("\n" if is_heading else " ")
    after = lines[end + 1:]
    stop = next((i for i, line in enumerate(after) if AFTER_REFERENCES.match(line)), len(after))
    return Draft(text, _entries(after[:stop]), marks)


def _edge_key(line: str) -> str:
    return re.sub(r"[\d\W]+", "", line).lower() or line


def _entries(lines: list[str]) -> list[str]:
    """Join wrapped lines into one string per reference."""
    numbered = sum(bool(NUMBERED.match(line)) for line in lines) >= max(2, len(lines) * .15)
    entries: list[str] = []
    for line in lines:
        if numbered:
            new = bool(NUMBERED.match(line))
        else:
            # Until the current entry has a year, a new line is probably more of it.
            new = bool(STARTS_ENTRY.match(line)) and (not entries or bool(YEAR.search(entries[-1])))
        if new or not entries:
            entries.append(line)
        else:
            entries[-1] += (" " if not entries[-1].endswith("/") else "") + line
    return [entry for entry in entries if len(entry) > 15]
