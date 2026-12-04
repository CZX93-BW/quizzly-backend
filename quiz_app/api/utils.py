"""Translate quiz service failures into documented API responses."""

from django.core.exceptions import ImproperlyConfigured
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import DatabaseError
from rest_framework.exceptions import ValidationError

from quiz_app.services.generated_quiz import QuizGenerationError
from quiz_app.services.media_process import MediaProcessingError
from quiz_app.services.quiz_workflow import create_quiz_from_url

from .diagnostics import log_creation_failure
from .exceptions import QuizCreationFailed

CREATION_FAILURES = (
    ImproperlyConfigured,
    MediaProcessingError,
    QuizGenerationError,
    DatabaseError,
    OSError,
)


def create_quiz_for_user(user, url):
    """Keep client validation separate from internal processing failures."""
    try:
        return create_quiz_from_url(user, url)
    except DjangoValidationError as error:
        raise ValidationError({"url": error.messages}) from None
    except CREATION_FAILURES as error:
        log_creation_failure(error)
        raise QuizCreationFailed() from None
