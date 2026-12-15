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
