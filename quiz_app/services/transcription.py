"""Transcribe temporary audio locally with the Whisper command-line tool."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured, ValidationError

from .audio import prepare_audio
from .media_process import MediaProcessingError, run_media

WHISPER_OPTIONS = [
    "--device",
    "cpu",
    "--fp16",
    "False",
    "--task",
    "transcribe",
    "--output_format",
    "json",
    "--verbose",
    "False",
    "--threads",
    "4",
]


def transcribe_video(url):
    """Return recognized speech and release the prepared audio afterwards."""
    with prepare_audio(url) as audio:
        return transcribe_audio(audio)


def transcribe_audio(path):
    """Run local inference with isolated output and a process timeout."""
    model, timeout = transcription_settings()
    source = Path(path).resolve()
    if not source.is_file() or source.stat().st_size == 0:
        raise MediaProcessingError("A nonempty audio file is required.")
    with TemporaryDirectory(prefix="quizzly-whisper-") as temporary:
        output = Path(temporary)
        run_media(whisper_command(source, output, model), timeout)
        return read_transcript(output / f"{source.stem}.json")


def transcription_settings():
    """Validate the CPU model selection and positive timeout."""
    model = settings.WHISPER_MODEL
    timeout = settings.WHISPER_TIMEOUT_SECONDS
    if model not in {"tiny", "base", "small"}:
        raise ImproperlyConfigured(
            "WHISPER_MODEL must be tiny, base or small."
        )
    if type(timeout) is not int or timeout <= 0:
        raise ImproperlyConfigured("WHISPER_TIMEOUT_SECONDS must be positive.")
    return model, timeout


def whisper_command(source, output, model):
    """Use the installed Whisper module without calling a hosted API."""
    return (
        [sys.executable, "-m", "whisper"]
        + WHISPER_OPTIONS
        + [
            "--model",
            model,
            "--output_dir",
            str(output),
            str(source),
        ]
    )


def read_transcript(path):
    """Require valid UTF-8 JSON even when Whisper exits successfully."""
    try:
        result = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as error:
        raise MediaProcessingError("Could not read the transcript.") from error
    return transcript_text(result)


def transcript_text(result):
    """Return all recognized text and reject empty or malformed output."""
    if not isinstance(result, dict) or not isinstance(result.get("text"), str):
        raise MediaProcessingError("The transcript result is invalid.")
    text = result["text"].strip()
    if not text:
        raise ValidationError("No speech could be transcribed from the audio.")
    return text
