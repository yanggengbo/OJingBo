# SPDX-License-Identifier: MPL-2.0
import json
import socket
import sys
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from studio import neural as nr
from studio import neural_runner as runner
from studio.engine import Job, Media, MediaError
from studio.looks import GROUPS, Look

GPU = "NVIDIA GeForce RTX 5080"


class Neural(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name).resolve()
        self.sample = self.path / "原视频.mp4"
        self.sample.write_bytes(b"source")
        self.cfg = nr.Config(self.path, Path(sys.executable), "python")
        self.media = Media(self.sample, 1920, 1080, 6, 30, "aac", 180, audio_index=1)
        self.job = Job(
            self.media, False, look=Look(depth=28), neural=self.cfg, filters=False
        )

    def prepare(self):
        for file in (*self.cfg.inventory(), nr.EXE):
            path = self.path / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"dummy")
        self.cfg = replace(self.cfg, stamp=self.cfg.fingerprint())

    def test_hardware(self):
        for names in [
            [],
            ["GeForce RTX 3060 Ti"],
            ["NVIDIA RTX 5000 Ada"],
            ["GeForce RTX 4090", GPU],
            ["RTX PRO 5000"],
        ]:
            self.assertTrue(nr.gpu_issue(names))
        self.assertFalse(nr.gpu_issue([GPU + " Laptop GPU"]))
        self.assertFalse(nr.gpu_issue(["NVIDIA GeForce RTX 5070 Ti"]))

    def test_configurations(self):
        self.prepare()

        def modes(py=None):
            return nr.available(self.path, py)[0]

        self.assertEqual(modes(self.cfg.python), ("python", "exe"))
        self.assertEqual(modes(), ("exe",))
        (self.path / nr.EXE).unlink()
        self.assertEqual(modes(self.cfg.python), ("python",))
        self.assertEqual(modes(), ())
        with (
            patch.object(nr, "CONFIG", self.path / "settings.json"),
            patch.object(nr, "devices", return_value=(GPU,)),
        ):
            self.cfg.save()
            self.assertEqual(self.cfg, nr.load())
            self.cfg.check()
            (self.path / nr.MODULES[1]).write_bytes(b"changed")
            with self.assertRaisesRegex(MediaError, "已更改"):
                self.cfg.check()

    def test_matrix(self):
        for mode in nr.MODES:
            for uhd in [False, True]:
                for filters in [False, True]:
                    for start in [None, 0.5]:
                        job = replace(
                            self.job,
                            neural=replace(self.cfg, mode=mode),
                            uhd=uhd,
                            filters=filters,
                            start=start,
                        )
                        args = job.finish_args(
                            self.path / "converted.mp4",
                            self.path / "temp.mp4",
                            mask=self.path / "mask.nut" if filters else None,
                        )
                        graph = (
                            args[args.index("-filter_complex") + 1]
                            if "-filter_complex" in args
                            else ""
                        )
                        self.assertEqual("custom_shader_bin=" in graph, filters)
                        self.assertEqual("upscale.glsl" in graph, uhd)
                        self.assertNotIn("restore.glsl", graph)
                        self.assertEqual("maskedmerge" in graph, filters)
                        self.assertEqual(
                            args[args.index("-c:v") + 1] == "copy",
                            not uhd and not filters,
                        )
                        self.assertEqual("-ss" in args, start is not None)
                        self.assertIn("0:1", args)
        native = replace(
            self.job, uhd=True, media=replace(self.media, width=3840, height=2160)
        )
        self.assertTrue(native.pure_neural)
        self.assertNotIn("upscale.glsl", native.graph(vsr=True))

    def test_filters(self):
        base = Look.preset("无附加滤镜")
        for _, key, _ in GROUPS:
            job = replace(self.job, filters=True, look=replace(base, **{key: 40}))
            self.assertEqual(job.needs_depth, key == "depth")
            self.assertTrue("custom_shader_bin" in job.graph(vsr=True))
            self.assertFalse(replace(job, filters=False).needs_depth)

    def test_reject_ambiguous_video(self):
        for fields in [
            {"rotation": 90},
            {"sar": 1.2},
            {"video_tracks": 2},
            {"transfer": "smpte2084"},
        ]:
            with self.assertRaises(MediaError):
                replace(self.job, media=replace(self.media, **fields)).check()

    def test_report_ownership(self):
        report = self.path / "old.mp4.report.json"
        report.write_text("{}")
        with self.assertRaises(MediaError):
            runner.validate_result(
                self.path,
                self.sample,
                {"output": str(self.path / "old.mp4"), "report": str(report)},
                {},
                threading.Event(),
            )
        self.assertTrue(report.exists())

    def test_previous_input_and_unrelated_output(self):
        folder = self.path / "outputs"
        folder.mkdir()
        out = folder / "result.mp4"
        report = folder / "result.mp4.report.json"
        out.write_bytes(b"video")
        report.write_text(json.dumps({"status": "success", "input": "previous.mp4"}))
        with self.assertRaises(MediaError):
            runner.validate_result(
                self.path,
                self.sample,
                {"output": str(out), "report": str(report), "frames": 180},
                {},
                threading.Event(),
            )

    def test_aborted_and_failed_jobs(self):
        self.prepare()
        sentinel = self.path / "originals"
        sentinel.mkdir()
        other = sentinel / "mine.mp4"
        other.write_bytes(b"old")

        def failing(conf, folder, *args):
            (folder / "originals").mkdir()
            (folder / "originals" / "input.mp4").write_bytes(b"fake")
            raise MediaError("fake")

        with (
            patch.object(nr, "devices", return_value=(GPU,)),
            patch.object(runner, "python_run", side_effect=failing),
        ):
            for cancel in (True, False):
                stop = threading.Event()
                if cancel:
                    stop.set()
                with self.assertRaisesRegex(MediaError, "取消" if cancel else "fake"):
                    runner.run(
                        replace(self.job, neural=self.cfg),
                        self.sample,
                        self.path / "dest",
                        stop,
                        lambda *a: None,
                    )
                self.assertFalse(list(self.path.glob(".ojb-render-*")))
                self.assertEqual(other.read_bytes(), b"old")
                self.assertFalse((self.path / "dest").exists())

    def test_port_occupied(self):
        with socket.socket() as sock:
            sock.bind((runner.HOST, 0))
            with (
                patch.object(runner, "PORT", sock.getsockname()[1]),
                patch.object(runner, "launch") as launch,
            ):
                with self.assertRaisesRegex(MediaError, "端口"):
                    runner.exe_run(
                        None, self.path, {}, threading.Event(), lambda *a: None
                    )
                launch.assert_not_called()

    def test_disk_and_timeline(self):
        self.prepare()
        with patch.object(nr.shutil, "disk_usage") as usage:
            usage.return_value.free = 1
            with self.assertRaisesRegex(MediaError, "空间不足"):
                nr.check_space(self.job, self.path)

        def stamps(path, stop):
            yield from ([1.0, 1.03, 1.1] if path == "input" else [0, 0.03, 0.06])

        with (
            patch.object(runner, "timestamps", stamps),
            self.assertRaisesRegex(MediaError, "偏移"),
        ):
            runner.check_timeline("input", "output", 3, threading.Event())
