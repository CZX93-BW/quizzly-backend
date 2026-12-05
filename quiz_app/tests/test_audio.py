"""Exercise the media workflow without YouTube or Gemini requests."""

import json
import subprocess
import wave
from pathlib import Path
from unittest.mock import patch

from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.test import SimpleTestCase, override_settings

from quiz_app.services.audio import prepare_audio
from quiz_app.services.media_process import MediaProcessingError, run_media

URL = "https://www.youtube.com/watch?v=aB_12-cD345"


@override_settings(QUIZ_MAX_VIDEO_SECONDS=300)
class AudioWorkflowTests(SimpleTestCase):
    """Verify limits, audio conversion and cleanup at the process boundary."""

    def setUp(self):
        """Mock executable calls while retaining real temporary files."""
        self.metadata = {
            "id": "aB_12-cD345",
            "extractor_key": "Youtube",
            "duration": 30,
            "live_status": "not_live",
            "vcodec": "none",
            "acodec": "opus",
            "format_id": "251",
            "filesize": 4096,
        }
        self.process = patch(
            "quiz_app.services.media_process.subprocess.run",
            side_effect=self.fake_process,
        ).start()
        self.which = patch(
            "quiz_app.services.media_process.shutil.which",
            side_effect=lambda name: name,
        ).start()
        self.addCleanup(patch.stopall)
        self.directory = None
        self.failure = None
        self.missing_download = False
        self.invalid_wave = False
        self.wave_frames = 16000
        self.wave_channels = 1

    def fake_process(self, command, **kwargs):
        """Return metadata or produce tiny local files for each media stage."""
        if "--dump-single-json" in command:
            if self.failure == "metadata":
                raise subprocess.CalledProcessError(1, command)
            return subprocess.CompletedProcess(
                command, 0, json.dumps(self.metadata)
            )
        if "--load-info-json" in command:
            target = Path(command[command.index("--output") + 1])
            self.directory = target.parent
            target.write_bytes(b"audio")
            if self.failure == "download":
                raise subprocess.TimeoutExpired(command, 180)
            if self.missing_download:
                target.unlink()
        else:
            target = Path(command[-1])
            if self.failure == "conversion":
                target.write_bytes(b"partial")
                raise subprocess.CalledProcessError(1, command)
            self.write_wave(target)
        return subprocess.CompletedProcess(command, 0, "")

    def write_wave(self, target):
        """Create a tiny WAV or an invalid conversion output."""
        if self.invalid_wave:
            target.write_bytes(b"invalid")
            return
        with wave.open(str(target), "wb") as audio:
            audio.setnchannels(self.wave_channels)
            audio.setsampwidth(2)
            audio.setframerate(16000)
            audio.writeframes(b"\0\0" * self.wave_frames * self.wave_channels)

    def test_audio_exists_during_use_and_is_removed_afterwards(self):
        """Yield mono PCM and remove temporary metadata and audio."""
        with prepare_audio(URL) as audio:
            self.assertTrue(audio.is_file())
            directory = audio.parent
            with wave.open(str(audio), "rb") as stream:
                self.assertEqual(stream.getparams()[:3], (1, 2, 16000))
        self.assertFalse(directory.exists())
        self.assertEqual(self.process.call_count, 3)

    def test_download_uses_only_validated_metadata_and_audio_format(self):
        """Keep downloads single-video and never pass raw user URL options."""
        with prepare_audio("https://youtu.be/aB_12-cD345?t=30"):
            calls = self.process.call_args_list
            metadata, download, conversion = [call.args[0] for call in calls]
            self.assertEqual(metadata[-2:], ["--", URL])
            self.assertIn("--no-playlist", metadata)
            self.assertIn("--ignore-config", metadata)
            self.assertIn("--no-remote-components", metadata)
            self.assertEqual(
                metadata[metadata.index("--js-runtimes") + 1], "node:node"
            )
            self.assertEqual(
                metadata[metadata.index("--format") + 1],
                "bestaudio[protocol=https]",
            )
            self.assertEqual(download[download.index("--format") + 1], "251")
            saved = Path(download[download.index("--load-info-json") + 1])
            self.assertEqual(
                json.loads(saved.read_text(encoding="utf-8")), self.metadata
            )
            self.assertNotIn(URL, download)
            self.assertIn("-vn", conversion)
            self.assertNotIn("-t", conversion)
            self.assertEqual(
                [call.kwargs["timeout"] for call in calls], [60, 180, 60]
            )
            self.assertTrue(
                all(call.kwargs["shell"] is False for call in calls)
            )

    def test_invalid_url_stops_before_external_processes(self):
        """Reject non-YouTube input before any metadata retrieval."""
        with (
            self.assertRaises(ValidationError),
            prepare_audio("https://example.test"),
        ):
            pass
        self.process.assert_not_called()

    def test_missing_tools_stop_before_download(self):
        """Report missing Node or FFmpeg without contacting YouTube."""
        for missing in ("node", "ffmpeg"):
            with self.subTest(missing=missing):
                self.which.side_effect = lambda name, missing=missing: (
                    None if name == missing else name
                )
                with (
                    self.assertRaises(MediaProcessingError),
                    prepare_audio(URL),
                ):
                    pass
        self.process.assert_not_called()

    def test_invalid_duration_stops_before_download(self):
        """Reject invalid and excessive durations without trimming."""
        for duration in (
            None,
            0,
            -1,
            True,
            "30",
            300.01,
            301,
            720,
            float("nan"),
            float("inf"),
        ):
            self.metadata["duration"] = duration
            self.process.reset_mock()
            with self.subTest(duration=duration):
                with self.assertRaises(ValidationError), prepare_audio(URL):
                    pass
                self.assertEqual(self.process.call_count, 1)
                self.assertIsNone(self.directory)

    def test_duration_limit_is_configurable_and_inclusive(self):
        """Accept the exact boundary and reject a smaller configured limit."""
        self.metadata["duration"] = 300
        with prepare_audio(URL):
            pass
        with override_settings(QUIZ_MAX_VIDEO_SECONDS=299):
            with self.assertRaises(ValidationError), prepare_audio(URL):
                pass
        with override_settings(QUIZ_MAX_VIDEO_SECONDS=360):
            self.metadata["duration"] = 320
            with prepare_audio(URL):
                pass

    def test_invalid_configuration_stops_before_processes(self):
        """Fail clearly for a nonpositive or noninteger duration limit."""
        for limit in (0, -1, True, "300"):
            with (
                self.subTest(limit=limit),
                override_settings(QUIZ_MAX_VIDEO_SECONDS=limit),
            ):
                with (
                    self.assertRaises(ImproperlyConfigured),
                    prepare_audio(URL),
                ):
                    pass
        self.process.assert_not_called()

    def test_live_and_non_audio_metadata_are_rejected(self):
        """Reject streams, playlists, wrong IDs and video formats."""
        cases = [
            ("live_status", "is_live"),
            ("live_status", "is_upcoming"),
            ("live_status", "post_live"),
            ("is_live", True),
            ("_type", "playlist"),
            ("id", "different"),
            ("extractor_key", "Generic"),
            ("vcodec", "avc1"),
            ("acodec", "none"),
            ("format_id", ""),
        ]
        original = self.metadata.copy()
        for field, value in cases:
            self.metadata = dict(original, **{field: value})
            self.process.reset_mock()
            with self.subTest(field=field, value=value):
                with self.assertRaises(ValidationError), prepare_audio(URL):
                    pass
                self.assertEqual(self.process.call_count, 1)

    def test_metadata_size_limit_and_output_shape(self):
        """Reject oversized media and malformed metadata before downloading."""
        for metadata in ([], None, dict(self.metadata, filesize=104857601)):
            self.metadata = metadata
            self.process.reset_mock()
            with self.subTest(metadata=metadata):
                with self.assertRaises(ValidationError), prepare_audio(URL):
                    pass
                self.assertEqual(self.process.call_count, 1)

    def test_metadata_process_and_json_failures_are_controlled(self):
        """Hide raw tool output from errors returned to application code."""
        self.failure = "metadata"
        with self.assertRaises(MediaProcessingError), prepare_audio(URL):
            pass
        self.process.side_effect = None
        self.process.return_value = subprocess.CompletedProcess(
            [], 0, "not-json"
        )
        with self.assertRaises(MediaProcessingError), prepare_audio(URL):
            pass

    def test_download_and_conversion_failure_remove_partial_files(self):
        """Clean the working directory on timeout and converter failure."""
        for failure in ("download", "conversion"):
            self.failure = failure
            with self.subTest(failure=failure):
                with (
                    self.assertRaises(MediaProcessingError),
                    prepare_audio(URL),
                ):
                    pass
                self.assertFalse(self.directory.exists())

    def test_missing_or_oversized_download_is_rejected(self):
        """Require a nonempty file within the download-size limit."""
        self.missing_download = True
        with self.assertRaises(MediaProcessingError), prepare_audio(URL):
            pass
        self.assertFalse(self.directory.exists())
        self.missing_download = False
        with patch("quiz_app.services.audio.MAX_AUDIO_BYTES", 4):
            with self.assertRaises(ValidationError), prepare_audio(URL):
                pass
        self.assertFalse(self.directory.exists())

    def test_invalid_or_empty_conversion_output_is_rejected(self):
        """Reject corrupt WAV files, empty audio and unexpected channels."""
        for bad, frames, channels in (
            (True, 1, 1),
            (False, 0, 1),
            (False, 1, 2),
        ):
            self.invalid_wave, self.wave_frames, self.wave_channels = (
                bad,
                frames,
                channels,
            )
            with self.subTest(bad=bad, frames=frames, channels=channels):
                with (
                    self.assertRaises(MediaProcessingError),
                    prepare_audio(URL),
                ):
                    pass
                self.assertFalse(self.directory.exists())

    def test_decoded_audio_duration_is_checked_again(self):
        """Check the duration even when metadata understates it."""
        with override_settings(QUIZ_MAX_VIDEO_SECONDS=1):
            self.metadata["duration"] = 1
            self.wave_frames = 32000
            with self.assertRaises(ValidationError), prepare_audio(URL):
                pass
        self.assertFalse(self.directory.exists())

    def test_consumer_failure_still_removes_audio(self):
        """Clean files when later transcription or generation raises."""
        with (
            self.assertRaisesRegex(RuntimeError, "consumer"),
            prepare_audio(URL) as audio,
        ):
            directory = audio.parent
            raise RuntimeError("consumer")
        self.assertFalse(directory.exists())


class MediaProcessTests(SimpleTestCase):
    """Check controlled errors when executable startup fails."""

    @patch("quiz_app.services.media_process.subprocess.run")
    def test_startup_error_is_wrapped_without_raw_details(self, run):
        """Do not expose internal paths or executable output in error text."""
        run.side_effect = OSError("private-path")
        with self.assertRaises(MediaProcessingError) as error:
            run_media(["missing"], 10)
        self.assertNotIn("private-path", str(error.exception))
