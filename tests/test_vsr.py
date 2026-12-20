# SPDX-License-Identifier: MPL-2.0
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication, QProcess

from studio.engine import Job, Media, MediaError
from studio.tasks import Render


class VSRTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.m = Media(
            Path("输入 & 片段.mp4"), 1920, 1080, 12, 60, "aac", 720, audio_index=1
        )

    def test_presets_and_offline(self):
        for uhd, q in ((False, 4), (True, 4)):
            job = Job(self.m, uhd)
            self.assertTrue(job.enhance)
            cmd = job.vsr_args(self.m.path, Path("v.mp4"))
            self.assertEqual(
                cmd[cmd.index("--output-res") + 1], "3840x2160" if uhd else "1920x1080"
            )
            self.assertIn(f"vsr-quality={q},", cmd[cmd.index("--vpp-resize") + 1])
            self.assertIn("protocol_whitelist:file", cmd)
            self.assertNotIn("--audio-copy", cmd)
            full = job.finish_args(Path("v.mp4"), Path("out.mp4"))
            self.assertNotIn("-ss", full)
            self.assertNotIn("-t", full)
            self.assertIn("0:1", full)
            self.assertEqual(full.count("copy"), 1)
            preview = replace(job, start=5.25)
            for args in (
                preview.clip_args(Path("t.mp4")),
                preview.finish_args(Path("v.mp4"), Path("out.mp4")),
            ):
                self.assertIn("5.250000", args)
                self.assertIn("5.000000", args)
            self.assertEqual(preview.vsr_quality, job.vsr_quality)

    def test_unsupported_media(self):
        for changes in (dict(rotation=90), dict(video_tracks=2), dict(sar=1.1)):
            self.assertTrue(Job(replace(self.m, **changes), False).vsr_unavailable())
        with self.assertRaises(MediaError):
            Job(replace(self.m, transfer="arib-std-b67"), True).vsr_args(
                self.m.path, Path("v.mp4")
            )

    def test_avoid_retry_on_io_cancel_and_input(self):
        for message in (
            b"disk full",
            b"invalid data found",
            b"Permission denied",
            b"Error while decoding",
            b"cancel",
        ):
            with (
                TemporaryDirectory() as tmp,
                patch.object(Job, "vsr_unavailable", return_value=""),
            ):
                r = Render()
                with (
                    patch.object(r.process, "start") as start,
                    patch.object(
                        r.process, "readAllStandardError", return_value=message
                    ),
                    patch.object(r.process, "readAllStandardOutput", return_value=b""),
                ):
                    r.start(Job(self.m, True), Path(tmp))
                    if message == b"cancel":
                        r.stop()
                    r.finished(1, QProcess.NormalExit)
                    self.assertEqual(start.call_count, 1)
                    self.assertIsNone(r.job)
                    self.assertFalse(r.fallback)

    def test_require_runtime_filter_and_limit_retry(self):
        with (
            TemporaryDirectory() as tmp,
            patch.object(Job, "vsr_unavailable", return_value=""),
        ):
            r = Render()
            with (
                patch.object(r.process, "start") as start,
                patch.object(
                    r.process, "readAllStandardError", return_value=b"resize: ngx-vsr"
                ),
                patch.object(r.process, "readAllStandardOutput", return_value=b""),
            ):
                r.start(Job(self.m, True), Path(tmp))
                r.video.write_bytes(b"partial")
                r.finished(0, QProcess.NormalExit)
                self.assertEqual(r.engine, "Anime4K")
                self.assertTrue(r.fallback)
                self.assertEqual(list(Path(tmp).iterdir()), [])
                r.finished(1, QProcess.NormalExit)
                self.assertIsNone(r.job)
                self.assertEqual(start.call_count, 2)

    def test_keep_fallback_for_export_from_preview(self):
        with TemporaryDirectory() as tmp:
            r = Render()
            with patch.object(r.process, "start"):
                r.start(
                    Job(self.m, False),
                    Path(tmp),
                    preview_fallback="NVIDIA 视频增强运行中断",
                )
                self.assertEqual(r.stage, "anime")
                r.clear()
