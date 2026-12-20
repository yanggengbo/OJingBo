# SPDX-License-Identifier: MPL-2.0
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

from studio.engine import (
    Job,
    Media,
    MediaError,
    probe,
    publish,
    temporary_path,
    validate,
)


class Tests(TestCase):
    def setUp(self):
        self.m = Media(
            Path("片段 & 原片.mp4"), 1920, 1080, 180, 60, "aac", 10800, audio_index=1
        )

    def test_preview_is_separate(self):
        clip, whole = Job(self.m, True, 179.5), Job(self.m, True)
        self.assertEqual(clip.length, 0.5)
        self.assertEqual(clip.result_size, (3840, 2160))
        self.assertEqual(whole.result_size, (3840, 2160))
        self.assertNotIn("hstack", clip.graph())
        args = whole.args(Path("file.mp4"))
        self.assertNotIn("-ss", args)
        self.assertNotIn("-t", args)
        self.assertNotIn("hstack", whole.graph())
        self.assertIn(str(self.m.path), args)
        self.assertIn("copy", args)
        with self.assertRaises(MediaError):
            Job(self.m, False, 180).args(Path("file.mp4"))

    def test_scaling(self):
        v = replace(self.m, width=720, height=1280)
        self.assertEqual(v.target(True), (2160, 3840))
        self.assertEqual(v.target(False), (720, 1280))
        self.assertEqual(replace(v, width=1440, height=1080).target(True), (2880, 2160))
        self.assertEqual(
            replace(v, width=720, height=576, sar=16 / 15).target(True), (2880, 2160)
        )
        self.assertIn("upscale.glsl", Job(self.m, True).graph())
        self.assertIn("restore.glsl", Job(self.m, False).graph())
        self.assertNotIn("custom_shader_path", Job(self.m, True).graph(model=False))

    def test_reject_bad_results(self):
        for bad in (
            {"audio": ""},
            {"duration": 130},
            {"width": 320},
            {"av_delta": 0.65},
            {"frames": 10799},
        ):
            with self.assertRaises(MediaError):
                validate(Job(self.m, False), replace(self.m, **bad))
        validate(Job(self.m, False), self.m)

    def test_silent(self):
        args = Job(replace(self.m, audio=""), False).args(Path("dest.mp4"), False)
        self.assertNotIn("-c:a", args)
        self.assertIn("libx264", args)

    def test_files(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "原片.mp4"
            source.write_bytes(b"original")
            job = Job(replace(self.m, path=source), True)
            with self.assertRaises(MediaError):
                probe(source)
            with self.assertRaises(MediaError):
                temporary_path(folder / "not-there")
            with patch("studio.engine.shutil.disk_usage") as disk:
                disk.return_value.free = 1024
                with self.assertRaises(MediaError):
                    temporary_path(folder)
            with (
                patch(
                    "studio.engine.tempfile.NamedTemporaryFile",
                    side_effect=PermissionError(),
                ),
                self.assertRaises(MediaError),
            ):
                temporary_path(folder)
            out = []
            for payload in (b"first", b"second"):
                path = temporary_path(folder)
                path.write_bytes(payload)
                out.append(publish(path, job))
            self.assertNotEqual(out[0], out[1])
            self.assertEqual(source.read_bytes(), b"original")
            self.assertEqual(out[0].read_bytes(), b"first")
            self.assertEqual(out[1].read_bytes(), b"second")

    def test_hdr(self):
        with self.assertRaises(MediaError):
            Job(replace(self.m, transfer="smpte2084"), True).args(Path("dest.mp4"))


if __name__ == "__main__":
    main()
