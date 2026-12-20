"""Vérifie le script d'accès distant Tailscale et sa documentation."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class TailscaleSetupTest(unittest.TestCase):
    def test_script_box_installe_et_connecte_sans_funnel(self) -> None:
        script = (ROOT / "scripts" / "box_tailscale_setup.sh").read_text(encoding="utf-8")
        self.assertIn("pkgs.tailscale.com/stable/debian", script)
        self.assertIn("apt-get install -y tailscale", script)
        self.assertIn('tailscale up --hostname="$HOSTNAME_TS"', script)
        self.assertIn("login.tailscale.com", script)
        self.assertIn('--auth-key="file:$TMP_KEY"', script)
        self.assertIn("tailscale serve --bg 8787", script)
        self.assertIn("tailscale0", script)
        self.assertNotIn("tailscale funnel", script.lower())
        self.assertIn("trap cleanup EXIT", script)

    def test_documentation_tailscale_presente(self) -> None:
        doc = (ROOT / "docs" / "installation" / "ACCES_DISTANT_TAILSCALE.md").read_text(encoding="utf-8")
        self.assertIn("Tailscale", doc)
        self.assertIn("tailscale-setup-1.106.6.exe", doc)
        self.assertIn("91D41E542CF8869F071E3C7CC6D4B932FC7003D32D23E61A092CFCDDEA047045", doc)
        self.assertIn("Funnel", doc)


if __name__ == "__main__":
    unittest.main()
