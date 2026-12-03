"""Provide authenticated quiz creation, reads, updates and deletion."""

from rest_framework import status
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.viewsets import ModelViewSet

from quiz_app.models import Quiz

from .permissions import IsOwner
from .serializers import (
    CreatedQuizSerializer,
    QuizCreateSerializer,
    QuizSerializer,
)
from .utils import create_quiz_for_user


class QuizViewSet(ModelViewSet):
    """Assign new quizzes to their caller and protect existing quiz data."""

    queryset = Quiz.objects.prefetch_related("questions")
    serializer_class = QuizSerializer
    permission_classes = [IsAuthenticated & IsOwner]
    parser_classes = [JSONParser]
    pagination_class = None
    http_method_names = ["get", "post", "patch", "delete", "head", "options"]

    def get_queryset(self):
        """Filter lists while allowing object checks to return foreign 403s."""
        queryset = super().get_queryset()
        if self.action == "list":
            return queryset.filter(owner=self.request.user)
        return queryset

    def get_serializer_class(self):
        """Accept only the source URL when creating a quiz."""
        if self.action == "create":
            return QuizCreateSerializer
        return super().get_serializer_class()

    def create(self, request, *args, **kwargs):
        """Return the complete quiz after generation and storage finish."""
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quiz = create_quiz_for_user(
            request.user, serializer.validated_data["url"]
        )
        result = CreatedQuizSerializer(
            quiz, context=self.get_serializer_context()
        )
        return Response(result.data, status=status.HTTP_201_CREATED)
