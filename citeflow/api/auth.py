"""Login, sessions and the login rate limit (docs/TRD.md section 10).

Passwords are argon2 hashes. A session is a signed, HTTP-only cookie (Starlette's
SessionMiddleware) that holds the user id only; every request loads the user again, so a
disabled user is refused at once. Logs carry user ids only, never a username or password.
"""

import logging
import sqlite3
import threading
import time
from collections import deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Request

from citeflow.api.errors import ApiError
from citeflow.db.repository import NotFound, find_user, get_user
from citeflow.models import UserRole

log = logging.getLogger("citeflow.api")

SESSION_SECONDS = 8 * 60 * 60  # idle time before a session ends; each response renews it
MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60

hasher = PasswordHasher()
# Checked when the username is unknown, so a wrong name takes as long as a wrong password.
_DUMMY_HASH = hasher.hash("citeflow-no-such-user")


def hash_password(password: str) -> str:
    return hasher.hash(password)


class LoginLimiter:
    """Failed logins per username and per client address. After MAX_FAILURES in WINDOW_SECONDS,
    that key is refused until the oldest failure leaves the window.

    shortcut: in memory and per process; several API workers would need it in the database.
    """

    def __init__(self) -> None:
        self._failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def _prune(self, at: float) -> None:
        """Drop failures older than the window, and keys with none left, so the table holds
        only recent failures."""
        for key in list(self._failures):
            failures = self._failures[key]
            while failures and failures[0] <= at - WINDOW_SECONDS:
                failures.popleft()
            if not failures:
                del self._failures[key]

    def blocked(self, *keys: str) -> bool:
        at = time.monotonic()
        with self._lock:
            self._prune(at)
            return any(len(self._failures.get(k, ())) >= MAX_FAILURES for k in keys)

    def fail(self, *keys: str) -> None:
        at = time.monotonic()
        with self._lock:
            for k in keys:
                self._failures.setdefault(k, deque()).append(at)

    def clear(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)


def check_login(
    conn: sqlite3.Connection, limiter: LoginLimiter, username: str, password: str, client: str
) -> sqlite3.Row:
    """The user when the name and password match an enabled user. Raises ApiError 429 when
    rate limited and 401 otherwise, with the same message for every kind of failure."""
    keys = (f"user:{username.casefold()}", f"client:{client}")
    if limiter.blocked(*keys):
        raise ApiError(429, "too_many_attempts", "Too many failed logins. Try again later.")
    user = find_user(conn, username)
    try:
        hasher.verify(user["password_hash"] if user else _DUMMY_HASH, password)
        ok = user is not None and user["disabled_at"] is None
    except (VerificationError, InvalidHashError):
        ok = False
    if not ok or user is None:
        limiter.fail(*keys)
        log.info("login refused")
        raise ApiError(401, "login_failed", "The username or password is wrong.")
    limiter.clear(keys[0])
    log.info("user %d logged in", user["id"])
    return user


def session_user(request: Request, conn: sqlite3.Connection) -> sqlite3.Row:
    """The logged-in user, or ApiError 401."""
    user_id = request.session.get("user_id")
    if isinstance(user_id, int):
        try:
            user = get_user(conn, user_id)
        except NotFound:
            user = None
        if user is not None and user["disabled_at"] is None:
            return user
    request.session.clear()
    raise ApiError(401, "not_logged_in", "Log in first.")


def require_admin(user: sqlite3.Row) -> None:
    if user["role"] != UserRole.ADMIN:
        raise ApiError(403, "forbidden", "Only an admin can do this.")
