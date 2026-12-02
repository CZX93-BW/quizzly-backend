"""Verify authenticated quiz reads and the public response contract."""

from datetime import timedelta

from django.test import override_settings
from django.utils.dateparse import parse_datetime
from rest_framework.test import APITestCase

from auth_app.models import User
from auth_app.services.tokens import create_token_pair
from quiz_app.models import Question, Quiz


@override_settings(CORS_ALLOWED_ORIGINS=["http://127.0.0.1:5500"])
class QuizReadTests(APITestCase):
    """Exercise real cookie authentication and ownership boundaries."""

    @classmethod
    def setUpTestData(cls):
        """Create two owners and complete quizzes without external calls."""
        cls.owner = User.objects.create_user(
            username="owner", email="owner@example.test", password="Ab1234"
        )
        cls.other = User.objects.create_user(
            username="other", email="other@example.test", password="Ab1234"
        )
        cls.quiz = cls.create_quiz(cls.owner, "Erstes Quiz")
        cls.newer = cls.create_quiz(cls.owner, "Zweites Quiz")
        cls.foreign = cls.create_quiz(cls.other, "Privates Quiz")

    @classmethod
    def create_quiz(cls, owner, title):
        """Insert questions backwards to test their response order."""
        quiz = Quiz.objects.create(
            owner=owner,
            title=title,
            description="Beschreibung",
            video_url="https://www.youtube.com/watch?v=abcdefghijk",
        )
        for position in range(10, 0, -1):
            Question.objects.create(
                quiz=quiz,
                position=position,
                question_title=f"Frage {position}",
                question_options=["A", "B", "C", "D"],
                answer="A",
            )
        return quiz

    def setUp(self):
        """Authenticate through an actual signed access cookie."""
        self.tokens = create_token_pair(self.owner)
        self.client.cookies["access_token"] = str(self.tokens["access_token"])
        self.list_url = "/api/quizzes/"
        self.detail_url = f"/api/quizzes/{self.quiz.pk}/"

    def assert_quiz_payload(self, payload, quiz):
        """Check explicit fields, timestamps and all ordered questions."""
        self.assertEqual(
            set(payload),
            {
                "id",
                "title",
                "description",
                "video_url",
                "created_at",
                "updated_at",
                "questions",
            },
        )
        for field in ("id", "title", "description", "video_url"):
            self.assertEqual(payload[field], getattr(quiz, field))
        for field in ("created_at", "updated_at"):
            self.assertEqual(
                parse_datetime(payload[field]), getattr(quiz, field)
            )
        self.assertEqual(len(payload["questions"]), 10)
        for item, question in zip(payload["questions"], quiz.questions.all()):
            self.assertEqual(
                item,
                {
                    "id": question.pk,
                    "question_title": question.question_title,
                    "question_options": ["A", "B", "C", "D"],
                    "answer": "A",
                },
            )

    def test_list_returns_only_owned_quizzes_newest_first(self):
        """Return a plain array and never expose another owner's quiz."""
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.data],
            [self.newer.pk, self.quiz.pk],
        )
        self.assert_quiz_payload(response.data[0], self.newer)
        self.assert_quiz_payload(response.data[1], self.quiz)

    def test_equal_creation_times_have_stable_order(self):
        """Break timestamp ties by descending primary key."""
        Quiz.objects.filter(owner=self.owner).update(
            created_at=self.quiz.created_at
        )
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            [item["id"] for item in response.data],
            [self.newer.pk, self.quiz.pk],
        )

    def test_account_without_quizzes_receives_empty_array(self):
        """Keep the frontend contract for a new account."""
        Quiz.objects.filter(owner=self.owner).delete()
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, [])

    def test_detail_returns_complete_quiz(self):
        """Include correct answers and omit internal ownership fields."""
        response = self.client.get(self.detail_url)
        self.assertEqual(response.status_code, 200)
        self.assert_quiz_payload(response.data, self.quiz)

    def test_foreign_quiz_is_forbidden_even_for_staff(self):
        """Apply API ownership rules to ordinary users and superusers."""
        for is_staff in (False, True):
            with self.subTest(is_staff=is_staff):
                User.objects.filter(pk=self.owner.pk).update(
                    is_staff=is_staff, is_superuser=is_staff
                )
                response = self.client.get(f"/api/quizzes/{self.foreign.pk}/")
                self.assertEqual(response.status_code, 403)
                self.assertNotIn("questions", response.data)
                self.assertNotIn("title", response.data)

    def test_missing_quiz_returns_not_found(self):
        """Distinguish a missing quiz from a foreign existing quiz."""
        response = self.client.get("/api/quizzes/999999/")
        self.assertEqual(response.status_code, 404)

    def test_both_routes_require_valid_access_cookie(self):
        """Reject absent, malformed, expired and wrong-type cookies."""
        expired = self.tokens["access_token"]
        expired.set_exp(lifetime=timedelta(seconds=-1))
        for token in (
            None,
            "invalid",
            str(expired),
            str(self.tokens["refresh_token"]),
        ):
            self.client.cookies.clear()
            if token is not None:
                self.client.cookies["access_token"] = token
            for url in (self.list_url, self.detail_url):
                with self.subTest(token=token, url=url):
                    self.assertEqual(self.client.get(url).status_code, 401)

    def test_admin_session_does_not_replace_api_cookie(self):
        """Keep session authentication separate from the quiz API."""
        self.client.cookies.clear()
        self.client.force_login(self.owner)
        for url in (self.list_url, self.detail_url):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 401)

    def test_revoked_access_cannot_read_quizzes(self):
        """Reject the old cookie on both routes after account revocation."""
        User.objects.filter(pk=self.owner.pk).update(auth_version=1)
        for url in (self.list_url, self.detail_url):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 401)

    def test_list_fetches_questions_without_per_quiz_queries(self):
        """Fetch authentication, quizzes and questions in three queries."""
        with self.assertNumQueries(3):
            response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.data), 2)
