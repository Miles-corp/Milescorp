"""Tests des scripts de préparation automatique 1.3.0."""
from __future__ import annotations
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

class BoxPrepareTest(unittest.TestCase):
    def test_version_1_3_0(self) -> None:
        self.assertEqual((ROOT / "hardware/packages/usb-installer/miles-system-version").read_text(encoding="utf-8").strip(), "1.3.0")
        self.assertIn('VERSION = "1.3.0"', (ROOT / "app/version.py").read_text(encoding="utf-8"))

    def test_prepare_service_et_script(self) -> None:
        script = (ROOT / "hardware/packages/usb-installer/miles-prepare.sh").read_text(encoding="utf-8")
        for marker in ("box_voice_offline_setup.sh", "opencv-python-headless", "imageio-ffmpeg", "tailscale set --operator=miles", "tailscale serve --bg 8787", "miles-prepare-$VERSION.done"):
            self.assertIn(marker, script)
        service = (ROOT / "hardware/packages/usb-installer/miles-prepare.service").read_text(encoding="utf-8")
        self.assertIn("ExecStart=/usr/local/libexec/miles-prepare", service)
        timer = (ROOT / "hardware/packages/usb-installer/miles-prepare.timer").read_text(encoding="utf-8")
        self.assertIn("Unit=miles-prepare.service", timer)
        provision = (ROOT / "hardware/packages/usb-installer/miles-provision.sh").read_text(encoding="utf-8")
        self.assertIn("miles-prepare.timer", provision)
        self.assertIn("miles-prepare.sh", provision)
        prep = (ROOT / "scripts/box_prepare_next_version.sh").read_text(encoding="utf-8")
        self.assertIn("box_voice_offline_setup.sh", prep)
        self.assertIn("restart_services", prep)
        self.assertIn("tailscale serve --bg 8787", prep)

if __name__ == "__main__":
    unittest.main()
