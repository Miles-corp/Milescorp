"""Mémoire automatique minimale de MILES (locale, déterministe, sans réseau).

Ce module ajoute une couche *proposée* au-dessus de la mémoire persistante :
- ``resume_session`` produit un résumé extractif borné de la session ;
- ``extraire_candidats`` détecte prudemment des faits/préférences durables
  énoncés par l'utilisateur, avec un score de confiance ;
- les candidats sont enregistrés uniquement comme **hypothèses** en attente
  de confirmation humaine (jamais comme faits), avec un TTL de 30 jours ;
- toute chaîne contenant un secret détectable est écartée avant stockage ;
- déduplication par texte normalisé et similarité simple (Jaccard >= 0.8),
  plafond de 5 candidats par session.

Aucune dépendance réseau, aucun aléa : le résumé et l'extraction sont
déterministes pour une même entrée. Le TTL et ``expires_at`` des candidats
sont en revanche horodatés via ``datetime.now`` (UTC, horloge injectable via
``maintenant`` pour les tests). Les candidats portent une catégorie préfixée
``auto:`` (source auto) et restent au type ``hypothese`` tant qu'un humain ne
les a pas promus en ``fait`` via ``confirmer_candidat_auto``.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

from app.memory.persistent import PersistentMemory, PersistentMemoryError
from app.utilities.redaction import contains_secret, sanitize_text

#: Nombre maximal de candidats retenus par session.
MAX_CANDIDATS_SESSION = 5
#: Longueur maximale du contenu d'un candidat.
MAX_CANDIDAT_CHARS = 200
#: Longueur maximale par défaut du résumé de session.
MAX_RESUME_CHARS = 600
#: Longueur maximale d'un élément (sujet, décision, action) du résumé.
MAX_ELEMENT_RESUME = 120
#: Nombre maximal de messages analysés pour le résumé (les plus récents).
FENETRE_RESUME_MESSAGES = 30
#: Nombre maximal de messages analysés pour l'extraction de candidats.
FENETRE_CANDIDATS_MESSAGES = 50
#: Durée de vie par défaut d'un candidat non confirmé (jours).
TTL_DEFAUT_JOURS = 30
#: Seuil de similarité (Jaccard sur mots normalisés) pour la déduplication.
SEUIL_SIMILARITE = 0.8

#: Préfixe de catégorie identifiant un souvenir issu de la mémoire automatique.
PREFIXE_CATEGORIE_AUTO = "auto:"
#: Source et statut exposés pour les candidats automatiques.
SOURCE_AUTO = "auto"
STATUT_EN_ATTENTE = "pending"

#: Marqueur générique remplaçant une phrase du résumé contenant un secret.
MARQUEUR_SECRET_MASQUE = "[phrase contenant un secret masquée]"

_MOTS_SECRETS_NORMALISES = (
    "mot de passe",
    "mots de passe",
    "cle api",
    "cle d api",
    "cle privee",
    "code pin",
    "password",
    "passwd",
    "pwd",
    "api key",
    "apikey",
    "token",
    "jeton",
    "secret",
    "credential",
    "private key",
    "access key",
    "bearer",
)

# Marqueurs collés ou suffixés (« password123 », « monmotdepasse »,
# « motdepasse123 ») qui échappent à la détection par mots entiers.
_RE_SECRET_ACCROCHE = re.compile(
    r"(?:password|passwd|pwd|motdepasse|token|secret|apikey)[a-z0-9]*"
)

# --- Expressions régulières d'extraction (français, prudentes) ---

_RE_EXPLICITE = re.compile(
    r"\b(?:souviens[- ]toi|rappelle[- ]toi|retiens|m[ée]morise|n'oublie pas)"
    r"\s+(?:que\s+|qu['’]\s*)(.+)$",
    re.IGNORECASE,
)
_RE_IDENTITE = re.compile(r"\bje m'appelle\s+([^,.;!?]{1,80})", re.IGNORECASE)
_RE_NOM = re.compile(r"\bmon nom est\s+([^,.;!?]{1,80})", re.IGNORECASE)
_RE_PREFERENCE = re.compile(
    r"\b(?:je\s+pr[ée]f[èe]re|j'aime\s+mieux)\s+(.{3,200})",
    re.IGNORECASE,
)
_RE_PROJET = re.compile(
    r"\bmon\s+projet(?:\s+([^,.;!?]{1,40}?))?\s+est\s+(.{3,200})",
    re.IGNORECASE,
)
_RE_CONNECTEUR_NOM = re.compile(
    r"\s+(?:et|mais|ou|car|parce|qui|que|dont|je|tu|il|elle|on|nous|vous|ils|elles)\s+"
    r"|\s+j['’]",
    re.IGNORECASE,
)
_RE_PREFERENCE_QUE = re.compile(r"^(?:que|qu['’])\s*", re.IGNORECASE)

# --- Expressions régulières du résumé (appliquées au texte normalisé) ---

_RE_DECISION = re.compile(
    r"\b(?:decide|decidee?|decidons|choisi|choisie?|choisissons|retenu|retenue?|"
    r"retenons|valide|validee?|acte|actee?|decision|on va|je vais|on part sur|"
    r"tranche|tranchee?)\b"
)
_RE_ACTION = re.compile(
    r"\b(?:il faut|a faire|prochaine etape|todo|action|actions|je dois|on doit|"
    r"doit etre|a implementer|a corriger|a tester|a ajouter|a verifier|a creer|"
    r"a supprimer|reste a faire|prochaine action|etape suivante)\b"
    r"|^(?:ajoute|corrige|teste|cree|supprime|verifie|lance|ecris|modifie|installe|"
    r"mets a jour|fais)\b"
)


# ---------------------------------------------------------------------------
# Utilitaires internes
# ---------------------------------------------------------------------------

def _normaliser(texte: object) -> str:
    """Forme canonique : minuscules, sans accents, sans ponctuation."""
    brut = unicodedata.normalize("NFKD", str(texte or "").lower())
    sans_accents = "".join(c for c in brut if not unicodedata.combining(c))
    sans_punct = re.sub(r"[^a-z0-9]+", " ", sans_accents)
    return " ".join(sans_punct.split())


#: Alias public de la normalisation canonique (déduplication, tests).
normaliser_texte = _normaliser


def _tronquer(texte: str, max_chars: int) -> str:
    """Tronquer un texte en garantissant ``len(resultat) <= max_chars``."""
    if max_chars <= 0:
        return ""
    if len(texte) <= max_chars:
        return texte
    if max_chars == 1:
        return "…"
    return texte[: max_chars - 1].rstrip() + "…"


def _contient_secret(texte: str) -> bool:
    """Indiquer si un texte contient un secret (motifs redaction + mots FR)."""
    if contains_secret(texte):
        return True
    if sanitize_text(texte) != str(texte):
        return True
    normalise = _normaliser(texte)
    if any(
        f" {motif} " in f" {normalise} "
        for motif in _MOTS_SECRETS_NORMALISES
    ):
        return True
    return bool(_RE_SECRET_ACCROCHE.search(normalise))


#: Alias public lisible (réutilise les motifs de ``app.utilities.redaction``).
contient_secret = _contient_secret


def _masquer_phrases(texte: object) -> list[str]:
    """Découper en phrases et masquer chaque phrase contenant un secret.

    Une phrase dangereuse est remplacée en bloc par
    :data:`MARQUEUR_SECRET_MASQUE` (motifs français et motifs ``redaction``) ;
    les phrases sûres sont conservées (avec ``sanitize_text`` par précaution).
    """
    resultat: list[str] = []
    for phrase in _phrases(str(texte or "")):
        if _contient_secret(phrase):
            resultat.append(MARQUEUR_SECRET_MASQUE)
        else:
            resultat.append(sanitize_text(phrase))
    return resultat


def masquer_secrets_fr(texte: object) -> str:
    """Masquer les phrases contenant un secret (mots-clés FR et motifs)."""
    return " ".join(_masquer_phrases(texte))


def similarite_texte(a: object, b: object) -> float:
    """Similarité simple et déterministe (Jaccard sur les mots normalisés)."""
    mots_a = set(_normaliser(a).split())
    mots_b = set(_normaliser(b).split())
    if not mots_a and not mots_b:
        return 1.0
    if not mots_a or not mots_b:
        return 0.0
    return len(mots_a & mots_b) / len(mots_a | mots_b)


def _est_doublon(texte: str, autres: Iterable[str]) -> bool:
    """Vrai si ``texte`` égale ou ressemble fortement à un texte de ``autres``."""
    cle = _normaliser(texte)
    if not cle:
        return True
    for autre in autres:
        if _normaliser(autre) == cle:
            return True
        if similarite_texte(autre, texte) >= SEUIL_SIMILARITE:
            return True
    return False


def _iter_messages(messages: Iterable[Any] | None) -> list[tuple[str, str]]:
    """Normaliser des messages (dicts ou objets) en couples (rôle, contenu)."""
    resultat: list[tuple[str, str]] = []
    if not messages:
        return resultat
    for message in messages:
        if isinstance(message, dict):
            role = str(message.get("role", "") or "").strip().lower()
            contenu = str(message.get("content", "") or "")
        else:
            role = str(getattr(message, "role", "") or "").strip().lower()
            contenu = str(getattr(message, "content", "") or "")
        resultat.append((role, contenu))
    return resultat


def _phrases(texte: str) -> list[str]:
    """Découper un message en phrases (déterministe, borné)."""
    remplace = str(texte or "").replace("’", "'").replace("‘", "'")
    morceaux = re.split(r"(?<=[.!?;])\s+|\n+", remplace)
    return [m.strip() for m in morceaux if m.strip()]


def _phrase_candidat(texte: str) -> str:
    """Mettre en forme le contenu d'un candidat, borné en taille."""
    nettoye = " ".join(str(texte or "").split()).strip(" ,;:-–—\t")
    if not nettoye:
        return ""
    if nettoye[0].islower():
        nettoye = nettoye[0].upper() + nettoye[1:]
    if nettoye[-1] not in ".!?…":
        nettoye += "."
    return _tronquer(nettoye, MAX_CANDIDAT_CHARS)


def _nettoyer_nom(brut: str) -> str:
    """Valider et nettoyer un nom propre extrait (borné, sans chiffre)."""
    texte = " ".join(str(brut or "").split()).strip(" ,;:-")
    if not texte:
        return ""
    texte = _RE_CONNECTEUR_NOM.split(texte, maxsplit=1)[0].strip(" ,;:-'")
    if not (2 <= len(texte) <= 60):
        return ""
    if any(c.isdigit() for c in texte):
        return ""
    if not re.fullmatch(r"[A-Za-zÀ-ÖØ-öø-ÿ'’\- ]+", texte):
        return ""
    mots = texte.split()
    if len(mots) > 4:
        return ""
    if texte == texte.lower():
        texte = " ".join(m[:1].upper() + m[1:] for m in mots)
    return texte


def _extraire_de_phrase(phrase: str) -> list[tuple[str, str, float, str]]:
    """Appliquer les heuristiques à une phrase ; retourner des candidats bruts.

    Chaque élément est ``(règle, catégorie, confiance, contenu)``.
    """
    if str(phrase or "").strip().endswith("?"):
        # Une question n'est pas une affirmation durable.
        return []
    trouves: list[tuple[str, str, float, str]] = []

    # 1. Demande explicite de mémorisation (« souviens-toi que ... »).
    correspondance = _RE_EXPLICITE.search(phrase)
    if correspondance:
        contenu = _phrase_candidat(correspondance.group(1))
        if len(contenu) >= 4 and not _contient_secret(contenu):
            trouves.append(("explicite", "auto:explicite", 0.95, contenu))

    # 2. Identité (« je m'appelle X », « mon nom est X »).
    for motif in (_RE_IDENTITE, _RE_NOM):
        correspondance = motif.search(phrase)
        if not correspondance:
            continue
        nom = _nettoyer_nom(correspondance.group(1))
        if nom:
            contenu = _phrase_candidat(f"Je m'appelle {nom}")
            if not _contient_secret(contenu):
                trouves.append(("identite", "auto:identite", 0.90, contenu))
            break

    # 3. Préférence durable (« je préfère ... »).
    correspondance = _RE_PREFERENCE.search(phrase)
    if correspondance:
        reste = correspondance.group(1).strip()
        if not _RE_PREFERENCE_QUE.match(reste):
            contenu = _phrase_candidat(f"Je préfère {reste}")
            if len(contenu) >= 4 and not _contient_secret(contenu):
                trouves.append(("preference", "auto:preference", 0.80, contenu))

    # 4. Projet (« mon projet ... est ... »).
    correspondance = _RE_PROJET.search(phrase)
    if correspondance:
        nom_projet = " ".join(str(correspondance.group(1) or "").split()).strip()
        reste = correspondance.group(2).strip()
        if nom_projet and (len(nom_projet) > 40 or any(c.isdigit() for c in nom_projet)):
            nom_projet = ""
        if reste and not _contient_secret(reste):
            if nom_projet:
                contenu = _phrase_candidat(f"Mon projet {nom_projet} est {reste}")
            else:
                contenu = _phrase_candidat(f"Mon projet est {reste}")
            if len(contenu) >= 4 and not _contient_secret(contenu):
                trouves.append(("projet", "auto:projet", 0.85, contenu))

    return trouves


# ---------------------------------------------------------------------------
# 1. Résumé extractif de session
# ---------------------------------------------------------------------------

def _ajouter_unique(liste: list[tuple[str, str]], texte: str, max_items: int) -> None:
    """Ajouter un élément unique (normalisé), en gardant les plus récents."""
    cle = _normaliser(texte)
    if not cle:
        return
    for index, (cle_existante, _) in enumerate(liste):
        if cle_existante == cle:
            del liste[index]
            break
    liste.append((cle, texte))
    if len(liste) > max_items:
        del liste[: len(liste) - max_items]


def resume_session(
    messages: Iterable[Any] | None,
    max_chars: int = MAX_RESUME_CHARS,
) -> str:
    """Résumé extractif compact et déterministe d'une session.

    Le résumé présente les derniers sujets de l'utilisateur, puis les
    décisions et les actions repérées par marqueurs simples. Aucun appel
    réseau, aucune horloge : deux appels sur les mêmes messages donnent
    exactement le même texte. La taille finale est bornée par ``max_chars``
    et chaque phrase contenant un secret (mots-clés FR ou motifs
    ``redaction``) est remplacée par :data:`MARQUEUR_SECRET_MASQUE`.
    """
    if max_chars <= 0:
        return ""

    paires = _iter_messages(messages)
    recents = [
        (role, contenu)
        for role, contenu in paires
        if role in ("user", "assistant") and contenu.strip()
    ][-FENETRE_RESUME_MESSAGES:]
    if not recents:
        return ""

    sujets: list[tuple[str, str]] = []
    decisions: list[tuple[str, str]] = []
    actions: list[tuple[str, str]] = []

    for role, contenu in recents:
        phrases_masquees = _masquer_phrases(contenu)
        if role == "user":
            sujet = " ".join(" ".join(phrases_masquees).split())
            if sujet:
                _ajouter_unique(sujets, _tronquer(sujet, MAX_ELEMENT_RESUME), 3)
        for phrase in phrases_masquees[:20]:
            phrase_nettoyee = " ".join(phrase.split())
            if not phrase_nettoyee:
                continue
            if phrase_nettoyee == MARQUEUR_SECRET_MASQUE:
                continue
            normalisee = _normaliser(phrase_nettoyee)
            if _RE_DECISION.search(normalisee):
                _ajouter_unique(
                    decisions,
                    _tronquer(phrase_nettoyee, MAX_ELEMENT_RESUME),
                    2,
                )
            elif _RE_ACTION.search(normalisee):
                _ajouter_unique(
                    actions,
                    _tronquer(phrase_nettoyee, MAX_ELEMENT_RESUME),
                    2,
                )

    if not sujets:
        # Session sans message utilisateur : reprendre le dernier message
        # assistant comme sujet de repli.
        for role, contenu in reversed(recents):
            if role == "assistant":
                sujet = " ".join(masquer_secrets_fr(contenu).split())
                if sujet:
                    _ajouter_unique(sujets, _tronquer(sujet, MAX_ELEMENT_RESUME), 1)
                    break

    sections: list[str] = []
    if sujets:
        sections.append("Sujets récents :")
        sections.extend(f"- {texte}" for _, texte in sujets)
    if decisions:
        sections.append("Décisions :")
        sections.extend(f"- {texte}" for _, texte in decisions)
    if actions:
        sections.append("Actions :")
        sections.extend(f"- {texte}" for _, texte in actions)

    if not sections:
        return _tronquer("Aucun élément marquant.", max_chars)

    resume = "\n".join(sections)
    return _tronquer(resume, max_chars)


# ---------------------------------------------------------------------------
# 2. Extraction de candidats durables
# ---------------------------------------------------------------------------

def extraire_candidats(
    messages: Iterable[Any] | None,
    max_candidats: int = MAX_CANDIDATS_SESSION,
) -> list[dict[str, Any]]:
    """Détecter prudemment des faits/préférences durables dans une session.

    Seuls les messages de rôle ``user`` sont analysés. Les heuristiques
    couvrent : demande explicite (« souviens-toi que ... »), identité
    (« je m'appelle X »), préférence (« je préfère ... ») et projet
    (« mon projet ... est ... »). Les phrases contenant un secret sont
    écartées. Les doublons (après normalisation) sont fusionnés en gardant
    la confiance la plus élevée, puis la liste est plafonnée à
    ``max_candidats`` (les meilleures confiances d'abord).

    Retourne une liste de dictionnaires : ``content``, ``category``,
    ``confidence``, ``rule``, ``kind`` (``hypothese``), ``source`` (``auto``),
    ``status`` (``pending``).
    """
    if max_candidats <= 0:
        return []

    messages_utilisateur = [
        contenu
        for role, contenu in _iter_messages(messages)
        if role == "user" and contenu.strip()
    ][-FENETRE_CANDIDATS_MESSAGES:]

    uniques: list[dict[str, Any]] = []
    ordre = 0
    for contenu in messages_utilisateur:
        for phrase in _phrases(contenu):
            if _contient_secret(phrase):
                continue
            for regle, categorie, confiance, texte in _extraire_de_phrase(phrase):
                if _contient_secret(texte):
                    continue
                if not _normaliser(texte):
                    continue
                existant_index = None
                for index, existant in enumerate(uniques):
                    if _normaliser(existant["content"]) == _normaliser(texte) or (
                        similarite_texte(existant["content"], texte)
                        >= SEUIL_SIMILARITE
                    ):
                        existant_index = index
                        break
                if existant_index is not None:
                    existant = uniques[existant_index]
                    if confiance > existant["confidence"]:
                        existant["content"] = texte
                        existant["category"] = categorie
                        existant["confidence"] = round(confiance, 2)
                        existant["rule"] = regle
                    continue
                uniques.append(
                    {
                        "content": texte,
                        "category": categorie,
                        "confidence": round(confiance, 2),
                        "rule": regle,
                        "kind": "hypothese",
                        "source": SOURCE_AUTO,
                        "status": STATUT_EN_ATTENTE,
                        "_ordre": ordre,
                    }
                )
                ordre += 1

    candidats = sorted(
        uniques,
        key=lambda c: (-float(c["confidence"]), int(c["_ordre"])),
    )[:max_candidats]
    for candidat in candidats:
        candidat.pop("_ordre", None)
    return candidats


# ---------------------------------------------------------------------------
# 3. Stockage et confirmation (API mémoire existante)
# ---------------------------------------------------------------------------

def _parse_iso(texte: object) -> datetime:
    """Analyser une date ISO en datetime UTC (naïf considéré comme UTC)."""
    valeur = str(texte or "").strip()
    if valeur.endswith("Z"):
        valeur = valeur[:-1] + "+00:00"
    dt = datetime.fromisoformat(valeur)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _maintenant(maintenant: Any = None) -> datetime:
    """Résoudre l'instant de référence (horloge injectable pour les tests)."""
    if maintenant is None:
        return datetime.now(timezone.utc)
    if isinstance(maintenant, datetime):
        dt = maintenant
    else:
        dt = _parse_iso(maintenant)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _est_expire(created_at: object, ttl_jours: float, maintenant: datetime) -> bool:
    """Indiquer si un candidat créé à ``created_at`` a dépassé le TTL."""
    if ttl_jours is None or float(ttl_jours) <= 0:
        return False
    try:
        cree = _parse_iso(created_at)
    except (ValueError, TypeError):
        # Date illisible : prudence, on ne supprime pas.
        return False
    return maintenant > cree + timedelta(days=float(ttl_jours))


def purger_candidats_expires(
    memory: PersistentMemory | None,
    owner_user_id: str | None = None,
    ttl_jours: float = TTL_DEFAUT_JOURS,
    maintenant: Any = None,
) -> int:
    """Supprimer les hypothèses automatiques expirées (jamais les faits).

    Comportement d'administration : ``owner_user_id=None`` (défaut) purge
    les candidats expirés de tous les propriétaires (vue globale). Une
    chaîne cible ce propriétaire ainsi que les candidats partagés (``''``).
    """
    if memory is None or not getattr(memory, "is_available", False):
        return 0
    instant = _maintenant(maintenant)
    try:
        souvenirs = memory.list_memories(owner_user_id=owner_user_id)
    except (PersistentMemoryError, Exception):  # noqa: BLE001 — dégradation sûre
        return 0
    supprimes = 0
    for souvenir in souvenirs:
        if not isinstance(souvenir, dict) or not _categorie_auto(souvenir):
            continue
        if str(souvenir.get("kind", "")) != "hypothese":
            continue
        if not _est_expire(souvenir.get("created_at", ""), ttl_jours, instant):
            continue
        try:
            if memory.delete_memory(
                souvenir["id"], owner_user_id=owner_user_id
            ):
                supprimes += 1
        except (PersistentMemoryError, Exception):  # noqa: BLE001
            continue
    return supprimes


def est_candidat_auto(memoire: dict[str, Any]) -> bool:
    """Indiquer si un souvenir est un candidat automatique en attente."""
    if str(memoire.get("kind", "")) != "hypothese":
        return False
    return str(memoire.get("category", "")).startswith(PREFIXE_CATEGORIE_AUTO)


def _categorie_auto(memoire: dict[str, Any]) -> bool:
    return str(memoire.get("category", "")).startswith(PREFIXE_CATEGORIE_AUTO)


def enregistrer_candidats(
    memory: PersistentMemory | None,
    candidats: Iterable[Any],
    owner_user_id: str = "",
    max_candidats: int = MAX_CANDIDATS_SESSION,
    ttl_jours: float = TTL_DEFAUT_JOURS,
    maintenant: Any = None,
) -> list[int]:
    """Enregistrer des candidats comme hypothèses en attente (jamais fait).

    La catégorie est préfixée ``auto:`` (source auto) et le type reste
    ``hypothese`` (statut en attente). Les candidats expirés du propriétaire
    sont purgés avant l'ajout ; les doublons (texte normalisé ou similarité
    simple >= 0.8) d'un souvenir déjà visible sont ignorés. Toute erreur de
    mémoire ou de détection de secret est ignorée sans lever.
    """
    if memory is None or not getattr(memory, "is_available", False):
        return []
    if max_candidats <= 0:
        return []

    owner = str(owner_user_id or "")
    purger_candidats_expires(
        memory,
        owner_user_id=owner,
        ttl_jours=ttl_jours,
        maintenant=maintenant,
    )
    try:
        existants = memory.list_memories(owner_user_id=owner)
    except Exception:  # noqa: BLE001 — dégradation sûre
        return []
    contenus_vus = [
        str(m.get("content", ""))
        for m in existants
        if isinstance(m, dict) and m.get("content")
    ]

    crees: list[int] = []
    for candidat in candidats or []:
        if len(crees) >= max_candidats:
            break
        if isinstance(candidat, dict):
            contenu = str(candidat.get("content", "") or "").strip()
            categorie = str(
                candidat.get("category", candidat.get("categorie", "")) or ""
            ).strip()
            confidence = candidat.get("confidence", 0.5)
        else:
            contenu = str(candidat or "").strip()
            categorie = ""
            confidence = 0.5
        if not contenu or _contient_secret(contenu):
            continue
        if _est_doublon(contenu, contenus_vus):
            continue
        if not categorie.startswith(PREFIXE_CATEGORIE_AUTO):
            categorie = PREFIXE_CATEGORIE_AUTO + (categorie or "general")
        try:
            score = max(0.0, min(1.0, float(confidence)))
        except (TypeError, ValueError):
            score = 0.5
        importance = max(1, min(5, int(score * 5 + 0.5)))
        try:
            mem_id = memory.add_memory(
                content=contenu,
                category=categorie,
                importance=importance,
                owner_user_id=owner,
                kind="hypothese",
            )
        except (PersistentMemoryError, ValueError):
            continue
        crees.append(int(mem_id))
        contenus_vus.append(contenu)
    return crees


def lister_candidats_auto(
    memory: PersistentMemory | None,
    owner_user_id: str | None = None,
    inclure_confirmes: bool = False,
    ttl_jours: float = TTL_DEFAUT_JOURS,
    maintenant: Any = None,
    purger: bool = True,
) -> list[dict[str, Any]]:
    """Lister les candidats automatiques (en attente par défaut).

    Chaque élément porte les champs du souvenir, plus ``source='auto'``,
    ``status`` (``'pending'`` ou ``'confirme'`` si ``inclure_confirmes``) et
    ``expires_at`` (date ISO pour un candidat en attente). Les hypothèses
    expirées (TTL, 30 jours par défaut) sont purgées ; les faits confirmés
    ne sont jamais supprimés par le TTL. Retourne une liste vide si la
    mémoire est indisponible.

    Isolation : ``owner_user_id=None`` (défaut) est une vue
    d'administration qui liste tous les propriétaires (y compris les
    candidats partagés ``''``). Une chaîne limite la vue à ce propriétaire
    et aux candidats partagés (``''``).
    """
    if memory is None or not getattr(memory, "is_available", False):
        return []
    instant = _maintenant(maintenant)
    if purger:
        purger_candidats_expires(
            memory,
            owner_user_id=owner_user_id,
            ttl_jours=ttl_jours,
            maintenant=instant,
        )
    try:
        souvenirs = memory.list_memories(owner_user_id=owner_user_id)
    except Exception:  # noqa: BLE001 — dégradation sûre
        return []

    resultat: list[dict[str, Any]] = []
    for souvenir in souvenirs:
        if not isinstance(souvenir, dict) or not _categorie_auto(souvenir):
            continue
        kind = str(souvenir.get("kind", ""))
        expires_at = None
        if kind == "hypothese":
            statut = STATUT_EN_ATTENTE
            if ttl_jours is not None and float(ttl_jours) > 0:
                try:
                    cree = _parse_iso(souvenir.get("created_at", ""))
                    expires_at = (
                        cree + timedelta(days=float(ttl_jours))
                    ).isoformat()
                except (ValueError, TypeError):
                    expires_at = None
        elif inclure_confirmes and kind == "fait":
            statut = "confirme"
        else:
            continue
        element = dict(souvenir)
        element["source"] = SOURCE_AUTO
        element["status"] = statut
        element["expires_at"] = expires_at
        resultat.append(element)
    resultat.sort(key=lambda m: int(m.get("id", 0) or 0))
    return resultat


def confirmer_candidat_auto(
    memory: PersistentMemory | None,
    memory_id: int,
    owner_user_id: str | None = None,
) -> bool:
    """Promouvoir un candidat automatique en ``fait`` (confirmation humaine).

    Exige un propriétaire explicite : ``owner_user_id=None`` est refusé
    (retourne False) afin qu'aucune confirmation ne puisse agir sur tous
    les propriétaires par défaut. Le propriétaire doit être celui du
    candidat (un candidat partagé ``''`` n'est confirmable que par ``''``,
    pas par un autre propriétaire). Refuse tout souvenir qui n'est pas un
    candidat automatique en attente. Retourne True si la promotion a
    réussi, False sinon.
    """
    if memory is None or not getattr(memory, "is_available", False):
        return False
    if owner_user_id is None:
        return False
    owner = str(owner_user_id)
    try:
        identifiant = int(memory_id)
    except (TypeError, ValueError):
        return False
    try:
        souvenirs = memory.list_memories(owner_user_id=owner)
    except Exception:  # noqa: BLE001 — dégradation sûre
        return False

    cible = None
    for souvenir in souvenirs:
        if isinstance(souvenir, dict) and int(souvenir.get("id", -1)) == identifiant:
            cible = souvenir
            break
    if cible is None or not est_candidat_auto(cible):
        return False
    if str(cible.get("owner_user_id", "") or "") != owner:
        return False
    try:
        return bool(memory.set_kind(identifiant, "fait", owner_user_id=owner))
    except (PersistentMemoryError, ValueError):
        return False


# Alias de compatibilité pour les appelants CLI existants.
lister_candidats = lister_candidats_auto
confirmer_candidat = confirmer_candidat_auto


def analyser_session(
    messages: Iterable[Any] | None,
    memory: PersistentMemory | None,
    owner_user_id: str = "",
    max_candidats: int = MAX_CANDIDATS_SESSION,
) -> list[int]:
    """Extraire puis enregistrer les candidats d'une session (hypothèses).

    Retourne les identifiants créés (liste vide si rien de nouveau ou si la
    mémoire est indisponible). N'écrit jamais de ``fait``.
    """
    if memory is None or not getattr(memory, "is_available", False):
        return []
    candidats = extraire_candidats(messages, max_candidats=max_candidats)
    return enregistrer_candidats(
        memory,
        candidats,
        owner_user_id=owner_user_id,
        max_candidats=max_candidats,
    )
