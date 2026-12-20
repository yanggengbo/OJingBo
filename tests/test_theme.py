# SPDX-License-Identifier: MPL-2.0
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtGui import QImage

from studio import theme
from studio.engine import RES


class Appearance(TestCase):
    def test_follow_and_override(self):
        for mode in ("dark", "light"):
            for scheme in (Qt.ColorScheme.Dark, Qt.ColorScheme.Light):
                self.assertEqual(theme.resolve(mode, scheme), mode)
        self.assertEqual(theme.resolve("system", Qt.ColorScheme.Dark), "dark")
        self.assertEqual(theme.resolve("system", Qt.ColorScheme.Light), "light")

    def test_settings(self):
        with TemporaryDirectory() as tmp, patch.object(theme, "DATA", Path(tmp)):
            self.assertEqual(theme.preferred(), "system")
            for mode in ("dark", "light", "system", "invalid"):
                prefs = theme.preferences()
                prefs.setValue("theme", mode)
                prefs.sync()
                self.assertEqual(
                    theme.preferred(), "system" if mode == "invalid" else mode
                )

    def test_scenes(self):
        scenes = [
            QImage(str(RES / ("whale-" + mode + ".png"))) for mode in ("light", "dark")
        ]
        self.assertTrue(all(not p.isNull() and p.width() >= 1000 for p in scenes))
        self.assertEqual(scenes[0].size(), scenes[1].size())
        self.assertNotEqual(scenes[0], scenes[1])
        for night in (True, False):
            self.assertNotIn("$", theme.stylesheet(night))
