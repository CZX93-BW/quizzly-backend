"""Verify local transcription without loading or downloading Whisper models."""

import json
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.test import SimpleTestCase, override_settings

from quiz_app.services.media_process import MediaProcessingError
from quiz_app.services.transcription import transcribe_audio, transcribe_video


@override_settings(WHISPER_MODEL="base", WHISPER_TIMEOUT_SECONDS=900)
class TranscriptionTests(SimpleTestCase):
    """Test CLI configuration, transcript validation and temporary cleanup."""

    def setUp(self):
        """Prepare isolated input and replace the external Whisper process."""
        self.temporary = TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.source = Path(self.temporary.name) / "audio.wav"
        self.source.write_bytes(b"mock input")
        self.output_directory = None
        self.payload = {
            "text": "  Ein deutscher Beispielsatz.  ",
            "language": "de",
        }
        self.output_bytes = None
        self.skip_output = False
        self.error = None
        self.process = patch(
            "quiz_app.services.media_process.subprocess.run",
            side_effect=self.fake_whisper,
        ).start()
        self.addCleanup(patch.stopall)

    def fake_whisper(self, command, **kwargs):
        """Write controlled output without importing Whisper or PyTorch."""
        self.output_directory = Path(
            command[command.index("--output_dir") + 1]
        )
        target = self.output_directory / "audio.json"
        if not self.skip_output:
            data = self.output_bytes
            if data is None:
                data = json.dumps(self.payload).encode("utf-8")
            target.write_bytes(data)
        if self.error:
            raise self.error
        return subprocess.CompletedProcess(command, 0, "")

    def test_returns_complete_trimmed_text_and_removes_output(self):
        """Return the transcript while leaving the caller's audio untouched."""
        self.assertEqual(
            transcribe_audio(self.source), "Ein deutscher Beispielsatz."
        )
        self.assertTrue(self.source.exists())
        self.assertFalse(self.output_directory.exists())

    def test_uses_cpu_transcription_with_language_detection(self):
        """Use local multilingual inference and avoid forced translation."""
        transcribe_audio(self.source)
        command = self.process.call_args.args[0]
        self.assertEqual(command[:3], [sys.executable, "-m", "whisper"])
        self.assertIn(str(self.source.resolve()), command)
        for option, expected in (
            ("--model", "base"),
            ("--device", "cpu"),
            ("--fp16", "False"),
            ("--task", "transcribe"),
            ("--output_format", "json"),
            ("--verbose", "False"),
            ("--threads", "4"),
        ):
            with self.subTest(option=option):
                self.assertEqual(command[command.index(option) + 1], expected)
        self.assertNotIn("--language", command)
        self.assertEqual(self.process.call_args.kwargs["timeout"], 900)
        self.assertFalse(self.process.call_args.kwargs["shell"])

    @override_settings(WHISPER_MODEL="small", WHISPER_TIMEOUT_SECONDS=1200)
    def test_model_and_timeout_can_be_configured(self):
        """Use the configured multilingual model and process deadline."""
        transcribe_audio(self.source)
        command = self.process.call_args.args[0]
        self.assertEqual(command[command.index("--model") + 1], "small")
        self.assertEqual(self.process.call_args.kwargs["timeout"], 1200)

    def test_invalid_configuration_prevents_process_start(self):
        """Reject unsupported models and nonpositive or noninteger timeouts."""
        cases = [
            {"WHISPER_MODEL": "base.en"},
            {"WHISPER_MODEL": "unknown"},
            {"WHISPER_TIMEOUT_SECONDS": 0},
            {"WHISPER_TIMEOUT_SECONDS": -1},
            {"WHISPER_TIMEOUT_SECONDS": True},
            {"WHISPER_TIMEOUT_SECONDS": "900"},
        ]
        for configuration in cases:
            with (
                self.subTest(configuration=configuration),
                override_settings(**configuration),
            ):
                with self.assertRaises(ImproperlyConfigured):
                    transcribe_audio(self.source)
        self.process.assert_not_called()

    def test_missing_empty_or_directory_input_is_rejected(self):
        """Reject unusable local input before starting Whisper."""
        empty = self.source.parent / "empty.wav"
        empty.touch()
        for source in (
            self.source.parent / "missing.wav",
            self.source.parent,
            empty,
        ):
            with (
                self.subTest(source=source),
                self.assertRaises(MediaProcessingError),
            ):
                transcribe_audio(source)
        self.process.assert_not_called()

    def test_empty_transcript_is_rejected(self):
        """Do not send empty speech content to the later quiz generator."""
        for text in ("", "   ", "\n\t"):
            self.payload = {"text": text}
            with self.subTest(text=text), self.assertRaises(ValidationError):
                transcribe_audio(self.source)
            self.assertFalse(self.output_directory.exists())

    def test_malformed_result_is_rejected_and_removed(self):
        """Reject missing text, unexpected result types and non-text values."""
        for payload in ({}, [], None, {"text": 42}, {"text": None}):
            self.payload = payload
            with (
                self.subTest(payload=payload),
                self.assertRaises(MediaProcessingError),
            ):
                transcribe_audio(self.source)
            self.assertFalse(self.output_directory.exists())

    def test_missing_corrupt_or_non_utf8_result_is_controlled(self):
        """Handle output failures even if the CLI reports a zero exit code."""
        for missing, data in (
            (True, None),
            (False, b"not-json"),
            (False, b"\xff"),
        ):
            self.skip_output, self.output_bytes = missing, data
            with (
                self.subTest(missing=missing, data=data),
                self.assertRaises(MediaProcessingError),
            ):
                transcribe_audio(self.source)
            self.assertFalse(self.output_directory.exists())

    def test_timeout_and_process_failure_remove_partial_results(self):
        """Stop on failures without automatic retries or leftover output."""
        for error in (
            subprocess.TimeoutExpired(["whisper"], 900),
            subprocess.CalledProcessError(1, ["whisper"]),
        ):
            self.error = error
            self.process.reset_mock()
            with (
                self.subTest(error=type(error)),
                self.assertRaises(MediaProcessingError),
            ):
                transcribe_audio(self.source)
            self.assertEqual(self.process.call_count, 1)
            self.assertFalse(self.output_directory.exists())

    def test_transcript_is_not_shortened(self):
        """Preserve all recognized content for downstream validation."""
        text = "Vollstaendiger Inhalt. " * 10000
        self.payload = {"text": text}
        self.assertEqual(transcribe_audio(self.source), text.strip())

    @contextmanager
    def prepared_audio(self, url):
        """Simulate the lifetime of an audio-processing context."""
        try:
            yield self.source
        finally:
            self.source.unlink()

    def test_video_workflow_transcribes_before_releasing_audio(self):
        """Join media preparation and transcription without retaining files."""
        with patch(
            "quiz_app.services.transcription.prepare_audio",
            side_effect=self.prepared_audio,
        ) as prepare:
            self.assertEqual(
                transcribe_video("video-url"), "Ein deutscher Beispielsatz."
            )
            prepare.assert_called_once_with("video-url")
        self.assertFalse(self.source.exists())
        self.assertFalse(self.output_directory.exists())

    def test_video_workflow_releases_audio_after_transcription_failure(self):
        """Clean up the audio context when transcription produces no speech."""
        self.payload = {"text": ""}
        with patch(
            "quiz_app.services.transcription.prepare_audio",
            side_effect=self.prepared_audio,
        ):
            with self.assertRaises(ValidationError):
                transcribe_video("video-url")
        self.assertFalse(self.source.exists())
        self.assertFalse(self.output_directory.exists())
