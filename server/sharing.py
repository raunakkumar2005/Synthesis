"""Read-only links to one report or draft check, and the comments left on them."""
from __future__ import annotations

import secrets
import time
import uuid
from dataclasses import dataclass
from typing import Any

from .db import Database

MAX_COMMENTS = 500
FIELDS = ("id", "author", "from_owner", "anchor", "excerpt", "body", "created_at", "resolved")


@dataclass
class Share:
    target: str
    owner: str
    token: str
    created_at: float
    expires_at: float


class ShareStore:
    """Each item has at most one working link. The link itself is the only key, so it is long and random."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def create(self, target: str, owner: str, days: int) -> Share:
        """A new link. Any earlier one stops working."""
        now = time.time()
        share = Share(target, owner, secrets.token_urlsafe(32), now, now + days * 86_400)
        self._db.execute(
            "INSERT OR REPLACE INTO shares (target, owner, token, created_at, expires_at) VALUES (?, ?, ?, ?, ?)",
            share.target, share.owner, share.token, share.created_at, share.expires_at,
        )
        return share

    def current(self, target: str, owner: str) -> Share | None:
        return self._find("target = ? AND owner = ?", target, owner)

    def open(self, token: str) -> Share | None:
        return self._find("token = ?", token)

    def revoke(self, target: str, owner: str) -> bool:
        return bool(self._db.execute("DELETE FROM shares WHERE target = ? AND owner = ? RETURNING target", target, owner))

    def forget(self, target: str, owner: str) -> None:
        """Remove the link and comments of something that was deleted."""
        self.revoke(target, owner)
        self._db.execute("DELETE FROM comments WHERE target = ? AND owner = ?", target, owner)

    def _find(self, clause: str, *params: object) -> Share | None:
        rows = self._db.execute(
            f"SELECT target, owner, token, created_at, expires_at FROM shares WHERE {clause} AND expires_at > ?", *params, time.time())
        return Share(*rows[0]) if rows else None

    # --- comments ----------------------------------------------------------------

    def comments(self, target: str, owner: str) -> list[dict[str, Any]]:
        rows = self._db.execute(
            f"SELECT {', '.join(FIELDS)} FROM comments WHERE target = ? AND owner = ? ORDER BY created_at", target, owner)
        return [
            {**dict(zip(FIELDS, row)), "from_owner": bool(row[2]), "resolved": bool(row[7])} for row in rows
        ]

    def comment(self, target: str, owner: str, author: str | None, body: str, anchor: int | None, excerpt: str) -> bool:
        """Add a comment; `author` is None for the owner. False once the item is full."""
        return bool(self._db.execute(
            "INSERT INTO comments (id, target, owner, author, from_owner, anchor, excerpt, body, created_at, unread) "
            "SELECT ?, ?, ?, ?, ?, ?, ?, ?, ?, ? WHERE (SELECT COUNT(*) FROM comments WHERE target = ?) < ? RETURNING id",
            uuid.uuid4().hex, target, owner, author or "", author is None, anchor, excerpt, body, time.time(), author is not None,
            target, MAX_COMMENTS,
        ))

    def resolve(self, comment_id: str, owner: str, resolved: bool) -> bool:
        return bool(self._db.execute(
            "UPDATE comments SET resolved = ? WHERE id = ? AND owner = ? RETURNING id", resolved, comment_id, owner))

    def delete_comment(self, comment_id: str, owner: str) -> bool:
        return bool(self._db.execute("DELETE FROM comments WHERE id = ? AND owner = ? RETURNING id", comment_id, owner))

    def mark_read(self, target: str, owner: str) -> None:
        self._db.execute("UPDATE comments SET unread = 0 WHERE target = ? AND owner = ? AND unread = 1", target, owner)

    def unread(self, owner: str) -> list[tuple[str, int]]:
        return self._db.execute(
            "SELECT target, COUNT(*) FROM comments WHERE owner = ? AND unread = 1 GROUP BY target ORDER BY MAX(created_at) DESC", owner)
