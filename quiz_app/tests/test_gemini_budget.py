"""Exercise the local request budget without contacting Gemini."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from quiz_app.services.gemini_budget import (
    GeminiBudgetError,
    reserve_gemini_request,
)


class GeminiBudgetTests(SimpleTestCase):
    """Keep the development allowance persistent and concurrency safe."""

    def setUp(self):
        """Use a separate ledger and a fixed day for each test."""
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "local" / "usage.sqlite3"
        settings = self.settings(
            GEMINI_DAILY_REQUEST_LIMIT=2, GEMINI_USAGE_FILE=self.path
        )
        settings.enable()
        self.addCleanup(settings.disable)
        clock = patch(
            "quiz_app.services.gemini_budget.timezone.localdate",
            return_value=date(2026, 12, 3),
        )
        self.clock = clock.start()
        self.addCleanup(clock.stop)

    def test_limit_survives_separate_connections(self):
        """Permit two reservations and reject a third without resetting."""
        reserve_gemini_request()
        reserve_gemini_request()
        with self.assertRaises(GeminiBudgetError):
            reserve_gemini_request()
        with closing(sqlite3.connect(self.path)) as connection:
            self.assertEqual(
                connection.execute(
                    "SELECT day, attempts FROM usage"
                ).fetchall(),
                [("2026-12-03", 2)],
            )

    def test_new_day_has_a_separate_allowance(self):
        """Retain previous usage while allowing calls on the next local day."""
        reserve_gemini_request()
        reserve_gemini_request()
        self.clock.return_value = date(2026, 12, 4)
        reserve_gemini_request()
        reserve_gemini_request()
        with self.assertRaises(GeminiBudgetError):
            reserve_gemini_request()
        self.clock.return_value = date(2026, 12, 3)
        with self.assertRaises(GeminiBudgetError):
            reserve_gemini_request()

    def test_parallel_requests_cannot_exceed_budget(self):
        """Allow only two reservations even with concurrent callers."""
        with ThreadPoolExecutor(max_workers=6) as pool:
            outcomes = list(pool.map(self.try_reservation, range(6)))
        self.assertEqual(outcomes.count(True), 2)
        self.assertEqual(outcomes.count(False), 4)

    def try_reservation(self, unused):
        """Return the result of one independent concurrent reservation."""
        try:
            reserve_gemini_request()
        except GeminiBudgetError:
            return False
        return True

    def test_invalid_limit_fails_before_creating_a_ledger(self):
        """Reject invalid configuration instead of silently removing limits."""
        for limit in (-1, True, None, "2", 1.5):
            with self.subTest(limit=limit):
                with self.settings(GEMINI_DAILY_REQUEST_LIMIT=limit):
                    with self.assertRaises(ImproperlyConfigured):
                        reserve_gemini_request()
        self.assertFalse(self.path.exists())

    def test_explicit_zero_disables_only_the_local_budget(self):
        """Support unrestricted local usage when deliberately configured."""
        with self.settings(GEMINI_DAILY_REQUEST_LIMIT=0):
            for _ in range(3):
                reserve_gemini_request()
        self.assertFalse(self.path.exists())

    def test_corrupt_ledger_blocks_requests(self):
        """Fail closed when the stored allowance cannot be read safely."""
        self.path.parent.mkdir()
        self.path.write_bytes(b"not a SQLite database")
        with self.assertRaisesMessage(GeminiBudgetError, "unavailable"):
            reserve_gemini_request()

    def test_unwritable_location_blocks_requests(self):
        """Do not bypass the guard after a filesystem failure."""
        self.path.parent.write_text("occupied", encoding="utf-8")
        with self.assertRaisesMessage(GeminiBudgetError, "unavailable"):
            reserve_gemini_request()
