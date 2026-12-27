"""Tests de l'usage par fournisseur/période et de la vérification de quota."""

from __future__ import annotations

import datetime as dt
import os
import sqlite3
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from app.interface.companion import auth, plans, store as store_module
from app.interface.companion import server as companion
from tests.companion_test_support import CompanionStoreCase, CompanionTestServer


class TestUsageParFournisseur(unittest.TestCase):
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
        for account_id in ("acc-1", "acc-2"):
            self.store.execute(
                "INSERT INTO accounts (id, username, display_name, role, password_hash, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (account_id, account_id, account_id, "user", "hash", 1.0),
            )

    def test_add_usage_global_et_par_fournisseur(self) -> None:
        plans.add_usage("acc-1", 120, 2)
        plans.add_usage("acc-1", 100, 1, provider="Groq")
        plans.add_usage("acc-1", 50, 1, provider="gemini")
        self.assertEqual(plans.get_usage_today("acc-1"), {"tokens": 270, "messages": 4})

        lignes = plans.get_usage_by_provider("acc-1", period="day")
        self.assertEqual(
            lignes,
            [
                {"provider": "groq", "tokens": 100, "messages": 1},
                {"provider": "gemini", "tokens": 50, "messages": 1},
            ],
        )
        self.assertEqual(
            plans.get_provider_usage("acc-1", "gemini"),
            {"tokens": 50, "messages": 1},
        )
        self.assertEqual(
            plans.get_provider_usage("acc-1", "openai"),
            {"tokens": 0, "messages": 0},
        )
        # Isolation entre comptes.
        self.assertEqual(plans.get_usage_by_provider("acc-2", period="day"), [])

    def test_periode_mensuelle_et_invalide(self) -> None:
        plans.add_usage("acc-1", 40, 1, provider="groq")
        mois = dt.datetime.now().strftime("%Y-%m")
        self.store.execute(
            "INSERT INTO usage_provider_daily (account_id, day, provider, tokens, messages) "
            "VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(account_id, day, provider) DO UPDATE SET "
            "tokens = tokens + excluded.tokens, messages = messages + excluded.messages",
            ("acc-1", mois + "-01", "groq", 60, 1),
        )
        self.store.execute(
            "INSERT INTO usage_provider_daily (account_id, day, provider, tokens, messages) "
            "VALUES (?, ?, ?, ?, ?)",
            ("acc-1", "2020-01-01", "groq", 999, 1),
        )
        mensuel = plans.get_usage_by_provider("acc-1", period="month")
        self.assertEqual(len(mensuel), 1)
        self.assertGreaterEqual(mensuel[0]["tokens"], 100)
        self.assertLess(mensuel[0]["tokens"], 999)
        with self.assertRaises(ValueError):
            plans.get_usage_by_provider("acc-1", period="annee")

    def test_plan_summary_expose_usage_fournisseur(self) -> None:
        plans.select_plan("acc-1", "gratuit")
        plans.add_usage("acc-1", 120, 1, provider="groq")
        summary = plans.plan_summary("acc-1")
        self.assertEqual(summary["usage"]["tokens_today"], 120)
        self.assertEqual(
            summary["usage"]["par_fournisseur"],
            [{"provider": "groq", "tokens": 120, "messages": 1}],
        )

    def test_add_usage_atomique_rollback_sur_echec(self) -> None:
        self.store.execute(
            "CREATE TRIGGER echec_fournisseur BEFORE INSERT ON usage_provider_daily "
            "BEGIN SELECT RAISE(ABORT, 'boom'); END"
        )
        with self.assertRaises(sqlite3.DatabaseError):
            plans.add_usage("acc-1", 100, 1, provider="groq")
        self.assertEqual(
            plans.get_usage_today("acc-1"), {"tokens": 0, "messages": 0}
        )
        self.assertEqual(plans.get_usage_by_provider("acc-1"), [])

    def test_validation_jour(self) -> None:
        plans.add_usage("acc-1", 10, 1, provider="groq")
        for mauvais in ("2026-13-40", "2026-1-1", "hier", "2026-02-30"):
            with self.subTest(jour=mauvais):
                with self.assertRaises(ValueError):
                    plans.get_usage_by_provider("acc-1", day=mauvais)
        jour = dt.datetime.now().strftime("%Y-%m-%d")
        self.assertEqual(
            plans.get_usage_by_provider("acc-1", day=jour),
            [{"provider": "groq", "tokens": 10, "messages": 1}],
        )


class TestLimitesFournisseursPersistees(unittest.TestCase):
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

    def test_save_plan_persiste_et_met_a_jour_les_limites(self) -> None:
        saved = plans.save_plan(
            {
                "id": "perso",
                "name": "Perso",
                "price_cents": 0,
                "duration_days": 0,
                "daily_token_limit": 1000,
                "providers": ["groq", "openai_compat"],
                "provider_daily_limits": {"groq": 200, "openai_compat": 50},
            }
        )
        self.assertEqual(
            saved["provider_daily_limits"], {"groq": 200, "openai_compat": 50}
        )
        self.assertEqual(plans.get_plan("perso")["provider_daily_limits"]["groq"], 200)
        # Mise à jour sans champ limites : les limites existantes sont conservées.
        updated = plans.save_plan(
            {
                "id": "perso",
                "name": "Perso 2",
                "providers": ["groq", "openai_compat"],
                "provider_daily_limits": {"groq": 300},
            }
        )
        self.assertEqual(updated["provider_daily_limits"], {"groq": 300})
        self.assertEqual(updated["providers"], ["groq", "openai_compat"])
        with self.assertRaises(ValueError):
            plans.save_plan(
                {"id": "x", "name": "X", "providers": ["groq"],
                 "provider_daily_limits": {"groq": -1}}
            )
        with self.assertRaises(ValueError):
            plans.save_plan(
                {"id": "x", "name": "X", "providers": ["groq"],
                 "provider_daily_limits": {"inconnu": 10}}
            )

    def test_quotas_non_stricts_refuses(self) -> None:
        base = {
            "id": "strict",
            "name": "Strict",
            "providers": ["groq"],
        }
        mauvaises = (True, False, 1.5, "10", -1, 10_000_001)
        for valeur in mauvaises:
            with self.subTest(limite_fournisseur=valeur):
                with self.assertRaises(ValueError):
                    plans.save_plan({
                        **base,
                        "provider_daily_limits": {"groq": valeur},
                    })
            if valeur is not True and valeur is not False:
                with self.subTest(limite_globale=valeur):
                    with self.assertRaises(ValueError):
                        plans.save_plan({**base, "daily_token_limit": valeur})
        # Le parseur tolérant ignore les mêmes valeurs invalides.
        self.assertEqual(
            plans._parser_limites_fournisseurs(
                '{"groq": true, "gemini": 1.5, "openai": "10", '
                '"anthropic": -1, "openai_compat": 10000001, "mistral": 50}'
            ),
            {"mistral": 50},
        )

    def test_migration_idempotente_colonne_limites(self) -> None:
        chemin = Path(self._tmp.name) / "ancienne.db"
        conn = sqlite3.connect(str(chemin))
        conn.execute(
            "CREATE TABLE plans (id TEXT PRIMARY KEY, name TEXT NOT NULL, "
            "price_cents INTEGER NOT NULL DEFAULT 0, "
            "duration_days INTEGER NOT NULL DEFAULT 0, "
            "daily_token_limit INTEGER NOT NULL DEFAULT 10000, "
            "providers TEXT NOT NULL DEFAULT '[\"groq\"]', "
            "is_free INTEGER NOT NULL DEFAULT 0, "
            "active INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL)"
        )
        conn.execute(
            "INSERT INTO plans (id, name, created_at) VALUES ('ancien', 'Ancien', 1.0)"
        )
        conn.commit()
        conn.close()
        premier = store_module.Store(chemin)
        colonnes = {
            row[1] for row in premier.query("PRAGMA table_info(plans)")
        }
        self.assertIn("provider_daily_limits", colonnes)
        ligne = premier.query_one("SELECT * FROM plans WHERE id = 'ancien'")
        self.assertEqual(ligne["provider_daily_limits"], "{}")
        premier.close()
        # Deuxième ouverture : la migration ne doit pas échouer.
        second = store_module.Store(chemin)
        self.assertIsNotNone(second.query_one("SELECT * FROM plans WHERE id = 'ancien'"))
        second.close()


class TestVerificationQuota(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = {
            "id": "test",
            "name": "Test",
            "daily_token_limit": 100,
            "providers": ["groq", "gemini"],
        }

    def test_quota_restant(self) -> None:
        self.assertEqual(plans.quota_restant(30, 100), 70)
        self.assertEqual(plans.quota_restant(120, 100), 0)
        self.assertEqual(plans.quota_restant(-5, 100), 100)

    def test_verifier_quota_jour(self) -> None:
        ok = plans.verifier_quota(
            self.plan, tokens_utilises=80, estimation=10, fournisseur="groq"
        )
        self.assertTrue(ok["autorise"])
        self.assertEqual(ok["restant"], 10)
        self.assertEqual(ok["fournisseur"], "groq")

        refuse = plans.verifier_quota(
            self.plan, tokens_utilises=95, estimation=10, fournisseur="groq"
        )
        self.assertFalse(refuse["autorise"])
        self.assertEqual(refuse["raison"], "quota_jour")
        self.assertEqual(refuse["restant"], 0)

    def test_fournisseur_non_autorise_par_le_plan(self) -> None:
        resultat = plans.verifier_quota(
            self.plan, tokens_utilises=0, estimation=10, fournisseur="openai"
        )
        self.assertFalse(resultat["autorise"])
        self.assertEqual(resultat["raison"], "fournisseur_non_autorise")

    def test_fournisseur_non_autorise_prime_sur_quota_global(self) -> None:
        # Quota global largement dépassé ET fournisseur non autorisé :
        # l'autorisation fournisseur (403) doit primer sur le quota (429).
        resultat = plans.verifier_quota(
            self.plan, tokens_utilises=1000, estimation=10, fournisseur="openai"
        )
        self.assertFalse(resultat["autorise"])
        self.assertEqual(resultat["raison"], "fournisseur_non_autorise")
        # Même règle sans fournisseur nommé quand le forfait n'autorise rien.
        plan_vide = dict(self.plan, providers=[])
        sans_fournisseur = plans.verifier_quota(
            plan_vide, tokens_utilises=1000, estimation=10
        )
        self.assertEqual(sans_fournisseur["raison"], "fournisseur_non_autorise")

    def test_plan_sans_providers_fail_closed(self) -> None:
        plan_vide = dict(self.plan, providers=[])
        avec = plans.verifier_quota(
            plan_vide, tokens_utilises=0, estimation=10, fournisseur="groq"
        )
        self.assertFalse(avec["autorise"])
        self.assertEqual(avec["raison"], "fournisseur_non_autorise")
        sans = plans.verifier_quota(plan_vide, tokens_utilises=0, estimation=10)
        self.assertFalse(sans["autorise"])
        self.assertEqual(sans["raison"], "fournisseur_non_autorise")

    def test_limite_par_fournisseur_optionnelle(self) -> None:
        refuse = plans.verifier_quota(
            self.plan,
            tokens_utilises=0,
            estimation=10,
            fournisseur="groq",
            tokens_fournisseur=45,
            limites_fournisseurs={"groq": 50},
        )
        self.assertFalse(refuse["autorise"])
        self.assertEqual(refuse["raison"], "quota_fournisseur")
        self.assertEqual(refuse["limite_fournisseur"], 50)
        self.assertEqual(refuse["restant_fournisseur"], 0)

        ok = plans.verifier_quota(
            self.plan,
            tokens_utilises=0,
            estimation=10,
            fournisseur="groq",
            tokens_fournisseur=40,
            limites_fournisseurs={"groq": 50},
        )
        self.assertTrue(ok["autorise"])
        self.assertEqual(ok["restant_fournisseur"], 0)

        via_plan = plans.verifier_quota(
            dict(self.plan, provider_daily_limits={"gemini": 20}),
            tokens_utilises=0,
            estimation=25,
            fournisseur="gemini",
            tokens_fournisseur=0,
        )
        self.assertFalse(via_plan["autorise"])
        self.assertEqual(via_plan["raison"], "quota_fournisseur")


class TestVerificationQuotaCompte(unittest.TestCase):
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

    def test_abonnement_inactif_ou_absent(self) -> None:
        resultat = plans.verifier_quota_compte("acc-1", estimation=10)
        self.assertFalse(resultat["autorise"])
        self.assertEqual(resultat["raison"], "abonnement_inactif")
        plans.select_plan("acc-1", "essentiel_30j")  # pending
        resultat = plans.verifier_quota_compte("acc-1", estimation=10)
        self.assertFalse(resultat["autorise"])
        self.assertEqual(resultat["raison"], "abonnement_inactif")

    def test_compte_actif_et_usage_fournisseur(self) -> None:
        plans.select_plan("acc-1", "gratuit")
        plans.add_usage("acc-1", 9_950, 10, provider="groq")
        refuse = plans.verifier_quota_compte("acc-1", estimation=100)
        self.assertFalse(refuse["autorise"])
        self.assertEqual(refuse["raison"], "quota_jour")
        self.assertEqual(refuse["plan"], "gratuit")

        ok = plans.verifier_quota_compte("acc-1", estimation=40)
        self.assertTrue(ok["autorise"])
        self.assertEqual(ok["restant"], 10)

        limite_fournisseur = plans.verifier_quota_compte(
            "acc-1",
            estimation=40,
            fournisseur="groq",
            limites_fournisseurs={"groq": 9_960},
        )
        self.assertFalse(limite_fournisseur["autorise"])
        self.assertEqual(limite_fournisseur["raison"], "quota_fournisseur")

    def test_limite_persistee_du_plan_appliquee_au_compte(self) -> None:
        plans.select_plan("acc-1", "gratuit")
        plans.save_plan(
            {
                "id": "gratuit",
                "name": "Gratuit",
                "price_cents": 0,
                "duration_days": 0,
                "daily_token_limit": 10_000,
                "providers": ["groq"],
                "provider_daily_limits": {"groq": 50},
                "is_free": 1,
            }
        )
        plans.add_usage("acc-1", 40, 1, provider="groq")
        refuse = plans.verifier_quota_compte(
            "acc-1", estimation=20, fournisseur="groq"
        )
        self.assertFalse(refuse["autorise"])
        self.assertEqual(refuse["raison"], "quota_fournisseur")


class TestMessageErreurFournisseurDistincte(CompanionStoreCase):
    def setUp(self) -> None:
        super().setUp()
        self.user = auth.create_account(
            "user1", "mot-de-passe-user1", role="user", store=self.store
        )
        plans.select_plan(self.user["id"], "gratuit")
        self.server = CompanionTestServer()
        self.addCleanup(self.server.close)
        login = self.server.login("user1", "mot-de-passe-user1")
        self.assertEqual(login["status"], 200)
        self.csrf = str(login["csrf"])

    def test_message_ne_renvoie_pas_429_pour_fournisseur_non_autorise(self) -> None:
        client = types.SimpleNamespace(available=True)
        with mock.patch.object(companion, "get_client", return_value=client), \
             mock.patch.object(companion.plans, "pick_provider", return_value="groq"), \
             mock.patch.object(
                 companion.plans,
                 "verifier_quota_compte",
                 return_value={"autorise": False, "raison": "fournisseur_non_autorise"},
             ):
            result = self.server.request(
                "/api/companion/message",
                method="POST",
                body={"message": "bonjour"},
                csrf=self.csrf,
            )
        self.assertNotEqual(result["status"], 429)
        self.assertEqual(result["status"], 403)
        self.assertEqual(result["json"]["code"], "provider_not_allowed")

    def test_message_quota_fournisseur_renvoie_429(self) -> None:
        client = types.SimpleNamespace(available=True)
        with mock.patch.object(companion, "get_client", return_value=client), \
             mock.patch.object(companion.plans, "pick_provider", return_value="groq"), \
             mock.patch.object(
                 companion.plans,
                 "verifier_quota_compte",
                 return_value={"autorise": False, "raison": "quota_fournisseur"},
             ):
            result = self.server.request(
                "/api/companion/message",
                method="POST",
                body={"message": "bonjour"},
                csrf=self.csrf,
            )
        self.assertEqual(result["status"], 429)
        self.assertEqual(result["json"]["code"], "quota_exceeded")

    def test_message_403_fournisseur_prime_sur_429_quota_reel(self) -> None:
        # Quota global réellement épuisé + fournisseur hors forfait :
        # verifier_quota (réel) doit renvoyer fournisseur_non_autorise -> 403.
        plans.add_usage(self.user["id"], 10_001, 1, provider="openai_compat")
        client = types.SimpleNamespace(available=True)
        with mock.patch.object(companion, "get_client", return_value=client), \
             mock.patch.object(companion.plans, "pick_provider", return_value="openai_compat"):
            result = self.server.request(
                "/api/companion/message",
                method="POST",
                body={"message": "bonjour"},
                csrf=self.csrf,
            )
        self.assertEqual(result["status"], 403)
        self.assertEqual(result["json"]["code"], "provider_not_allowed")


class TestAdminPlansLimitesFournisseursHttp(CompanionStoreCase):
    """La route admin des plans transmet, valide et renvoie les quotas par fournisseur."""

    def setUp(self) -> None:
        super().setUp()
        self.admin = auth.create_account(
            "admin1", "mot-de-passe-admin1", role="admin", store=self.store
        )
        self.server = CompanionTestServer()
        self.addCleanup(self.server.close)
        login = self.server.login("admin1", "mot-de-passe-admin1")
        self.assertEqual(login["status"], 200)
        self.csrf = str(login["csrf"])

    def test_admin_plans_save_et_lecture_des_quotas_fournisseurs(self) -> None:
        plan = {
            "id": "perso_limites",
            "name": "Perso limites",
            "price_cents": 0,
            "duration_days": 0,
            "daily_token_limit": 1000,
            "providers": ["groq", "openai_compat"],
            "provider_daily_limits": {"groq": 120, "openai_compat": 60},
            "is_free": 1,
        }
        saved = self.server.request(
            "/api/companion/admin/plans/save",
            method="POST",
            body=plan,
            csrf=self.csrf,
        )
        self.assertEqual(saved["status"], 200)
        self.assertEqual(
            saved["json"]["plan"]["provider_daily_limits"],
            {"groq": 120, "openai_compat": 60},
        )
        admin_entry = next(
            item for item in saved["json"]["plans"] if item["id"] == "perso_limites"
        )
        self.assertEqual(
            admin_entry["provider_daily_limits"], {"groq": 120, "openai_compat": 60}
        )

        listing = self.server.request("/api/companion/plans")
        self.assertEqual(listing["status"], 200)
        admin_plan = next(
            item
            for item in listing["json"]["admin_plans"]
            if item["id"] == "perso_limites"
        )
        self.assertEqual(
            admin_plan["provider_daily_limits"], {"groq": 120, "openai_compat": 60}
        )

        plans.select_plan(self.admin["id"], "perso_limites")
        summary = plans.plan_summary(self.admin["id"])
        self.assertEqual(
            summary["usage"]["provider_daily_limits"],
            {"groq": 120, "openai_compat": 60},
        )

        negative = self.server.request(
            "/api/companion/admin/plans/save",
            method="POST",
            body=dict(plan, provider_daily_limits={"groq": -1}),
            csrf=self.csrf,
        )
        self.assertEqual(negative["status"], 400)
        unknown = self.server.request(
            "/api/companion/admin/plans/save",
            method="POST",
            body=dict(plan, provider_daily_limits={"inconnu": 10}),
            csrf=self.csrf,
        )
        self.assertEqual(unknown["status"], 400)
        non_object = self.server.request(
            "/api/companion/admin/plans/save",
            method="POST",
            body=dict(plan, provider_daily_limits=["groq"]),
            csrf=self.csrf,
        )
        self.assertEqual(non_object["status"], 400)
        for valeur in (True, 1.5, "10", -1, 10_000_001):
            with self.subTest(valeur=valeur):
                refus = self.server.request(
                    "/api/companion/admin/plans/save",
                    method="POST",
                    body=dict(plan, provider_daily_limits={"groq": valeur}),
                    csrf=self.csrf,
                )
                self.assertEqual(refus["status"], 400)
        for valeur in (True, 1.5, "10", -1, 10_000_001):
            with self.subTest(limite_globale=valeur):
                refus = self.server.request(
                    "/api/companion/admin/plans/save",
                    method="POST",
                    body=dict(plan, daily_token_limit=valeur),
                    csrf=self.csrf,
                )
                self.assertEqual(refus["status"], 400)
        # Les refus n'ont pas altéré les limites persistées.
        self.assertEqual(
            plans.get_plan("perso_limites")["provider_daily_limits"],
            {"groq": 120, "openai_compat": 60},
        )


if __name__ == "__main__":
    unittest.main()
