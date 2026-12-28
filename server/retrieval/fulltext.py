"""Upgrading selected papers from their abstract to open-access full text."""
from __future__ import annotations

import logging
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial

import requests

from ..circuit import CircuitBreaker
from ..models import Passage, Record
from ..net import quick_session
from .deadline import gather_within
from .extract import article_xml_passages
from .fetch import fetch_pdf

logger = logging.getLogger(__name__)
EUROPE_PMC_XML = "https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML"
MAX_PDFS = 3
HEAD_START_SECONDS = 2.5
XML_TIMEOUT = (4, 7)  # seconds to connect, and between pieces of the reply
# The full-text service can hang for hours while the search itself works. Skip it for a while when it does.
_xml_pool = ThreadPoolExecutor(max_workers=10, thread_name_prefix="europe-pmc")
_europe_pmc = CircuitBreaker(failure_threshold=2, cooldown_seconds=600)
BUDGET_SECONDS = 15  # for all papers together; the rest are read as abstracts
MIN_CHARS = 3_000  # anything shorter is a cover page or a stub


def _pdf_urls(record: Record) -> list[str]:
    """Open copies to try, arXiv first because many publishers refuse automated downloads."""
    urls = list(record.pdf_candidates)
    if record.doi and record.doi.startswith("10.48550/arxiv."):
        urls.append("https://arxiv.org/pdf/" + record.doi.removeprefix("10.48550/arxiv."))
    urls.sort(key=lambda url: "arxiv.org/" not in url)
    return list(dict.fromkeys(urls))[:MAX_PDFS]


def _from_europe_pmc(pmcid: str) -> list[Passage]:
    if _europe_pmc.is_open:
        return []
    try:
        response = quick_session.get(EUROPE_PMC_XML.format(pmcid=pmcid), timeout=XML_TIMEOUT)
    except requests.RequestException:
        _europe_pmc.record_failure()
        raise
    if response.status_code >= 500:
        _europe_pmc.record_failure()
    else:
        _europe_pmc.record_success()
    response.raise_for_status()
    return article_xml_passages(response.content)


def _long_enough(record: Record, load: Callable[[], list[Passage]]) -> list[Passage] | None:
    try:
        passages = load()
    except Exception as exc:
        logger.info("Full text unavailable for %s: %s", record.title[:80], exc or type(exc).__name__)
        return None
    return passages if sum(len(passage.text) for passage in passages) >= MIN_CHARS else None


def find_full_text(record: Record) -> tuple[list[Passage], str | None] | None:
    """Return (passages, URL of the PDF that page numbers refer to), or None. Does not change the record."""
    xml = _xml_pool.submit(_from_europe_pmc, record.pmcid) if record.pmcid else None
    # Europe PMC's text is cleaner than a PDF's, but if it is slow the PDFs are tried meanwhile.
    if xml and (passages := _long_enough(record, partial(xml.result, HEAD_START_SECONDS))):
        return passages, None
    for url in _pdf_urls(record):
        if passages := _long_enough(record, partial(fetch_pdf, url)):
            return passages, url
    if xml and (passages := _long_enough(record, xml.result)):
        return passages, None
    return None


async def add_full_texts(records: list[Record]) -> None:
    """Upgrade papers in place. Any without readable full text keep their abstract."""
    papers = [record for record in records if record.source_type == "scholarly" and record.access != "full_text"]
    results = await gather_within(BUDGET_SECONDS, [partial(find_full_text, paper) for paper in papers])
    for paper, found in zip(papers, results):
        if found:
            passages, paper.pdf_url = found
            paper.passages = [*paper.passages, *passages]  # the abstract stays first
            paper.access = "full_text"
