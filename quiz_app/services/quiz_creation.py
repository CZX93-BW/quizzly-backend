"""Persist validated generated quizzes as one database operation."""

from django.db import transaction

from quiz_app.models import Question, Quiz

from .generated_quiz import validate_generated_quiz
from .video_urls import normalize_youtube_url


@transaction.atomic
def save_generated_quiz(owner, video_url, payload):
    """Save all questions or roll back the quiz when any write fails."""
    data = validate_generated_quiz(payload)
    quiz = Quiz.objects.create(
        owner=owner,
        video_url=normalize_youtube_url(video_url),
        title=data["title"],
        description=data["description"],
    )
    questions = [
        Question(quiz=quiz, position=position, **question)
        for position, question in enumerate(data["questions"], start=1)
    ]
    Question.objects.bulk_create(questions)
    return quiz
