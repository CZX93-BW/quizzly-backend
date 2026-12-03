"""Validate and persist synthetic generated quizzes without AI requests."""

import copy
import json
from unittest.mock import patch

from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.test import SimpleTestCase, TestCase

from auth_app.models import User
from quiz_app.models import Question, Quiz
from quiz_app.services.generated_quiz import (
    QuizGenerationError,
    parse_generated_quiz,
    validate_generated_quiz,
)
from quiz_app.services.quiz_creation import save_generated_quiz


def quiz_payload():
    """Return a complete synthetic quiz suitable for offline tests."""
    return {
        "title": "Python Grundlagen",
        "description": "Ein Testquiz.",
        "questions": [
            {
                "question_title": f"Testfrage {number}",
                "question_options": ["A", "B", "C", "D"],
                "answer": "A",
            }
            for number in range(1, 11)
        ],
    }


class GeneratedQuizValidationTests(SimpleTestCase):
    """Require strict generated content before any database writes."""

    def setUp(self):
        """Create independent response data for every test."""
        self.payload = quiz_payload()

    def test_valid_json_returns_complete_quiz(self):
        """Accept only the expected quiz fields and preserve question order."""
        self.assertEqual(
            parse_generated_quiz(json.dumps(self.payload)), self.payload
        )

    def test_whitespace_is_normalized_without_mutating_input(self):
        """Keep options and answers consistent while trimming outer spaces."""
        self.payload["title"] = "  Titel  "
        self.payload["description"] = "  Beschreibung  "
        question = self.payload["questions"][0]
        question.update(
            {
                "question_title": " Frage ",
                "question_options": [" A ", " B ", "C", "D"],
                "answer": " A ",
            }
        )
        original = copy.deepcopy(self.payload)
        result = validate_generated_quiz(self.payload)
        self.assertEqual(self.payload, original)
        self.assertEqual(result["title"], "Titel")
        self.assertEqual(result["description"], "Beschreibung")
        self.assertEqual(
            result["questions"][0],
            {
                "question_title": "Frage",
                "question_options": ["A", "B", "C", "D"],
                "answer": "A",
            },
        )

    def test_invalid_json_and_non_text_responses_are_rejected(self):
        """Reject absent, incomplete, fenced or otherwise malformed JSON."""
        values = (None, {}, 42, "", "{", "```json\n{}\n```", "{} trailing")
        for value in values:
            with (
                self.subTest(value=value),
                self.assertRaises(QuizGenerationError),
            ):
                parse_generated_quiz(value)

    def test_top_level_structure_and_keys_are_strict(self):
        """Reject missing required content and unexpected generated fields."""
        cases = [[], None, "quiz", dict(self.payload, owner=1)]
        for key in self.payload:
            incomplete = self.payload.copy()
            incomplete.pop(key)
            cases.append(incomplete)
        for data in cases:
            with (
                self.subTest(data=data),
                self.assertRaises(QuizGenerationError),
            ):
                validate_generated_quiz(data)

    def test_quiz_text_must_be_nonempty_strings(self):
        """Do not coerce numbers, booleans or containers into quiz text."""
        for field in ("title", "description"):
            for value in (None, "", "  ", 42, True, [], {}):
                data = dict(self.payload, **{field: value})
                with (
                    self.subTest(field=field, value=value),
                    self.assertRaises(QuizGenerationError),
                ):
                    validate_generated_quiz(data)

    def test_exactly_ten_questions_are_required(self):
        """Reject both incomplete and oversized question collections."""
        for questions in (
            None,
            {},
            "questions",
            [],
            self.payload["questions"][:9],
            self.payload["questions"] + self.payload["questions"][:1],
        ):
            with (
                self.subTest(questions=questions),
                self.assertRaises(QuizGenerationError),
            ):
                validate_generated_quiz(
                    dict(self.payload, questions=questions)
                )

    def test_question_structure_and_text_are_validated(self):
        """Require explicit question fields and nonempty question text."""
        original = self.payload["questions"][0]
        cases = [
            None,
            [],
            dict(original, id=1),
            dict(original, question_title=" "),
            dict(original, question_title=42),
            dict(original, answer=None),
        ]
        for key in original:
            incomplete = original.copy()
            incomplete.pop(key)
            cases.append(incomplete)
        for question in cases:
            data = copy.deepcopy(self.payload)
            data["questions"][0] = question
            with (
                self.subTest(question=question),
                self.assertRaises(QuizGenerationError),
            ):
                validate_generated_quiz(data)

    def test_options_are_four_distinct_nonempty_strings(self):
        """Apply the shared answer-option rules to every generated question."""
        cases = [
            None,
            {},
            "ABCD",
            ["A", "B", "C"],
            ["A", "B", "C", "D", "E"],
            ["A", "B", "C", " "],
            ["A", "B", "C", 4],
            ["A", "B", "C", "A"],
            [" A ", "A", "C", "D"],
        ]
        for options in cases:
            data = copy.deepcopy(self.payload)
            data["questions"][0]["question_options"] = options
            with (
                self.subTest(options=options),
                self.assertRaises(QuizGenerationError),
            ):
                validate_generated_quiz(data)

    def test_correct_answer_must_match_an_option(self):
        """Reject answer labels absent from the returned answer choices."""
        self.payload["questions"][0]["answer"] = "Unknown"
        with self.assertRaises(QuizGenerationError):
            validate_generated_quiz(self.payload)


class GeneratedQuizPersistenceTests(TestCase):
    """Save complete validated quizzes or roll back all new records."""

    @classmethod
    def setUpTestData(cls):
        """Create one owner without invoking any generation service."""
        cls.owner = User.objects.create_user(
            username="owner", email="owner@example.test"
        )

    def test_save_creates_owned_quiz_and_ten_ordered_questions(self):
        """Assign ownership and question positions in the backend."""
        payload = quiz_payload()
        quiz = save_generated_quiz(
            self.owner, "https://youtu.be/aB_12-cD345", payload
        )
        self.assertEqual(quiz.owner_id, self.owner.pk)
        self.assertEqual(quiz.title, payload["title"])
        self.assertEqual(quiz.description, payload["description"])
        self.assertEqual(
            quiz.video_url, "https://www.youtube.com/watch?v=aB_12-cD345"
        )
        self.assertIsNotNone(quiz.created_at)
        self.assertEqual(
            list(quiz.questions.values_list("position", flat=True)),
            list(range(1, 11)),
        )
        for question, expected in zip(
            quiz.questions.all(), payload["questions"]
        ):
            self.assertEqual(
                question.question_title, expected["question_title"]
            )
            self.assertEqual(
                question.question_options, expected["question_options"]
            )
            self.assertEqual(question.answer, expected["answer"])
            self.assertIsNotNone(question.created_at)

    def test_invalid_content_never_creates_partial_quiz(self):
        """Validate the final question before creating any quiz records."""
        payload = quiz_payload()
        payload["questions"][-1]["answer"] = "Unknown"
        with self.assertRaises(QuizGenerationError):
            save_generated_quiz(
                self.owner, "https://youtu.be/aB_12-cD345", payload
            )
        self.assertFalse(Quiz.objects.exists())
        self.assertFalse(Question.objects.exists())

    def test_invalid_source_never_creates_quiz(self):
        """Keep stored source URLs within the supported YouTube contract."""
        with self.assertRaises(ValidationError):
            save_generated_quiz(
                self.owner, "https://example.test", quiz_payload()
            )
        self.assertFalse(Quiz.objects.exists())
        self.assertFalse(Question.objects.exists())

    def test_question_write_failure_rolls_back_new_quiz(self):
        """Preserve existing data and remove partial inserts on failure."""
        existing = save_generated_quiz(
            self.owner, "https://youtu.be/aB_12-cD345", quiz_payload()
        )
        with patch(
            "quiz_app.services.quiz_creation.Question.objects.bulk_create",
            side_effect=self.fail_after_question_insert,
        ):
            with self.assertRaises(IntegrityError):
                save_generated_quiz(
                    self.owner, "https://youtu.be/aB_12-cD345", quiz_payload()
                )
        self.assertEqual(
            list(Quiz.objects.values_list("id", flat=True)), [existing.pk]
        )
        self.assertEqual(Question.objects.count(), 10)

    def fail_after_question_insert(self, questions):
        """Simulate a database error after one question has been written."""
        questions[0].save()
        raise IntegrityError("write failed")
