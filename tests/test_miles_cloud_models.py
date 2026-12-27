"""Tests des plans, tarifs et de la validation stricte MILES Cloud."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from app.miles_cloud.models import (
    CLOUD_PROVIDERS,
    KNOWN_PROVIDERS,
    MAX_LIMIT,
    MAX_PRICE_CENTS,
    MAX_RATE_CENTS_PER_MILLION,
    PLAN_IDS,
    PLAN_TIERS,
    Plan,
    PlanConfigError,
    ProviderTariff,
    default_plan_configs,
    default_plans,
    estimate_cost_microcents,
    load_plans_from_dict,
    load_plans_from_file,
    load_tariffs_from_dict,
    load_tariffs_from_file,
    normalize_plans,
    normalize_provider_name,
    normalize_tariffs,
)


def plan_local(**overrides):
    data = {
        "id": "local",
        "name": "Local (gratuit)",
        "monthly_price_cents": 0,
        "allowed_providers": ["local"],
    }
    data.update(overrides)
    return data


def plan_standard(**overrides):
    data = {
        "id": "cloud_standard",
        "name": "MILES Cloud Standard",
        "monthly_price_cents": 1550,
        "daily_token_limit": 1000,
        "monthly_token_limit": 10000,
        "allowed_providers": ["groq", "openai"],
        "provider_daily_limits": {"groq": 100},
        "provider_monthly_limits": {"openai": 5000},
    }
    data.update(overrides)
    return data


def plan_premium(**overrides):
    data = {
        "id": "cloud_premium",
        "name": "MILES Cloud Premium",
        "allowed_providers": ["groq", "openai", "anthropic"],
        "daily_token_limit": 5000,
        "monthly_token_limit": 50000,
    }
    data.update(overrides)
    return data


class TestPlansParDefaut(unittest.TestCase):
    def test_trois_plans_neutres_sans_prix_invente(self) -> None:
        plans = default_plans()
        self.assertEqual(tuple(plans.keys()), PLAN_IDS)
        local = plans["local"]
        self.assertEqual(local.monthly_price_cents, 0)
        self.assertTrue(local.is_cloud is False)
        self.assertEqual(local.allowed_providers, ("local",))
        self.assertIsNone(local.daily_token_limit)
        self.assertIsNone(local.monthly_token_limit)
        for plan_id in ("cloud_standard", "cloud_premium"):
            plan = plans[plan_id]
            self.assertTrue(plan.is_cloud)
            self.assertIsNone(plan.monthly_price_cents)
            self.assertIsNone(plan.daily_token_limit)
            self.assertIsNone(plan.monthly_token_limit)
            self.assertEqual(plan.allowed_providers, ())
            self.assertEqual(dict(plan.provider_daily_limits), {})
            self.assertEqual(dict(plan.provider_monthly_limits), {})
            payload = json.loads(json.dumps(plan.to_dict()))
            self.assertIsNone(payload["monthly_price_cents"])
            self.assertTrue(plan.active)
        self.assertEqual(local.tier, 0)
        self.assertEqual(plans["cloud_standard"].tier, 1)
        self.assertEqual(plans["cloud_premium"].tier, 2)
        self.assertEqual(PLAN_TIERS["cloud_premium"], 2)

    def test_configs_par_defaut_fraiches_et_json(self) -> None:
        first = default_plan_configs()
        json.dumps(first)
        self.assertEqual([p["id"] for p in first], list(PLAN_IDS))
        first[1]["monthly_price_cents"] = 999
        first[0]["allowed_providers"].append("openai")
        second = default_plan_configs()
        self.assertIsNone(second[1]["monthly_price_cents"])
        self.assertEqual(second[0]["allowed_providers"], ["local"])
        self.assertEqual(default_plans()["cloud_standard"].monthly_price_cents, None)

    def test_plans_immuables(self) -> None:
        plan = default_plans()["cloud_standard"]
        with self.assertRaises(Exception):
            plan.monthly_price_cents = 10  # type: ignore[misc]
        with self.assertRaises(Exception):
            plan.provider_daily_limits["groq"] = 1  # type: ignore[index]
        self.assertEqual(CLOUD_PROVIDERS[0], "groq")
        self.assertIn("local", KNOWN_PROVIDERS)
        self.assertNotIn("local", CLOUD_PROVIDERS)


class TestValidationPlans(unittest.TestCase):
    def test_construction_directe_et_defauts(self) -> None:
        plan = Plan(id="cloud_standard", name="Standard")
        self.assertIsNone(plan.monthly_price_cents)
        self.assertEqual(plan.allowed_providers, ())
        self.assertTrue(plan.active)
        self.assertTrue(plan.is_cloud)
        local = Plan(
            id="local",
            name="Local",
            monthly_price_cents=0,
            allowed_providers=("local",),
        )
        self.assertFalse(local.is_cloud)
        # Le plan local exige le fournisseur « local ».
        with self.assertRaises(PlanConfigError):
            Plan(id="local", name="Local")
        with self.assertRaises(PlanConfigError):
            Plan(id="inconnu", name="X")

    def test_plans_valides_complets(self) -> None:
        local = Plan.from_dict(plan_local())
        standard = Plan.from_dict(plan_standard())
        premium = Plan.from_dict(plan_premium())
        self.assertEqual(local.allowed_providers, ("local",))
        self.assertEqual(standard.monthly_price_cents, 1550)
        self.assertEqual(standard.allowed_providers, ("groq", "openai"))
        self.assertEqual(dict(standard.provider_daily_limits), {"groq": 100})
        self.assertEqual(dict(standard.provider_monthly_limits), {"openai": 5000})
        self.assertEqual(premium.allowed_providers, ("groq", "openai", "anthropic"))
        # Normalisation des espaces/casse.
        p = Plan.from_dict(plan_standard(allowed_providers=[" Groq ", "OpenAI"]))
        self.assertEqual(p.allowed_providers, ("groq", "openai"))
        # Plan local sans allowed_providers : fournisseur local par défaut.
        l2 = Plan.from_dict({"id": "local", "name": "Local"})
        self.assertEqual(l2.allowed_providers, ("local",))
        # Nom nettoyé.
        p2 = Plan.from_dict(plan_standard(name="  Standard  "))
        self.assertEqual(p2.name, "Standard")

    def test_prix_et_quotas_stricts(self) -> None:
        for field in ("monthly_price_cents",):
            for bad in (-1, True, False, 1.5, "1550", MAX_PRICE_CENTS + 1):
                with self.subTest(field=field, bad=bad):
                    with self.assertRaises(PlanConfigError):
                        Plan.from_dict(plan_standard(**{field: bad}))
        for field in ("daily_token_limit", "monthly_token_limit"):
            for bad in (-1, True, False, 1.5, "100", MAX_LIMIT + 1):
                with self.subTest(field=field, bad=bad):
                    with self.assertRaises(PlanConfigError):
                        Plan.from_dict(plan_standard(**{field: bad}))
        # 0 est une valeur explicite valide pour un quota.
        p = Plan.from_dict(plan_standard(daily_token_limit=0, monthly_token_limit=0))
        self.assertEqual((p.daily_token_limit, p.monthly_token_limit), (0, 0))

    def test_plan_local_contraintes(self) -> None:
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_local(monthly_price_cents=1550))
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_local(monthly_price_cents=-1))
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_local(monthly_price_cents=True))
        # Prix None accepté pour le local (gratuit par nature).
        self.assertIsNone(
            Plan.from_dict(plan_local(monthly_price_cents=None)).monthly_price_cents
        )
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_local(allowed_providers=[]))
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_local(allowed_providers=["local", "groq"]))
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_standard(allowed_providers=["local", "groq"]))
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_standard(allowed_providers=["groq", "local"]))

    def test_fournisseurs_invalides(self) -> None:
        for bad in (None, "groq", 3, {"groq": 1}):
            with self.subTest(bad=bad):
                with self.assertRaises(PlanConfigError):
                    Plan.from_dict(plan_standard(allowed_providers=bad))
        for bad in (["inconnu"], ["groq", "inconnu"], ["Groq", "groq"], [1], ["groq", "local"]):
            with self.subTest(bad=bad):
                with self.assertRaises(PlanConfigError):
                    Plan.from_dict(plan_standard(allowed_providers=bad))
        with self.assertRaises(PlanConfigError):
            Plan(id="cloud_standard", name="X", allowed_providers="groq")  # type: ignore[arg-type]

    def test_limites_par_fournisseur_invalides(self) -> None:
        for field in ("provider_daily_limits", "provider_monthly_limits"):
            for bad_value in (-1, True, 1.5, "10", MAX_LIMIT + 1):
                with self.subTest(field=field, bad=bad_value):
                    with self.assertRaises(PlanConfigError):
                        Plan.from_dict(plan_standard(**{field: {"groq": bad_value}}))
            with self.assertRaises(PlanConfigError):
                Plan.from_dict(plan_standard(**{field: {"inconnu": 10}}))
            with self.assertRaises(PlanConfigError):
                Plan.from_dict(plan_standard(**{field: {"Groq": 1, "groq": 2}}))
            with self.assertRaises(PlanConfigError):
                Plan.from_dict(plan_standard(**{field: {1: 10}}))
            with self.assertRaises(PlanConfigError):
                Plan.from_dict(plan_standard(**{field: [("groq", 1)]}))
            with self.assertRaises(PlanConfigError):
                Plan.from_dict(plan_standard(**{field: "groq"}))
        p = Plan.from_dict(plan_standard(provider_daily_limits={"Groq": 0}))
        self.assertEqual(dict(p.provider_daily_limits), {"groq": 0})

    def test_champs_et_noms_invalides(self) -> None:
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_standard(champ_inconnu=1))
        with self.assertRaises(PlanConfigError):
            Plan.from_dict({"name": "Sans id"})
        with self.assertRaises(PlanConfigError):
            Plan.from_dict({"id": "cloud_standard"})
        with self.assertRaises(PlanConfigError):
            Plan.from_dict("pas un objet")
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_standard(id="plan_invente"))
        for bad_name in ("", "   ", "a\nb", "x" * 81, 12, None):
            with self.subTest(name=bad_name):
                with self.assertRaises(PlanConfigError):
                    Plan.from_dict(plan_standard(name=bad_name))
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_standard(active="oui"))
        with self.assertRaises(PlanConfigError):
            Plan.from_dict(plan_standard(active=1))
        p = Plan.from_dict(plan_standard(active=False))
        self.assertFalse(p.active)


class TestChargementPlans(unittest.TestCase):
    def test_load_plans_from_dict_liste_et_enveloppe(self) -> None:
        plans = load_plans_from_dict([plan_local(), plan_standard(), plan_premium()])
        self.assertEqual(set(plans.keys()), set(PLAN_IDS))
        wrapped = load_plans_from_dict(
            {"plans": [plan_local(), plan_standard()]}
        )
        self.assertEqual(set(wrapped.keys()), {"local", "cloud_standard"})
        self.assertEqual(load_plans_from_dict([]), {})
        self.assertEqual(load_plans_from_dict(()), {})
        # Objets Plan déjà construits acceptés.
        existing = Plan.from_dict(plan_standard())
        loaded = load_plans_from_dict([existing])
        self.assertIs(loaded["cloud_standard"], existing)

    def test_load_plans_from_dict_invalide(self) -> None:
        with self.assertRaises(PlanConfigError):
            load_plans_from_dict({"cloud_standard": plan_standard()})
        with self.assertRaises(PlanConfigError):
            load_plans_from_dict({"plans": [], "autre": 1})
        with self.assertRaises(PlanConfigError):
            load_plans_from_dict({"plans": "pas une liste"})
        with self.assertRaises(PlanConfigError):
            load_plans_from_dict("pas une liste")
        with self.assertRaises(PlanConfigError):
            load_plans_from_dict([plan_local(), plan_standard(), plan_premium(), plan_local()])
        with self.assertRaises(PlanConfigError):
            load_plans_from_dict([plan_standard(), plan_standard(name="Doublon")])
        with self.assertRaises(PlanConfigError):
            load_plans_from_dict([{"id": "cloud_standard"}])
        with self.assertRaises(PlanConfigError):
            load_plans_from_dict([42])

    def test_normalize_plans(self) -> None:
        plans = normalize_plans([plan_local(), plan_standard(), plan_premium()])
        self.assertEqual(set(plans.keys()), set(PLAN_IDS))
        as_mapping = normalize_plans(plans)
        self.assertEqual(set(as_mapping.keys()), set(PLAN_IDS))
        # Mapping id -> Plan.
        by_plan = normalize_plans(
            {"cloud_standard": Plan.from_dict(plan_standard())}
        )
        self.assertEqual(set(by_plan.keys()), {"cloud_standard"})
        # Mapping id -> dict sans champ id.
        raw = plan_standard()
        raw.pop("id")
        by_dict = normalize_plans({"cloud_standard": raw})
        self.assertEqual(by_dict["cloud_standard"].id, "cloud_standard")
        # Enveloppe {"plans": ...}.
        wrapped = normalize_plans({"plans": [plan_standard()]})
        self.assertEqual(set(wrapped.keys()), {"cloud_standard"})
        # Mapping id -> dict avec id cohérent.
        consistent = normalize_plans({"cloud_standard": plan_standard()})
        self.assertEqual(consistent["cloud_standard"].id, "cloud_standard")

    def test_normalize_plans_invalide(self) -> None:
        with self.assertRaises(PlanConfigError):
            normalize_plans(None)
        with self.assertRaises(PlanConfigError):
            normalize_plans("texte")
        with self.assertRaises(PlanConfigError):
            normalize_plans(123)
        with self.assertRaises(PlanConfigError):
            normalize_plans(
                {
                    "local": Plan.from_dict(plan_local()),
                    "cloud_standard": Plan.from_dict(plan_standard()),
                    "cloud_premium": Plan.from_dict(plan_premium()),
                    "quatrieme": Plan.from_dict(plan_premium()),
                }
            )
        with self.assertRaises(PlanConfigError):
            normalize_plans({"cloud_standard": Plan.from_dict(plan_premium())})
        with self.assertRaises(PlanConfigError):
            normalize_plans({"cloud_standard": plan_premium()})  # id incohérent
        with self.assertRaises(PlanConfigError):
            normalize_plans({"cloud_standard": 3})
        with self.assertRaises(PlanConfigError):
            normalize_plans([plan_standard()] * 3 + [plan_local()])
        with self.assertRaises(PlanConfigError):
            normalize_plans({1: Plan.from_dict(plan_standard())})

    def test_fichier_plans(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "plans.json"
            good.write_text(
                json.dumps({"plans": [plan_local(), plan_standard()]}),
                encoding="utf-8",
            )
            loaded = load_plans_from_file(good)
            self.assertEqual(set(loaded.keys()), {"local", "cloud_standard"})
            self.assertEqual(load_plans_from_file(str(good))["cloud_standard"].monthly_price_cents, 1550)
            missing = Path(tmp) / "absent.json"
            with self.assertRaises(PlanConfigError):
                load_plans_from_file(missing)
            broken = Path(tmp) / "broken.json"
            broken.write_text("{invalide", encoding="utf-8")
            with self.assertRaises(PlanConfigError):
                load_plans_from_file(broken)
            wrong = Path(tmp) / "wrong.json"
            wrong.write_text(json.dumps({"cloud_standard": {}}), encoding="utf-8")
            with self.assertRaises(PlanConfigError):
                load_plans_from_file(wrong)


class TestTarifs(unittest.TestCase):
    def test_tarif_valide_et_calcul(self) -> None:
        tariff = ProviderTariff(
            input_cents_per_million_tokens=100,
            output_cents_per_million_tokens=600,
        )
        self.assertTrue(tariff.is_configured)
        # 10 * 100 + 5 * 600 = 4000 micro-centimes.
        self.assertEqual(tariff.estimate_cost_microcents(10, 5), 4000)
        self.assertEqual(tariff.estimate_cost_microcents(0, 0), 0)
        self.assertEqual(
            tariff.to_dict(),
            {
                "input_cents_per_million_tokens": 100,
                "output_cents_per_million_tokens": 600,
            },
        )
        self.assertEqual(estimate_cost_microcents(tariff, 10, 5), 4000)

    def test_tarif_neutre_sans_valeur_inventee(self) -> None:
        vide = ProviderTariff()
        self.assertFalse(vide.is_configured)
        self.assertIsNone(vide.estimate_cost_microcents(10, 5))
        self.assertIsNone(estimate_cost_microcents(None, 10, 5))
        self.assertIsNone(estimate_cost_microcents(vide, 10, 5))

    def test_tarif_incomplet_ou_invalide(self) -> None:
        with self.assertRaises(PlanConfigError):
            ProviderTariff(input_cents_per_million_tokens=100)
        with self.assertRaises(PlanConfigError):
            ProviderTariff(output_cents_per_million_tokens=100)
        for bad in (-1, True, False, 1.5, "100", MAX_RATE_CENTS_PER_MILLION + 1):
            with self.subTest(bad=bad):
                with self.assertRaises(PlanConfigError):
                    ProviderTariff(
                        input_cents_per_million_tokens=bad,
                        output_cents_per_million_tokens=0,
                    )
                with self.assertRaises(PlanConfigError):
                    ProviderTariff(
                        input_cents_per_million_tokens=0,
                        output_cents_per_million_tokens=bad,
                    )
        with self.assertRaises(PlanConfigError):
            ProviderTariff.from_dict({"input_cents_per_million_tokens": 1})
        with self.assertRaises(PlanConfigError):
            ProviderTariff.from_dict(
                {
                    "input_cents_per_million_tokens": 1,
                    "output_cents_per_million_tokens": 2,
                    "extra": 3,
                }
            )
        with self.assertRaises(PlanConfigError):
            ProviderTariff.from_dict("pas un objet")
        tariff = ProviderTariff(
            input_cents_per_million_tokens=1,
            output_cents_per_million_tokens=2,
        )
        for bad in (-1, True, False, 1.5, "10"):
            with self.assertRaises(ValueError):
                tariff.estimate_cost_microcents(bad, 0)
            with self.assertRaises(ValueError):
                tariff.estimate_cost_microcents(0, bad)

    def test_chargement_tarifs(self) -> None:
        self.assertEqual(load_tariffs_from_dict(None), {})
        raw = {"openai": {"input_cents_per_million_tokens": 100, "output_cents_per_million_tokens": 600}}
        tariffs = load_tariffs_from_dict(raw)
        self.assertEqual(tariffs["openai"].estimate_cost_microcents(1, 1), 700)
        wrapped = load_tariffs_from_dict({"tariffs": raw})
        self.assertEqual(wrapped["openai"].estimate_cost_microcents(1, 1), 700)
        with_none = load_tariffs_from_dict({"openai": None, "groq": raw["openai"]})
        self.assertEqual(set(with_none.keys()), {"groq"})
        from_obj = load_tariffs_from_dict({"openai": tariffs["openai"]})
        self.assertIs(from_obj["openai"], tariffs["openai"])
        with self.assertRaises(PlanConfigError):
            load_tariffs_from_dict({"inconnu": raw["openai"]})
        with self.assertRaises(PlanConfigError):
            load_tariffs_from_dict({"OpenAI": raw["openai"], "openai": raw["openai"]})
        with self.assertRaises(PlanConfigError):
            load_tariffs_from_dict({1: raw["openai"]})
        with self.assertRaises(PlanConfigError):
            load_tariffs_from_dict("texte")
        with self.assertRaises(PlanConfigError):
            load_tariffs_from_dict({"tariffs": "texte"})
        with self.assertRaises(PlanConfigError):
            load_tariffs_from_dict({"openai": {"input_cents_per_million_tokens": 1}})

    def test_normalize_tariffs(self) -> None:
        empty = normalize_tariffs(None)
        self.assertEqual(dict(empty), {})
        tariff = ProviderTariff(
            input_cents_per_million_tokens=10,
            output_cents_per_million_tokens=20,
        )
        normalized = normalize_tariffs({"openai": tariff})
        self.assertEqual(dict(normalized), {"openai": tariff})
        normalized2 = normalize_tariffs(
            {"openai": {"input_cents_per_million_tokens": 10, "output_cents_per_million_tokens": 20}}
        )
        self.assertEqual(normalized2["openai"].estimate_cost_microcents(1, 1), 30)
        with self.assertRaises(PlanConfigError):
            normalize_tariffs({"inconnu": tariff})
        with self.assertRaises(PlanConfigError):
            normalize_tariffs({1: tariff})
        with self.assertRaises(PlanConfigError):
            normalize_tariffs("texte")
        with self.assertRaises(PlanConfigError):
            normalize_tariffs({"OpenAI": tariff, "openai": tariff})

    def test_fichier_tarifs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "tarifs.json"
            good.write_text(
                json.dumps(
                    {
                        "openai": {
                            "input_cents_per_million_tokens": 100,
                            "output_cents_per_million_tokens": 600,
                        }
                    }
                ),
                encoding="utf-8",
            )
            tariffs = load_tariffs_from_file(good)
            self.assertEqual(tariffs["openai"].estimate_cost_microcents(10, 5), 4000)
            with self.assertRaises(PlanConfigError):
                load_tariffs_from_file(Path(tmp) / "absent.json")
            broken = Path(tmp) / "broken.json"
            broken.write_text("[]", encoding="utf-8")
            with self.assertRaises(PlanConfigError):
                load_tariffs_from_file(broken)


class TestNormalizeProviderName(unittest.TestCase):
    def test_noms_valides_et_invalides(self) -> None:
        self.assertEqual(normalize_provider_name(" OpenAI "), "openai")
        self.assertEqual(normalize_provider_name("local"), "local")
        self.assertEqual(normalize_provider_name("OPENAI_COMPAT"), "openai_compat")
        for bad in ("inconnu", "", "gro q", 3, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    normalize_provider_name(bad)


if __name__ == "__main__":
    unittest.main()
