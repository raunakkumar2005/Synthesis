"""Downloading untrusted URLs, and the Wikipedia last resort."""
from __future__ import annotations

import logging
import time
from urllib.parse import quote, urlparse

from ..models import Passage, Record
from ..net import public_session, search_session
from .extract import html_to_text, is_pdf, pdf_passages
from .passages import split_passages

logger = logging.getLogger(__name__)
MAX_BYTES = 25_000_000
MAX_HTML_CHARS = 200_000
MIN_TEXT = 80
DEADLINE_SECONDS = 25


def download(url: str) -> tuple[bytes, str, str | None]:
    """Return (body, content type, charset) from an untrusted URL, with size and time limits."""
    started = time.monotonic()
    with public_session.get(url, timeout=10, stream=True) as response:
        response.raise_for_status()
        body = bytearray()
        for chunk in response.iter_content(65_536):
            body.extend(chunk)
            if len(body) > MAX_BYTES:
                raise ValueError("the file is too large")
            if time.monotonic() - started > DEADLINE_SECONDS:
                raise TimeoutError("the download took too long")
        content_type = response.headers.get("content-type", "").lower()
        return bytes(body), content_type, response.encoding if "charset" in content_type else None


def fetch_pdf(url: str) -> list[Passage]:
    """Passages of a PDF, or none if the URL is a login or bot-check page."""
    body, _, _ = download(url)
    return pdf_passages(body) if is_pdf(body) else []


def fetch_url(url: str) -> Record | None:
    """Fetch a user-supplied web page or PDF, or None if it cannot be used."""
    try:
        parsed = urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            return None
        body, content_type, charset = download(url)
        record = Record(title=parsed.hostname, url=url, source_type="submitted_url", access="full_text")
        if is_pdf(body):
            record.title = parsed.path.rsplit("/", 1)[-1] or parsed.hostname
            record.pdf_url = url
            record.passages = pdf_passages(body)
            return record
        if "text" not in content_type and "json" not in content_type and "html" not in content_type:
            return None
        try:
            raw = body.decode(charset or "utf-8", errors="replace")
        except LookupError:  # the server declared an unknown charset
            raw = body.decode("utf-8", errors="replace")
        text = html_to_text(raw)[:MAX_HTML_CHARS]
        if len(text) < MIN_TEXT:
            return None
        record.passages = split_passages(text)
        return record
    except Exception as exc:
        logger.warning("URL fetch skipped for %s: %s", url, exc)
        return None


def fetch_wikipedia(query: str) -> Record | None:
    """One search snippet, used only when nothing else can supply evidence."""
    try:
        response = search_session.get(
            "https://en.wikipedia.org/w/api.php",
            params={"action": "query", "list": "search", "srsearch": query, "srlimit": 1, "format": "json"},
            timeout=5,
        )
        response.raise_for_status()
        hits = response.json().get("query", {}).get("search", [])
        snippet = html_to_text(hits[0].get("snippet", "")) if hits else ""
        if not snippet:
            return None
        title = hits[0]["title"]
        return Record(
            title=f"Wikipedia: {title}", url=f"https://en.wikipedia.org/wiki/{quote(title.replace(' ', '_'))}",
            source_type="wikipedia", access="extract", passages=[Passage(snippet)],
        )
    except Exception as exc:
        logger.warning("Wikipedia lookup skipped: %s", exc)
        return None
