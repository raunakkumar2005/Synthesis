"""Deterministic reports used when no evidence or no writer is available."""
from __future__ import annotations

from typing import Any

from ..models import Source


def build_digest(query: str, sources: list[Source]) -> dict[str, Any]:
    """List the retained evidence verbatim, without inventing a narrative."""
    usable = [source for source in sources if source.usable]
    if not usable:
        return build_empty(query, len(sources))
    return {
        "abstract": (
            f"This is an evidence digest of {len(usable)} of {len(sources)} retrieved sources, not a synthesis. "
            "No usable report came back from a writer model, so the retained excerpts are shown as retrieved."
        ),
        "introduction": f"This digest gathers evidence for the question: \"{query}\".",
        "background": "",
        "evidence_overview": "Retained sources: " + "; ".join(source.title for source in usable) + ".",
        "sections": [
            {
                "heading": source.title,
                "body": f"{source.excerpt}\n\nCritic verdict: {source.critic_verdict.replace('_', ' ')}. {source.critic_rationale}".strip(),
                "citation": source.id,
            }
            for source in usable[:7]
        ],
        "agreement": "",
        "contradictions": "",
        "critical_analysis": "",
        "implications": "",
        "discussion": "",
        "conclusion": "No conclusion was drawn. Read the original sources before relying on this evidence.",
        "limitations": "Agreement, contradictions and study quality across these sources were not analysed.",
        "synthesis_notes": "",
    }


def build_empty(query: str, retrieved: int) -> dict[str, Any]:
    reason = (
        f"All {retrieved} retrieved source(s) were rejected by the critic."
        if retrieved else "No source matching the question was retrieved."
    )
    return {
        "abstract": f"No report could be written for \"{query}\". {reason}",
        "sections": [],
        "conclusion": "This run found no usable evidence. That is not evidence that none exists.",
        "limitations": "Try rephrasing the question, adding URLs or document text, or checking that a search provider is configured.",
    }
