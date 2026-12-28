"""Runs living reviews when they are due."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Callable
from typing import Any

from ..analyses.disagreement import UnavailableError
from ..analyses.runner import AnalysisRunner, RequestError
from ..analyses.store import Analysis, AnalysisStore
from ..config import Settings
from ..db import Database
from ..llm.client import LLMClient
from ..models import Job
from ..retrieval.retriever import Retriever
from ..retrieval.scholar import ScholarSearch
from ..store import JobStore
from .checker import check
from .store import Watch, WatchStore

logger = logging.getLogger(__name__)
MAX_WATCHES = 20
POLL_SECONDS = 60
RETRY_SECONDS = 86_400


class ReviewService:
    def __init__(
        self, settings: Settings, db: Database, llm: LLMClient, scholar: ScholarSearch, retriever: Retriever, jobs: JobStore,
        analyses: AnalysisStore, runner: AnalysisRunner,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._scholar = scholar
        self._retriever = retriever
        self._jobs = jobs
        self._analyses = analyses
        self._runner = runner
        self._schedule: asyncio.Task[None] | None = None
        self.watches = WatchStore(db)

    def updates(self, job_id: str, owner: str) -> list[Analysis]:
        return self._analyses.list(owner, target=f"job:{job_id}", kind="update")

    def watch(self, job: Job, days: int) -> Watch:
        """Watch a report. The first check is due at once; a change of interval counts from the last one."""
        if not job.report or not job.finished:
            raise RequestError("Wait until this run has finished.")
        if not self._scholar.providers:
            raise RequestError("Scholarly search is turned off on this server.")
        existing = self.watches.get(job.id, job.owner)
        if existing is None and len(self.watches.list(job.owner)) >= MAX_WATCHES:
            raise RequestError(f"You can keep up to {MAX_WATCHES} reviews up to date. Turn one off first.")
        due = existing.last_checked + days * 86_400 if existing and existing.last_checked else time.time()
        watch = Watch(job.id, job.owner, days, due)
        self.watches.add(watch)
        return watch

    def start(self, job: Job) -> asyncio.Task[None]:
        """Check one watched report now."""
        watch = self.watches.get(job.id, job.owner)
        if watch is None:
            raise RequestError("Turn on updates for this report first.")
        if any(update.status == "running" for update in self.updates(job.id, job.owner)[:1]):
            raise RequestError("This report is already being checked.")
        # Moved on before starting, so a check that crashes the server is not repeated at every start.
        self.watches.postpone(watch, time.time() + RETRY_SECONDS)
        analysis = Analysis(uuid.uuid4().hex, job.owner, "update", f"job:{job.id}", "Review update")

        async def work(report: Callable[[str, dict[str, Any]], None]) -> dict[str, Any]:
            result = await check(
                self._llm, self._scholar, self._retriever, self._settings.openalex_key, job, watch, time.time(), report)
            if not result["searched"] and not result["retractionsChecked"]:
                raise UnavailableError("No scholarly database answered. This will be tried again tomorrow.")
            if result["sources"] or result["retractions"]:
                watch.unread = analysis.id
            self.watches.record(watch)
            return result

        return self._runner.begin(analysis, work)

    # --- schedule ----------------------------------------------------------------

    def start_schedule(self) -> None:
        self._schedule = asyncio.create_task(self._run_schedule())

    async def _run_schedule(self) -> None:
        while True:
            await asyncio.sleep(POLL_SECONDS)
            try:
                await self.run_due(time.time())
            except Exception:
                logger.exception("Scheduled reviews could not be checked")

    async def run_due(self, now: float) -> None:
        """One at a time, so scheduled work leaves room for people using the site."""
        for watch in self.watches.due(now):
            if self._runner.active_count >= self._settings.max_active_jobs:
                return
            job = self._jobs.get(watch.job_id, watch.owner)
            if job is None:
                continue
            try:
                await asyncio.wait({self.start(job)})
            except RequestError:
                continue  # already being checked

    async def close(self) -> None:
        if self._schedule:
            self._schedule.cancel()
            await asyncio.gather(self._schedule, return_exceptions=True)
