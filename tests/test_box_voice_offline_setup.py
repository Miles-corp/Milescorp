"""Vérifie le script d'installation de la voix hors ligne sur la box."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class BoxVoiceOfflineSetupTest(unittest.TestCase):
    def test_script_installe_vosk_et_piper_dans_la_partition_persistante(self) -> None:
        script = (ROOT / "scripts" / "box_voice_offline_setup.sh").read_text(encoding="utf-8")
        self.assertIn("vosk==0.3.45", script)
        self.assertIn("piper-tts==1.9.2", script)
        self.assertIn("/var/lib/miles-data/system/voice", script)
        self.assertIn("vosk-model-small-fr-0.22.zip", script)
        self.assertIn("fr_FR-siwis-medium.onnx", script)
        self.assertIn("--smoke-test", script)
        self.assertIn("miles-companion", script)
        self.assertNotIn("reboot", script.lower().replace("redemarrez", ""))
        self.assertIn("Aucun redemarrage de la box", script)


if __name__ == "__main__":
    unittest.main()
