"""Job storage: live jobs in memory, every job in SQLite.

Assumes a single server process, because live jobs and their WebSocket
subscribers exist only in the process that is running them.
"""
from __future__ import annotations

import json
import zlib
from dataclasses import asdict

from .db import Database
from .models import Job, Passage

INTERRUPTED = "The server restarted before this run finished. Please run it again."


class JobStore:
    def __init__(self, db: Database) -> None:
        self._db = db
        self._live: dict[str, Job] = {}

    @property
    def active_count(self) -> int:
        return len(self._live)

    def add(self, job: Job) -> None:
        self.save(job)
        self._live[job.id] = job

    def save(self, job: Job) -> None:
        self._db.execute(
            "INSERT INTO jobs (id, owner, created_at, status, payload, project_id) VALUES (?, ?, ?, ?, ?, ?) "
            "ON CONFLICT (id) DO UPDATE SET status = excluded.status, payload = excluded.payload",
            job.id, job.owner, job.created_at, job.status, json.dumps(job.public()), job.project_id,
        )

    def finish(self, job: Job) -> None:
        """Persist a job's final state and stop tracking it as live."""
        try:
            self.save(job)
        finally:
            self._live.pop(job.id, None)

    def get(self, job_id: str, owner: str) -> Job | None:
        """The job, only if it belongs to this account."""
        if job := self._live.get(job_id):
            return job if job.owner == owner else None
        return next(iter(self._query("WHERE id = ? AND owner = ?", job_id, owner)), None)

    def recent(self, owner: str, limit: int = 100) -> list[Job]:
        """The account's most recent jobs, newest first, using live state where there is any."""
        jobs = self._query("WHERE owner = ? ORDER BY created_at DESC LIMIT ?", owner, limit)
        return [self._live.get(job.id, job) for job in jobs]

    def in_project(self, project_id: str, owner: str) -> list[Job]:
        jobs = self._query("WHERE project_id = ? AND owner = ? ORDER BY created_at DESC", project_id, owner)
        return [self._live.get(job.id, job) for job in jobs]

    def move(self, job_id: str, owner: str, project_id: str | None) -> bool:
        """Put a run into a project, or take it out of one."""
        rows = self._db.execute("UPDATE jobs SET project_id = ? WHERE id = ? AND owner = ? RETURNING id", project_id, job_id, owner)
        if rows and (job := self._live.get(job_id)):
            job.project_id = project_id
        return bool(rows)

    def forget_project(self, project_id: str) -> None:
        """The database clears stored runs itself when a project is deleted."""
        for job in self._live.values():
            if job.project_id == project_id:
                job.project_id = None

    def save_texts(self, job: Job, library: dict[str, list[Passage]]) -> None:
        """Keep everything read from each source, so later analyses need not download it again."""
        data = {source_id: [asdict(passage) for passage in passages] for source_id, passages in library.items()}
        self._db.execute(
            "INSERT OR REPLACE INTO job_texts (job_id, data) VALUES (?, ?)", job.id, zlib.compress(json.dumps(data).encode())
        )

    def texts(self, job: Job) -> dict[str, list[Passage]]:
        """What was read from each source. Runs from before texts were kept have only their excerpts."""
        rows = self._db.execute("SELECT data FROM job_texts WHERE job_id = ?", job.id)
        if not rows:
            return {source.id: source.passages for source in job.sources}
        return {
            source_id: [Passage(**passage) for passage in passages]
            for source_id, passages in json.loads(zlib.decompress(rows[0][0])).items()
        }

    def fail_interrupted(self) -> None:
        """Close jobs left unfinished by a previous process, keeping any written report."""
        for job in self._query("WHERE status IN ('queued', 'running')"):
            if job.report:
                job.status = job.stage = "done"
            else:
                job.status, job.error = "error", INTERRUPTED
            self.save(job)

    def _query(self, clause: str, *params: object) -> list[Job]:
        rows = self._db.execute(f"SELECT payload, owner, project_id FROM jobs {clause}", *params)
        return [Job.from_public(json.loads(payload), owner, project_id) for payload, owner, project_id in rows]
