"""Accounts, password hashing and login sessions."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
import time
import uuid
from dataclasses import dataclass

from .db import Database

SESSION_SECONDS = 30 * 24 * 3600
SCRYPT = {"n": 2**15, "r": 8, "p": 3, "maxmem": 64 * 1024 * 1024}


class EmailTakenError(ValueError):
    pass


@dataclass(frozen=True)
class User:
    id: str
    email: str


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, **SCRYPT).hex()}"


def check_password(password: str, stored: str) -> bool:
    return hmac.compare_digest(hash_password(password, bytes.fromhex(stored.split("$")[0])), stored)


def _digest(token: str) -> str:
    """Only this is stored, so a leaked database does not contain usable sessions."""
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    """Hashing is deliberately slow: call register and authenticate from a worker thread."""

    def __init__(self, db: Database) -> None:
        self._db = db
        self._decoy = hash_password(secrets.token_hex())

    def register(self, email: str, password: str) -> User:
        user = User(uuid.uuid4().hex, email)
        try:
            self._db.execute(
                "INSERT INTO users (id, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                user.id, email, hash_password(password), time.time(),
            )
        except sqlite3.IntegrityError as exc:
            raise EmailTakenError(email) from exc
        return user

    def authenticate(self, email: str, password: str) -> User | None:
        rows = self._db.execute("SELECT id, password_hash FROM users WHERE email = ?", email)
        user_id, stored = rows[0] if rows else (None, self._decoy)
        # Unknown addresses are hashed too, so timing does not reveal who has an account.
        return User(user_id, email) if check_password(password, stored) and user_id else None

    def reset_password(self, email: str, password: str) -> bool:
        """Set a new password and sign the account out everywhere."""
        rows = self._db.execute("SELECT id FROM users WHERE email = ?", email)
        if not rows:
            return False
        self._db.execute("UPDATE users SET password_hash = ? WHERE id = ?", hash_password(password), rows[0][0])
        self._db.execute("DELETE FROM sessions WHERE user_id = ?", rows[0][0])
        return True

    def start_session(self, user: User) -> str:
        now = time.time()
        self._db.execute("DELETE FROM sessions WHERE expires_at < ?", now)
        token = secrets.token_urlsafe(32)
        self._db.execute(
            "INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)", _digest(token), user.id, now + SESSION_SECONDS
        )
        return token

    def session_user(self, token: str | None) -> User | None:
        if not token:
            return None
        rows = self._db.execute(
            "SELECT users.id, users.email FROM sessions JOIN users ON users.id = sessions.user_id "
            "WHERE token_hash = ? AND expires_at > ?", _digest(token), time.time(),
        )
        return User(*rows[0]) if rows else None

    def end_session(self, token: str | None) -> None:
        if token:
            self._db.execute("DELETE FROM sessions WHERE token_hash = ?", _digest(token))
