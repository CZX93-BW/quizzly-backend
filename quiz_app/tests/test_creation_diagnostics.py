"""Verify useful local diagnostics without exposing internal error data."""

from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured
from django.db import IntegrityError
from django.test import SimpleTestCase

from quiz_app.api.exceptions import QuizCreationFailed
from quiz_app.api.utils import create_quiz_for_user
from quiz_app.services.gemini_budget import GeminiBudgetError
from quiz_app.services.generated_quiz import QuizGenerationError
from quiz_app.services.media_process import MediaProcessingError

LOGGER = "quiz_app.creation"
WORKFLOW = "quiz_app.api.utils.create_quiz_from_url"


class CreationDiagnosticsTests(SimpleTestCase):
    """Keep diagnostic details local and reject arbitrary exception text."""

    def recorded_failure(self, error):
        """Capture the diagnostic without running media or provider code."""
        with (
            patch(WORKFLOW, side_effect=error),
            self.assertLogs(LOGGER, level="WARNING") as records,
            self.assertRaises(QuizCreationFailed) as raised,
        ):
            create_quiz_for_user(None, "unused")
        self.assertEqual(len(records.records), 1)
        record = records.records[0]
        self.assertIsNone(record.exc_info)
        self.assertIsNone(record.stack_info)
        self.assertEqual(
            str(raised.exception.detail),
            "Quiz creation failed. Please try again later.",
        )
        return record.getMessage()

    def test_provider_http_status_is_visible_only_in_local_log(self):
        """Distinguish unavailable, quota and invalid-request responses."""
        for code, status in (
            (503, "UNAVAILABLE"),
            (429, "RESOURCE_EXHAUSTED"),
            (400, "INVALID_ARGUMENT"),
            ("unknown", "UNKNOWN"),
        ):
            message = f"Gemini API request failed (HTTP {code}, {status})."
            with self.subTest(code=code):
                logged = self.recorded_failure(QuizGenerationError(message))
                self.assertIn(message, logged)

    def test_known_generation_reasons_remain_distinguishable(self):
        """Identify timeouts, budget exhaustion and invalid generated data."""
        for message in (
            "The Gemini request timed out.",
            "The Gemini network request failed.",
            "Gemini request or response data is invalid.",
            "Gemini did not return a complete quiz.",
            "The generated quiz needs ten questions.",
            "The answer must match an answer option.",
            "The local Gemini daily budget is exhausted.",
            "The local Gemini budget is unavailable.",
        ):
            with self.subTest(message=message):
                error = GeminiBudgetError(message)
                self.assertIn(message, self.recorded_failure(error))

    def test_untrusted_messages_and_causes_are_never_logged(self):
        """Do not leak keys, transcripts or paths through diagnostics."""
        secret = "private-key-transcript-path"
        for error, category in (
            (QuizGenerationError(secret), "Quiz generation failed."),
            (MediaProcessingError(secret), "Media processing failed."),
            (ImproperlyConfigured(secret), "Local configuration is invalid."),
            (IntegrityError(secret), "Quiz storage failed."),
            (OSError(secret), "Local filesystem operation failed."),
        ):
            error.__cause__ = RuntimeError(secret)
            with self.subTest(category=category):
                logged = self.recorded_failure(error)
                self.assertIn(category, logged)
                self.assertNotIn(secret, logged)

    def test_provider_like_messages_cannot_inject_diagnostics(self):
        """Require exact HTTP syntax and a known canonical status."""
        for message in (
            "Gemini API request failed (HTTP 503, PRIVATE_KEY).",
            "Gemini API request failed (HTTP 999, UNAVAILABLE).",
            "Gemini API request failed (HTTP 503, UNAVAILABLE).\nprivate-key",
            "Gemini API request failed (HTTP 503, UNAVAILABLE). private-key",
            "prefix Gemini API request failed (HTTP 503, UNAVAILABLE).",
        ):
            with self.subTest(message=message):
                logged = self.recorded_failure(QuizGenerationError(message))
                self.assertEqual(
                    logged, "Quiz creation failed: Quiz generation failed."
                )

    def test_media_reasons_use_a_fixed_message_allowlist(self):
        """Separate process timeouts and invalid transcription output."""
        for message in (
            "Media processing timed out.",
            "Could not read the transcript.",
            "The transcript result is invalid.",
        ):
            with self.subTest(message=message):
                self.assertIn(
                    message,
                    self.recorded_failure(MediaProcessingError(message)),
                )

    def test_unexpected_errors_are_not_silently_swallowed(self):
        """Keep programming errors visible instead of hiding them as 500s."""
        with (
            patch(WORKFLOW, side_effect=RuntimeError("unexpected")),
            self.assertNoLogs(LOGGER, level="WARNING"),
            self.assertRaises(RuntimeError),
        ):
            create_quiz_for_user(None, "unused")
