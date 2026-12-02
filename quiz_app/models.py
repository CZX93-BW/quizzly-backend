"""Store owned quizzes and their ordered questions."""

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from .validators import validate_question_options


class Quiz(models.Model):
    """Store quiz metadata and its source video URL."""

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="quizzes",
    )
    title = models.TextField()
    description = models.TextField(blank=True)
    video_url = models.URLField(max_length=2048)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Show the newest quizzes first with a stable tie-breaker."""

        ordering = ["-created_at", "-id"]
        verbose_name_plural = "quizzes"

    def __str__(self):
        """Display the quiz title in admin and related-object selectors."""
        return self.title


class Question(models.Model):
    """Store one ordered question and its correct answer text."""

    quiz = models.ForeignKey(
        Quiz, on_delete=models.CASCADE, related_name="questions"
    )
    position = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(10)]
    )
    question_title = models.TextField()
    question_options = models.JSONField(validators=[validate_question_options])
    answer = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        """Keep positions unique per quiz and within one through ten."""

        ordering = ["position"]
        constraints = [
            models.UniqueConstraint(
                fields=["quiz", "position"],
                name="question_unique_quiz_position",
            ),
            models.CheckConstraint(
                condition=models.Q(position__gte=1, position__lte=10),
                name="question_position_between_1_10",
            ),
        ]

    def __str__(self):
        """Display the question text in the admin interface."""
        return self.question_title
