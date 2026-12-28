"""Wires the backend's components together for one application instance."""
from __future__ import annotations

import asyncio

from .accounts import Accounts
from .analyses.runner import AnalysisRunner
from .analyses.store import AnalysisStore
from .api.limits import SlidingLimit
from .config import Settings
from .db import Database
from .documents import DocumentStore
from .llm.client import LLMClient
from .models import Job, Record, ResearchRequest
from .pipeline import ResearchPipeline
from .projects import ProjectStore
from .retrieval.reranker import Reranker
from .retrieval.retriever import Retriever
from .retrieval.scholar import ScholarSearch
from .retrieval.web_search import WebSearch
from .reviews.service import ReviewService
from .sharing import ShareStore
from .store import JobStore


class Services:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.db = Database(settings.database_path)
        self.accounts = Accounts(self.db)
        self.documents = DocumentStore(self.db, settings.database_path.parent / "files")
        self.store = JobStore(self.db)
        self.llm = LLMClient(settings)
        self.scholar = ScholarSearch(settings)
        self.web_search = WebSearch(settings)
        self.reranker = Reranker(settings.reranker_dir, settings.reranker_enabled)
        retriever = Retriever(self.reranker)
        self.pipeline = ResearchPipeline(
            settings, self.llm, self.scholar, self.web_search, retriever, self.store
        )
        self.projects = ProjectStore(self.db)
        self.analyses = AnalysisStore(self.db)
        self.runner = AnalysisRunner(settings, self.llm, self.analyses, self.store, self.documents, self.projects)
        self.reviews = ReviewService(settings, self.db, self.llm, self.scholar, retriever, self.store, self.analyses, self.runner)
        self.shares = ShareStore(self.db)
        self.comment_limit = SlidingLimit(30)
        self.hourly_limit = SlidingLimit(settings.jobs_per_hour)
        self.answer_limit = SlidingLimit(settings.jobs_per_hour * 2)
        # A whole campus can share one address, so it gets a higher limit than one account.
        self.account_login_limit = SlidingLimit(10, seconds=900)
        self.address_login_limit = SlidingLimit(100, seconds=900)
        # asyncio keeps only weak references to tasks, so hold them here.
        self._tasks: set[asyncio.Task[None]] = set()

    def start(self, job: Job, request: ResearchRequest, uploads: list[Record]) -> None:
        task = asyncio.create_task(self.pipeline.run(job, request, uploads))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.reviews.close()
        await self.runner.close()
        self.db.close()
