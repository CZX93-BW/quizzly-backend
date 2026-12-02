"""Retrieve validated YouTube audio through the installed yt-dlp module."""

import json
import sys

from .media_metadata import MAX_AUDIO_BYTES, validate_metadata
from .media_process import MediaProcessingError, run_media

YTDLP_OPTIONS = [
    "--ignore-config",
    "--no-plugin-dirs",
    "--no-playlist",
    "--no-cache-dir",
    "--no-js-runtimes",
    "--no-remote-components",
    "--socket-timeout",
    "15",
    "--retries",
    "0",
    "--fragment-retries",
    "0",
    "--extractor-retries",
    "0",
    "--no-progress",
    "--no-warnings",
    "--no-part",
    "--fixup",
    "never",
]


def downloader_command(node):
    """Use explicit settings and only locally installed EJS scripts."""
    return (
        [sys.executable, "-m", "yt_dlp"]
        + YTDLP_OPTIONS
        + [
            "--js-runtimes",
            f"node:{node}",
        ]
    )


def read_metadata(url, node, limit):
    """Fetch and validate metadata without downloading video or audio."""
    command = downloader_command(node) + [
        "--format",
        "bestaudio[protocol=https]",
        "--dump-single-json",
        "--skip-download",
        "--",
        url,
    ]
    try:
        info = json.loads(run_media(command, 60))
    except json.JSONDecodeError as error:
        raise MediaProcessingError("Could not read video metadata.") from error
    validate_metadata(info, url, limit)
    return info


def download_audio(url, directory, node, limit):
    """Download the validated format into an isolated temporary directory."""
    info = read_metadata(url, node, limit)
    metadata_path = directory / "metadata.json"
    metadata_path.write_text(json.dumps(info), encoding="utf-8")
    destination = directory / "source.media"
    run_download(node, metadata_path, info["format_id"], destination)
    return destination


def run_download(node, metadata_path, format_id, destination):
    """Execute a size-limited download of the selected audio format."""
    command = downloader_command(node) + [
        "--load-info-json",
        str(metadata_path),
        "--format",
        format_id,
        "--max-filesize",
        str(MAX_AUDIO_BYTES),
        "--output",
        str(destination),
        "--no-simulate",
    ]
    run_media(command, 180)
