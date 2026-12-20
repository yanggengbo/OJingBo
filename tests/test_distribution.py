# SPDX-License-Identifier: MPL-2.0
import hashlib
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio import components as c
from studio import cache_store
from studio.engine import Job, Media, publish


class Release(unittest.TestCase):
    def test_tampered_components(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            exe = base / "test.exe"
            exe.write_bytes(b"known")
            with patch.dict(c.PIN, {"test": {exe.name: hashlib.sha256(b"known").hexdigest()}}):
                c.verify(base, "test", strict=True)
                (base/"extra.dll").write_bytes(b"x")
                with self.assertRaises(ValueError):
                    c.verify(base, "test", strict=True)
                exe.write_bytes(b"damaged!")
                with self.assertRaises(ValueError):
                    c.verify(base, "test")

    def test_optional_gpu(self):
        with patch.object(c, "has_rtx", return_value=False):
            self.assertTrue(c.vsr_status())
            self.assertEqual(c.configure(), 2)
        with patch.dict(os.environ, {"OJINGBO_BASE_ONLY":"1"}):
            self.assertTrue(c.vsr_status())
        with tempfile.TemporaryDirectory() as d, patch.object(c, "has_rtx", return_value=True), \
                patch.object(c, "VSR", Path(d)/"missing.exe"):
            self.assertTrue(c.vsr_status())

    def test_legacy_cache_untouched(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            session = root / "this"
            session.mkdir()
            legacy = root / (".yx-80000000-"+"b"*32+".partial.mp4")
            legacy.write_bytes(b"existing")
            scope = cache_store.Selection(session, (), root, (), None)
            self.assertFalse(cache_store.collect(scope).items)
            self.assertTrue(legacy.exists())

    def test_naming_keeps_existing_video(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            clip=Media(root/"源.mp4",1920,1080,12,30,"aac",360)
            tmp=root/"temp.mp4"
            before=root/"源_哦~鲸播_增强.mp4"
            before.write_bytes(b"keep")
            tmp.write_bytes(b"new")
            self.assertEqual(publish(tmp,Job(clip,False)).name,"源_哦~鲸播_增强_1.mp4")
            self.assertEqual(before.read_bytes(),b"keep")
