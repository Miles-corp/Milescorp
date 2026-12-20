"""Vérifie les scripts d'audit matériel et de preuve de tests."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class BoxAuditScriptsTest(unittest.TestCase):
    def test_audit_materiel_couvre_les_points_manquants(self) -> None:
        script = (ROOT / "scripts" / "box_hardware_audit.sh").read_text(encoding="utf-8")
        for marker in ("lscpu", "dmidecode", "smartctl", "aplay -l", "arecord -l", "/dev/video", "sensors", "rauc status"):
            self.assertIn(marker, script)
        self.assertIn("hardware-audit.txt", script)

    def test_preuve_tests_archive_commit_et_date(self) -> None:
        script = (ROOT / "scripts" / "run_tests_evidence.py").read_text(encoding="utf-8")
        self.assertIn("logs", script)
        self.assertIn("rev-parse", script)
        self.assertIn("Code retour", script)


if __name__ == "__main__":
    unittest.main()
