"""Validate quiz and question edits in the admin interface."""

from django import forms

from .models import Question, Quiz
from .validators import validate_question_options


class QuizAdminForm(forms.ModelForm):
    """Edit quiz text without changing its ownership or source."""

    class Meta:
        """Expose editable metadata with a single-line title field."""

        model = Quiz
        fields = ["title", "description"]
        widgets = {"title": forms.TextInput(attrs={"size": 80})}


class QuestionAdminForm(forms.ModelForm):
    """Require four options and an exactly matching correct answer."""

    answer = forms.CharField(strip=False)

    class Meta:
        """Limit edits to question content."""

        model = Question
        fields = ["question_title", "question_options", "answer"]
        widgets = {
            "question_title": forms.Textarea(attrs={"rows": 2}),
            "question_options": forms.Textarea(attrs={"rows": 4}),
        }

    def clean_question_options(self):
        """Check options before validating their relationship to the answer."""
        options = self.cleaned_data["question_options"]
        validate_question_options(options)
        return options

    def clean(self):
        """Require the correct answer to match one validated option."""
        cleaned = super().clean()
        options = cleaned.get("question_options")
        answer = cleaned.get("answer")
        if (
            options is not None
            and answer is not None
            and answer not in options
        ):
            self.add_error("answer", "The answer must match an answer option.")
        return cleaned
