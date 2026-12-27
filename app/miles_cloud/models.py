"""Plans, quotas et tarifs fournisseurs de MILES Cloud — configuration stricte.

Règles produits (``docs/specs/AI_PROVIDER_ROUTING_V1.md`` sections 4 et 5) :

- **trois plans maximum** : ``local`` (gratuit, sur la box), ``cloud_standard``
  et ``cloud_premium`` ;
- **aucun prix publiable n'est inventé ici** : le prix mensuel, les quotas et
  les listes de fournisseurs sont des valeurs de configuration chargées d'un
  dict ou d'un fichier JSON. Les valeurs par défaut sont neutres (``None``,
  listes vides) et la passerelle refuse tout appel cloud tant qu'une
  configuration humaine explicite n'a pas été fournie ;
- les prix définitifs, quotas inclus, devise, paliers et marge cible sont une
  **décision humaine** (questions bloquantes de la spec, section 7) ;
- validation stricte : entiers non booléens, ``>= 0``, fournisseurs connus,
  champs inconnus refusés.

Les montants sont exprimés en **centimes** (prix mensuel) et les tarifs
fournisseurs en **centimes par million de tokens** (entrée et sortie
distinctes, comme les APIs réelles). Le coût est conservé en micro-centimes
entiers (``tokens * taux``) pour éviter toute erreur d'arrondi flottant.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType
from typing import Any, Iterable, Mapping, Optional

#: Trois plans maximum (identifiants stables, ordre = paliers croissants).
MAX_PLANS = 3
PLAN_IDS: tuple[str, ...] = ("local", "cloud_standard", "cloud_premium")
PLAN_TIERS: Mapping[str, int] = MappingProxyType(
    {"local": 0, "cloud_standard": 1, "cloud_premium": 2}
)

#: Fournisseurs cloud du catalogue (extensible par configuration/code revu).
CLOUD_PROVIDERS: tuple[str, ...] = (
    "groq",
    "gemini",
    "openai",
    "anthropic",
    "xai",
    "mistral",
    "openai_compat",
)

#: Fournisseurs connus, local compris (le local reste sur la box).
KNOWN_PROVIDERS: tuple[str, ...] = ("local",) + CLOUD_PROVIDERS

#: Bornes de validation (entières, non booléennes).
MAX_LIMIT = 10_000_000_000
MAX_PRICE_CENTS = 100_000_000
MAX_RATE_CENTS_PER_MILLION = 100_000_000


class PlanConfigError(ValueError):
    """Configuration de plan ou de tarif invalide (message public, sans secret)."""


def _strict_non_negative_int(value: Any, name: str, *, maximum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise PlanConfigError(f"{name} : entier strict attendu.")
    if value < 0:
        raise PlanConfigError(f"{name} : valeur négative interdite.")
    if value > maximum:
        raise PlanConfigError(f"{name} : valeur trop élevée.")
    return value


def normalize_provider_name(provider: Any) -> str:
    """Normaliser un nom de fournisseur connu (``ValueError`` sinon)."""
    if not isinstance(provider, str):
        raise ValueError("Nom de fournisseur invalide.")
    name = provider.strip().lower()
    if name not in KNOWN_PROVIDERS:
        raise ValueError("Fournisseur inconnu.")
    return name


def _normalize_limit_map(
    raw: Any, attr_name: str
) -> Mapping[str, int]:
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        raise PlanConfigError(f"{attr_name} doit être un objet fournisseur -> entier.")
    cleaned: dict[str, int] = {}
    for key, value in raw.items():
        if not isinstance(key, str):
            raise PlanConfigError(f"{attr_name} : nom de fournisseur invalide.")
        name = key.strip().lower()
        if name not in KNOWN_PROVIDERS:
            raise PlanConfigError(f"{attr_name} : fournisseur inconnu.")
        if name in cleaned:
            raise PlanConfigError(f"{attr_name} : fournisseur en double.")
        cleaned[name] = _strict_non_negative_int(
            value, f"{attr_name}.{name}", maximum=MAX_LIMIT
        )
    return MappingProxyType(cleaned)


@dataclass(frozen=True)
class Plan:
    """Plan MILES Cloud configurable (valeurs neutres par défaut).

    ``None`` signifie « non configuré » (décision humaine en attente) ; ``0``
    est une valeur explicite (prix local gratuit, quota nul = blocage total).
    """

    id: str
    name: str
    monthly_price_cents: Optional[int] = None
    daily_token_limit: Optional[int] = None
    monthly_token_limit: Optional[int] = None
    allowed_providers: tuple[str, ...] = ()
    provider_daily_limits: Mapping[str, int] = field(default_factory=dict)
    provider_monthly_limits: Mapping[str, int] = field(default_factory=dict)
    active: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or self.id not in PLAN_IDS:
            raise PlanConfigError(
                "Identifiant de plan invalide (attendu : local, cloud_standard ou cloud_premium)."
            )
        if (
            not isinstance(self.name, str)
            or not self.name.strip()
            or len(self.name) > 80
            or any(not ch.isprintable() for ch in self.name)
        ):
            raise PlanConfigError("Nom de plan invalide.")
        if self.monthly_price_cents is not None:
            _strict_non_negative_int(
                self.monthly_price_cents,
                "monthly_price_cents",
                maximum=MAX_PRICE_CENTS,
            )
            if self.id == "local" and self.monthly_price_cents != 0:
                raise PlanConfigError(
                    "Le plan local est gratuit : monthly_price_cents doit valoir 0 ou None."
                )
        for attr in ("daily_token_limit", "monthly_token_limit"):
            value = getattr(self, attr)
            if value is not None:
                _strict_non_negative_int(value, attr, maximum=MAX_LIMIT)
        if not isinstance(self.active, bool):
            raise PlanConfigError("active doit être un booléen strict.")
        raw_providers = self.allowed_providers
        if not isinstance(raw_providers, (list, tuple)):
            raise PlanConfigError("allowed_providers doit être une liste ou un tuple.")
        normalized: list[str] = []
        for item in raw_providers:
            if not isinstance(item, str):
                raise PlanConfigError("Nom de fournisseur autorisé invalide.")
            provider = item.strip().lower()
            if provider not in KNOWN_PROVIDERS:
                raise PlanConfigError("Fournisseur autorisé inconnu.")
            if provider in normalized:
                raise PlanConfigError("Fournisseur autorisé en double.")
            normalized.append(provider)
        if self.id == "local":
            if tuple(normalized) != ("local",):
                raise PlanConfigError(
                    "Le plan local autorise uniquement le fournisseur local."
                )
        elif "local" in normalized:
            raise PlanConfigError(
                "Un plan cloud ne peut pas autoriser le fournisseur local."
            )
        object.__setattr__(self, "allowed_providers", tuple(normalized))
        object.__setattr__(
            self, "provider_daily_limits",
            _normalize_limit_map(self.provider_daily_limits, "provider_daily_limits"),
        )
        object.__setattr__(
            self, "provider_monthly_limits",
            _normalize_limit_map(self.provider_monthly_limits, "provider_monthly_limits"),
        )

    @property
    def tier(self) -> int:
        return PLAN_TIERS[self.id]

    @property
    def is_cloud(self) -> bool:
        return self.id != "local"

    @classmethod
    def from_dict(cls, data: Any) -> "Plan":
        if not isinstance(data, Mapping):
            raise PlanConfigError("Définition de plan invalide (objet attendu).")
        allowed_keys = {
            "id",
            "name",
            "monthly_price_cents",
            "daily_token_limit",
            "monthly_token_limit",
            "allowed_providers",
            "provider_daily_limits",
            "provider_monthly_limits",
            "active",
        }
        unknown = [str(key) for key in data.keys() if key not in allowed_keys]
        if unknown:
            raise PlanConfigError("Champ de plan inconnu : " + ", ".join(sorted(unknown)) + ".")
        if "id" not in data:
            raise PlanConfigError("Champ id manquant dans le plan.")
        if "name" not in data:
            raise PlanConfigError("Champ name manquant dans le plan.")
        plan_id = data["id"]
        default_providers: Iterable[str] = ("local",) if plan_id == "local" else ()
        raw_name = data["name"]
        name = raw_name.strip() if isinstance(raw_name, str) else raw_name
        return cls(
            id=plan_id,
            name=name,
            monthly_price_cents=data.get("monthly_price_cents"),
            daily_token_limit=data.get("daily_token_limit"),
            monthly_token_limit=data.get("monthly_token_limit"),
            allowed_providers=data.get("allowed_providers", default_providers),
            provider_daily_limits=data.get("provider_daily_limits", {}),
            provider_monthly_limits=data.get("provider_monthly_limits", {}),
            active=data.get("active", True),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "monthly_price_cents": self.monthly_price_cents,
            "daily_token_limit": self.daily_token_limit,
            "monthly_token_limit": self.monthly_token_limit,
            "allowed_providers": list(self.allowed_providers),
            "provider_daily_limits": dict(self.provider_daily_limits),
            "provider_monthly_limits": dict(self.provider_monthly_limits),
            "active": self.active,
        }


def default_plan_configs() -> list[dict[str, Any]]:
    """Configuration neutre des trois plans (aucun prix cloud ni quota inventé).

    Les prix cloud, quotas et fournisseurs autorisés restent à décider par un
    humain puis à fournir via ``load_plans_from_dict`` / ``load_plans_from_file``.
    Le plan local est gratuit par nature (prix ``0``), sans quota cloud.
    """
    return [
        {
            "id": "local",
            "name": "Local (gratuit)",
            "monthly_price_cents": 0,
            "daily_token_limit": None,
            "monthly_token_limit": None,
            "allowed_providers": ["local"],
            "provider_daily_limits": {},
            "provider_monthly_limits": {},
            "active": True,
        },
        {
            "id": "cloud_standard",
            "name": "MILES Cloud Standard",
            "monthly_price_cents": None,
            "daily_token_limit": None,
            "monthly_token_limit": None,
            "allowed_providers": [],
            "provider_daily_limits": {},
            "provider_monthly_limits": {},
            "active": True,
        },
        {
            "id": "cloud_premium",
            "name": "MILES Cloud Premium",
            "monthly_price_cents": None,
            "daily_token_limit": None,
            "monthly_token_limit": None,
            "allowed_providers": [],
            "provider_daily_limits": {},
            "provider_monthly_limits": {},
            "active": True,
        },
    ]


def default_plans() -> dict[str, Plan]:
    """Plans neutres par défaut (chargés et validés ; rien n'est publiable)."""
    return load_plans_from_dict(default_plan_configs())


def load_plans_from_dict(data: Any) -> dict[str, Plan]:
    """Charger et valider jusqu'à trois plans depuis une liste ou ``{"plans": [...]}``."""
    if isinstance(data, Mapping):
        extra = [str(key) for key in data.keys() if key != "plans"]
        if extra or "plans" not in data:
            raise PlanConfigError(
                "Configuration des plans invalide : clé 'plans' attendue uniquement."
            )
        items: Any = data["plans"]
    else:
        items = data
    if not isinstance(items, (list, tuple)):
        raise PlanConfigError("La liste des plans doit être une liste.")
    if len(items) > MAX_PLANS:
        raise PlanConfigError("Trois plans maximum.")
    plans: dict[str, Plan] = {}
    for item in items:
        plan = item if isinstance(item, Plan) else Plan.from_dict(item)
        if plan.id in plans:
            raise PlanConfigError(f"Plan en double : {plan.id}.")
        plans[plan.id] = plan
    return plans


def normalize_plans(plans: Any) -> dict[str, Plan]:
    """Accepter des ``Plan`` déjà construits ou une configuration brute validée."""
    if isinstance(plans, Mapping):
        if all(isinstance(value, Plan) for value in plans.values()):
            if len(plans) > MAX_PLANS:
                raise PlanConfigError("Trois plans maximum.")
            result: dict[str, Plan] = {}
            for key, plan in plans.items():
                if key != plan.id:
                    raise PlanConfigError(
                        "Clé de plan incohérente avec son identifiant."
                    )
                result[plan.id] = plan
            return result
        if "plans" in plans:
            return load_plans_from_dict(plans)
        if all(isinstance(value, Mapping) for value in plans.values()):
            items: list[dict[str, Any]] = []
            for key, value in plans.items():
                if not isinstance(key, str):
                    raise PlanConfigError("Identifiant de plan invalide.")
                if "id" in value and value["id"] != key:
                    raise PlanConfigError(
                        "Clé de plan incohérente avec son identifiant."
                    )
                merged = dict(value)
                merged.setdefault("id", key)
                items.append(merged)
            return load_plans_from_dict(items)
        raise PlanConfigError("Configuration des plans invalide.")
    if isinstance(plans, (list, tuple)):
        return load_plans_from_dict(list(plans))
    raise PlanConfigError("Configuration des plans invalide.")


def load_plans_from_file(path: Path | str) -> dict[str, Plan]:
    """Charger les plans depuis un fichier JSON (erreurs publiques sans secret)."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise PlanConfigError("Fichier de plans illisible ou JSON invalide.") from None
    return load_plans_from_dict(data)


@dataclass(frozen=True)
class ProviderTariff:
    """Tarif fournisseur en centimes par million de tokens (entrée/sortie).

    Les deux taux sont fournis ensemble, ou aucun (``None``) : aucun tarif
    par défaut n'est inventé.
    """

    input_cents_per_million_tokens: Optional[int] = None
    output_cents_per_million_tokens: Optional[int] = None

    def __post_init__(self) -> None:
        values = (
            self.input_cents_per_million_tokens,
            self.output_cents_per_million_tokens,
        )
        if all(value is None for value in values):
            return
        if any(value is None for value in values):
            raise PlanConfigError(
                "Tarif fournisseur incomplet : les taux entrée et sortie sont requis ensemble."
            )
        _strict_non_negative_int(
            self.input_cents_per_million_tokens,
            "input_cents_per_million_tokens",
            maximum=MAX_RATE_CENTS_PER_MILLION,
        )
        _strict_non_negative_int(
            self.output_cents_per_million_tokens,
            "output_cents_per_million_tokens",
            maximum=MAX_RATE_CENTS_PER_MILLION,
        )

    @property
    def is_configured(self) -> bool:
        return (
            self.input_cents_per_million_tokens is not None
            and self.output_cents_per_million_tokens is not None
        )

    @classmethod
    def from_dict(cls, data: Any) -> "ProviderTariff":
        if not isinstance(data, Mapping):
            raise PlanConfigError("Tarif fournisseur invalide (objet attendu).")
        allowed = {"input_cents_per_million_tokens", "output_cents_per_million_tokens"}
        unknown = [str(key) for key in data.keys() if key not in allowed]
        if unknown:
            raise PlanConfigError(
                "Champ de tarif inconnu : " + ", ".join(sorted(unknown)) + "."
            )
        return cls(
            input_cents_per_million_tokens=data.get("input_cents_per_million_tokens"),
            output_cents_per_million_tokens=data.get("output_cents_per_million_tokens"),
        )

    def to_dict(self) -> dict[str, Optional[int]]:
        return {
            "input_cents_per_million_tokens": self.input_cents_per_million_tokens,
            "output_cents_per_million_tokens": self.output_cents_per_million_tokens,
        }

    def estimate_cost_microcents(self, tokens_in: int, tokens_out: int) -> Optional[int]:
        """Coût exact en micro-centimes (``1 centime = 1 000 000 micro-centimes``)."""
        for value in (tokens_in, tokens_out):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError("Nombre de tokens invalide (entier >= 0 attendu).")
        if not self.is_configured:
            return None
        return (
            tokens_in * int(self.input_cents_per_million_tokens)
            + tokens_out * int(self.output_cents_per_million_tokens)
        )


def estimate_cost_microcents(
    tariff: Optional[ProviderTariff], tokens_in: int, tokens_out: int
) -> Optional[int]:
    """Coût estimé en micro-centimes, ou ``None`` si aucun tarif fourni."""
    if tariff is None:
        return None
    return tariff.estimate_cost_microcents(tokens_in, tokens_out)


def load_tariffs_from_dict(data: Any) -> dict[str, ProviderTariff]:
    """Charger les tarifs fournisseurs (``{"groq": {...}}`` ou ``{"tariffs": ...}``)."""
    if data is None:
        return {}
    if not isinstance(data, Mapping):
        raise PlanConfigError("Tarifs fournisseurs invalides (objet attendu).")
    if set(data.keys()) == {"tariffs"}:
        inner = data["tariffs"]
        if not isinstance(inner, Mapping):
            raise PlanConfigError("Tarifs fournisseurs invalides (objet attendu).")
        data = inner
    tariffs: dict[str, ProviderTariff] = {}
    for key, value in data.items():
        if not isinstance(key, str):
            raise PlanConfigError("Nom de fournisseur de tarif invalide.")
        provider = key.strip().lower()
        if provider not in CLOUD_PROVIDERS:
            raise PlanConfigError("Fournisseur de tarif inconnu.")
        if provider in tariffs:
            raise PlanConfigError("Fournisseur de tarif en double.")
        if value is None:
            continue
        tariffs[provider] = (
            value if isinstance(value, ProviderTariff) else ProviderTariff.from_dict(value)
        )
    return tariffs


def normalize_tariffs(tariffs: Any) -> Mapping[str, ProviderTariff]:
    """Valider un mapping de tarifs déjà construits ou bruts."""
    if tariffs is None:
        return MappingProxyType({})
    if isinstance(tariffs, Mapping) and all(
        isinstance(value, ProviderTariff) for value in tariffs.values()
    ):
        result: dict[str, ProviderTariff] = {}
        for key, value in tariffs.items():
            if not isinstance(key, str):
                raise PlanConfigError("Nom de fournisseur de tarif invalide.")
            provider = key.strip().lower()
            if provider not in CLOUD_PROVIDERS:
                raise PlanConfigError("Fournisseur de tarif inconnu.")
            if provider in result:
                raise PlanConfigError("Fournisseur de tarif en double.")
            result[provider] = value
        return MappingProxyType(result)
    return MappingProxyType(load_tariffs_from_dict(tariffs))


def load_tariffs_from_file(path: Path | str) -> dict[str, ProviderTariff]:
    """Charger les tarifs fournisseurs depuis un fichier JSON."""
    try:
        raw = Path(path).read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeError, json.JSONDecodeError):
        raise PlanConfigError("Fichier de tarifs illisible ou JSON invalide.") from None
    return load_tariffs_from_dict(data)


__all__ = [
    "CLOUD_PROVIDERS",
    "KNOWN_PROVIDERS",
    "MAX_LIMIT",
    "MAX_PLANS",
    "MAX_PRICE_CENTS",
    "MAX_RATE_CENTS_PER_MILLION",
    "PLAN_IDS",
    "Plan",
    "PlanConfigError",
    "ProviderTariff",
    "default_plan_configs",
    "default_plans",
    "estimate_cost_microcents",
    "load_plans_from_dict",
    "load_plans_from_file",
    "load_tariffs_from_dict",
    "load_tariffs_from_file",
    "normalize_plans",
    "normalize_provider_name",
    "normalize_tariffs",
]
