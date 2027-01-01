"""Fournisseur IA local (serveur de modèle local, ex. Ollama, llama.cpp)."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from app.ai_providers.base import AIProvider, AIProviderError

#: Valeur d'exemple de `.env` qui ne correspond à aucun modèle réel.
_PLACEHOLDERS = {"", "miles-local", "local", "default"}


def discover_models(base_url: str, timeout: float = 3.0) -> list[str]:
    """Lister les modèles disponibles sur le serveur local (Ollama /api/tags)."""
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/api/tags",
        method="GET",
        headers={"Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    models = data.get("models") if isinstance(data, dict) else None
    names: list[str] = []
    if isinstance(models, list):
        for item in models:
            if isinstance(item, dict):
                name = str(item.get("name") or item.get("model") or "").strip()
                if name:
                    names.append(name)
    return names


def pick_preferred_model(names: list[str], preferred: str = "qwen2.5:3b") -> str:
    """Choisir le modèle local à utiliser parmi ceux annoncés par le serveur."""
    clean = [name for name in names if name]
    if not clean:
        return ""
    if preferred in clean:
        return preferred
    base = preferred.split(":", 1)[0]
    for predicate in (
        lambda n: n.startswith(preferred),
        lambda n: n.split(":", 1)[0] == base,
        lambda n: "qwen2.5" in n.lower(),
    ):
        for name in clean:
            if predicate(name):
                return name
    for name in clean:
        low = name.lower()
        if "embed" not in low and "nomic" not in low:
            return name
    return clean[0]


class LocalProvider(AIProvider):
    """Fournisseur IA appelant un serveur de modèle local compatible.

    Si le modèle configuré est vide ou reste le placeholder ``miles-local``,
    le fournisseur interroge le serveur local (``/api/tags``) pour découvrir
    le modèle réellement installé, puis l'utilise via le réseau local.
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        api_key: str | None = None,
        timeout: int = 60,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._api_key = api_key
        self._timeout = timeout
        self._name = f"local ({self._base_url})"

    @property
    def name(self) -> str:
        return self._name

    @property
    def model(self) -> str:
        return self._model

    def _resolve_model(self, *, force: bool = False) -> str:
        """Découvrir le modèle local s'il n'est pas (ou plus) configuré."""
        current = (self._model or "").strip()
        if not force and current.lower() not in _PLACEHOLDERS:
            return current
        try:
            names = discover_models(self._base_url, timeout=min(self._timeout, 5))
        except Exception as exc:  # noqa: BLE001
            raise AIProviderError(
                f"Impossible de découvrir le modèle local sur {self._base_url}: {exc}"
            ) from exc
        chosen = pick_preferred_model(names)
        if not chosen:
            raise AIProviderError(
                f"Aucun modèle installé sur le serveur local ({self._base_url})."
            )
        self._model = chosen
        return chosen

    def is_available(self) -> bool:
        """Vérifier rapidement si le serveur local répond."""
        try:
            req = urllib.request.Request(
                f"{self._base_url}/api/tags",
                method="GET",
                headers={"Accept": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=min(self._timeout, 5)) as resp:
                return resp.status < 400
        except Exception:  # noqa: BLE001
            return False

    def _post_chat(self, messages: list[dict[str, str]], model: str) -> str:
        """Un appel HTTP /v1/chat/completions vers le serveur local."""
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
        }

        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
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
            with urllib.request.urlopen(req, timeout=self._timeout) as resp:
                if resp.status >= 400:
                    body_text = resp.read().decode("utf-8", errors="replace")
                    raise AIProviderError(
                        f"Erreur HTTP {resp.status} du fournisseur local: {body_text[:200]}"
                    )
                return resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            body_text = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
            raise AIProviderError(
                f"Erreur HTTP {exc.code} du fournisseur local: {body_text[:200]}"
            ) from exc
        except urllib.error.URLError as exc:
            raise AIProviderError(
                f"Impossible de joindre le fournisseur local ({self._base_url}): {exc}"
            ) from exc
        except AIProviderError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise AIProviderError(
                f"Erreur inattendue avec le fournisseur local: {exc}"
            ) from exc

    def chat(self, messages: list[dict[str, str]]) -> str:
        """Envoyer les messages au serveur local et retourner la réponse."""
        model = self._resolve_model()
        try:
            raw = self._post_chat(messages, model)
        except AIProviderError as exc:
            # Modèle configuré absent du serveur : redécouvrir et réessayer.
            if "Erreur HTTP 404" not in str(exc):
                raise
            try:
                discovered = self._resolve_model(force=True)
            except AIProviderError:
                raise exc from None
            if not discovered or discovered == model:
                raise
            raw = self._post_chat(messages, discovered)
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AIProviderError(
                f"Réponse invalide (non-JSON) du fournisseur local: {raw[:200]}"
            ) from exc

        # Extraction du contenu (format OpenAI-like)
        try:
            choices = data.get("choices", [])
            if not choices:
                raise AIProviderError("Aucun choix retourné par le fournisseur local.")
            message = choices[0].get("message", {})
            content = message.get("content", "")
            if not content:
                raise AIProviderError("Réponse vide du fournisseur local.")
            return str(content)
        except (AttributeError, IndexError, TypeError) as exc:
            raise AIProviderError(
                f"Format de réponse inattendu du fournisseur local: {exc}"
            ) from exc
