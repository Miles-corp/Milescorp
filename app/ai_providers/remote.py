"""Fournisseur IA distant via API HTTP."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from app.ai_providers.base import AIProvider, AIProviderError

#: User-Agent explicite : le User-Agent Python par defaut est bloque par
#: Cloudflare (HTTP 403 / 1010) sur certains fournisseurs, dont Groq.
MILES_USER_AGENT = "MILES/1.0"

#: Référence d'origine de ``urlopen`` : si un test la remplace, on respecte
#: le remplacement ; sinon on passe par l'ouvreur sans suivi de redirection.
_URLOPEN_ORIGINAL = urllib.request.urlopen


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    """Refuser toute redirection 3xx (protection SSRF / fuite d'en-tête)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


_OPENER_SANS_REDIRECTION = urllib.request.build_opener(_SansRedirection)


def _ouvrir_sans_redirection(req: urllib.request.Request, timeout: float):
    if urllib.request.urlopen is not _URLOPEN_ORIGINAL:
        return urllib.request.urlopen(req, timeout=timeout)
    return _OPENER_SANS_REDIRECTION.open(req, timeout=timeout)


class RemoteProvider(AIProvider):
    """Fournisseur IA appelant un service distant compatible (OpenAI-like ou autre)."""

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: int = 30,
        health_path: str | None = None,
    ) -> None:
        brut = base_url.rstrip("/")
        # Contrat OpenAI-compatible (Groq, OpenAI...) : l'endpoint de santé
        # standard est GET <base>/models ; /health y est généralement absent
        # (diagnostic 2026-10-26 : is_available() -> False alors que le chat
        # fonctionne). La détection est faite AVANT normalisation "/v1".
        self._openai_compat = brut.endswith("/v1") or "/openai" in brut
        # Éviter le doublon "/v1/" si l'URL de base se termine déjà par "/v1"
        # (cas fréquent avec Groq : https://api.groq.com/openai/v1).
        self._base_url = brut[:-3] if brut.endswith("/v1") else brut
        self._model = model
        self._api_key = api_key
        self._timeout = timeout
        self._health_path = health_path
        self._name = f"remote ({self._base_url})"

    @property
    def name(self) -> str:
        return self._name

    def _health_candidates(self) -> list[str]:
        """Chemins de sonde ordonnés (jamais de secret dans ces URL)."""
        if self._health_path:
            return ["/" + str(self._health_path).lstrip("/")]
        # Contrat OpenAI : la sonde vit sous /v1/models (self._base_url a deja
        # retire le suffixe /v1 pour la construction de /v1/chat/completions).
        principal = "/v1/models" if self._openai_compat else "/health"
        secondaire = "/health" if self._openai_compat else "/models"
        return [principal, secondaire]

    def _probe_headers(self) -> dict[str, str]:
        return {
            "Accept": "application/json",
            "User-Agent": MILES_USER_AGENT,
        }

    def availability_probe(self) -> dict[str, Any]:
        """Sonde de disponibilité détaillée, SANS aucun secret dans la sortie.

        Distingue les causes : ``configure_absente``, ``ok``,
        ``auth_invalide`` (401/403), ``endpoint_absent`` (404 sur tous les
        candidats), ``delai_passe``, ``reseau_injoignable``, ``http_<code>``.
        Zéro appel réseau si la configuration est vide.
        """
        if not self._base_url or not self._model:
            return {"disponible": False, "cause": "configure_absente", "endpoint": None}
        causes: list[str] = []
        for chemin in self._health_candidates():
            url = f"{self._base_url}{chemin}"
            try:
                req = urllib.request.Request(
                    url,
                    method="GET",
                    headers=self._probe_headers(),
                )
                with _ouvrir_sans_redirection(req, timeout=min(self._timeout, 5)) as resp:
                    if 300 <= resp.status < 400:
                        causes.append(f"http_{resp.status}")
                        continue
                    if resp.status < 400:
                        return {"disponible": True, "cause": "ok", "endpoint": chemin}
                    if resp.status in (401, 403):
                        return {"disponible": False, "cause": "auth_invalide", "endpoint": chemin}
                    causes.append(f"http_{resp.status}")
            except urllib.error.HTTPError as exc:
                if exc.code in (401, 403):
                    return {"disponible": False, "cause": "auth_invalide", "endpoint": chemin}
                causes.append(f"http_{exc.code}")
            except TimeoutError:
                causes.append("delai_passe")
            except urllib.error.URLError as exc:
                raison = getattr(exc, "reason", None)
                causes.append("delai_passe" if isinstance(raison, TimeoutError) else "reseau_injoignable")
            except Exception:  # noqa: BLE001 — toute sonde inattendue = indisponible
                causes.append("sonde_inconnue")
        if not causes:
            return {"disponible": False, "cause": "endpoint_absent", "endpoint": None}
        derniere = causes[-1]
        cause = "endpoint_absent" if derniere == "http_404" else derniere
        return {"disponible": False, "cause": cause, "endpoint": None}

    def is_available(self) -> bool:
        """Vérifier la disponibilité (voir availability_probe pour la cause)."""
        return bool(self.availability_probe()["disponible"])

    # --- Erreurs (surchargeables par les fournisseurs génériques) ---
    def _erreur_http(self, code: int, body_text: str) -> AIProviderError:
        return AIProviderError(
            f"Erreur HTTP {code} du fournisseur distant: {body_text[:200]}"
        )

    def _erreur_reseau(self, exc: Exception) -> AIProviderError:
        return AIProviderError(
            f"Impossible de joindre le fournisseur distant ({self._base_url}): {exc}"
        )

    def _erreur_inattendue(self, exc: Exception) -> AIProviderError:
        return AIProviderError(
            f"Erreur inattendue avec le fournisseur distant: {exc}"
        )

    # --- Erreurs de parsing (surchargées pour ne jamais exposer le corps) ---
    def _erreur_reponse_non_json(self, raw: str, exc: Exception) -> AIProviderError:
        return AIProviderError(
            f"Réponse invalide (non-JSON) du fournisseur distant: {raw[:200]}"
        )

    def _erreur_format_reponse(self, exc: Exception) -> AIProviderError:
        return AIProviderError(
            f"Format de réponse inattendu du fournisseur distant: {exc}"
        )

    def _erreur_sans_choix(self) -> AIProviderError:
        return AIProviderError("Aucun choix retourné par le fournisseur distant.")

    def _erreur_contenu_vide(self) -> AIProviderError:
        return AIProviderError("Réponse vide du fournisseur distant.")

    def chat(self, messages: list[dict[str, str]]) -> str:
        """Envoyer les messages au fournisseur distant et retourner la réponse."""
        payload: dict[str, Any] = {
            "model": self._model,
            "messages": messages,
            "temperature": 0.7,
            "stream": False,
        }

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": MILES_USER_AGENT,
        }
        if self._api_key:
            headers["Authorization"] = f"Bearer {self._api_key}"

        body = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self._base_url}/v1/chat/completions",
            data=body,
            headers=headers,
            method="POST",
        )

        try:
            with _ouvrir_sans_redirection(req, timeout=self._timeout) as resp:
                if 300 <= resp.status < 400:
                    raise self._erreur_http(resp.status, "")
                if resp.status >= 400:
                    body_text = resp.read().decode("utf-8", errors="replace")
                    raise self._erreur_http(resp.status, body_text)
                raw = resp.read().decode("utf-8")
        except AIProviderError:
            raise
        except urllib.error.HTTPError as exc:
            body_text = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            raise self._erreur_http(exc.code, body_text) from exc
        except urllib.error.URLError as exc:
            raise self._erreur_reseau(exc) from exc
        except TimeoutError as exc:
            raise self._erreur_reseau(exc) from exc
        except Exception as exc:  # noqa: BLE001
            raise self._erreur_inattendue(exc) from exc

        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise self._erreur_reponse_non_json(raw, exc) from exc

        # Extraction robuste du contenu de réponse (format OpenAI-like)
        try:
            choices = data.get("choices", [])
            if not choices:
                raise self._erreur_sans_choix()
            message = choices[0].get("message", {})
            content = message.get("content", "")
            if not content:
                raise self._erreur_contenu_vide()
            return str(content)
        except AIProviderError:
            raise
        except (AttributeError, IndexError, TypeError) as exc:
            raise self._erreur_format_reponse(exc) from exc
