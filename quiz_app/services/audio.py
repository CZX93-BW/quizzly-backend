"""Provide temporary mono PCM audio for the transcription workflow."""

import wave
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.exceptions import ValidationError

from .audio_download import download_audio
from .media_metadata import MAX_AUDIO_BYTES, duration_limit, validate_duration
from .media_process import MediaProcessingError, require_executable, run_media
from .video_urls import normalize_youtube_url

FFMPEG_INPUT_OPTIONS = [
    "-nostdin",
    "-hide_banner",
    "-loglevel",
    "error",
    "-protocol_whitelist",
    "file,pipe",
]
PCM_OUTPUT_OPTIONS = [
    "-vn",
    "-ac",
    "1",
    "-ar",
    "16000",
    "-c:a",
    "pcm_s16le",
    "-y",
]


@contextmanager
def prepare_audio(url):
    """Keep temporary audio available only while its consumer uses it."""
    url = normalize_youtube_url(url)
    limit = duration_limit()
    node = require_executable("node")
    ffmpeg = require_executable("ffmpeg")
    with TemporaryDirectory(prefix="quizzly-") as temporary:
        directory = Path(temporary)
        source = download_audio(url, directory, node, limit)
        validate_download(source)
        audio = convert_audio(source, directory / "audio.wav", ffmpeg)
        validate_wave(audio, limit)
        yield audio


def validate_download(source):
    """Reject missing, empty or oversized audio before conversion."""
    if not source.is_file() or source.stat().st_size == 0:
        raise MediaProcessingError("No audio file was downloaded.")
    if source.stat().st_size > MAX_AUDIO_BYTES:
        raise ValidationError("The downloaded audio exceeds 100 MiB.")


def convert_audio(source, destination, ffmpeg):
    """Decode the full local audio stream to mono 16 kHz 16-bit PCM."""
    command = [ffmpeg] + FFMPEG_INPUT_OPTIONS + ["-i", str(source)]
    command += PCM_OUTPUT_OPTIONS + [str(destination)]
    run_media(command, 60)
    return destination


def validate_wave(path, limit):
    """Check the decoded audio format and duration before transcription."""
    try:
        with wave.open(str(path), "rb") as audio:
            validate_wave_parameters(audio, limit)
    except (OSError, EOFError, wave.Error) as error:
        raise MediaProcessingError(
            "Could not read the converted audio."
        ) from error


def validate_wave_parameters(audio, limit):
    """Require nonempty mono PCM audio and recheck its actual duration."""
    if (
        audio.getnchannels() != 1
        or audio.getsampwidth() != 2
        or audio.getframerate() != 16000
        or audio.getnframes() == 0
    ):
        raise MediaProcessingError("The converted audio format is invalid.")
    validate_duration(audio.getnframes() / audio.getframerate(), limit)
