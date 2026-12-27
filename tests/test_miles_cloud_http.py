"""Tests de l'API HTTP MILES Cloud (serveur réel sur 127.0.0.1, hors ligne).

Un vrai serveur ``ThreadingHTTPServer`` écoute sur ``127.0.0.1`` port 0 avec
une passerelle réelle (SQLite temporaire, coffre dict, upstream factice).
Aucun réseau externe n'est utilisé ; aucune clé réelle n'est présente.
"""

from __future__ import annotations

import datetime as dt
import http.client
import json
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import patch

from app.miles_cloud.gateway import (
    ERROR_INVALID_REQUEST,
    ERROR_METERING_FAILED,
    ERROR_PLAN_REQUIRED,
    ERROR_PROVIDER_NOT_ALLOWED,
    ERROR_PROVIDER_UNAVAILABLE,
    ERROR_QUOTA_EXCEEDED,
    ERROR_UNAUTHORIZED,
    ERROR_UPSTREAM_FAILED,
    CloudRequest,
    GatewayError,
    MilesCloudGateway,
)
from app.miles_cloud.http_api import (
    STATUS_BY_ERROR,
    build_gateway_from_config,
    charger_config,
    create_server,
    make_handler,
    serve,
)
from app.miles_cloud.models import PlanConfigError, load_plans_from_dict
from app.miles_cloud.tenants import TenantStore
from app.miles_cloud.metering import UsageMeter
from app.miles_cloud.vault import DictVault

JOUR = "2026-12-27"
CLE_GROQ = "sk-groq-secret-AAA111"
CLE_OPENAI = "sk-openai-secret-BBB222"
_MARQUE = object()


def horloge_fixe() -> dt.datetime:
    return dt.datetime(2026, 12, 27, 10, 0, 0, tzinfo=dt.timezone.utc)


def config_plans() -> list[dict[str, Any]]:
    return [
        {
            "id": "local",
            "name": "Local (gratuit)",
            "monthly_price_cents": 0,
            "allowed_providers": ["local"],
        },
        {
            "id": "cloud_standard",
            "name": "MILES Cloud Standard",
            "monthly_price_cents": None,
            "daily_token_limit": 200,
            "monthly_token_limit": 1000,
            "allowed_providers": ["groq", "openai"],
            "provider_daily_limits": {"groq": 60},
            "provider_monthly_limits": {"openai": 300},
        },
        {
            "id": "cloud_premium",
            "name": "MILES Cloud Premium",
            "monthly_price_cents": None,
            "daily_token_limit": 1000,
            "monthly_token_limit": 5000,
            "allowed_providers": ["groq", "openai", "anthropic"],
        },
    ]


class FakeUpstream:
    """Upstream simulé : expose ``chat(provider, model, messages, api_key)``."""

    def __init__(self, handler=None) -> None:
        self.calls: list[dict[str, Any]] = []
        self.lock = threading.Lock()
        self.handler = handler or (
            lambda provider, model, messages, api_key: "Réponse simulée"
        )

    def chat(self, provider, model, messages, api_key):
        with self.lock:
            self.calls.append(
                {
                    "provider": provider,
                    "model": model,
                    "messages": messages,
                    "api_key": api_key,
                }
            )
        return self.handler(provider, model, messages, api_key)


class GatewayTestServer:
    """Serveur HTTP réel + passerelle + SQLite temporaire (fixture réutilisable)."""

    def __init__(
        self,
        *,
        plans_config=None,
        box_plan: str | None = "cloud_standard",
        upstream: Any = None,
        vault: Any = _MARQUE,
        tariffs: Any = _MARQUE,
        max_body_bytes: int = 4096,
        request_timeout: float = 10.0,
        clock=horloge_fixe,
    ) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.path = self.tmp / "miles_cloud.db"
        self.plans = load_plans_from_dict(
            config_plans() if plans_config is None else plans_config
        )
        self.tenants = TenantStore(self.path)
        self.meter = UsageMeter(self.path, plans=self.plans, clock=clock)
        self.cred = self.tenants.issue("box-001")
        self.token = self.cred.token
        self.box_id = self.cred.box_id
        if box_plan is not None:
            self.meter.assign_plan(self.box_id, box_plan)
        if vault is _MARQUE:
            vault = DictVault({"groq": CLE_GROQ, "openai": CLE_OPENAI})
        if upstream is None:
            upstream = FakeUpstream()
        if tariffs is _MARQUE:
            tariffs = {
                "openai": {
                    "input_cents_per_million_tokens": 100,
                    "output_cents_per_million_tokens": 600,
                }
            }
        self.vault = vault
        self.upstream = upstream
        self.gateway = MilesCloudGateway(
            self.plans,
            self.tenants,
            self.meter,
            self.upstream,
            self.vault,
            tariffs=tariffs,
            clock=clock,
        )
        self.server = create_server(
            "127.0.0.1",
            0,
            self.gateway,
            max_body_bytes=max_body_bytes,
            request_timeout=request_timeout,
        )
        self.host = "127.0.0.1"
        self.port = int(self.server.server_address[1])
        self.base_url = f"http://{self.host}:{self.port}"
        self._thread = threading.Thread(
            target=self.server.serve_forever, daemon=True
        )
        self._thread.start()
        self._stopped = False

    def new_box(self, box_id: str, plan: str | None = "cloud_standard") -> str:
        cred = self.tenants.issue(box_id)
        if plan is not None:
            self.meter.assign_plan(box_id, plan)
        return cred.token

    def request(
        self,
        method: str,
        path: str = "/v1/chat",
        *,
        payload: Any = None,
        raw_body: bytes | None = None,
        token: str | None = None,
        headers: dict[str, str] | None = None,
        content_type: str | None = "application/json",
    ) -> SimpleNamespace:
        body = (
            raw_body
            if raw_body is not None
            else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )
        entetes = dict(headers or {})
        if content_type is not None:
            entetes.setdefault("Content-Type", content_type)
        if token is not None:
            entetes.setdefault("Authorization", f"Bearer {token}")
        entetes.setdefault("Content-Length", str(len(body)))
        conn = http.client.HTTPConnection(self.host, self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=entetes)
            resp = conn.getresponse()
            raw = resp.read()
            status = resp.status
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
        finally:
            conn.close()
        try:
            donnees = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            donnees = None
        return SimpleNamespace(
            status=status,
            json=donnees,
            headers=resp_headers,
            raw=raw,
            text=raw.decode("utf-8", errors="replace"),
        )

    def get(self, path: str = "/health") -> SimpleNamespace:
        conn = http.client.HTTPConnection(self.host, self.port, timeout=10)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            raw = resp.read()
            status = resp.status
            headers = {k.lower(): v for k, v in resp.getheaders()}
        finally:
            conn.close()
        try:
            donnees = json.loads(raw.decode("utf-8")) if raw else None
        except (UnicodeDecodeError, json.JSONDecodeError):
            donnees = None
        return SimpleNamespace(
            status=status,
            json=donnees,
            headers=headers,
            raw=raw,
            text=raw.decode("utf-8", errors="replace"),
        )

    def stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        try:
            self.server.shutdown()
        finally:
            try:
                self.server.server_close()
            finally:
                try:
                    self._thread.join(timeout=5)
                finally:
                    try:
                        self.tenants.close()
                    finally:
                        try:
                            self.meter.close()
                        finally:
                            self._tmp.cleanup()


def _assert_securite_entetes(cas: unittest.TestCase, reponse: SimpleNamespace) -> None:
    cas.assertIn("application/json", reponse.headers.get("content-type", ""))
    cas.assertIn("no-store", reponse.headers.get("cache-control", ""))
    cas.assertEqual(reponse.headers.get("x-content-type-options"), "nosniff")
    cas.assertEqual(reponse.headers.get("referrer-policy"), "no-referrer")
    cas.assertNotIn("set-cookie", reponse.headers)


def _raw_exchange(
    host: str, port: int, payload: bytes, *, timeout: float = 5.0
) -> SimpleNamespace:
    """Échange HTTP brut sur socket loopback (requêtes mal formées/timeout)."""
    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.sendall(payload)
        morceaux: list[bytes] = []
        while True:
            try:
                bloc = sock.recv(65536)
            except socket.timeout:
                break
            if not bloc:
                break
            morceaux.append(bloc)
    raw = b"".join(morceaux)
    tete, _, corps = raw.partition(b"\r\n\r\n")
    lignes = tete.split(b"\r\n")
    status = 0
    if lignes and lignes[0].startswith(b"HTTP/"):
        morceaux_statut = lignes[0].split()
        if len(morceaux_statut) >= 2:
            status = int(morceaux_statut[1])
    headers: dict[str, str] = {}
    for ligne in lignes[1:]:
        nom, sep, valeur = ligne.partition(b":")
        if sep:
            headers[nom.decode("latin-1").strip().lower()] = (
                valeur.decode("latin-1").strip()
            )
    try:
        donnees = json.loads(corps.decode("utf-8")) if corps else None
    except (UnicodeDecodeError, json.JSONDecodeError):
        donnees = None
    return SimpleNamespace(
        status=status,
        headers=headers,
        raw=raw,
        json=donnees,
        text=raw.decode("utf-8", errors="replace"),
    )


class _HTTPCase(unittest.TestCase):
    def _serveur(self, **kwargs: Any) -> GatewayTestServer:
        serveur = GatewayTestServer(**kwargs)
        self.addCleanup(serveur.stop)
        return serveur

    def _payload(self, **overrides: Any) -> dict[str, Any]:
        base: dict[str, Any] = {
            "box_id": "box-001",
            "messages": [{"role": "user", "content": "Bonjour"}],
            "provider": "openai",
        }
        base.update(overrides)
        return base


class TestChatValide(_HTTPCase):
    def test_chat_valide_bearer_200_reponse_usage_et_aucun_secret(self) -> None:
        env = self._serveur(
            upstream=FakeUpstream(lambda p, m, msgs, key: "Bonjour MILES")
        )
        with self.assertLogs("miles.cloud", level="INFO") as logs:
            rep = env.request(
                "POST", "/v1/chat", payload=self._payload(), token=env.token
            )
        self.assertEqual(rep.status, 200, rep.text)
        self.assertEqual(
            rep.json,
            {
                "content": "Bonjour MILES",
                "provider": "openai",
                "model": None,
                "plan_id": "cloud_standard",
                "tokens_estimated": 2,
                "tokens_used": 2,
                "cost_microcents": 200,
                "cost_cents": 0.0002,
            },
        )
        _assert_securite_entetes(self, rep)
        # Un seul appel upstream, avec la clé du coffre.
        self.assertEqual(len(env.upstream.calls), 1)
        appel = env.upstream.calls[0]
        self.assertEqual(appel["provider"], "openai")
        self.assertIsNone(appel["model"])
        self.assertEqual(appel["api_key"], CLE_OPENAI)
        self.assertEqual(
            appel["messages"], [{"role": "user", "content": "Bonjour"}]
        )
        # Usage réellement enregistré côté passerelle.
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual(
            (usage["tokens"], usage["messages"], usage["cost_microcents"]),
            (2, 1, 200),
        )
        # Ni clé fournisseur ni jeton dans la réponse, les en-têtes ou les journaux.
        journal = "\n".join(logs.output)
        for blob in (rep.text, json.dumps(rep.headers), journal):
            self.assertNotIn(CLE_OPENAI, blob)
            self.assertNotIn(env.token, blob)
        self.assertNotIn("api_key", rep.text.lower())
        self.assertIn("provider=openai", journal)

    def test_jeton_champ_json_et_champs_optionnels(self) -> None:
        env = self._serveur(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok")
        )
        rep = env.request(
            "POST",
            "/v1/chat",
            payload=self._payload(
                token=env.token,
                provider="groq",
                model="mon-modele",
                requested_plan="cloud_standard",
            ),
        )
        self.assertEqual(rep.status, 200, rep.text)
        self.assertEqual(rep.json["provider"], "groq")
        self.assertEqual(rep.json["model"], "mon-modele")
        self.assertEqual(rep.json["plan_id"], "cloud_standard")
        self.assertEqual(env.upstream.calls[0]["provider"], "groq")
        self.assertEqual(env.upstream.calls[0]["model"], "mon-modele")
        self.assertEqual(env.upstream.calls[0]["api_key"], CLE_GROQ)
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"]), (2, 1))

    def test_jeton_entete_et_corps_divergents_refuses(self) -> None:
        env = self._serveur()
        rep = env.request(
            "POST",
            "/v1/chat",
            payload=self._payload(token="mc_autre_jeton"),
            token=env.token,
            headers={"Authorization": f"Bearer {env.token}"},
        )
        self.assertEqual(rep.status, 400)
        self.assertEqual(rep.json["error"], ERROR_INVALID_REQUEST)
        self.assertEqual(env.upstream.calls, [])

    def test_token_via_la_classe_registry_gateway(self) -> None:
        # Vérifie que STATUS_BY_ERROR couvre tous les codes gateway attendus.
        for code in (
            ERROR_UNAUTHORIZED,
            ERROR_INVALID_REQUEST,
            ERROR_PLAN_REQUIRED,
            ERROR_PROVIDER_NOT_ALLOWED,
            ERROR_QUOTA_EXCEEDED,
            ERROR_PROVIDER_UNAVAILABLE,
            ERROR_UPSTREAM_FAILED,
            ERROR_METERING_FAILED,
        ):
            self.assertIn(code, STATUS_BY_ERROR)


class TestSanteEtRoutage(_HTTPCase):
    def test_health_sans_secret_et_en_tetes(self) -> None:
        env = self._serveur()
        rep = env.get("/health")
        self.assertEqual(rep.status, 200)
        self.assertEqual(rep.json, {"status": "ok", "service": "miles_cloud"})
        _assert_securite_entetes(self, rep)
        for secret in (env.token, CLE_OPENAI, CLE_GROQ):
            self.assertNotIn(secret, rep.text)
        self.assertEqual(env.upstream.calls, [])

    def test_routes_et_methodes_inconnues(self) -> None:
        env = self._serveur()
        inconnu = env.get("/inconnu")
        self.assertEqual(inconnu.status, 404)
        self.assertEqual(inconnu.json["error"], "not_found")
        _assert_securite_entetes(self, inconnu)

        mauvais_get = env.get("/v1/chat")
        self.assertEqual(mauvais_get.status, 405)
        self.assertEqual(mauvais_get.headers.get("allow"), "POST")
        self.assertEqual(mauvais_get.json["error"], "method_not_allowed")

        mauvais_post = env.request("POST", "/health", payload={})
        self.assertEqual(mauvais_post.status, 405)
        self.assertEqual(mauvais_post.headers.get("allow"), "GET")

        for methode in ("PUT", "DELETE", "PATCH", "OPTIONS"):
            rep = env.request(methode, "/v1/chat", payload={})
            self.assertEqual(rep.status, 405, methode)
            self.assertEqual(rep.json["error"], "method_not_allowed")

        self.assertEqual(env.upstream.calls, [])

    def test_methodes_inconnues_json_fixe_sans_echo(self) -> None:
        env = self._serveur()
        cas = [
            ("TRACE", "/v1/chat", 405, "method_not_allowed", "POST"),
            ("CONNECT", "/v1/chat", 405, "method_not_allowed", "POST"),
            ("FOO", "/v1/chat", 405, "method_not_allowed", "POST"),
            ("TRACE", "/health", 405, "method_not_allowed", "GET"),
            ("FOO", "/inconnu", 404, "not_found", None),
            ("BREW", "/inconnu", 404, "not_found", None),
        ]
        for methode, chemin, statut, erreur, allow in cas:
            with self.subTest(methode=methode, chemin=chemin):
                rep = env.request(methode, chemin, raw_body=b"")
                self.assertEqual(rep.status, statut, rep.text)
                self.assertEqual(rep.json["error"], erreur)
                if statut == 405:
                    self.assertEqual(rep.json["message"], "Méthode non autorisée.")
                    self.assertEqual(rep.headers.get("allow"), allow)
                else:
                    self.assertEqual(rep.json["message"], "Ressource introuvable.")
                    self.assertNotIn("allow", rep.headers)
                _assert_securite_entetes(self, rep)
                self.assertNotIn(methode, rep.text)
                self.assertNotIn(methode, json.dumps(rep.headers))
                self.assertNotIn("<html", rep.text.lower())
                self.assertNotIn("501", rep.text)
        self.assertEqual(env.upstream.calls, [])

    def test_requete_mal_formee_json_fixe_sans_echo(self) -> None:
        env = self._serveur()
        rep = _raw_exchange(
            env.host,
            env.port,
            b"GET /health HTTP/9.9\r\nHost: 127.0.0.1\r\n\r\n",
        )
        self.assertEqual(rep.status, 505, rep.text)
        self.assertEqual(
            rep.json,
            {"error": "invalid_request", "message": "Requête invalide."},
        )
        _assert_securite_entetes(self, rep)
        self.assertNotIn("9.9", rep.text)
        self.assertNotIn("<html", rep.text.lower())
        self.assertEqual(env.upstream.calls, [])


class TestAuthentification(_HTTPCase):
    def test_jeton_invalide_401_sans_echo_ni_detail(self) -> None:
        env = self._serveur()
        faux = "mc_jeton-invalide-secret-999"
        for kwargs in (
            {"token": faux},
            {"headers": {"Authorization": f"Bearer {faux}"}},
            {"headers": {"Authorization": "Basic abc"}},
            {},
        ):
            with self.subTest(kwargs=kwargs):
                rep = env.request(
                    "POST", "/v1/chat", payload=self._payload(), **kwargs
                )
                self.assertEqual(rep.status, 401, rep.text)
                self.assertEqual(rep.json, {
                    "error": "unauthorized",
                    "message": "Authentification refusée.",
                })
                _assert_securite_entetes(self, rep)
                self.assertNotIn(faux, rep.text)
                self.assertNotIn("reason", rep.text)
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(
            env.meter.get_usage("box-001", day=JOUR)["tokens"], 0
        )

    def test_jeton_de_champ_invalide_401(self) -> None:
        env = self._serveur()
        rep = env.request(
            "POST",
            "/v1/chat",
            payload=self._payload(token="mc_mauvais"),
        )
        self.assertEqual(rep.status, 401)
        self.assertEqual(rep.json["error"], ERROR_UNAUTHORIZED)
        self.assertNotIn("mc_mauvais", rep.text)


class TestPlansEtFournisseurs(_HTTPCase):
    def test_plan_absent_local_ou_refuse_402(self) -> None:
        env = self._serveur()
        sans_plan = env.new_box("box-sans-plan", plan=None)
        local = env.new_box("box-locale", plan="local")
        cas = [
            (sans_plan, "box-sans-plan", {}),
            (local, "box-locale", {}),
            (env.token, "box-001", {"requested_plan": "cloud_premium"}),
            (env.token, "box-001", {"requested_plan": "plan_invente"}),
        ]
        for jeton, box, extra in cas:
            with self.subTest(box=box, extra=extra):
                payload = self._payload(box_id=box, **extra)
                rep = env.request("POST", "/v1/chat", payload=payload, token=jeton)
                self.assertEqual(rep.status, 402, rep.text)
                self.assertEqual(rep.json, {
                    "error": "plan_required",
                    "message": "Abonnement ou plan requis ; aucune hausse de palier automatique.",
                })
                self.assertNotIn("reason", rep.text)
        self.assertEqual(env.upstream.calls, [])

    def test_fournisseur_non_autorise_403(self) -> None:
        env = self._serveur()
        for fournisseur in ("anthropic", "inconnu"):
            with self.subTest(fournisseur=fournisseur):
                rep = env.request(
                    "POST",
                    "/v1/chat",
                    payload=self._payload(provider=fournisseur),
                    token=env.token,
                )
                self.assertEqual(rep.status, 403, rep.text)
                self.assertEqual(rep.json, {
                    "error": "provider_not_allowed",
                    "message": "Fournisseur non autorisé par le plan.",
                })
                self.assertNotIn("reason", rep.text)
        self.assertEqual(env.upstream.calls, [])


class TestQuota(_HTTPCase):
    def test_quota_depasse_429_sans_appel_upstream(self) -> None:
        env = self._serveur()
        env.meter.record_usage("box-001", "openai", 200, day=JOUR)
        with self.assertLogs("miles.cloud", level="INFO") as logs:
            rep = env.request(
                "POST", "/v1/chat", payload=self._payload(), token=env.token
            )
        self.assertEqual(rep.status, 429, rep.text)
        self.assertEqual(rep.json, {
            "error": "quota_exceeded",
            "message": "Quota du plan atteint ; aucun dépassement automatique.",
        })
        self.assertNotIn("reason", rep.text)
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 200)
        self.assertNotIn(env.token, "\n".join(logs.output))


class TestValidationEtBornes(_HTTPCase):
    def test_corps_trop_grand_413(self) -> None:
        env = self._serveur(max_body_bytes=1024)
        corps = b'{"box_id":"box-001","messages":[{"role":"user","content":"' + (
            b"a" * 1500
        ) + b'"}]}'
        rep = env.request(
            "POST", "/v1/chat", raw_body=corps, token=env.token
        )
        self.assertEqual(rep.status, 413, rep.text)
        self.assertEqual(rep.json["error"], "payload_too_large")
        _assert_securite_entetes(self, rep)
        self.assertNotIn("aaaa", rep.text)
        self.assertEqual(env.upstream.calls, [])

    def test_json_invalide_ou_non_strict_400(self) -> None:
        env = self._serveur()
        mauvais_corps = [
            b"{pas du json",
            b"",
            b"[]",
            b'"texte"',
            b'{"box_id":"box-001","box_id":"box-001"}',
            b'{"box_id": NaN}',
        ]
        for corps in mauvais_corps:
            with self.subTest(corps=corps[:30]):
                rep = env.request(
                    "POST", "/v1/chat", raw_body=corps, token=env.token
                )
                self.assertEqual(rep.status, 400, rep.text)
                self.assertEqual(rep.json, {
                    "error": "invalid_request",
                    "message": "Requête invalide.",
                })
                self.assertNotIn("pas du json", rep.text)
                self.assertNotIn(env.token, rep.text)
        self.assertEqual(env.upstream.calls, [])

    def test_validation_stricte_des_champs_400(self) -> None:
        env = self._serveur()
        mauvais = [
            {"box_id": "box avec espace", "messages": [{"role": "user", "content": "x"}]},
            {"box_id": "box-001", "messages": []},
            {"box_id": "box-001", "messages": [{"role": "moderator", "content": "x"}]},
            {"box_id": "box-001", "messages": [{"role": "user", "content": ""}]},
            {"box_id": "box-001", "messages": [{"role": "user", "content": "x"}], "extra": 1},
            {"box_id": "box-001", "messages": [{"role": "user", "content": "x"}], "token": 123},
            {"box_id": "box-001", "messages": [{"role": "user", "content": "x"}], "model": "a\nb"},
        ]
        for payload in mauvais:
            with self.subTest(payload=payload):
                rep = env.request(
                    "POST", "/v1/chat", payload=payload, token=env.token
                )
                self.assertEqual(rep.status, 400, rep.text)
                self.assertEqual(rep.json["error"], ERROR_INVALID_REQUEST)
                self.assertNotIn("reason", rep.text)
        self.assertEqual(env.upstream.calls, [])

    def test_type_de_contenu_non_json_415(self) -> None:
        env = self._serveur()
        for contenu in (
            "text/plain",
            "application/x-www-form-urlencoded",
            "application/jsonx",
            None,
        ):
            with self.subTest(content_type=contenu):
                rep = env.request(
                    "POST",
                    "/v1/chat",
                    payload=self._payload(),
                    token=env.token,
                    content_type=contenu,
                )
                self.assertEqual(rep.status, 415, rep.text)
                self.assertEqual(rep.json["error"], "unsupported_media_type")
                _assert_securite_entetes(self, rep)
        self.assertEqual(env.upstream.calls, [])
        ok = env.request(
            "POST",
            "/v1/chat",
            payload=self._payload(),
            token=env.token,
            content_type="application/json; charset=utf-8",
        )
        self.assertEqual(ok.status, 200, ok.text)
        self.assertEqual(len(env.upstream.calls), 1)

    def test_timeout_lecture_corps_408_json_et_entetes(self) -> None:
        env = self._serveur(request_timeout=1.0)
        entetes = (
            "POST /v1/chat HTTP/1.1\r\n"
            f"Host: {env.host}:{env.port}\r\n"
            "Content-Type: application/json\r\n"
            f"Authorization: Bearer {env.token}\r\n"
            "Content-Length: 200\r\n"
            "\r\n"
            '{"box_id":"box-001"'
        ).encode("ascii")
        debut = time.monotonic()
        rep = _raw_exchange(env.host, env.port, entetes, timeout=6.0)
        self.assertGreaterEqual(time.monotonic() - debut, 0.5)
        self.assertEqual(rep.status, 408, rep.text)
        self.assertEqual(
            rep.json,
            {"error": "invalid_request", "message": "Délai d'attente dépassé."},
        )
        _assert_securite_entetes(self, rep)
        self.assertNotIn(env.token, rep.text)
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(
            env.meter.get_usage("box-001", day=JOUR)["tokens"], 0
        )


class TestErreursUpstream(_HTTPCase):
    def test_echec_upstream_502_public_sans_secret_et_reservation_liberee(self) -> None:
        def boom(provider, model, messages, api_key):
            raise RuntimeError(
                f"panne api_key={api_key} token=secret-corps-upstream"
            )

        env = self._serveur(upstream=FakeUpstream(boom))
        with self.assertLogs("miles.cloud", level="WARNING") as logs:
            rep = env.request(
                "POST", "/v1/chat", payload=self._payload(), token=env.token
            )
        self.assertEqual(rep.status, 502, rep.text)
        self.assertEqual(rep.json, {
            "error": "upstream_failed",
            "message": "Le fournisseur cloud n'a pas répondu correctement.",
        })
        self.assertNotIn("reason", rep.text)
        for blob in (rep.text, "\n".join(logs.output)):
            self.assertNotIn(CLE_OPENAI, blob)
            self.assertNotIn(env.token, blob)
            self.assertNotIn("panne", blob)
            self.assertNotIn("secret-corps-upstream", blob)
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"]), (0, 0))

    def test_reponse_upstream_invalide_502(self) -> None:
        env = self._serveur(upstream=FakeUpstream(lambda p, m, msgs, key: 42))
        rep = env.request(
            "POST", "/v1/chat", payload=self._payload(), token=env.token
        )
        self.assertEqual(rep.status, 502)
        self.assertEqual(rep.json["error"], ERROR_UPSTREAM_FAILED)
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 0)

    def test_provider_unavailable_503_public_sans_appel_upstream(self) -> None:
        env = self._serveur(vault=DictVault({}))
        for extra in ({"provider": "openai"}, {}):
            with self.subTest(extra=extra):
                rep = env.request(
                    "POST",
                    "/v1/chat",
                    payload=self._payload(**extra),
                    token=env.token,
                )
                self.assertEqual(rep.status, 503, rep.text)
                self.assertEqual(
                    rep.json,
                    {
                        "error": ERROR_PROVIDER_UNAVAILABLE,
                        "message": "Aucun fournisseur cloud disponible pour cette requête.",
                    },
                )
                _assert_securite_entetes(self, rep)
                self.assertNotIn("reason", rep.text)
                self.assertNotIn(env.token, rep.text)
        self.assertEqual(env.upstream.calls, [])
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"]), (0, 0))

    def test_metering_failed_500_public_sans_detail(self) -> None:
        env = self._serveur(
            upstream=FakeUpstream(lambda p, m, msgs, key: "réponse")
        )
        secret = "detail-metering-interne-xyz"
        with (
            patch.object(
                env.meter,
                "finalize_reservation",
                side_effect=RuntimeError(secret),
            ),
            self.assertLogs("miles.cloud", level="ERROR") as logs,
        ):
            rep = env.request(
                "POST", "/v1/chat", payload=self._payload(), token=env.token
            )
        self.assertEqual(rep.status, 500, rep.text)
        self.assertEqual(
            rep.json,
            {
                "error": ERROR_METERING_FAILED,
                "message": "Usage non enregistré ; requête refusée.",
            },
        )
        _assert_securite_entetes(self, rep)
        self.assertNotIn(secret, rep.text)
        self.assertNotIn(secret, "\n".join(logs.output))
        self.assertNotIn(env.token, rep.text)
        self.assertNotIn(CLE_OPENAI, rep.text)
        self.assertEqual(len(env.upstream.calls), 1)


class TestConcurrence(_HTTPCase):
    def test_requetes_http_concurrentes_usage_coherent(self) -> None:
        def repondre(provider, model, messages, api_key):
            time.sleep(0.01)
            return "Concurrent"

        env = self._serveur(upstream=FakeUpstream(repondre))
        nb_threads = 8
        par_thread = 4
        total = nb_threads * par_thread
        barriere = threading.Barrier(nb_threads)
        resultats: list[tuple[int, Any, str]] = []
        erreurs: list[BaseException] = []
        verrou = threading.Lock()

        def travail() -> None:
            try:
                barriere.wait(timeout=10)
                locaux: list[tuple[int, Any, str]] = []
                for _ in range(par_thread):
                    rep = env.request(
                        "POST",
                        "/v1/chat",
                        payload=self._payload(),
                        token=env.token,
                    )
                    locaux.append(
                        (
                            rep.status,
                            rep.json.get("content") if isinstance(rep.json, dict) else None,
                            rep.text,
                        )
                    )
                with verrou:
                    resultats.extend(locaux)
            except BaseException as exc:  # noqa: BLE001
                with verrou:
                    erreurs.append(exc)

        threads = [
            threading.Thread(target=travail, daemon=True)
            for _ in range(nb_threads)
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(erreurs, [])
        for thread in threads:
            self.assertFalse(thread.is_alive())
        self.assertEqual(len(resultats), total)
        for statut, contenu, texte in resultats:
            self.assertEqual(statut, 200, texte)
            self.assertEqual(contenu, "Concurrent")
        self.assertEqual(len(env.upstream.calls), total)
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual(
            (usage["tokens"], usage["messages"], usage["cost_microcents"]),
            (total * 2, total, total * 200),
        )


class TestConfigurationDemarrage(unittest.TestCase):
    def _tmpdir(self) -> Path:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        return Path(tmp.name)

    def _nettoyer_gateway(self, gateway: MilesCloudGateway) -> None:
        try:
            gateway.tenants.close()
        finally:
            gateway.meter.close()

    def test_charger_config_dict_fichier_et_env(self) -> None:
        base = self._tmpdir()
        config = {
            "plans": config_plans(),
            "tariffs": {
                "openai": {
                    "input_cents_per_million_tokens": 100,
                    "output_cents_per_million_tokens": 600,
                }
            },
            "latency_ms": {"openai": 10},
            "db_path": str(base / "dict.db"),
        }
        # 1. Dict.
        g1 = build_gateway_from_config(
            config,
            upstream=FakeUpstream(lambda p, m, msgs, key: "dict"),
            vault=DictVault({"openai": CLE_OPENAI}),
            clock=horloge_fixe,
        )
        self.addCleanup(self._nettoyer_gateway, g1)
        self.assertEqual(g1.tenants.path, base / "dict.db")
        cred = g1.tenants.issue("box-001")
        g1.meter.assign_plan("box-001", "cloud_standard")
        r1 = g1.handle(
            CloudRequest(
                box_id="box-001",
                token=cred.token,
                messages=[{"role": "user", "content": "Bonjour"}],
                provider="openai",
            )
        )
        self.assertEqual(r1.content, "dict")
        self.assertEqual(r1.provider, "openai")

        # 2. Fichier JSON.
        chemin = base / "config.json"
        chemin.write_text(json.dumps(config), encoding="utf-8")
        g2 = build_gateway_from_config(
            str(chemin),
            upstream=FakeUpstream(lambda p, m, msgs, key: "fichier"),
            vault=DictVault({"openai": CLE_OPENAI}),
            clock=horloge_fixe,
        )
        self.addCleanup(self._nettoyer_gateway, g2)
        self.assertEqual(g2.tenants.path, base / "dict.db")
        self.assertEqual(set(g2.plans), {"local", "cloud_standard", "cloud_premium"})

        # 3. Environnement (plans JSON + tarifs JSON + DB + clé via EnvVault).
        env = {
            "MILES_CLOUD_PLANS_JSON": json.dumps(config_plans()),
            "MILES_CLOUD_TARIFFS_JSON": json.dumps(
                {
                    "openai": {
                        "input_cents_per_million_tokens": 100,
                        "output_cents_per_million_tokens": 600,
                    }
                }
            ),
            "MILES_CLOUD_DB": str(base / "env.db"),
            "MILES_CLOUD_PROVIDER_KEY_OPENAI": CLE_OPENAI,
        }
        g3 = build_gateway_from_config(
            None,
            env=env,
            upstream=FakeUpstream(lambda p, m, msgs, key: "env"),
            clock=horloge_fixe,
        )
        self.addCleanup(self._nettoyer_gateway, g3)
        self.assertEqual(g3.tenants.path, base / "env.db")
        cred3 = g3.tenants.issue("box-001")
        g3.meter.assign_plan("box-001", "cloud_standard")
        r3 = g3.handle(
            CloudRequest(
                box_id="box-001",
                token=cred3.token,
                messages=[{"role": "user", "content": "Bonjour"}],
                provider="openai",
            )
        )
        self.assertEqual(r3.content, "env")
        self.assertEqual(r3.provider, "openai")
        self.assertNotIn(CLE_OPENAI, repr(r3))
        self.assertNotIn(cred3.token, repr(r3))

    def test_config_invalide_ou_absente_refusee(self) -> None:
        base = self._tmpdir()
        with self.assertRaises(PlanConfigError):
            charger_config(None, env={})
        with self.assertRaises(PlanConfigError):
            charger_config({"plans": config_plans(), "inconnu": 1}, env={})
        with self.assertRaises(PlanConfigError):
            charger_config({"tariffs": {}}, env={})
        mauvais = base / "mauvais.json"
        mauvais.write_text("{pas du json", encoding="utf-8")
        with self.assertRaises(PlanConfigError):
            charger_config(str(mauvais), env={})
        with self.assertRaises(PlanConfigError):
            charger_config(str(base / "absent.json"), env={})

    def test_charger_config_fichier_parseur_strict(self) -> None:
        base = self._tmpdir()
        plans_valides = json.dumps(config_plans(), ensure_ascii=False)
        cas = {
            "doublon.json": (
                '{"plans": %s, "plans": %s}' % (plans_valides, plans_valides)
            ),
            "doublon_imbrique.json": (
                '{"plans": [{"id": "local", "id": "local", '
                '"name": "x", "monthly_price_cents": 0, '
                '"allowed_providers": ["local"]}]}'
            ),
            "nan.json": '{"plans": NaN}',
            "infini.json": '{"plans": Infinity}',
            "infini_negatif.json": '{"plans": -Infinity}',
        }
        for nom, contenu in cas.items():
            with self.subTest(fichier=nom):
                chemin = base / nom
                chemin.write_text(contenu, encoding="utf-8")
                with self.assertRaises(PlanConfigError) as ctx:
                    charger_config(str(chemin), env={})
                self.assertNotIn("NaN", str(ctx.exception))
                self.assertNotIn("Infinity", str(ctx.exception))
                with self.assertRaises(PlanConfigError):
                    charger_config(None, env={"MILES_CLOUD_CONFIG": str(chemin)})
        # Un fichier strictement valide reste accepté.
        valide = base / "valide.json"
        valide.write_text(
            json.dumps({"plans": config_plans()}, ensure_ascii=False),
            encoding="utf-8",
        )
        donnees = charger_config(str(valide), env={})
        self.assertEqual(
            set(donnees["plans"]), {"local", "cloud_standard", "cloud_premium"}
        )

    def test_sans_upstream_injecte_reste_fail_closed(self) -> None:
        base = self._tmpdir()
        gateway = build_gateway_from_config(
            {"plans": config_plans(), "db_path": str(base / "cloud.db")},
            upstream=None,
            vault=DictVault({"openai": CLE_OPENAI}),
            clock=horloge_fixe,
        )
        self.addCleanup(self._nettoyer_gateway, gateway)
        cred = gateway.tenants.issue("box-001")
        gateway.meter.assign_plan("box-001", "cloud_standard")
        with self.assertRaises(GatewayError) as ctx:
            gateway.handle(
                CloudRequest(
                    box_id="box-001",
                    token=cred.token,
                    messages=[{"role": "user", "content": "Bonjour"}],
                    provider="openai",
                )
            )
        self.assertEqual(ctx.exception.code, ERROR_UPSTREAM_FAILED)
        self.assertNotIn(CLE_OPENAI, str(ctx.exception))

    def test_fabriques_http_valident_les_bornes(self) -> None:
        base = self._tmpdir()
        gateway = build_gateway_from_config(
            {
                "plans": config_plans(),
                "db_path": str(base / "bornes.db"),
            },
            upstream=FakeUpstream(),
            vault=DictVault({}),
        )
        self.addCleanup(self._nettoyer_gateway, gateway)
        with self.assertRaises(ValueError):
            make_handler(gateway, max_body_bytes=0)
        with self.assertRaises(ValueError):
            make_handler(gateway, max_body_bytes=True)
        with self.assertRaises(ValueError):
            make_handler(gateway, request_timeout=0)
        with self.assertRaises(ValueError):
            make_handler(object())  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            create_server("", 0, gateway)
        with self.assertRaises(ValueError):
            create_server("127.0.0.1", -1, gateway)
        self.assertTrue(callable(serve))
        # Le gestionnaire retourné est une sous-classe du gestionnaire HTTP.
        from app.miles_cloud.http_api import MilesCloudHTTPHandler

        self.assertTrue(issubclass(make_handler(gateway), MilesCloudHTTPHandler))


if __name__ == "__main__":
    unittest.main()
