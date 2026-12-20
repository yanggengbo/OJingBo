# SPDX-License-Identifier: MPL-2.0
"""The deletion tests only create disposable files inside fresh temporary directories."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from studio import cache_store as cache


class CacheTests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.base = Path(td.name).resolve()
        self.project = self.base / "OJingBo"
        self.data = self.project / ".cache"
        self.out = self.base / "保存位置"
        self.session = self.base / f"OJingBo_{os.getpid()}_abcdefgh"
        for d in (self.out, self.session, self.data):
            d.mkdir(parents=True)
        self.index = self.project / ".ojingbo-cache.tsv"
        self.index.touch()
        self.spec = cache.Selection(self.session, (), self.out, (), self.project)

    def put(self, path, register=False):
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(b"demo")
        if register:
            item = cache.candidate("", path, ())
            with self.index.open("a", encoding="utf-8") as f:
                print(
                    path.relative_to(self.data).as_posix(),
                    *item.identity,
                    sep="\t",
                    file=f,
                )
        return path

    def test_category_and_preservation(self):
        sample = self.put(self.data / "test.mp4", True)
        build = self.put(self.data / "first-release-2.0" / "old.dll", True)
        originals = [
            self.put(self.data / "个人视频.mp4"),
            self.put(self.out / "输出.mp4"),
            self.put(self.project / "验证" / "对照.mp4"),
            self.put(self.project / "resources" / "small.onnx"),
        ]
        items = cache.collect(self.spec).items
        self.assertEqual({i.path for i in items}, {sample, build})
        result = cache.clean(self.spec, [i for i in items if i.group == "sample"])
        self.assertEqual(result, cache.Result(1, 4, 0))
        self.assertFalse(sample.exists())
        self.assertTrue(build.exists())
        self.assertTrue(all(p.read_bytes() == b"demo" for p in originals))

    def test_snapshot_change_and_unlisted_files(self):
        sample = self.put(self.data / "same.mp4", True)
        before = cache.collect(self.spec)
        self.put(self.data / "new.mp4", True)
        sample.write_bytes(b"a replacement")
        self.assertEqual(cache.clean(self.spec, before.items), cache.Result(0, 0, 1))
        self.assertEqual(sample.read_bytes(), b"a replacement")
        self.assertTrue((self.data / "new.mp4").exists())

    def test_locked_item_does_not_prevent_others(self):
        a = self.put(self.data / "锁定.mp4", True)
        b = self.put(self.data / "test.mp4", True)
        original = Path.unlink

        def refuse(path):
            if path == a:
                raise PermissionError("locked")
            return original(path)

        with patch.object(Path, "unlink", refuse):
            result = cache.clean(self.spec, cache.collect(self.spec).items)
        self.assertEqual(result, cache.Result(1, 4, 1))
        self.assertTrue(a.exists())
        self.assertFalse(b.exists())

    def test_guarded_names_and_hardlinks(self):
        p = self.put(self.data / "src.mp4", True)
        h = self.put(self.data / "old.mp4", True)
        os.link(h, self.out / "saved.mp4")
        other = self.put(self.project / "release-2.0" / "OJingBo.exe")
        with self.index.open("a", encoding="utf-8") as f:
            print(
                "../release-2.0/OJingBo.exe",
                *cache.candidate("", other, ()).identity,
                sep="\t",
                file=f,
            )
        spec = cache.Selection(self.session, (), self.out, (p,), self.project)
        self.assertEqual(cache.collect(spec).items, ())

    def test_only_orphans_and_known_previews(self):
        mine = os.getpid()

        def name(pid, suffix="mp4"):
            return f".ojb-{pid}-{'b' * 32}.partial.{suffix}"

        cur = self.put(self.session / name(mine))
        ready = self.put(self.out / name(88888888))
        abandoned = self.put(
            self.base / "OJingBo_88888888_abcdefgx" / name(88888888, "nut")
        )
        keep = [
            self.put(self.out / name(mine)),
            self.put(self.out / ".ojb-manual.partial.mp4"),
            self.put(self.session / name(mine, "nut")),
            self.put(self.base / "other" / name(88888888)),
        ]
        spec = cache.Selection(self.session, (cur,), self.out, (), None)
        with patch.object(
            cache.psutil, "pid_exists", side_effect=lambda pid: pid == mine
        ):
            items = cache.collect(spec).items
            self.assertEqual({i.path for i in items}, {cur, ready, abandoned})
            result = cache.clean(spec, items)
        self.assertEqual(result, cache.Result(3, 12, 0))
        self.assertTrue(all(p.exists() for p in keep))

    def test_forged_confirmation_is_not_authority(self):
        out = self.put(self.out / "成片.mp4")
        result = cache.clean(self.spec, [cache.candidate("sample", out, ())])
        self.assertTrue(out.exists())
        self.assertEqual(result.skipped, 1)
