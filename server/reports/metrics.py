"""Run metrics. Each one is named for exactly what it measures."""
from __future__ import annotations

from typing import Any

from ..models import NOT_ASSESSED, SUPPORTED, Source
from .citations import CitationCheck


def build_metrics(sources: list[Source], elapsed: float, check: CitationCheck | None = None) -> dict[str, Any]:
    def count(verdict: str) -> int:
        return sum(source.critic_verdict == verdict for source in sources)

    return {
        "sourcesTotal": len(sources),
        "sourcesUsed": sum(source.usable for source in sources),
        "sourcesFullText": sum(source.access == "full_text" for source in sources),
        "sourcesSupported": count(SUPPORTED),
        "sourcesRejected": sum(not source.usable for source in sources),
        "sourcesNotAssessed": count(NOT_ASSESSED),
        "inlineCitations": check.total if check else 0,
        "invalidCitations": len(check.invalid_ids) if check else 0,
        "latencyMs": round(elapsed * 1000),
    }
