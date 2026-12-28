"""Ranks candidate records and turns the best into numbered sources."""
from __future__ import annotations

from dataclasses import fields

from ..models import SUBMITTED_TYPES, Record, Source
from .passages import best_passages, select_evidence
from .reranker import CROSS_ENCODER, Reranker
from .text import bm25_scores

SHORTLIST = 30
MIN_CROSS_ENCODER_SCORE = 0.2  # below this the passage is about something else
EVIDENCE_CHARS = 20_000  # shared by all sources, to fit provider token limits
RRF_K = 60


def _fuse(*rankings: list[int]) -> dict[int, float]:
    """Reciprocal rank fusion: reward records that several rankings place highly."""
    fused: dict[int, float] = {}
    for ranking in rankings:
        for position, index in enumerate(ranking):
            fused[index] = fused.get(index, 0.0) + 1 / (RRF_K + position)
    return fused


class Retriever:
    def __init__(self, reranker: Reranker) -> None:
        self.reranker = reranker

    def rank(
        self, query: str, records: list[Record], search_terms: list[str] | None = None, limit: int = 10
    ) -> tuple[list[tuple[Record, float]], str]:
        """Return (record, reranker score) pairs, best first, and the reranking mode.

        Material the user submitted is always kept, and ranked first. The rest is
        ordered by fusing BM25, the reranker and each database's own ranking,
        because the reranker alone barely separates papers on one topic.
        """
        submitted = [record for record in records if record.source_type in SUBMITTED_TYPES and record.passages]
        others = [record for record in records if record.source_type not in SUBMITTED_TYPES and record.passages]
        expanded = " ".join([query, *(search_terms or [])])
        lexical = bm25_scores(expanded, [f"{r.title} {r.text}" for r in others])
        by_lexical = sorted((i for i, score in enumerate(lexical) if score > 0), key=lexical.__getitem__, reverse=True)[:SHORTLIST]

        candidates = [others[i] for i in by_lexical] + submitted
        # Only the question goes to the reranker. It was trained on short
        # questions, and long queries make it score every passage the same.
        openings = [f"{r.title}. {(best_passages(query, r.passages, 1) or r.passages)[0].text}" for r in candidates]
        scores, mode = self.reranker.score(query, openings)

        pool = range(len(by_lexical))
        kept = [i for i in pool if mode != CROSS_ENCODER or scores[i] >= MIN_CROSS_ENCODER_SCORE]
        fused = _fuse(
            kept,
            sorted(kept, key=lambda i: scores[i], reverse=True),
            sorted(kept, key=lambda i: candidates[i].rank),
        )
        best = sorted(kept, key=lambda i: fused[i], reverse=True)[: max(limit - len(submitted), 3)]
        offset = len(by_lexical)
        ranked = [(record, scores[offset + i]) for i, record in enumerate(submitted)]
        return ranked + [(candidates[i], scores[i]) for i in best], mode

    @staticmethod
    def to_sources(query: str, ranked: list[tuple[Record, float]]) -> list[Source]:
        """Number the records and keep only their most relevant passages."""
        budget = min(4_000, EVIDENCE_CHARS // max(len(ranked), 1))
        sources = []
        for number, (record, score) in enumerate(ranked, start=1):
            details = {item.name: getattr(record, item.name) for item in fields(Record)}
            details["passages"] = select_evidence(query, record.passages, budget)
            sources.append(Source(**details, id=f"s{number}", reranker_score=round(score, 4)))
        return sources
