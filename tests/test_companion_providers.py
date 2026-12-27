"""Configuration du fournisseur générique openai_compat dans le Companion.

Invariants vérifiés :
- configuration locale via ``providers.save_key`` / ``providers.activate``
  (variables canoniques ``MILES_OPENAI_COMPAT_*``, alias lus) ;
- aucune clé, aucun identifiant d'URL dans les retours, erreurs ou réponses ;
- sonde ``test_credentials`` sans réseau réel (fabrique simulée) ;
- route admin de saisie de clé refusée via tunnel/proxy (en-têtes de
  transfert) et acceptée uniquement en direct sur la boucle locale.
"""

from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.config import keyvault, provider_config
from app.interface.companion import auth, providers
from tests.companion_test_support import CompanionStoreCase, CompanionTestServer

CLE_FACTICE = "sk-compat-test-123456"
URL_COMPAT = "https://api.exemple.tld/v1"


class _ProvidersCase(CompanionStoreCase):
    def setUp(self) -> None:
        super().setUp()
        self._data = tempfile.TemporaryDirectory()
        self._env_patch = mock.patch.dict(
            os.environ,
            {
                "MILES_DATA_DIR": self._data.name,
                "MILES_ENV_FILE": str(self.tmp / "box.env"),
                "MILES_PROVIDER": "remote",
                "MILES_REMOTE_PROVIDER": "",
                "MILES_REMOTE_API_KEY": "",
                "MILES_REMOTE_MODEL": "",
                "MILES_REMOTE_BASE_URL": "",
                "MILES_OPENAI_COMPAT_API_KEY": "",
                "MILES_API_KEY_OPENAI_COMPAT": "",
                "MILES_OPENAI_COMPAT_MODEL": "",
                "MILES_MODEL_OPENAI_COMPAT": "",
                "MILES_OPENAI_COMPAT_BASE_URL": "",
            },
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        self._data.cleanup()
        super().tearDown()

    def _env_content(self) -> str:
        path = Path(os.environ["MILES_ENV_FILE"])
        return path.read_text(encoding="utf-8") if path.is_file() else ""


class TestProvidersOpenAICompat(_ProvidersCase):
    def test_save_key_puis_activer_openai_compat(self) -> None:
        result = providers.save_key(
            "openai_compat", CLE_FACTICE, "modele-compat", base_url=URL_COMPAT + "/"
        )
        self.assertEqual(result["provider"], "openai_compat")
        self.assertEqual(result["action"], "nouvelle")
        self.assertEqual(result["model"], "modele-compat")
        self.assertTrue(result["base_url_configured"])
        self.assertNotIn(CLE_FACTICE, repr(result))

        contenu = self._env_content()
        self.assertIn(f"MILES_OPENAI_COMPAT_API_KEY={CLE_FACTICE}", contenu)
        self.assertIn("MILES_OPENAI_COMPAT_MODEL=modele-compat", contenu)
        self.assertIn(f"MILES_OPENAI_COMPAT_BASE_URL={URL_COMPAT}", contenu)
        self.assertNotIn("MILES_API_KEY_OPENAI_COMPAT=", contenu)

        catalog = providers.catalog()
        entry = next(item for item in catalog if item["id"] == "openai_compat")
        self.assertTrue(entry["configured"])
        self.assertEqual(entry["model"], "modele-compat")
        self.assertEqual(entry["base_url"], URL_COMPAT)
        self.assertNotIn(CLE_FACTICE, repr(catalog))

        activated = providers.activate("openai_compat")
        self.assertEqual(activated["provider"], "openai_compat")
        self.assertEqual(activated["model"], "modele-compat")
        self.assertNotIn(CLE_FACTICE, repr(activated))
        contenu = self._env_content()
        self.assertIn("MILES_PROVIDER=remote", contenu)
        self.assertIn("MILES_REMOTE_PROVIDER=openai_compat", contenu)
        self.assertIn(f"MILES_REMOTE_API_KEY={CLE_FACTICE}", contenu)
        self.assertIn("MILES_REMOTE_MODEL=modele-compat", contenu)
        self.assertIn(f"MILES_REMOTE_BASE_URL={URL_COMPAT}", contenu)

        entry = next(item for item in providers.catalog() if item["id"] == "openai_compat")
        self.assertTrue(entry["active"])
        statut = providers.status()
        self.assertEqual(statut["provider"], "openai_compat")
        self.assertTrue(statut["configured"])
        self.assertNotIn(CLE_FACTICE, repr(statut))

    def test_save_key_refuse_configuration_incomplete_ou_url_invalide(self) -> None:
        with self.assertRaises(ValueError):
            providers.save_key("openai_compat", CLE_FACTICE, "modele-compat")
        self.assertFalse(Path(os.environ["MILES_ENV_FILE"]).exists())
        with self.assertRaises(ValueError):
            providers.save_key(
                "openai_compat", CLE_FACTICE, "", base_url=URL_COMPAT
            )
        self.assertFalse(Path(os.environ["MILES_ENV_FILE"]).exists())
        with self.assertRaises(ValueError) as ctx:
            providers.save_key(
                "openai_compat",
                CLE_FACTICE,
                "modele-compat",
                base_url="https://utilisateur:SecretUrlPass@api.exemple.tld/v1",
            )
        self.assertNotIn("SecretUrlPass", str(ctx.exception))
        self.assertNotIn(CLE_FACTICE, str(ctx.exception))
        self.assertFalse(Path(os.environ["MILES_ENV_FILE"]).exists())
        with self.assertRaises(ValueError):
            providers.save_key(
                "openai_compat",
                CLE_FACTICE,
                "modele-compat",
                base_url="http://api.exemple.tld/v1",
            )
        self.assertFalse(Path(os.environ["MILES_ENV_FILE"]).exists())

    def test_test_credentials_openai_compat_sans_secret(self) -> None:
        with mock.patch.object(providers, "build_provider") as fabrique:
            adapter = mock.Mock()
            adapter.is_available.return_value = True
            fabrique.return_value = adapter
            resultat = providers.test_credentials(
                "openai_compat", CLE_FACTICE, "modele-compat", base_url=URL_COMPAT + "/"
            )
        self.assertTrue(resultat["available"])
        self.assertEqual(resultat["provider"], "openai_compat")
        self.assertEqual(resultat["model"], "modele-compat")
        self.assertNotIn(CLE_FACTICE, repr(resultat))
        args, kwargs = fabrique.call_args
        self.assertEqual(args[0], "openai_compat")
        self.assertEqual(kwargs["model"], "modele-compat")
        self.assertEqual(kwargs["api_key"], CLE_FACTICE)
        self.assertEqual(kwargs["base_url"], URL_COMPAT)

        manque_modele = providers.test_credentials(
            "openai_compat", CLE_FACTICE, "", base_url=URL_COMPAT
        )
        self.assertFalse(manque_modele["available"])
        self.assertEqual(manque_modele["reason"], "modèle manquant")

        url_refusee = providers.test_credentials(
            "openai_compat",
            CLE_FACTICE,
            "modele-compat",
            base_url="https://u:SecretProbePass@api.exemple.tld/v1",
        )
        self.assertFalse(url_refusee["available"])
        self.assertNotIn("SecretProbePass", repr(url_refusee))
        self.assertNotIn(CLE_FACTICE, repr(url_refusee))

    def test_activation_openai_compat_depuis_coffre(self) -> None:
        keyvault.set_provider_key("openai_compat", CLE_FACTICE, "modele-coffre")
        providers.save_base_url("openai_compat", URL_COMPAT)
        entry = next(item for item in providers.catalog() if item["id"] == "openai_compat")
        self.assertTrue(entry["configured"])
        self.assertEqual(entry["model"], "modele-coffre")
        self.assertEqual(entry["base_url"], URL_COMPAT)
        self.assertNotIn(CLE_FACTICE, repr(entry))

        resultat = providers.activate("openai_compat")
        self.assertEqual(resultat["provider"], "openai_compat")
        self.assertEqual(resultat["model"], "modele-coffre")
        contenu = self._env_content()
        self.assertIn("MILES_REMOTE_PROVIDER=openai_compat", contenu)
        self.assertIn(f"MILES_REMOTE_API_KEY={CLE_FACTICE}", contenu)
        self.assertIn("MILES_REMOTE_MODEL=modele-coffre", contenu)
        self.assertIn(f"MILES_REMOTE_BASE_URL={URL_COMPAT}", contenu)

    def test_save_key_echec_ecriture_preserve_config_precedente(self) -> None:
        providers.save_key(
            "openai_compat", "sk-ancienne-123456", "ancien-modele", base_url=URL_COMPAT
        )
        avant = self._env_content()
        with mock.patch.object(
            provider_config, "write_env", side_effect=OSError("disque plein")
        ):
            with self.assertRaises(OSError):
                providers.save_key(
                    "openai_compat",
                    "sk-nouvelle-123456",
                    "nouveau-modele",
                    base_url="https://nouveau.exemple.tld/v1",
                )
        self.assertEqual(self._env_content(), avant)

    def test_activation_sans_url_refusee_proprement(self) -> None:
        keyvault.set_provider_key("openai_compat", CLE_FACTICE, "modele-coffre")
        with self.assertRaises(ValueError) as ctx:
            providers.activate("openai_compat")
        self.assertIn("URL de base", str(ctx.exception))
        self.assertNotIn(CLE_FACTICE, str(ctx.exception))


class TestCompanionAdminProviderKey(_ProvidersCase):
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

    def _post_key(self, body: dict, headers: dict | None = None) -> dict:
        return self.server.request(
            "/api/companion/admin/providers/key",
            method="POST",
            body=body,
            csrf=self.csrf,
            headers=headers,
        )

    def test_saisie_directe_sur_la_box_configure_openai_compat(self) -> None:
        result = self._post_key(
            {
                "provider": "openai_compat",
                "api_key": CLE_FACTICE,
                "model": "modele-http",
                "base_url": URL_COMPAT + "/",
                "skip_test": True,
            }
        )
        self.assertEqual(result["status"], 200)
        payload = result["json"]
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["provider"], "openai_compat")
        self.assertEqual(payload["model"], "modele-http")
        self.assertTrue(payload["base_url_configured"])
        self.assertNotIn(CLE_FACTICE, result["body"])
        contenu = self._env_content()
        self.assertNotIn(CLE_FACTICE, contenu)
        self.assertIn(f"MILES_OPENAI_COMPAT_BASE_URL={URL_COMPAT}", contenu)
        stored = keyvault.get_provider_key("openai_compat")
        self.assertEqual(stored["api_key"], CLE_FACTICE)
        self.assertEqual(stored["model"], "modele-http")

        listing = self.server.request("/api/companion/providers")
        self.assertEqual(listing["status"], 200)
        self.assertNotIn(CLE_FACTICE, listing["body"])
        entry = next(
            item for item in listing["json"]["providers"] if item["id"] == "openai_compat"
        )
        self.assertTrue(entry["configured"])
        self.assertEqual(entry["model"], "modele-http")
        self.assertEqual(entry["base_url"], URL_COMPAT)

        activated = providers.activate("openai_compat")
        self.assertEqual(activated["model"], "modele-http")

    def test_saisie_refusee_via_tunnel_ou_proxy_avant_lecture_secret(self) -> None:
        result = self._post_key(
            {
                "provider": "openai_compat",
                "api_key": CLE_FACTICE,
                "model": "modele-http",
                "base_url": URL_COMPAT,
                "skip_test": True,
            },
            headers={
                "X-Forwarded-For": "203.0.113.10",
                "X-Forwarded-Proto": "https",
            },
        )
        self.assertEqual(result["status"], 403)
        self.assertNotIn(CLE_FACTICE, result["body"])
        self.assertIsNone(keyvault.get_provider_key("openai_compat"))
        self.assertNotIn(CLE_FACTICE, self._env_content())

    def test_echec_ecriture_url_preserve_coffre_et_env(self) -> None:
        keyvault.set_provider_key("openai_compat", CLE_FACTICE, "modele-avant")
        providers.save_base_url("openai_compat", URL_COMPAT)
        avant_env = self._env_content()
        with mock.patch.object(
            providers, "save_base_url", side_effect=OSError("disque plein")
        ):
            result = self._post_key(
                {
                    "provider": "openai_compat",
                    "api_key": "sk-nouvelle-999999",
                    "model": "modele-apres",
                    "base_url": "https://nouveau.exemple.tld/v1",
                    "skip_test": True,
                }
            )
        self.assertEqual(result["status"], 500)
        self.assertEqual(self._env_content(), avant_env)
        stored = keyvault.get_provider_key("openai_compat")
        self.assertEqual(stored["api_key"], CLE_FACTICE)
        self.assertEqual(stored["model"], "modele-avant")

    def test_echec_ecriture_coffre_rollback_url(self) -> None:
        keyvault.set_provider_key("openai_compat", CLE_FACTICE, "modele-avant")
        providers.save_base_url("openai_compat", URL_COMPAT)
        avant_env = self._env_content()
        with mock.patch.object(
            keyvault, "set_provider_key", side_effect=OSError("disque plein")
        ):
            result = self._post_key(
                {
                    "provider": "openai_compat",
                    "api_key": "sk-nouvelle-999999",
                    "model": "modele-apres",
                    "base_url": "https://nouveau.exemple.tld/v1",
                    "skip_test": True,
                }
            )
        self.assertEqual(result["status"], 500)
        self.assertEqual(self._env_content(), avant_env)
        stored = keyvault.get_provider_key("openai_compat")
        self.assertEqual(stored["api_key"], CLE_FACTICE)
        self.assertEqual(stored["model"], "modele-avant")

    def test_echec_ecriture_coffre_sans_env_precedent_nettoie_url(self) -> None:
        with mock.patch.object(
            keyvault, "set_provider_key", side_effect=OSError("disque plein")
        ):
            result = self._post_key(
                {
                    "provider": "openai_compat",
                    "api_key": CLE_FACTICE,
                    "model": "modele-http",
                    "base_url": URL_COMPAT,
                    "skip_test": True,
                }
            )
        self.assertEqual(result["status"], 500)
        self.assertFalse(Path(os.environ["MILES_ENV_FILE"]).exists())
        self.assertIsNone(keyvault.get_provider_key("openai_compat"))

    def test_url_invalide_refusee_sans_secret(self) -> None:
        result = self._post_key(
            {
                "provider": "openai_compat",
                "api_key": CLE_FACTICE,
                "model": "modele-http",
                "base_url": "https://u:SecretAdminPass@api.exemple.tld/v1",
                "skip_test": True,
            }
        )
        self.assertEqual(result["status"], 400)
        self.assertNotIn("SecretAdminPass", result["body"])
        self.assertNotIn(CLE_FACTICE, result["body"])
        self.assertIsNone(keyvault.get_provider_key("openai_compat"))


if __name__ == "__main__":
    unittest.main()
