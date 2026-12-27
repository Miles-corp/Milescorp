"""Tests du branchement production de miles.py (openai_compat + routeur hybride).

Aucun réseau réel : les appels HTTP, la résolution DNS et les sondes de
disponibilité sont neutralisés par des gardes qui échouent si appelés. Un
test dédié à hôte nommé autorise uniquement la résolution DNS de validation
de l'URL (mockée vers une IP publique) et vérifie qu'aucun appel HTTP, chat
ou is_available n'a lieu. Coût hors ligne borné : hors cette validation DNS
obligatoire, la construction ne fait aucune entrée/sortie réseau et tout
appel inattendu échoue immédiatement. Toutes les valeurs sensibles sont des
clés factices de test.
"""

from __future__ import annotations

import io
import json
import os
import socket
import tempfile
import unittest
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from unittest.mock import patch

import miles
from app.ai_providers.local import LocalProvider
from app.ai_providers.openai_compat import OpenAICompatibleProvider
from app.ai_providers.remote import RemoteProvider
from app.config import keyvault
from app.config.settings import Settings
from app.interface.cli import CLI
from app.routing import RoutingProvider

CLE_ENV = "cle-factice-env-0001"
CLE_COFFRE = "cle-factice-coffre-0002"
CLE_SETTINGS = "cle-factice-settings-0003"
CLE_GROQ = "cle-factice-groq-0004"
CLE_OPENAI_VAULT = "cle-factice-openai-0005"
URL_COMPAT = "https://93.184.216.34/v1"


@contextmanager
def _env_isole(tmp: str, extra: dict[str, str] | None = None):
    """Environnement MILES hermétique : rien du poste ni du .env réel."""
    valeurs = {k: v for k, v in os.environ.items() if not k.startswith("MILES_")}
    valeurs.update(
        {
            "MILES_ENV_FILE": os.path.join(tmp, ".env"),
            "MILES_DATA_DIR": os.path.join(tmp, "data"),
        }
    )
    if extra:
        valeurs.update(extra)
    with patch.dict(os.environ, valeurs, clear=True):
        yield


@contextmanager
def _aucun_reseau():
    """Interdire toute requête HTTP, sonde ou résolution DNS pendant le bloc."""
    interdit = AssertionError("RESEAU INTERDIT PENDANT LA CONSTRUCTION")
    with (
        patch("urllib.request.urlopen", side_effect=interdit),
        patch(
            "app.ai_providers.remote._OPENER_SANS_REDIRECTION.open",
            side_effect=interdit,
        ),
        patch("socket.getaddrinfo", side_effect=interdit),
        patch("socket.create_connection", side_effect=interdit),
        patch.object(RemoteProvider, "availability_probe", side_effect=interdit),
        patch.object(RemoteProvider, "is_available", side_effect=interdit),
        patch.object(OpenAICompatibleProvider, "availability_probe", side_effect=interdit),
        patch.object(LocalProvider, "is_available", side_effect=interdit),
    ):
        yield


def _settings(tmp: str) -> Settings:
    return Settings(config_path=os.path.join(tmp, "config-absent.json"))


def _settings_avec_config(tmp: str, valeurs: dict) -> Settings:
    """Settings chargé depuis un fichier JSON explicite (valeurs brutes)."""
    chemin = os.path.join(tmp, "config.json")
    with open(chemin, "w", encoding="utf-8") as handle:
        json.dump(valeurs, handle)
    return Settings(config_path=chemin)


def _base_env(**extra: str) -> dict[str, str]:
    env = {"MILES_PROVIDER": "remote"}
    env.update(extra)
    return env


class TestOpenAiCompatProduction(unittest.TestCase):
    def test_openai_compat_construit_depuis_environnement_sans_reseau(self) -> None:
        env = _base_env(
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_MODEL="modele-env",
            MILES_OPENAI_COMPAT_API_KEY=CLE_ENV,
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                fournisseur = miles._build_provider(_settings(tmp))
        self.assertIsInstance(fournisseur, OpenAICompatibleProvider)
        self.assertEqual(fournisseur._base_url, "https://93.184.216.34")
        self.assertEqual(fournisseur._model, "modele-env")
        self.assertEqual(fournisseur._api_key, CLE_ENV)
        self.assertNotIn(CLE_ENV, fournisseur.name)
        self.assertEqual(stderr.getvalue(), "")

    def test_priorite_coffre_puis_env_puis_settings(self) -> None:
        env = _base_env(
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_MODEL="modele-env",
            MILES_OPENAI_COMPAT_API_KEY=CLE_ENV,
            MILES_REMOTE_MODEL="modele-settings",
            MILES_REMOTE_API_KEY=CLE_SETTINGS,
        )
        with tempfile.TemporaryDirectory() as tmp:
            with _env_isole(tmp, env), _aucun_reseau():
                keyvault.set_provider_key(
                    "openai_compat", CLE_COFFRE, "modele-coffre"
                )
                fournisseur_coffre = miles._build_provider(_settings(tmp))

        self.assertIsInstance(fournisseur_coffre, OpenAICompatibleProvider)
        self.assertEqual(fournisseur_coffre._model, "modele-coffre")
        self.assertEqual(fournisseur_coffre._api_key, CLE_COFFRE)

        with tempfile.TemporaryDirectory() as tmp:
            with _env_isole(tmp, env), _aucun_reseau():
                fournisseur_env = miles._build_provider(_settings(tmp))
        self.assertIsInstance(fournisseur_env, OpenAICompatibleProvider)
        self.assertEqual(fournisseur_env._model, "modele-env")
        self.assertEqual(fournisseur_env._api_key, CLE_ENV)

        env_settings = _base_env(
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL=URL_COMPAT,
            MILES_REMOTE_MODEL="modele-settings",
            MILES_REMOTE_API_KEY=CLE_SETTINGS,
        )
        with tempfile.TemporaryDirectory() as tmp:
            with _env_isole(tmp, env_settings), _aucun_reseau():
                fournisseur_settings = miles._build_provider(_settings(tmp))
        self.assertIsInstance(fournisseur_settings, OpenAICompatibleProvider)
        self.assertEqual(fournisseur_settings._model, "modele-settings")
        self.assertEqual(fournisseur_settings._api_key, CLE_SETTINGS)

    def test_openai_compat_url_depuis_env_file_et_cle_modele_du_coffre(self) -> None:
        """Le coffre ne stocke pas d'URL : l'URL vient de MILES_OPENAI_COMPAT_BASE_URL."""
        env = _base_env(MILES_REMOTE_PROVIDER="openai_compat")
        with tempfile.TemporaryDirectory() as tmp:
            with open(os.path.join(tmp, ".env"), "w", encoding="utf-8") as handle:
                handle.write(f"MILES_OPENAI_COMPAT_BASE_URL={URL_COMPAT}\n")
            with _env_isole(tmp, env), _aucun_reseau():
                keyvault.set_provider_key(
                    "openai_compat", CLE_COFFRE, "modele-coffre"
                )
                coffre = keyvault.get_provider_key("openai_compat")
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    fournisseur = miles._build_provider(_settings(tmp))
        self.assertNotIn("base_url", coffre)
        self.assertIsInstance(fournisseur, OpenAICompatibleProvider)
        self.assertEqual(fournisseur._base_url, "https://93.184.216.34")
        self.assertEqual(fournisseur._model, "modele-coffre")
        self.assertEqual(fournisseur._api_key, CLE_COFFRE)
        self.assertEqual(stderr.getvalue(), "")

    def test_openai_compat_url_env_blanche_ne_masque_pas_la_source_suivante(self) -> None:
        env = _base_env(
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL="   ",
            MILES_REMOTE_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_MODEL="modele-env",
            MILES_OPENAI_COMPAT_API_KEY=CLE_ENV,
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                fournisseur = miles._build_provider(_settings(tmp))
        self.assertIsInstance(fournisseur, OpenAICompatibleProvider)
        self.assertEqual(fournisseur._base_url, "https://93.184.216.34")
        self.assertEqual(stderr.getvalue(), "")

    def test_openai_compat_cle_settings_blanche_absente_sans_fournisseur(self) -> None:
        env = _base_env(
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_MODEL="modele-env",
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            settings = _settings_avec_config(tmp, {"remote_api_key": "   "})
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                fournisseur = miles._build_provider(settings)
        self.assertIsNone(fournisseur)
        message = stderr.getvalue()
        self.assertIn("openai_compat inutilisable", message)
        self.assertIn("Cle API manquante", message)
        self.assertNotIn(CLE_ENV, message)

    def test_openai_compat_sans_modele_ne_prend_pas_miles_default(self) -> None:
        env = _base_env(
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_API_KEY=CLE_ENV,
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                fournisseur = miles._build_provider(_settings(tmp))
        self.assertIsNone(fournisseur)
        message = stderr.getvalue()
        self.assertIn("openai_compat inutilisable", message)
        self.assertIn("Modele manquant", message)
        self.assertNotIn("miles-default", message)
        self.assertNotIn(CLE_ENV, message)

    def test_erreur_openai_compat_claire_sans_secret(self) -> None:
        env = _base_env(
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL="http://93.184.216.34/v1",
            MILES_OPENAI_COMPAT_MODEL="modele-env",
            MILES_OPENAI_COMPAT_API_KEY=CLE_ENV,
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                fournisseur = miles._build_provider(_settings(tmp))
        self.assertIsNone(fournisseur)
        message = stderr.getvalue()
        self.assertIn("openai_compat inutilisable", message)
        self.assertIn("HTTPS", message)
        self.assertNotIn(CLE_ENV, message)

    def test_sans_miles_router_comportement_inchange(self) -> None:
        env = _base_env(
            MILES_REMOTE_BASE_URL="http://legacy.local:8000",
            MILES_REMOTE_MODEL="modele-legacy",
            MILES_REMOTE_API_KEY=CLE_SETTINGS,
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            fournisseur = miles._build_provider(_settings(tmp))
        self.assertIs(type(fournisseur), RemoteProvider)
        self.assertEqual(fournisseur._base_url, "http://legacy.local:8000")
        self.assertEqual(fournisseur._model, "modele-legacy")

        env_local = {"MILES_PROVIDER": "local", "MILES_LOCAL_MODEL": "local-legacy"}
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env_local), _aucun_reseau():
            fournisseur_local = miles._build_provider(_settings(tmp))
        self.assertIsInstance(fournisseur_local, LocalProvider)
        self.assertNotIsInstance(fournisseur_local, RoutingProvider)
        self.assertEqual(fournisseur_local._model, "local-legacy")


class TestRouteurProduction(unittest.TestCase):
    def test_miles_router_construit_local_et_clouds_configures(self) -> None:
        env = _base_env(
            MILES_ROUTER="1",
            MILES_LOCAL_MODEL="modele-local",
            MILES_LOCAL_BASE_URL="http://127.0.0.1:11434",
            MILES_API_KEY_GROQ=CLE_GROQ,
            MILES_MODEL_GROQ="groq-test-modele",
            MILES_OPENAI_COMPAT_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_MODEL="compat-test-modele",
            MILES_OPENAI_COMPAT_API_KEY=CLE_COFFRE,
            # Configurations incomplètes : elles doivent être ignorées.
            MILES_API_KEY_GEMINI="cle-sans-modele",
            MILES_MODEL_ANTHROPIC="modele-sans-cle",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with _env_isole(tmp, env), _aucun_reseau():
                keyvault.set_provider_key(
                    "openai", CLE_OPENAI_VAULT, "openai-vault-modele"
                )
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    routeur = miles._build_provider(_settings(tmp))

        self.assertIsInstance(routeur, RoutingProvider)
        self.assertIsInstance(routeur._local, LocalProvider)
        self.assertEqual(routeur._local._model, "modele-local")
        self.assertEqual(
            list(routeur._clouds), ["groq", "openai", "openai_compat"]
        )
        self.assertIsInstance(routeur._clouds["groq"], RemoteProvider)
        self.assertEqual(routeur._clouds["groq"]._model, "groq-test-modele")
        self.assertEqual(routeur._clouds["groq"]._api_key, CLE_GROQ)
        self.assertIsInstance(routeur._clouds["openai"], RemoteProvider)
        self.assertEqual(
            routeur._clouds["openai"]._model, "openai-vault-modele"
        )
        self.assertEqual(routeur._clouds["openai"]._api_key, CLE_OPENAI_VAULT)
        self.assertIsInstance(
            routeur._clouds["openai_compat"], OpenAICompatibleProvider
        )
        self.assertEqual(
            routeur._clouds["openai_compat"]._model, "compat-test-modele"
        )
        self.assertEqual(routeur._clouds["openai_compat"]._api_key, CLE_COFFRE)
        self.assertEqual(routeur._mode, "auto")
        self.assertEqual(stderr.getvalue(), "")

    def test_routeur_openai_compat_url_env_blanche_ne_masque_pas_la_suivante(self) -> None:
        env = _base_env(
            MILES_ROUTER="1",
            MILES_LOCAL_MODEL="modele-local",
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL="   ",
            MILES_REMOTE_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_MODEL="compat-test-modele",
            MILES_OPENAI_COMPAT_API_KEY=CLE_ENV,
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                routeur = miles._build_provider(_settings(tmp))
        self.assertIsInstance(routeur, RoutingProvider)
        self.assertIn("openai_compat", routeur._clouds)
        self.assertIsInstance(
            routeur._clouds["openai_compat"], OpenAICompatibleProvider
        )
        self.assertEqual(
            routeur._clouds["openai_compat"]._base_url,
            "https://93.184.216.34",
        )
        self.assertEqual(stderr.getvalue(), "")

    def test_settings_modele_blanc_traite_comme_absent(self) -> None:
        env = _base_env(
            MILES_ROUTER="1",
            MILES_LOCAL_MODEL="modele-local",
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_API_KEY=CLE_ENV,
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            settings = _settings_avec_config(tmp, {"remote_model": "   \r\n  "})
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                routeur = miles._build_provider(settings)
        self.assertIsInstance(routeur, RoutingProvider)
        self.assertEqual(routeur._clouds, {})
        self.assertEqual(stderr.getvalue(), "")

    def test_settings_cle_blanche_traitee_comme_absente(self) -> None:
        env = _base_env(
            MILES_ROUTER="1",
            MILES_LOCAL_MODEL="modele-local",
            MILES_REMOTE_PROVIDER="openai_compat",
            MILES_OPENAI_COMPAT_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_MODEL="compat-test-modele",
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            settings = _settings_avec_config(tmp, {"remote_api_key": "   \r\n"})
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                routeur = miles._build_provider(settings)
        self.assertIsInstance(routeur, RoutingProvider)
        self.assertEqual(routeur._clouds, {})
        self.assertEqual(stderr.getvalue(), "")

    def test_miles_router_mode_local_force(self) -> None:
        env = _base_env(
            MILES_ROUTER="1",
            MILES_ROUTING_MODE="local",
            MILES_LOCAL_MODEL="modele-local",
            MILES_API_KEY_GROQ=CLE_GROQ,
            MILES_MODEL_GROQ="groq-test-modele",
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            routeur = miles._build_provider(_settings(tmp))
        self.assertIsInstance(routeur, RoutingProvider)
        self.assertEqual(routeur._mode, "local")
        self.assertIn("groq", routeur._clouds)
        route = routeur.choisir("corrige ce bug python")
        self.assertEqual(route["cible"], "local")
        self.assertEqual(route["fournisseur"], "local")
        self.assertTrue(route["forced"])
        self.assertEqual(route["reason_code"], "force_local")
        self.assertEqual(route["mode"], "local")
        self.assertIn("code", route["capacites"])

    def test_miles_router_mode_api_sans_cloud(self) -> None:
        env = _base_env(
            MILES_ROUTER="1",
            MILES_ROUTING_MODE="api",
            MILES_LOCAL_MODEL="modele-local",
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                routeur = miles._build_provider(_settings(tmp))
            self.assertIsInstance(routeur, RoutingProvider)
            self.assertEqual(routeur._mode, "api")
            self.assertEqual(routeur._clouds, {})
            # Sans cloud configuré, le routeur annonce le repli local.
            route = routeur.choisir("bonjour")
            self.assertEqual(route["cible"], "local")
            self.assertTrue(route["fallback"])
            self.assertEqual(route["reason_code"], "repli_local_sans_cloud")

            # Route non exécutable (aucun fournisseur) : le CLI court-circuite
            # proprement sans appel réseau ni ajout à la conversation.
            sans_fournisseur = RoutingProvider(local=None, clouds={}, mode="api")
            settings = _settings(tmp)
            cli = CLI(settings=settings, provider=sans_fournisseur)
            sortie = io.StringIO()
            with redirect_stdout(sortie):
                cli._process_input("bonjour")
        texte = sortie.getvalue()
        self.assertEqual(stderr.getvalue(), "")
        self.assertIn("[routeur : aucun fournisseur", texte)
        self.assertIn("Aucun appel effectué", texte)
        self.assertEqual(len(cli.conversation), 0)

    def test_miles_router_fournisseur_actif_via_settings(self) -> None:
        env = _base_env(
            MILES_ROUTER="1",
            MILES_REMOTE_PROVIDER="groq",
            MILES_REMOTE_API_KEY=CLE_SETTINGS,
            MILES_REMOTE_MODEL="modele-settings",
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                routeur = miles._build_provider(_settings(tmp))
        self.assertIsInstance(routeur, RoutingProvider)
        self.assertEqual(list(routeur._clouds), ["groq"])
        groq = routeur._clouds["groq"]
        self.assertIsInstance(groq, RemoteProvider)
        self.assertEqual(groq._model, "modele-settings")
        self.assertEqual(groq._api_key, CLE_SETTINGS)
        self.assertIn("api.groq.com", groq.name)
        self.assertEqual(stderr.getvalue(), "")

        env_base = dict(env, MILES_REMOTE_BASE_URL="https://proxy.example.test/v1")
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env_base), _aucun_reseau():
            routeur_base = miles._build_provider(_settings(tmp))
        self.assertIn("proxy.example.test", routeur_base._clouds["groq"].name)

    def test_miles_router_ignore_cle_sans_modele_et_defaut_invente(self) -> None:
        env = _base_env(
            MILES_ROUTER="1",
            MILES_REMOTE_PROVIDER="groq",
            MILES_REMOTE_API_KEY=CLE_SETTINGS,
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                routeur = miles._build_provider(_settings(tmp))
        self.assertIsInstance(routeur, RoutingProvider)
        self.assertEqual(routeur._clouds, {})
        self.assertEqual(stderr.getvalue(), "")

    def test_miles_router_construction_aucune_sonde_ni_reseau(self) -> None:
        env = _base_env(
            MILES_ROUTER="1",
            MILES_LOCAL_MODEL="modele-local",
            MILES_API_KEY_GROQ=CLE_GROQ,
            MILES_MODEL_GROQ="groq-test-modele",
            MILES_OPENAI_COMPAT_BASE_URL=URL_COMPAT,
            MILES_OPENAI_COMPAT_MODEL="compat-test-modele",
            MILES_OPENAI_COMPAT_API_KEY=CLE_COFFRE,
        )
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env), _aucun_reseau():
            routeur = miles._build_provider(_settings(tmp))
        self.assertIsInstance(routeur, RoutingProvider)
        self.assertEqual(
            list(routeur._clouds), ["groq", "openai_compat"]
        )
        self.assertTrue(routeur.is_available())

    def test_construction_hote_nomme_resout_uniquement_pour_validation(self) -> None:
        """Hôte nommé : seule la résolution DNS de validation a lieu.

        Le DNS est mocké vers une IP publique ; tout appel HTTP, chat, sonde
        ou is_available échoue immédiatement s'il est tenté.
        """
        env = _base_env(
            MILES_ROUTER="1",
            MILES_LOCAL_MODEL="modele-local",
            MILES_API_KEY_GROQ=CLE_GROQ,
            MILES_MODEL_GROQ="groq-test-modele",
            MILES_OPENAI_COMPAT_BASE_URL="https://api.exemple.test/v1",
            MILES_OPENAI_COMPAT_MODEL="compat-test-modele",
            MILES_OPENAI_COMPAT_API_KEY=CLE_COFFRE,
        )
        reponse_dns = [
            (
                socket.AF_INET,
                socket.SOCK_STREAM,
                socket.IPPROTO_TCP,
                "",
                ("93.184.216.34", 443),
            )
        ]
        interdit = AssertionError("APPEL RESEAU INTERDIT PENDANT LA CONSTRUCTION")
        with tempfile.TemporaryDirectory() as tmp, _env_isole(tmp, env):
            with (
                patch("socket.getaddrinfo", return_value=reponse_dns) as dns,
                patch("urllib.request.urlopen", side_effect=interdit) as urlopen,
                patch(
                    "app.ai_providers.remote._OPENER_SANS_REDIRECTION.open",
                    side_effect=interdit,
                ) as opener,
                patch("socket.create_connection", side_effect=interdit) as connexion,
                patch.object(
                    RemoteProvider, "availability_probe", side_effect=interdit
                ) as sonde_distante,
                patch.object(
                    RemoteProvider, "is_available", side_effect=interdit
                ) as dispo_distante,
                patch.object(
                    RemoteProvider, "chat", side_effect=interdit
                ) as chat_distante,
                patch.object(
                    LocalProvider, "is_available", side_effect=interdit
                ) as dispo_locale,
                patch.object(
                    LocalProvider, "chat", side_effect=interdit
                ) as chat_local,
            ):
                stderr = io.StringIO()
                with redirect_stderr(stderr):
                    routeur = miles._build_provider(_settings(tmp))
        self.assertIsInstance(routeur, RoutingProvider)
        self.assertIsInstance(
            routeur._clouds["openai_compat"], OpenAICompatibleProvider
        )
        self.assertEqual(
            routeur._clouds["openai_compat"]._base_url,
            "https://api.exemple.test",
        )
        self.assertEqual(stderr.getvalue(), "")
        # Une seule résolution DNS : celle de la validation de l'URL.
        self.assertEqual(dns.call_count, 1)
        self.assertEqual(dns.call_args.args[0], "api.exemple.test")
        self.assertEqual(dns.call_args.args[1], 443)
        self.assertFalse(urlopen.called)
        self.assertFalse(opener.called)
        self.assertFalse(connexion.called)
        self.assertFalse(sonde_distante.called)
        self.assertFalse(dispo_distante.called)
        self.assertFalse(chat_distante.called)
        self.assertFalse(dispo_locale.called)
        self.assertFalse(chat_local.called)


if __name__ == "__main__":
    unittest.main()
