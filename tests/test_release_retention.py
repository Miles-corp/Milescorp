"""Tests de la rétention des releases (scripts/release_retention.py).

Politique vérifiée : la nouvelle version est principale (jamais supprimée),
l'ancienne reste 14 jours après la publication de la nouvelle puis devient
expirée et peut être purgée. Les tests travaillent dans un répertoire
temporaire, sans réseau.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "scripts"))
import release_retention as rr  # noqa: E402


class ReleaseRetentionTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="miles_retention_")
        self.tmp = Path(self._tmp.name)
        self.root = self.tmp / "releases"
        self.root.mkdir()
        self.manifest = self.root / "retention-manifest.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _file(self, name: str, content: bytes) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    def _register(self, version: str, name: str, content: bytes, published: str) -> dict:
        path = self._file(name, content)
        return rr.register_release(
            self.manifest, version, path, published, root=self.root
        )

    def _read_manifest(self) -> dict:
        return json.loads(self.manifest.read_text(encoding="utf-8"))

    # ------------------------------------------------------------- register
    def test_register_calcule_sha256_et_retire_at_plus_14_jours(self) -> None:
        entry = self._register(
            "1.0.0", "miles-1.0.0.tar.gz", b"contenu-v1", "2026-12-01T10:00:00Z"
        )
        self.assertEqual(entry["version"], "1.0.0")
        self.assertEqual(entry["file"], "miles-1.0.0.tar.gz")
        self.assertEqual(entry["sha256"], hashlib.sha256(b"contenu-v1").hexdigest())
        self.assertEqual(entry["published_at"], "2026-12-01T10:00:00Z")
        # +14 jours exacts, à la seconde près.
        self.assertEqual(entry["retire_at"], "2026-12-15T10:00:00Z")
        self.assertEqual(entry["size"], len(b"contenu-v1"))

        manifest = self._read_manifest()
        self.assertEqual(manifest["schema"], 1)
        self.assertEqual(manifest["retention_days"], 14)
        self.assertEqual(len(manifest["releases"]), 1)

        listed = rr.list_releases(self.manifest, now="2026-12-01T10:00:00Z")
        self.assertEqual(listed[0]["status"], rr.STATUS_ACTIVE)
        self.assertTrue(listed[0]["principal"])
        self.assertTrue(listed[0]["file_exists"])

    def test_register_refuse_doublon_et_date_anterieure(self) -> None:
        self._register("2.0.0", "v2.tgz", b"v2", "2026-12-10T12:00:00Z")
        with self.assertRaises(rr.RetentionError):
            self._register("2.0.0", "autre.tgz", b"x", "2026-12-11T00:00:00Z")
        with self.assertRaises(rr.RetentionError):
            self._register("2.0.0-bis", "v2.tgz", b"x", "2026-12-11T00:00:00Z")
        with self.assertRaises(rr.RetentionError):
            self._register("1.9.0", "v19.tgz", b"old", "2026-12-09T00:00:00Z")
        self.assertEqual(len(self._read_manifest()["releases"]), 1)

    # -------------------------------------------- politique 14 jours / statuts
    def test_nouvelle_version_principale_et_ancienne_gardee_14_jours(self) -> None:
        self._register("1.0.0", "v1.tgz", b"v1", "2026-12-01T10:00:00Z")
        self._register("2.0.0", "v2.tgz", b"v2", "2026-12-10T12:00:00Z")

        v1, v2 = self._read_manifest()["releases"]
        # La nouvelle version est principale et retirée à +14 jours (provisoire).
        self.assertEqual(v2["published_at"], "2026-12-10T12:00:00Z")
        self.assertEqual(v2["retire_at"], "2026-12-24T12:00:00Z")
        # L'ancienne est repoussée à 14 jours après la publication de la nouvelle.
        self.assertEqual(v1["retire_at"], "2026-12-24T12:00:00Z")
        self.assertEqual(v1["superseded_by"], "2.0.0")
        self.assertEqual(v1["superseded_at"], "2026-12-10T12:00:00Z")

        # La veille du retrait : l'ancienne est encore « précédent ».
        listed = rr.list_releases(self.manifest, now="2026-12-24T11:59:59Z")
        by_version = {item["version"]: item for item in listed}
        self.assertEqual(by_version["1.0.0"]["status"], rr.STATUS_PREVIOUS)
        self.assertEqual(by_version["2.0.0"]["status"], rr.STATUS_ACTIVE)

        # À l'échéance exacte (inclus) : l'ancienne est expirée, la principale reste active.
        listed = rr.list_releases(self.manifest, now="2026-12-24T12:00:00Z")
        by_version = {item["version"]: item for item in listed}
        self.assertEqual(by_version["1.0.0"]["status"], rr.STATUS_EXPIRED)
        self.assertEqual(by_version["2.0.0"]["status"], rr.STATUS_ACTIVE)

        # Bien plus tard, sans nouvelle version : la principale n'expire jamais.
        listed = rr.list_releases(self.manifest, now="2027-06-01T00:00:00Z")
        by_version = {item["version"]: item for item in listed}
        self.assertEqual(by_version["2.0.0"]["status"], rr.STATUS_ACTIVE)
        self.assertEqual(by_version["1.0.0"]["status"], rr.STATUS_EXPIRED)

    # ------------------------------------------------------------------ prune
    def test_prune_dry_run_par_defaut_ne_supprime_rien(self) -> None:
        self._register("1.0.0", "v1.tgz", b"v1", "2026-12-01T10:00:00Z")
        self._register("2.0.0", "v2.tgz", b"v2", "2026-12-10T12:00:00Z")
        before = self.manifest.read_text(encoding="utf-8")

        summary = rr.prune(self.manifest, now="2026-12-25T00:00:00Z")
        self.assertTrue(summary["dry_run"])
        self.assertEqual(summary["deleted"], [])
        self.assertEqual([item["version"] for item in summary["would_delete"]], ["1.0.0"])
        self.assertTrue((self.root / "v1.tgz").exists())
        self.assertTrue((self.root / "v2.tgz").exists())
        self.assertEqual(self.manifest.read_text(encoding="utf-8"), before)
        self.assertFalse((self.root / "retention.log").exists())

        # Avant l'échéance, même --apply ne supprime rien (statut précédent).
        summary = rr.prune(
            self.manifest, apply=True, now="2026-12-24T11:59:59Z"
        )
        self.assertEqual(summary["deleted"], [])
        self.assertEqual(summary["would_delete"], [])
        self.assertTrue((self.root / "v1.tgz").exists())

    def test_prune_apply_supprime_uniquement_expire_et_journalise(self) -> None:
        self._register("1.0.0", "v1.tgz", b"v1", "2026-12-01T10:00:00Z")
        self._register("2.0.0", "v2.tgz", b"v2", "2026-12-10T12:00:00Z")

        summary = rr.prune(self.manifest, apply=True, now="2026-12-25T00:00:00Z")
        self.assertFalse(summary["dry_run"])
        self.assertEqual([item["version"] for item in summary["deleted"]], ["1.0.0"])
        self.assertFalse((self.root / "v1.tgz").exists())
        self.assertTrue((self.root / "v2.tgz").exists())

        v1, v2 = self._read_manifest()["releases"]
        self.assertEqual(v1["removed_at"], "2026-12-25T00:00:00Z")
        self.assertNotIn("removed_at", v2)

        log_lines = (self.root / "retention.log").read_text(encoding="utf-8").splitlines()
        records = [json.loads(line) for line in log_lines]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["action"], "prune")
        self.assertEqual(records[0]["outcome"], "deleted")
        self.assertEqual(records[0]["version"], "1.0.0")
        self.assertEqual(records[0]["file"], "v1.tgz")
        self.assertTrue(records[0]["applied"])

    def test_prune_refuse_fichier_non_liste(self) -> None:
        self._register("1.0.0", "v1.tgz", b"v1", "2026-12-01T10:00:00Z")
        self._register("2.0.0", "v2.tgz", b"v2", "2026-12-10T12:00:00Z")
        unlisted = self._file("non-liste.tgz", b"ne pas toucher")
        autre = self._file("sous/autre.bin", b"ne pas toucher non plus")

        summary = rr.prune(self.manifest, apply=True, now="2026-12-25T00:00:00Z")
        self.assertEqual([item["version"] for item in summary["deleted"]], ["1.0.0"])
        self.assertEqual(summary["refused"], [])
        self.assertTrue(unlisted.exists())
        self.assertTrue(autre.exists())
        self.assertTrue((self.root / "v2.tgz").exists())
        self.assertNotIn("non-liste.tgz", json.dumps(summary))

    def test_prune_refuse_hors_racine_et_lien_symbolique(self) -> None:
        # 1) À l'enregistrement : fichier hors de la racine autorisée refusé.
        outside_root = self.tmp / "autorise"
        outside_root.mkdir()
        outside_file = self.tmp / "ailleurs.bin"
        outside_file.write_bytes(b"secret")
        with self.assertRaises(rr.RetentionError):
            rr.register_release(
                self.manifest,
                "1.0.0",
                outside_file,
                "2026-12-01T10:00:00Z",
                root=outside_root,
            )
        self.assertFalse(self.manifest.exists())

        # 2) Manifeste altéré : chemin hors racine et chemin absolu refusés.
        self._register("2.0.0", "v2.tgz", b"v2", "2026-12-10T12:00:00Z")
        manifest = self._read_manifest()
        outside = self.tmp / "hors-racine.bin"
        outside.write_bytes(b"hors-racine")
        manifest["releases"].append(
            {
                "version": "9.0.0",
                "file": "../hors-racine.bin",
                "published_at": "2026-11-01T00:00:00Z",
                "retire_at": "2026-11-15T00:00:00Z",
                "sha256": hashlib.sha256(b"hors-racine").hexdigest(),
                "size": len(b"hors-racine"),
            }
        )
        manifest["releases"].append(
            {
                "version": "9.0.1",
                "file": str(outside).replace("\\", "/"),
                "published_at": "2026-11-01T00:00:00Z",
                "retire_at": "2026-11-15T00:00:00Z",
                "sha256": hashlib.sha256(b"hors-racine").hexdigest(),
                "size": len(b"hors-racine"),
            }
        )
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")

        problems = rr.check_manifest(self.manifest, root=self.root)
        self.assertTrue(any("hors de la racine" in p or "absolu" in p for p in problems))

        summary = rr.prune(self.manifest, apply=True, now="2026-12-25T00:00:00Z")
        self.assertEqual(summary["deleted"], [])
        self.assertEqual(len(summary["refused"]), 2)
        self.assertTrue(outside.exists())
        self.assertTrue(outside_file.exists())
        self.assertTrue((self.root / "v2.tgz").exists())
        records = [
            json.loads(line)
            for line in (self.root / "retention.log").read_text(encoding="utf-8").splitlines()
        ]
        self.assertEqual({record["outcome"] for record in records}, {"refused"})
        self.assertTrue(all(record.get("reason") for record in records))

        # 3) Lien symbolique dans la racine : refusé.
        link = self.root / "lien.tgz"
        try:
            link.symlink_to(outside)
        except (OSError, NotImplementedError):
            pass
        else:
            manifest = self._read_manifest()
            manifest["releases"].append(
                {
                    "version": "9.0.2",
                    "file": "lien.tgz",
                    "published_at": "2026-11-01T00:00:00Z",
                    "retire_at": "2026-11-15T00:00:00Z",
                    "sha256": hashlib.sha256(b"hors-racine").hexdigest(),
                    "size": len(b"hors-racine"),
                }
            )
            self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaises(rr.RetentionError):
                rr._entry_target(self.root, "lien.tgz")
            summary = rr.prune(self.manifest, apply=True, now="2026-12-25T00:00:00Z")
            self.assertEqual(summary["deleted"], [])
            self.assertTrue(outside.exists())

    def test_lien_symbolique_intermediaire_refuse(self) -> None:
        outside_dir = self.tmp / "reel-dossier"
        outside_dir.mkdir()
        (outside_dir / "f.bin").write_bytes(b"data")
        link_dir = self.root / "dossier-lien"
        try:
            link_dir.symlink_to(outside_dir, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("liens symboliques indisponibles sur ce système")
        with self.assertRaises(rr.RetentionError):
            rr._entry_target(self.root, "dossier-lien/f.bin")

    def test_prune_refuse_empreinte_divergente(self) -> None:
        self._register("1.0.0", "v1.tgz", b"v1", "2026-12-01T10:00:00Z")
        self._register("2.0.0", "v2.tgz", b"v2", "2026-12-10T12:00:00Z")
        (self.root / "v1.tgz").write_bytes(b"contenu modifie")

        summary = rr.prune(self.manifest, apply=True, now="2026-12-25T00:00:00Z")
        self.assertEqual(summary["deleted"], [])
        self.assertEqual(len(summary["refused"]), 1)
        self.assertIn("sha256", summary["refused"][0]["reason"])
        self.assertTrue((self.root / "v1.tgz").exists())
        self.assertNotIn("removed_at", self._read_manifest()["releases"][0])

    def test_prune_idempotent(self) -> None:
        self._register("1.0.0", "v1.tgz", b"v1", "2026-12-01T10:00:00Z")
        self._register("2.0.0", "v2.tgz", b"v2", "2026-12-10T12:00:00Z")

        first = rr.prune(self.manifest, apply=True, now="2026-12-25T00:00:00Z")
        self.assertEqual(len(first["deleted"]), 1)
        after_first = self.manifest.read_text(encoding="utf-8")
        log_after_first = (self.root / "retention.log").read_text(encoding="utf-8")

        second = rr.prune(self.manifest, apply=True, now="2026-12-25T00:00:00Z")
        self.assertEqual(second["deleted"], [])
        self.assertEqual(second["would_delete"], [])
        self.assertEqual(second["refused"], [])
        self.assertEqual(self.manifest.read_text(encoding="utf-8"), after_first)
        self.assertEqual((self.root / "retention.log").read_text(encoding="utf-8"), log_after_first)
        self.assertFalse((self.root / "v1.tgz").exists())

    # ------------------------------------------------------------------ check
    def test_check_coherence_fichiers_et_manifeste(self) -> None:
        self.assertEqual(
            rr.check_manifest(self.manifest),
            ["manifeste introuvable : %s" % self.manifest],
        )

        self._register("1.0.0", "v1.tgz", b"v1", "2026-12-01T10:00:00Z")
        self._register("2.0.0", "v2.tgz", b"v2", "2026-12-10T12:00:00Z")
        self.assertEqual(rr.check_manifest(self.manifest, root=self.root), [])

        # Fichier modifié : empreinte divergente détectée.
        (self.root / "v1.tgz").write_bytes(b"v1-corrompu")
        problems = rr.check_manifest(self.manifest, root=self.root)
        self.assertTrue(any("sha256" in problem for problem in problems))

        # Fichier manquant détecté.
        (self.root / "v1.tgz").unlink()
        problems = rr.check_manifest(self.manifest, root=self.root)
        self.assertTrue(any("manquant" in problem for problem in problems))

        # Après prune --apply, une entrée supprimée (removed_at) est cohérente.
        rr.prune(self.manifest, apply=True, now="2026-12-25T00:00:00Z")
        self.assertEqual(rr.check_manifest(self.manifest, root=self.root), [])

        # Incohérence de politique : retire_at != superseded_at + 14 jours.
        manifest = self._read_manifest()
        manifest["releases"][0]["retire_at"] = "2026-12-31T00:00:00Z"
        self.manifest.write_text(json.dumps(manifest), encoding="utf-8")
        problems = rr.check_manifest(self.manifest, root=self.root)
        self.assertTrue(any("14 jours" in problem for problem in problems))

    # -------------------------------------------------------------------- CLI
    def test_cli_register_list_prune_check(self) -> None:
        v1 = self._file("v1.tgz", b"v1")
        v2 = self._file("v2.tgz", b"v2")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(
                rr.main(
                    [
                        "register",
                        "--version", "1.0.0",
                        "--file", str(v1),
                        "--published-at", "2026-12-01T10:00:00Z",
                        "--manifest", str(self.manifest),
                    ]
                ),
                0,
            )
            self.assertEqual(
                rr.main(
                    [
                        "--manifest", str(self.manifest),
                        "register",
                        "--version", "2.0.0",
                        "--file", str(v2),
                        "--published-at", "2026-12-10T12:00:00Z",
                    ]
                ),
                0,
            )

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rr.main(
                [
                    "list",
                    "--manifest", str(self.manifest),
                    "--now", "2026-12-24T12:00:00Z",
                    "--json",
                ]
            )
        self.assertEqual(code, 0)
        items = {item["version"]: item for item in json.loads(out.getvalue())}
        self.assertEqual(items["1.0.0"]["status"], "expiré")
        self.assertEqual(items["2.0.0"]["status"], "actif")

        # prune sans --apply : dry-run, fichier conservé.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rr.main(
                [
                    "prune",
                    "--manifest", str(self.manifest),
                    "--now", "2026-12-25T00:00:00Z",
                ]
            )
        self.assertEqual(code, 0)
        self.assertIn("SERAIT SUPPRIMÉ", out.getvalue())
        self.assertTrue(v1.exists())

        # prune --apply : suppression réelle.
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rr.main(
                [
                    "prune",
                    "--apply",
                    "--manifest", str(self.manifest),
                    "--now", "2026-12-25T00:00:00Z",
                ]
            )
        self.assertEqual(code, 0)
        self.assertIn("SUPPRIMÉ", out.getvalue())
        self.assertFalse(v1.exists())
        self.assertTrue(v2.exists())

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = rr.main(["check", "--manifest", str(self.manifest)])
        self.assertEqual(code, 0)
        self.assertIn("OK", out.getvalue())

        # Erreur d'enregistrement (doublon) : code 1, message sur stderr.
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = rr.main(
                [
                    "register",
                    "--version", "2.0.0",
                    "--file", str(v2),
                    "--published-at", "2026-12-11T00:00:00Z",
                    "--manifest", str(self.manifest),
                ]
            )
        self.assertEqual(code, 1)
        self.assertIn("ERREUR", err.getvalue())


if __name__ == "__main__":
    unittest.main()
