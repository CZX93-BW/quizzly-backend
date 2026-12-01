"""Validate passwords using the provided frontend rules."""

import re

from django.core.exceptions import ValidationError


class FrontendPasswordValidator:
    """Require six characters, ASCII letters of both cases and a digit."""

    message = (
        "Use at least six characters, including an uppercase letter, "
        "a lowercase letter and a digit."
    )

    def validate(self, password, user=None):
        """Reject passwords that do not match the frontend expression."""
        pattern = (
            r"(?=.*[a-z])(?=.*[A-Z])(?=.*[0-9])"
            r"[^\r\n\u2028\u2029]{6,}"
        )
        if re.fullmatch(pattern, password) is None:
            raise ValidationError(self.message, code="password_requirements")

    def get_help_text(self):
        """Describe the policy in management commands and admin forms."""
        return self.message
