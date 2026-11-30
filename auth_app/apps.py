"""Configure the accounts application."""

from django.apps import AppConfig


class AuthAppConfig(AppConfig):
    """Register the accounts application."""

    default_auto_field = "django.db.models.BigAutoField"
    name = "auth_app"
    verbose_name = "Accounts"
