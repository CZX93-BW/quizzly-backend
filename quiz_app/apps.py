"""Configure the quizzes application."""

from django.apps import AppConfig


class QuizAppConfig(AppConfig):
    """Register the quizzes application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "quiz_app"
    verbose_name = "Quizzes"
