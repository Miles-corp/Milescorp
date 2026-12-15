"""Tests des utilitaires d'interface et des assets du logo MILES."""

from __future__ import annotations

import importlib.util
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import miles_ui  # noqa: E402


class UiHelpersTest(unittest.TestCase):
    def test_mix_borne_et_milieu(self) -> None:
        self.assertEqual(miles_ui.mix("#000000", "#ffffff", 0.0), "#000000")
        self.assertEqual(miles_ui.mix("#000000", "#ffffff", 1.0), "#ffffff")
        self.assertEqual(miles_ui.mix("#000000", "#ffffff", 0.5), "#808080")
        self.assertEqual(miles_ui.mix("#000000", "#ffffff", 2.0), "#ffffff")

    def test_mix_couleur_invalide_ne_plante_pas(self) -> None:
        self.assertEqual(miles_ui.mix("SystemButtonFace", "#22d3ee", 0.5), miles_ui.mix("#060a12", "#22d3ee", 0.5))

    def test_courbes_easing(self) -> None:
        for fn in (miles_ui.ease_out, miles_ui.ease_out_quint, miles_ui.ease_in_out):
            self.assertEqual(fn(0.0), 0.0)
            self.assertEqual(fn(1.0), 1.0)
            previous = -1.0
            for i in range(11):
                value = fn(i / 10.0)
                self.assertGreaterEqual(value, previous)
                self.assertLessEqual(value, 1.0)
                previous = value

    def test_points_rectangle_arrondi(self) -> None:
        points = miles_ui.rr_points(0, 0, 100, 40, 12)
        self.assertEqual(len(points), 24)
        self.assertTrue(all(isinstance(value, (int, float)) for value in points))

    def test_asset_path(self) -> None:
        path = miles_ui.asset_path("miles-logo.ico")
        self.assertEqual(path.name, "miles-logo.ico")
        self.assertTrue(path.is_file())


class LogoAssetsTest(unittest.TestCase):
    def test_png_presents_et_signature(self) -> None:
        for size in (24, 32, 48, 64, 128, 256):
            path = TOOLS / "assets" / f"miles-logo-{size}.png"
            self.assertTrue(path.is_file(), path)
            self.assertEqual(path.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")

    def test_ico_multiresolution(self) -> None:
        for path in (TOOLS / "assets" / "miles-logo.ico", TOOLS / "miles-iso-drop.ico"):
            data = path.read_bytes()
            self.assertEqual(data[:4], b"\x00\x00\x01\x00")
            count = struct.unpack("<H", data[4:6])[0]
            self.assertGreaterEqual(count, 5)

    def test_source_logo_conserve(self) -> None:
        source = TOOLS / "assets" / "miles-logo-source.png"
        self.assertTrue(source.is_file())
        self.assertEqual(source.read_bytes()[:8], b"\x89PNG\r\n\x1a\n")


if __name__ == "__main__":
    unittest.main()
