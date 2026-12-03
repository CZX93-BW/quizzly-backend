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


def reserve_gemini_request():
    """Reserve one attempt before sending, unless explicitly disabled."""
    limit = settings.GEMINI_DAILY_REQUEST_LIMIT
    if type(limit) is not int or limit < 0:
        raise ImproperlyConfigured(
            "GEMINI_DAILY_REQUEST_LIMIT must be a nonnegative integer."
        )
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
