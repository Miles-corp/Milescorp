"""Fondations de la passerelle « MILES Cloud » (stdlib uniquement).

Aucun paiement réel, aucun réseau réel, aucun secret intégré : les prix et
quotas cloud par défaut sont neutres (``None``) et doivent être fournis par
une configuration humaine ; les clés fournisseurs viennent d'un coffre injecté
(dict ou variables d'environnement) et ne sont jamais renvoyées aux box.

Modules :

- :mod:`app.miles_cloud.models` : plans, tarifs, validation stricte ;
- :mod:`app.miles_cloud.storage` : base SQLite minimale (WAL, transactions) ;
- :mod:`app.miles_cloud.tenants` : identités box (jetons hachés SHA-256) ;
- :mod:`app.miles_cloud.vault` : coffres de clés fournisseur (dict / env) ;
- :mod:`app.miles_cloud.metering` : abonnements, quotas, usage atomique ;
- :mod:`app.miles_cloud.gateway` : :class:`MilesCloudGateway` ;
- :mod:`app.miles_cloud.http_api` : API HTTP stdlib (``POST /v1/chat``,
  ``GET /health``, chargement de configuration au démarrage).
"""

from .gateway import (
    ERROR_INTERNAL,
    ERROR_INVALID_REQUEST,
    ERROR_METERING_FAILED,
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
from .metering import (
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
from .models import (
    CLOUD_PROVIDERS,
    KNOWN_PROVIDERS,
    MAX_LIMIT,
    MAX_PLANS,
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
from .storage import DEFAULT_DB, ENV_DB, SqliteStore, default_db_path
from .tenants import (
    BOX_ID_PATTERN,
    TOKEN_PREFIX,
    IssuedCredential,
    TenantError,
    TenantStore,
    generate_token,
    hash_token,
    validate_box_id,
)
from .vault import DictVault, EnvVault, ProviderVault

__all__ = [
    "AuthorizationDecision",
    "BOX_ID_PATTERN",
    "CLOUD_PROVIDERS",
    "CODE_OK",
    "CODE_PLAN_REQUIRED",
    "CODE_PROVIDER_NOT_ALLOWED",
    "CODE_QUOTA_EXCEEDED",
    "CloudRequest",
    "CloudResponse",
    "DECISION_CODES",
    "DEFAULT_DB",
    "DictVault",
    "ENV_DB",
    "ERROR_INTERNAL",
    "ERROR_INVALID_REQUEST",
    "ERROR_METERING_FAILED",
    "ERROR_PLAN_REQUIRED",
    "ERROR_PROVIDER_NOT_ALLOWED",
    "ERROR_PROVIDER_UNAVAILABLE",
    "ERROR_QUOTA_EXCEEDED",
    "ERROR_UNAUTHORIZED",
    "ERROR_UPSTREAM_FAILED",
    "EnvVault",
    "GatewayError",
    "IssuedCredential",
    "KNOWN_PROVIDERS",
    "MAX_LIMIT",
    "MAX_PLANS",
    "MAX_PRICE_CENTS",
    "MAX_RATE_CENTS_PER_MILLION",
    "MeteringError",
    "MilesCloudGateway",
    "PLAN_IDS",
    "PLAN_TIERS",
    "Plan",
    "PlanConfigError",
    "ProviderTariff",
    "ProviderVault",
    "SqliteStore",
    "TOKEN_PREFIX",
    "TenantError",
    "TenantStore",
    "UsageMeter",
    "default_db_path",
    "default_plan_configs",
    "default_plans",
    "estimate_cost_microcents",
    "estimate_messages_tokens",
    "generate_token",
    "hash_token",
    "load_plans_from_dict",
    "load_plans_from_file",
    "load_tariffs_from_dict",
    "load_tariffs_from_file",
    "normalize_plans",
    "normalize_provider_name",
    "normalize_tariffs",
    "utc_today",
    "validate_box_id",
    "validate_day",
]
