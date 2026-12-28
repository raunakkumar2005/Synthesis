"""The papers an analysis works on: those of one run, or of a whole project."""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Any

from ..documents import DocumentStore
from ..models import UNVERIFIED, Job, Record
from ..retrieval.gather import deduplicate
from ..store import JobStore

MAX_PAPERS = 30


@dataclass
class Corpus:
    question: str
    papers: dict[str, Record]  # by source id
    left_out: int = 0

    def public_sources(self) -> list[dict[str, Any]]:
        names = ("title", "url", "authors", "year", "venue", "doi", "source_type", "access", "pdf_url", "document_id", "preprint")
        return [{"id": i, **{name: getattr(paper, name) for name in names}} for i, paper in self.papers.items()]


def _job_papers(store: JobStore, job: Job) -> list[tuple[str, Record]]:
    """Every readable source except retracted papers and those judged too weak.

    Unlike the writer, this keeps papers that contradict the question's premise,
    because a disagreement map without them would show no disagreement.
    """
    texts = store.texts(job)
    return [
        (source.id, replace(source, passages=texts.get(source.id) or source.passages))
        for source in job.sources if not source.retracted and source.critic_verdict != UNVERIFIED and source.passages
    ]


def from_job(store: JobStore, job: Job) -> Corpus:
    return Corpus(job.query, dict(_job_papers(store, job)[:MAX_PAPERS]))


def from_project(store: JobStore, documents: DocumentStore, project: dict[str, Any], owner: str) -> Corpus:
    """Papers from every finished run in the project plus its uploaded files, without repeats."""
    jobs = [job for job in store.in_project(project["id"], owner) if job.finished]
    uploads = [
        record for item in documents.list(owner)
        if item["project_id"] == project["id"] and (record := documents.record(item["id"], owner))
    ]
    papers = distinct([*uploads, *(paper for job in jobs for _, paper in _job_papers(store, job))])
    questions = "; ".join(job.query for job in jobs)[:1500]
    return Corpus(
        questions or project["name"], {f"s{i}": paper for i, paper in enumerate(papers[:MAX_PAPERS], start=1)},
        max(0, len(papers) - MAX_PAPERS),
    )


def distinct(records: Iterable[Record]) -> list[Record]:
    """Drop repeats. Uploads have no web address, so each is identified by its file."""
    seen: set[str] = set()
    uploads, others = [], []
    for record in records:
        if record.source_type != "submitted_document":
            others.append(record)
            continue
        key = record.key or re.sub(r"\s+", " ", record.text[:500])
        if key not in seen:
            seen.add(key)
            uploads.append(record)
    return [*uploads, *deduplicate(others)]
