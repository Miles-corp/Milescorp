"""API HTTP de la passerelle MILES Cloud (stdlib uniquement, sans TLS intégré).

Expose deux points d'entrée minimaux au-dessus de
:class:`app.miles_cloud.gateway.MilesCloudGateway` :

- ``POST /v1/chat`` : requête JSON bornée (``box_id``, jeton Bearer ou champ
  ``token``, ``messages``, ``provider``/``model``/``requested_plan``
  optionnels) → appel de ``gateway.handle`` → réponse JSON publique ;
- ``GET /health`` : sonde de vie sans secret ni configuration.

Principes de sécurité :

- corps de requête borné (``MAX_BODY_BYTES``) et strictement validé (JSON
  objet, UTF-8, pas de clés inconnues ni de doublons) ;
- aucune clé fournisseur, aucun jeton de box, aucun corps ou détail interne
  dans les réponses, les erreurs ou les journaux ;
- en-têtes ``Cache-Control: no-store``, ``X-Content-Type-Options: nosniff``,
  ``Referrer-Policy: no-referrer`` et ``Content-Type`` JSON sur toutes les
  réponses, y compris les erreurs de méthode inconnue ou de requête mal
  formée (jamais de page HTML stdlib ni d'écho de la méthode) ;
- redirections HTTP interdites côté client (voir
  :mod:`app.ai_providers.miles_cloud`) ;
- le service n'intègre pas TLS : en production, il doit être placé derrière
  un reverse proxy HTTPS (et idéalement sur une écoute locale).

Le chargement de configuration au démarrage passe par
``MilesCloudGateway.from_config`` (voir :func:`build_gateway_from_config`),
avec des plans/tarifs fournis par fichier JSON, dict ou variables
d'environnement. Aucune clé n'est codée en dur ; les clés fournisseur sont
lues dans ``EnvVault`` (``MILES_CLOUD_PROVIDER_KEY_<PROVIDER>``).
"""

from __future__ import annotations

import json
import logging
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import MappingProxyType
from typing import Any, Mapping, Optional
from urllib.parse import urlsplit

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
    GatewayError,
    MilesCloudGateway,
)
from .models import (
    PlanConfigError,
    load_plans_from_file,
    load_tariffs_from_file,
    normalize_plans,
    normalize_tariffs,
)
from .storage import ENV_DB
from .vault import EnvVault, ProviderVault

logger = logging.getLogger("miles.cloud.http")

#: Limite par défaut du corps JSON (octets).
MAX_BODY_BYTES = 256 * 1024
#: Borne haute acceptée pour une limite de corps personnalisée.
MAX_BODY_BYTES_CEILING = 4 * 1024 * 1024

#: Délai de socket par défaut (secondes) et bornes.
DEFAULT_REQUEST_TIMEOUT = 30.0
MIN_REQUEST_TIMEOUT = 1.0
MAX_REQUEST_TIMEOUT = 120.0

#: Valeurs par défaut d'écoute (sans secret ; écoute locale par défaut).
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8787

#: Variables d'environnement de configuration du service.
ENV_CONFIG = "MILES_CLOUD_CONFIG"
ENV_PLANS_FILE = "MILES_CLOUD_PLANS_FILE"
ENV_PLANS_JSON = "MILES_CLOUD_PLANS_JSON"
ENV_TARIFFS_FILE = "MILES_CLOUD_TARIFFS_FILE"
ENV_TARIFFS_JSON = "MILES_CLOUD_TARIFFS_JSON"
ENV_LATENCY_JSON = "MILES_CLOUD_LATENCY_JSON"
ENV_HTTP_HOST = "MILES_CLOUD_HTTP_HOST"
ENV_HTTP_PORT = "MILES_CLOUD_HTTP_PORT"

#: Codes et statuts HTTP publics (liste fermée pour les erreurs de passerelle).
STATUS_BY_ERROR: Mapping[str, int] = MappingProxyType(
    {
        ERROR_UNAUTHORIZED: 401,
        ERROR_INVALID_REQUEST: 400,
        ERROR_PLAN_REQUIRED: 402,
        ERROR_PROVIDER_NOT_ALLOWED: 403,
        ERROR_QUOTA_EXCEEDED: 429,
        ERROR_PROVIDER_UNAVAILABLE: 503,
        ERROR_UPSTREAM_FAILED: 502,
        ERROR_METERING_FAILED: 500,
        ERROR_INTERNAL: 500,
    }
)

#: Messages fixes de la couche HTTP (jamais de détail interne).
_MSG_INVALID_REQUEST = "Requête invalide."
_MSG_PAYLOAD_TOO_LARGE = "Corps de requête trop volumineux."
_MSG_UNSUPPORTED_MEDIA = "Type de contenu non pris en charge."
_MSG_NOT_FOUND = "Ressource introuvable."
_MSG_METHOD_NOT_ALLOWED = "Méthode non autorisée."
_MSG_INTERNAL = "Erreur interne de la passerelle."
_MSG_TIMEOUT = "Délai d'attente dépassé."

#: Erreurs générées par la bibliothèque stdlib → JSON public fixe (jamais de
#: message brut ni de HTML). Les autres codes retombent sur 500 générique.
_STDLIB_ERROR_JSON: Mapping[int, tuple[int, str, str]] = MappingProxyType(
    {
        400: (400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST),
        414: (414, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST),
        431: (431, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST),
        505: (505, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST),
    }
)

_ALLOWED_CHAT_FIELDS = frozenset(
    {"box_id", "token", "messages", "provider", "model", "requested_plan"}
)
_ALLOWED_CONFIG_FIELDS = frozenset({"plans", "tariffs", "latency_ms", "db_path"})


class ApiError(Exception):
    """Erreur HTTP publique à message fixe (aucun détail interne)."""

    def __init__(self, status: int, code: str, message: str) -> None:
        self.status = int(status)
        self.code = str(code)
        self.message = str(message)
        super().__init__(self.message)


def _env_text(env_map: Mapping[str, Any], nom: str) -> Optional[str]:
    brut = env_map.get(nom)
    if not isinstance(brut, str):
        return None
    valeur = brut.strip()
    return valeur or None


def _json_strict(raw: bytes) -> Any:
    """Décoder un JSON strict : UTF-8, pas de NaN/Infini ni de clés en double."""
    texte = raw.decode("utf-8")

    def _sans_doublon(paires: list[tuple[str, Any]]) -> dict[str, Any]:
        resultat: dict[str, Any] = {}
        for cle, valeur in paires:
            if cle in resultat:
                raise ValueError("clé JSON en double")
            resultat[cle] = valeur
        return resultat

    def _sans_constante(_valeur: str) -> Any:
        raise ValueError("constante JSON interdite")

    return json.loads(
        texte,
        object_pairs_hook=_sans_doublon,
        parse_constant=_sans_constante,
    )


def charger_config(
    source: Any = None, *, env: Optional[Mapping[str, str]] = None
) -> dict[str, Any]:
    """Charger la configuration MILES Cloud (dict, fichier JSON ou env).

    ``source`` peut être :

    - un dict ``{"plans": ..., "tariffs": ..., "latency_ms": ..., "db_path":
      ...}`` (champs optionnels sauf ``plans``) ;
    - un chemin de fichier JSON contenant ce même objet ;
    - ``None`` : lecture de ``MILES_CLOUD_CONFIG`` (fichier JSON) ou, à
      défaut, de ``MILES_CLOUD_PLANS_FILE`` / ``MILES_CLOUD_PLANS_JSON`` et
      des variables optionnelles de tarifs/latence/base.

    Aucune valeur de prix, quota ou clé n'est inventée : l'absence de plans
    lève ``PlanConfigError`` (fail-closed). Les messages d'erreur ne
    contiennent aucun secret.
    """
    env_map: Mapping[str, Any] = os.environ if env is None else env

    if source is None:
        chemin = _env_text(env_map, ENV_CONFIG)
        if chemin:
            source = chemin
        else:
            plans_file = _env_text(env_map, ENV_PLANS_FILE)
            plans_json = _env_text(env_map, ENV_PLANS_JSON)
            if plans_file:
                plans = load_plans_from_file(plans_file)
            elif plans_json:
                try:
                    plans = normalize_plans(_json_strict(plans_json.encode("utf-8")))
                except (ValueError, UnicodeError, json.JSONDecodeError):
                    raise PlanConfigError(
                        "Configuration des plans JSON invalide."
                    ) from None
            else:
                raise PlanConfigError(
                    "Configuration des plans manquante "
                    "(MILES_CLOUD_CONFIG, MILES_CLOUD_PLANS_FILE ou "
                    "MILES_CLOUD_PLANS_JSON)."
                )
            tariffs: Any = None
            tariffs_file = _env_text(env_map, ENV_TARIFFS_FILE)
            tariffs_json = _env_text(env_map, ENV_TARIFFS_JSON)
            if tariffs_file:
                tariffs = load_tariffs_from_file(tariffs_file)
            elif tariffs_json:
                try:
                    tariffs = normalize_tariffs(
                        _json_strict(tariffs_json.encode("utf-8"))
                    )
                except (ValueError, UnicodeError, json.JSONDecodeError):
                    raise PlanConfigError(
                        "Configuration des tarifs JSON invalide."
                    ) from None
            latency: Any = None
            latency_json = _env_text(env_map, ENV_LATENCY_JSON)
            if latency_json:
                try:
                    latency = _json_strict(latency_json.encode("utf-8"))
                except (ValueError, UnicodeError, json.JSONDecodeError):
                    raise PlanConfigError(
                        "Configuration de latence JSON invalide."
                    ) from None
            return {
                "plans": plans,
                "tariffs": tariffs,
                "latency_ms": latency,
                "db_path": _env_text(env_map, ENV_DB),
            }

    if isinstance(source, (str, Path)):
        try:
            # Même parseur strict que le corps HTTP : UTF-8, pas de clés en
            # double ni de constantes NaN/Infini.
            donnees = _json_strict(Path(source).read_bytes())
        except (OSError, UnicodeError, ValueError, RecursionError):
            raise PlanConfigError(
                "Fichier de configuration MILES Cloud illisible ou JSON invalide."
            ) from None
        source = donnees

    if not isinstance(source, Mapping):
        raise PlanConfigError(
            "Configuration MILES Cloud invalide (objet attendu)."
        )
    inconnus = [str(cle) for cle in source.keys() if cle not in _ALLOWED_CONFIG_FIELDS]
    if inconnus:
        raise PlanConfigError(
            "Champ de configuration inconnu : "
            + ", ".join(sorted(inconnus))
            + "."
        )
    if "plans" not in source:
        raise PlanConfigError(
            "Champ plans manquant dans la configuration MILES Cloud."
        )
    plans = normalize_plans(source["plans"])
    brut_tarifs = source.get("tariffs")
    if isinstance(brut_tarifs, (str, Path)):
        tariffs = load_tariffs_from_file(brut_tarifs)
    elif brut_tarifs is None:
        tariffs = None
    else:
        tariffs = normalize_tariffs(brut_tarifs)
    latency = source.get("latency_ms")
    brut_db = source.get("db_path")
    if brut_db is not None:
        if not isinstance(brut_db, str) or not brut_db.strip():
            raise PlanConfigError("db_path invalide.")
        db_path: Optional[str] = brut_db.strip()
    else:
        db_path = _env_text(env_map, ENV_DB)
    return {
        "plans": plans,
        "tariffs": tariffs,
        "latency_ms": latency,
        "db_path": db_path,
    }


class _UnavailableUpstream:
    """Upstream de repli fail-closed quand aucun upstream réel n'est injecté."""

    def chat(self, provider: str, model: Any, messages: Any, api_key: str) -> Any:
        raise RuntimeError("upstream non configure")


def build_gateway_from_config(
    source: Any = None,
    *,
    env: Optional[Mapping[str, str]] = None,
    upstream: Any = None,
    db_path: Optional[Path | str] = None,
    vault: Optional[ProviderVault] = None,
    clock: Any = None,
) -> MilesCloudGateway:
    """Construire la passerelle via ``MilesCloudGateway.from_config``.

    La configuration (plans, tarifs, latence, base) provient de ``source``
    (dict ou fichier JSON) ou de l'environnement via :func:`charger_config`.
    Les clés fournisseur viennent de ``vault`` (coffre injecté) ou, par
    défaut, de ``EnvVault(env)`` ; elles ne sont jamais écrites dans la
    configuration. Sans upstream injecté, la passerelle reste fail-closed
    (toute requête échoue en ``upstream_failed`` / 502).
    """
    donnees = charger_config(source, env=env)
    chemin = db_path if db_path is not None else donnees.get("db_path")
    if isinstance(chemin, str):
        chemin = chemin.strip() or None
    boite = upstream if upstream is not None else _UnavailableUpstream()
    coffre = vault if vault is not None else EnvVault(env)
    return MilesCloudGateway.from_config(
        donnees["plans"],
        db_path=chemin,
        upstream=boite,
        vault=coffre,
        tariffs=donnees.get("tariffs"),
        latency_ms=donnees.get("latency_ms"),
        clock=clock,
    )


def _parse_bearer(valeur: Optional[str]) -> tuple[Optional[str], bool]:
    """Analyser ``Authorization: Bearer <jeton>`` → (jeton, invalide)."""
    if valeur is None:
        return None, False
    texte = str(valeur).strip()
    if not texte:
        return None, True
    morceaux = texte.split(None, 1)
    if len(morceaux) != 2 or morceaux[0].lower() != "bearer":
        return None, True
    jeton = morceaux[1].strip()
    if not jeton or any(ch.isspace() or not ch.isprintable() for ch in jeton):
        return None, True
    return jeton, False


def _borner_entier(valeur: Any, nom: str, minimum: int, maximum: int) -> int:
    if isinstance(valeur, bool) or not isinstance(valeur, int):
        raise ValueError(f"{nom} doit être un entier.")
    if valeur < minimum or valeur > maximum:
        raise ValueError(f"{nom} hors bornes.")
    return valeur


def _borner_timeout(valeur: Any) -> float:
    if isinstance(valeur, bool) or not isinstance(valeur, (int, float)):
        raise ValueError("request_timeout doit être un nombre.")
    flottant = float(valeur)
    if flottant < MIN_REQUEST_TIMEOUT or flottant > MAX_REQUEST_TIMEOUT:
        raise ValueError("request_timeout hors bornes.")
    return flottant


class MilesCloudHTTPHandler(BaseHTTPRequestHandler):
    """Gestionnaire HTTP de la passerelle (configuré par ``make_handler``)."""

    server_version = "MilesCloud/1.0"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    #: Renseignés par ``make_handler`` sur la sous-classe retournée.
    gateway: MilesCloudGateway
    max_body_bytes: int = MAX_BODY_BYTES
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT

    def setup(self) -> None:
        super().setup()
        try:
            self.connection.settimeout(self.request_timeout)
        except OSError:
            pass

    # ----------------------------------------------------------- journalisation
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        # Le gestionnaire de base écrit sur stderr avec la requête brute ;
        # on le désactive au profit d'un journal minimal sans secret.
        return None

    def _journaliser(self, status: int) -> None:
        chemin = urlsplit(getattr(self, "path", "") or "").path
        chemin = "".join(ch for ch in chemin if ch.isprintable())[:80]
        commande = "".join(
            ch
            for ch in str(getattr(self, "command", "-") or "-")
            if ch.isprintable()
        )[:32] or "-"
        logger.info(
            "miles_cloud_http: %s %s -> %d",
            commande,
            chemin,
            int(status),
        )

    # ---------------------------------------------------------------- réponses
    def _send_json(
        self,
        status: int,
        payload: Mapping[str, Any],
        *,
        extra_headers: Optional[Mapping[str, str]] = None,
    ) -> None:
        try:
            corps = json.dumps(
                payload, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            ).encode("utf-8")
        except (TypeError, ValueError):
            status = 500
            corps = json.dumps(
                {"error": ERROR_INTERNAL, "message": _MSG_INTERNAL},
                ensure_ascii=False,
                separators=(",", ":"),
            ).encode("utf-8")
        try:
            self.send_response(int(status))
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Pragma", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Connection", "close")
            if extra_headers:
                for cle, valeur in extra_headers.items():
                    self.send_header(cle, valeur)
            self.end_headers()
            if getattr(self, "command", "") != "HEAD":
                self.wfile.write(corps)
        except OSError:
            pass
        finally:
            self.close_connection = True
            self._journaliser(status)

    def _send_error_json(
        self,
        status: int,
        code: str,
        message: str,
        *,
        extra_headers: Optional[Mapping[str, str]] = None,
    ) -> None:
        self._send_json(
            status,
            {"error": code, "message": message},
            extra_headers=extra_headers,
        )

    # ------------------------------------------------------------- lecture JSON
    def _read_json_body(self) -> dict[str, Any]:
        if self.headers.get("Transfer-Encoding"):
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        raw_length = self.headers.get("Content-Length")
        if raw_length is None:
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        try:
            length = int(str(raw_length).strip(), 10)
        except (TypeError, ValueError):
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST) from None
        if length < 0:
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        if length > self.max_body_bytes:
            raise ApiError(413, "payload_too_large", _MSG_PAYLOAD_TOO_LARGE)
        if length == 0:
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        try:
            raw = self.rfile.read(length)
        except TimeoutError:
            raise ApiError(408, ERROR_INVALID_REQUEST, _MSG_TIMEOUT) from None
        except OSError:
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST) from None
        if not isinstance(raw, (bytes, bytearray)) or len(raw) != length:
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        try:
            donnees = _json_strict(bytes(raw))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, RecursionError):
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST) from None
        if not isinstance(donnees, dict):
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        return donnees

    def _gateway_error(self, exc: GatewayError) -> None:
        statut = STATUS_BY_ERROR.get(exc.code)
        if statut is None:
            statut = 500
            code = ERROR_INTERNAL
        else:
            code = exc.code
        # Toujours le message public fixe du code : jamais un message
        # personnalisé, un motif interne ou une donnée de requête.
        message = GatewayError(code).public_message
        self._send_error_json(statut, code, message)

    # ------------------------------------------------------------------ routes
    def _dispatch_get(self) -> None:
        parties = urlsplit(self.path)
        if parties.path == "/health":
            if parties.query:
                raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
            self._send_json(200, {"status": "ok", "service": "miles_cloud"})
            return
        if parties.path == "/v1/chat":
            self._send_error_json(
                405,
                "method_not_allowed",
                _MSG_METHOD_NOT_ALLOWED,
                extra_headers={"Allow": "POST"},
            )
            return
        raise ApiError(404, "not_found", _MSG_NOT_FOUND)

    def _dispatch_post(self) -> None:
        parties = urlsplit(self.path)
        if parties.path == "/health":
            self._send_error_json(
                405,
                "method_not_allowed",
                _MSG_METHOD_NOT_ALLOWED,
                extra_headers={"Allow": "GET"},
            )
            return
        if parties.path != "/v1/chat":
            raise ApiError(404, "not_found", _MSG_NOT_FOUND)
        if parties.query:
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        type_contenu = str(self.headers.get("Content-Type") or "")
        media = type_contenu.split(";", 1)[0].strip().lower()
        if media != "application/json":
            raise ApiError(415, "unsupported_media_type", _MSG_UNSUPPORTED_MEDIA)
        donnees = self._read_json_body()
        inconnus = [cle for cle in donnees.keys() if cle not in _ALLOWED_CHAT_FIELDS]
        if inconnus:
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        jeton_entete, entete_invalide = _parse_bearer(
            self.headers.get("Authorization")
        )
        if entete_invalide:
            raise ApiError(
                401, ERROR_UNAUTHORIZED, GatewayError(ERROR_UNAUTHORIZED).public_message
            )
        if "token" in donnees and not isinstance(donnees["token"], str):
            raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        jeton_corps = donnees.get("token")
        if jeton_entete is not None and jeton_corps is not None:
            if jeton_entete != jeton_corps:
                raise ApiError(400, ERROR_INVALID_REQUEST, _MSG_INVALID_REQUEST)
        jeton = (
            jeton_entete
            if jeton_entete is not None
            else (jeton_corps if isinstance(jeton_corps, str) else "")
        )
        try:
            requete = CloudRequest(
                box_id=donnees.get("box_id", ""),
                token=jeton,
                messages=donnees.get("messages"),
                provider=donnees.get("provider"),
                model=donnees.get("model"),
                requested_plan=donnees.get("requested_plan"),
            )
            reponse = self.gateway.handle(requete)
        except GatewayError as exc:
            self._gateway_error(exc)
            return
        except Exception as exc:  # noqa: BLE001 — jamais de détail interne
            logger.error(
                "miles_cloud_http: erreur_interne type=%s", type(exc).__name__
            )
            self._send_error_json(500, ERROR_INTERNAL, _MSG_INTERNAL)
            return
        self._send_json(
            200,
            {
                "content": reponse.content,
                "provider": reponse.provider,
                "model": reponse.model,
                "plan_id": reponse.plan_id,
                "tokens_estimated": reponse.tokens_estimated,
                "tokens_used": reponse.tokens_used,
                "cost_microcents": reponse.cost_microcents,
                "cost_cents": reponse.cost_cents,
            },
        )

    def _dispatch(self, fonction: Any) -> None:
        try:
            fonction()
        except ApiError as exc:
            self._send_error_json(exc.status, exc.code, exc.message)
        except TimeoutError:
            self._send_error_json(408, ERROR_INVALID_REQUEST, _MSG_TIMEOUT)
        except OSError:
            self.close_connection = True
        except Exception as exc:  # noqa: BLE001 — filet de sécurité public
            logger.error(
                "miles_cloud_http: erreur_interne type=%s", type(exc).__name__
            )
            self._send_error_json(500, ERROR_INTERNAL, _MSG_INTERNAL)

    def send_error(
        self,
        code: int,
        message: Optional[str] = None,
        explain: Optional[str] = None,
    ) -> None:
        """Remplacer les erreurs HTML stdlib par un JSON public fixe.

        Les méthodes inconnues (``TRACE``, ``CONNECT``, ``FOO``…) et les
        requêtes mal formées ne doivent produire ni page HTML, ni écho de la
        méthode ou du message brut : on répond avec un code fermé et les
        en-têtes de sécurité habituels.
        """
        if getattr(self, "request_version", "") == "HTTP/0.9":
            # Requête mal formée : forcer HTTP/1.1 pour émettre les en-têtes.
            self.request_version = self.protocol_version
        try:
            code_entier = int(code)
        except (TypeError, ValueError):
            code_entier = 500
        if code_entier == 501:
            # Méthode non gérée : 405 sur route connue (avec Allow), 404 sinon.
            self._dispatch(self._repondre_methode_refusee)
            return
        statut, code_erreur, msg = _STDLIB_ERROR_JSON.get(
            code_entier, (500, ERROR_INTERNAL, _MSG_INTERNAL)
        )
        try:
            self._send_error_json(statut, code_erreur, msg)
        except Exception:  # noqa: BLE001 — jamais d'exception dans send_error
            self.close_connection = True

    def do_GET(self) -> None:  # noqa: N802
        self._dispatch(self._dispatch_get)

    def do_POST(self) -> None:  # noqa: N802
        self._dispatch(self._dispatch_post)

    def _repondre_methode_refusee(self) -> None:
        try:
            parties = urlsplit(self.path)
            if parties.path == "/health":
                allow = "GET"
            elif parties.path == "/v1/chat":
                allow = "POST"
            else:
                raise ApiError(404, "not_found", _MSG_NOT_FOUND)
            self._send_error_json(
                405,
                "method_not_allowed",
                _MSG_METHOD_NOT_ALLOWED,
                extra_headers={"Allow": allow},
            )
        except ApiError as exc:
            self._send_error_json(exc.status, exc.code, exc.message)

    def do_HEAD(self) -> None:  # noqa: N802
        self._dispatch(self._repondre_methode_refusee)

    def do_PUT(self) -> None:  # noqa: N802
        self._dispatch(self._repondre_methode_refusee)

    def do_DELETE(self) -> None:  # noqa: N802
        self._dispatch(self._repondre_methode_refusee)

    def do_PATCH(self) -> None:  # noqa: N802
        self._dispatch(self._repondre_methode_refusee)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._dispatch(self._repondre_methode_refusee)


def make_handler(
    gateway: MilesCloudGateway,
    *,
    max_body_bytes: int = MAX_BODY_BYTES,
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
) -> type[MilesCloudHTTPHandler]:
    """Retourner une classe de gestionnaire liée à ``gateway``."""
    if not callable(getattr(gateway, "handle", None)):
        raise ValueError("gateway invalide (méthode handle attendue).")
    limite = _borner_entier(
        max_body_bytes, "max_body_bytes", 1, MAX_BODY_BYTES_CEILING
    )
    timeout = _borner_timeout(request_timeout)

    class _ConfiguredHandler(MilesCloudHTTPHandler):
        pass

    _ConfiguredHandler.gateway = gateway
    _ConfiguredHandler.max_body_bytes = limite
    _ConfiguredHandler.request_timeout = timeout
    return _ConfiguredHandler


class MilesCloudHTTPServer(ThreadingHTTPServer):
    """Serveur HTTP multi-thread daemon (sans TLS intégré)."""

    daemon_threads = True
    allow_reuse_address = True


def create_server(
    host: str,
    port: int,
    gateway: MilesCloudGateway,
    *,
    max_body_bytes: int = MAX_BODY_BYTES,
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
) -> MilesCloudHTTPServer:
    """Créer (sans le démarrer) le serveur HTTP sur ``host:port``."""
    if not isinstance(host, str) or not host.strip():
        raise ValueError("Hôte d'écoute invalide.")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("Port d'écoute invalide.")
    handler = make_handler(
        gateway,
        max_body_bytes=max_body_bytes,
        request_timeout=request_timeout,
    )
    return MilesCloudHTTPServer((host.strip(), port), handler)


def serve(
    host: str,
    port: int,
    gateway: MilesCloudGateway,
    *,
    max_body_bytes: int = MAX_BODY_BYTES,
    request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
) -> None:
    """Démarrer le serveur HTTP et servir jusqu'à interruption."""
    serveur = create_server(
        host,
        port,
        gateway,
        max_body_bytes=max_body_bytes,
        request_timeout=request_timeout,
    )
    logger.info(
        "miles_cloud_http: ecoute host=%s port=%d",
        host,
        int(serveur.server_address[1]),
    )
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        serveur.server_close()


def main(argv: Optional[list[str]] = None) -> int:
    """Point d'entrée CLI minimal (configuration via fichier/dict/env)."""
    import argparse

    parser = argparse.ArgumentParser(
        prog="miles-cloud-http",
        description="Passerelle HTTP MILES Cloud (placer derrière un reverse proxy HTTPS).",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Fichier JSON de configuration (plans, tarifs, latence, db_path).",
    )
    parser.add_argument(
        "--host",
        default=os.environ.get(ENV_HTTP_HOST, DEFAULT_HOST),
        help="Adresse d'écoute (défaut : 127.0.0.1).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help="Port d'écoute (défaut : MILES_CLOUD_HTTP_PORT ou 8787).",
    )
    args = parser.parse_args(argv)
    port = args.port
    if port is None:
        brut = os.environ.get(ENV_HTTP_PORT, str(DEFAULT_PORT)).strip()
        try:
            port = int(brut, 10)
        except ValueError:
            logger.error("miles_cloud_http: port invalide")
            return 2
    try:
        gateway = build_gateway_from_config(args.config)
    except (PlanConfigError, ValueError):
        logger.error("miles_cloud_http: configuration invalide")
        return 2
    try:
        serve(args.host, port, gateway)
    finally:
        try:
            gateway.tenants.close()
        finally:
            gateway.meter.close()
    return 0


__all__ = [
    "ApiError",
    "DEFAULT_HOST",
    "DEFAULT_PORT",
    "DEFAULT_REQUEST_TIMEOUT",
    "ENV_CONFIG",
    "ENV_HTTP_HOST",
    "ENV_HTTP_PORT",
    "ENV_PLANS_FILE",
    "ENV_PLANS_JSON",
    "ENV_TARIFFS_FILE",
    "ENV_TARIFFS_JSON",
    "MAX_BODY_BYTES",
    "MAX_REQUEST_TIMEOUT",
    "MIN_REQUEST_TIMEOUT",
    "STATUS_BY_ERROR",
    "build_gateway_from_config",
    "charger_config",
    "create_server",
    "main",
    "make_handler",
    "serve",
]


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
