"""Web search with provider fallback: Tavily, then Exa, then Brave."""
from __future__ import annotations

import logging
from typing import Any, Callable

from ..config import Settings
from ..net import api_session

logger = logging.getLogger(__name__)
TIMEOUT_SECONDS = 8
CACHE_LIMIT = 256

Record = dict[str, Any]


def _record(title: str | None, url: str, text: str) -> Record:
    return {"title": title or url, "url": url, "text": text, "source_type": "web_search"}


def _tavily(key: str, query: str, limit: int) -> list[Record]:
    response = api_session.post(
        "https://api.tavily.com/search",
        json={"api_key": key, "query": query, "max_results": limit, "include_answer": False, "search_depth": "basic"},
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return [
        _record(item.get("title"), item["url"], item["content"][:2000])
        for item in response.json().get("results", []) if item.get("content")
    ]


def _exa(key: str, query: str, limit: int) -> list[Record]:
    response = api_session.post(
        "https://api.exa.ai/search",
        json={"query": query, "numResults": limit, "contents": {"text": {"maxCharacters": 2000}}},
        headers={"x-api-key": key},
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return [
        _record(item.get("title"), item["url"], item["text"][:2000])
        for item in response.json().get("results", []) if item.get("text")
    ]


def _brave(key: str, query: str, limit: int) -> list[Record]:
    response = api_session.get(
        "https://api.search.brave.com/res/v1/web/search",
        params={"q": query, "count": limit},
        headers={"X-Subscription-Token": key, "Accept": "application/json"},
        timeout=TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    return [
        _record(item.get("title"), item["url"], item["description"][:1500])
        for item in response.json().get("web", {}).get("results", []) if item.get("description")
    ]


class WebSearch:
    def __init__(self, settings: Settings) -> None:
        candidates: list[tuple[str, str | None, Callable[[str, str, int], list[Record]]]] = [
            ("tavily", settings.tavily_key, _tavily),
            ("exa", settings.exa_key, _exa),
            ("brave", settings.brave_key, _brave),
        ]
        self._providers = [(name, key, search) for name, key, search in candidates if key]
        self._cache: dict[tuple[str, int], tuple[str, list[Record]]] = {}

    @property
    def providers(self) -> list[str]:
        return [name for name, _, _ in self._providers]

    def search(self, query: str, limit: int = 8) -> tuple[str | None, list[Record]]:
        """Return (provider that answered, records); provider is None if all failed."""
        cache_key = (query.strip().lower(), limit)
        if cache_key in self._cache:
            return self._cache[cache_key]
        for name, key, search in self._providers:
            try:
                result = name, search(key, query, limit)
            except Exception as exc:
                logger.warning("%s search failed, trying fallback: %s", name, exc)
                continue
            if len(self._cache) >= CACHE_LIMIT:
                self._cache.pop(next(iter(self._cache)), None)
            self._cache[cache_key] = result
            return result
        return None, []
