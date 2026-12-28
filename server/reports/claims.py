"""The claim ledger: every cited sentence in a report and what its source says."""
from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from functools import cache
from typing import Any

from .citations import CITATION_RE, cited_ids

SUPPORTED = "supported"
PARTIAL = "partial"
CONTRADICTED = "contradicted"
NOT_FOUND = "not_found"
NOT_CHECKED = "not_checked"
CLAIM_VERDICTS = frozenset({SUPPORTED, PARTIAL, CONTRADICTED, NOT_FOUND})

# Findings and headline statements come first, because checking is capped.
FIELD_ORDER = (
    "abstract", "conclusion", "evidence_overview", "agreement", "contradictions", "critical_analysis",
    "implications", "discussion", "background", "introduction", "limitations",
)
_ABBREVIATION = re.compile(r"(?:\b(?:al|e\.g|i\.e|vs|cf|fig|figs|eq|no|pp?|dr|prof|approx|ca|st)|\b[A-Z])\.$", re.I)


@dataclass
class Claim:
    field: str  # "abstract", or "sections.0" for a finding
    text: str  # exactly as it appears in the report, citations included
    source_ids: list[str]
    verdict: str = NOT_CHECKED
    reason: str = ""
    source_id: str | None = None
    quote: str | None = None  # always the source's own wording
    page: int | None = None
    section: str | None = None

    @property
    def statement(self) -> str:
        return re.sub(r"\s+([.,;])", r"\1", re.sub(r"\s+", " ", CITATION_RE.sub("", self.text))).strip()

    def public(self) -> dict[str, Any]:
        return asdict(self)


@cache
def _boundary(marker: str) -> re.Pattern[str]:
    return re.compile(rf"[.!?][\"”’')]*(?:\s*{marker})*(?=\s+[\"“‘'(]*[^\W_]|\s*$)|\n+", re.I)


def sentence_spans(text: str, marker: str = CITATION_RE.pattern) -> list[tuple[int, int]]:
    """Where each sentence starts and ends, keeping citations that follow a full stop with their sentence."""
    spans, start = [], 0
    for match in _boundary(marker).finditer(text):
        # "et al." and initials end with a full stop but not a sentence.
        if text[match.start()] == "." and _ABBREVIATION.search(text[start:match.start() + 1]) and text[match.end():].strip():
            continue
        spans.append((start, match.end()))
        start = match.end()
    spans.append((start, len(text)))
    return [span for span in spans if text[slice(*span)].strip()]


def split_sentences(text: str) -> list[str]:
    return [text[slice(*span)].strip() for span in sentence_spans(text)]


def _fields(report: dict[str, Any]) -> Iterator[tuple[str, str]]:
    for index, section in enumerate(report["sections"]):
        yield f"sections.{index}", section["body"]
    for name in FIELD_ORDER:
        yield name, report.get(name) or ""


def extract_claims(report: dict[str, Any]) -> list[Claim]:
    """Every sentence that carries a valid citation, most important fields first."""
    return [
        Claim(name, sentence, ids)
        for name, text in _fields(report) for sentence in split_sentences(text) if (ids := cited_ids(sentence))
    ]


def count_uncited(report: dict[str, Any]) -> int:
    """Sentences in the findings that carry no citation of their own."""
    return sum(not cited_ids(s) for section in report["sections"] for s in split_sentences(section["body"]))


def summarise(claims: list[Claim]) -> dict[str, int]:
    counts = Counter(claim.verdict for claim in claims)
    return {
        "total": len(claims), "supported": counts[SUPPORTED], "partial": counts[PARTIAL],
        "contradicted": counts[CONTRADICTED], "notFound": counts[NOT_FOUND], "notChecked": counts[NOT_CHECKED],
    }
