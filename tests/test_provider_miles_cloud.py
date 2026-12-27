"""Tests du fournisseur box MILES Cloud (client de la passerelle HTTP).

Le serveur de test est un vrai ``ThreadingHTTPServer`` local sur
``127.0.0.1`` (port 0) avec passerelle réelle, SQLite temporaire, coffre dict
et upstream factice. Aucun réseau externe, aucune clé réelle.
"""

from __future__ import annotations

import io
import json
import os
import socket
import tempfile
import traceback
import unittest
import urllib.error
from unittest.mock import patch

from app.ai_providers.base import AIProvider, AIProviderError
from app.ai_providers.miles_cloud import (
    MilesCloudProvider,
    valider_base_url,
)
from app.ai_providers.registry import (
    MILES_CLOUD,
    build_provider,
    est_soutenu,
    fournisseurs_soutenus,
)
from app.routing import RoutingProvider
from tests.test_miles_cloud_http import (
    CLE_OPENAI,
    FakeUpstream,
    GatewayTestServer,
    JOUR,
)


class _FakeResp:
    def __init__(self, status: int = 200, body: bytes = b"{}") -> None:
        self.status = status
        self._body = body
        self.read_calls: list[int] = []

    def read(self, n: int = -1) -> bytes:
        self.read_calls.append(n)
        if n < 0:
            return self._body
        return self._body[:n]

    def __enter__(self) -> "_FakeResp":
        return self

    def __exit__(self, *_exc: object) -> bool:
        return False


class _ProviderCase(unittest.TestCase):
    def _serveur(self, **kwargs) -> GatewayTestServer:
        serveur = GatewayTestServer(**kwargs)
        self.addCleanup(serveur.stop)
        return serveur

    def _provider(self, serveur: GatewayTestServer, **kwargs) -> MilesCloudProvider:
        base = {
            "base_url": serveur.base_url,
            "box_id": serveur.box_id,
            "token": serveur.token,
            "timeout": 5,
        }
        base.update(kwargs)
        return MilesCloudProvider(**base)


class TestChatEtSecurite(_ProviderCase):
    def test_chat_ok_contre_serveur_reel_et_usage(self) -> None:
        env = self._serveur(
            upstream=FakeUpstream(lambda p, m, msgs, key: "Bonjour MILES")
        )
        provider = self._provider(
            env, model="modele-test", provider="openai"
        )
        self.assertIsInstance(provider, AIProvider)
        self.assertIn(env.base_url, provider.name)
        for blob in (provider.name, repr(provider), str(provider)):
            self.assertNotIn(env.token, blob)
            self.assertNotIn(CLE_OPENAI, blob)
        self.assertNotIn(CLE_OPENAI, repr(vars(provider)))

        reponse = provider.chat([{"role": "user", "content": "Bonjour"}])
        self.assertEqual(reponse, "Bonjour MILES")
        self.assertEqual(len(env.upstream.calls), 1)
        appel = env.upstream.calls[0]
        self.assertEqual(appel["provider"], "openai")
        self.assertEqual(appel["model"], "modele-test")
        self.assertEqual(appel["api_key"], CLE_OPENAI)
        self.assertEqual(
            appel["messages"], [{"role": "user", "content": "Bonjour"}]
        )
        # Usage enregistré côté passerelle, comme pour un appel HTTP direct.
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual(
            (usage["tokens"], usage["messages"], usage["cost_microcents"]),
            (2, 1, 200),
        )
        # Aucun secret dans la réponse texte du provider.
        self.assertNotIn(env.token, reponse)
        self.assertNotIn(CLE_OPENAI, reponse)

    def test_chat_system_prefixe_et_requete_envoyee(self) -> None:
        env = self._serveur(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok")
        )
        provider = self._provider(
            env, model="m", provider="openai", requested_plan="cloud_standard"
        )
        self.assertEqual(
            provider.chat(
                [{"role": "user", "content": "Question"}],
                system="Tu es utile",
            ),
            "ok",
        )
        messages = env.upstream.calls[0]["messages"]
        self.assertEqual(messages[0], {"role": "system", "content": "Tu es utile"})
        self.assertEqual(messages[1], {"role": "user", "content": "Question"})
        # Plan demandé non approuvé -> erreur publique fixe 402.
        autre = self._provider(
            env, model="m", provider="openai", requested_plan="cloud_premium"
        )
        with self.assertRaises(AIProviderError) as ctx:
            autre.chat([{"role": "user", "content": "Bonjour"}])
        self.assertEqual(
            str(ctx.exception),
            "Miles Cloud : abonnement ou plan requis (HTTP 402).",
        )
        self.assertNotIn(env.token, str(ctx.exception))

    def test_erreurs_http_sans_jeton_ni_corps(self) -> None:
        env = self._serveur()

        def boom(provider, model, messages, api_key):
            raise RuntimeError(
                f"panne api_key={api_key} token={env.token} corps-secret"
            )

        env.upstream.handler = boom
        provider = self._provider(env, provider="openai")
        with self.assertRaises(AIProviderError) as ctx:
            provider.chat([{"role": "user", "content": "Bonjour"}])
        erreur = ctx.exception
        self.assertEqual(
            str(erreur),
            "Miles Cloud : fournisseur cloud indisponible (HTTP 502).",
        )
        self.assertIsNone(erreur.__cause__)
        blobs = [
            str(erreur),
            repr(erreur),
            "".join(
                traceback.format_exception(
                    type(erreur), erreur, erreur.__traceback__
                )
            ),
        ]
        for blob in blobs:
            self.assertNotIn(env.token, blob)
            self.assertNotIn(CLE_OPENAI, blob)
            self.assertNotIn("panne", blob)
            self.assertNotIn("corps-secret", blob)

        # Jeton invalide -> 401 fixe, sans écho du jeton.
        mauvais_jeton = "mc_jeton-faux-secret-123"
        mauvais = self._provider(env, token=mauvais_jeton, provider="openai")
        with self.assertRaises(AIProviderError) as ctx2:
            mauvais.chat([{"role": "user", "content": "Bonjour"}])
        self.assertEqual(
            str(ctx2.exception),
            "Miles Cloud : authentification refusée (HTTP 401).",
        )
        self.assertNotIn(mauvais_jeton, str(ctx2.exception))
        self.assertNotIn("reason", str(ctx2.exception))

        # Quota dépassé -> 429 fixe.
        env.meter.record_usage("box-001", "openai", 200, day=JOUR)
        with self.assertRaises(AIProviderError) as ctx3:
            provider.chat([{"role": "user", "content": "Bonjour"}])
        self.assertEqual(
            str(ctx3.exception),
            "Miles Cloud : quota atteint, réessayez plus tard (HTTP 429).",
        )
        self.assertNotIn(env.token, str(ctx3.exception))

    def test_erreurs_locales_reponse_invalide_http_error_et_reseau(self) -> None:
        provider = MilesCloudProvider(
            base_url="http://127.0.0.1:9", box_id="box-001", token="mc_test"
        )
        # Réponse 200 non-JSON contenant un secret factice : jamais exposée.
        corps_secret = b"pas du json token=mc_test secret-corps"
        with patch(
            "app.ai_providers.miles_cloud._ouvrir_sans_redirection",
            return_value=_FakeResp(200, corps_secret),
        ):
            with self.assertRaises(AIProviderError) as ctx:
                provider.chat([{"role": "user", "content": "x"}])
        self.assertEqual(
            str(ctx.exception), "Miles Cloud : réponse invalide (non-JSON)."
        )
        self.assertNotIn("mc_test", str(ctx.exception))
        self.assertNotIn("secret-corps", str(ctx.exception))

        for corps in (b"{}", b'{"content": ""}', b'{"content": 12}', b"[]"):
            with self.subTest(corps=corps):
                with patch(
                    "app.ai_providers.miles_cloud._ouvrir_sans_redirection",
                    return_value=_FakeResp(200, corps),
                ):
                    with self.assertRaises(AIProviderError) as ctx2:
                        provider.chat([{"role": "user", "content": "x"}])
                self.assertIn("Miles Cloud :", str(ctx2.exception))
                self.assertNotIn("mc_test", str(ctx2.exception))
                self.assertNotIn(str(corps), str(ctx2.exception))

        # HTTPError avec corps contenant le jeton : seul le code est utilisé.
        err = urllib.error.HTTPError(
            "http://127.0.0.1:9/v1/chat",
            500,
            "boom",
            {},
            io.BytesIO(b"corps mc_test secret-corps"),
        )
        with patch(
            "app.ai_providers.miles_cloud._ouvrir_sans_redirection",
            side_effect=err,
        ):
            with self.assertRaises(AIProviderError) as ctx3:
                provider.chat([{"role": "user", "content": "x"}])
        self.assertEqual(
            str(ctx3.exception),
            "Miles Cloud : erreur du service MILES Cloud (HTTP 500).",
        )
        self.assertIsNone(ctx3.exception.__cause__)
        self.assertNotIn("mc_test", str(ctx3.exception))
        self.assertNotIn("secret-corps", str(ctx3.exception))

        # Erreurs réseau : messages fixes sans exception d'origine.
        with patch(
            "app.ai_providers.miles_cloud._ouvrir_sans_redirection",
            side_effect=urllib.error.URLError(ConnectionRefusedError("secret")),
        ):
            with self.assertRaises(AIProviderError) as ctx4:
                provider.chat([{"role": "user", "content": "x"}])
        self.assertEqual(
            str(ctx4.exception), "Impossible de joindre le service MILES Cloud."
        )
        with patch(
            "app.ai_providers.miles_cloud._ouvrir_sans_redirection",
            side_effect=TimeoutError("secret"),
        ):
            with self.assertRaises(AIProviderError) as ctx5:
                provider.chat([{"role": "user", "content": "x"}])
        self.assertEqual(
            str(ctx5.exception), "Miles Cloud : délai d'attente dépassé."
        )
        self.assertNotIn("secret", str(ctx5.exception))


class TestConfigurationEtUrl(_ProviderCase):
    def test_configuration_absente_sans_reseau(self) -> None:
        interdit = AssertionError("RESEAU INTERDIT")
        with (
            patch(
                "app.ai_providers.miles_cloud._ouvrir_sans_redirection",
                side_effect=interdit,
            ),
            patch("urllib.request.urlopen", side_effect=interdit),
            patch("socket.getaddrinfo", side_effect=interdit),
        ):
            provider = MilesCloudProvider(env={})
            self.assertEqual(
                provider.availability_probe(),
                {"disponible": False, "cause": "configure_absente", "endpoint": None},
            )
            self.assertFalse(provider.is_available())
            with self.assertRaises(AIProviderError) as ctx:
                provider.chat([{"role": "user", "content": "Bonjour"}])
            self.assertEqual(
                str(ctx.exception), "Miles Cloud : configuration incomplète."
            )
            with self.assertRaises(AIProviderError):
                provider.chat([{"role": "user", "content": "Bonjour"}], system="x")

    def test_lecture_env_et_settings_sans_fuite(self) -> None:
        env = self._serveur(
            upstream=FakeUpstream(lambda p, m, msgs, key: "via-config")
        )
        # Depuis un mapping d'environnement (sans argument explicite).
        p_env = MilesCloudProvider(
            env={
                "MILES_CLOUD_BASE_URL": env.base_url,
                "MILES_CLOUD_BOX_ID": env.box_id,
                "MILES_CLOUD_BOX_TOKEN": env.token,
            }
        )
        self.assertEqual(p_env.chat([{"role": "user", "content": "Bonjour"}]), "via-config")
        for blob in (p_env.name, repr(p_env)):
            self.assertNotIn(env.token, blob)
        # Depuis un objet settings (mapping clés miles_cloud_*).
        p_settings = MilesCloudProvider(
            settings={
                "miles_cloud_base_url": env.base_url,
                "miles_cloud_box_id": env.box_id,
                "miles_cloud_box_token": env.token,
            },
            env={},
        )
        self.assertEqual(
            p_settings.chat([{"role": "user", "content": "Bonjour"}]), "via-config"
        )

        # Objet settings non-Mapping exposant seulement .get(cle).
        class _SettingsObjet:
            def __init__(self, valeurs):
                self._valeurs = dict(valeurs)

            def get(self, cle, defaut=None):
                return self._valeurs.get(cle, defaut)

        p_settings_objet = MilesCloudProvider(
            settings=_SettingsObjet(
                {
                    "miles_cloud_base_url": env.base_url,
                    "miles_cloud_box_id": env.box_id,
                    "miles_cloud_box_token": env.token,
                }
            ),
            env={},
        )
        self.assertEqual(
            p_settings_objet.chat([{"role": "user", "content": "Bonjour"}]),
            "via-config",
        )
        for blob in (p_settings_objet.name, repr(p_settings_objet)):
            self.assertNotIn(env.token, blob)
        # Variables de processus MILES_CLOUD_* (provider_config.variable).
        with patch.dict(
            os.environ,
            {
                "MILES_ENV_FILE": os.path.join(tempfile.gettempdir(), "absent-miles.env"),
                "MILES_CLOUD_BASE_URL": env.base_url,
                "MILES_CLOUD_BOX_ID": env.box_id,
                "MILES_CLOUD_BOX_TOKEN": env.token,
            },
            clear=False,
        ):
            p_os = MilesCloudProvider()
            self.assertEqual(
                p_os.chat([{"role": "user", "content": "Bonjour"}]), "via-config"
            )
        # Jeton / box invalides : ValueError fixe sans valeur secrète.
        with self.assertRaises(ValueError) as ctx:
            MilesCloudProvider(
                base_url=env.base_url, box_id="box-001", token="mc_a b"
            )
        self.assertNotIn("mc_a b", str(ctx.exception))
        with self.assertRaises(ValueError) as ctx2:
            MilesCloudProvider(
                base_url=env.base_url, box_id="box avec espace", token="mc_test"
            )
        self.assertNotIn("mc_test", str(ctx2.exception))

    def test_base_url_http_hors_loopback_refusee_et_https_accepte_sans_dns(self) -> None:
        with patch("socket.getaddrinfo", side_effect=AssertionError("DNS INTERDIT")):
            for mauvaise in (
                "http://example.com",
                "http://example.com:8080",
                "http://10.0.0.1:8080",
                "http://192.168.1.2",
                "ftp://127.0.0.1",
                "http://user:pass@127.0.0.1:8000",
                "http://127.0.0.1:8000?x=1",
                "http://127.0.0.1:8000#frag",
                "http://",
                "http://127.0.0.1:99999",
                "http://[::1",
            ):
                with self.subTest(url=mauvaise):
                    with self.assertRaises(ValueError) as ctx:
                        valider_base_url(mauvaise)
                    self.assertNotIn("pass", str(ctx.exception))
                    self.assertNotIn("mc_", str(ctx.exception))
                    with self.assertRaises(ValueError):
                        MilesCloudProvider(
                            base_url=mauvaise, box_id="box-001", token="mc_test"
                        )
            # Boucle locale HTTP et HTTPS hors boucle locale acceptés (zéro DNS).
            self.assertEqual(
                valider_base_url("http://127.0.0.1:8000/"),
                "http://127.0.0.1:8000",
            )
            self.assertEqual(
                valider_base_url("http://localhost:8000"),
                "http://localhost:8000",
            )
            self.assertEqual(
                valider_base_url("http://[::1]:8000/"),
                "http://[::1]:8000",
            )
            self.assertEqual(
                valider_base_url("https://cloud.example.com/api/"),
                "https://cloud.example.com/api",
            )
            p = MilesCloudProvider(
                base_url="https://cloud.example.com",
                box_id="box-001",
                token="mc_test",
            )
            self.assertNotIn("mc_test", repr(p))
            self.assertIn("https://cloud.example.com", p.name)

    def test_availability_probe_sans_jeton_et_causes(self) -> None:
        env = self._serveur()
        provider = self._provider(env)
        self.assertEqual(
            provider.availability_probe(),
            {"disponible": True, "cause": "ok", "endpoint": "/health"},
        )
        self.assertTrue(provider.is_available())

        # La sonde n'envoie jamais le jeton.
        vus: list[object] = []

        def capture(req, timeout):
            vus.append((req, timeout))
            return _FakeResp(200, b'{"status":"ok"}')

        with patch(
            "app.ai_providers.miles_cloud._ouvrir_sans_redirection",
            side_effect=capture,
        ):
            self.assertEqual(
                provider.availability_probe()["cause"], "ok"
            )
        requete, timeout = vus[0]
        entetes = {k.lower(): v for k, v in requete.header_items()}
        self.assertNotIn("authorization", entetes)
        self.assertNotIn(env.token, json.dumps(requete.header_items()))
        self.assertLessEqual(timeout, 5)
        self.assertTrue(requete.full_url.endswith("/health"))

        # Causes d'échec sans détail technique.
        cas = [
            (urllib.error.HTTPError("u", 404, "n", {}, None), "endpoint_absent"),
            (urllib.error.HTTPError("u", 401, "n", {}, None), "auth_invalide"),
            (urllib.error.HTTPError("u", 503, "n", {}, None), "http_503"),
            (TimeoutError(), "delai_passe"),
            (urllib.error.URLError(ConnectionRefusedError()), "reseau_injoignable"),
        ]
        for effet, cause in cas:
            with self.subTest(cause=cause):
                with patch(
                    "app.ai_providers.miles_cloud._ouvrir_sans_redirection",
                    side_effect=effet,
                ):
                    resultat = provider.availability_probe()
                self.assertFalse(resultat["disponible"])
                self.assertEqual(resultat["cause"], cause)
                self.assertNotIn(env.token, repr(resultat))


class TestRegistreEtRoutage(_ProviderCase):
    def test_whitelist_inchangee_et_build_provider_miles_cloud(self) -> None:
        env = self._serveur(
            upstream=FakeUpstream(lambda p, m, msgs, key: "via-registre")
        )
        # La liste blanche historique n'est pas modifiée.
        self.assertEqual(
            set(fournisseurs_soutenus()),
            {"groq", "openai", "anthropic", "gemini"},
        )
        self.assertTrue(est_soutenu("groq"))
        self.assertFalse(est_soutenu("fournisseur_inconnu"))
        self.assertEqual(MILES_CLOUD, "miles_cloud")
        # Ancien comportement : modèle toujours obligatoire pour les FABRIQUES.
        with self.assertRaises(ValueError):
            build_provider("groq", model="")
        with self.assertRaises(ValueError):
            build_provider("inconnu", model="m")

        with patch.dict(
            os.environ,
            {
                "MILES_ENV_FILE": os.path.join(tempfile.gettempdir(), "absent-miles.env"),
                "MILES_CLOUD_BOX_ID": env.box_id,
            },
            clear=False,
        ):
            p = build_provider(
                "miles_cloud",
                model="modele-registre",
                api_key=env.token,
                base_url=env.base_url,
                timeout=5,
            )
            self.assertIsInstance(p, MilesCloudProvider)
            self.assertEqual(
                p.chat([{"role": "user", "content": "Bonjour"}]), "via-registre"
            )
            self.assertEqual(env.upstream.calls[0]["model"], "modele-registre")
            # Sans modèle explicite : accepté (la passerelle choisit).
            p2 = build_provider(
                "miles_cloud",
                api_key=env.token,
                base_url=env.base_url,
                timeout=5,
            )
            self.assertIsInstance(p2, MilesCloudProvider)
            self.assertEqual(
                p2.chat([{"role": "user", "content": "Bonjour"}]), "via-registre"
            )
            self.assertIsNone(env.upstream.calls[1]["model"])

    def test_routing_provider_utilise_miles_cloud_configure(self) -> None:
        env = self._serveur(
            upstream=FakeUpstream(lambda p, m, msgs, key: "via-routeur")
        )
        provider = self._provider(env, provider="openai")
        routeur = RoutingProvider(
            local=None,
            clouds={"miles_cloud": provider},
            mode="api",
            quota_restant=1000,
        )
        self.assertEqual(
            routeur.chat([{"role": "user", "content": "Analyse ce code"}]),
            "via-routeur",
        )
        self.assertEqual(routeur.derniere_route["cible"], "cloud")
        self.assertEqual(routeur.derniere_route["fournisseur"], "miles_cloud")
        self.assertEqual(len(env.upstream.calls), 1)

        # En mode auto, tâche complexe -> cloud ; tâche simple -> local absent
        # mais cloud non utilisé silencieusement (repli annoncé si local absent).
        routeur_auto = RoutingProvider(
            local=None,
            clouds={"miles_cloud": provider},
            mode="auto",
            quota_restant=1000,
        )
        self.assertEqual(
            routeur_auto.chat([{"role": "user", "content": "corrige ce bug python"}]),
            "via-routeur",
        )
        route = routeur_auto.derniere_route
        self.assertEqual(route["cible"], "cloud")
        self.assertEqual(route["reason_code"], "cloud_code")


if __name__ == "__main__":
    unittest.main()
