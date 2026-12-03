"""Validate complete generated quiz content before persistence."""

import json

from django.core.exceptions import ValidationError

from quiz_app.validators import validate_question_options

from .quiz_schema import QUESTION_SCHEMA, QUIZ_RESPONSE_SCHEMA

QUIZ_FIELDS = set(QUIZ_RESPONSE_SCHEMA["required"])
QUESTION_FIELDS = set(QUESTION_SCHEMA["required"])


class QuizGenerationError(RuntimeError):
    """Report unusable generation output without exposing the raw response."""


def parse_generated_quiz(text):
    """Decode a plain JSON response and validate the complete quiz."""
    if not isinstance(text, str):
        raise QuizGenerationError("The generated quiz response is invalid.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        raise QuizGenerationError(
            "The generated quiz is not valid JSON."
        ) from error
    return validate_generated_quiz(data)


def validate_generated_quiz(data):
    """Return normalized content with exactly ten validated questions."""
    validate_fields(data, QUIZ_FIELDS)
    questions = data["questions"]
    if not isinstance(questions, list) or len(questions) != 10:
        raise QuizGenerationError("The generated quiz needs ten questions.")
    return {
        "title": normalized_text(data["title"]),
        "description": normalized_text(data["description"]),
        "questions": [validated_question(question) for question in questions],
    }


def validate_fields(data, expected):
    """Reject non-objects, missing fields and unexpected generated fields."""
    if not isinstance(data, dict) or set(data) != expected:
        raise QuizGenerationError("The generated quiz fields are invalid.")


def normalized_text(value):
    """Require text and remove only surrounding whitespace."""
    if not isinstance(value, str) or not value.strip():
        raise QuizGenerationError("Generated text must not be empty.")
    return value.strip()


def validated_question(data):
    """Normalize one question and require its answer to match an option."""
    validate_fields(data, QUESTION_FIELDS)
    options = validated_options(data["question_options"])
    answer = normalized_text(data["answer"])
    if answer not in options:
        raise QuizGenerationError("The answer must match an answer option.")
    return {
        "question_title": normalized_text(data["question_title"]),
        "question_options": options,
        "answer": answer,
    }


def validated_options(options):
    """Apply the shared four-option validation before normalizing strings."""
    try:
        validate_question_options(options)
    except ValidationError as error:
        raise QuizGenerationError(
            "Generated answer options are invalid."
        ) from error
    return [option.strip() for option in options]
