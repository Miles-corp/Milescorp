"""Passerelle MILES Cloud : une requête normalisée → un seul fournisseur.

``MilesCloudGateway`` reçoit une ``CloudRequest`` (box, jeton, messages,
fournisseur demandé optionnel, tokens estimés), puis :

1. vérifie le jeton de la box (temps constant, via ``TenantStore``) ;
2. lit le plan actif **approuvé** (aucune hausse de palier automatique) ;
3. choisit un fournisseur autorisé par le plan, présent dans le coffre, selon
   une heuristique simple et déterministe coût puis latence (jamais d'appel
   parallèle à plusieurs fournisseurs) ;
4. réserve atomiquement les tokens estimés (quota fail-closed) ;
5. appelle **une seule fois** l'upstream injectable
   ``upstream.chat(provider, model, messages, api_key)`` avec la clé
   fournisseur lue dans le coffre ;
6. enregistre l'usage réel (tokens, coût estimé si tarifs fournis) et renvoie
   ``CloudResponse`` + métadonnées.

Les clés fournisseur et les jetons de box ne figurent jamais dans la réponse,
les métadonnées, les journaux ou les erreurs publiques (``GatewayError``).
Aucun serveur HTTP, aucun paiement, aucun appel réseau ne sont nécessaires :
l'upstream et le coffre sont injectés (fakes en tests).
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import MappingProxyType
from typing import Any, Callable, Mapping, Optional

from .metering import (
    AuthorizationDecision,
    CODE_OK,
    CODE_PLAN_REQUIRED,
    CODE_PROVIDER_NOT_ALLOWED,
    CODE_QUOTA_EXCEEDED,
    UsageMeter,
)
from .models import (
    CLOUD_PROVIDERS,
    KNOWN_PROVIDERS,
    PlanConfigError,
    normalize_plans,
    normalize_tariffs,
)
from .storage import default_db_path
from .tenants import TenantStore, validate_box_id
from .vault import ProviderVault

logger = logging.getLogger("miles.cloud")

#: Codes d'erreur publics de la passerelle (jamais de détail interne/secret).
ERROR_UNAUTHORIZED = "unauthorized"
ERROR_INVALID_REQUEST = "invalid_request"
ERROR_PLAN_REQUIRED = "plan_required"
ERROR_PROVIDER_NOT_ALLOWED = "provider_not_allowed"
ERROR_QUOTA_EXCEEDED = "quota_exceeded"
ERROR_PROVIDER_UNAVAILABLE = "provider_unavailable"
ERROR_UPSTREAM_FAILED = "upstream_failed"
ERROR_METERING_FAILED = "metering_failed"
ERROR_INTERNAL = "internal_error"

_PUBLIC_MESSAGES: Mapping[str, str] = MappingProxyType(
    {
        ERROR_UNAUTHORIZED: "Authentification refusée.",
        ERROR_INVALID_REQUEST: "Requête invalide.",
        ERROR_PLAN_REQUIRED: (
            "Abonnement ou plan requis ; aucune hausse de palier automatique."
        ),
        ERROR_PROVIDER_NOT_ALLOWED: "Fournisseur non autorisé par le plan.",
        ERROR_QUOTA_EXCEEDED: (
            "Quota du plan atteint ; aucun dépassement automatique."
        ),
        ERROR_PROVIDER_UNAVAILABLE: (
            "Aucun fournisseur cloud disponible pour cette requête."
        ),
        ERROR_UPSTREAM_FAILED: "Le fournisseur cloud n'a pas répondu correctement.",
        ERROR_METERING_FAILED: "Usage non enregistré ; requête refusée.",
        ERROR_INTERNAL: "Erreur interne de la passerelle.",
    }
)

_ALLOWED_ROLES = frozenset({"system", "user", "assistant", "tool"})


class GatewayError(Exception):
    """Erreur publique de la passerelle (message fixe, sans secret).

    ``code`` est un code stable, ``reason`` un détail interne contrôlé (jamais
    un texte fournisseur, une clé ou un jeton).
    """

    def __init__(
        self, code: str, public_message: Optional[str] = None, *, reason: Optional[str] = None
    ) -> None:
        self.code = str(code)
        self.reason = reason
        self.public_message = public_message or _PUBLIC_MESSAGES.get(
            self.code, _PUBLIC_MESSAGES[ERROR_INTERNAL]
        )
        super().__init__(self.public_message)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "error": self.code,
            "message": self.public_message,
        }
        if self.reason is not None:
            data["reason"] = self.reason
        return data


@dataclass(frozen=True)
class CloudRequest:
    """Requête normalisée vers la passerelle (le jeton est masqué du repr)."""

    box_id: str
    token: str = field(repr=False)
    messages: list[dict[str, str]]
    provider: Optional[str] = None
    model: Optional[str] = None
    estimated_tokens: Optional[int] = None
    requested_plan: Optional[str] = None


@dataclass(frozen=True)
class CloudResponse:
    """Réponse publique de la passerelle (sans jeton ni clé fournisseur)."""

    content: str
    provider: str
    model: Optional[str]
    plan_id: str
    tokens_estimated: int
    tokens_used: int
    cost_microcents: Optional[int]
    cost_cents: Optional[float]

    @property
    def metadata(self) -> dict[str, Any]:
        return {
            "provider": self.provider,
            "model": self.model,
            "plan_id": self.plan_id,
            "tokens_estimated": self.tokens_estimated,
            "tokens_used": self.tokens_used,
            "cost_microcents": self.cost_microcents,
            "cost_cents": self.cost_cents,
        }

    def to_dict(self) -> dict[str, Any]:
        return {"content": self.content, "metadata": self.metadata}


def estimate_messages_tokens(messages: list[dict[str, str]]) -> int:
    """Estimation simple (~4 caractères par token), au moins 1 token."""
    total = 0
    for message in messages:
        total += max(1, math.ceil(len(message["content"]) / 4))
    return max(1, total)


def _normalize_latency(latency_ms: Any) -> Mapping[str, int]:
    if latency_ms is None:
        return MappingProxyType({})
    if not isinstance(latency_ms, Mapping):
        raise ValueError("Latence fournisseur invalide (objet attendu).")
    cleaned: dict[str, int] = {}
    for key, value in latency_ms.items():
        if not isinstance(key, str):
            raise ValueError("Nom de fournisseur de latence invalide.")
        name = key.strip().lower()
        if name not in CLOUD_PROVIDERS:
            raise ValueError("Fournisseur de latence inconnu.")
        if name in cleaned:
            raise ValueError("Fournisseur de latence en double.")
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("Latence invalide (entier >= 0 attendu).")
        cleaned[name] = value
    return MappingProxyType(cleaned)


def _strict_nonneg_int_or_none(value: Any) -> Optional[int]:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("token count invalid")
    return value


def _parse_upstream_response(
    raw: Any,
) -> tuple[str, Optional[int], Optional[int], Optional[int]]:
    """Normaliser la réponse upstream en (contenu, total, entrée, sortie).

    Formes acceptées : chaîne (contenu seul) ou objet ``{"content": str,
    "usage": {"prompt_tokens", "completion_tokens", "total_tokens"},
    "tokens": int}``. Toute autre forme lève une ``ValueError`` interne.
    """
    tokens_in: Optional[int] = None
    tokens_out: Optional[int] = None
    total_tokens: Optional[int] = None
    if isinstance(raw, str):
        content = raw
    elif isinstance(raw, Mapping):
        content = raw.get("content")
        if content is None:
            content = raw.get("text")
        if not isinstance(content, str):
            raise ValueError("invalid upstream content")
        usage = raw.get("usage")
        if usage is not None:
            if not isinstance(usage, Mapping):
                raise ValueError("invalid upstream usage")
            prompt = _strict_nonneg_int_or_none(usage.get("prompt_tokens"))
            completion = _strict_nonneg_int_or_none(usage.get("completion_tokens"))
            total = _strict_nonneg_int_or_none(usage.get("total_tokens"))
            if prompt is not None or completion is not None:
                tokens_in = prompt if prompt is not None else 0
                tokens_out = completion if completion is not None else 0
                total_tokens = total if total is not None else tokens_in + tokens_out
            elif total is not None:
                total_tokens = total
        if total_tokens is None:
            top_tokens = _strict_nonneg_int_or_none(raw.get("tokens"))
            if top_tokens is not None:
                total_tokens = top_tokens
    else:
        raise ValueError("invalid upstream response")
    return content, total_tokens, tokens_in, tokens_out


class MilesCloudGateway:
    """Passerelle d'abonnement géré : un seul fournisseur appelé par requête."""

    def __init__(
        self,
        plans: Any,
        tenants: TenantStore,
        meter: UsageMeter,
        upstream: Any,
        vault: ProviderVault,
        *,
        tariffs: Any = None,
        latency_ms: Optional[Mapping[str, int]] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> None:
        self._plans = normalize_plans(plans)
        if not isinstance(tenants, TenantStore):
            raise TypeError("tenants doit être un TenantStore.")
        if not isinstance(meter, UsageMeter):
            raise TypeError("meter doit être un UsageMeter.")
        if meter.plans != self._plans:
            raise PlanConfigError(
                "Les plans de la passerelle et du compteur doivent être identiques."
            )
        if not callable(getattr(upstream, "chat", None)):
            raise TypeError(
                "upstream doit exposer chat(provider, model, messages, api_key)."
            )
        if not callable(getattr(vault, "get_key", None)):
            raise TypeError("vault doit exposer get_key(provider).")
        self.tenants = tenants
        self.meter = meter
        self._upstream = upstream
        self._vault = vault
        self._tariffs = dict(normalize_tariffs(tariffs))
        self._latency = _normalize_latency(latency_ms)
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    @classmethod
    def from_config(
        cls,
        plans: Any,
        *,
        db_path: Optional[Path | str] = None,
        upstream: Any,
        vault: ProviderVault,
        tariffs: Any = None,
        latency_ms: Optional[Mapping[str, int]] = None,
        clock: Optional[Callable[[], datetime]] = None,
    ) -> "MilesCloudGateway":
        """Construire la passerelle, le coffre d'identités et le compteur partagés."""
        normalized = normalize_plans(plans)
        path = Path(db_path) if db_path is not None else default_db_path()
        tenants = TenantStore(path)
        meter = UsageMeter(path, plans=normalized, clock=clock)
        return cls(
            normalized,
            tenants,
            meter,
            upstream,
            vault,
            tariffs=tariffs,
            latency_ms=latency_ms,
            clock=clock,
        )

    @property
    def plans(self) -> dict[str, Any]:
        return dict(self._plans)

    # ----------------------------------------------------------- validations
    def _current_day(self) -> str:
        now = self._clock()
        if not isinstance(now, datetime):
            raise GatewayError(ERROR_INTERNAL, reason="clock")
        if now.tzinfo is None:
            now = now.replace(tzinfo=timezone.utc)
        return now.astimezone(timezone.utc).strftime("%Y-%m-%d")

    @staticmethod
    def _validate_messages(messages: Any) -> list[dict[str, str]]:
        if not isinstance(messages, (list, tuple)) or not messages:
            raise GatewayError(ERROR_INVALID_REQUEST, reason="messages")
        cleaned: list[dict[str, str]] = []
        for item in messages:
            if not isinstance(item, Mapping):
                raise GatewayError(ERROR_INVALID_REQUEST, reason="message")
            role = item.get("role")
            content = item.get("content")
            if not isinstance(role, str) or role not in _ALLOWED_ROLES:
                raise GatewayError(ERROR_INVALID_REQUEST, reason="message_role")
            if not isinstance(content, str) or not content.strip():
                raise GatewayError(ERROR_INVALID_REQUEST, reason="message_content")
            cleaned.append({"role": role, "content": content})
        return cleaned

    @staticmethod
    def _validate_model(model: Any) -> Optional[str]:
        if model is None:
            return None
        if not isinstance(model, str):
            raise GatewayError(ERROR_INVALID_REQUEST, reason="model")
        cleaned = model.strip()
        if (
            not cleaned
            or len(cleaned) > 200
            or any(not ch.isprintable() or ch in "\r\n" for ch in cleaned)
        ):
            raise GatewayError(ERROR_INVALID_REQUEST, reason="model")
        return cleaned

    def _key_for(self, provider: str) -> Optional[str]:
        try:
            key = self._vault.get_key(provider)
        except Exception:
            return None
        if not isinstance(key, str):
            return None
        cleaned = key.strip()
        if not cleaned or any(not ch.isprintable() for ch in cleaned):
            return None
        return cleaned

    def _rank_key(
        self, provider: str, estimated_tokens: int, allowed: tuple[str, ...]
    ) -> tuple[int, int, int, int, int, str]:
        """Heuristique déterministe : coût connu croissant, latence, ordre du plan."""
        tariff = self._tariffs.get(provider)
        cost: Optional[int] = None
        if tariff is not None and tariff.is_configured:
            cost = tariff.estimate_cost_microcents(estimated_tokens, 0)
        latency = self._latency.get(provider)
        return (
            0 if cost is not None else 1,
            cost if cost is not None else 0,
            0 if latency is not None else 1,
            latency if latency is not None else 0,
            allowed.index(provider),
            provider,
        )

    @staticmethod
    def _decision_error(decision: AuthorizationDecision) -> GatewayError:
        if decision.code == CODE_PLAN_REQUIRED:
            return GatewayError(
                ERROR_PLAN_REQUIRED,
                _PUBLIC_MESSAGES[ERROR_PLAN_REQUIRED],
                reason=decision.detail,
            )
        if decision.code == CODE_PROVIDER_NOT_ALLOWED:
            return GatewayError(
                ERROR_PROVIDER_NOT_ALLOWED,
                _PUBLIC_MESSAGES[ERROR_PROVIDER_NOT_ALLOWED],
                reason=decision.detail,
            )
        return GatewayError(
            ERROR_QUOTA_EXCEEDED,
            _PUBLIC_MESSAGES[ERROR_QUOTA_EXCEEDED],
            reason=decision.detail,
        )

    # ------------------------------------------------------------- requête
    def handle(self, request: CloudRequest) -> CloudResponse:
        """Traiter une requête normalisée ; lève ``GatewayError`` en cas de refus."""
        if not isinstance(request, CloudRequest):
            raise GatewayError(ERROR_INVALID_REQUEST, reason="request_type")
        try:
            box_id = validate_box_id(request.box_id)
        except ValueError:
            raise GatewayError(ERROR_INVALID_REQUEST, reason="box_id") from None
        if not isinstance(request.token, str) or not request.token:
            raise GatewayError(ERROR_UNAUTHORIZED, reason="invalid_token")
        messages = self._validate_messages(request.messages)
        requested_provider: Optional[str] = None
        if request.provider is not None:
            if not isinstance(request.provider, str) or not request.provider.strip():
                raise GatewayError(ERROR_INVALID_REQUEST, reason="provider")
            requested_provider = request.provider.strip().lower()
        model = self._validate_model(request.model)
        if request.estimated_tokens is None:
            estimated = estimate_messages_tokens(messages)
        else:
            value = request.estimated_tokens
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise GatewayError(ERROR_INVALID_REQUEST, reason="estimated_tokens")
            estimated = value
        requested_plan: Optional[str] = None
        if request.requested_plan is not None:
            if not isinstance(request.requested_plan, str) or not request.requested_plan.strip():
                raise GatewayError(ERROR_INVALID_REQUEST, reason="requested_plan")
            requested_plan = request.requested_plan.strip()

        # 1. Authentification de la box (temps constant, fail-closed).
        try:
            authenticated = self.tenants.verify(box_id, request.token)
        except Exception:
            authenticated = False
        if not authenticated:
            raise GatewayError(ERROR_UNAUTHORIZED, reason="invalid_token")

        day = self._current_day()

        # 2. Plan actif approuvé (jamais de hausse automatique).
        try:
            plan = self.meter.get_active_plan(box_id)
        except Exception:
            plan = None
        if plan is None:
            raise GatewayError(ERROR_PLAN_REQUIRED, reason="no_active_plan")
        if not plan.is_cloud:
            raise GatewayError(ERROR_PLAN_REQUIRED, reason="cloud_subscription_required")
        if requested_plan is not None and requested_plan != plan.id:
            target = self._plans.get(requested_plan)
            if target is None or not target.active:
                reason = "requested_plan_unavailable"
            elif target.tier > plan.tier:
                reason = "upgrade_not_approved"
            else:
                reason = "plan_mismatch"
            raise GatewayError(ERROR_PLAN_REQUIRED, reason=reason)

        # 3. Fournisseurs autorisés par le plan et présents dans le coffre.
        allowed = tuple(
            provider for provider in plan.allowed_providers if provider in CLOUD_PROVIDERS
        )
        if not allowed:
            raise GatewayError(ERROR_PROVIDER_NOT_ALLOWED, reason="no_provider_allowed")
        if requested_provider is not None and requested_provider not in allowed:
            reason = (
                "provider_unknown"
                if requested_provider not in KNOWN_PROVIDERS
                else "provider_not_in_plan"
            )
            raise GatewayError(ERROR_PROVIDER_NOT_ALLOWED, reason=reason)

        if requested_provider is not None:
            api_key = self._key_for(requested_provider)
            if api_key is None:
                raise GatewayError(ERROR_PROVIDER_UNAVAILABLE, reason="no_provider_key")
            candidates: list[tuple[str, str]] = [(requested_provider, api_key)]
        else:
            ranked = sorted(
                allowed, key=lambda provider: self._rank_key(provider, estimated, allowed)
            )
            candidates = []
            for provider in ranked:
                key = self._key_for(provider)
                if key is not None:
                    candidates.append((provider, key))
            if not candidates:
                raise GatewayError(ERROR_PROVIDER_UNAVAILABLE, reason="no_provider_key")

        # 4. Réservation atomique des tokens estimés (un seul fournisseur).
        chosen: Optional[tuple[str, str, AuthorizationDecision]] = None
        last_decision: Optional[AuthorizationDecision] = None
        for provider_name, api_key in candidates:
            try:
                decision = self.meter.authorize_and_reserve(
                    box_id,
                    provider_name,
                    estimated,
                    day=day,
                    requested_plan=requested_plan,
                )
            except Exception:
                raise GatewayError(
                    ERROR_QUOTA_EXCEEDED, reason="usage_unavailable"
                ) from None
            if not isinstance(decision, AuthorizationDecision):
                raise GatewayError(ERROR_QUOTA_EXCEEDED, reason="usage_unavailable")
            if decision.allowed:
                chosen = (provider_name, api_key, decision)
                break
            last_decision = decision
            if (
                requested_provider is None
                and decision.code == CODE_QUOTA_EXCEEDED
                and decision.detail in ("provider_quota_day", "provider_quota_month")
            ):
                # Seul le quota propre à ce fournisseur est atteint : essayer
                # le fournisseur autorisé suivant (toujours séquentiellement).
                continue
            raise self._decision_error(decision)
        if chosen is None:
            if last_decision is not None:
                raise self._decision_error(last_decision)
            raise GatewayError(ERROR_QUOTA_EXCEEDED, reason="usage_unavailable")
        provider_name, api_key, _decision = chosen

        # 5. Un seul appel upstream, jamais en parallèle.
        try:
            raw_response = self._upstream.chat(provider_name, model, messages, api_key)
        except Exception:
            self._release_quietly(box_id, provider_name, estimated, day)
            logger.warning("miles_cloud: echec_upstream provider=%s", provider_name)
            raise GatewayError(ERROR_UPSTREAM_FAILED, reason="upstream_error") from None
        try:
            content, total_tokens, tokens_in, tokens_out = _parse_upstream_response(
                raw_response
            )
        except Exception:
            self._release_quietly(box_id, provider_name, estimated, day)
            logger.warning("miles_cloud: reponse_invalide provider=%s", provider_name)
            raise GatewayError(
                ERROR_UPSTREAM_FAILED, reason="invalid_upstream_response"
            ) from None

        tokens_used = total_tokens if total_tokens is not None else estimated
        tariff = self._tariffs.get(provider_name)
        cost_microcents: Optional[int] = None
        if tariff is not None and tariff.is_configured:
            if tokens_in is not None and tokens_out is not None:
                cost_in, cost_out = tokens_in, tokens_out
            else:
                # Sans ventilation entrée/sortie, tout est estimé en entrée.
                cost_in, cost_out = tokens_used, 0
            cost_microcents = tariff.estimate_cost_microcents(cost_in, cost_out)

        # 6. Finalisation atomique de l'usage réel.
        try:
            self.meter.finalize_reservation(
                box_id,
                provider_name,
                reserved_tokens=estimated,
                actual_tokens=tokens_used,
                day=day,
                cost_microcents=cost_microcents or 0,
            )
        except Exception:
            logger.error(
                "miles_cloud: finalisation_usage_impossible provider=%s", provider_name
            )
            raise GatewayError(ERROR_METERING_FAILED, reason="metering_failed") from None

        cost_cents = (
            round(cost_microcents / 1_000_000, 6)
            if cost_microcents is not None
            else None
        )
        logger.info(
            "miles_cloud: ok provider=%s plan=%s tokens_estimated=%d tokens_used=%d cost_microcents=%s",
            provider_name,
            plan.id,
            estimated,
            tokens_used,
            "none" if cost_microcents is None else cost_microcents,
        )
        return CloudResponse(
            content=content,
            provider=provider_name,
            model=model,
            plan_id=plan.id,
            tokens_estimated=estimated,
            tokens_used=tokens_used,
            cost_microcents=cost_microcents,
            cost_cents=cost_cents,
        )

    def _release_quietly(
        self, box_id: str, provider: str, reserved_tokens: int, day: str
    ) -> None:
        try:
            self.meter.release_reservation(
                box_id, provider, reserved_tokens=reserved_tokens, day=day
            )
        except Exception:
            logger.error(
                "miles_cloud: liberation_reservation_impossible provider=%s", provider
            )


__all__ = [
    "CloudRequest",
    "CloudResponse",
    "ERROR_INVALID_REQUEST",
    "ERROR_INTERNAL",
    "ERROR_METERING_FAILED",
    "ERROR_PLAN_REQUIRED",
    "ERROR_PROVIDER_NOT_ALLOWED",
    "ERROR_PROVIDER_UNAVAILABLE",
    "ERROR_QUOTA_EXCEEDED",
    "ERROR_UNAUTHORIZED",
    "ERROR_UPSTREAM_FAILED",
    "GatewayError",
    "MilesCloudGateway",
    "estimate_messages_tokens",
]
