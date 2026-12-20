"""Vérifie le script d'application des correctifs système sur la box."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class BoxApplySystemUpdateTest(unittest.TestCase):
    def test_script_installe_sans_redemarrer_la_box(self) -> None:
        script = (ROOT / "scripts" / "box_apply_system_update.sh").read_text(encoding="utf-8")
        self.assertIn("miles-ab-controller", script)
        self.assertIn("miles-ab-grub-refresh", script)
        self.assertIn("grub-script-check", script)
        self.assertIn("tailscale serve --bg 8787", script)
        self.assertIn("systemctl restart miles-ab-controller.service", script)
        self.assertIn("systemctl restart miles-companion.service", script)
        self.assertIn("BACKUP_DIR", script)
        self.assertNotIn("reboot", script.lower().replace("redemarrage", ""))
        self.assertIn("Aucun redemarrage de la box", script)


if __name__ == "__main__":
    unittest.main()
