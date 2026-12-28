"""Scholarly search: OpenAlex, Europe PMC, arXiv and Semantic Scholar."""
from __future__ import annotations

import html
import logging
import re
import threading
import time
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from functools import partial
from typing import Any

from defusedxml import ElementTree

from ..config import Settings
from ..models import Record
from ..net import search_session
from .deadline import gather_within
from .extract import html_to_text
from .passages import split_passages
from .text import tokens

logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 20
SEARCH_SECONDS = 25  # for all databases together
ATOM = {"a": "http://www.w3.org/2005/Atom", "x": "http://arxiv.org/schemas/atom"}


def clean_doi(value: str | None) -> str | None:
    match = re.search(r"10\.\d{4,9}/\S+", value or "")
    return match.group(0).lower().rstrip(".") if match else None


def _paper(title: str | None, abstract: str | None, url: str, *, need_abstract: bool = True, **details: Any) -> Record | None:
    # Some databases escape their markup, so unescape before removing tags.
    title, abstract = html_to_text(html.unescape(title or "")), html_to_text(html.unescape(abstract or ""))
    if not title or (need_abstract and not abstract):
        return None  # nothing to judge or to cite from
    return Record(
        title=title.rstrip("."), url=url, source_type="scholarly", access="abstract" if abstract else "none",
        passages=split_passages(abstract, section="Abstract"), **details,
    )


def _get(url: str, params: dict[str, Any], headers: dict[str, str] | None = None) -> Any:
    response = search_session.get(url, params=params, headers=headers, timeout=TIMEOUT_SECONDS)
    response.raise_for_status()
    return response


def _uninvert(index: dict[str, list[int]] | None) -> str:
    """OpenAlex publishes abstracts as {word: positions}."""
    placed = sorted((position, word) for word, positions in (index or {}).items() for position in positions)
    return " ".join(word for _, word in placed)


def _open_pdfs(work: dict[str, Any]) -> list[str]:
    places = [work.get("best_oa_location"), *(work.get("locations") or [])]
    return list(dict.fromkeys(place["pdf_url"] for place in places if place and place.get("is_oa", True) and place.get("pdf_url")))


def search_openalex(query: str, limit: int, key: str | None, since: str | None = None) -> list[Record | None]:
    # OpenAlex treats these characters as search operators.
    published = f",from_publication_date:{since}" if since else ""
    return openalex_works({"search": re.sub(r"[\"*?~|!&()]", " ", query), "filter": f"has_abstract:true{published}"}, limit, key)


def openalex_works(query: dict[str, str], limit: int, key: str | None, need_abstract: bool = True) -> list[Record | None]:
    params = {
        **query, "per-page": limit,
        "select": "doi,id,ids,title,authorships,publication_year,primary_location,best_oa_location,locations,type,"
                  "is_retracted,cited_by_count,abstract_inverted_index",
    }
    headers = {"Authorization": f"Bearer {key}"} if key else None
    papers = []
    for work in _get("https://api.openalex.org/works", params, headers).json()["results"]:
        venue = ((work.get("primary_location") or {}).get("source") or {})
        pmcid = re.search(r"(\d+)/?$", (work.get("ids") or {}).get("pmcid") or "")
        papers.append(_paper(
            work.get("title"), _uninvert(work.get("abstract_inverted_index")), work.get("doi") or work["id"], need_abstract=need_abstract,
            authors=[a["author"]["display_name"] for a in work.get("authorships") or [] if a.get("author", {}).get("display_name")],
            year=work.get("publication_year"), venue=venue.get("display_name"), doi=clean_doi(work.get("doi")),
            cited_by=work.get("cited_by_count"), retracted=bool(work.get("is_retracted")),
            preprint=work.get("type") == "preprint" or venue.get("type") == "repository",
            pdf_candidates=_open_pdfs(work), pmcid=f"PMC{pmcid.group(1)}" if pmcid else None,
        ))
    return papers


def search_europe_pmc(query: str, limit: int, key: str | None, since: str | None = None) -> list[Record | None]:
    query = re.sub(r"[\"():\[\]]", " ", query)
    # Entries without an abstract can't be used, and would otherwise take most of the places.
    published = f" AND FIRST_PDATE:[{since} TO 3000-12-31]" if since else ""
    return europe_pmc_articles(f"({query}) AND HAS_ABSTRACT:Y{published}", limit)


def europe_pmc_articles(query: str, limit: int, need_abstract: bool = True) -> list[Record | None]:
    params = {"query": query, "format": "json", "resultType": "core", "pageSize": limit}
    papers = []
    results = _get("https://www.ebi.ac.uk/europepmc/webservices/rest/search", params).json()
    for item in results["resultList"]["result"]:
        types = [kind.lower() for kind in (item.get("pubTypeList") or {}).get("pubType", [])]
        doi = clean_doi(item.get("doi"))
        names = [a.get("fullName") for a in (item.get("authorList") or {}).get("author", [])]
        year = str(item.get("pubYear") or "")
        papers.append(_paper(
            item.get("title"), item.get("abstractText"),
            f"https://doi.org/{doi}" if doi else f"https://europepmc.org/article/{item['source']}/{item['id']}",
            need_abstract=need_abstract,
            authors=[name for name in names if name], year=int(year) if year.isdigit() else None,
            venue=((item.get("journalInfo") or {}).get("journal") or {}).get("title"), doi=doi,
            cited_by=item.get("citedByCount"), retracted="retracted publication" in types,
            preprint=item.get("source") == "PPR", pmcid=item.get("pmcid"),
        ))
    return papers


def search_arxiv(query: str, limit: int, key: str | None, since: str | None = None) -> list[Record | None]:
    terms = [term for term in tokens(query) if term.isascii()][:5]
    if not terms:
        return []
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).strftime("%Y%m%d")
    submitted = f" AND submittedDate:[{since.replace('-', '')}0000 TO {tomorrow}2359]" if since else ""
    response = _get("https://export.arxiv.org/api/query", {
        "search_query": " AND ".join(f"all:{term}" for term in terms) + submitted, "max_results": limit, "sortBy": "relevance",
    })
    papers = []
    for entry in ElementTree.fromstring(response.content).findall("a:entry", ATOM):
        url = entry.findtext("a:id", "", ATOM).replace("http://", "https://")
        identifier = re.sub(r"v\d+$", "", url.rsplit("/abs/", 1)[-1])
        papers.append(_paper(
            entry.findtext("a:title", "", ATOM), entry.findtext("a:summary", "", ATOM), url,
            authors=[name.text for name in entry.findall("a:author/a:name", ATOM) if name.text],
            year=int(entry.findtext("a:published", "0", ATOM)[:4]) or None, venue="arXiv", preprint=True,
            doi=clean_doi(entry.findtext("x:doi", None, ATOM)) or f"10.48550/arxiv.{identifier.lower()}",
            pdf_candidates=[url.replace("/abs/", "/pdf/")],
        ))
    return papers


def search_semantic_scholar(query: str, limit: int, key: str | None, since: str | None = None) -> list[Record | None]:
    papers = []
    results = _get(
        "https://api.semanticscholar.org/graph/v1/paper/search",
        {
            "query": query, "limit": limit, "fields": "title,abstract,year,venue,authors,externalIds,openAccessPdf,citationCount,url",
            **({"publicationDateOrYear": f"{since}:"} if since else {}),
        },
        {"x-api-key": key} if key else None,
    ).json()
    for item in results.get("data") or []:
        ids = item.get("externalIds") or {}
        doi = clean_doi(ids.get("DOI")) or (f"10.48550/arxiv.{ids['ArXiv'].lower()}" if ids.get("ArXiv") else None)
        pmcid = re.sub(r"\D", "", str(ids.get("PubMedCentral") or ""))
        papers.append(_paper(
            item.get("title"), item.get("abstract"), f"https://doi.org/{doi}" if doi else item["url"],
            authors=[author["name"] for author in item.get("authors") or []], year=item.get("year"),
            venue=item.get("venue") or None, doi=doi, cited_by=item.get("citationCount"),
            pdf_candidates=[link] if (link := (item.get("openAccessPdf") or {}).get("url")) else [], pmcid=f"PMC{pmcid}" if pmcid else None,
            preprint=bool(doi and doi.startswith("10.48550/")),
        ))
    return papers


class _Provider:
    """One database, with the minimum gap between requests it asks for."""

    def __init__(
        self, name: str, search: Callable[..., list[Record | None]],
        key: str | None = None, interval: float = 0.0, max_queries: int = 3,
    ) -> None:
        self.name = name
        self.max_queries = max_queries
        self._search, self._key, self._interval = search, key, interval
        self._lock = threading.Lock()
        self._next = 0.0

    def run(self, query: str, limit: int, since: str | None = None) -> list[Record] | None:
        """Matching papers in relevance order, or None if the database failed."""
        if self._interval:
            with self._lock:
                time.sleep(max(0.0, self._next - time.monotonic()))
                self._next = time.monotonic() + self._interval
        try:
            papers = [paper for paper in self._search(query, limit, self._key, *([since] if since else [])) if paper]
        except Exception as exc:
            logger.warning("%s search failed: %s", self.name, exc)
            return None
        for rank, paper in enumerate(papers):
            paper.rank = rank
        return papers


class ScholarSearch:
    def __init__(self, settings: Settings) -> None:
        self._providers = []
        if settings.scholar_enabled:
            self._providers = [
                _Provider("OpenAlex", search_openalex, settings.openalex_key),
                _Provider("Europe PMC", search_europe_pmc),
                _Provider("arXiv", search_arxiv, interval=3.0, max_queries=1),
            ]
            # Without a key, Semantic Scholar rejects most requests.
            if settings.semantic_scholar_key:
                self._providers.append(_Provider("Semantic Scholar", search_semantic_scholar, settings.semantic_scholar_key, 1.1))

    @property
    def providers(self) -> list[str]:
        return [provider.name for provider in self._providers]

    async def search(self, queries: list[str], limit: int = 10, since: str | None = None) -> tuple[list[Record], list[str], list[str]]:
        """Return (papers, databases that answered, databases that failed). `since` is a date such as 2026-01-31."""
        calls = [(provider, query) for provider in self._providers for query in queries[: provider.max_queries]]
        results = await gather_within(SEARCH_SECONDS, [partial(provider.run, query, limit, since) for provider, query in calls])
        answered = {provider.name for (provider, _), papers in zip(calls, results) if papers is not None}
        return (
            [paper for papers in results for paper in papers or []],
            [name for name in self.providers if name in answered],
            [name for name in self.providers if name not in answered],
        )
