"""Persist a local development budget independently of the Django database."""

import sqlite3
from contextlib import closing
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured
from django.utils import timezone

from .generated_quiz import QuizGenerationError

CREATE_USAGE = """
CREATE TABLE IF NOT EXISTS usage (
    day TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL CHECK (attempts >= 0)
)
"""


class GeminiBudgetError(QuizGenerationError):
    """Block a live request when its local allowance cannot be reserved."""


def budget_limit():
    """Return a nonnegative integer allowance, with zero disabling it."""
    limit = settings.GEMINI_DAILY_REQUEST_LIMIT
    if type(limit) is not int or limit < 0:
        raise ImproperlyConfigured(
            "GEMINI_DAILY_REQUEST_LIMIT must be a nonnegative integer."
        )
    return limit


def check_gemini_budget():
    """Read available allowance before media work without reserving it."""
    limit = budget_limit()
    if limit == 0:
        return
    try:
        path = Path(settings.GEMINI_USAGE_FILE).resolve()
        if path.exists() and read_budget_attempts(path) >= limit:
            raise GeminiBudgetError(
                "The local Gemini daily budget is exhausted."
            )
    except (OSError, sqlite3.Error):
        raise GeminiBudgetError(
            "The local Gemini budget is unavailable."
        ) from None


def read_budget_attempts(path):
    """Read today's counter without creating or changing the ledger."""
    uri = path.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True, timeout=5)) as connection:
        row = connection.execute(
            "SELECT attempts FROM usage WHERE day = ?",
            (timezone.localdate().isoformat(),),
        ).fetchone()
    attempts = row[0] if row else 0
    if type(attempts) is not int or attempts < 0:
        raise GeminiBudgetError("The local Gemini budget is unavailable.")
    return attempts


def reserve_gemini_request():
    """Reserve atomically before sending, even after a passed preflight."""
    limit = budget_limit()
    if limit == 0:
        return
    try:
        reserve_persisted_attempt(Path(settings.GEMINI_USAGE_FILE), limit)
    except (OSError, sqlite3.Error):
        raise GeminiBudgetError(
            "The local Gemini budget is unavailable."
        ) from None


def reserve_persisted_attempt(path, limit):
    """Serialize concurrent reservations and commit before any API call."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, timeout=5)) as connection:
        with connection:
            connection.execute("BEGIN IMMEDIATE")
            connection.execute(CREATE_USAGE)
            reserve_for_day(
                connection, timezone.localdate().isoformat(), limit
            )


def reserve_for_day(connection, day, limit):
    """Increment today's count only while an allowance remains."""
    connection.execute(
        "INSERT OR IGNORE INTO usage(day, attempts) VALUES (?, 0)", (day,)
    )
    result = connection.execute(
        "UPDATE usage SET attempts = attempts + 1 "
        "WHERE day = ? AND attempts < ?",
        (day, limit),
    )
    if result.rowcount != 1:
        raise GeminiBudgetError("The local Gemini daily budget is exhausted.")
