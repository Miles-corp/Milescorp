"""Fournisseur MILES Cloud côté box (client de la passerelle HTTP).

``MilesCloudProvider`` implémente l'interface commune ``AIProvider``
(``chat``, ``is_available``, ``name``) en envoyant les messages à la
passerelle MILES Cloud du serveur (``POST {base_url}/v1/chat``) avec le
jeton de la box.

Règles de sécurité :

- ``base_url`` obligatoirement en **HTTPS** hors boucle locale ; en
  développement/test, ``http://127.0.0.1`` (ou une autre adresse de boucle
  locale littérale) est acceptée ;
- identifiants dans l'URL, paramètres, fragments et redirections HTTP sont
  refusés ;
- le jeton de box provient de l'argument explicite, de l'environnement
  (``MILES_CLOUD_BOX_TOKEN`` / ``MILES_CLOUD_BOX_ID``, via le processus puis
  ``.env``) ou de ``settings`` (``miles_cloud_box_token`` /
  ``miles_cloud_box_id``) ; il n'apparaît jamais dans ``name``, ``repr``, les
  URL, les erreurs ou les journaux ;
- **aucune clé fournisseur** n'est détenue côté box : les clés restent dans
  le coffre de la passerelle ;
- ``availability_probe`` n'effectue aucun appel réseau si la configuration
  est absente et ne transmet jamais le jeton (``GET /health`` sans secret) ;
- toutes les erreurs sont des ``AIProviderError`` à message public fixe :
  ni corps de réponse, ni jeton, ni détail technique (``raise ... from None``) ;
- utilisable tel quel côté box dans ``RoutingProvider(clouds={"miles_cloud":
  MilesCloudProvider(...)})`` ou via ``registry.build_provider("miles_cloud", ...)``.
"""

from __future__ import annotations

import ipaddress
import json
import os
import urllib.error
import urllib.request
from typing import Any, Iterable, Mapping, Optional
from urllib.parse import urlsplit

from app.ai_providers.base import AIProvider, AIProviderError
from app.ai_providers.remote import (
    MILES_USER_AGENT,
    _ouvrir_sans_redirection,
)

#: Bornes de délai réseau (secondes).
TIMEOUT_MIN = 1
TIMEOUT_MAX = 120
TIMEOUT_DEFAUT = 30
PROBE_TIMEOUT_MAX = 5

#: Taille maximale lue sur une réponse de la passerelle (octets).
MAX_RESPONSE_BYTES = 2 * 1024 * 1024

#: Noms de variables / clés de configuration.
ENV_BASE_URL = "MILES_CLOUD_BASE_URL"
ENV_BOX_ID = "MILES_CLOUD_BOX_ID"
ENV_BOX_TOKEN = "MILES_CLOUD_BOX_TOKEN"
ENV_MODEL = "MILES_CLOUD_MODEL"
SETTING_BASE_URL = "miles_cloud_base_url"
SETTING_BOX_ID = "miles_cloud_box_id"
SETTING_BOX_TOKEN = "miles_cloud_box_token"
SETTING_MODEL = "miles_cloud_model"

_HOTES_LOCAUX = ("localhost", "localhost.localdomain")
_SUFFIXES_LOCAUX = (".localhost", ".local", ".internal")


def _adresse_interdite(
    adresse: ipaddress.IPv4Address | ipaddress.IPv6Address,
) -> bool:
    return (
        adresse.is_private
        or adresse.is_loopback
        or adresse.is_link_local
        or adresse.is_multicast
        or adresse.is_unspecified
        or adresse.is_reserved
        or not adresse.is_global
    )


def _est_loopback(hote: str) -> bool:
    nom = str(hote or "").strip().lower().rstrip(".")
    if nom in _HOTES_LOCAUX:
        return True
    try:
        return ipaddress.ip_address(nom).is_loopback
    except ValueError:
        return False


def valider_base_url(base_url: str) -> str:
    """Valider et normaliser l'URL de base de la passerelle MILES Cloud.

    HTTPS est exigé hors boucle locale ; ``http`` n'est toléré que pour une
    adresse de boucle locale littérale (``127.0.0.1``, ``::1``) ou
    ``localhost``. Aucune résolution DNS n'est faite ici (pas de réseau à la
    construction) et aucun secret n'est inclus dans les messages d'erreur.
    """
    url = str(base_url or "").strip()
    if not url:
        raise ValueError("URL de base manquante pour MILES Cloud.")
    if len(url) > 2048 or any(ch.isspace() or not ch.isprintable() for ch in url):
        raise ValueError("URL de base invalide pour MILES Cloud.")
    try:
        split = urlsplit(url)
        port = split.port
    except ValueError:
        raise ValueError("URL de base refusée : URL mal formée.") from None
    scheme = split.scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError("URL de base refusée : schéma HTTP ou HTTPS attendu.")
    if split.username is not None or split.password is not None:
        raise ValueError("URL de base refusée : identifiants interdits dans l'URL.")
    if split.query or split.fragment:
        raise ValueError("URL de base refusée : paramètres ou fragment interdits.")
    hote = (split.hostname or "").strip().lower().rstrip(".")
    if not hote:
        raise ValueError("URL de base refusée : hôte absent.")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("URL de base refusée : port invalide.")
    loopback = _est_loopback(hote)
    if scheme == "http" and not loopback:
        raise ValueError(
            "URL de base refusée : HTTPS obligatoire hors boucle locale."
        )
    if scheme == "https" and not loopback:
        if hote in _HOTES_LOCAUX or any(hote.endswith(s) for s in _SUFFIXES_LOCAUX):
            raise ValueError("URL de base refusée : hôte local interdit.")
        try:
            adresse = ipaddress.ip_address(hote)
        except ValueError:
            adresse = None
        if adresse is not None and _adresse_interdite(adresse):
            raise ValueError(
                "URL de base refusée : adresse privée ou non publique interdite."
            )
    return url.rstrip("/")


def _borner_timeout(timeout: Any) -> int:
    if timeout is None or (isinstance(timeout, str) and not timeout.strip()):
        valeur = TIMEOUT_DEFAUT
    elif isinstance(timeout, bool):
        raise ValueError("Timeout invalide pour MILES Cloud.")
    else:
        try:
            valeur = int(timeout)
        except (TypeError, ValueError):
            raise ValueError("Timeout invalide pour MILES Cloud.") from None
    return max(TIMEOUT_MIN, min(TIMEOUT_MAX, valeur))


def _texte(valeur: Any) -> Optional[str]:
    if valeur is None:
        return None
    if not isinstance(valeur, str):
        return None
    nettoye = valeur.strip()
    return nettoye or None


def _lire_env(nom: str, env: Optional[Mapping[str, str]]) -> Optional[str]:
    if env is not None:
        return _texte(env.get(nom))
    try:
        from app.config.provider_config import variable

        return _texte(variable(nom))
    except Exception:  # noqa: BLE001 — configuration illisible = absente
        return _texte(os.environ.get(nom))


def _lire_settings(settings: Any, cle: str) -> Optional[str]:
    if settings is None:
        return None
    try:
        getter = getattr(settings, "get", None)
        if callable(getter):
            return _texte(getter(cle))
        if isinstance(settings, Mapping):
            return _texte(settings.get(cle))
    except Exception:  # noqa: BLE001 — configuration illisible = absente
        return None
    return None


def _valider_jeton(valeur: Any) -> Optional[str]:
    if valeur is None:
        return None
    if not isinstance(valeur, str):
        raise ValueError("Jeton MILES Cloud invalide.")
    jeton = valeur.strip()
    if not jeton:
        return None
    if any(ch.isspace() or not ch.isprintable() for ch in jeton):
        raise ValueError("Jeton MILES Cloud invalide.")
    return jeton


def _valider_texte_optionnel(
    valeur: Any, nom: str, *, maximum: int = 200
) -> Optional[str]:
    if valeur is None:
        return None
    if not isinstance(valeur, str):
        raise ValueError(f"{nom} invalide pour MILES Cloud.")
    texte = valeur.strip()
    if not texte:
        return None
    if (
        len(texte) > maximum
        or any(not ch.isprintable() or ch in "\r\n" for ch in texte)
    ):
        raise ValueError(f"{nom} invalide pour MILES Cloud.")
    return texte


class MilesCloudProvider(AIProvider):
    """Client box de la passerelle MILES Cloud (aucune clé fournisseur locale)."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        box_id: Optional[str] = None,
        token: Optional[str] = None,
        *,
        model: Optional[str] = None,
        provider: Optional[str] = None,
        requested_plan: Optional[str] = None,
        timeout: int = TIMEOUT_DEFAUT,
        settings: Any = None,
        env: Optional[Mapping[str, str]] = None,
    ) -> None:
        self._timeout = _borner_timeout(timeout)

        brut_url = (
            _texte(base_url)
            or _lire_env(ENV_BASE_URL, env)
            or _lire_settings(settings, SETTING_BASE_URL)
        )
        self._base_url = valider_base_url(brut_url) if brut_url else None

        brut_token = (
            _texte(token)
            or _lire_env(ENV_BOX_TOKEN, env)
            or _lire_settings(settings, SETTING_BOX_TOKEN)
        )
        self._token = _valider_jeton(brut_token)

        brut_box = (
            _texte(box_id)
            or _lire_env(ENV_BOX_ID, env)
            or _lire_settings(settings, SETTING_BOX_ID)
        )
        if brut_box:
            from app.miles_cloud.tenants import validate_box_id

            try:
                self._box_id: Optional[str] = validate_box_id(brut_box)
            except ValueError:
                raise ValueError("Identifiant de box invalide.") from None
        else:
            self._box_id = None

        self._model = _valider_texte_optionnel(
            _texte(model)
            or _lire_env(ENV_MODEL, env)
            or _lire_settings(settings, SETTING_MODEL),
            "Modèle",
        )
        fournisseur = _valider_texte_optionnel(
            provider, "Fournisseur", maximum=64
        )
        self._provider = fournisseur.lower() if fournisseur else None
        self._requested_plan = _valider_texte_optionnel(
            requested_plan, "Plan demandé", maximum=64
        )
        if self._base_url:
            self._name = f"miles_cloud ({self._base_url})"
        else:
            self._name = "miles_cloud (non configuré)"

    @property
    def name(self) -> str:
        return self._name

    def __repr__(self) -> str:
        return (
            f"MilesCloudProvider(base_url={self._base_url!r}, "
            f"box_id={self._box_id!r}, configure={self._configure()})"
        )

    __str__ = __repr__

    def _configure(self) -> bool:
        return bool(self._base_url and self._box_id and self._token)

    # ------------------------------------------------------------- disponibles
    def availability_probe(self) -> dict[str, Any]:
        """Sonde ``GET /health`` sans jeton ; zéro réseau si config absente."""
        if not self._configure():
            return {
                "disponible": False,
                "cause": "configure_absente",
                "endpoint": None,
            }
        chemin = "/health"
        url = f"{self._base_url}{chemin}"
        try:
            req = urllib.request.Request(
                url,
                method="GET",
                headers={
                    "Accept": "application/json",
                    "User-Agent": MILES_USER_AGENT,
                },
            )
            with _ouvrir_sans_redirection(
                req, timeout=min(self._timeout, PROBE_TIMEOUT_MAX)
            ) as resp:
                status = int(getattr(resp, "status", 0) or 0)
                if 300 <= status < 400:
                    return {
                        "disponible": False,
                        "cause": f"http_{status}",
                        "endpoint": None,
                    }
                if status in (401, 403):
                    return {
                        "disponible": False,
                        "cause": "auth_invalide",
                        "endpoint": chemin,
                    }
                if 200 <= status < 300:
                    return {"disponible": True, "cause": "ok", "endpoint": chemin}
                cause = (
                    "endpoint_absent" if status == 404 else f"http_{status}"
                )
                return {"disponible": False, "cause": cause, "endpoint": None}
        except urllib.error.HTTPError as exc:
            code = int(exc.code)
            if code in (401, 403):
                return {
                    "disponible": False,
                    "cause": "auth_invalide",
                    "endpoint": chemin,
                }
            cause = "endpoint_absent" if code == 404 else f"http_{code}"
            return {"disponible": False, "cause": cause, "endpoint": None}
        except TimeoutError:
            return {"disponible": False, "cause": "delai_passe", "endpoint": None}
        except urllib.error.URLError as exc:
            raison = getattr(exc, "reason", None)
            cause = (
                "delai_passe"
                if isinstance(raison, TimeoutError)
                else "reseau_injoignable"
            )
            return {"disponible": False, "cause": cause, "endpoint": None}
        except Exception:  # noqa: BLE001 — sonde inattendue = indisponible
            return {"disponible": False, "cause": "sonde_inconnue", "endpoint": None}

    def is_available(self) -> bool:
        return bool(self.availability_probe()["disponible"])

    # --------------------------------------------------------------- erreurs
    def _erreur_http(self, code: int) -> AIProviderError:
        """Erreur publique fixe : jamais le corps ni le jeton."""
        if 300 <= code < 400:
            return AIProviderError(
                f"Miles Cloud : redirection refusée (HTTP {code})."
            )
        if code == 400:
            return AIProviderError("Miles Cloud : requête invalide (HTTP 400).")
        if code == 401:
            return AIProviderError(
                "Miles Cloud : authentification refusée (HTTP 401)."
            )
        if code == 402:
            return AIProviderError(
                "Miles Cloud : abonnement ou plan requis (HTTP 402)."
            )
        if code == 403:
            return AIProviderError("Miles Cloud : accès refusé (HTTP 403).")
        if code == 404:
            return AIProviderError("Miles Cloud : service introuvable (HTTP 404).")
        if code == 413:
            return AIProviderError(
                "Miles Cloud : requête trop volumineuse (HTTP 413)."
            )
        if code == 429:
            return AIProviderError(
                "Miles Cloud : quota atteint, réessayez plus tard (HTTP 429)."
            )
        if code in (502, 503):
            return AIProviderError(
                f"Miles Cloud : fournisseur cloud indisponible (HTTP {code})."
            )
        if code >= 500:
            return AIProviderError(
                f"Miles Cloud : erreur du service MILES Cloud (HTTP {code})."
            )
        return AIProviderError(f"Miles Cloud : erreur HTTP {code}.")

    def _erreur_reseau(self, exc: Exception) -> AIProviderError:
        raison = getattr(exc, "reason", None)
        if isinstance(exc, TimeoutError) or isinstance(raison, TimeoutError):
            return AIProviderError("Miles Cloud : délai d'attente dépassé.")
        return AIProviderError("Impossible de joindre le service MILES Cloud.")

    def _erreur_inattendue(self, exc: Exception) -> AIProviderError:
        return AIProviderError(
            "Erreur inattendue avec le service MILES Cloud."
        )

    # ------------------------------------------------------------------ chat
    def _construire_messages(
        self, messages: Any, system: Optional[str]
    ) -> list[dict[str, Any]]:
        if not isinstance(messages, (list, tuple)) or not messages:
            raise AIProviderError("Miles Cloud : requête invalide.")
        propre: list[dict[str, Any]] = []
        for message in messages:
            if not isinstance(message, Mapping):
                raise AIProviderError("Miles Cloud : requête invalide.")
            role = message.get("role")
            contenu = message.get("content")
            if not isinstance(role, str) or not isinstance(contenu, str):
                raise AIProviderError("Miles Cloud : requête invalide.")
            propre.append({"role": role, "content": contenu})
        if system is not None:
            if not isinstance(system, str) or not system.strip():
                raise AIProviderError("Miles Cloud : requête invalide.")
            propre.insert(0, {"role": "system", "content": system})
        return propre

    def chat(
        self,
        messages: list[dict[str, str]],
        system: Optional[str] = None,
    ) -> str:
        """Envoyer les messages à la passerelle et retourner le texte reçu."""
        if not self._configure():
            raise AIProviderError("Miles Cloud : configuration incomplète.")
        messages_propres = self._construire_messages(messages, system)
        payload: dict[str, Any] = {
            "box_id": self._box_id,
            "messages": messages_propres,
        }
        if self._model is not None:
            payload["model"] = self._model
        if self._provider is not None:
            payload["provider"] = self._provider
        if self._requested_plan is not None:
            payload["requested_plan"] = self._requested_plan
        try:
            body = json.dumps(
                payload, ensure_ascii=False, allow_nan=False
            ).encode("utf-8")
        except (TypeError, ValueError):
            raise AIProviderError("Miles Cloud : requête invalide.") from None

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": MILES_USER_AGENT,
            "Authorization": f"Bearer {self._token}",
        }
        req = urllib.request.Request(
            f"{self._base_url}/v1/chat",
            data=body,
            headers=headers,
            method="POST",
        )
        try:
            with _ouvrir_sans_redirection(req, timeout=self._timeout) as resp:
                status = int(getattr(resp, "status", 0) or 0)
                if 300 <= status < 400:
                    raise self._erreur_http(status)
                if status >= 400:
                    raise self._erreur_http(status)
                if not 200 <= status < 300:
                    raise AIProviderError(
                        "Miles Cloud : réponse invalide du service."
                    )
                raw = resp.read(MAX_RESPONSE_BYTES + 1)
        except AIProviderError:
            raise
        except urllib.error.HTTPError as exc:
            raise self._erreur_http(int(exc.code)) from None
        except urllib.error.URLError as exc:
            raise self._erreur_reseau(exc) from None
        except TimeoutError as exc:
            raise self._erreur_reseau(exc) from None
        except OSError:
            raise AIProviderError(
                "Impossible de joindre le service MILES Cloud."
            ) from None
        except Exception as exc:  # noqa: BLE001 — message fixe sans détail
            raise self._erreur_inattendue(exc) from None

        if not isinstance(raw, (bytes, bytearray)):
            raise AIProviderError("Miles Cloud : réponse invalide.")
        if len(raw) > MAX_RESPONSE_BYTES:
            raise AIProviderError("Miles Cloud : réponse trop volumineuse.")
        try:
            data = json.loads(bytes(raw).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError):
            raise AIProviderError(
                "Miles Cloud : réponse invalide (non-JSON)."
            ) from None
        if not isinstance(data, dict):
            raise AIProviderError("Miles Cloud : format de réponse inattendu.")
        contenu = data.get("content")
        if not isinstance(contenu, str) or not contenu:
            raise AIProviderError("Miles Cloud : réponse vide ou invalide.")
        return contenu


__all__ = [
    "ENV_BASE_URL",
    "ENV_BOX_ID",
    "ENV_BOX_TOKEN",
    "ENV_MODEL",
    "MAX_RESPONSE_BYTES",
    "MilesCloudProvider",
    "PROBE_TIMEOUT_MAX",
    "TIMEOUT_DEFAUT",
    "TIMEOUT_MAX",
    "TIMEOUT_MIN",
    "valider_base_url",
]
