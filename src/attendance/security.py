"""Passwords, login sessions and sign-in throttling."""

import hashlib
import secrets
import threading
import time
from datetime import datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import delete
from sqlalchemy.orm import Session

from attendance.db import Admin, LoginSession

COOKIE = "attendance_session"
_hasher = PasswordHasher()
_dummy_hash = _hasher.hash(secrets.token_hex())


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def check_password(admin: Admin | None, password: str) -> bool:
    """Takes the same time whether or not the account exists."""
    try:
        _hasher.verify(admin.password_hash if admin else _dummy_hash, password)
    except (VerificationError, InvalidHashError):
        return False
    return admin is not None


def _digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def start_session(db: Session, admin: Admin, days: int) -> str:
    db.execute(delete(LoginSession).where(LoginSession.expires_at < datetime.now()))
    token = secrets.token_urlsafe(32)
    expires = datetime.now() + timedelta(days=days)
    db.add(LoginSession(token_hash=_digest(token), admin_id=admin.id, expires_at=expires))
    db.commit()
    return token


def find_session(db: Session, token: str | None) -> LoginSession | None:
    session = db.get(LoginSession, _digest(token)) if token else None
    return session if session and session.expires_at > datetime.now() else None


class Throttle:
    """Slows password guessing: a few failures per key, then a wait."""

    def __init__(self, limit: int = 8, window: float = 300):
        self.limit, self.window = limit, window
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def blocked(self, key: str) -> bool:
        with self._lock:
            now = time.monotonic()
            recent = [t for t in self._failures.get(key, []) if now - t < self.window]
            if recent:
                self._failures[key] = recent
            else:
                self._failures.pop(key, None)
            return len(recent) >= self.limit

    def failed(self, key: str) -> None:
        with self._lock:
            self._failures.setdefault(key, []).append(time.monotonic())

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)
