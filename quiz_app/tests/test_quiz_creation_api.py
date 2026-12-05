"""Verify quiz creation through signed cookies without external requests."""

from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, connection
from django.test import TransactionTestCase, override_settings
from django.utils.dateparse import parse_datetime
from rest_framework.test import APITestCase

from auth_app.models import User
from auth_app.services.tokens import create_token_pair
from quiz_app.models import Question, Quiz
from quiz_app.services.gemini_budget import GeminiBudgetError
from quiz_app.services.generated_quiz import QuizGenerationError
from quiz_app.services.media_process import MediaProcessingError
from quiz_app.services.quiz_workflow import create_quiz_from_url
from quiz_app.tests.test_generated_quizzes import quiz_payload

SOURCE = "https://youtu.be/aB_12-cD345?t=30"
CANONICAL = "https://www.youtube.com/watch?v=aB_12-cD345"
WORKFLOW = "quiz_app.services.quiz_workflow."


@override_settings(
    CORS_ALLOWED_ORIGINS=["http://127.0.0.1:5500"],
    GEMINI_API_KEY="offline-test-key",
    GEMINI_MODEL="gemini-3.5-flash-lite",
    GEMINI_DAILY_REQUEST_LIMIT=0,
)
class QuizCreationTests(APITestCase):
    """Exercise validation, orchestration, persistence and response fields."""

    @classmethod
    def setUpTestData(cls):
        """Create two accounts and one unrelated existing quiz."""
        cls.owner = User.objects.create_user(
            username="owner", email="owner@example.test"
        )
        cls.other = User.objects.create_user(
            username="other", email="other@example.test"
        )
        cls.foreign = Quiz.objects.create(
            owner=cls.other, title="Other quiz", video_url=CANONICAL
        )

    def setUp(self):
        """Use JWT cookies and isolate both external processing stages."""
        self.tokens = create_token_pair(self.owner)
        self.client.cookies["access_token"] = str(self.tokens["access_token"])
        self.client.credentials(HTTP_ORIGIN="http://127.0.0.1:5500")
        self.payload = quiz_payload()
        audio = patch(WORKFLOW + "transcribe_video", return_value="Transcript")
        provider = patch(WORKFLOW + "generate_quiz", return_value=self.payload)
        self.transcribe = audio.start()
        self.addCleanup(audio.stop)
        self.generate = provider.start()
        self.addCleanup(provider.stop)

    def post_quiz(self, data=None):
        """Send the same JSON URL request used by the provided frontend."""
        return self.client.post(
            "/api/quizzes/",
            {"url": SOURCE} if data is None else data,
            format="json",
        )

    def assert_no_new_quiz(self):
        """Preserve the other account's data and prevent partial creation."""
        self.assertFalse(Quiz.objects.filter(owner=self.owner).exists())
        self.assertFalse(Question.objects.exists())
        self.assertTrue(Quiz.objects.filter(pk=self.foreign.pk).exists())

    def assert_safe_failure(self, response):
        """Return a stable JSON server error without internal diagnostics."""
        self.assertEqual(response.status_code, 500)
        self.assertEqual(
            response.json(),
            {"detail": "Quiz creation failed. Please try again later."},
        )
        self.assert_no_new_quiz()

    def test_creation_returns_complete_documented_response(self):
        """Return 201 with ten ordered questions and their timestamps."""
        response = self.post_quiz()
        self.assertEqual(response.status_code, 201)
        data = response.json()
        quiz = Quiz.objects.get(pk=data["id"])
        self.assertEqual(quiz.owner_id, self.owner.pk)
        self.assertEqual(
            set(data),
            {
                "id",
                "title",
                "description",
                "created_at",
                "updated_at",
                "video_url",
                "questions",
            },
        )
        self.assertEqual(data["title"], self.payload["title"])
        self.assertEqual(data["description"], self.payload["description"])
        self.assertEqual(data["video_url"], CANONICAL)
        self.assertEqual(len(data["questions"]), 10)
        for field in ("created_at", "updated_at"):
            self.assertEqual(parse_datetime(data[field]), getattr(quiz, field))
        for item, stored, expected in zip(
            data["questions"], quiz.questions.all(), self.payload["questions"]
        ):
            self.assertEqual(
                set(item),
                {
                    "id",
                    "question_title",
                    "question_options",
                    "answer",
                    "created_at",
                    "updated_at",
                },
            )
            self.assertEqual(item["id"], stored.pk)
            for field in ("question_title", "question_options", "answer"):
                self.assertEqual(item[field], expected[field])
            for field in ("created_at", "updated_at"):
                self.assertEqual(
                    parse_datetime(item[field]), getattr(stored, field)
                )
        self.transcribe.assert_called_once_with(CANONICAL)
        self.generate.assert_called_once_with("Transcript")
        self.assertEqual(
            list(quiz.questions.values_list("position", flat=True)),
            list(range(1, 11)),
        )

    def test_request_cannot_supply_owner_or_generated_content(self):
        """Assign ownership from authentication and content from generation."""
        response = self.post_quiz(
            {
                "url": SOURCE,
                "owner": self.other.pk,
                "id": self.foreign.pk,
                "title": "Injected",
                "description": "Injected",
                "questions": [],
                "video_url": "https://example.test/",
            }
        )
        self.assertEqual(response.status_code, 201)
        quiz = Quiz.objects.get(pk=response.data["id"])
        self.assertEqual(quiz.owner_id, self.owner.pk)
        self.assertNotEqual(quiz.pk, self.foreign.pk)
        self.assertEqual(quiz.title, self.payload["title"])
        self.assertEqual(quiz.video_url, CANONICAL)
        self.assertEqual(quiz.questions.count(), 10)
        self.foreign.refresh_from_db()
        self.assertEqual(self.foreign.title, "Other quiz")

    def test_created_quiz_is_available_through_existing_read_endpoints(self):
        """Keep GET fields unchanged when reading a newly created quiz."""
        created = self.post_quiz()
        self.assertEqual(created.status_code, 201)
        response = self.client.get("/api/quizzes/")
        self.assertEqual(
            [item["id"] for item in response.data], [created.data["id"]]
        )
        detail = self.client.get(f"/api/quizzes/{created.data['id']}/")
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn("created_at", detail.data["questions"][0])
        self.assertNotIn("updated_at", detail.data["questions"][0])
        self.assertEqual(len(detail.data["questions"]), 10)

    def test_invalid_inputs_never_start_processing(self):
        """Reject absent, malformed, oversized and non-YouTube inputs."""
        cases = [
            {},
            {"url": None},
            {"url": ""},
            {"url": "  "},
            {"url": []},
            {"url": 42},
            {"url": "https://example.test/"},
            {"url": "https://www.youtube.com/playlist?list=abc"},
            {"url": "https://youtu.be/" + "a" * 2048},
            [],
            "url",
        ]
        for data in cases:
            with self.subTest(data=data):
                self.assertEqual(self.post_quiz(data).status_code, 400)
        self.transcribe.assert_not_called()
        self.generate.assert_not_called()
        self.assert_no_new_quiz()

    def test_malformed_json_never_starts_processing(self):
        """Reject broken JSON before calling the media or model services."""
        response = self.client.post(
            "/api/quizzes/", '{"url":', content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.transcribe.assert_not_called()
        self.generate.assert_not_called()
        self.assert_no_new_quiz()

    def test_creation_requires_valid_access_cookie(self):
        """Reject absent, invalid, expired and refresh-only authentication."""
        expired = self.tokens["access_token"]
        expired.set_exp(lifetime=timedelta(seconds=-1))
        for token in (
            None,
            "invalid",
            str(expired),
            str(self.tokens["refresh_token"]),
        ):
            self.client.cookies.clear()
            self.client.cookies["refresh_token"] = str(
                self.tokens["refresh_token"]
            )
            if token is not None:
                self.client.cookies["access_token"] = token
            with self.subTest(token=token):
                self.assertEqual(self.post_quiz().status_code, 401)
        self.transcribe.assert_not_called()
        self.generate.assert_not_called()
        self.assert_no_new_quiz()

    def test_revoked_access_cannot_create_quizzes(self):
        """Stop a previously valid cookie after account session revocation."""
        User.objects.filter(pk=self.owner.pk).update(auth_version=1)
        self.assertEqual(self.post_quiz().status_code, 401)
        self.transcribe.assert_not_called()
        self.generate.assert_not_called()
        self.assert_no_new_quiz()

    def test_untrusted_or_missing_origin_cannot_start_processing(self):
        """Apply existing browser origin protection to quiz generation."""
        for origin in (None, "null", "https://example.test"):
            self.client.credentials(
                **({"HTTP_ORIGIN": origin} if origin else {})
            )
            with self.subTest(origin=origin):
                self.assertEqual(self.post_quiz().status_code, 403)
        self.transcribe.assert_not_called()
        self.generate.assert_not_called()
        self.assert_no_new_quiz()

    def test_invalid_video_or_absent_speech_returns_client_error(self):
        """Map source validation failures to 400 without calling Gemini."""
        for message in ("Videos must not exceed 900 seconds.", "No speech."):
            self.transcribe.side_effect = ValidationError(message)
            with self.subTest(message=message):
                response = self.post_quiz()
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.json(), {"url": [message]})
                self.assert_no_new_quiz()
        self.generate.assert_not_called()

    def test_media_and_filesystem_failures_are_safe_server_errors(self):
        """Hide paths and stop generation after processing failures."""
        for error in (
            MediaProcessingError("private-data"),
            OSError("private-path"),
        ):
            self.transcribe.side_effect = error
            with self.subTest(error=type(error).__name__):
                self.assert_safe_failure(self.post_quiz())
        self.generate.assert_not_called()

    def test_provider_and_budget_errors_are_safe_server_errors(self):
        """Follow the documented 500 contract for generation failures."""
        for error in (
            QuizGenerationError("private-data"),
            GeminiBudgetError("quota"),
        ):
            self.generate.side_effect = error
            with self.subTest(error=type(error).__name__):
                self.assert_safe_failure(self.post_quiz())

    def test_exhausted_budget_stops_before_transcription(self):
        """Return the documented error before media processing starts."""
        error = GeminiBudgetError(
            "The local Gemini daily budget is exhausted."
        )
        with (
            patch(WORKFLOW + "check_gemini_budget", side_effect=error),
            self.assertLogs("quiz_app.creation", level="WARNING"),
        ):
            self.assert_safe_failure(self.post_quiz())
        self.transcribe.assert_not_called()
        self.generate.assert_not_called()

    def test_missing_gemini_configuration_fails_before_transcription(self):
        """Avoid an expensive download when provider credentials are absent."""
        with self.settings(GEMINI_API_KEY=""):
            self.assert_safe_failure(self.post_quiz())
        self.transcribe.assert_not_called()
        self.generate.assert_not_called()

    def test_invalid_generated_content_is_never_saved(self):
        """Revalidate generated content at the persistence boundary."""
        self.payload["questions"][-1]["answer"] = "Invalid answer"
        self.assert_safe_failure(self.post_quiz())

    def test_database_failure_rolls_back_partial_questions(self):
        """Return a safe error while preserving unrelated existing data."""
        with patch(
            "quiz_app.services.quiz_creation.Question.objects.bulk_create",
            side_effect=self.fail_after_insert,
        ):
            self.assert_safe_failure(self.post_quiz())

    def fail_after_insert(self, questions):
        """Simulate a database error after the first inserted question."""
        questions[0].save()
        raise IntegrityError("private-database-detail")


@override_settings(
    GEMINI_API_KEY="offline-key",
    GEMINI_MODEL="gemini-3.5-flash-lite",
    GEMINI_DAILY_REQUEST_LIMIT=0,
)
class QuizCreationTransactionTests(TransactionTestCase):
    """Verify transaction boundaries without a test-wide atomic wrapper."""

    def test_processing_finishes_before_opening_the_write_transaction(self):
        """Keep external processing outside the write transaction."""
        owner = User.objects.create_user(
            username="owner", email="o@example.test"
        )
        stages = []

        def transcribe(url):
            """Check that transcription runs before any write transaction."""
            self.assertFalse(connection.in_atomic_block)
            self.assertEqual(url, CANONICAL)
            self.assertFalse(Quiz.objects.exists())
            stages.append("transcribe")
            return "Transcript"

        def generate(text):
            """Check that generation runs before any write transaction."""
            self.assertFalse(connection.in_atomic_block)
            self.assertEqual(text, "Transcript")
            self.assertFalse(Quiz.objects.exists())
            stages.append("generate")
            return quiz_payload()

        with (
            patch(WORKFLOW + "transcribe_video", side_effect=transcribe),
            patch(WORKFLOW + "generate_quiz", side_effect=generate),
        ):
            quiz = create_quiz_from_url(owner, SOURCE)
        self.assertEqual(stages, ["transcribe", "generate"])
        self.assertEqual(quiz.questions.count(), 10)
        self.assertFalse(connection.in_atomic_block)
