"""Tests du fournisseur générique compatible OpenAI (Groq/OpenRouter/xAI...).

Aucun appel réseau réel : urlopen est systématiquement mocké. Aucune clé
réelle : les valeurs utilisées sont des factices de test.
"""

from __future__ import annotations

import io
import json
import os
import socket
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

from app.ai_providers.base import AIProviderError
from app.ai_providers.openai_compat import (
    TIMEOUT_MAX,
    TIMEOUT_MIN,
    OpenAICompatibleProvider,
    borner_timeout,
    valider_base_url,
)
from app.ai_providers.public_errors import (
    public_provider_error,
    technical_detail,
)
from app.ai_providers.registry import (
    GENERIC_OPENAI_COMPAT,
    build_openai_compatible,
    build_provider,
    fournisseurs_soutenus,
)
from app.ai_providers.remote import MILES_USER_AGENT

CLE_FACTICE = "sk-test-compat-12345-valeur"
MESSAGES = [{"role": "user", "content": "bonjour"}]
IP_PUBLIQUE = "93.184.216.34"


def _gai_pour(adresses: list[str]):
    def _gai(host, port, *args, **kwargs):
        resultats = []
        for ip in adresses:
            if ":" in ip:
                resultats.append(
                    (socket.AF_INET6, socket.SOCK_STREAM, 6, "", (ip, port, 0, 0))
                )
            else:
                resultats.append(
                    (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
                )
        return resultats

    return _gai


class _Resp:
    def __init__(self, status: int = 200, corps: bytes = b"{}") -> None:
        self.status = status
        self._corps = corps

    def read(self) -> bytes:
        return self._corps

    def __enter__(self) -> "_Resp":
        return self

    def __exit__(self, *args: object) -> bool:
        return False


def _http_error(code: int, corps: bytes = b'{"error":"secret sk-test-compat-12345"}'
                ) -> urllib.error.HTTPError:
    return urllib.error.HTTPError(
        "https://api.example.test/v1", code, "err", None, io.BytesIO(corps)
    )


class TestValidationUrl(unittest.TestCase):
    def setUp(self) -> None:
        self._dns = patch(
            "app.ai_providers.openai_compat.socket.getaddrinfo",
            side_effect=_gai_pour([IP_PUBLIQUE]),
        )
        self._dns.start()
        self.addCleanup(self._dns.stop)

    def test_https_valide_normalisee(self) -> None:
        self.assertEqual(
            valider_base_url("https://api.groq.com/openai/v1/"),
            "https://api.groq.com/openai/v1",
        )
        self.assertEqual(
            valider_base_url("https://api.x.ai/v1"),
            "https://api.x.ai/v1",
        )

    def test_urls_refusees(self) -> None:
        interdites = (
            "",
            "   ",
            "http://api.example.test/v1",
            "ftp://api.example.test/v1",
            "https://user:motdepasse@api.example.test/v1",
            "https://api.example.test/v1?x=1",
            "https://api.example.test/v1#frag",
            "https://localhost/v1",
            "https://127.0.0.1/v1",
            "https://10.0.0.5/v1",
            "https://192.168.1.10/v1",
            "https://169.254.169.254/v1",
            "https://[::1]/v1",
            "https://api.example.test/v1 avec espace",
        )
        for url in interdites:
            with self.subTest(url=url):
                with self.assertRaises(ValueError) as ctx:
                    valider_base_url(url)
                self.assertNotIn("motdepasse", str(ctx.exception))

    def test_liste_blanche_hotes(self) -> None:
        hotes = "api.example.test, openrouter.ai, *.openrouter.ai"
        self.assertEqual(
            valider_base_url("https://api.example.test/v1", allowed_hosts=hotes),
            "https://api.example.test/v1",
        )
        self.assertEqual(
            valider_base_url("https://openrouter.ai/api/v1", allowed_hosts=hotes),
            "https://openrouter.ai/api/v1",
        )
        self.assertEqual(
            valider_base_url("https://eu.openrouter.ai/api/v1", allowed_hosts=hotes),
            "https://eu.openrouter.ai/api/v1",
        )
        with self.assertRaises(ValueError):
            valider_base_url("https://api.autre.test/v1", allowed_hosts=hotes)

    def test_timeout_borne(self) -> None:
        self.assertEqual(borner_timeout(-5), TIMEOUT_MIN)
        self.assertEqual(borner_timeout(0), TIMEOUT_MIN)
        self.assertEqual(borner_timeout(9999), TIMEOUT_MAX)
        self.assertEqual(borner_timeout(None), 30)
        with self.assertRaises(ValueError):
            borner_timeout("pas-un-entier")

    def test_modele_obligatoire(self) -> None:
        with self.assertRaises(ValueError):
            OpenAICompatibleProvider(
                base_url="https://api.example.test/v1", model=""
            )
        with self.assertRaises(ValueError):
            OpenAICompatibleProvider(
                base_url="https://api.example.test/v1", model="modele\ninjecte"
            )


class TestSsrfResolution(unittest.TestCase):
    def test_noms_resolus_prives_refuses(self) -> None:
        for ip in (
            "10.0.0.5",
            "127.0.0.1",
            "169.254.169.254",
            "192.168.1.10",
            "240.0.0.1",
            "::1",
            "fc00::1",
            "fe80::1",
        ):
            with self.subTest(ip=ip):
                with patch(
                    "app.ai_providers.openai_compat.socket.getaddrinfo",
                    side_effect=_gai_pour([ip]),
                ):
                    with self.assertRaises(ValueError) as ctx:
                        valider_base_url("https://api.example.test/v1")
                    self.assertNotIn("api.example.test", str(ctx.exception))
                    with self.assertRaises(ValueError):
                        OpenAICompatibleProvider(
                            base_url="https://api.example.test/v1", model="m"
                        )

    def test_melange_public_et_prive_refuse(self) -> None:
        with patch(
            "app.ai_providers.openai_compat.socket.getaddrinfo",
            side_effect=_gai_pour([IP_PUBLIQUE, "10.0.0.7"]),
        ):
            with self.assertRaises(ValueError):
                valider_base_url("https://api.example.test/v1")

    def test_resolution_impossible_refusee(self) -> None:
        with patch(
            "app.ai_providers.openai_compat.socket.getaddrinfo",
            side_effect=socket.gaierror("introuvable"),
        ):
            with self.assertRaises(ValueError) as ctx:
                valider_base_url("https://api.example.test/v1")
        self.assertIn("résoudre", str(ctx.exception))

    def test_resolution_obligatoire_meme_avec_liste_blanche(self) -> None:
        with patch(
            "app.ai_providers.openai_compat.socket.getaddrinfo",
            side_effect=_gai_pour(["192.168.1.5"]),
        ):
            with self.assertRaises(ValueError):
                valider_base_url(
                    "https://api.example.test/v1",
                    allowed_hosts="api.example.test",
                )
        with patch(
            "app.ai_providers.openai_compat.socket.getaddrinfo",
            side_effect=_gai_pour([IP_PUBLIQUE]),
        ):
            self.assertEqual(
                valider_base_url(
                    "https://api.example.test/v1",
                    allowed_hosts="api.example.test",
                ),
                "https://api.example.test/v1",
            )


class TestProtocole(unittest.TestCase):
    def setUp(self) -> None:
        self._dns = patch(
            "app.ai_providers.openai_compat.socket.getaddrinfo",
            side_effect=_gai_pour([IP_PUBLIQUE]),
        )
        self._dns.start()
        self.addCleanup(self._dns.stop)

    def _provider(self, **kwargs: object) -> OpenAICompatibleProvider:
        params: dict[str, object] = {
            "base_url": "https://api.groq.com/openai/v1",
            "model": "modele-test",
            "api_key": CLE_FACTICE,
        }
        params.update(kwargs)
        return OpenAICompatibleProvider(**params)  # type: ignore[arg-type]

    def test_chat_openai_compatible_et_entetes(self) -> None:
        corps = json.dumps(
            {"choices": [{"message": {"content": "Réponse compatible"}}]}
        ).encode("utf-8")
        p = self._provider(timeout=9999)
        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            return_value=_Resp(200, corps),
        ) as m:
            reponse = p.chat(MESSAGES)
        self.assertEqual(reponse, "Réponse compatible")
        req = m.call_args[0][0]
        self.assertEqual(
            req.full_url, "https://api.groq.com/openai/v1/chat/completions"
        )
        self.assertNotIn(CLE_FACTICE, req.full_url)
        entetes = {k.lower(): v for k, v in req.headers.items()}
        self.assertEqual(entetes.get("authorization"), f"Bearer {CLE_FACTICE}")
        self.assertEqual(entetes.get("user-agent"), MILES_USER_AGENT)
        self.assertEqual(json.loads(req.data.decode())["model"], "modele-test")
        # timeout borné à TIMEOUT_MAX
        self.assertEqual(m.call_args[1]["timeout"], TIMEOUT_MAX)

    def test_sans_cle_aucun_entete_authorization(self) -> None:
        corps = json.dumps(
            {"choices": [{"message": {"content": "ok"}}]}
        ).encode("utf-8")
        p = self._provider(api_key=None)
        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            return_value=_Resp(200, corps),
        ) as m:
            self.assertEqual(p.chat(MESSAGES), "ok")
        entetes = {k.lower(): v for k, v in m.call_args[0][0].headers.items()}
        self.assertNotIn("authorization", entetes)

    def test_sonde_models_avec_cle_en_entete(self) -> None:
        p = self._provider()
        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            return_value=_Resp(200),
        ) as m:
            self.assertTrue(p.is_available())
        req = m.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.groq.com/openai/v1/models")
        entetes = {k.lower(): v for k, v in req.headers.items()}
        self.assertEqual(entetes.get("authorization"), f"Bearer {CLE_FACTICE}")
        self.assertEqual(entetes.get("user-agent"), MILES_USER_AGENT)

    def test_erreurs_publiques_sans_cle_ni_corps(self) -> None:
        p = self._provider()
        cas = (
            (400, "invalide", "invalide"),
            (401, "clé", "authentification"),
            (403, "clé", "authentification"),
            (404, "introuvable", "introuvable"),
            (429, "quota", "quota"),
            (500, "HTTP 500", None),
        )
        for code, fragment, public_fragment in cas:
            with self.subTest(code=code):
                with patch(
                    "app.ai_providers.remote.urllib.request.urlopen",
                    side_effect=_http_error(code),
                ):
                    with self.assertRaises(AIProviderError) as ctx:
                        p.chat(MESSAGES)
                message = str(ctx.exception)
                self.assertIn(fragment, message)
                self.assertNotIn(CLE_FACTICE, message)
                self.assertNotIn("secret", message)
                self.assertNotIn("{", message)
                if public_fragment:
                    self.assertIn(public_fragment, public_provider_error(ctx.exception).lower())

    def test_erreur_statut_dans_reponse_http(self) -> None:
        p = self._provider()
        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            return_value=_Resp(401, b'{"error":"sk-test-compat-12345"}'),
        ):
            with self.assertRaises(AIProviderError) as ctx:
                p.chat(MESSAGES)
        self.assertNotIn(CLE_FACTICE, str(ctx.exception))
        self.assertIn("clé", str(ctx.exception))

    def test_fuite_corps_parsing_aucun_secret(self) -> None:
        p = self._provider()
        corps = (
            b"sk-secret-XYZ corps brut non json",
            b'{"choices": [sk-secret-XYZ',
            json.dumps(["sk-secret-XYZ"]).encode("utf-8"),
            json.dumps({"choices": [{"message": {"content": ""}}]}).encode("utf-8"),
            json.dumps({"choices": [{"message": "sk-secret-XYZ"}]}).encode("utf-8"),
        )
        for contenu in corps:
            with self.subTest(contenu=contenu[:30]):
                with patch(
                    "app.ai_providers.remote.urllib.request.urlopen",
                    return_value=_Resp(200, contenu),
                ):
                    with self.assertRaises(AIProviderError) as ctx:
                        p.chat(MESSAGES)
                exc = ctx.exception
                self.assertNotIn("sk-secret-XYZ", str(exc))
                self.assertNotIn("sk-secret-XYZ", technical_detail(exc))
                self.assertNotIn("sk-secret-XYZ", public_provider_error(exc))
                self.assertNotIn("sk-secret-XYZ", repr(exc.__cause__))

    def test_redirection_3xx_refusee(self) -> None:
        p = self._provider()
        entetes = {"Location": "https://127.0.0.1/interne?token=sk-secret-XYZ"}
        erreur = urllib.error.HTTPError(
            "https://api.groq.com/openai/v1/chat/completions",
            302,
            "Found",
            entetes,
            None,
        )
        with patch(
            "app.ai_providers.remote._OPENER_SANS_REDIRECTION.open",
            side_effect=erreur,
        ) as m:
            with self.assertRaises(AIProviderError) as ctx:
                p.chat(MESSAGES)
        m.assert_called_once()
        self.assertIn("redirection", str(ctx.exception))
        self.assertIn("302", str(ctx.exception))
        self.assertNotIn("127.0.0.1", str(ctx.exception))
        self.assertNotIn("sk-secret-XYZ", str(ctx.exception))
        self.assertNotIn("sk-secret-XYZ", technical_detail(ctx.exception))

    def test_reponse_http_302_mockee_refusee(self) -> None:
        p = self._provider()
        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            return_value=_Resp(302, b"sk-secret-XYZ"),
        ):
            with self.assertRaises(AIProviderError) as ctx:
                p.chat(MESSAGES)
        self.assertIn("redirection", str(ctx.exception))
        self.assertNotIn("sk-secret-XYZ", str(ctx.exception))
        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            return_value=_Resp(302, b""),
        ):
            probe = p.availability_probe()
        self.assertFalse(probe["disponible"])
        self.assertEqual(probe["cause"], "http_302")

    def test_cle_espaces_nettoyee(self) -> None:
        p = self._provider(api_key="  cle-avec-espaces  ")
        self.assertEqual(p._api_key, "cle-avec-espaces")
        p_vide = self._provider(api_key="   ")
        self.assertIsNone(p_vide._api_key)
        with self.assertRaises(ValueError) as ctx:
            self._provider(api_key="cle\ninjectee")
        self.assertNotIn("injectee", str(ctx.exception))

    def test_delai_et_reseau_sans_secret(self) -> None:
        p = self._provider()
        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            side_effect=TimeoutError(),
        ):
            with self.assertRaises(AIProviderError) as ctx:
                p.chat(MESSAGES)
        self.assertIn("délai", str(ctx.exception))
        self.assertNotIn(CLE_FACTICE, str(ctx.exception))

        with patch(
            "app.ai_providers.remote.urllib.request.urlopen",
            side_effect=urllib.error.URLError(ConnectionRefusedError()),
        ):
            with self.assertRaises(AIProviderError) as ctx:
                p.chat(MESSAGES)
        self.assertIn("Impossible de joindre", str(ctx.exception))
        self.assertNotIn(CLE_FACTICE, str(ctx.exception))


class TestFabriqueGenerique(unittest.TestCase):
    def setUp(self) -> None:
        self._dns = patch(
            "app.ai_providers.openai_compat.socket.getaddrinfo",
            side_effect=_gai_pour([IP_PUBLIQUE]),
        )
        self._dns.start()
        self.addCleanup(self._dns.stop)

    def test_fabrique_generique_et_whitelist_inchangee(self) -> None:
        self.assertEqual(
            set(fournisseurs_soutenus()),
            {"groq", "openai", "anthropic", "gemini"},
        )
        p = build_provider(
            GENERIC_OPENAI_COMPAT,
            model="modele-test",
            base_url="https://api.openrouter.ai/api/v1",
            api_key=CLE_FACTICE,
            timeout=500,
            allowed_hosts=["api.openrouter.ai", "openrouter.ai"],
        )
        self.assertIsInstance(p, OpenAICompatibleProvider)
        self.assertIn("openai_compat", p.name)
        with self.assertRaises(ValueError):
            build_provider(
                GENERIC_OPENAI_COMPAT,
                model="m",
                base_url="http://api.openrouter.ai/api/v1",
            )

    def test_configuration_par_environnement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                "MILES_ENV_FILE": os.path.join(tmp, ".env"),
                "MILES_OPENAI_COMPAT_BASE_URL": "https://api.x.ai/v1",
                "MILES_OPENAI_COMPAT_MODEL": "grok-test",
                "MILES_OPENAI_COMPAT_API_KEY": CLE_FACTICE,
                "MILES_OPENAI_COMPAT_ALLOWED_HOSTS": "api.x.ai",
            }
            with patch.dict(os.environ, env, clear=False):
                p = build_openai_compatible()
            self.assertIsInstance(p, OpenAICompatibleProvider)
            self.assertIn("api.x.ai", p.name)
            self.assertEqual(p._model, "grok-test")
            self.assertEqual(p._api_key, CLE_FACTICE)

    def test_configuration_espaces_nettoyes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                "MILES_ENV_FILE": os.path.join(tmp, ".env"),
                "MILES_OPENAI_COMPAT_BASE_URL": "  https://api.x.ai/v1  ",
                "MILES_OPENAI_COMPAT_MODEL": "  grok-test  ",
                "MILES_OPENAI_COMPAT_API_KEY": "  cle-env-espaces  ",
            }
            with patch.dict(os.environ, env, clear=False):
                p = build_openai_compatible()
            self.assertEqual(p._model, "grok-test")
            self.assertEqual(p._api_key, "cle-env-espaces")
            self.assertIn("api.x.ai", p.name)

    def test_aucune_valeur_inventee(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env = {
                "MILES_ENV_FILE": os.path.join(tmp, ".env"),
                "MILES_OPENAI_COMPAT_BASE_URL": "",
                "MILES_OPENAI_COMPAT_MODEL": "",
                "MILES_OPENAI_COMPAT_API_KEY": "",
                "MILES_API_KEY_OPENAI_COMPAT": "",
            }
            with patch.dict(os.environ, env, clear=False):
                with self.assertRaises(ValueError):
                    build_openai_compatible()


class TestCatalogueCompagnon(unittest.TestCase):
    def test_openai_compat_present_catalogue_et_coffre(self) -> None:
        from app.config import keyvault
        from app.interface.companion import providers

        self.assertIn("openai_compat", keyvault.PROVIDERS)
        self.assertEqual(keyvault.DEFAULT_MODELS.get("openai_compat"), "")
        items = providers.catalog()
        ids = [item["id"] for item in items]
        self.assertIn("openai_compat", ids)
        entry = next(item for item in items if item["id"] == "openai_compat")
        self.assertEqual(entry["label"], "Compatible OpenAI")
        self.assertTrue(entry["requires_key"])
        self.assertEqual(entry["mode"], "distant")

    def test_coffre_openai_compat_sans_modele_invente(self) -> None:
        from app.config import keyvault

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {"MILES_DATA_DIR": tmp}):
                listing = keyvault.list_provider_keys()
                entry = next(item for item in listing if item["provider"] == "openai_compat")
                self.assertFalse(entry["configured"])
                self.assertEqual(entry["model"], "")
                saved = keyvault.set_provider_key(
                    "openai_compat", CLE_FACTICE, "modele-compat-test"
                )
                self.assertEqual(saved["model"], "modele-compat-test")
                stored = keyvault.get_provider_key("openai_compat")
                self.assertIsNotNone(stored)
                self.assertEqual(stored["api_key"], CLE_FACTICE)
                self.assertIn("openai_compat", keyvault.configured_providers())

    def test_catalogue_detecte_configuration_env_openai_compat(self) -> None:
        from app.interface.companion import providers

        with tempfile.TemporaryDirectory() as tmp:
            env = {
                "MILES_ENV_FILE": os.path.join(tmp, ".env"),
                "MILES_DATA_DIR": os.path.join(tmp, "data"),
                "MILES_PROVIDER": "remote",
                "MILES_REMOTE_PROVIDER": "openai_compat",
                "MILES_OPENAI_COMPAT_BASE_URL": "https://api.x.ai/v1",
                "MILES_OPENAI_COMPAT_MODEL": "modele-compat-test",
                "MILES_OPENAI_COMPAT_API_KEY": CLE_FACTICE,
            }
            with patch.dict(os.environ, env, clear=False):
                items = providers.catalog()
                entry = next(item for item in items if item["id"] == "openai_compat")
                self.assertTrue(entry["configured"])
                self.assertTrue(entry["active"])
                self.assertEqual(entry["model"], "modele-compat-test")
                self.assertEqual(providers.key_for("openai_compat"), CLE_FACTICE)


if __name__ == "__main__":
    unittest.main()
