"""Route quiz collection and detail requests."""

from rest_framework.routers import SimpleRouter

from .views import QuizViewSet

router = SimpleRouter()
router.register("quizzes", QuizViewSet, basename="quiz")
urlpatterns = router.urls
