"""Run media executables with controlled errors and process timeouts."""

import shutil
import subprocess

PROCESS_OPTIONS = {
    "capture_output": True,
    "text": True,
    "encoding": "utf-8",
    "errors": "replace",
    "check": True,
    "shell": False,
    "stdin": subprocess.DEVNULL,
}


class MediaProcessingError(RuntimeError):
    """Report a tool or media-processing failure without raw tool output."""


def require_executable(name):
    """Resolve required tools before starting external media requests."""
    executable = shutil.which(name)
    if not executable:
        raise MediaProcessingError(f"Required tool is missing: {name}.")
    return executable


def run_media(command, timeout):
    """Execute arguments directly and bound the primary process runtime."""
    try:
        result = subprocess.run(command, timeout=timeout, **PROCESS_OPTIONS)
    except subprocess.TimeoutExpired as error:
        raise MediaProcessingError("Media processing timed out.") from error
    except (OSError, subprocess.CalledProcessError) as error:
        raise MediaProcessingError("Media processing failed.") from error
    return result.stdout
