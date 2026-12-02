"""Provide authenticated quiz lists and individual quiz reads."""

from rest_framework.permissions import IsAuthenticated
from rest_framework.viewsets import ReadOnlyModelViewSet

from quiz_app.models import Quiz

from .permissions import IsOwner
from .serializers import QuizSerializer


class QuizViewSet(ReadOnlyModelViewSet):
    """List owned quizzes and check ownership on individual reads."""

    queryset = Quiz.objects.prefetch_related("questions")
    serializer_class = QuizSerializer
    permission_classes = [IsAuthenticated & IsOwner]
    pagination_class = None
    http_method_names = ["get", "head", "options"]

    def get_queryset(self):
        """Filter lists while allowing object checks to return foreign 403s."""
        queryset = super().get_queryset()
        if self.action == "list":
            return queryset.filter(owner=self.request.user)
        return queryset
