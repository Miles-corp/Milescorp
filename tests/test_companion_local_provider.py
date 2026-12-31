"""IA locale (Ollama) : forfait gratuit, migration et reponse Companion.

Invariants verifies :
- l'IA locale fait partie des fournisseurs autorises par les forfaits ;
- les forfaits par defaut existants sont migres sans perdre leurs fournisseurs ;
- un compte sans forfait recoit le forfait gratuit a la connexion (sans
  ecraser un forfait pending/expire/payant) ;
- le message Companion choisit ``local`` quand aucune cle cloud n'est configuree.
"""

from __future__ import annotations

import time
import unittest
from unittest import mock

from app.interface.companion import auth, plans
from app.interface.companion import server as companion
from tests.companion_test_support import CompanionStoreCase, CompanionTestServer


class _FakeMilesClient:
    def __init__(self) -> None:
        self.available = True
        self.calls = []

    def request(self, method, path, payload=None):
        self.calls.append((method, path, payload))
        return 200, {"response": "Bonjour, je suis MILES."}


class TestPlansLocalProvider(CompanionStoreCase):
    def test_forfaits_par_defaut_autorisent_local(self) -> None:
        by_id = {plan["id"]: plan for plan in plans.list_plans()}
        self.assertIn("local", by_id["gratuit"]["providers"])
        self.assertEqual(by_id["gratuit"]["providers"][0], "local")
        self.assertIn("local", by_id["essentiel_30j"]["providers"])
        self.assertIn("local", by_id["pro_30j"]["providers"])
        self.assertIn("local", plans.PLAN_PROVIDERS)
        self.assertEqual(
            plans.pick_provider(by_id["gratuit"], ["local"]), "local"
        )
        self.assertIn("local", plans.configured_providers(["local"]))

    def test_migration_ajoute_local_sans_retirer_les_autres(self) -> None:
        self.store.execute(
            "INSERT INTO plans (id, name, price_cents, duration_days, daily_token_limit, "
            "providers, is_free, active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "gratuit",
                "Gratuit",
                0,
                0,
                10_000,
                '["groq", "openai_compat"]',
                1,
                1,
                time.time(),
            ),
        )
        plan = plans.get_plan("gratuit")
        assert plan is not None
        self.assertEqual(plan["providers"], ["local", "groq", "openai_compat"])
        # Idempotent : un second appel ne duplique pas local.
        plan2 = plans.get_plan("gratuit")
        assert plan2 is not None
        self.assertEqual(plan2["providers"], ["local", "groq", "openai_compat"])

    def test_migration_forfait_payant_ajoute_local_en_repli(self) -> None:
        self.store.execute(
            "INSERT INTO plans (id, name, price_cents, duration_days, daily_token_limit, "
            "providers, is_free, active, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                "essentiel_30j",
                "Essentiel",
                499,
                30,
                100_000,
                '["groq", "gemini"]',
                0,
                1,
                time.time(),
            ),
        )
        plan = plans.get_plan("essentiel_30j")
        assert plan is not None
        self.assertEqual(plan["providers"], ["groq", "gemini", "local"])

    def test_ensure_free_subscription_sans_ecraser_pending(self) -> None:
        account = auth.create_account(
            "user1", "mot-de-passe-user1", role="user", store=self.store
        )
        self.assertIsNone(plans.get_subscription(account["id"]))
        created = plans.ensure_free_subscription(account["id"])
        assert created is not None
        self.assertEqual(created["plan"]["id"], "gratuit")
        self.assertEqual(created["status"], "active")
        # Un forfait payant en attente n'est jamais ecrase par le gratuit.
        plans.select_plan(account["id"], "essentiel_30j")
        self.assertIsNone(plans.ensure_free_subscription(account["id"]))
        pending = plans.get_subscription(account["id"])
        assert pending is not None
        self.assertEqual(pending["plan"]["id"], "essentiel_30j")
        self.assertEqual(pending["status"], "pending")


class TestMessageLocalSansCle(CompanionStoreCase):
    def test_connexion_attribue_gratuit_et_message_choisit_local(self) -> None:
        account = auth.create_account(
            "user1", "mot-de-passe-user1", role="user", store=self.store
        )
        self.assertIsNone(plans.get_subscription(account["id"]))
        server = CompanionTestServer()
        self.addCleanup(server.close)
        login = server.login("user1", "mot-de-passe-user1")
        self.assertEqual(login["status"], 200, login["body"])
        sub = plans.get_subscription(account["id"])
        assert sub is not None
        self.assertEqual(sub["plan"]["id"], "gratuit")
        self.assertEqual(sub["status"], "active")
        fake = _FakeMilesClient()
        with mock.patch.object(companion, "get_client", return_value=fake):
            result = server.request(
                "/api/companion/message",
                method="POST",
                body={"message": "hello"},
                csrf=str(login["csrf"]),
            )
        self.assertEqual(result["status"], 200, result["body"])
        self.assertEqual(result["json"]["response"], "Bonjour, je suis MILES.")
        self.assertEqual(len(fake.calls), 1)
        self.assertEqual(fake.calls[0][2]["provider"], "local")

    def test_message_sans_forfait_et_sans_local_renvoie_no_provider(self) -> None:
        account = auth.create_account(
            "user2", "mot-de-passe-user2", role="user", store=self.store
        )
        plans.select_plan(account["id"], "gratuit")
        # Forfait volontairement sans local ni cle cloud configuree.
        plans.save_plan(
            {
                "id": "gratuit",
                "name": "Gratuit",
                "price_cents": 0,
                "duration_days": 0,
                "daily_token_limit": 10_000,
                "providers": ["groq"],
                "is_free": 1,
            }
        )
        server = CompanionTestServer()
        self.addCleanup(server.close)
        login = server.login("user2", "mot-de-passe-user2")
        self.assertEqual(login["status"], 200, login["body"])
        fake = _FakeMilesClient()
        with mock.patch.object(companion, "get_client", return_value=fake):
            result = server.request(
                "/api/companion/message",
                method="POST",
                body={"message": "hello"},
                csrf=str(login["csrf"]),
            )
        self.assertEqual(result["status"], 503, result["body"])
        self.assertEqual(result["json"]["code"], "no_provider")
        self.assertIn("IA locale", result["json"]["error"])
        self.assertEqual(fake.calls, [])


if __name__ == "__main__":
    unittest.main()
