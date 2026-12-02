"""Provide authenticated quiz reads, metadata updates and deletion."""

from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.viewsets import ModelViewSet

from quiz_app.models import Quiz

from .permissions import IsOwner
from .serializers import QuizSerializer


class QuizViewSet(ModelViewSet):
    """List owned quizzes and protect all individual quiz operations."""

    queryset = Quiz.objects.prefetch_related("questions")
    serializer_class = QuizSerializer
    permission_classes = [IsAuthenticated & IsOwner]
    parser_classes = [JSONParser]
    pagination_class = None
    http_method_names = ["get", "patch", "delete", "head", "options"]

    def get_queryset(self):
        """Filter lists while allowing object checks to return foreign 403s."""
        queryset = super().get_queryset()
        if self.action == "list":
            return queryset.filter(owner=self.request.user)
        return queryset
