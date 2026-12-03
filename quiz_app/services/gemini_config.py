"""Validate Gemini configuration and input before reserving requests."""

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

from .generated_quiz import QuizGenerationError


def gemini_options():
    """Return validated provider credentials and local request limits."""
    return {
        "api_key": required_setting("GEMINI_API_KEY"),
        "model": required_setting("GEMINI_MODEL"),
        "timeout": positive_setting("GEMINI_TIMEOUT_SECONDS") * 1000,
        "max_chars": positive_setting("GEMINI_MAX_TRANSCRIPT_CHARS"),
    }


def required_setting(name):
    """Require configured text without including its value in errors."""
    value = getattr(settings, name)
    if not isinstance(value, str) or not value.strip():
        raise ImproperlyConfigured(f"Set {name} in your local .env file.")
    return value.strip()


def positive_setting(name):
    """Reject noninteger and nonpositive local processing limits."""
    value = getattr(settings, name)
    if type(value) is not int or value <= 0:
        raise ImproperlyConfigured(f"{name} must be a positive integer.")
    return value


def validated_transcript(text, max_chars):
    """Reject empty or oversized transcripts rather than truncating them."""
    if not isinstance(text, str) or not text.strip():
        raise QuizGenerationError("A nonempty transcript is required.")
    text = text.strip()
    if len(text) > max_chars:
        raise QuizGenerationError("The transcript exceeds the local limit.")
    return text
