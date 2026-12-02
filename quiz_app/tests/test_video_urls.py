"""Validate YouTube inputs without contacting external services."""

from django.core.exceptions import ValidationError
from django.test import SimpleTestCase

from quiz_app.api.serializers import QuizCreateSerializer
from quiz_app.services.video_urls import normalize_youtube_url

VIDEO_ID = "aB_12-cD345"
CANONICAL = f"https://www.youtube.com/watch?v={VIDEO_ID}"


class YouTubeUrlTests(SimpleTestCase):
    """Normalize individual videos while excluding unrelated URL targets."""

    def test_supported_video_links_share_one_canonical_url(self):
        """Support watch, share, mobile, Shorts, embed and live-page URLs."""
        urls = [
            CANONICAL,
            f"http://youtube.com/watch?v={VIDEO_ID}",
            f"https://WWW.YOUTUBE.COM/watch?v={VIDEO_ID}",
            f"https://m.youtube.com/watch?v={VIDEO_ID}",
            f"https://youtu.be/{VIDEO_ID}?si=share-token",
            f"https://www.youtube.com/shorts/{VIDEO_ID}",
            f"https://www.youtube.com/embed/{VIDEO_ID}",
            f"https://www.youtube.com/live/{VIDEO_ID}",
            f"  {CANONICAL}  ",
        ]
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(normalize_youtube_url(url), CANONICAL)

    def test_watch_links_discard_playlist_tracking_and_time_parameters(self):
        """Keep one video and remove playlist and playback context."""
        url = f"{CANONICAL}&list=PL123&index=3&t=60#chapter"
        self.assertEqual(normalize_youtube_url(url), CANONICAL)

    def test_rejects_non_video_targets_and_ambiguous_ids(self):
        """Reject playlists, channels, incomplete IDs and multiple videos."""
        urls = [
            "https://www.youtube.com/playlist?list=PL123",
            "https://www.youtube.com/@channel",
            "https://www.youtube.com/watch",
            "https://www.youtube.com/watch?v=",
            "https://www.youtube.com/watch?v=short",
            f"{CANONICAL}x",
            f"{CANONICAL}&v={VIDEO_ID}",
            f"{CANONICAL}&v=",
            f"https://youtu.be/{VIDEO_ID}/extra",
            f"https://www.youtube.com/shorts/{VIDEO_ID}/extra",
            "https://www.youtube.com/watch?v=abcdefghij!",
        ]
        for url in urls:
            with self.subTest(url=url), self.assertRaises(ValidationError):
                normalize_youtube_url(url)

    def test_rejects_foreign_hosts_credentials_ports_and_invalid_schemes(self):
        """Reject unrelated targets and embedded credentials or ports."""
        urls = [
            f"https://youtube.com.evil.test/watch?v={VIDEO_ID}",
            f"https://evil.test/?url={CANONICAL}",
            f"https://youtube.com@evil.test/watch?v={VIDEO_ID}",
            f"https://user:pass@youtube.com/watch?v={VIDEO_ID}",
            f"https://@youtube.com/watch?v={VIDEO_ID}",
            f"https://youtube.com:443/watch?v={VIDEO_ID}",
            f"https://youtube.com:invalid/watch?v={VIDEO_ID}",
            f"https://youtube.com:99999/watch?v={VIDEO_ID}",
            f"ftp://youtube.com/watch?v={VIDEO_ID}",
            f"//youtube.com/watch?v={VIDEO_ID}",
            f"https://127.0.0.1/watch?v={VIDEO_ID}",
            "https://[broken/watch?v=abcdefghijk",
            "file:///C:/audio.mp3",
        ]
        for url in urls:
            with self.subTest(url=url), self.assertRaises(ValidationError):
                normalize_youtube_url(url)

    def test_rejects_invalid_input_types_lengths_and_control_characters(self):
        """Reject inputs that URL parsing could silently alter."""
        values = [
            None,
            42,
            [],
            {},
            "",
            "   ",
            "x" * 2049,
            CANONICAL + "&x=" + "a" * 2048,
            CANONICAL.replace("youtube", "you\ntube"),
            CANONICAL.replace("watch", "wat\tch"),
            CANONICAL + "\x00",
            CANONICAL + "\x7f",
            CANONICAL.replace("youtube", "you tube"),
        ]
        for value in values:
            with self.subTest(value=value), self.assertRaises(ValidationError):
                normalize_youtube_url(value)


class QuizCreateInputTests(SimpleTestCase):
    """Validate the documented URL field before processing a video."""

    def test_serializer_returns_normalized_video_url(self):
        """Use a canonical URL as the processing and persistence input."""
        serializer = QuizCreateSerializer(
            data={"url": f"https://youtu.be/{VIDEO_ID}?t=30"}
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data, {"url": CANONICAL})

    def test_invalid_input_is_reported_under_url(self):
        """Expose missing, blank, malformed and oversized input errors."""
        for data in (
            {},
            {"url": None},
            {"url": ""},
            {"url": "bad"},
            {"url": "x" * 2049},
            {"url": {}},
            {"url": 42},
        ):
            with self.subTest(data=data):
                serializer = QuizCreateSerializer(data=data)
                self.assertFalse(serializer.is_valid())
                self.assertIn("url", serializer.errors)

    def test_request_cannot_supply_generated_content_or_owner(self):
        """Restrict validated creation input to the source URL."""
        serializer = QuizCreateSerializer(
            data={
                "url": CANONICAL,
                "owner": 123,
                "title": "Injected",
                "questions": [],
            }
        )
        self.assertTrue(serializer.is_valid(), serializer.errors)
        self.assertEqual(serializer.validated_data, {"url": CANONICAL})
