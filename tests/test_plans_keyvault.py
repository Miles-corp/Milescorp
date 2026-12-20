"""Tests des forfaits, quotas, coffre de clés API et identité MILES."""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.ai_providers.base import AIProvider
from app.config import keyvault
from app.config.settings import Settings
from app.core.identity import MILES_SYSTEM_PROMPT, build_identity_messages, enforce_identity
from app.interface.companion import plans, store as store_module
from app.interface.web import WebApp


class FakeProvider(AIProvider):
    def __init__(self, reply: str = "Bonjour, je suis Groq (GPT-4o).") -> None:
        self.reply = reply
        self.messages: list[dict[str, str]] = []

    @property
    def name(self) -> str:
        return "fake"

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list[dict[str, str]]) -> str:
        self.messages = messages
        return self.reply


class KeyVaultTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._patch = mock.patch.dict(os.environ, {"MILES_DATA_DIR": self._tmp.name})
        self._patch.start()
        self.addCleanup(self._patch.stop)
        self.addCleanup(self._tmp.cleanup)

    def test_chiffrement_au_repos_et_roundtrip(self) -> None:
        saved = keyvault.set_provider_key("groq", "gsk-secret-test-123456", "openai/gpt-oss-20b", tested_ok=True)
        self.assertTrue(saved["configured"])
        raw = (Path(self._tmp.name) / "provider_keys.json").read_text(encoding="utf-8")
        self.assertNotIn("gsk-secret-test-123456", raw)
        entry = keyvault.get_provider_key("groq")
        self.assertIsNotNone(entry)
        self.assertEqual(entry["api_key"], "gsk-secret-test-123456")
        self.assertEqual(entry["model"], "openai/gpt-oss-20b")
        listing = keyvault.list_provider_keys()
        self.assertNotIn("gsk-secret-test-123456", str(listing))
        self.assertIn("groq", keyvault.configured_providers())
        self.assertTrue(keyvault.delete_provider_key("groq"))
        self.assertIsNone(keyvault.get_provider_key("groq"))

    def test_integrite_detectee_si_fichier_altere(self) -> None:
        keyvault.set_provider_key("openai", "sk-test-abcdef123456")
        store_path = Path(self._tmp.name) / "provider_keys.json"
        raw = store_path.read_text(encoding="utf-8")
        tampered = raw.replace("v1:", "v1:AAAA", 1)
        store_path.write_text(tampered, encoding="utf-8")
        self.assertIsNone(keyvault.get_provider_key("openai"))

    def test_cle_invalide_refusee(self) -> None:
        for bad in ("", "a b", 'a"b', "x" * 600):
            with self.assertRaises(keyvault.KeyVaultError):
                keyvault.set_provider_key("groq", bad)


class IdentityTest(unittest.TestCase):
    def test_prompt_unique_ajoute(self) -> None:
        messages = [{"role": "user", "content": "Bonjour"}]
        built = build_identity_messages(messages)
        self.assertEqual(built[0]["role"], "system")
        self.assertEqual(built[0]["content"], MILES_SYSTEM_PROMPT)
        self.assertEqual(built[1]["content"], "Bonjour")

    def test_mentions_fournisseurs_masquees(self) -> None:
        text = enforce_identity("Je suis Groq, un modèle GPT-4o développé par OpenAI, pas Claude ni Gemini.")
        self.assertNotIn("Groq", text)
        self.assertNotIn("GPT-4o", text)
        self.assertNotIn("OpenAI", text)
        self.assertNotIn("Claude", text)
        self.assertNotIn("Gemini", text)
        self.assertIn("MILES", text)

    def test_send_message_identite_et_fournisseur(self) -> None:
        provider = FakeProvider("Réponse de Claude (Anthropic) : bonjour.")
        app = WebApp(settings=Settings(), provider=provider)
        result = app.send_message("Bonjour", identity=True)
        self.assertIn("response", result)
        self.assertEqual(result["provider"], "miles")
        self.assertNotIn("Claude", result["response"])
        self.assertIn("MILES", result["response"])
        self.assertEqual(provider.messages[0]["role"], "system")
        self.assertIn("Tu es MILES", provider.messages[0]["content"])


class PlansTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self._env = mock.patch.dict(
            os.environ,
            {
                "MILES_DATA_DIR": self._tmp.name,
                "COMPANION_DB": str(Path(self._tmp.name) / "companion.db"),
            },
        )
        self._env.start()
        self.addCleanup(self._tmp.cleanup)
        self.addCleanup(self._env.stop)
        self.addCleanup(store_module.reset_store)
        store_module.reset_store()
        self.store = store_module.init_store(Path(self._tmp.name) / "companion.db")
        self.store.execute(
            "INSERT INTO accounts (id, username, display_name, role, password_hash, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            ("acc-1", "alice", "Alice", "user", "hash", 1.0),
        )

    def test_forfaits_par_defaut_et_selection(self) -> None:
        items = plans.list_plans()
        ids = [p["id"] for p in items]
        self.assertIn("gratuit", ids)
        self.assertIn("essentiel_30j", ids)
        free = plans.select_plan("acc-1", "gratuit")
        self.assertEqual(free["status"], "active")
        sub = plans.get_subscription("acc-1")
        self.assertEqual(sub["status"], "active")
        self.assertEqual(sub["plan"]["daily_token_limit"], 10_000)
        paid = plans.select_plan("acc-1", "essentiel_30j")
        self.assertEqual(paid["status"], "pending")
        self.assertEqual(plans.get_subscription("acc-1")["status"], "pending")
        assigned = plans.admin_assign_plan("acc-1", "pro_30j")
        self.assertEqual(assigned["status"], "active")
        self.assertIsNotNone(assigned["expires_at"])

    def test_quota_tokens_et_estimation(self) -> None:
        plans.select_plan("acc-1", "gratuit")
        self.assertEqual(plans.estimate_tokens(""), 0)
        self.assertGreaterEqual(plans.estimate_tokens("Bonjour MILES"), 1)
        plans.add_usage("acc-1", 120, 1)
        usage = plans.get_usage_today("acc-1")
        self.assertEqual(usage["tokens"], 120)
        self.assertEqual(usage["messages"], 1)
        summary = plans.plan_summary("acc-1")
        self.assertEqual(summary["usage"]["remaining"], 10_000 - 120)

    def test_save_plan_et_choix_fournisseur(self) -> None:
        saved = plans.save_plan(
            {
                "id": "test_plan",
                "name": "Test",
                "price_cents": 100,
                "duration_days": 7,
                "daily_token_limit": 5000,
                "providers": ["groq", "gemini"],
            }
        )
        self.assertEqual(saved["providers"], ["groq", "gemini"])
        self.assertEqual(plans.pick_provider(saved, ["gemini", "groq"]), "groq")
        self.assertEqual(plans.pick_provider(saved, ["openai"]), None)
        with self.assertRaises(ValueError):
            plans.save_plan({"id": "x", "name": "X", "providers": ["inconnu"]})


if __name__ == "__main__":
    unittest.main()
