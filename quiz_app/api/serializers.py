"""Serialize quiz content and validate editable quiz metadata."""

from rest_framework import serializers

from quiz_app.models import Question, Quiz
from quiz_app.services.video_urls import normalize_youtube_url


class QuizCreateSerializer(serializers.Serializer):
    """Validate the source URL for the generation workflow."""

    url = serializers.CharField(max_length=2048)

    def validate_url(self, value):
        """Normalize supported YouTube links before external processing."""
        return normalize_youtube_url(value)


class QuestionSerializer(serializers.ModelSerializer):
    """Expose question content and the correct answer for the quiz player."""

    class Meta:
        """Keep internal positions and timestamps out of read responses."""

        model = Question
        fields = ["id", "question_title", "question_options", "answer"]
        read_only_fields = fields


class QuizSerializer(serializers.ModelSerializer):
    """Expose quiz content while allowing title and description changes."""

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
        read_only_fields = [
            "id",
            "created_at",
            "updated_at",
            "video_url",
            "questions",
        ]


class CreatedQuestionSerializer(QuestionSerializer):
    """Include question timestamps in the documented creation response."""

    class Meta(QuestionSerializer.Meta):
        """Extend read fields without changing existing GET responses."""

        fields = QuestionSerializer.Meta.fields + ["created_at", "updated_at"]
        read_only_fields = fields


class CreatedQuizSerializer(QuizSerializer):
    """Expose the complete newly created quiz and its question timestamps."""

    questions = CreatedQuestionSerializer(many=True, read_only=True)
