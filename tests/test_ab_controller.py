"""Tests du contrôleur de mise à jour A/B (fonctions sans privilège)."""

from __future__ import annotations

import importlib.machinery
import importlib.util
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "hardware" / "packages" / "usb-installer" / "miles-ab-controller"
LOADER = importlib.machinery.SourceFileLoader("miles_ab_controller", str(MODULE_PATH))
SPEC = importlib.util.spec_from_loader("miles_ab_controller", LOADER)
assert SPEC
controller = importlib.util.module_from_spec(SPEC)
LOADER.exec_module(controller)

GOOD = {
    "kind": "system-ab",
    "compatible": "miles-x86_64-ab-v1",
    "version": "1.2.0",
    "sha256": "a" * 64,
    "size": 1024,
    "bundle_url": "https://github.com/Miles-corp/Milescorp/releases/download/updates/miles-ab-1.2.0.raucb",
    "notes": "test",
}


class ManifestTest(unittest.TestCase):
    def test_manifeste_valide_accepte(self) -> None:
        result = controller.validate_manifest(dict(GOOD), "1.1.0")
        self.assertEqual(result["version"], "1.2.0")

    def test_version_identique_ou_inferieure_refusee(self) -> None:
        for installed in ("1.2.0", "1.3.0"):
            with self.assertRaises(controller.BadRequest):
                controller.validate_manifest(dict(GOOD), installed)

    def test_mauvaise_compatibilite_refusee(self) -> None:
        bad = dict(GOOD, compatible="autre-machine")
        with self.assertRaises(controller.BadRequest):
            controller.validate_manifest(bad, "1.1.0")

    def test_empreinte_invalide_refusee(self) -> None:
        bad = dict(GOOD, sha256="xyz")
        with self.assertRaises(controller.BadRequest):
            controller.validate_manifest(bad, "1.1.0")

    def test_url_non_https_refusee(self) -> None:
        bad = dict(GOOD, bundle_url="http://github.com/x.raucb")
        with self.assertRaises(controller.BadRequest):
            controller.validate_manifest(bad, "1.1.0")

    def test_hote_non_autorise_refuse(self) -> None:
        with self.assertRaises(controller.BadRequest):
            controller.check_url("https://example.com/bundle.raucb")

    def test_identifiants_dans_url_refuses(self) -> None:
        with self.assertRaises(controller.BadRequest):
            controller.check_url("https://user:pass@github.com/x")

    def test_version_tuple(self) -> None:
        self.assertEqual(controller.version_tuple("1.2.3"), (1, 2, 3))
        with self.assertRaises(controller.BadRequest):
            controller.version_tuple("1.2")

    def test_installed_version_lit_le_fichier(self) -> None:
        with mock.patch.object(Path, "read_text", return_value="2.0.0\n"):
            self.assertEqual(controller.installed_version(), "2.0.0")

    def test_installed_version_invalide_retourne_zero(self) -> None:
        with mock.patch.object(Path, "read_text", return_value="n'importe quoi"):
            self.assertEqual(controller.installed_version(), "0.0.0")


    def test_http_loopback_refuse_par_defaut(self) -> None:
        controller.ALLOW_LOOPBACK = False
        with self.assertRaises(controller.BadRequest):
            controller.check_url("http://127.0.0.1:8089/bundle.raucb")

    def test_http_loopback_accepte_en_mode_essai(self) -> None:
        controller.ALLOW_LOOPBACK = True
        try:
            controller.check_url("http://127.0.0.1:8089/bundle.raucb")
        finally:
            controller.ALLOW_LOOPBACK = False

    def test_loopback_ne_blanchit_pas_un_hote_externe(self) -> None:
        controller.ALLOW_LOOPBACK = True
        try:
            with self.assertRaises(controller.BadRequest):
                controller.check_url("http://example.com/bundle.raucb")
        finally:
            controller.ALLOW_LOOPBACK = False

if __name__ == "__main__":
    unittest.main()
