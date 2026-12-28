"""Domain and request models shared across the backend."""
from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field
from typing import Annotated, Any

from pydantic import BaseModel, Field, StringConstraints

SUPPORTED = "supported"
UNVERIFIED = "unverified"
CONTRADICTED = "contradicted"
# No critic judged this source. Never treat it as equivalent to "supported".
NOT_ASSESSED = "not_assessed"
CRITIC_VERDICTS = frozenset({SUPPORTED, UNVERIFIED, CONTRADICTED})


SUBMITTED_TYPES = frozenset({"submitted_document", "submitted_url"})


@dataclass
class Passage:
    text: str
    page: int | None = None
    section: str | None = None

    @property
    def location(self) -> str:
        return f"p. {self.page}" if self.page else self.section or ""


@dataclass
class Record:
    """Something that could be cited: a paper, a web page or a user's document."""

    title: str
    url: str
    source_type: str  # scholarly | submitted_document | submitted_url | web_search | wikipedia
    access: str  # how much was read: full_text | abstract | extract | none
    passages: list[Passage] = field(default_factory=list)
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    doi: str | None = None
    cited_by: int | None = None
    preprint: bool = False
    retracted: bool = False
    pmcid: str | None = None
    pdf_candidates: list[str] = field(default_factory=list)  # open-access copies to try
    pdf_url: str | None = None  # the PDF that page numbers refer to
    document_id: str | None = None  # set for uploaded files that can be opened
    key: str = ""  # the upload this came from, whether or not it can be opened
    rank: int = 0  # position in the results it came from

    @property
    def text(self) -> str:
        return " ".join(passage.text for passage in self.passages)


@dataclass
class Source(Record):
    """A record chosen for a run. `passages` holds only the evidence shown to the models."""

    id: str = ""
    reranker_score: float = 0.0
    critic_verdict: str = NOT_ASSESSED
    critic_rationale: str = ""

    @property
    def usable(self) -> bool:
        """Whether the writer may cite it: not retracted, and not rejected by the critic."""
        return not self.retracted and self.critic_verdict in {SUPPORTED, NOT_ASSESSED}

    @property
    def excerpt(self) -> str:
        return " ".join(f"({p.location}) {p.text}" if p.location else p.text for p in self.passages)

    def as_reference(self) -> dict[str, Any]:
        return {
            name: getattr(self, name)
            for name in ("id", "title", "url", "authors", "year", "venue", "doi", "source_type")
        }


@dataclass
class Job:
    id: str
    query: str
    status: str = "queued"  # queued | running | done | error
    stage: str = "planning"
    events: list[dict[str, Any]] = field(default_factory=list)
    sources: list[Source] = field(default_factory=list)
    report: dict[str, Any] | None = None
    error: str | None = None
    llm_providers: list[str] = field(default_factory=list)
    reranker: str = ""
    created_at: float = field(default_factory=time.time)
    owner: str = ""  # account id; never sent to clients
    project_id: str | None = None
    queries: list[str] = field(default_factory=list)  # what the scholarly databases were asked
    subscribers: set[asyncio.Queue] = field(default_factory=set, repr=False)

    @property
    def finished(self) -> bool:
        return self.status in {"done", "error"}

    def cited_sources(self) -> list[Source]:
        """The sources in the report's reference list."""
        ids = {reference["id"] for reference in self.report["references"]} if self.report else set()
        return [source for source in self.sources if source.id in ids]

    def public(self) -> dict[str, Any]:
        """The JSON shape served to clients and stored in the database."""
        return {
            "id": self.id,
            "query": self.query,
            "status": self.status,
            "stage": self.stage,
            "events": list(self.events),
            "sources": [asdict(source) for source in self.sources],
            "report": self.report,
            "error": self.error,
            "model": self.reranker,
            "llm": list(dict.fromkeys(self.llm_providers)) or ["local fallback"],
            "created_at": self.created_at,
            "project_id": self.project_id,
            "queries": self.queries,
        }

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id, "query": self.query, "status": self.status, "error": self.error,
            "created_at": self.created_at, "metrics": self.report["metrics"] if self.report else None,
            "project_id": self.project_id,
        }

    @classmethod
    def from_public(cls, data: dict[str, Any], owner: str, project_id: str | None = None) -> "Job":
        return cls(
            id=data["id"], query=data["query"], status=data["status"], stage=data["stage"],
            events=data["events"], sources=[load_source(source) for source in data["sources"]],
            report=data["report"], error=data["error"], llm_providers=data["llm"],
            reranker=data["model"], created_at=data["created_at"], owner=owner,
            project_id=project_id, queries=data.get("queries", []),
        )


def load_source(data: dict[str, Any]) -> Source:
    return Source(**{**data, "passages": [Passage(**passage) for passage in data["passages"]]})


DocumentText = Annotated[str, StringConstraints(max_length=200_000)]
UrlText = Annotated[str, StringConstraints(max_length=2_000)]


class ResearchRequest(BaseModel):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=2000)]
    urls: list[UrlText] = Field(default_factory=list, max_length=20)
    documents: list[DocumentText] = Field(default_factory=list, max_length=20)
    document_ids: list[Annotated[str, StringConstraints(max_length=64)]] = Field(default_factory=list, max_length=20)
    include_web: bool = False
    project_id: Annotated[str, StringConstraints(max_length=64)] | None = None
