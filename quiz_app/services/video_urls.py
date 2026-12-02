"""Normalize individual YouTube URLs before media processing."""

import re
from urllib.parse import parse_qs, urlsplit

from django.core.exceptions import ValidationError

YOUTUBE_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
INVALID_URL = "Provide a valid YouTube URL for one video."


def normalize_youtube_url(value):
    """Return a canonical watch URL without playlist or tracking context."""
    parsed = parse_video_url(value)
    video_id = extract_video_id(parsed)
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise ValidationError(INVALID_URL)
    return f"https://www.youtube.com/watch?v={video_id}"


def parse_video_url(value):
    """Parse bounded text and require a supported scheme and exact host."""
    value = validate_url_text(value)
    try:
        parsed = urlsplit(value)
    except ValueError as error:
        raise ValidationError(INVALID_URL) from error
    if (
        parsed.scheme not in {"http", "https"}
        or parsed.netloc.lower() not in YOUTUBE_HOSTS
    ):
        raise ValidationError(INVALID_URL)
    return parsed


def validate_url_text(value):
    """Reject non-text input and characters silently removed by parsers."""
    if not isinstance(value, str) or not value.strip() or len(value) > 2048:
        raise ValidationError(INVALID_URL)
    value = value.strip()
    if any(ord(char) < 33 or ord(char) == 127 for char in value):
        raise ValidationError(INVALID_URL)
    return value


def extract_video_id(parsed):
    """Accept only known individual-video paths and unambiguous watch IDs."""
    if parsed.netloc.lower() == "youtu.be":
        return parsed.path.removeprefix("/")
    if parsed.path == "/watch":
        values = parse_qs(parsed.query, keep_blank_values=True).get("v", [])
        return values[0] if len(values) == 1 else ""
    parts = parsed.path.split("/")
    if len(parts) == 3 and parts[1] in {"shorts", "embed", "live"}:
        return parts[2]
    return ""
