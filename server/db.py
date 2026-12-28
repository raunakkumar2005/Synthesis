"""SQLite connection and schema."""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, password_hash TEXT NOT NULL, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE, expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    created_at REAL NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS jobs_by_owner ON jobs (owner, created_at DESC);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE, name TEXT NOT NULL,
    created_at REAL NOT NULL, pages INTEGER, passages TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS documents_by_owner ON documents (owner, created_at DESC);
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE, name TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT '', created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS projects_by_owner ON projects (owner, created_at DESC);
CREATE TABLE IF NOT EXISTS job_texts (
    job_id TEXT PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE, data BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS analyses (
    id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    project_id TEXT REFERENCES projects (id) ON DELETE SET NULL, kind TEXT NOT NULL, target TEXT NOT NULL,
    title TEXT NOT NULL, created_at REAL NOT NULL, status TEXT NOT NULL, payload TEXT NOT NULL, private TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS analyses_by_owner ON analyses (owner, created_at DESC);
CREATE TABLE IF NOT EXISTS watches (
    job_id TEXT PRIMARY KEY REFERENCES jobs (id) ON DELETE CASCADE,
    owner TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE, days INTEGER NOT NULL, next_run REAL NOT NULL,
    last_checked REAL, covered_until REAL, seen TEXT NOT NULL DEFAULT '[]', retracted TEXT NOT NULL DEFAULT '[]', unread TEXT
);
CREATE INDEX IF NOT EXISTS watches_by_time ON watches (next_run);
CREATE TABLE IF NOT EXISTS shares (
    target TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE, token TEXT NOT NULL UNIQUE,
    created_at REAL NOT NULL, expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS comments (
    id TEXT PRIMARY KEY, target TEXT NOT NULL, owner TEXT NOT NULL REFERENCES users (id) ON DELETE CASCADE,
    author TEXT NOT NULL, from_owner INTEGER NOT NULL, anchor INTEGER, excerpt TEXT NOT NULL, body TEXT NOT NULL,
    created_at REAL NOT NULL, resolved INTEGER NOT NULL DEFAULT 0, unread INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS comments_by_target ON comments (target, created_at);
"""
# Columns added since the first release, for databases created before them.
ADDED_COLUMNS = (
    ("jobs", "project_id", "TEXT REFERENCES projects (id) ON DELETE SET NULL"),
    ("documents", "project_id", "TEXT REFERENCES projects (id) ON DELETE SET NULL"),
)


class Database:
    """One shared connection; every statement is its own transaction."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._connection = sqlite3.connect(path, check_same_thread=False)
        self._connection.execute("PRAGMA foreign_keys = ON")
        self._connection.executescript(SCHEMA)
        for table, column, definition in ADDED_COLUMNS:
            if column not in {row[1] for row in self._connection.execute(f"PRAGMA table_info({table})")}:
                self._connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
        self._connection.commit()

    def execute(self, sql: str, *params: object) -> list[tuple]:
        with self._lock, self._connection:
            return self._connection.execute(sql, params).fetchall()

    def close(self) -> None:
        with self._lock:
            self._connection.close()
