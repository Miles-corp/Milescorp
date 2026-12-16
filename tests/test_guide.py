"""Tests statiques du guide MILES et de son assistant local."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "guide"


class GuideFilesTest(unittest.TestCase):
    def test_fichiers_guide_presents(self) -> None:
        for name in ("index.html", "styles.css", "app.js", "knowledge.js", "README.md"):
            path = GUIDE / name
            self.assertTrue(path.is_file(), path)
            self.assertGreater(path.stat().st_size, 200, path)

    def test_assistant_local_et_sujets_cles(self) -> None:
        html = (GUIDE / "index.html").read_text(encoding="utf-8")
        js = (GUIDE / "app.js").read_text(encoding="utf-8")
        kb = (GUIDE / "knowledge.js").read_text(encoding="utf-8")
        self.assertIn("chat-input", html)
        self.assertIn("chat-form", html)
        self.assertIn("Assistant MILES", html)
        self.assertIn("searchArticles", js)
        self.assertIn("buildAnswer", js)
        self.assertNotIn("http://", js)
        self.assertNotIn("https://api", js)
        for key in (
            "maj-logiciel-collegues",
            "box-ssh-jeton",
            "maj-box-en-ligne",
            "approuver-demande",
            "publier-iso",
            "publier-bundle",
            "miles-update-1-0",
            "depannage-envoi",
        ):
            self.assertIn(f'id: "{key}"', kb)
        self.assertIn("/etc/miles-ab-update/github.token", kb)
        self.assertIn("Miles Update 1.0", kb)


if __name__ == "__main__":
    unittest.main()
