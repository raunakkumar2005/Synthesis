"""Builds the candidate evidence pool for a research question."""
from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass, field

from ..models import Passage, Record, ResearchRequest
from .fetch import fetch_url, fetch_wikipedia
from .passages import split_passages
from .scholar import ScholarSearch
from .web_search import WebSearch


@dataclass
class Pool:
    records: list[Record]
    providers: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    unreadable_urls: list[str] = field(default_factory=list)


def _title_key(title: str) -> str | None:
    key = re.sub(r"[\W_]+", "", title.casefold())
    return key if len(key) >= 25 else None  # short titles such as "Editorial" are not unique


def _merge(first: Record, second: Record) -> Record:
    """Combine two copies of a paper, preferring a published version over its preprint."""
    if first.preprint and not second.preprint:
        first, second = second, first
    for name in ("authors", "year", "venue", "doi", "pmcid"):
        if not getattr(first, name):
            setattr(first, name, getattr(second, name))
    first.cited_by = max((n for n in (first.cited_by, second.cited_by) if n is not None), default=None)
    first.retracted = first.retracted or second.retracted
    first.pdf_candidates = list(dict.fromkeys(first.pdf_candidates + second.pdf_candidates))
    first.rank = min(first.rank, second.rank)
    return first


def identities(record: Record) -> list[str]:
    """Values that two copies of the same paper share at least one of."""
    return [key for key in (record.doi, record.url, _title_key(record.title)) if key]


def deduplicate(records: list[Record]) -> list[Record]:
    """Merge records that share a DOI, a link or a distinctive title."""
    merged: list[Record] = []
    index: dict[str, int] = {}
    for record in records:
        keys = identities(record)
        found = next((index[key] for key in keys if key in index), None)
        if found is None:
            found = len(merged)
            merged.append(record)
        else:
            merged[found] = _merge(merged[found], record)
        for key in keys:
            index.setdefault(key, found)
    return merged


async def gather_records(
    request: ResearchRequest, queries: list[str], uploads: list[Record],
    scholar: ScholarSearch, web_search: WebSearch, wikipedia_enabled: bool,
) -> Pool:
    """Collect the user's own material, scholarly papers and, if asked for, web pages."""
    submitted = [*uploads, *(
        Record(
            title=f"Pasted text {index}", url="local://document", source_type="submitted_document",
            access="full_text", passages=split_passages(text),
        )
        for index, text in enumerate(request.documents, start=1) if text.strip()
    )]
    urls = list(dict.fromkeys(request.urls))
    web_queries = queries[:3] if request.include_web and web_search.providers else []
    fetched, (papers, providers, failed), pages = await asyncio.gather(
        asyncio.gather(*(asyncio.to_thread(fetch_url, url) for url in urls)),
        scholar.search(queries),
        asyncio.gather(*(asyncio.to_thread(web_search.search, query) for query in web_queries)),
    )
    found = list(papers)
    for provider, results in pages:
        if provider and provider not in providers:
            providers.append(provider)
        found.extend(
            Record(
                title=result["title"], url=result["url"], source_type="web_search", access="extract",
                passages=[Passage(result["text"])], rank=rank,
            )
            for rank, result in enumerate(results)
        )
    if web_queries and not any(provider for provider, _ in pages):
        failed.append("web search")

    submitted.extend(record for record in fetched if record)
    pool = Pool(
        [*submitted, *deduplicate(found)], providers, failed, [url for url, record in zip(urls, fetched) if record is None]
    )
    if not pool.records and request.include_web and wikipedia_enabled:
        if record := await asyncio.to_thread(fetch_wikipedia, request.query):
            pool.records.append(record)
            pool.providers.append("Wikipedia")
    return pool
