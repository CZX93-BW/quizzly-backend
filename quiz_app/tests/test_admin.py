"""Test quiz editing and validation through the Django admin."""

import json

from django.test import TestCase
from django.urls import reverse

from auth_app.models import User
from quiz_app.models import Question, Quiz


class QuizAdminTests(TestCase):
    """Keep content editable while preserving the quiz structure."""

    @classmethod
    def setUpTestData(cls):
        """Create an admin and a complete quiz without external services."""
        cls.admin = User.objects.create_superuser(
            username="admin", email="admin@example.test", password="Ab1234"
        )
        cls.quiz = Quiz.objects.create(
            owner=cls.admin,
            title="Testquiz",
            description="Original",
            video_url="https://www.youtube.com/watch?v=abcdefghijk",
        )
        for position in range(1, 11):
            Question.objects.create(
                quiz=cls.quiz,
                position=position,
                question_title=f"Frage {position}",
                question_options=["A", "B", "C", "D"],
                answer="A",
            )
        cls.question = cls.quiz.questions.first()

    def setUp(self):
        """Use a real admin session and the registered change routes."""
        self.client.force_login(self.admin)
        self.quiz_url = reverse(
            "admin:quiz_app_quiz_change", args=[self.quiz.pk]
        )
        self.question_url = reverse(
            "admin:quiz_app_question_change", args=[self.question.pk]
        )

    def quiz_data(self):
        """Build a complete inline form submission for the existing quiz."""
        data = {
            "title": "Updated quiz",
            "description": "Updated description",
            "questions-TOTAL_FORMS": "10",
            "questions-INITIAL_FORMS": "10",
            "questions-MIN_NUM_FORMS": "0",
            "questions-MAX_NUM_FORMS": "10",
        }
        for index, question in enumerate(self.quiz.questions.all()):
            values = {
                "id": question.pk,
                "question_title": question.question_title,
                "question_options": json.dumps(question.question_options),
                "answer": question.answer,
            }
            data.update(
                {
                    f"questions-{index}-{key}": value
                    for key, value in values.items()
                }
            )
        return data

    def question_data(self):
        """Build a valid standalone question edit."""
        return {
            "question_title": "Edited question",
            "question_options": json.dumps(["A", "B", "C", "D"]),
            "answer": "B",
        }

    def test_admin_pages_show_quizzes_and_questions(self):
        """Make both lists and both editing screens available."""
        urls = [
            self.quiz_url,
            self.question_url,
            reverse("admin:quiz_app_quiz_changelist"),
            reverse("admin:quiz_app_question_changelist"),
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), "Testquiz")

    def test_quiz_and_question_edits_preserve_links(self):
        """Save metadata and inline edits without changing protected fields."""
        data = self.quiz_data()
        data.update(
            {
                "owner": "999999",
                "video_url": "https://example.test/",
                "questions-0-answer": "C",
            }
        )
        self.assertEqual(
            self.client.post(self.quiz_url, data).status_code, 302
        )
        self.quiz.refresh_from_db()
        self.question.refresh_from_db()
        self.assertEqual(self.quiz.title, "Updated quiz")
        self.assertEqual(self.quiz.description, "Updated description")
        self.assertEqual(self.quiz.owner_id, self.admin.pk)
        self.assertEqual(
            self.quiz.video_url, "https://www.youtube.com/watch?v=abcdefghijk"
        )
        self.assertEqual(self.question.answer, "C")
        data = self.question_data()
        data.update({"quiz": "999999", "position": "11"})
        self.assertEqual(
            self.client.post(self.question_url, data).status_code, 302
        )
        self.question.refresh_from_db()
        self.assertEqual(self.question.question_title, "Edited question")
        self.assertEqual(self.question.answer, "B")
        self.assertEqual(self.question.quiz_id, self.quiz.pk)
        self.assertEqual(self.question.position, 1)

    def test_invalid_options_and_answers_are_rejected(self):
        """Show field errors and leave stored answers unchanged."""
        cases = [
            ("question_options", json.dumps(["A", "B", "C"])),
            ("question_options", json.dumps(["A", "B", "C", "A"])),
            ("question_options", json.dumps(["A", "B", "C", " "])),
            ("question_options", "{"),
            ("answer", "Unknown"),
        ]
        for field, value in cases:
            with self.subTest(field=field, value=value):
                data = self.question_data()
                data[field] = value
                response = self.client.post(self.question_url, data)
                self.assertEqual(response.status_code, 200)
                self.assertIn(field, response.context["adminform"].form.errors)
        self.question.refresh_from_db()
        self.assertEqual(self.question.answer, "A")
        self.assertEqual(self.question.question_options, ["A", "B", "C", "D"])

    def test_structure_changes_are_blocked(self):
        """Deny creation, deletion and extra or deleted inline questions."""
        for model, pk in (
            ("quiz", self.quiz.pk),
            ("question", self.question.pk),
        ):
            with self.subTest(model=model):
                url = reverse(f"admin:quiz_app_{model}_add")
                self.assertEqual(self.client.get(url).status_code, 403)
                url = reverse(f"admin:quiz_app_{model}_delete", args=[pk])
                self.assertEqual(
                    self.client.post(url, {"post": "yes"}).status_code, 403
                )
        data = self.quiz_data()
        data.update(
            {
                "questions-TOTAL_FORMS": "11",
                "questions-0-DELETE": "on",
                "questions-10-id": "",
                "questions-10-position": "11",
            }
        )
        data.update(
            {
                f"questions-10-{key}": value
                for key, value in self.question_data().items()
            }
        )
        self.assertEqual(
            self.client.post(self.quiz_url, data).status_code, 302
        )
        self.assertEqual(
            list(self.quiz.questions.values_list("position", flat=True)),
            list(range(1, 11)),
        )

    def test_invalid_inline_does_not_save_quiz(self):
        """Do not save metadata when a question edit is invalid."""
        data = self.quiz_data()
        data["questions-0-answer"] = "Unknown"
        self.assertEqual(
            self.client.post(self.quiz_url, data).status_code, 200
        )
        self.quiz.refresh_from_db()
        self.question.refresh_from_db()
        self.assertEqual(self.quiz.title, "Testquiz")
        self.assertEqual(self.question.answer, "A")

    def test_answer_text_is_preserved_exactly(self):
        """Preserve the exact answer text, including surrounding spaces."""
        data = self.question_data()
        data.update(
            {
                "question_options": json.dumps([" A ", "B", "C", "D"]),
                "answer": " A ",
            }
        )
        self.assertEqual(
            self.client.post(self.question_url, data).status_code, 302
        )
        self.question.refresh_from_db()
        self.assertEqual(self.question.answer, " A ")
