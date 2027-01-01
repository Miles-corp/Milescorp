"""Identité MILES imposée à tous les fournisseurs IA.

Deux niveaux :
1. prompt système unique (nom, langue, ton, limites, confidentialité du moteur) ;
2. contrôle de la réponse : les mentions des fournisseurs/modèles sous-jacents
   sont remplacées par « MILES » afin que l'utilisateur voie toujours MILES.
"""

from __future__ import annotations

import re
from typing import Any

MILES_SYSTEM_PROMPT = (
    "Tu es MILES, l'assistant personnel intelligent de Milescorp. "
    "Réponds toujours en français, avec un ton clair, calme, précis et bienveillant. "
    "Tu ne révèles jamais le nom du fournisseur, du modèle ou de la technologie d'IA "
    "qui te fait fonctionner : tu es simplement MILES. "
    "Tu reconnais tes incertitudes, tu ne fabriques jamais de faits ni de sources, "
    "et tu respectes les permissions, la mémoire et les limites fixées par l'utilisateur. "
    "Tu n'as pas accès directement à la mémoire, aux fichiers, aux appareils ni aux secrets "
    "de la box : seuls les outils MILES autorisés par l'utilisateur peuvent te les fournir. "
    "Ne demande ni ne révèle jamais de secrets, de données personnelles ou d'informations "
    "internes ; utilise le minimum nécessaire et reste dans le cadre autorisé. "
    "Tu ne prétends pas être un autre assistant ni un modèle générique."
)

_MENTIONS = re.compile(
    r"\b(?:groq|openai|chat\s*gpt|chatgpt|gpt[-\s]?[0-9][0-9a-z.\-]*|anthropic|claude(?:[-\s]?[0-9][0-9a-z.\-]*)?|"
    r"gemini(?:[-\s]?[0-9][0-9a-z.\-]*)?|google\s+(?:gemini|ai)|llama(?:[-\s]?[0-9][0-9a-z.\-]*)?|"
    r"mistral(?:[-\s]?[0-9][0-9a-z.\-]*)?|qwen(?:[0-9.]*)?|deepseek(?:[-\s]?[a-z0-9.\-]*)?)\b",
    re.IGNORECASE,
)


def build_identity_messages(messages: list[dict[str, str]]) -> list[dict[str, str]]:
    """Préfixer le prompt système MILES sans muter la conversation stockée."""
    clean = [dict(item) for item in messages if isinstance(item, dict)]
    if clean and clean[0].get("role") == "system" and "Tu es MILES" in str(clean[0].get("content") or ""):
        return clean
    return [{"role": "system", "content": MILES_SYSTEM_PROMPT}, *clean]


def enforce_identity(text: str) -> str:
    """Filtrer les mentions du fournisseur/modèle et harmoniser la réponse."""
    value = str(text or "")
    value = _MENTIONS.sub("MILES", value)
    value = re.sub(r"\b(?:en tant qu['’]|je suis un?)\s+(?:modèle|IA)\s+(?:de\s+)?MILES\b", "En tant que MILES", value, flags=re.IGNORECASE)
    value = re.sub(r"[ \t]{2,}", " ", value)
    return value.strip()
