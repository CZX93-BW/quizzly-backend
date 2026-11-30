"""Define account data."""

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Store a username-based account with a unique email address."""

    email = models.EmailField(unique=True)
    auth_version = models.PositiveIntegerField(default=0, editable=False)

    def __str__(self):
        """Return the account name for admin and relation displays."""
        return self.username
