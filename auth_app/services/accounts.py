"""Persist validated account registrations."""

from django.db import IntegrityError, transaction
from rest_framework.exceptions import ValidationError

from auth_app.models import User


def create_account(validated_data):
    """Create a user and handle uniqueness conflicts during persistence."""
    try:
        with transaction.atomic():
            return User.objects.create_user(**validated_data)
    except IntegrityError as error:
        raise ValidationError(
            {"non_field_errors": ["Username or email already exists."]}
        ) from error
