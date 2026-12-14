"""Tests de l'outil local Miles ISO Drop (sans interface graphique)."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "tools" / "miles_iso_drop.py"
SPEC = importlib.util.spec_from_file_location("miles_iso_drop", MODULE_PATH)
assert SPEC and SPEC.loader
iso_drop = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(iso_drop)


class IsoDropCoreTest(unittest.TestCase):
    def test_normalisation_des_noms_iso9660(self) -> None:
        self.assertEqual(
            iso_drop._norm("miles_source_tar.gz;1"),
            iso_drop._norm("miles-source.tar.gz"),
        )
        self.assertEqual(iso_drop._norm("PRESEED.CFG;1"), "preseedcfg")

    def test_sha256_fichier(self) -> None:
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.bin"
            path.write_bytes(b"miles")
            digest = iso_drop.sha256_file(path)
        self.assertEqual(digest, hashlib.sha256(b"miles").hexdigest())

    def test_inspect_refuse_fichier_non_iso(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pas-une.iso"
            path.write_bytes(b"not an iso")
            result = iso_drop.inspect_iso(path)
        self.assertFalse(result["ok"])
        self.assertTrue(result["errors"])

    def test_depot_public_refuse(self) -> None:
        with mock.patch.object(iso_drop, "_api", return_value=(200, {"private": False})):
            with self.assertRaises(RuntimeError) as ctx:
                iso_drop.ensure_private_repo("Miles-corp/Milescorp", "t")
        self.assertIn("public", str(ctx.exception).lower())

    def test_depot_prive_accepte(self) -> None:
        with mock.patch.object(iso_drop, "_api", return_value=(200, {"private": True})):
            result = iso_drop.ensure_private_repo("Miles-corp/prive", "t")
        self.assertTrue(result["private"])

    def test_depot_introuvable_refuse(self) -> None:
        with mock.patch.object(iso_drop, "_api", return_value=(404, {})):
            with self.assertRaises(RuntimeError):
                iso_drop.ensure_private_repo("Miles-corp/absent", "t")

    @unittest.skipUnless(os.name == "nt", "DPAPI uniquement sous Windows")
    def test_jeton_chiffre_dpapi(self) -> None:
        encrypted = iso_drop.protect_secret("jeton-de-test")
        self.assertNotIn("jeton-de-test", encrypted)
        self.assertEqual(iso_drop.unprotect_secret(encrypted), "jeton-de-test")


if __name__ == "__main__":
    unittest.main()
