"""Projects: a thesis or chapter that groups runs, files and analyses."""
from __future__ import annotations

import time
import uuid
from typing import Any

from .db import Database

COLUMNS = ("id", "name", "notes", "created_at")


class ProjectStore:
    def __init__(self, db: Database) -> None:
        self._db = db

    def add(self, owner: str, name: str) -> dict[str, Any]:
        project = {"id": uuid.uuid4().hex, "name": name, "notes": "", "created_at": time.time()}
        self._db.execute(
            "INSERT INTO projects (id, owner, name, notes, created_at) VALUES (?, ?, ?, ?, ?)",
            project["id"], owner, name, "", project["created_at"],
        )
        return project

    def get(self, project_id: str, owner: str) -> dict[str, Any] | None:
        rows = self._db.execute(f"SELECT {', '.join(COLUMNS)} FROM projects WHERE id = ? AND owner = ?", project_id, owner)
        return dict(zip(COLUMNS, rows[0])) if rows else None

    def list(self, owner: str) -> list[dict[str, Any]]:
        rows = self._db.execute(
            "SELECT id, name, created_at, (SELECT COUNT(*) FROM jobs WHERE project_id = projects.id), "
            "(SELECT COUNT(*) FROM documents WHERE project_id = projects.id), "
            "(SELECT COUNT(*) FROM analyses WHERE project_id = projects.id AND kind = 'audit') "
            "FROM projects WHERE owner = ? ORDER BY created_at DESC", owner,
        )
        return [dict(zip(("id", "name", "created_at", "runs", "documents", "drafts"), row)) for row in rows]

    def update(self, project_id: str, owner: str, name: str | None, notes: str | None) -> bool:
        return bool(self._db.execute(
            "UPDATE projects SET name = COALESCE(?, name), notes = COALESCE(?, notes) WHERE id = ? AND owner = ? RETURNING id",
            name, notes, project_id, owner,
        ))

    def delete(self, project_id: str, owner: str) -> bool:
        """Remove the project only. Its runs, files and analyses stay in the account."""
        return bool(self._db.execute("DELETE FROM projects WHERE id = ? AND owner = ? RETURNING id", project_id, owner))
