"""Validate media metadata before downloading an audio stream."""

import math
import re

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError

MAX_AUDIO_BYTES = 100 * 1024 * 1024


def duration_limit():
    """Return the configured positive video-duration limit in seconds."""
    limit = settings.QUIZ_MAX_VIDEO_SECONDS
    if type(limit) is not int or limit <= 0:
        raise ImproperlyConfigured("QUIZ_MAX_VIDEO_SECONDS must be positive.")
    return limit


def validate_duration(duration, limit):
    """Reject unknown, invalid and excessive durations without truncation."""
    if (
        type(duration) not in (int, float)
        or not math.isfinite(duration)
        or duration <= 0
    ):
        raise ValidationError("The video duration could not be verified.")
    if duration > limit:
        raise ValidationError(f"Videos must not exceed {limit} seconds.")


def validate_metadata(info, url, limit):
    """Require the requested YouTube video and a downloadable audio format."""
    if not isinstance(info, dict):
        raise ValidationError("Invalid video metadata.")
    if (
        info.get("id") != url[-11:]
        or info.get("extractor_key") != "Youtube"
        or info.get("_type", "video") != "video"
    ):
        raise ValidationError("The source must be one YouTube video.")
    validate_recording(info)
    validate_duration(info.get("duration"), limit)
    validate_audio_format(info)
    validate_reported_size(info.get("filesize"))


def validate_recording(info):
    """Allow ordinary videos and completed live recordings only."""
    if info.get("is_live") or info.get("live_status") not in {
        "not_live",
        "was_live",
    }:
        raise ValidationError("Live or pending videos are not supported.")


def validate_audio_format(info):
    """Exclude video streams and require one concrete audio format ID."""
    format_id = info.get("format_id")
    if (
        info.get("vcodec") != "none"
        or not info.get("acodec")
        or info.get("acodec") == "none"
        or not isinstance(format_id, str)
        or not re.fullmatch(r"[A-Za-z0-9._-]+", format_id)
    ):
        raise ValidationError("No supported audio-only format is available.")


def validate_reported_size(size):
    """Check available size metadata before requesting the audio data."""
    if size is not None and (
        type(size) not in (int, float)
        or not math.isfinite(size)
        or size <= 0
        or size > MAX_AUDIO_BYTES
    ):
        raise ValidationError("The audio size is invalid or exceeds 100 MiB.")
