"""Palette validation and rendering without a display, network or home changes."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PyQt6 import QtGui as G
from PyQt6 import QtWidgets as W

import design
import engine
import tones


class Tones(unittest.TestCase):
    def test_presets_and_custom(self):
        for col in design.ACCENTS:
            self.assertEqual(tones.readable(col), col)
        self.assertEqual(tones.readable("#Ffd0C3"), "#ffd0c3")
        profile = engine.resolve({"accent": "#ffd0c3"})
        self.assertIn("#ffd0c3", engine.kdl(profile))
        for name, body in design.templates(profile):
            self.assertNotIn("@ACCENT@", body, name)
        for invalid in (
            "white",
            "#abc",
            "#0055cc00",
            "#ff22xx",
            "#efee77\n",
            '#ffd0c3";',
            "#000000",
        ):
            with self.subTest(color=invalid), self.assertRaises(ValueError):
                engine.resolve({"accent": invalid})

    def test_contrast(self):
        for col in ("#0f0f0f", "#ff0000", "#230073", "#070719", "#000000", "#050c01"):
            checked = tones.readable(col)
            self.assertEqual(tones.readable(checked), checked)
            value = tones.luminance(bytes.fromhex(checked[1:]))
            self.assertGreaterEqual(value, 0.39)
            self.assertGreater(
                (value + 0.05) / (tones.luminance([43, 53, 71]) + 0.05), 4.5
            )

    def test_sampling(self):
        transparent = (255, 0, 0, 0)
        blue = (14, 42, 214, 255)
        tone = tones.dominant([blue] * 5 + [(255, 0, 0, 255)] + [transparent] * 300)
        r, g, b = bytes.fromhex(tone[1:])
        self.assertGreater(b, r)
        self.assertGreater(b, g)
        self.assertEqual(tones.dominant([transparent, (180, 180, 180, 255)]), "#f1f4ff")

    def test_images(self):
        for _, path, _ in design.THEMES.values():
            value = tones.wallpaper(engine.ROOT / path)
            self.assertEqual(value, tones.readable(value))
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "green.png"
            image = G.QImage(120, 140, G.QImage.Format.Format_ARGB32)
            image.fill(G.QColor("#00ff00"))
            self.assertTrue(image.save(str(file)))
            tone = tones.wallpaper(file)
            r, g, b = bytes.fromhex(tone[1:])
            self.assertGreater(g, max(r, b))
            with self.assertRaises(ValueError):
                tones.wallpaper(file.with_suffix(".missing"))

    def test_custom_swatch_reopens(self):
        import settings

        with (
            patch.dict(os.environ, QT_QPA_PLATFORM="offscreen"),
            patch.object(
                engine, "read", return_value=engine.resolve({"accent": "#ffd0c3"})
            ),
            patch.object(engine, "run", return_value=""),
            patch.object(settings.Window, "refresh_state"),
        ):
            self.app = W.QApplication.instance() or W.QApplication([])
            window = settings.Window()
            self.addCleanup(window.close)
            self.assertTrue(window.mixed.isChecked())
            self.assertEqual(window.controls["style"]["accent"](), "#ffd0c3")
            window.use_accent("#142783")
            self.assertEqual(
                window.color_code.text(), tones.readable("#142783").upper()
            )
            window.choose_preset("coast")
            self.assertEqual(
                window.controls["style"]["accent"](), design.THEMES["coast"][2]
            )
            window.match_accent()
            self.assertEqual(
                window.controls["style"]["accent"](),
                tones.wallpaper(engine.ROOT / design.THEMES["coast"][1]),
            )
            self.app.processEvents()
