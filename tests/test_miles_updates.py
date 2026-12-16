"""Tests de l'application Miles Updates (sans interface graphique)."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
MODULE = ROOT / "tools" / "miles_updates_console.py"
SPEC = importlib.util.spec_from_file_location("miles_updates_console", MODULE)
assert SPEC and SPEC.loader
updates = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(updates)


class UpdatesConsoleTest(unittest.TestCase):
    def test_nom_de_bundle_reconnu(self) -> None:
        match = updates.BUNDLE_RE.match("miles-ab-1.0.1.raucb")
        self.assertIsNotNone(match)
        self.assertEqual(match.group(1), "1.0.1")
        self.assertIsNone(updates.BUNDLE_RE.match("miles-ab-1.2.raucb"))

    def test_sha256_fichier(self) -> None:
        import hashlib

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.bin"
            path.write_bytes(b"miles")
            self.assertEqual(updates.sha256_file(path), hashlib.sha256(b"miles").hexdigest())

    def test_demande_publication_envoie_les_bons_champs(self) -> None:
        calls = []

        def fake_api(method, url, token, payload=None):
            calls.append((method, url, payload))
            return 204, None

        with mock.patch.object(updates, "api", side_effect=fake_api):
            updates.request_publication("t", "1.0.1", "miles-ab-1.0.1.raucb", "a" * 64, 10, "notes")
        method, url, payload = calls[0]
        self.assertEqual(method, "POST")
        self.assertIn("actions/workflows/publish-ab-update.yml/dispatches", url)
        self.assertEqual(payload["ref"], "main")
        self.assertEqual(payload["inputs"]["version"], "1.0.1")
        self.assertEqual(payload["inputs"]["size"], "10")

    def test_approbations_en_attente_filtrees(self) -> None:
        def fake_api(method, url, token, payload=None):
            if "workflows/" in url:
                return 200, {
                    "workflow_runs": [
                        {"id": 11, "status": "waiting", "display_title": "run", "created_at": "t"},
                        {"id": 12, "status": "completed", "display_title": "old", "created_at": "t"},
                    ]
                }
            if url.endswith("/runs/11/pending_deployments"):
                return 200, [
                    {"id": 5, "environment": {"name": "ota-production"}, "current_user_can_approve": True},
                    {"id": 6, "environment": {"name": "autre"}, "current_user_can_approve": False},
                ]
            raise AssertionError(url)

        with mock.patch.object(updates, "api", side_effect=fake_api):
            items = updates.pending_approvals("t")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["run_id"], 11)
        self.assertEqual(items[0]["environment_id"], 5)

    def test_demande_publication_iso_envoie_les_bons_champs(self) -> None:
        calls = []

        def fake_api(method, url, token, payload=None):
            calls.append((method, url, payload))
            return 204, None

        with mock.patch.object(updates, "api", side_effect=fake_api):
            updates.request_iso_publication(
                "t", "1.1.0", "miles-debian13-autoinstall-20261216-ab7.iso", "b" * 64, 2048, "notes iso"
            )
        method, url, payload = calls[0]
        self.assertEqual(method, "POST")
        self.assertIn("actions/workflows/publish-iso.yml/dispatches", url)
        self.assertEqual(payload["ref"], "main")
        self.assertEqual(payload["inputs"]["version"], "1.1.0")
        self.assertEqual(payload["inputs"]["asset_name"], "miles-debian13-autoinstall-20261216-ab7.iso")
        self.assertEqual(payload["inputs"]["size"], "2048")

    def test_demande_publication_iso_refuse_nom_invalide(self) -> None:
        with mock.patch.object(updates, "api") as fake:
            with self.assertRaises(RuntimeError):
                updates.request_iso_publication("t", "1.1.0", "../evil.sh", "b" * 64, 1, "")
        fake.assert_not_called()

    def test_approbations_liste_les_deux_workflows(self) -> None:
        def fake_api(method, url, token, payload=None):
            if "publish-ab-update.yml/runs" in url:
                return 200, {"workflow_runs": [{"id": 11, "status": "waiting", "display_title": "bundle", "created_at": "2"}]}
            if "publish-iso.yml/runs" in url:
                return 200, {"workflow_runs": [{"id": 22, "status": "waiting", "display_title": "iso", "created_at": "1"}]}
            if url.endswith("/runs/11/pending_deployments"):
                return 200, [{"id": 5, "environment": {"name": "ota-production"}, "current_user_can_approve": True}]
            if url.endswith("/runs/22/pending_deployments"):
                return 200, [{"id": 6, "environment": {"name": "ota-production"}, "current_user_can_approve": True}]
            raise AssertionError(url)

        with mock.patch.object(updates, "api", side_effect=fake_api):
            items = updates.pending_approvals("t")
        self.assertEqual(len(items), 2)
        by_run = {item["run_id"]: item for item in items}
        self.assertEqual(by_run[11]["workflow"], "publish-ab-update.yml")
        self.assertEqual(by_run[22]["workflow"], "publish-iso.yml")

    def test_approbations_incluent_demande_non_approuvable(self) -> None:
        def fake_api(method, url, token, payload=None):
            if "publish-iso.yml/runs" in url:
                return 200, {
                    "workflow_runs": [
                        {
                            "id": 33,
                            "status": "waiting",
                            "display_title": "iso",
                            "created_at": "2026-12-16T19:17:20Z",
                            "actor": {"login": "DripMind"},
                        }
                    ]
                }
            if "publish-ab-update.yml/runs" in url:
                return 200, {"workflow_runs": []}
            if url.endswith("/runs/33/pending_deployments"):
                return 200, [
                    {
                        "environment": {"id": 77, "name": "ota-production"},
                        "current_user_can_approve": False,
                        "reviewers": [
                            {"type": "User", "reviewer": {"login": "DripMind"}},
                            {"type": "User", "reviewer": {"login": "IopjklAd"}},
                        ],
                    }
                ]
            raise AssertionError(url)

        with mock.patch.object(updates, "api", side_effect=fake_api):
            items = updates.pending_approvals("t")
        self.assertEqual(len(items), 1)
        item = items[0]
        self.assertFalse(item["can_approve"])
        self.assertEqual(item["reviewers"], ["DripMind", "IopjklAd"])
        self.assertEqual(item["environment_id"], 77)
        self.assertEqual(item["actor"], "DripMind")

    def test_approbations_erreur_pending_deployments_signalee(self) -> None:
        def fake_api(method, url, token, payload=None):
            if "publish-iso.yml/runs" in url:
                return 200, {
                    "workflow_runs": [
                        {"id": 44, "status": "waiting", "display_title": "iso", "created_at": "t"}
                    ]
                }
            if "publish-ab-update.yml/runs" in url:
                return 200, {"workflow_runs": []}
            if url.endswith("/runs/44/pending_deployments"):
                return 403, {"message": "Forbidden"}
            raise AssertionError(url)

        with mock.patch.object(updates, "api", side_effect=fake_api):
            with self.assertRaises(RuntimeError) as ctx:
                updates.pending_approvals("t")
        self.assertIn("403", str(ctx.exception))

    def test_diagnostics_jeton_et_compte(self) -> None:
        def fake_api(method, url, token, payload=None):
            if url.endswith("/user"):
                return 200, {"login": "IopjklAd", "id": 5}
            if url.endswith("/repos/Miles-corp/Milescorp"):
                return 200, {"private": False}
            if url.endswith("/repos/Miles-corp/miles-iso-private"):
                return 200, {"private": True, "permissions": {"pull": True, "push": True}}
            if url.endswith("/releases/tags/isos") or url.endswith("/releases/tags/bundles"):
                return 200, {"assets": []}
            raise AssertionError(url)

        with mock.patch.object(updates, "api", side_effect=fake_api):
            diag = updates.token_diagnostics("t")
        self.assertTrue(diag["ok"])
        self.assertEqual(diag["login"], "IopjklAd")
        self.assertTrue(diag["public_access"])
        self.assertTrue(diag["private_access"] and diag["private_read"])
        self.assertTrue(diag["iso_release_ok"] and diag["bundle_release_ok"])

    def test_approbation_403_explique_permission_deployments(self) -> None:
        def fake_api(method, url, token, payload=None):
            return 403, {"message": "Resource not accessible by personal access token"}

        with mock.patch.object(updates, "api", side_effect=fake_api):
            with self.assertRaises(RuntimeError) as ctx:
                updates.decide("t", 11, 5, True)
        message = str(ctx.exception)
        self.assertIn("Deployments", message)
        self.assertIn("403", message)

    def test_approbation_envoie_state_approved(self) -> None:
        calls = []

        def fake_api(method, url, token, payload=None):
            calls.append(payload)
            return 200, []

        with mock.patch.object(updates, "api", side_effect=fake_api):
            updates.decide("t", 11, 5, True)
        self.assertEqual(calls[0]["state"], "approved")
        self.assertEqual(calls[0]["environment_ids"], [5])


if __name__ == "__main__":
    unittest.main()
