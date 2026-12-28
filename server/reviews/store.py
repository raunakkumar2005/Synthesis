"""Which reports are being watched, and what each watch has already seen."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from ..db import Database

COLUMNS = "job_id, owner, days, next_run, last_checked, covered_until, seen, retracted, unread"


@dataclass
class Watch:
    job_id: str
    owner: str
    days: int
    next_run: float
    last_checked: float | None = None
    covered_until: float | None = None  # every database has been searched up to here
    seen: list[str] = field(default_factory=list)  # identities of papers already considered
    retracted: list[str] = field(default_factory=list)  # DOIs already reported as retracted
    unread: str | None = None  # the update the user has not opened yet

    def public(self) -> dict[str, Any]:
        return {name: getattr(self, name) for name in ("days", "next_run", "last_checked", "unread")}


class WatchStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def add(self, watch: Watch) -> None:
        """Start watching, or change how often. What was already seen is kept."""
        self._db.execute(
            "INSERT INTO watches (job_id, owner, days, next_run) VALUES (?, ?, ?, ?) "
            "ON CONFLICT (job_id) DO UPDATE SET days = excluded.days, next_run = excluded.next_run",
            watch.job_id, watch.owner, watch.days, watch.next_run,
        )

    def get(self, job_id: str, owner: str) -> Watch | None:
        return next(iter(self._query("WHERE job_id = ? AND owner = ?", job_id, owner)), None)

    def list(self, owner: str) -> list[Watch]:
        return self._query("WHERE owner = ?", owner)

    def due(self, now: float) -> list[Watch]:
        return self._query("WHERE next_run <= ? ORDER BY next_run", now)

    def postpone(self, watch: Watch, until: float) -> None:
        self._db.execute("UPDATE watches SET next_run = ? WHERE job_id = ?", until, watch.job_id)

    def record(self, watch: Watch) -> None:
        """Save what a check found. An update, so a watch removed meanwhile stays removed. `days` is the user's to change."""
        self._db.execute(
            "UPDATE watches SET next_run = ? + days * 86400.0, last_checked = ?, covered_until = ?, seen = ?, retracted = ?, "
            "unread = ? WHERE job_id = ?",
            watch.last_checked, watch.last_checked, watch.covered_until, json.dumps(watch.seen), json.dumps(watch.retracted),
            watch.unread, watch.job_id,
        )

    def mark_read(self, job_id: str, owner: str) -> None:
        self._db.execute("UPDATE watches SET unread = NULL WHERE job_id = ? AND owner = ?", job_id, owner)

    def remove(self, job_id: str, owner: str) -> bool:
        return bool(self._db.execute("DELETE FROM watches WHERE job_id = ? AND owner = ? RETURNING job_id", job_id, owner))

    def _query(self, clause: str, *params: object) -> list[Watch]:
        rows = self._db.execute(f"SELECT {COLUMNS} FROM watches {clause}", *params)
        return [Watch(*row[:6], json.loads(row[6]), json.loads(row[7]), row[8]) for row in rows]
