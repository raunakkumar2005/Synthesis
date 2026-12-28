"""Research pipeline: planner -> researcher -> critic -> writer -> verifier."""
from __future__ import annotations

import asyncio
import logging
import time
from collections import Counter
from typing import Any

from .agents.critic import Critique, critique
from .agents.planner import Plan, plan
from .agents.verifier import verify
from .agents.writer import write
from .config import Settings
from .llm.client import LLMClient
from .models import NOT_ASSESSED, Job, Passage, Record, ResearchRequest
from .reports.citations import CitationCheck
from .reports.claims import count_uncited, extract_claims, summarise
from .reports.fallback import build_digest, build_empty
from .reports.metrics import build_metrics
from .retrieval.fulltext import add_full_texts
from .retrieval.gather import Pool, gather_records
from .retrieval.retriever import Retriever
from .retrieval.scholar import ScholarSearch
from .retrieval.web_search import WebSearch
from .store import JobStore

logger = logging.getLogger(__name__)


def _join(items: list[str]) -> str:
    return "; ".join(items) or "none identified"


class ResearchPipeline:
    def __init__(
        self, settings: Settings, llm: LLMClient, scholar: ScholarSearch, web_search: WebSearch,
        retriever: Retriever, store: JobStore,
    ) -> None:
        self._settings = settings
        self._llm = llm
        self._scholar = scholar
        self._web_search = web_search
        self._retriever = retriever
        self._store = store

    async def run(self, job: Job, request: ResearchRequest, uploads: list[Record]) -> None:
        started = time.perf_counter()
        try:
            job.status = "running"
            await self._run_stages(job, request, uploads, started)
            job.stage, job.status = "done", "done"
        except asyncio.CancelledError:
            job.status, job.error = "error", "The run was cancelled."
            raise
        except Exception:
            # Details stay in the log: exception text can expose internals.
            logger.exception("Research job %s failed", job.id)
            job.status, job.error = "error", "The research run failed unexpectedly. Check the server log for details."
        finally:
            try:
                self._store.finish(job)
            except Exception:
                logger.exception("Could not save research job %s", job.id)
            self._publish(job, final_event(job))

    async def _run_stages(self, job: Job, request: ResearchRequest, uploads: list[Record], started: float) -> None:
        job.stage = "planning"
        planned = await plan(self._llm, request.query)
        job.llm_providers.append(planned.provider)
        job.queries = planned.queries
        self._emit_plan(job, planned, started)

        job.stage = "researching"
        pool = await gather_records(
            request, planned.queries, uploads, self._scholar, self._web_search, self._settings.wikipedia_enabled
        )
        search_terms = [*planned.angles, *planned.queries]
        ranked, job.reranker = await asyncio.to_thread(self._retriever.rank, request.query, pool.records, search_terms)
        await add_full_texts([record for record, _ in ranked])
        expanded = " ".join([request.query, *search_terms])
        job.sources = await asyncio.to_thread(self._retriever.to_sources, expanded, ranked)
        # Every passage read, not only those shown to the writer, so that claims
        # can be checked against the whole paper.
        library = {source.id: record.passages for source, (record, _) in zip(job.sources, ranked)}
        try:
            await asyncio.to_thread(self._store.save_texts, job, library)
        except Exception:
            logger.exception("Could not keep the texts read for %s", job.id)
        self._emit_research(job, pool, request, started)

        check: CitationCheck | None = None
        if job.sources:
            job.stage = "critiquing"
            review = await critique(self._llm, request.query, job.sources)
            job.llm_providers.append(review.provider)
            self._emit_critique(job, review, started)

        usable = [source for source in job.sources if source.usable]
        writer_provider = "not run"
        job.stage = "writing"
        if usable:
            written, writer_provider = await write(self._llm, request.query, usable)
            job.llm_providers.append(writer_provider)
            if written:
                report, check = written
            else:
                report = build_digest(request.query, job.sources)
        else:
            report = build_empty(request.query, len(job.sources))

        report["title"] = request.query
        report["references"] = [source.as_reference() for source in usable]
        report["metrics"] = build_metrics(job.sources, time.perf_counter() - started, check)
        job.report = report
        self._emit_report(job, writer_provider, check, started)
        if check is not None:
            await self._verify(job, library, started)

    async def _verify(self, job: Job, library: dict[str, list[Passage]], started: float) -> None:
        """Check the finished report. The reader can already open it, so verdicts
        are published as they arrive."""
        assert job.report is not None
        job.stage = "verifying"
        claims = extract_claims(job.report)

        def publish() -> None:
            job.report["claims"] = [claim.public() for claim in claims]
            job.report["metrics"]["claims"] = summarise(claims)
            job.report["metrics"]["uncitedSentences"] = count_uncited(job.report)
            self._publish(job, {"type": "progress"})

        publish()
        self._store.save(job)  # a restart during checking keeps the report
        providers = []
        async for provider in verify(self._llm, claims, library):
            if provider:
                providers.append(provider)
                job.llm_providers.append(provider)
            publish()
        job.report["metrics"]["latencyMs"] = round((time.perf_counter() - started) * 1000)
        self._emit_verification(job, ", ".join(dict.fromkeys(providers)) or "not run", started)

    # --- events ---------------------------------------------------------------

    def _publish(self, job: Job, event: dict[str, Any]) -> None:
        for queue in list(job.subscribers):
            queue.put_nowait(event)

    def _emit(
        self, job: Job, agent: str, started: float, model: str, summary: str, reasoning: str, flagged: bool = False
    ) -> None:
        event = {
            "type": "agent", "agent": agent, "status": "flagged" if flagged else "done", "summary": summary,
            "reasoning": reasoning, "timestamp": f"+{time.perf_counter() - started:0.1f}s", "model": model,
        }
        job.events.append(event)
        self._publish(job, event)

    def _emit_plan(self, job: Job, planned: Plan, started: float) -> None:
        if planned.angles:
            summary = f"Decomposed the question into {len(planned.angles)} search angle(s) using {planned.provider}."
            reasoning = f"Angles chosen: {_join(planned.angles)}. {planned.rationale}"
        else:
            summary, reasoning = "Searching for the question as written.", planned.rationale
        self._emit(job, "Planner", started, planned.provider, summary, reasoning, flagged=not planned.angles)

    def _emit_research(self, job: Job, pool: Pool, request: ResearchRequest, started: float) -> None:
        records = pool.records
        problems = ""
        if pool.failed:
            problems += f" These searches failed, so coverage is incomplete: {_join(pool.failed)}."
        if pool.unreadable_urls:
            problems += f" These links could not be read: {_join(pool.unreadable_urls)}."
        if not job.sources:
            advice = "" if request.include_web else " Including web pages may help."
            self._emit(
                job, "Researcher", started, job.reranker, "No matching evidence was found.",
                f"{len(records)} candidate(s) were gathered and none matched the question.{advice}{problems}", flagged=True,
            )
            return
        counts = Counter(record.source_type for record in records)
        kinds = ", ".join(f"{count} from {kind.replace('_', ' ')}" for kind, count in counts.most_common())
        full = sum(source.access == "full_text" for source in job.sources)
        self._emit(
            job, "Researcher", started, job.reranker,
            f"Kept {len(job.sources)} of {len(records)} candidates ({kinds}) and read {full} in full.",
            f"Searched: {_join(pool.providers)}. Candidates were ordered by combining BM25, the {job.reranker} and "
            f"each database's own ranking.{problems}", flagged=bool(problems),
        )

    def _emit_critique(self, job: Job, review: Critique, started: float) -> None:
        rejected = [source for source in job.sources if not source.usable]
        unassessed = sum(source.critic_verdict == NOT_ASSESSED for source in job.sources)
        detail = _join([f"{s.title} ({'retracted' if s.retracted else s.critic_verdict}: {s.critic_rationale})" for s in rejected])
        self._emit(
            job, "Critic", started, review.provider,
            f"Assessed {len(job.sources) - unassessed} of {len(job.sources)} source(s); rejected {len(rejected)}.",
            f"{review.overall_reason} Consensus: {_join(review.consensus)}. Contradictions: "
            f"{_join(review.contradictions)}. Evidence gaps: {_join(review.evidence_gaps)}. Rejected sources: {detail}.",
            flagged=bool(rejected or unassessed),
        )

    def _emit_report(self, job: Job, provider: str, check: CitationCheck | None, started: float) -> None:
        report = job.report or {}
        if check is None:
            summary = "No synthesis was written; the report contains only what was retrieved."
            reasoning = report["abstract"]
        else:
            summary = (
                f"Wrote {len(report['sections'])} finding(s) with {check.total} inline citation(s), "
                f"{len(check.invalid_ids)} of them pointing to unknown sources."
            )
            reasoning = report.get("synthesis_notes") or "The writer gave no notes."
        self._emit(
            job, "Writer", started, provider, summary, reasoning, flagged=check is None or bool(check.invalid_ids)
        )

    def _emit_verification(self, job: Job, provider: str, started: float) -> None:
        counts = job.report["metrics"]["claims"]
        weak = counts["partial"] + counts["contradicted"] + counts["notFound"]
        self._emit(
            job, "Verifier", started, provider,
            f"Checked {counts['total'] - counts['notChecked']} of {counts['total']} cited claims: "
            f"{counts['supported']} supported, {weak} need attention.",
            f"{counts['partial']} partly supported, {counts['contradicted']} contradicted, {counts['notFound']} not found "
            f"in the cited text, {counts['notChecked']} not checked. Each verdict rests on a quotation located in the source.",
            flagged=bool(weak or counts["notChecked"]),
        )


def final_event(job: Job) -> dict[str, Any]:
    if job.status == "error":
        return {"type": "error", "message": job.error}
    return {"type": "complete", "job": job.public()}
