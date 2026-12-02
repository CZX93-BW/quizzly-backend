"""Test quiz persistence, question ordering and option validation."""

from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase

from auth_app.models import User
from quiz_app.models import Question, Quiz
from quiz_app.validators import validate_question_options


class OptionTests(SimpleTestCase):
    """Check the four-option contract."""

    def test_valid_options_keep_their_order(self):
        """Accept distinct labels without changing their order."""
        options = ["A", "B", "C", "D"]
        validate_question_options(options)
        self.assertEqual(options, ["A", "B", "C", "D"])

    def test_invalid_options_are_rejected(self):
        """Reject wrong types, counts, blanks and duplicate labels."""
        for options in (
            None,
            {},
            "ABCD",
            [],
            ["A", "B", "C"],
            ["A", "B", "C", "D", "E"],
            ["A", "B", "C", 4],
            ["A", "B", "C", " "],
            ["A", "B", "C", "A"],
            ["A", " A ", "C", "D"],
            ["A", "B", "C", ["D"]],
        ):
            with self.subTest(options=options):
                with self.assertRaises(ValidationError):
                    validate_question_options(options)


class QuizModelTests(TestCase):
    """Check ownership, ordering, timestamps and database constraints."""

    @classmethod
    def setUpTestData(cls):
        """Create an owner and two sample questions in reverse order."""
        cls.user = User.objects.create_user(
            username="owner", email="owner@example.test"
        )
        cls.quiz = Quiz.objects.create(
            owner=cls.user,
            title="Testquiz",
            description="Beschreibung",
            video_url="https://www.youtube.com/watch?v=abcdefghijk",
        )
        for position in (2, 1):
            Question.objects.create(
                quiz=cls.quiz,
                position=position,
                question_title=f"Frage {position}",
                question_options=["A", "B", "C", "D"],
                answer="A",
            )

    def test_relations_order_and_display_names(self):
        """Return newest quizzes first and questions in position order."""
        newer = Quiz.objects.create(
            owner=self.user, title="Neuer", video_url=self.quiz.video_url
        )
        self.assertEqual(list(self.user.quizzes.all()), [newer, self.quiz])
        self.assertEqual(
            list(self.quiz.questions.values_list("position", flat=True)),
            [1, 2],
        )
        self.assertEqual(str(self.quiz), "Testquiz")
        self.assertEqual(str(self.quiz.questions.first()), "Frage 1")

    def test_timestamps_change_only_on_update(self):
        """Preserve creation time while recording changed content."""
        for instance, field in (
            (self.quiz, "title"),
            (self.quiz.questions.first(), "question_title"),
        ):
            with self.subTest(model=type(instance).__name__):
                created = instance.created_at
                changed = instance.updated_at + timedelta(days=1)
                setattr(instance, field, "Updated")
                with patch("django.utils.timezone.now", return_value=changed):
                    instance.save()
                instance.refresh_from_db()
                self.assertEqual(instance.created_at, created)
                self.assertEqual(instance.updated_at, changed)

    def test_database_rejects_duplicate_and_invalid_positions(self):
        """Enforce uniqueness and the range from one through ten."""
        for position in (1, 0, 11):
            with self.subTest(position=position):
                with self.assertRaises(IntegrityError), transaction.atomic():
                    Question.objects.create(
                        quiz=self.quiz,
                        position=position,
                        question_title="Question",
                        question_options=["A", "B", "C", "D"],
                        answer="A",
                    )
        self.assertEqual(self.quiz.questions.count(), 2)

    def test_full_clean_validates_options(self):
        """Use the shared validator during model validation."""
        question = self.quiz.questions.first()
        question.question_options = ["A", "B"]
        with self.assertRaises(ValidationError) as error:
            question.full_clean()
        self.assertIn("question_options", error.exception.message_dict)

    def test_quiz_deletion_removes_questions_only(self):
        """Keep the owner when deleting their quiz."""
        self.quiz.delete()
        self.assertFalse(Question.objects.exists())
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_owner_deletion_preserves_other_accounts_quizzes(self):
        """Cascade owned data without deleting another account's quiz."""
        other = User.objects.create_user(
            username="other", email="other@example.test"
        )
        remaining = Quiz.objects.create(
            owner=other, title="Other", video_url=self.quiz.video_url
        )
        self.user.delete()
        self.assertFalse(Question.objects.exists())
        self.assertEqual(list(Quiz.objects.all()), [remaining])
