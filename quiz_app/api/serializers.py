"""Serialize owned quizzes and their ordered question content."""

from rest_framework import serializers

from quiz_app.models import Question, Quiz


class QuestionSerializer(serializers.ModelSerializer):
    """Expose question content and the correct answer for the quiz player."""

    class Meta:
        """Keep internal positions and timestamps out of read responses."""

        model = Question
        fields = ["id", "question_title", "question_options", "answer"]
        read_only_fields = fields


class QuizSerializer(serializers.ModelSerializer):
    """Return quiz metadata and nested questions without ownership data."""

    questions = QuestionSerializer(many=True, read_only=True)

    class Meta:
        """Declare the documented response fields in their display order."""

        model = Quiz
        fields = [
            "id",
            "title",
            "description",
            "created_at",
            "updated_at",
            "video_url",
            "questions",
        ]
        read_only_fields = fields
