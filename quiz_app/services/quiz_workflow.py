"""Connect media processing, quiz generation and atomic persistence."""

from .gemini import generate_quiz
from .gemini_budget import check_gemini_budget
from .gemini_config import gemini_options
from .quiz_creation import save_generated_quiz
from .transcription import transcribe_video
from .video_urls import normalize_youtube_url


def create_quiz_from_url(owner, url):
    """Finish external processing before opening the storage transaction."""
    video_url = normalize_youtube_url(url)
    gemini_options()
    check_gemini_budget()
    transcript = transcribe_video(video_url)
    payload = generate_quiz(transcript)
    return save_generated_quiz(owner, video_url, payload)
