"""Starts analyses in the background and keeps their saved state up to date."""
from __future__ import annotations

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from ..audit.auditor import audit, open_draft
from ..config import Settings
from ..documents import DocumentStore
from ..llm.client import LLMClient
from ..models import Passage
from ..projects import ProjectStore
from ..store import JobStore
from .corpus import Corpus, from_job, from_project
from .disagreement import UnavailableError, map_disagreement
from .evidence_table import build_table
from .store import Analysis, AnalysisStore
from .viva import Work, ask, assess

logger = logging.getLogger(__name__)
TITLES = {"table": "Evidence table", "map": "Disagreement map", "viva": "Viva practice"}
MIN_PAPERS = {"table": 1, "map": 2}
DRAFT_CHARS, REPORT_CHARS = 14_000, 9_000
MAX_ATTEMPTS = 20
FAILED = "This failed unexpectedly. Check the server log for details."


class RequestError(ValueError):
    """Something the user can fix. The message is written for them."""


class AnalysisRunner:
    def __init__(
        self, settings: Settings, llm: LLMClient, analyses: AnalysisStore, jobs: JobStore, documents: DocumentStore, projects: ProjectStore,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._analyses = analyses
        self._jobs = jobs
        self._documents = documents
        self._projects = projects
        self._tasks: dict[str, asyncio.Task[None]] = {}

    @property
    def active_count(self) -> int:
        return len(self._tasks)

    # --- starting ----------------------------------------------------------------

    async def add_draft(self, owner: str, name: str, data: bytes, project_id: str | None) -> Analysis:
        result, private = await asyncio.to_thread(open_draft, data)
        analysis = Analysis(uuid.uuid4().hex, owner, "audit", "", name, project_id, result=result, private=private)
        self._analyses.add(analysis)
        return analysis

    def start_audit(self, analysis: Analysis, document_ids: list[str], chosen: dict[str, str], online: bool) -> None:
        wanted = dict.fromkeys([*document_ids, *chosen.values()])
        uploads = [self._documents.record(document_id, analysis.owner) for document_id in wanted]
        if None in uploads:
            raise RequestError("One of the attached documents no longer exists.")
        if not analysis.result["citedSentences"]:
            raise RequestError("No sentence with a citation linked to a reference list was found, so there is nothing to check.")
        analysis.private["documents"] = list(wanted)

        def report(progress: str, result: dict[str, Any]) -> None:
            analysis.progress, analysis.result = progress, result
            self._analyses.save(analysis)

        async def work() -> None:
            analysis.result = await audit(
                self._llm, analysis.private, analysis.result, uploads, chosen, self._settings.openalex_key,
                online and self._settings.scholar_enabled, report,
            )

        self._start(analysis, work())

    def create(self, owner: str, kind: str, target: str) -> Analysis:
        """Start a table, map or viva for a run, project or draft."""
        place, _, target_id = target.partition(":")
        project_id = None
        if kind == "viva" and place in {"job", "audit"}:
            material, project_id = self._work(place, target_id, owner)
        elif kind in MIN_PAPERS and place in {"job", "project"}:
            material, project_id = self._corpus(place, target_id, owner)
            if len(material.papers) < MIN_PAPERS[kind]:
                raise RequestError("Add at least two papers first." if kind == "map" else "There are no readable papers here yet.")
        else:
            raise RequestError("This isn't available here.")
        analysis = Analysis(uuid.uuid4().hex, owner, kind, target, TITLES[kind], project_id)
        self._analyses.add(analysis)
        run = {"table": self._table, "map": self._map, "viva": self._viva}[kind]
        self._start(analysis, run(analysis, material))
        return analysis

    def begin(self, analysis: Analysis, work: Callable[[Callable[[str, dict[str, Any]], None]], Awaitable[dict[str, Any]]]) -> asyncio.Task[None]:
        """Save a new analysis and run `work`, which is given a function for reporting progress."""

        def report(progress: str, result: dict[str, Any]) -> None:
            analysis.progress, analysis.result = progress, result
            self._analyses.save(analysis)

        async def run() -> None:
            analysis.result = await work(report)

        self._analyses.add(analysis)
        self._start(analysis, run())
        return self._tasks[analysis.id]

    def _start(self, analysis: Analysis, work: Awaitable[None]) -> None:
        analysis.status, analysis.error = "running", None
        self._analyses.save(analysis)
        task = self._tasks[analysis.id] = asyncio.create_task(self._run(analysis, work))
        # A callback, because a task cancelled before it starts never reaches its own clean-up.
        task.add_done_callback(lambda _: self._tasks.pop(analysis.id, None))

    async def _run(self, analysis: Analysis, work: Awaitable[None]) -> None:
        try:
            await work
            analysis.status = "done"
        except asyncio.CancelledError:
            analysis.status, analysis.error = "error", "This was cancelled."
            raise
        except UnavailableError as exc:
            analysis.status, analysis.error = "error", str(exc)
        except Exception:
            logger.exception("Analysis %s failed", analysis.id)
            analysis.status, analysis.error = "error", FAILED
        finally:
            analysis.progress = ""
            self._analyses.save(analysis)

    def stop(self, analysis_id: str) -> None:
        if task := self._tasks.get(analysis_id):
            task.cancel()

    async def close(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    # --- material ----------------------------------------------------------------

    def _finished_job(self, job_id: str, owner: str):  # type: ignore[no-untyped-def]
        job = self._jobs.get(job_id, owner)
        if job is None:
            raise LookupError
        if not job.finished:
            raise RequestError("Wait until this run has finished.")
        return job

    def _corpus(self, place: str, target_id: str, owner: str) -> tuple[Corpus, str | None]:
        if place == "job":
            job = self._finished_job(target_id, owner)
            return from_job(self._jobs, job), job.project_id
        project = self._projects.get(target_id, owner)
        if project is None:
            raise LookupError
        return from_project(self._jobs, self._documents, project, owner), target_id

    def _work(self, place: str, target_id: str, owner: str) -> tuple[Work, str | None]:
        if place == "job":
            job = self._finished_job(target_id, owner)
            if not job.report or not job.report["sections"]:
                raise RequestError("This run has no report to defend.")
            report, corpus = job.report, from_job(self._jobs, job)
            parts = [f"Question: {job.query}", *(f"{name}: {report[name]}" for name in ("abstract", "conclusion", "limitations") if report.get(name))]
            parts += [f"{section['heading']}: {section['body']}" for section in report["sections"]]
            library = {source_id: paper.passages for source_id, paper in corpus.papers.items()}
            return Work("\n\n".join(parts)[:REPORT_CHARS], report.get("claims", []), corpus.public_sources(), library), job.project_id
        analysis = self._analyses.get(target_id, owner)
        if analysis is None or analysis.kind != "audit":
            raise LookupError
        if analysis.status == "running":
            raise RequestError("Wait until this draft has been checked.")
        text = analysis.private["text"]
        if len(text) > DRAFT_CHARS:  # the introduction and the conclusion say most about the argument
            text = f"{text[:DRAFT_CHARS * 2 // 3]}\n[...]\n{text[-DRAFT_CHARS // 3:]}"
        references = analysis.result["references"]
        sources = [{"id": r["id"], **r["source"]} for r in references if r["source"]]
        library: dict[str, list[Passage]] = {}
        for claim in analysis.result["claims"]:
            if claim["quote"] and claim["source_id"]:
                library.setdefault(claim["source_id"], []).append(Passage(claim["quote"], claim["page"], claim["section"]))
        for reference in references:
            if reference["document"] and (record := self._documents.record(reference["document"], owner)):
                library[reference["id"]] = record.passages
        return Work(text, analysis.result["claims"], sources, library), analysis.project_id

    # --- work --------------------------------------------------------------------

    async def _table(self, analysis: Analysis, corpus: Corpus) -> None:
        async for result in build_table(self._llm, corpus):
            done = len(result["rows"]) + result["failed"]
            analysis.result, analysis.progress = result, f"Read {done} of {len(corpus.papers)} papers"
            self._analyses.save(analysis)
        if not analysis.result["rows"]:
            raise UnavailableError("No AI model could read these papers. Try again in a few minutes.")

    async def _map(self, analysis: Analysis, corpus: Corpus) -> None:
        async for progress, result in map_disagreement(self._llm, corpus):
            analysis.result, analysis.progress = result, progress
            self._analyses.save(analysis)

    async def _viva(self, analysis: Analysis, work: Work) -> None:
        analysis.progress = "Writing questions"
        self._analyses.save(analysis)
        analysis.result = await ask(self._llm, work)

    async def answer(self, analysis: Analysis, index: int, answer: str) -> Analysis:
        """Add feedback on one viva answer."""
        questions = analysis.result.get("questions", [])
        if analysis.kind != "viva" or not 0 <= index < len(questions):
            raise RequestError("That question doesn't exist.")
        if len(questions[index]["attempts"]) >= MAX_ATTEMPTS:
            raise RequestError(f"You have answered this question {MAX_ATTEMPTS} times. Start a new practice for fresh questions.")
        place, _, target_id = analysis.target.partition(":")
        try:
            library = self._work(place, target_id, analysis.owner)[0].library
        except LookupError:
            library = {}  # the report or draft was deleted; feedback can still address the answer itself
        try:
            attempt = await assess(self._llm, questions[index], answer, library)
        except UnavailableError as exc:
            raise RequestError(str(exc)) from None
        # Another answer may have been saved meanwhile. Nothing below waits, so this cannot lose it.
        latest = self._analyses.get(analysis.id, analysis.owner)
        if latest is None:
            raise LookupError
        latest.result["questions"][index]["attempts"].append(attempt)
        self._analyses.save(latest)
        return latest
