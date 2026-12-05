"""Check the live budget before media processing without reserving it."""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase

from quiz_app.services import gemini, quiz_workflow
from quiz_app.services.gemini_budget import (
    GeminiBudgetError,
    check_gemini_budget,
    reserve_gemini_request,
)
from quiz_app.services.media_process import MediaProcessingError

URL = "https://www.youtube.com/watch?v=aB_12-cD345"


class BudgetPreflightTests(SimpleTestCase):
    """Use isolated ledgers and block all external processing."""

    def setUp(self):
        """Install temporary settings and a deterministic calendar day."""
        directory = self.enterContext(TemporaryDirectory())
        self.path = Path(directory) / "usage" / "budget.sqlite3"
        self.enterContext(
            self.settings(
                GEMINI_DAILY_REQUEST_LIMIT=1,
                GEMINI_USAGE_FILE=self.path,
                GEMINI_API_KEY="offline-key",
                GEMINI_MODEL="offline-model",
            )
        )
        self.clock = self.enterContext(
            patch(
                "quiz_app.services.gemini_budget.timezone.localdate",
                return_value=date(2026, 12, 5),
            )
        )

    def attempts(self):
        """Read the persisted count independently of application helpers."""
        with closing(sqlite3.connect(self.path)) as connection:
            return connection.execute(
                "SELECT attempts FROM usage WHERE day = ?",
                (self.clock.return_value.isoformat(),),
            ).fetchone()[0]

    def test_missing_ledger_does_not_create_files_or_reserve(self):
        """Allow the first attempt without creating the ledger directory."""
        check_gemini_budget()
        self.assertFalse(self.path.parent.exists())
        reserve_gemini_request()
        self.assertEqual(self.attempts(), 1)

    def test_available_budget_is_read_only(self):
        """Repeated checks leave the existing reservation untouched."""
        reserve_gemini_request()
        before = self.path.read_bytes()
        with self.settings(GEMINI_DAILY_REQUEST_LIMIT=2):
            check_gemini_budget()
            check_gemini_budget()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.attempts(), 1)

    def test_exhausted_budget_is_rejected_without_changing_it(self):
        """Reject an already full day and preserve its recorded attempt."""
        reserve_gemini_request()
        with self.assertRaisesMessage(GeminiBudgetError, "exhausted"):
            check_gemini_budget()
        self.assertEqual(self.attempts(), 1)

    def test_next_day_is_available_without_adding_a_row(self):
        """A preflight reads today's allowance without resetting history."""
        reserve_gemini_request()
        before = self.path.read_bytes()
        self.clock.return_value = date(2026, 12, 6)
        check_gemini_budget()
        self.assertEqual(self.path.read_bytes(), before)
        reserve_gemini_request()
        self.assertEqual(self.attempts(), 1)

    def test_disabled_budget_does_not_open_the_ledger(self):
        """An explicit zero bypasses even an unavailable ledger."""
        with (
            self.settings(GEMINI_DAILY_REQUEST_LIMIT=0),
            patch("sqlite3.connect") as connect,
        ):
            check_gemini_budget()
        connect.assert_not_called()

    def test_invalid_limit_fails_without_reading_or_creating(self):
        """Reject boolean, negative and noninteger limits locally."""
        for limit in (-1, True, None, "1", 1.5):
            with self.subTest(limit=limit):
                with self.settings(GEMINI_DAILY_REQUEST_LIMIT=limit):
                    with self.assertRaises(ImproperlyConfigured):
                        check_gemini_budget()
        self.assertFalse(self.path.parent.exists())

    def test_corrupt_database_fails_with_a_safe_message(self):
        """Do not bypass corrupt accounting or expose its path."""
        self.path.parent.mkdir()
        self.path.write_bytes(b"not a database")
        with self.assertRaisesMessage(GeminiBudgetError, "unavailable"):
            check_gemini_budget()

    def test_missing_table_is_not_silently_recreated(self):
        """Treat an existing unexpected database as unavailable."""
        self.path.parent.mkdir()
        self.path.touch()
        with self.assertRaisesMessage(GeminiBudgetError, "unavailable"):
            check_gemini_budget()
        self.assertEqual(self.path.stat().st_size, 0)

    def test_filesystem_failure_is_wrapped(self):
        """Return a safe error if the ledger path cannot be resolved."""
        with (
            patch.object(Path, "resolve", side_effect=OSError("private")),
            self.assertRaisesMessage(GeminiBudgetError, "unavailable"),
        ):
            check_gemini_budget()

    def test_invalid_counter_cannot_bypass_the_guard(self):
        """Reject invalid counter data even when SQLite accepts its type."""
        reserve_gemini_request()
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute("UPDATE usage SET attempts = 'invalid'")
            connection.commit()
        with self.assertRaisesMessage(GeminiBudgetError, "unavailable"):
            check_gemini_budget()

    def test_workflow_stops_before_media_when_budget_is_full(self):
        """Avoid media, provider calls and storage for a full budget."""
        reserve_gemini_request()
        with (
            patch.object(quiz_workflow, "transcribe_video") as transcribe,
            patch.object(quiz_workflow, "generate_quiz") as generate,
            patch.object(quiz_workflow, "save_generated_quiz") as save,
            self.assertRaisesMessage(GeminiBudgetError, "exhausted"),
        ):
            quiz_workflow.create_quiz_from_url(None, URL)
        transcribe.assert_not_called()
        generate.assert_not_called()
        save.assert_not_called()

    def test_media_failure_does_not_consume_a_gemini_attempt(self):
        """Passing the preflight does not reserve a provider request."""
        with (
            patch.object(
                quiz_workflow,
                "transcribe_video",
                side_effect=MediaProcessingError("failed"),
            ),
            patch.object(quiz_workflow, "generate_quiz") as generate,
            self.assertRaises(MediaProcessingError),
        ):
            quiz_workflow.create_quiz_from_url(None, URL)
        generate.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_final_reservation_rechecks_after_successful_preflight(self):
        """A competing request can consume the allowance during processing."""
        check_gemini_budget()
        reserve_gemini_request()
        with (
            patch.object(gemini, "gemini_client") as factory,
            self.assertRaisesMessage(GeminiBudgetError, "exhausted"),
        ):
            gemini.generate_quiz("Valid transcript")
        client = factory.return_value.__enter__.return_value
        client.models.generate_content.assert_not_called()
        self.assertEqual(self.attempts(), 1)
