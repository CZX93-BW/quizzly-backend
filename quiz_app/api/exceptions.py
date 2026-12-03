"""Define stable API errors for failures during quiz creation."""

from rest_framework.exceptions import APIException


class QuizCreationFailed(APIException):
    """Hide provider diagnostics and local paths from API clients."""

    status_code = 500
    default_detail = "Quiz creation failed. Please try again later."
    default_code = "quiz_creation_failed"
