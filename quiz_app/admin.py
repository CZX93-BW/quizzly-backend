"""Provide content editing for existing quizzes and questions."""

from django.contrib import admin

from .forms import QuestionAdminForm, QuizAdminForm
from .models import Question, Quiz


class EditOnlyAdminMixin:
    """Prevent incomplete quizzes and structural changes in admin."""

    def has_add_permission(self, request, obj=None):
        """Reserve record creation for the quiz creation workflow."""
        return False

    def has_delete_permission(self, request, obj=None):
        """Prevent partial quiz deletion through admin forms or actions."""
        return False


class QuestionInline(EditOnlyAdminMixin, admin.StackedInline):
    """Edit existing question content inside its quiz."""

    model = Question
    form = QuestionAdminForm
    extra = 0
    can_delete = False
    show_change_link = True
    fields = ["position", "question_title", "question_options", "answer"]
    readonly_fields = ["position"]


@admin.register(Quiz)
class QuizAdmin(EditOnlyAdminMixin, admin.ModelAdmin):
    """Edit quiz metadata and its existing questions."""

    form = QuizAdminForm
    list_display = ["title", "owner", "created_at"]
    list_select_related = ["owner"]
    search_fields = ["title", "owner__username"]
    fields = [
        "owner",
        "title",
        "description",
        "video_url",
        "created_at",
        "updated_at",
    ]
    readonly_fields = ["owner", "video_url", "created_at", "updated_at"]
    inlines = [QuestionInline]


@admin.register(Question)
class QuestionAdmin(EditOnlyAdminMixin, admin.ModelAdmin):
    """Provide a separate editing screen for each question."""

    form = QuestionAdminForm
    list_display = ["question_title", "quiz", "position"]
    list_select_related = ["quiz"]
    search_fields = ["question_title", "quiz__title"]
    fields = [
        "quiz",
        "position",
        "question_title",
        "question_options",
        "answer",
        "created_at",
        "updated_at",
    ]
    readonly_fields = ["quiz", "position", "created_at", "updated_at"]
