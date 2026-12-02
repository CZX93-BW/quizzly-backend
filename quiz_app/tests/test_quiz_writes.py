"""Verify partial quiz updates, deletion and ownership protection."""

from datetime import timedelta
from unittest.mock import patch

from django.test import override_settings
from django.utils.dateparse import parse_datetime
from rest_framework.test import APITestCase

from auth_app.models import User
from auth_app.services.tokens import create_token_pair
from quiz_app.models import Question, Quiz


@override_settings(CORS_ALLOWED_ORIGINS=["http://127.0.0.1:5500"])
class QuizWriteTests(APITestCase):
    """Use signed cookies and trusted origins for state-changing requests."""

    @classmethod
    def setUpTestData(cls):
        """Create complete quizzes for two independent accounts."""
        cls.owner = User.objects.create_user(
            username="owner", email="owner@example.test", password="Ab1234"
        )
        cls.other = User.objects.create_user(
            username="other", email="other@example.test", password="Ab1234"
        )
        cls.quiz = cls.create_quiz(cls.owner)
        cls.foreign = cls.create_quiz(cls.other)

    @classmethod
    def create_quiz(cls, owner):
        """Create local fixtures without audio processing or AI requests."""
        quiz = Quiz.objects.create(
            owner=owner,
            title="Original",
            description="Beschreibung",
            video_url="https://www.youtube.com/watch?v=abcdefghijk",
        )
        for position in range(1, 11):
            Question.objects.create(
                quiz=quiz,
                position=position,
                question_title=f"Frage {position}",
                question_options=["A", "B", "C", "D"],
                answer="A",
            )
        return quiz

    def setUp(self):
        """Configure the actual cookie and Origin used by the frontend."""
        tokens = create_token_pair(self.owner)
        self.client.cookies["access_token"] = str(tokens["access_token"])
        self.client.credentials(HTTP_ORIGIN="http://127.0.0.1:5500")
        self.url = f"/api/quizzes/{self.quiz.pk}/"

    def test_patch_updates_both_fields_and_returns_full_quiz(self):
        """Save editable text while preserving creation and question data."""
        previous = self.client.get(self.url).json()
        changed = self.quiz.updated_at + timedelta(seconds=5)
        with patch("django.utils.timezone.now", return_value=changed):
            response = self.client.patch(
                self.url,
                {
                    "title": "Neuer Titel",
                    "description": "Neue Beschreibung",
                },
                format="json",
            )
        self.assertEqual(response.status_code, 200)
        self.quiz.refresh_from_db()
        expected = dict(
            previous, title="Neuer Titel", description="Neue Beschreibung"
        )
        actual = response.json()
        self.assertEqual(parse_datetime(actual.pop("updated_at")), changed)
        expected.pop("updated_at")
        self.assertEqual(actual, expected)
        self.assertEqual(self.quiz.title, "Neuer Titel")
        self.assertEqual(self.quiz.description, "Neue Beschreibung")
        self.assertEqual(self.quiz.updated_at, changed)

    def test_patch_can_change_one_field_at_a_time(self):
        """Do not reset fields omitted from a partial update."""
        response = self.client.patch(
            self.url, {"title": "Titel"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["description"], "Beschreibung")
        response = self.client.patch(
            self.url, {"description": ""}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["title"], "Titel")
        self.quiz.refresh_from_db()
        self.assertEqual(self.quiz.title, "Titel")
        self.assertEqual(self.quiz.description, "")

    def test_frontend_payload_cannot_change_protected_fields(self):
        """Accept a complete quiz object but ignore protected attributes."""
        payload = self.client.get(self.url).json()
        before = list(self.quiz.questions.values())
        payload.update(
            {
                "title": "Bearbeitet",
                "id": self.foreign.pk,
                "owner": self.other.pk,
                "video_url": "https://example.test/",
                "created_at": "2000-01-01T00:00:00Z",
                "updated_at": "2000-01-01T00:00:00Z",
                "questions": [{"id": before[0]["id"], "answer": "B"}],
            }
        )
        response = self.client.patch(self.url, payload, format="json")
        self.assertEqual(response.status_code, 200)
        self.quiz.refresh_from_db()
        self.assertEqual(self.quiz.title, "Bearbeitet")
        self.assertEqual(response.data["id"], self.quiz.pk)
        self.assertEqual(self.quiz.owner_id, self.owner.pk)
        self.assertEqual(
            self.quiz.video_url, "https://www.youtube.com/watch?v=abcdefghijk"
        )
        self.assertNotEqual(self.quiz.created_at.year, 2000)
        self.assertNotEqual(self.quiz.updated_at.year, 2000)
        self.assertEqual(list(self.quiz.questions.values()), before)
        self.assertEqual(response.data["questions"][0]["answer"], "A")

    def test_invalid_text_does_not_save_other_changes(self):
        """Reject blank titles, null values and structured text values."""
        cases = [
            ("title", ""),
            ("title", "   "),
            ("title", None),
            ("title", []),
            ("description", None),
            ("description", {}),
        ]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                data = {"title": "Changed", "description": "Changed"}
                data[field] = value
                response = self.client.patch(self.url, data, format="json")
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)
                self.quiz.refresh_from_db()
                self.assertEqual(self.quiz.title, "Original")
                self.assertEqual(self.quiz.description, "Beschreibung")

    def test_malformed_json_is_rejected(self):
        """Return a client error without changing the saved quiz."""
        response = self.client.patch(
            self.url, '{"title":', content_type="application/json"
        )
        self.assertEqual(response.status_code, 400)
        self.quiz.refresh_from_db()
        self.assertEqual(self.quiz.title, "Original")

    def test_empty_patch_preserves_content(self):
        """Accept an empty partial update without changing quiz content."""
        response = self.client.patch(self.url, {}, format="json")
        self.assertEqual(response.status_code, 200)
        self.quiz.refresh_from_db()
        self.assertEqual(self.quiz.title, "Original")
        self.assertEqual(self.quiz.description, "Beschreibung")
        self.assertEqual(self.quiz.questions.count(), 10)

    def test_delete_removes_only_selected_quiz_and_its_questions(self):
        """Return an empty 204 response and preserve unrelated data."""
        sibling = self.create_quiz(self.owner)
        response = self.client.delete(self.url)
        self.assertEqual(response.status_code, 204)
        self.assertEqual(response.content, b"")
        self.assertFalse(Quiz.objects.filter(pk=self.quiz.pk).exists())
        self.assertFalse(
            Question.objects.filter(quiz_id=self.quiz.pk).exists()
        )
        self.assertEqual(sibling.questions.count(), 10)
        self.assertEqual(self.foreign.questions.count(), 10)
        self.assertTrue(User.objects.filter(pk=self.owner.pk).exists())
        self.assertEqual(self.client.get(self.url).status_code, 404)
        self.assertEqual(self.client.delete(self.url).status_code, 404)

    def test_foreign_writes_are_forbidden_even_for_staff(self):
        """Protect another account's quiz on both write endpoints."""
        url = f"/api/quizzes/{self.foreign.pk}/"
        for staff in (False, True):
            User.objects.filter(pk=self.owner.pk).update(
                is_staff=staff, is_superuser=staff
            )
            for method in (self.client.patch, self.client.delete):
                with self.subTest(staff=staff, method=method.__name__):
                    response = method(url, {"title": "Changed"}, format="json")
                    self.assertEqual(response.status_code, 403)
        self.foreign.refresh_from_db()
        self.assertEqual(self.foreign.title, "Original")
        self.assertEqual(self.foreign.questions.count(), 10)

    def test_missing_quiz_returns_not_found_for_both_methods(self):
        """Use 404 when the requested quiz does not exist."""
        for method in (self.client.patch, self.client.delete):
            with self.subTest(method=method.__name__):
                response = method("/api/quizzes/999999/", {}, format="json")
                self.assertEqual(response.status_code, 404)

    def test_writes_require_valid_access_cookie(self):
        """Reject unauthenticated and invalid-token writes without mutation."""
        for token in (None, "invalid"):
            self.client.cookies.clear()
            if token:
                self.client.cookies["access_token"] = token
            for method in (self.client.patch, self.client.delete):
                with self.subTest(token=token, method=method.__name__):
                    response = method(
                        self.url, {"title": "Changed"}, format="json"
                    )
                    self.assertEqual(response.status_code, 401)
        self.quiz.refresh_from_db()
        self.assertEqual(self.quiz.title, "Original")
        self.assertEqual(self.quiz.questions.count(), 10)

    def test_untrusted_or_missing_origin_cannot_modify_quiz(self):
        """Retain browser origin protection for update and deletion."""
        for origin in (None, "null", "https://example.test"):
            self.client.credentials(
                **({"HTTP_ORIGIN": origin} if origin else {})
            )
            for method in (self.client.patch, self.client.delete):
                with self.subTest(origin=origin, method=method.__name__):
                    response = method(
                        self.url, {"title": "Changed"}, format="json"
                    )
                    self.assertEqual(response.status_code, 403)
        self.quiz.refresh_from_db()
        self.assertEqual(self.quiz.title, "Original")
        self.assertEqual(self.quiz.questions.count(), 10)

    def test_undocumented_put_and_pending_creation_remain_disabled(self):
        """Expose partial updates without enabling PUT or quiz creation."""
        self.assertEqual(
            self.client.put(self.url, {}, format="json").status_code, 405
        )
        self.assertEqual(
            self.client.post("/api/quizzes/", {}, format="json").status_code,
            405,
        )
