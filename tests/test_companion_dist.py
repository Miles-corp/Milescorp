"""Garde-fou : le `dist/` livré avec le Companion est celui du build du site.

Le site est construit dans son dépôt dédié (`scripts/build-info.mjs`), qui
écrit `dist/build-info.json` avec l'empreinte de l'arbre distribué. Ce test
recalcule cette empreinte dans `Milescorp` : un `dist/` copié partiellement,
mélangé avec un ancien build ou modifié à la main échoue.

Il ne peut pas recalculer `source_hash` (les sources du site ne sont pas dans
ce dépôt) : c'est le build du site qui en est garant, et `npm run build` refuse
désormais d'écrire hors de `dist/`.
"""

from __future__ import annotations

import hashlib
import json
import unittest
from datetime import datetime
from pathlib import Path

COMPANION = Path(__file__).resolve().parents[1] / "app" / "interface" / "companion"
DIST = COMPANION / "dist"
INFO = DIST / "build-info.json"


def dist_digest() -> tuple[str, int]:
    """Même algorithme que `miles-companion-site/scripts/build-info.mjs`."""
    files = sorted(
        (
            (path.relative_to(DIST).as_posix(), path)
            for path in DIST.rglob("*")
            if path.is_file() and path.name != "build-info.json"
        ),
        key=lambda item: item[0],
    )
    digest = hashlib.sha256()
    for relative, path in files:
        digest.update((relative + "\n").encode("utf-8"))
        digest.update(hashlib.sha256(path.read_bytes()).hexdigest().encode("ascii"))
        digest.update(b"\n")
    return digest.hexdigest(), len(files)


class BuildInfoTest(unittest.TestCase):
    def setUp(self) -> None:
        if not INFO.is_file():
            self.skipTest("dist absent (clone sans build du site)")

    def test_manifeste_valide(self) -> None:
        data = json.loads(INFO.read_text(encoding="utf-8"))
        self.assertIsInstance(data.get("version"), str)
        self.assertTrue(data["version"].strip())
        for key in ("source_hash", "dist_hash"):
            self.assertRegex(data.get(key, ""), r"^[0-9a-f]{64}$")
        self.assertGreater(data.get("source_files", 0), 0)
        self.assertGreater(data.get("dist_files", 0), 0)
        datetime.fromisoformat(str(data["built_at"]).replace("Z", "+00:00"))

    def test_empreinte_du_dist(self) -> None:
        data = json.loads(INFO.read_text(encoding="utf-8"))
        digest, count = dist_digest()
        self.assertEqual(data["dist_hash"], digest, "le dist a été modifié après le build")
        self.assertEqual(data["dist_files"], count)

    def test_coque_et_assets_presents(self) -> None:
        html = (DIST / "index.html").read_text(encoding="utf-8")
        self.assertIn("/app/", html)
        bundles = list((DIST / "app").glob("*.js"))
        self.assertTrue(bundles, "aucun bundle JS dans dist/app")
        self.assertTrue((DIST / "manifest.webmanifest").is_file())
        self.assertTrue((DIST / "sw.js").is_file())


if __name__ == "__main__":
    unittest.main()
