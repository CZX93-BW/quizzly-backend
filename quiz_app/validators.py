"""Validate the answer-option structure shared by quiz inputs."""

from django.core.exceptions import ValidationError


def validate_question_options(value):
    """Require four distinct, nonempty strings in their supplied order."""
    if not isinstance(value, list) or len(value) != 4:
        raise ValidationError("Provide exactly four answer options.")
    if any(
        not isinstance(option, str) or not option.strip() for option in value
    ):
        raise ValidationError("Each answer option must be a nonempty string.")
    if len({option.strip() for option in value}) != 4:
        raise ValidationError("Answer options must be distinct.")
