"""Tests de l'abonnement, du comptage d'usage et des quotas fail-closed."""

from __future__ import annotations

import datetime as dt
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

from app.miles_cloud.metering import (
    CODE_OK,
    CODE_PLAN_REQUIRED,
    CODE_PROVIDER_NOT_ALLOWED,
    CODE_QUOTA_EXCEEDED,
    DECISION_CODES,
    AuthorizationDecision,
    MeteringError,
    UsageMeter,
    utc_today,
    validate_day,
)
from app.miles_cloud.models import Plan, PlanConfigError, load_plans_from_dict, normalize_plans

JOUR = "2026-12-27"


def horloge_fixe() -> dt.datetime:
    return dt.datetime(2026, 12, 27, 12, 0, 0, tzinfo=dt.timezone.utc)


def plans_standard() -> dict[str, Plan]:
    return normalize_plans(
        [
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
                "daily_token_limit": 100,
                "monthly_token_limit": 250,
                "allowed_providers": ["groq", "openai"],
                "provider_daily_limits": {"groq": 60},
                "provider_monthly_limits": {"openai": 150},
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
    )


class _MeterCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db_path = self.tmp / "cloud.db"
        self.plans = plans_standard()
        self.meter = UsageMeter(self.db_path, plans=self.plans, clock=horloge_fixe)
        self.addCleanup(self._cleanup)

    def _cleanup(self) -> None:
        self.meter.close()
        self._tmp.cleanup()

    def _box(self, box_id: str = "box-001", plan_id: str = "cloud_standard") -> str:
        result = self.meter.assign_plan(box_id, plan_id)
        self.assertEqual(result["status"], "assigned")
        return box_id

    def _meter_with(self, plans, *, path=None) -> UsageMeter:
        meter = UsageMeter(path or self.db_path, plans=plans, clock=horloge_fixe)
        self.addCleanup(meter.close)
        return meter


class TestDecisionsEtQuotas(_MeterCase):
    def test_decision_nominale_et_champs(self) -> None:
        self._box()
        decision = self.meter.authorize(
            "box-001", "GROQ", 10, day=JOUR
        )
        self.assertIsInstance(decision, AuthorizationDecision)
        self.assertTrue(decision.allowed)
        self.assertEqual(decision.code, CODE_OK)
        self.assertEqual(decision.detail, "ok")
        self.assertEqual(decision.box_id, "box-001")
        self.assertEqual(decision.plan_id, "cloud_standard")
        self.assertEqual(decision.provider, "groq")
        self.assertEqual(decision.estimated_tokens, 10)
        self.assertEqual(decision.usage_day, 0)
        self.assertEqual(decision.usage_month, 0)
        self.assertEqual(decision.remaining_day, 90)
        self.assertEqual(decision.remaining_month, 240)
        self.assertEqual(decision.remaining_provider_day, 50)
        self.assertIsNone(decision.remaining_provider_month)
        payload = decision.to_dict()
        self.assertEqual(payload["code"], "ok")
        self.assertEqual(set(DECISION_CODES), {"ok", "quota_exceeded", "provider_not_allowed", "plan_required"})
        # Décision incohérente refusée à la construction.
        with self.assertRaises(ValueError):
            AuthorizationDecision(allowed=True, code=CODE_QUOTA_EXCEEDED, detail="x", box_id="b")
        with self.assertRaises(ValueError):
            AuthorizationDecision(allowed=False, code="inconnu", detail="x", box_id="b")

    def test_quota_journalier_global(self) -> None:
        self._box()
        self.meter.record_usage("box-001", "openai", 90, day=JOUR)
        ok = self.meter.authorize("box-001", "openai", 10, day=JOUR)
        self.assertTrue(ok.allowed)
        self.assertEqual(ok.usage_day, 90)
        self.assertEqual(ok.remaining_day, 0)
        self.assertEqual(ok.remaining_provider_month, 50)
        refused = self.meter.authorize("box-001", "openai", 11, day=JOUR)
        self.assertFalse(refused.allowed)
        self.assertEqual(refused.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(refused.detail, "quota_day")
        self.assertEqual(refused.remaining_day, 0)
        # La décision en lecture seule n'écrit rien.
        self.assertEqual(
            self.meter.get_usage("box-001", day=JOUR)["tokens"], 90
        )

    def test_quota_exact_inclusif_et_quota_zero(self) -> None:
        self._box()
        self.meter.record_usage("box-001", "openai", 90, day=JOUR)
        self.assertTrue(self.meter.authorize("box-001", "openai", 10, day=JOUR).allowed)
        self.meter.record_usage("box-001", "openai", 10, day=JOUR)
        plein = self.meter.authorize("box-001", "openai", 1, day=JOUR)
        self.assertEqual(plein.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(plein.detail, "quota_day")
        # À quota déjà atteint, même une estimation nulle est refusée.
        self.assertEqual(
            self.meter.authorize("box-001", "openai", 0, day=JOUR).detail, "quota_day"
        )
        plans_zero = load_plans_from_dict(
            [
                {
                    "id": "cloud_standard",
                    "name": "Standard zéro",
                    "daily_token_limit": 0,
                    "monthly_token_limit": 100,
                    "allowed_providers": ["groq"],
                }
            ]
        )
        meter_zero = self._meter_with(plans_zero, path=self.tmp / "zero.db")
        meter_zero.assign_plan("box-zero", "cloud_standard")
        zero = meter_zero.authorize("box-zero", "groq", 0, day=JOUR)
        self.assertFalse(zero.allowed)
        self.assertEqual(zero.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(zero.detail, "quota_day")

    def test_quota_mensuel_global_et_reset(self) -> None:
        self._box()
        self.meter.record_usage("box-001", "groq", 200, day="2026-12-01")
        ok = self.meter.authorize("box-001", "groq", 10, day=JOUR)
        self.assertTrue(ok.allowed)
        self.assertEqual(ok.usage_month, 200)
        refused = self.meter.authorize("box-001", "groq", 51, day=JOUR)
        self.assertFalse(refused.allowed)
        self.assertEqual(refused.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(refused.detail, "quota_month")
        self.assertEqual(refused.remaining_month, 0)
        # Le mois suivant repart à zéro.
        self._box("box-002")
        self.meter.record_usage("box-002", "groq", 250, day="2026-12-15")
        bloque = self.meter.authorize("box-002", "groq", 1, day="2026-12-20")
        self.assertEqual(bloque.detail, "quota_month")
        nouveau = self.meter.authorize("box-002", "groq", 50, day="2027-01-01")
        self.assertTrue(nouveau.allowed)
        self.assertEqual(nouveau.usage_month, 0)

    def test_quota_fournisseur_jour_et_mois(self) -> None:
        self._box()
        self.meter.record_usage("box-001", "groq", 60, day=JOUR)
        refuse_jour = self.meter.authorize("box-001", "groq", 1, day=JOUR)
        self.assertFalse(refuse_jour.allowed)
        self.assertEqual(refuse_jour.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(refuse_jour.detail, "provider_quota_day")
        self.assertEqual(refuse_jour.remaining_provider_day, 0)
        # Un autre fournisseur reste possible dans le quota global.
        ok = self.meter.authorize("box-001", "openai", 40, day=JOUR)
        self.assertTrue(ok.allowed)
        self.assertEqual(ok.remaining_provider_day, None)
        self.assertEqual(ok.remaining_provider_month, 110)
        # Quota mensuel fournisseur (openai : 150/mois).
        self.meter.record_usage("box-001", "openai", 150, day="2026-12-02")
        refuse_mois = self.meter.authorize("box-001", "openai", 1, day=JOUR)
        self.assertFalse(refuse_mois.allowed)
        self.assertEqual(refuse_mois.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(refuse_mois.detail, "provider_quota_month")
        self.assertEqual(refuse_mois.remaining_provider_month, 0)
        self.assertTrue(self.meter.authorize("box-001", "groq", 10, day="2026-12-28").allowed)

    def test_quotas_non_configures_refuses_fail_closed(self) -> None:
        plans_neutres = load_plans_from_dict(
            [
                {
                    "id": "cloud_standard",
                    "name": "Standard neutre",
                    "allowed_providers": ["groq"],
                }
            ]
        )
        self.assertIsNone(plans_neutres["cloud_standard"].daily_token_limit)
        meter = self._meter_with(plans_neutres, path=self.tmp / "neutre.db")
        meter.assign_plan("box-n", "cloud_standard")
        decision = meter.authorize("box-n", "groq", 1, day=JOUR)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(decision.detail, "quota_not_configured")
        self.assertIsNone(decision.remaining_day)
        reserve = meter.authorize_and_reserve("box-n", "groq", 1, day=JOUR)
        self.assertFalse(reserve.allowed)
        self.assertEqual(reserve.detail, "quota_not_configured")
        self.assertEqual(meter.get_usage("box-n", day=JOUR)["tokens"], 0)

        # Un seul plafond global configuré suffit à borner ; l'autre reste sans plafond.
        plans_jour = load_plans_from_dict(
            [
                {
                    "id": "cloud_standard",
                    "name": "Standard jour",
                    "daily_token_limit": 100,
                    "allowed_providers": ["groq"],
                }
            ]
        )
        meter2 = self._meter_with(plans_jour, path=self.tmp / "jour.db")
        meter2.assign_plan("box-j", "cloud_standard")
        self.assertTrue(meter2.authorize("box-j", "groq", 50, day=JOUR).allowed)
        meter2.record_usage("box-j", "groq", 80, day=JOUR)
        self.assertEqual(
            meter2.authorize("box-j", "groq", 30, day=JOUR).detail, "quota_day"
        )

    def test_provider_non_autorise_ou_inconnu_prioritaire_sur_quota(self) -> None:
        self._box()
        self.meter.record_usage("box-001", "openai", 100, day=JOUR)
        d1 = self.meter.authorize("box-001", "anthropic", 1, day=JOUR)
        self.assertFalse(d1.allowed)
        self.assertEqual(d1.code, CODE_PROVIDER_NOT_ALLOWED)
        self.assertEqual(d1.detail, "provider_not_in_plan")
        self.assertEqual(d1.provider, "anthropic")
        d2 = self.meter.authorize("box-001", "x/y", 1, day=JOUR)
        self.assertEqual(d2.code, CODE_PROVIDER_NOT_ALLOWED)
        self.assertEqual(d2.detail, "provider_unknown")
        # provider=None : contrôle global du plan seulement.
        self._box("box-002")
        d3 = self.meter.authorize("box-002", None, 100, day=JOUR)
        self.assertTrue(d3.allowed)
        self.assertIsNone(d3.provider)

        plans_vides = load_plans_from_dict(
            [
                {
                    "id": "cloud_standard",
                    "name": "Standard vide",
                    "daily_token_limit": 100,
                    "monthly_token_limit": 100,
                }
            ]
        )
        meter = self._meter_with(plans_vides, path=self.tmp / "vide.db")
        meter.assign_plan("box-v", "cloud_standard")
        for provider in (None, "groq"):
            decision = meter.authorize("box-v", provider, 1, day=JOUR)
            self.assertFalse(decision.allowed)
            self.assertEqual(decision.code, CODE_PROVIDER_NOT_ALLOWED)
            self.assertEqual(decision.detail, "no_provider_allowed")

    def test_plan_absent_inconnu_inactif_ou_local(self) -> None:
        # Aucun abonnement.
        absent = self.meter.authorize("box-sans", "groq", 1, day=JOUR)
        self.assertFalse(absent.allowed)
        self.assertEqual(absent.code, CODE_PLAN_REQUIRED)
        self.assertEqual(absent.detail, "no_plan")

        # Plan inconnu en base (configuration retirée).
        self._box("box-inconnu")
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        try:
            conn.execute(
                "UPDATE miles_cloud_subscriptions SET plan_id = 'plan_disparu' "
                "WHERE box_id = 'box-inconnu'"
            )
            conn.commit()
        finally:
            conn.close()
        inconnu = self.meter.authorize("box-inconnu", "groq", 1, day=JOUR)
        self.assertFalse(inconnu.allowed)
        self.assertEqual(inconnu.code, CODE_PLAN_REQUIRED)
        self.assertEqual(inconnu.detail, "plan_unknown")
        self.assertEqual(inconnu.plan_id, "plan_disparu")

        # Plan local : pas d'appel cloud.
        self._box("box-locale", plan_id="local")
        local = self.meter.authorize("box-locale", "groq", 1, day=JOUR)
        self.assertFalse(local.allowed)
        self.assertEqual(local.code, CODE_PLAN_REQUIRED)
        self.assertEqual(local.detail, "cloud_subscription_required")

    def test_plan_inactif(self) -> None:
        plans = normalize_plans(
            [
                {
                    "id": "cloud_standard",
                    "name": "Standard inactif",
                    "daily_token_limit": 100,
                    "monthly_token_limit": 100,
                    "allowed_providers": ["groq"],
                    "active": False,
                }
            ]
        )
        meter = self._meter_with(plans, path=self.tmp / "inactif.db")
        conn = sqlite3.connect(str(self.tmp / "inactif.db"), timeout=15.0)
        try:
            conn.execute(
                "INSERT INTO miles_cloud_subscriptions (box_id, plan_id, updated_at) "
                "VALUES ('box-i', 'cloud_standard', 1.0)"
            )
            conn.commit()
        finally:
            conn.close()
        decision = meter.authorize("box-i", "groq", 1, day=JOUR)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, CODE_PLAN_REQUIRED)
        self.assertEqual(decision.detail, "plan_inactive")
        self.assertIsNone(meter.get_active_plan("box-i"))

    def test_requested_plan_et_hausse_non_approuvee(self) -> None:
        self._box()
        montee = self.meter.authorize(
            "box-001", "groq", 10, day=JOUR, requested_plan="cloud_premium"
        )
        self.assertFalse(montee.allowed)
        self.assertEqual(montee.code, CODE_PLAN_REQUIRED)
        self.assertEqual(montee.detail, "upgrade_not_approved")
        descente = self.meter.authorize(
            "box-001", "groq", 10, day=JOUR, requested_plan="local"
        )
        self.assertFalse(descente.allowed)
        self.assertEqual(descente.code, CODE_PLAN_REQUIRED)
        self.assertEqual(descente.detail, "plan_mismatch")
        inconnu = self.meter.authorize(
            "box-001", "groq", 10, day=JOUR, requested_plan="plan_invente"
        )
        self.assertFalse(inconnu.allowed)
        self.assertEqual(inconnu.detail, "requested_plan_unavailable")
        meme = self.meter.authorize(
            "box-001", "groq", 10, day=JOUR, requested_plan="cloud_standard"
        )
        self.assertTrue(meme.allowed)

        # Demande de hausse : plan actif inchangé, aucun accès au palier supérieur.
        pending = self.meter.assign_plan("box-001", "cloud_premium")  # approved=False
        self.assertEqual(pending["status"], "pending_approval")
        self.assertEqual(pending["plan_id"], "cloud_standard")
        self.assertEqual(pending["pending_plan_id"], "cloud_premium")
        active = self.meter.get_active_plan("box-001")
        assert active is not None
        self.assertEqual(active.id, "cloud_standard")
        self.assertEqual(
            self.meter.authorize("box-001", "groq", 10, day=JOUR).code, CODE_OK
        )
        self.assertEqual(
            self.meter.authorize("box-001", "anthropic", 10, day=JOUR).detail,
            "provider_not_in_plan",
        )
        self.assertEqual(
            self.meter.authorize(
                "box-001", "openai", 10, day=JOUR, requested_plan="cloud_premium"
            ).detail,
            "upgrade_not_approved",
        )
        # Approbation humaine explicite requise.
        with self.assertRaises(MeteringError):
            self.meter.approve_upgrade("box-001", "")
        with self.assertRaises(MeteringError):
            self.meter.approve_upgrade("box-001", "a\nb")
        with self.assertRaises(MeteringError):
            self.meter.approve_upgrade("box-001", "x" * 81)
        with self.assertRaises(MeteringError):
            self.meter.approve_upgrade("box-001", 123)  # type: ignore[arg-type]
        approved = self.meter.approve_upgrade("box-001", "fondateur")
        self.assertEqual(approved["status"], "approved")
        self.assertEqual(approved["plan_id"], "cloud_premium")
        self.assertEqual(approved["approved_by"], "fondateur")
        sub = self.meter.get_subscription("box-001")
        assert sub is not None
        self.assertEqual(sub["plan_id"], "cloud_premium")
        self.assertIsNone(sub["pending_plan_id"])
        self.assertEqual(sub["approved_by"], "fondateur")
        self.assertIsNotNone(sub["approved_at"])
        self.assertTrue(self.meter.authorize("box-001", "anthropic", 10, day=JOUR).allowed)
        with self.assertRaises(MeteringError):
            self.meter.approve_upgrade("box-001", "fondateur")

    def test_assignation_et_cycle_hausse(self) -> None:
        self._box()
        sub = self.meter.get_subscription("box-001")
        assert sub is not None
        self.assertEqual(sub["plan_id"], "cloud_standard")
        self.assertIsNone(sub["pending_plan_id"])
        # Hause approuvée directement.
        direct = self.meter.assign_plan("box-001", "cloud_premium", approved=True)
        self.assertEqual(direct["status"], "assigned")
        self.assertEqual(direct["plan_id"], "cloud_premium")
        # Redescente immédiate.
        down = self.meter.assign_plan("box-001", "cloud_standard")
        self.assertEqual(down["status"], "assigned")
        self.assertEqual(down["plan_id"], "cloud_standard")
        # Demande de hausse + refus.
        req = self.meter.request_upgrade("box-001", "cloud_premium")
        self.assertEqual(req["status"], "pending_approval")
        self.assertEqual(req["pending_plan_id"], "cloud_premium")
        self.assertTrue(self.meter.reject_upgrade("box-001"))
        self.assertFalse(self.meter.reject_upgrade("box-001"))
        sub = self.meter.get_subscription("box-001")
        assert sub is not None
        self.assertIsNone(sub["pending_plan_id"])
        self.assertEqual(sub["plan_id"], "cloud_standard")
        with self.assertRaises(MeteringError):
            self.meter.request_upgrade("box-001", "cloud_standard")
        with self.assertRaises(MeteringError):
            self.meter.request_upgrade("box-001", "local")
        with self.assertRaises(MeteringError):
            self.meter.request_upgrade("box-001", "plan_invente")
        with self.assertRaises(MeteringError):
            self.meter.request_upgrade("box-sans", "cloud_premium")
        with self.assertRaises(MeteringError):
            self.meter.reject_upgrade("box-sans")
        with self.assertRaises(MeteringError):
            self.meter.approve_upgrade("box-sans", "fondateur")
        with self.assertRaises(MeteringError):
            self.meter.assign_plan("box-001", "plan_invente")
        with self.assertRaises(ValueError):
            self.meter.assign_plan("box-001", "cloud_premium", approved="oui")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.meter.assign_plan("box avec espace", "cloud_standard")

    def test_arguments_invalides_et_jours(self) -> None:
        self._box()
        for bad in (-1, True, False, 1.5, "10", None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    self.meter.authorize("box-001", "groq", bad, day=JOUR)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.meter.authorize("box-001", 123, 1, day=JOUR)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.meter.authorize("box-001", "groq", 1, day=JOUR, requested_plan=123)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.meter.authorize("box avec espace", "groq", 1, day=JOUR)
        for bad_day in ("2026-13-01", "2026-02-30", "27-12-2026", "2026/12/27", 20261227):
            with self.subTest(bad_day=bad_day):
                with self.assertRaises(ValueError):
                    self.meter.authorize("box-001", "groq", 1, day=bad_day)  # type: ignore[arg-type]
                with self.assertRaises(ValueError):
                    validate_day(bad_day)
        self.assertEqual(validate_day("2026-12-27"), "2026-12-27")
        for bad_day in ("", " 2026-12-27 "):
            with self.assertRaises(ValueError):
                validate_day(bad_day)
        # Jour vide/absent : jour courant (horloge fixe).
        self.assertEqual(self.meter.get_usage("box-001", day="")["day"], "2026-12-27")
        # Les espaces autour du jour sont tolérés par authorize.
        self.assertTrue(self.meter.authorize("box-001", "groq", 1, day=" 2026-12-27 ").allowed)
        self.assertEqual(utc_today(horloge_fixe), "2026-12-27")
        self.assertEqual(utc_today(lambda: dt.datetime(2026, 12, 27, 23, 30)), "2026-12-27")
        with self.assertRaises(MeteringError):
            utc_today(lambda: "pas une date")  # type: ignore[arg-type,return-value]

    def test_echec_sqlite_fail_closed(self) -> None:
        self._box("box-001")
        self.meter.close()
        decision = self.meter.authorize("box-001", "groq", 10, day=JOUR)
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(decision.detail, "usage_unavailable")
        reserve = self.meter.authorize_and_reserve("box-001", "groq", 10, day=JOUR)
        self.assertFalse(reserve.allowed)
        self.assertEqual(reserve.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(reserve.detail, "usage_unavailable")
        self.assertIsNone(self.meter.get_active_plan("box-001"))
        with self.assertRaises(MeteringError):
            self.meter.record_usage("box-001", "groq", 10, day=JOUR)
        with self.assertRaises(MeteringError):
            self.meter.get_usage("box-001", day=JOUR)
        with self.assertRaises(MeteringError):
            self.meter.assign_plan("box-002", "cloud_standard")
        with self.assertRaises(MeteringError):
            self.meter.get_subscription("box-001")


class TestUsageEtReservations(_MeterCase):
    def test_record_usage_et_agregats(self) -> None:
        self._box()
        r1 = self.meter.record_usage(
            "box-001", "groq", 10, messages=2, cost_microcents=5, day=JOUR
        )
        self.assertEqual((r1["tokens"], r1["messages"], r1["cost_microcents"]), (10, 2, 5))
        self.assertEqual(r1["provider"], "groq")
        self.assertEqual(r1["period"], "day")
        self.assertEqual(r1["month"], "2026-12")
        r2 = self.meter.record_usage(
            "box-001", "GROQ", 5, messages=1, cost_microcents=7, day=JOUR
        )
        self.assertEqual((r2["tokens"], r2["messages"], r2["cost_microcents"]), (15, 3, 12))
        self.meter.record_usage("box-001", "openai", 20, day=JOUR)
        self.meter.record_usage("box-001", "groq", 5, messages=2, cost_microcents=1, day="2026-12-28")

        par_jour = self.meter.get_usage_by_provider("box-001", day=JOUR)
        self.assertEqual([x["provider"] for x in par_jour], ["groq", "openai"])
        self.assertEqual((par_jour[0]["tokens"], par_jour[0]["messages"], par_jour[0]["cost_microcents"]), (15, 3, 12))
        par_mois = self.meter.get_usage_by_provider("box-001", period="month", day=JOUR)
        self.assertEqual(
            [(x["provider"], x["tokens"], x["messages"]) for x in par_mois],
            [("groq", 20, 5), ("openai", 20, 1)],
        )
        filtre = self.meter.get_usage("box-001", period="month", day=JOUR, provider="groq")
        self.assertEqual((filtre["tokens"], filtre["messages"], filtre["cost_microcents"]), (20, 5, 13))
        self.assertEqual(filtre["provider"], "groq")
        total_jour = self.meter.get_usage("box-001", day=JOUR)
        self.assertEqual((total_jour["tokens"], total_jour["messages"]), (35, 4))
        self.assertIsNone(total_jour["provider"])
        total_mois = self.meter.get_usage("box-001", period="month", day=JOUR)
        self.assertEqual((total_mois["tokens"], total_mois["messages"], total_mois["cost_microcents"]), (40, 6, 13))

    def test_frontieres_de_mois_et_de_jour(self) -> None:
        self._box()
        self.meter.record_usage("box-001", "groq", 100, day="2026-11-30")
        self.meter.record_usage("box-001", "groq", 50, day="2026-12-01")
        self.assertEqual(self.meter.get_usage("box-001", day="2026-11-30")["tokens"], 100)
        self.assertEqual(self.meter.get_usage("box-001", day="2026-12-01")["tokens"], 50)
        self.assertEqual(
            self.meter.get_usage("box-001", period="month", day="2026-12-15")["tokens"], 50
        )
        self.assertEqual(
            self.meter.get_usage("box-001", period="month", day="2026-11-15")["tokens"], 100
        )
        self.assertEqual(
            self.meter.authorize("box-001", "groq", 50, day="2026-12-02").usage_month, 50
        )
        self.assertEqual(
            self.meter.authorize("box-001", "groq", 50, day="2026-11-29").usage_month, 100
        )

    def test_arguments_invalides_usage(self) -> None:
        self._box()
        with self.assertRaises(ValueError):
            self.meter.get_usage("box-001", period="semaine", day=JOUR)
        with self.assertRaises(ValueError):
            self.meter.get_usage_by_provider("box-001", period="an", day=JOUR)
        with self.assertRaises(ValueError):
            self.meter.get_usage("box-001", day=JOUR, provider="inconnu")
        with self.assertRaises(ValueError):
            self.meter.get_usage("box avec espace", day=JOUR)
        with self.assertRaises(ValueError):
            self.meter.record_usage("box-001", "inconnu", 10, day=JOUR)
        with self.assertRaises(ValueError):
            self.meter.record_usage("box-001", "groq", -1, day=JOUR)
        with self.assertRaises(ValueError):
            self.meter.record_usage("box-001", "groq", True, day=JOUR)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.meter.record_usage("box-001", "groq", 1, messages=-1, day=JOUR)
        with self.assertRaises(ValueError):
            self.meter.record_usage("box-001", "groq", 1, cost_microcents=-1, day=JOUR)
        with self.assertRaises(ValueError):
            self.meter.record_usage("box-001", "groq", 1, day="2026-02-30")
        with self.assertRaises(ValueError):
            self.meter.record_usage("box avec espace", "groq", 1, day=JOUR)

    def test_reserver_puis_finaliser(self) -> None:
        self._box()
        reserve = self.meter.authorize_and_reserve("box-001", "groq", 30, day=JOUR)
        self.assertTrue(reserve.allowed)
        self.assertEqual(reserve.code, CODE_OK)
        usage = self.meter.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"]), (30, 1))
        # La réservation consomme immédiatement le quota.
        bloque = self.meter.authorize_and_reserve("box-001", "groq", 61, day=JOUR)
        self.assertFalse(bloque.allowed)
        self.assertEqual(bloque.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(bloque.detail, "provider_quota_day")
        self.assertEqual(self.meter.get_usage("box-001", day=JOUR)["tokens"], 30)
        # Finalisation à l'usage réel + coût.
        final = self.meter.finalize_reservation(
            "box-001", "groq", reserved_tokens=30, actual_tokens=45, day=JOUR, cost_microcents=123
        )
        self.assertEqual((final["tokens"], final["messages"], final["cost_microcents"]), (45, 1, 123))
        # Finalisation sans réservation préalable : ligne créée.
        self._box("box-002")
        cree = self.meter.finalize_reservation(
            "box-002", "openai", reserved_tokens=0, actual_tokens=25, day=JOUR, cost_microcents=77
        )
        self.assertEqual((cree["tokens"], cree["messages"], cree["cost_microcents"]), (25, 1, 77))
        # Finalisation à la baisse : ajustement exact.
        self._box("box-003")
        self.assertTrue(self.meter.authorize_and_reserve("box-003", "groq", 50, day=JOUR).allowed)
        baisse = self.meter.finalize_reservation(
            "box-003", "groq", reserved_tokens=50, actual_tokens=10, day=JOUR
        )
        self.assertEqual((baisse["tokens"], baisse["messages"]), (10, 1))
        self.assertEqual(baisse["cost_microcents"], 0)

    def test_refus_reservation_n_ecrit_rien(self) -> None:
        self._box()
        anthropic = self.meter.authorize_and_reserve("box-001", "anthropic", 10, day=JOUR)
        self.assertFalse(anthropic.allowed)
        self.assertEqual(anthropic.code, CODE_PROVIDER_NOT_ALLOWED)
        self.assertEqual(self.meter.get_usage("box-001", day=JOUR)["tokens"], 0)
        trop = self.meter.authorize_and_reserve("box-001", "groq", 500, day=JOUR)
        self.assertFalse(trop.allowed)
        self.assertEqual(trop.code, CODE_QUOTA_EXCEEDED)
        self.assertEqual(trop.detail, "quota_day")
        self.assertEqual(self.meter.get_usage_by_provider("box-001", day=JOUR), [])
        self._box("box-locale", plan_id="local")
        local = self.meter.authorize_and_reserve("box-locale", "groq", 10, day=JOUR)
        self.assertFalse(local.allowed)
        self.assertEqual(local.code, CODE_PLAN_REQUIRED)
        self.assertEqual(local.detail, "cloud_subscription_required")
        self.assertEqual(self.meter.get_usage("box-locale", day=JOUR)["tokens"], 0)

    def test_liberer_reservation_et_borner_a_zero(self) -> None:
        self._box()
        self.assertTrue(self.meter.authorize_and_reserve("box-001", "groq", 40, day=JOUR).allowed)
        libere = self.meter.release_reservation(
            "box-001", "groq", reserved_tokens=40, day=JOUR
        )
        self.assertEqual((libere["tokens"], libere["messages"], libere["cost_microcents"]), (0, 0, 0))
        self.assertEqual(self.meter.get_usage_by_provider("box-001", day=JOUR), [])
        # Libération sur ligne absente : sans effet, pas d'erreur.
        vide = self.meter.release_reservation("box-001", "groq", reserved_tokens=10, day=JOUR)
        self.assertEqual(vide["tokens"], 0)
        # Trop-perçu libéré : jamais négatif, ligne supprimée.
        self._box("box-002")
        self.assertTrue(self.meter.authorize_and_reserve("box-002", "groq", 25, day=JOUR).allowed)
        self.meter.release_reservation("box-002", "groq", reserved_tokens=100, day=JOUR)
        self.assertEqual(self.meter.get_usage("box-002", day=JOUR)["tokens"], 0)
        self.assertEqual(self.meter.get_usage("box-002", day=JOUR)["messages"], 0)
        self.assertEqual(self.meter.get_usage_by_provider("box-002", day=JOUR), [])

    def test_arguments_invalides_reservation(self) -> None:
        self._box()
        for provider in ("", "   ", 123, None):
            with self.subTest(provider=provider):
                with self.assertRaises(ValueError):
                    self.meter.authorize_and_reserve("box-001", provider, 10, day=JOUR)  # type: ignore[arg-type]
        for est in (-1, True, 1.5, "10"):
            with self.subTest(est=est):
                with self.assertRaises(ValueError):
                    self.meter.authorize_and_reserve("box-001", "groq", est, day=JOUR)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.meter.authorize_and_reserve("box-001", "groq", 10, day=JOUR, messages=-1)
        with self.assertRaises(ValueError):
            self.meter.authorize_and_reserve("box-001", "groq", 10, day=JOUR, requested_plan=3)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            self.meter.authorize_and_reserve("box avec espace", "groq", 10, day=JOUR)
        for kwargs in (
            {"reserved_tokens": -1, "actual_tokens": 1},
            {"reserved_tokens": 1, "actual_tokens": -1},
            {"reserved_tokens": True, "actual_tokens": 1},
            {"reserved_tokens": 1, "actual_tokens": 1, "cost_microcents": -1},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    self.meter.finalize_reservation("box-001", "groq", day=JOUR, **kwargs)
        with self.assertRaises(ValueError):
            self.meter.finalize_reservation("box-001", "inconnu", reserved_tokens=0, actual_tokens=1, day=JOUR)
        with self.assertRaises(ValueError):
            self.meter.release_reservation("box-001", "groq", reserved_tokens=-1, day=JOUR)
        with self.assertRaises(ValueError):
            self.meter.release_reservation("box-001", "groq", reserved_tokens=1, day=JOUR, messages=-1)
        with self.assertRaises(ValueError):
            self.meter.release_reservation("box-001", "inconnu", reserved_tokens=1, day=JOUR)

    def test_mois_et_persistance_entre_instances(self) -> None:
        self._box()
        self.meter.record_usage("box-001", "groq", 10, day=JOUR)
        self.meter.assign_plan("box-001", "cloud_premium")  # pending
        self.meter.close()
        reopened = UsageMeter(self.db_path, plans=self.plans, clock=horloge_fixe)
        try:
            sub = reopened.get_subscription("box-001")
            assert sub is not None
            self.assertEqual(sub["plan_id"], "cloud_standard")
            self.assertEqual(sub["pending_plan_id"], "cloud_premium")
            self.assertEqual(reopened.get_usage("box-001", day=JOUR)["tokens"], 10)
            self.assertEqual(reopened.get_active_plan("box-001").id, "cloud_standard")  # type: ignore[union-attr]
        finally:
            reopened.close()


class TestConcurrenceSQLite(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        # Enregistré en premier : les fermetures (LIFO) s'exécutent avant.
        self.addCleanup(self._tmp.cleanup)

    def test_ecritures_concurrentes_usage_atomique(self) -> None:
        path = self.tmp / "concurrent.db"
        plans = plans_standard()
        main = UsageMeter(path, plans=plans, clock=horloge_fixe)
        self.addCleanup(main.close)
        main.assign_plan("box-001", "cloud_standard")
        workers = [UsageMeter(path, plans=plans, clock=horloge_fixe) for _ in range(4)]
        for w in workers:
            self.addCleanup(w.close)
        errors: list[BaseException] = []
        lock = threading.Lock()

        def worker(meter: UsageMeter) -> None:
            try:
                for _ in range(25):
                    meter.record_usage("box-001", "groq", 10, day=JOUR)
            except BaseException as exc:  # pragma: no cover
                with lock:
                    errors.append(exc)

        threads = [threading.Thread(target=worker, args=(w,)) for w in workers]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        usage = main.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"]), (1000, 100))

    def test_reservations_concurrentes_ne_depassent_pas_le_quota(self) -> None:
        path = self.tmp / "concurrent_quota.db"
        plans = load_plans_from_dict(
            [
                {
                    "id": "cloud_standard",
                    "name": "Standard concurrence",
                    "daily_token_limit": 50,
                    "monthly_token_limit": 1000,
                    "allowed_providers": ["groq"],
                }
            ]
        )
        main = UsageMeter(path, plans=plans, clock=horloge_fixe)
        self.addCleanup(main.close)
        main.assign_plan("box-001", "cloud_standard")
        workers = [UsageMeter(path, plans=plans, clock=horloge_fixe) for _ in range(10)]
        for w in workers:
            self.addCleanup(w.close)
        outcomes: list[tuple[bool, str]] = []
        errors: list[BaseException] = []
        lock = threading.Lock()

        def worker(meter: UsageMeter) -> None:
            try:
                decision = meter.authorize_and_reserve("box-001", "groq", 10, day=JOUR)
                if decision.allowed:
                    meter.finalize_reservation(
                        "box-001", "groq", reserved_tokens=10, actual_tokens=10, day=JOUR
                    )
                with lock:
                    outcomes.append((decision.allowed, decision.detail))
            except BaseException as exc:  # pragma: no cover
                with lock:
                    errors.append(exc)

        threads = [threading.Thread(target=worker, args=(w,)) for w in workers]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(sum(1 for allowed, _ in outcomes if allowed), 5)
        self.assertEqual(
            sorted(detail for allowed, detail in outcomes if not allowed),
            ["quota_day"] * 5,
        )
        usage = main.get_usage("box-001", day=JOUR)
        self.assertEqual((usage["tokens"], usage["messages"]), (50, 5))


if __name__ == "__main__":
    unittest.main()
