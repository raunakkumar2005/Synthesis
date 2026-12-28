"""Analyses in SQLite. Clients poll for progress, so every step is saved."""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from ..db import Database

KINDS = frozenset({"audit", "table", "map", "viva", "update"})
INTERRUPTED = "The server restarted before this finished. Please start it again."


@dataclass
class Analysis:
    id: str
    owner: str
    kind: str
    target: str  # "job:<id>", "project:<id>", "audit:<id>", or "" for a draft
    title: str
    project_id: str | None = None
    status: str = "ready"  # ready | running | done | error
    progress: str = ""
    error: str | None = None
    result: dict[str, Any] = field(default_factory=dict)
    private: dict[str, Any] = field(default_factory=dict)  # never sent to clients
    created_at: float = field(default_factory=time.time)

    def summary(self) -> dict[str, Any]:
        return {
            name: getattr(self, name)
            for name in ("id", "kind", "target", "title", "project_id", "status", "progress", "error", "created_at")
        }

    def public(self) -> dict[str, Any]:
        return {**self.summary(), "result": self.result}


class AnalysisStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def add(self, analysis: Analysis) -> None:
        self._db.execute(
            "INSERT INTO analyses (id, owner, project_id, kind, target, title, created_at, status, payload, private) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            analysis.id, analysis.owner, analysis.project_id, analysis.kind, analysis.target, analysis.title,
            analysis.created_at, analysis.status, _payload(analysis), json.dumps(analysis.private),
        )

    def save(self, analysis: Analysis) -> None:
        """Update, never insert: a deleted analysis must stay deleted. The project is changed only by `move`."""
        self._db.execute(
            "UPDATE analyses SET status = ?, payload = ?, private = ? WHERE id = ?",
            analysis.status, _payload(analysis), json.dumps(analysis.private), analysis.id,
        )

    def get(self, analysis_id: str, owner: str) -> Analysis | None:
        return next(iter(self._query("WHERE id = ? AND owner = ?", analysis_id, owner)), None)

    def list(self, owner: str, *, target: str | None = None, project_id: str | None = None, kind: str | None = None) -> list[Analysis]:
        clause, params = "WHERE owner = ?", [owner]
        for column, value in (("target", target), ("project_id", project_id), ("kind", kind)):
            if value is not None:
                clause += f" AND {column} = ?"
                params.append(value)
        return self._query(f"{clause} ORDER BY created_at DESC LIMIT 200", *params)

    def move(self, analysis_id: str, owner: str, project_id: str | None) -> bool:
        return bool(self._db.execute(
            "UPDATE analyses SET project_id = ? WHERE id = ? AND owner = ? RETURNING id", project_id, analysis_id, owner
        ))

    def delete(self, analysis_id: str, owner: str) -> bool:
        return bool(self._db.execute("DELETE FROM analyses WHERE id = ? AND owner = ? RETURNING id", analysis_id, owner))

    def fail_interrupted(self) -> None:
        for analysis in self._query("WHERE status = 'running'"):
            analysis.status, analysis.error = "error", INTERRUPTED
            self.save(analysis)

    def _query(self, clause: str, *params: object) -> list[Analysis]:
        rows = self._db.execute(
            "SELECT id, owner, kind, target, title, project_id, status, created_at, payload, private "
            f"FROM analyses {clause}", *params,
        )
        return [
            Analysis(
                id=row[0], owner=row[1], kind=row[2], target=row[3], title=row[4], project_id=row[5], status=row[6],
                created_at=row[7], private=json.loads(row[9]), **json.loads(row[8]),
            )
            for row in rows
        ]


def _payload(analysis: Analysis) -> str:
    return json.dumps({name: getattr(analysis, name) for name in ("progress", "error", "result")})
