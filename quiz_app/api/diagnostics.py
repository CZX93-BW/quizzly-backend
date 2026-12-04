"""Log fixed processing categories without raw exceptions or user content."""

import logging
import re

from django.core.exceptions import ImproperlyConfigured
from django.db import DatabaseError

from quiz_app.services.gemini import SAFE_API_STATUSES
from quiz_app.services.generated_quiz import QuizGenerationError
from quiz_app.services.media_process import MediaProcessingError

logger = logging.getLogger("quiz_app.creation")
API_ERROR = re.compile(
    r"Gemini API request failed \(HTTP (?:[1-5][0-9]{2}|unknown), "
    r"([A-Z_]+)\)\."
)
GENERATION_MESSAGES = frozenset(
    {
        "The Gemini request timed out.",
        "The Gemini network request failed.",
        "Gemini request or response data is invalid.",
        "Gemini did not return a complete quiz.",
        "A nonempty transcript is required.",
        "The transcript exceeds the local limit.",
        "The generated quiz response is invalid.",
        "The generated quiz is not valid JSON.",
        "The generated quiz needs ten questions.",
        "The generated quiz fields are invalid.",
        "Generated text must not be empty.",
        "The answer must match an answer option.",
        "Generated answer options are invalid.",
        "The local Gemini daily budget is exhausted.",
        "The local Gemini budget is unavailable.",
    }
)
MEDIA_MESSAGES = frozenset(
    {
        "Media processing timed out.",
        "Media processing failed.",
        "A nonempty audio file is required.",
        "Could not read the transcript.",
        "The transcript result is invalid.",
        "Required tool is missing: ffmpeg.",
        "Required tool is missing: ffprobe.",
        "Required tool is missing: node.",
    }
)
FAILURE_CATEGORIES = (
    (ImproperlyConfigured, "Local configuration is invalid."),
    (DatabaseError, "Quiz storage failed."),
    (OSError, "Local filesystem operation failed."),
)


def log_creation_failure(error):
    """Write one safe diagnostic without traceback or exception chaining."""
    logger.warning("Quiz creation failed: %s", failure_detail(error))


def failure_detail(error):
    """Allow known service messages and classify all other failures."""
    if isinstance(error, QuizGenerationError):
        return generation_detail(error)
    if isinstance(error, MediaProcessingError):
        message = str(error)
        return (
            message
            if message in MEDIA_MESSAGES
            else "Media processing failed."
        )
    for kind, detail in FAILURE_CATEGORIES:
        if isinstance(error, kind):
            return detail
    return "Internal processing failed."


def generation_detail(error):
    """Accept only exact local messages and sanitized provider statuses."""
    message = str(error)
    if message in GENERATION_MESSAGES:
        return message
    match = API_ERROR.fullmatch(message)
    if match and match.group(1) in SAFE_API_STATUSES:
        return message
    return "Quiz generation failed."
