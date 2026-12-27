"""Tests de la passerelle MILES Cloud (upstream factice, coffre injecté, hors ligne)."""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import tempfile
import threading
import traceback
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from app.miles_cloud.gateway import (
    ERROR_INTERNAL,
    ERROR_INVALID_REQUEST,
    ERROR_PLAN_REQUIRED,
    ERROR_PROVIDER_NOT_ALLOWED,
    ERROR_PROVIDER_UNAVAILABLE,
    ERROR_QUOTA_EXCEEDED,
    ERROR_UNAUTHORIZED,
    ERROR_UPSTREAM_FAILED,
    CloudRequest,
    CloudResponse,
    GatewayError,
    MilesCloudGateway,
    estimate_messages_tokens,
)
from app.miles_cloud.metering import CODE_OK, CODE_PLAN_REQUIRED, UsageMeter
from app.miles_cloud.models import PlanConfigError, load_plans_from_dict
from app.miles_cloud.tenants import TenantStore
from app.miles_cloud.vault import DictVault, EnvVault, ProviderVault

JOUR = "2026-12-27"
CLE_GROQ = "sk-groq-secret-AAA111"
CLE_OPENAI = "sk-openai-secret-BBB222"
CLE_ANTHROPIC = "sk-anthropic-secret-CCC333"
_MARQUE = object()


def horloge_fixe() -> dt.datetime:
    return dt.datetime(2026, 12, 27, 10, 0, 0, tzinfo=dt.timezone.utc)


def config_plans() -> list[dict]:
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
        self.calls: list[dict] = []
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


def make_request(token: str, **overrides) -> CloudRequest:
    base = {
        "box_id": "box-001",
        "token": token,
        "messages": [{"role": "user", "content": "Bonjour"}],
        "estimated_tokens": 20,
    }
    base.update(overrides)
    return CloudRequest(**base)


class _GatewayCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self._compteur = 0
        self.addCleanup(self._tmp.cleanup)

    def _build(
        self,
        *,
        plans_config=None,
        upstream=None,
        vault=_MARQUE,
        tariffs=_MARQUE,
        latency_ms=None,
        clock=horloge_fixe,
        box_plan="cloud_standard",
        assign_via=None,
    ) -> SimpleNamespace:
        self._compteur += 1
        path = self.tmp / f"env_{self._compteur}.db"
        config = config_plans() if plans_config is None else plans_config
        plans = load_plans_from_dict(config)
        tenants = TenantStore(path)
        self.addCleanup(tenants.close)
        meter = UsageMeter(path, plans=plans, clock=clock)
        self.addCleanup(meter.close)
        cred = tenants.issue("box-001")
        if box_plan is not None:
            if assign_via == "approved":
                meter.assign_plan("box-001", box_plan, approved=True)
            else:
                meter.assign_plan("box-001", box_plan)
        if vault is _MARQUE:
            vault = DictVault(
                {"groq": CLE_GROQ, "openai": CLE_OPENAI, "anthropic": CLE_ANTHROPIC}
            )
        if tariffs is _MARQUE:
            tariffs = {
                "openai": {
                    "input_cents_per_million_tokens": 100,
                    "output_cents_per_million_tokens": 600,
                }
            }
        if upstream is None:
            upstream = FakeUpstream()
        gateway = MilesCloudGateway(
            plans,
            tenants,
            meter,
            upstream,
            vault,
            tariffs=tariffs,
            latency_ms=latency_ms,
            clock=clock,
        )
        return SimpleNamespace(
            gateway=gateway,
            tenants=tenants,
            meter=meter,
            token=cred.token,
            upstream=upstream,
            vault=vault,
            plans=plans,
            path=path,
        )


class TestSuccesEtMetadonnees(_GatewayCase):
    def test_succes_appel_unique_reponse_et_usage(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "Bonjour MILES"))
        request = make_request(env.token, provider="openai", estimated_tokens=20)
        self.assertNotIn(env.token, repr(request))
        self.assertNotIn("api_key", repr(request).lower())
        response = env.gateway.handle(request)
        self.assertIsInstance(response, CloudResponse)
        self.assertEqual(response.content, "Bonjour MILES")
        self.assertEqual(response.provider, "openai")
        self.assertIsNone(response.model)
        self.assertEqual(response.plan_id, "cloud_standard")
        self.assertEqual(response.tokens_estimated, 20)
        self.assertEqual(response.tokens_used, 20)
        # Sans ventilation entrée/sortie : tout est compté en entrée (20 * 100).
        self.assertEqual(response.cost_microcents, 2000)
        self.assertAlmostEqual(response.cost_cents, 0.002)
        self.assertEqual(
            response.to_dict(),
            {
                "content": "Bonjour MILES",
                "metadata": {
                    "provider": "openai",
                    "model": None,
                    "plan_id": "cloud_standard",
                    "tokens_estimated": 20,
                    "tokens_used": 20,
                    "cost_microcents": 2000,
                    "cost_cents": 0.002,
                },
            },
        )
        # Un seul appel upstream, arguments exacts.
        self.assertEqual(len(env.upstream.calls), 1)
        call = env.upstream.calls[0]
        self.assertEqual(call["provider"], "openai")
        self.assertIsNone(call["model"])
        self.assertEqual(call["messages"], [{"role": "user", "content": "Bonjour"}])
        self.assertEqual(call["api_key"], CLE_OPENAI)
        # Usage enregistré.
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"], usage["cost_microcents"]), (20, 1, 2000))
        # Aucun secret dans la réponse, les métadonnées, la sérialisation ou le request repr.
        for blob in (
            repr(response),
            str(response),
            json.dumps(response.to_dict()),
            json.dumps(response.metadata),
            repr(request),
        ):
            self.assertNotIn(CLE_OPENAI, blob)
            self.assertNotIn(env.token, blob)
        self.assertNotIn("api_key", json.dumps(response.to_dict()).lower())

    def test_modele_transmis_et_tokens_estimes_par_defaut(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        # message "Bonjour" (7 caractères) -> ceil(7 / 4) = 2 tokens.
        self.assertEqual(estimate_messages_tokens([{"role": "user", "content": "Bonjour"}]), 2)
        self.assertEqual(
            estimate_messages_tokens(
                [{"role": "system", "content": ""}, {"role": "user", "content": "abcd"}]
            ),
            2,
        )
        self.assertEqual(estimate_messages_tokens([]), 1)
        response = env.gateway.handle(
            make_request(env.token, provider="openai", model="mon-modele", estimated_tokens=None)
        )
        self.assertEqual(response.model, "mon-modele")
        self.assertEqual(response.tokens_estimated, 2)
        self.assertEqual(response.tokens_used, 2)
        self.assertEqual(response.cost_microcents, 200)
        self.assertEqual(env.upstream.calls[0]["model"], "mon-modele")
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 2)

    def test_sans_tarif_cout_none(self) -> None:
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"), tariffs=None
        )
        response = env.gateway.handle(
            make_request(env.token, provider="openai", estimated_tokens=20)
        )
        self.assertIsNone(response.cost_microcents)
        self.assertIsNone(response.cost_cents)
        self.assertIsNone(response.metadata["cost_microcents"])
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["cost_microcents"]), (20, 0))
        # Fournisseur sans tarif dans une configuration partielle.
        env2 = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        response2 = env2.gateway.handle(
            make_request(env2.token, provider="groq", estimated_tokens=10)
        )
        self.assertIsNone(response2.cost_microcents)

    def test_reponse_dict_usage_entree_sortie_et_cout(self) -> None:
        env = self._build(
            upstream=FakeUpstream(
                lambda p, m, msgs, key: {
                    "content": "Résultat",
                    "usage": {"prompt_tokens": 10, "completion_tokens": 5},
                }
            )
        )
        response = env.gateway.handle(
            make_request(env.token, provider="openai", estimated_tokens=100)
        )
        self.assertEqual(response.content, "Résultat")
        self.assertEqual(response.tokens_estimated, 100)
        self.assertEqual(response.tokens_used, 15)
        # 10 * 100 + 5 * 600 = 4000 micro-centimes.
        self.assertEqual(response.cost_microcents, 4000)
        self.assertAlmostEqual(response.cost_cents, 0.004)
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"], usage["cost_microcents"]), (15, 1, 4000))

    def test_reponse_dict_total_seul_ou_texte(self) -> None:
        env = self._build(
            upstream=FakeUpstream(
                lambda p, m, msgs, key: {"content": "A", "usage": {"total_tokens": 30}}
            )
        )
        response = env.gateway.handle(
            make_request(env.token, provider="openai", estimated_tokens=10)
        )
        self.assertEqual(response.tokens_used, 30)
        # Sans ventilation : tout en entrée (30 * 100).
        self.assertEqual(response.cost_microcents, 3000)
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 30)

        env2 = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: {"text": "B", "tokens": 25})
        )
        response2 = env2.gateway.handle(
            make_request(env2.token, provider="openai", estimated_tokens=10)
        )
        self.assertEqual(response2.content, "B")
        self.assertEqual(response2.tokens_used, 25)
        self.assertEqual(response2.cost_microcents, 2500)

    def test_reponse_dict_prompt_seul_et_tokens_coherents(self) -> None:
        env = self._build(
            upstream=FakeUpstream(
                lambda p, m, msgs, key: {
                    "content": "C",
                    "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
                }
            )
        )
        response = env.gateway.handle(
            make_request(env.token, provider="openai", estimated_tokens=50)
        )
        self.assertEqual(response.tokens_used, 10)
        self.assertEqual(response.cost_microcents, 7 * 100 + 3 * 600)
        env2 = self._build(
            upstream=FakeUpstream(
                lambda p, m, msgs, key: {"content": "D", "usage": {"prompt_tokens": 4}}
            )
        )
        response2 = env2.gateway.handle(
            make_request(env2.token, provider="openai", estimated_tokens=10)
        )
        self.assertEqual(response2.tokens_used, 4)
        self.assertEqual(response2.cost_microcents, 400)

    def test_reponses_upstream_invalides_liberent_la_reservation(self) -> None:
        mauvaises = [
            42,
            None,
            {"pas_de_contenu": "x"},
            {"content": 12},
            {"content": "x", "usage": "invalide"},
            {"content": "x", "usage": {"prompt_tokens": True}},
            {"content": "x", "usage": {"total_tokens": -5}},
            {"content": "x", "usage": {"total_tokens": 1.5}},
            {"content": "x", "tokens": -5},
            {"content": "x", "tokens": "10"},
        ]
        for raw in mauvaises:
            with self.subTest(raw=raw):
                env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key, _r=raw: _r))
                with self.assertRaises(GatewayError) as ctx:
                    env.gateway.handle(make_request(env.token, provider="openai", estimated_tokens=10))
                self.assertEqual(ctx.exception.code, ERROR_UPSTREAM_FAILED)
                self.assertEqual(ctx.exception.reason, "invalid_upstream_response")
                self.assertEqual(len(env.upstream.calls), 1)
                usage = env.meter.get_usage("box-001", day=JOUR)
                self.assertEqual((usage["tokens"], usage["messages"]), (0, 0))
                self.assertEqual(env.meter.get_usage_by_provider("box-001", day=JOUR), [])

    def test_journalisation_succes_sans_secret(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        with self.assertLogs("miles.cloud", level="INFO") as logs:
            response = env.gateway.handle(
                make_request(env.token, provider="openai", estimated_tokens=10)
            )
        self.assertEqual(response.content, "ok")
        joined = "\n".join(logs.output)
        self.assertIn("provider=openai", joined)
        self.assertNotIn(CLE_OPENAI, joined)
        self.assertNotIn(env.token, joined)
        self.assertNotIn("Bonjour", joined)


class TestChoixFournisseur(_GatewayCase):
    def test_auto_ordre_du_plan_sans_tarif_ni_latence(self) -> None:
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"), tariffs=None
        )
        response = env.gateway.handle(make_request(env.token, estimated_tokens=10))
        self.assertEqual(response.provider, "groq")
        self.assertEqual(len(env.upstream.calls), 1)
        self.assertEqual(env.upstream.calls[0]["api_key"], CLE_GROQ)

    def test_auto_cout_puis_latence(self) -> None:
        # Tarif connu : openai moins cher que groq -> openai choisi.
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"),
            tariffs={
                "groq": {
                    "input_cents_per_million_tokens": 500,
                    "output_cents_per_million_tokens": 0,
                },
                "openai": {
                    "input_cents_per_million_tokens": 100,
                    "output_cents_per_million_tokens": 0,
                },
            },
        )
        response = env.gateway.handle(make_request(env.token, estimated_tokens=10))
        self.assertEqual(response.provider, "openai")
        self.assertEqual(response.cost_microcents, 1000)
        # Même tarif, latence plus faible pour openai -> openai choisi.
        env2 = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"),
            tariffs=None,
            latency_ms={"groq": 500, "openai": 50},
        )
        response2 = env2.gateway.handle(make_request(env2.token, estimated_tokens=10))
        self.assertEqual(response2.provider, "openai")
        # Un fournisseur avec tarif connu passe avant un fournisseur sans tarif.
        env3 = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"),
            tariffs={
                "openai": {
                    "input_cents_per_million_tokens": 100,
                    "output_cents_per_million_tokens": 0,
                }
            },
            vault=DictVault({"groq": CLE_GROQ, "openai": CLE_OPENAI}),
        )
        response3 = env3.gateway.handle(make_request(env3.token, estimated_tokens=10))
        self.assertEqual(response3.provider, "openai")

    def test_auto_ignore_fournisseur_sans_cle(self) -> None:
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"),
            tariffs=None,
            vault=DictVault({"openai": CLE_OPENAI, "anthropic": CLE_ANTHROPIC}),
        )
        response = env.gateway.handle(make_request(env.token, estimated_tokens=10))
        self.assertEqual(response.provider, "openai")
        self.assertEqual(len(env.upstream.calls), 1)

    def test_auto_saute_fournisseur_quota_fournisseur_atteint(self) -> None:
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"), tariffs=None
        )
        env.meter.record_usage("box-001", "groq", 60, day=JOUR)
        response = env.gateway.handle(make_request(env.token, estimated_tokens=10))
        self.assertEqual(response.provider, "openai")
        self.assertEqual(len(env.upstream.calls), 1)
        self.assertEqual(env.upstream.calls[0]["provider"], "openai")
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 70)

    def test_auto_ne_saute_pas_si_quota_global_atteint(self) -> None:
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"), tariffs=None
        )
        env.meter.record_usage("box-001", "groq", 190, day=JOUR)
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(make_request(env.token, estimated_tokens=20))
        self.assertEqual(ctx.exception.code, ERROR_QUOTA_EXCEEDED)
        self.assertEqual(ctx.exception.reason, "quota_day")
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 190)

    def test_aucun_fournisseur_configure_ou_autorise(self) -> None:
        # Aucune clé dans le coffre.
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"), vault=DictVault({})
        )
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(make_request(env.token, estimated_tokens=10))
        self.assertEqual(ctx.exception.code, ERROR_PROVIDER_UNAVAILABLE)
        self.assertEqual(ctx.exception.reason, "no_provider_key")
        self.assertEqual(env.upstream.calls, [])

        # Plan cloud sans aucun fournisseur autorisé.
        config = config_plans()
        config[1]["allowed_providers"] = []
        env2 = self._build(
            plans_config=config, upstream=FakeUpstream(lambda p, m, msgs, key: "ok")
        )
        for provider in (None, "groq"):
            with self.assertRaises(GatewayError) as ctx2:
                env2.gateway.handle(
                    make_request(env2.token, provider=provider, estimated_tokens=10)
                )
            self.assertEqual(ctx2.exception.code, ERROR_PROVIDER_NOT_ALLOWED)
            self.assertEqual(ctx2.exception.reason, "no_provider_allowed")
        self.assertEqual(env2.upstream.calls, [])

    def test_fournisseur_explicite_non_autorise_ou_inconnu(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(
                make_request(env.token, provider="anthropic", estimated_tokens=10)
            )
        self.assertEqual(ctx.exception.code, ERROR_PROVIDER_NOT_ALLOWED)
        self.assertEqual(ctx.exception.reason, "provider_not_in_plan")
        with self.assertRaises(GatewayError) as ctx2:
            env.gateway.handle(
                make_request(env.token, provider="x/y", estimated_tokens=10)
            )
        self.assertEqual(ctx2.exception.code, ERROR_PROVIDER_NOT_ALLOWED)
        self.assertEqual(ctx2.exception.reason, "provider_unknown")
        with self.assertRaises(GatewayError) as ctx3:
            env.gateway.handle(
                make_request(env.token, provider="local", estimated_tokens=10)
            )
        self.assertEqual(ctx3.exception.code, ERROR_PROVIDER_NOT_ALLOWED)
        self.assertEqual(ctx3.exception.reason, "provider_not_in_plan")
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 0)

    def test_fournisseur_explicite_sans_cle(self) -> None:
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"),
            vault=DictVault({"groq": CLE_GROQ}),
        )
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(
                make_request(env.token, provider="openai", estimated_tokens=10)
            )
        self.assertEqual(ctx.exception.code, ERROR_PROVIDER_UNAVAILABLE)
        self.assertEqual(ctx.exception.reason, "no_provider_key")
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 0)

    def test_fournisseur_explicite_prioritaire_sur_heuristique(self) -> None:
        # Même avec un tarif openai connu (donc mieux classé), groq explicite gagne.
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        response = env.gateway.handle(
            make_request(env.token, provider=" Groq ", estimated_tokens=10)
        )
        self.assertEqual(response.provider, "groq")
        self.assertEqual(len(env.upstream.calls), 1)
        self.assertEqual(env.upstream.calls[0]["provider"], "groq")


class TestPlansEtHausses(_GatewayCase):
    def test_plan_local_refuse(self) -> None:
        env = self._build(box_plan="local")
        for provider in (None, "groq"):
            with self.assertRaises(GatewayError) as ctx:
                env.gateway.handle(
                    make_request(env.token, provider=provider, estimated_tokens=10)
                )
            self.assertEqual(ctx.exception.code, ERROR_PLAN_REQUIRED)
            self.assertEqual(ctx.exception.reason, "cloud_subscription_required")
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 0)

    def test_box_sans_abonnement_et_plan_inconnu(self) -> None:
        env = self._build(box_plan=None)
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(make_request(env.token, provider="groq", estimated_tokens=10))
        self.assertEqual(ctx.exception.code, ERROR_PLAN_REQUIRED)
        self.assertEqual(ctx.exception.reason, "no_active_plan")
        self.assertEqual(env.upstream.calls, [])

        env2 = self._build()
        conn = sqlite3.connect(str(env2.path), timeout=15.0)
        try:
            conn.execute(
                "UPDATE miles_cloud_subscriptions SET plan_id = 'plan_disparu' "
                "WHERE box_id = 'box-001'"
            )
            conn.commit()
        finally:
            conn.close()
        self.assertIsNone(env2.meter.get_active_plan("box-001"))
        with self.assertRaises(GatewayError) as ctx2:
            env2.gateway.handle(make_request(env2.token, provider="groq", estimated_tokens=10))
        self.assertEqual(ctx2.exception.code, ERROR_PLAN_REQUIRED)
        self.assertEqual(ctx2.exception.reason, "no_active_plan")
        self.assertEqual(env2.upstream.calls, [])

    def test_plan_inactif_refuse(self) -> None:
        config = config_plans()
        config[1]["active"] = False
        env = self._build(plans_config=config, box_plan=None)
        conn = sqlite3.connect(str(env.path), timeout=15.0)
        try:
            conn.execute(
                "INSERT INTO miles_cloud_subscriptions (box_id, plan_id, updated_at) "
                "VALUES ('box-001', 'cloud_standard', 1.0)"
            )
            conn.commit()
        finally:
            conn.close()
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(make_request(env.token, provider="groq", estimated_tokens=10))
        self.assertEqual(ctx.exception.code, ERROR_PLAN_REQUIRED)
        self.assertEqual(ctx.exception.reason, "no_active_plan")
        self.assertEqual(env.upstream.calls, [])

    def test_requested_plan_non_approuve_ou_invalide(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        for plan, reason in (
            ("cloud_premium", "upgrade_not_approved"),
            ("local", "plan_mismatch"),
            ("plan_invente", "requested_plan_unavailable"),
        ):
            with self.subTest(plan=plan):
                with self.assertRaises(GatewayError) as ctx:
                    env.gateway.handle(
                        make_request(
                            env.token,
                            provider="openai",
                            estimated_tokens=10,
                            requested_plan=plan,
                        )
                    )
                self.assertEqual(ctx.exception.code, ERROR_PLAN_REQUIRED)
                self.assertEqual(ctx.exception.reason, reason)
        self.assertEqual(env.upstream.calls, [])
        # Plan demandé identique au plan actif : accepté.
        ok = env.gateway.handle(
            make_request(
                env.token,
                provider="openai",
                estimated_tokens=10,
                requested_plan="cloud_standard",
            )
        )
        self.assertEqual(ok.plan_id, "cloud_standard")

    def test_hausse_en_attente_puis_approuvee(self) -> None:
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"), tariffs=None
        )
        pending = env.meter.assign_plan("box-001", "cloud_premium")  # non approuvée
        self.assertEqual(pending["status"], "pending_approval")
        # Toujours sur le plan standard : provider premium refusé, requested_plan refusé.
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(
                make_request(env.token, provider="anthropic", estimated_tokens=10)
            )
        self.assertEqual(ctx.exception.code, ERROR_PROVIDER_NOT_ALLOWED)
        self.assertEqual(ctx.exception.reason, "provider_not_in_plan")
        with self.assertRaises(GatewayError) as ctx2:
            env.gateway.handle(
                make_request(
                    env.token,
                    provider="openai",
                    estimated_tokens=10,
                    requested_plan="cloud_premium",
                )
            )
        self.assertEqual(ctx2.exception.code, ERROR_PLAN_REQUIRED)
        self.assertEqual(ctx2.exception.reason, "upgrade_not_approved")
        # Auto reste limité aux fournisseurs du plan standard (groq en premier).
        auto = env.gateway.handle(make_request(env.token, estimated_tokens=10))
        self.assertEqual(auto.plan_id, "cloud_standard")
        self.assertEqual(auto.provider, "groq")
        self.assertEqual(len(env.upstream.calls), 1)

        # Approbation humaine explicite.
        approved = env.meter.approve_upgrade("box-001", "fondateur")
        self.assertEqual(approved["status"], "approved")
        apres = env.gateway.handle(
            make_request(
                env.token,
                provider="anthropic",
                estimated_tokens=10,
                requested_plan="cloud_premium",
            )
        )
        self.assertEqual(apres.plan_id, "cloud_premium")
        self.assertEqual(apres.provider, "anthropic")
        self.assertEqual(len(env.upstream.calls), 2)
        self.assertEqual(env.upstream.calls[1]["api_key"], CLE_ANTHROPIC)
        # Sur le plan premium, demander l'ancien plan est un désaccord de palier.
        with self.assertRaises(GatewayError) as ctx3:
            env.gateway.handle(
                make_request(
                    env.token,
                    provider="openai",
                    estimated_tokens=10,
                    requested_plan="cloud_standard",
                )
            )
        self.assertEqual(ctx3.exception.code, ERROR_PLAN_REQUIRED)
        self.assertEqual(ctx3.exception.reason, "plan_mismatch")


class TestQuotasEtErreurs(_GatewayCase):
    def test_quota_global_depasse_refuse_sans_appel(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        env.meter.record_usage("box-001", "openai", 190, day=JOUR)
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(
                make_request(env.token, provider="openai", estimated_tokens=20)
            )
        self.assertEqual(ctx.exception.code, ERROR_QUOTA_EXCEEDED)
        self.assertEqual(ctx.exception.reason, "quota_day")
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 190)

    def test_quota_fournisseur_depasse_refuse_sans_appel(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        env.meter.record_usage("box-001", "groq", 60, day=JOUR)
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(
                make_request(env.token, provider="groq", estimated_tokens=10)
            )
        self.assertEqual(ctx.exception.code, ERROR_QUOTA_EXCEEDED)
        self.assertEqual(ctx.exception.reason, "provider_quota_day")
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 60)

    def test_quotas_neutres_refuses_fail_closed(self) -> None:
        config = [
            {"id": "cloud_standard", "name": "Standard neutre", "allowed_providers": ["groq"]}
        ]
        env = self._build(
            plans_config=config,
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"),
            tariffs=None,
        )
        for provider in (None, "groq"):
            with self.assertRaises(GatewayError) as ctx:
                env.gateway.handle(
                    make_request(env.token, provider=provider, estimated_tokens=10)
                )
            self.assertEqual(ctx.exception.code, ERROR_QUOTA_EXCEEDED)
            self.assertEqual(ctx.exception.reason, "quota_not_configured")
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 0)

    def test_echec_upstream_public_sans_secret_et_reservation_liberee(self) -> None:
        def boom(provider, model, messages, api_key):
            raise RuntimeError(f"panne cle={api_key} jeton={env.token}")

        env = self._build(upstream=FakeUpstream(boom))
        with self.assertLogs("miles.cloud", level="WARNING") as logs:
            with self.assertRaises(GatewayError) as ctx:
                env.gateway.handle(
                    make_request(env.token, provider="openai", estimated_tokens=50)
                )
        error = ctx.exception
        self.assertEqual(error.code, ERROR_UPSTREAM_FAILED)
        self.assertEqual(error.reason, "upstream_error")
        self.assertEqual(error.public_message, "Le fournisseur cloud n'a pas répondu correctement.")
        self.assertIsNone(error.__cause__)
        self.assertEqual(len(env.upstream.calls), 1)
        blobs = [
            str(error),
            repr(error),
            json.dumps(error.to_dict()),
            "".join(traceback.format_exception(type(error), error, error.__traceback__)),
            "\n".join(logs.output),
        ]
        for blob in blobs:
            self.assertNotIn(CLE_OPENAI, blob)
            self.assertNotIn(env.token, blob)
        # Réservation libérée : aucun usage, quota intact.
        usage = env.meter.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"]), (0, 0))
        self.assertEqual(env.meter.get_usage_by_provider("box-001", day=JOUR), [])

        # Une requête suivante réussit avec tout le quota disponible.
        env2 = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"),
            tariffs=None,
        )
        response = env2.gateway.handle(
            make_request(env2.token, provider="openai", estimated_tokens=150)
        )
        self.assertEqual(response.tokens_used, 150)
        self.assertEqual(env2.meter.get_usage("box-001", day=JOUR)["tokens"], 150)

    def test_echec_upstream_ne_consomme_pas_le_quota(self) -> None:
        # Même environnement : après échec, le quota reste entier.
        etat = {"echec": True}

        def handler(provider, model, messages, api_key):
            if etat["echec"]:
                raise TimeoutError(f"timeout avec {api_key}")
            return "ok"

        env = self._build(upstream=FakeUpstream(handler), tariffs=None)
        with self.assertRaises(GatewayError):
            env.gateway.handle(
                make_request(env.token, provider="openai", estimated_tokens=150)
            )
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 0)
        etat["echec"] = False
        ok = env.gateway.handle(
            make_request(env.token, provider="openai", estimated_tokens=150)
        )
        self.assertEqual(ok.tokens_used, 150)
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 150)


class TestAuthentificationEtValidation(_GatewayCase):
    def test_jeton_invalide_boite_inconnue_revoquee(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        for token in ("mc_mauvais", "", "x" * 1000, None, 123):
            with self.subTest(token=token):
                with self.assertRaises(GatewayError) as ctx:
                    env.gateway.handle(
                        make_request(token, provider="openai", estimated_tokens=10)  # type: ignore[arg-type]
                    )
                self.assertEqual(ctx.exception.code, ERROR_UNAUTHORIZED)
                self.assertEqual(str(ctx.exception), "Authentification refusée.")
                if isinstance(token, str) and token:
                    self.assertNotIn(token, str(ctx.exception))
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(
                make_request(env.token, box_id="box-inconnue", provider="openai", estimated_tokens=10)
            )
        self.assertEqual(ctx.exception.code, ERROR_UNAUTHORIZED)
        # Révocation.
        cred2 = env.tenants.issue("box-002")
        env.meter.assign_plan("box-002", "cloud_standard")
        env.tenants.revoke("box-002")
        with self.assertRaises(GatewayError) as ctx2:
            env.gateway.handle(
                make_request(cred2.token, box_id="box-002", provider="openai", estimated_tokens=10)
            )
        self.assertEqual(ctx2.exception.code, ERROR_UNAUTHORIZED)
        # Rotation : ancien jeton refusé, nouveau accepté.
        nouveau = env.tenants.rotate("box-001")
        with self.assertRaises(GatewayError) as ctx3:
            env.gateway.handle(make_request(env.token, provider="openai", estimated_tokens=10))
        self.assertEqual(ctx3.exception.code, ERROR_UNAUTHORIZED)
        ok = env.gateway.handle(
            make_request(nouveau.token, provider="openai", estimated_tokens=10)
        )
        self.assertEqual(ok.provider, "openai")
        self.assertEqual(len(env.upstream.calls), 1)
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 10)

    def test_format_box_invalide_et_requete_invalide(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        with self.assertRaises(GatewayError) as ctx:
            env.gateway.handle(
                make_request(env.token, box_id="box avec espace", provider="openai", estimated_tokens=10)
            )
        self.assertEqual(ctx.exception.code, ERROR_INVALID_REQUEST)
        self.assertEqual(ctx.exception.reason, "box_id")

        invalides = [
            {"messages": []},
            {"messages": "texte"},
            {"messages": [{"role": "user"}]},
            {"messages": ["pas un dict"]},
            {"messages": [{"role": "moderator", "content": "x"}]},
            {"messages": [{"role": "", "content": "x"}]},
            {"messages": [{"role": "user", "content": ""}]},
            {"messages": [{"role": "user", "content": "   "}]},
            {"messages": [{"role": "user", "content": 3}]},
            {"estimated_tokens": 0},
            {"estimated_tokens": -1},
            {"estimated_tokens": True},
            {"estimated_tokens": 1.5},
            {"estimated_tokens": "10"},
            {"provider": ""},
            {"provider": "   "},
            {"provider": 123},
            {"model": ""},
            {"model": "a\nb"},
            {"model": 12},
            {"model": "m" * 201},
            {"requested_plan": ""},
            {"requested_plan": 3},
        ]
        for patch in invalides:
            with self.subTest(patch=patch):
                with self.assertRaises(GatewayError) as ctx2:
                    env.gateway.handle(make_request(env.token, **patch))
                self.assertEqual(ctx2.exception.code, ERROR_INVALID_REQUEST)
        with self.assertRaises(GatewayError) as ctx3:
            env.gateway.handle({"box_id": "box-001"})  # type: ignore[arg-type]
        self.assertEqual(ctx3.exception.code, ERROR_INVALID_REQUEST)
        self.assertEqual(ctx3.exception.reason, "request_type")
        self.assertEqual(env.upstream.calls, [])
        self.assertEqual(env.meter.get_usage("box-001", day=JOUR)["tokens"], 0)

    def test_messages_normalises_et_roles(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        for role in ("system", "user", "assistant", "tool"):
            env.upstream.calls.clear()
            response = env.gateway.handle(
                make_request(
                    env.token,
                    provider="groq",
                    estimated_tokens=10,
                    messages=(
                        {"role": role, "content": "Contenu", "extra": "ignore"},
                    ),
                )
            )
            self.assertEqual(response.content, "ok")
            self.assertEqual(
                env.upstream.calls[0]["messages"],
                [{"role": role, "content": "Contenu"}],
            )

    def test_erreur_publique_to_dict_et_message(self) -> None:
        err = GatewayError(ERROR_QUOTA_EXCEEDED, reason="quota_day")
        self.assertEqual(
            err.to_dict(),
            {
                "error": "quota_exceeded",
                "message": "Quota du plan atteint ; aucun dépassement automatique.",
                "reason": "quota_day",
            },
        )
        err2 = GatewayError(ERROR_UNAUTHORIZED, "Message public fixe", reason="r")
        self.assertEqual(str(err2), "Message public fixe")
        self.assertEqual(err2.to_dict()["message"], "Message public fixe")
        err3 = GatewayError("code_inconnu")
        self.assertEqual(
            err3.to_dict(),
            {"error": "code_inconnu", "message": "Erreur interne de la passerelle."},
        )
        self.assertIsNone(err3.reason)


class TestCoffresEtConstructeur(_GatewayCase):
    def test_dict_vault(self) -> None:
        vault = DictVault(
            {" OpenAI ": f"  {CLE_OPENAI}  ", "groq": None, "anthropic": "   "}
        )
        self.assertEqual(vault.get_key("openai"), CLE_OPENAI)
        self.assertEqual(vault.get_key(" OPENAI "), CLE_OPENAI)
        self.assertTrue(vault.has_key("openai"))
        self.assertFalse(vault.has_key("groq"))
        self.assertFalse(vault.has_key("anthropic"))
        self.assertEqual(vault.providers(), ("openai",))
        self.assertIsNone(vault.get_key("inconnu"))
        self.assertIsNone(vault.get_key(None))
        for blob in (repr(vault), str(vault)):
            self.assertNotIn(CLE_OPENAI, blob)
            self.assertIn("openai", blob)
        empty = DictVault()
        self.assertEqual(empty.providers(), ())
        self.assertFalse(empty.has_key("groq"))
        with self.assertRaises(ValueError):
            DictVault("pas un mapping")  # type: ignore[arg-type]
        for bad in (
            {"inconnu": "k"},
            {1: "k"},
            {"openai": 123},
            {"openai": "a\nb"},
            {"OpenAI": "a", "openai": "b"},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    DictVault(bad)  # type: ignore[arg-type]
        self.assertIsInstance(vault, ProviderVault)

    def test_env_vault(self) -> None:
        vault = EnvVault(
            {
                "MILES_CLOUD_PROVIDER_KEY_OPENAI": f"  {CLE_OPENAI}  ",
                "MILES_CLOUD_PROVIDER_KEY_GROQ": "a\nb",
            }
        )
        self.assertEqual(vault.get_key("openai"), CLE_OPENAI)
        self.assertEqual(vault.get_key(" OPENAI "), CLE_OPENAI)
        self.assertTrue(vault.has_key("openai"))
        self.assertFalse(vault.has_key("groq"))
        self.assertFalse(vault.has_key("anthropic"))
        self.assertIsNone(vault.get_key("inconnu"))
        self.assertIsNone(vault.get_key(None))
        self.assertEqual(
            vault.var_name("openai"), "MILES_CLOUD_PROVIDER_KEY_OPENAI"
        )
        self.assertIsNone(vault.var_name("inconnu"))
        self.assertIsNone(vault.var_name(None))
        self.assertEqual(vault.providers(), ("openai",))
        self.assertEqual(vault.DEFAULT_PREFIX, "MILES_CLOUD_PROVIDER_KEY_")
        for blob in (repr(vault), str(vault)):
            self.assertNotIn(CLE_OPENAI, blob)
        custom = EnvVault({"X_GROQ": "valeur-x"}, prefix="X_")
        self.assertEqual(custom.get_key("groq"), "valeur-x")
        for bad_prefix in ("", "a b", "a-b", 3):
            with self.subTest(bad_prefix=bad_prefix):
                with self.assertRaises(ValueError):
                    EnvVault({}, prefix=bad_prefix)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            EnvVault([])  # type: ignore[arg-type]
        # Environnement OS réel (patché) quand env=None.
        with mock.patch.dict(
            os.environ, {"MILES_CLOUD_PROVIDER_KEY_OPENAI": "sk-os-openai"}
        ):
            self.assertEqual(EnvVault().get_key("openai"), "sk-os-openai")
            self.assertNotIn("sk-os-openai", repr(EnvVault()))

    def test_gateway_avec_coffre_environnement(self) -> None:
        secret = "sk-env-openai-secret"
        env = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"),
            vault=EnvVault({"MILES_CLOUD_PROVIDER_KEY_OPENAI": secret}),
            tariffs=None,
        )
        with self.assertLogs("miles.cloud", level="INFO") as logs:
            response = env.gateway.handle(
                make_request(env.token, provider="openai", estimated_tokens=10)
            )
        self.assertEqual(env.upstream.calls[0]["api_key"], secret)
        for blob in (
            repr(response),
            str(response),
            json.dumps(response.to_dict()),
            "\n".join(logs.output),
        ):
            self.assertNotIn(secret, blob)

    def test_validation_constructeur(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        upstream = FakeUpstream()
        vault = DictVault({"openai": CLE_OPENAI})
        plans = env.plans
        with self.assertRaises(TypeError):
            MilesCloudGateway(plans, "tenants", env.meter, upstream, vault)
        with self.assertRaises(TypeError):
            MilesCloudGateway(plans, env.tenants, "meter", upstream, vault)
        with self.assertRaises(TypeError):
            MilesCloudGateway(plans, env.tenants, env.meter, object(), vault)
        with self.assertRaises(TypeError):
            MilesCloudGateway(plans, env.tenants, env.meter, upstream, object())
        with self.assertRaises(ValueError):
            MilesCloudGateway(plans, env.tenants, env.meter, upstream, vault, latency_ms={"groq": -1})
        with self.assertRaises(PlanConfigError):
            MilesCloudGateway(plans, env.tenants, env.meter, upstream, vault, tariffs={"inconnu": {}})
        with self.assertRaises(PlanConfigError):
            MilesCloudGateway(
                plans,
                env.tenants,
                env.meter,
                upstream,
                vault,
                tariffs={
                    "openai": {
                        "input_cents_per_million_tokens": 1,
                    }
                },
            )
        # Plans du compteur différents de ceux de la passerelle.
        autre = config_plans()
        autre[1]["daily_token_limit"] = 999
        plans_autre = load_plans_from_dict(autre)
        env_autre = self._build(plans_config=autre, upstream=upstream)
        with self.assertRaises(PlanConfigError):
            MilesCloudGateway(
                plans, env.tenants, env_autre.meter, upstream, vault
            )
        self.assertEqual(set(env.gateway.plans.keys()), {"local", "cloud_standard", "cloud_premium"})

    def test_latence_invalide(self) -> None:
        for bad in (
            "pas un mapping",
            {"inconnu": 10},
            {"groq": -1},
            {"groq": True},
            {"groq": 1.5},
            {"Groq": 1, "groq": 2},
            {1: 10},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self._build(latency_ms=bad)  # type: ignore[arg-type]

    def test_horloge_invalide_ou_naive(self) -> None:
        env = self._build(upstream=FakeUpstream(lambda p, m, msgs, key: "ok"))
        gateway_invalide = MilesCloudGateway(
            env.plans,
            env.tenants,
            env.meter,
            FakeUpstream(),
            env.vault,
            clock=lambda: "pas une date",
        )
        with self.assertRaises(GatewayError) as ctx:
            gateway_invalide.handle(
                make_request(env.token, provider="openai", estimated_tokens=10)
            )
        self.assertEqual(ctx.exception.code, ERROR_INTERNAL)
        self.assertEqual(ctx.exception.reason, "clock")
        self.assertEqual(env.upstream.calls, [])

        naive = lambda: dt.datetime(2026, 12, 27, 23, 30, 0)
        env2 = self._build(
            upstream=FakeUpstream(lambda p, m, msgs, key: "ok"),
            clock=naive,
            tariffs=None,
        )
        response = env2.gateway.handle(
            make_request(env2.token, provider="openai", estimated_tokens=10)
        )
        self.assertEqual(response.provider, "openai")
        self.assertEqual(env2.meter.get_usage("box-001", day=JOUR)["tokens"], 10)

    def test_from_config(self) -> None:
        plans = load_plans_from_dict(config_plans())
        path = self.tmp / "from_config.db"
        upstream = FakeUpstream(lambda p, m, msgs, key: "ok")
        gateway = MilesCloudGateway.from_config(
            plans,
            db_path=path,
            upstream=upstream,
            vault=DictVault({"openai": CLE_OPENAI}),
            tariffs=None,
            clock=horloge_fixe,
        )
        self.addCleanup(gateway.tenants.close)
        self.addCleanup(gateway.meter.close)
        self.assertEqual(gateway.tenants.path, path)
        self.assertEqual(gateway.meter.path, path)
        cred = gateway.tenants.issue("box-001")
        gateway.meter.assign_plan("box-001", "cloud_standard")
        response = gateway.handle(make_request(cred.token, estimated_tokens=10))
        self.assertEqual(response.provider, "openai")
        self.assertEqual(response.plan_id, "cloud_standard")
        self.assertEqual(gateway.meter.get_usage("box-001", day=JOUR)["tokens"], 10)


class TestConcurrenceGateway(unittest.TestCase):
    def test_quota_non_depasse_en_concurrence(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "cloud.db"
        config = [
            {
                "id": "cloud_standard",
                "name": "Standard concurrence",
                "daily_token_limit": 100,
                "monthly_token_limit": 1000,
                "allowed_providers": ["openai"],
            }
        ]
        plans = load_plans_from_dict(config)
        tenants = TenantStore(path)
        self.addCleanup(tenants.close)
        meter = UsageMeter(path, plans=plans, clock=horloge_fixe)
        self.addCleanup(meter.close)
        cred = tenants.issue("box-001")
        meter.assign_plan("box-001", "cloud_standard")
        appels = {"n": 0, "lock": threading.Lock()}

        class UpstreamCompteur:
            def chat(self, provider, model, messages, api_key):
                with appels["lock"]:
                    appels["n"] += 1
                return "ok"

        gateway = MilesCloudGateway(
            plans,
            tenants,
            meter,
            UpstreamCompteur(),
            DictVault({"openai": "sk-test-concurrence"}),
            clock=horloge_fixe,
        )

        def one_call(_):
            try:
                gateway.handle(
                    make_request(cred.token, provider="openai", estimated_tokens=10)
                )
                return "ok"
            except GatewayError as exc:
                return exc.code

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(one_call, range(15)))
        self.assertEqual(results.count("ok"), 10)
        self.assertEqual(results.count("quota_exceeded"), 5)
        self.assertEqual(appels["n"], 10)
        usage = meter.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"]), (100, 10))


if __name__ == "__main__":
    unittest.main()
