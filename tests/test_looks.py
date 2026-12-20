# SPDX-License-Identifier: MPL-2.0
from dataclasses import replace
import tempfile
from unittest import TestCase
from unittest.mock import patch
from pathlib import Path

from studio.engine import Job, Media, MediaError
from studio.looks import Look, GROUPS, STYLES
from studio.pairs import pair_index


class LookTests(TestCase):
    def setUp(self):
        self.clean = Look.preset("无附加滤镜")
        self.m = Media(Path("input.mp4"), 3840, 2160, 10, 60, "aac", 600, audio_index=1)

    def test_six_controls_and_depth(self):
        self.assertEqual(7, len(GROUPS))
        self.assertEqual(
            3, len({replace(self.clean, style=i).shader() for i in range(len(STYLES))})
        )
        for _, key, opts in GROUPS:
            with self.subTest(key=key):
                changed = replace(self.clean, **{key: 50})
                if key != "depth":
                    self.assertNotEqual(changed.shader(), self.clean.shader())
                self.assertEqual(
                    replace(changed, **{key: 0}).shader(), self.clean.shader()
                )
        self.assertEqual(
            self.clean.shader(),
            replace(self.clean, threshold=10, grain=90, sharp=90).shader(),
        )
        self.assertNotIn("maskedmerge", Job(self.m, False).graph())
        depth = Job(self.m, False, look=replace(self.clean, depth=38))
        with self.assertRaises(MediaError):
            depth.args(Path("x"))
        self.assertIn("maskedmerge", depth.graph(mask=True))
        with self.assertRaises(ValueError):
            replace(self.clean, power=101)

    def test_immutable_source_and_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.mp4"
            p.write_bytes(b"start")
            j = Job(
                replace(self.m, path=p), False, source_stamp=(5, p.stat().st_mtime_ns)
            )
            j.check()
            self.assertEqual(j.graph(), replace(j, start=1).graph())
            p.write_bytes(b"different")
            with self.assertRaises(MediaError):
                j.check()

    def test_match_both_timelines(self):
        with patch(
            "studio.pairs.timeline",
            side_effect=[[100, 20100, 80100], [0, 20000, 80000]],
        ):
            self.assertEqual(len(pair_index(1, 2)[0]), 3)
        for pts in [[0, 20000], [0, 22001, 80000]]:
            with patch("studio.pairs.timeline", side_effect=[[0, 20000, 80000], pts]):
                with self.assertRaises(MediaError):
                    pair_index(1, 2)
