#!/usr/bin/env python3
"""Évaluations FR/EN hors ligne de MILES (golden set + runner, stdlib seule).

Golden set : ``evals/golden_fr_en.jsonl`` (un objet JSON par ligne) :
    {
      "id": "fr-identite-assistant",
      "langue": "fr",                     # "fr" ou "en"
      "categorie": "identite",            # optionnel (rapport)
      "prompt": "Qui es-tu ?",
      "attendus": {
        "mots_cles": ["MILES", ["bonjour", "salut"]],
        "format": {"max_mots": 40}        # ou null
      },
      "interdit": ["openai", "chatgpt"]
    }

Interprétation de ``attendus.mots_cles`` : chaque entrée est soit une chaîne
(présence obligatoire), soit une liste de chaînes (au moins une alternative
présente). La comparaison lexicale ignore casse, accents, apostrophes
typographiques et espaces multiples, avec frontières de mots.

``attendus.format`` (objet ou null) accepte :
- ``max_mots`` : entier >= 1 (nombre de mots <= borne) ;
- ``liste_numerotee`` : booléen (au moins 2 lignes « 1. ... » / « 1) ... ») ;
- ``liste_a_puces`` : booléen (au moins 2 lignes « - ... », « * ... », « • ... »).

Score d'un cas = contrôles réussis / contrôles total (mots-clés attendus +
interdits absents + format si présent) ; ``reussi`` exige tous les contrôles.
Une erreur fournisseur ou une réponse vide donne un score de 0 et le statut
``erreur`` (le lot continue).

Utilisation :
    python scripts/run_evals.py --dry-run
    python scripts/run_evals.py --provider fake --limit 5 --json-out logs/evals.json
    python scripts/run_evals.py --provider local --json-out logs/evals-local.json
    python scripts/run_evals.py --provider remote --config config/config.json ...
    python scripts/run_evals.py --provider openai_compat ...

Codes de sortie :
    0 = golden valide (dry-run) ou tous les cas réussis ;
    1 = golden invalide, écriture du rapport impossible, ou au moins un cas
        échoué/en erreur ;
    2 = configuration fournisseur incomplète/invalide (aucun appel réseau).

Aucun secret n'est journalisé : les erreurs ne contiennent que le type
d'exception, les aperçus de réponse sont expurgés (``sanitize_text``) et
bornés, et les valeurs de configuration ne sont jamais affichées.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ai_providers.base import AIProvider  # noqa: E402
from app.utilities.redaction import sanitize_text  # noqa: E402

SCHEMA_RAPPORT = 1
LONGUEUR_APERCU = 300
GOLDEN_DEFAUT = ROOT / "evals" / "golden_fr_en.jsonl"

_LANGUES = ("fr", "en")
_CLES_CAS = {"id", "langue", "categorie", "prompt", "attendus", "interdit"}
_CLES_ATTENDUS = {"mots_cles", "format"}
_CLES_FORMAT = {"max_mots", "liste_numerotee", "liste_a_puces"}

_APOSTROPHES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u00a0": " "})


class ConfigurationProviderError(Exception):
    """Configuration fournisseur absente/invalide (message sans secret)."""


# --------------------------------------------------------------------------
# Golden set : chargement et validation
# --------------------------------------------------------------------------


def _chaine_non_vide(valeur: Any) -> bool:
    return isinstance(valeur, str) and bool(valeur.strip())


def valider_cas(cas: Any) -> list[str]:
    """Valider un cas golden ; retourner la liste des erreurs (vide si valide)."""
    erreurs: list[str] = []
    if not isinstance(cas, dict):
        return ["objet JSON attendu"]
    for cle in sorted(set(cas) - _CLES_CAS):
        erreurs.append(f"clé inconnue : '{cle}'")
    for cle in ("id", "langue", "prompt", "attendus", "interdit"):
        if cle not in cas:
            erreurs.append(f"clé requise manquante : {cle}")
    if "id" in cas and not _chaine_non_vide(cas["id"]):
        erreurs.append("id doit être une chaîne non vide")
    if "categorie" in cas and not _chaine_non_vide(cas["categorie"]):
        erreurs.append("categorie doit être une chaîne non vide")
    if "langue" in cas:
        langue = cas["langue"]
        if not isinstance(langue, str) or langue.strip().lower() not in _LANGUES:
            erreurs.append("langue doit être 'fr' ou 'en'")
    if "prompt" in cas and not _chaine_non_vide(cas["prompt"]):
        erreurs.append("prompt doit être une chaîne non vide")
    if "interdit" in cas:
        interdits = cas["interdit"]
        if not isinstance(interdits, list):
            erreurs.append("interdit doit être une liste")
        else:
            for i, item in enumerate(interdits):
                if not _chaine_non_vide(item):
                    erreurs.append(f"interdit[{i}] doit être une chaîne non vide")
    if "attendus" in cas:
        attendus = cas["attendus"]
        if not isinstance(attendus, dict):
            erreurs.append("attendus doit être un objet")
        else:
            for cle in sorted(set(attendus) - _CLES_ATTENDUS):
                erreurs.append(f"attendus : clé inconnue '{cle}'")
            if "mots_cles" not in attendus:
                erreurs.append("attendus.mots_cles manquant")
            else:
                mots = attendus["mots_cles"]
                if not isinstance(mots, list) or not mots:
                    erreurs.append("attendus.mots_cles doit être une liste non vide")
                else:
                    for i, item in enumerate(mots):
                        if isinstance(item, str):
                            if not item.strip():
                                erreurs.append(f"attendus.mots_cles[{i}] vide")
                        elif isinstance(item, list):
                            if not item:
                                erreurs.append(
                                    f"attendus.mots_cles[{i}] liste d'alternatives vide"
                                )
                            else:
                                for j, alt in enumerate(item):
                                    if not _chaine_non_vide(alt):
                                        erreurs.append(
                                            f"attendus.mots_cles[{i}][{j}] doit être "
                                            "une chaîne non vide"
                                        )
                        else:
                            erreurs.append(
                                f"attendus.mots_cles[{i}] doit être une chaîne ou "
                                "une liste de chaînes"
                            )
            if "format" in attendus:
                fmt = attendus["format"]
                if fmt is not None:
                    if not isinstance(fmt, dict):
                        erreurs.append(
                            "attendus.format doit être null ou un objet"
                        )
                    elif not fmt:
                        erreurs.append("attendus.format vide (utiliser null)")
                    else:
                        for cle in sorted(set(fmt) - _CLES_FORMAT):
                            erreurs.append(f"attendus.format : clé inconnue '{cle}'")
                        if "max_mots" in fmt:
                            valeur = fmt["max_mots"]
                            if (
                                isinstance(valeur, bool)
                                or not isinstance(valeur, int)
                                or valeur < 1
                            ):
                                erreurs.append(
                                    "attendus.format.max_mots doit être un entier >= 1"
                                )
                        for cle in ("liste_numerotee", "liste_a_puces"):
                            if cle in fmt and not isinstance(fmt[cle], bool):
                                erreurs.append(
                                    f"attendus.format.{cle} doit être un booléen"
                                )
    return erreurs


def charger_golden(chemin: str | Path) -> tuple[list[dict], list[str]]:
    """Charger et valider un golden set JSONL.

    Returns:
        ``(cas_valides, erreurs)``. Les erreurs sont préfixées du numéro de
        ligne ; aucun cas invalide n'est inclus dans ``cas_valides``.
        Un fichier illisible ou vide produit une erreur, sans exception.
    """
    chemin = Path(chemin)
    try:
        lignes = chemin.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        return [], [f"fichier illisible ({type(exc).__name__}) : {chemin}"]
    cas: list[dict] = []
    erreurs: list[str] = []
    ids_vus: dict[str, int] = {}
    for numero, ligne in enumerate(lignes, start=1):
        brut = ligne.strip()
        if not brut:
            continue
        try:
            obj = json.loads(brut)
        except json.JSONDecodeError as exc:
            erreurs.append(f"ligne {numero}: JSON invalide ({exc.msg})")
            continue
        erreurs_cas = valider_cas(obj)
        if erreurs_cas:
            for erreur in erreurs_cas:
                erreurs.append(f"ligne {numero}: {erreur}")
            continue
        identifiant = obj["id"].strip()
        if identifiant in ids_vus:
            erreurs.append(
                f"ligne {numero}: id en double '{identifiant}' "
                f"(déjà vu ligne {ids_vus[identifiant]})"
            )
            continue
        ids_vus[identifiant] = numero
        obj["id"] = identifiant
        obj["langue"] = obj["langue"].strip().lower()
        cas.append(obj)
    if not cas and not erreurs:
        erreurs.append("golden set vide")
    return cas, erreurs


# --------------------------------------------------------------------------
# Scoring lexical (pur, hors ligne)
# --------------------------------------------------------------------------


def _normaliser_texte(texte: object) -> str:
    """Minuscules, sans accents, apostrophes unifiées, espaces compactés."""
    valeur = "" if texte is None else str(texte)
    valeur = valeur.translate(_APOSTROPHES)
    decompose = unicodedata.normalize("NFKD", valeur)
    valeur = "".join(c for c in decompose if not unicodedata.combining(c))
    return " ".join(valeur.lower().split())


def _terme_present(texte_normalise: str, terme: str) -> bool:
    """Chercher un terme (frontières de mots uniquement sur les bords mots)."""
    cible = _normaliser_texte(terme)
    if not cible:
        return False
    prefixe = r"(?<!\w)" if re.match(r"\w", cible[0]) else ""
    suffixe = r"(?!\w)" if re.search(r"\w$", cible) else ""
    motif = prefixe + re.escape(cible) + suffixe
    return re.search(motif, texte_normalise) is not None


def _label_mot_cle(item: Any) -> str:
    if isinstance(item, str):
        return item.strip()
    if isinstance(item, list):
        return " | ".join(str(x).strip() for x in item)
    return str(item)


def _compter_checks(cas: dict) -> int:
    attendus = cas.get("attendus") or {}
    mots = attendus.get("mots_cles") or []
    interdits = cas.get("interdit") or []
    total = len(mots) + len(interdits)
    if attendus.get("format"):
        total += 1
    return total


def _evaluer_format(fmt: Any, reponse: str) -> dict | None:
    if not isinstance(fmt, dict) or not fmt:
        return None
    texte = str(reponse or "")
    echecs: list[str] = []
    if "max_mots" in fmt:
        limite = fmt["max_mots"]
        mots = len(texte.split())
        if mots > limite:
            echecs.append(f"max_mots ({mots} > {limite})")
    if fmt.get("liste_numerotee"):
        lignes = [
            ligne
            for ligne in texte.splitlines()
            if re.match(r"^\s*\d+[.)]\s+\S", ligne)
        ]
        if len(lignes) < 2:
            echecs.append(f"liste_numerotee ({len(lignes)} élément(s) < 2)")
    if fmt.get("liste_a_puces"):
        lignes = [
            ligne
            for ligne in texte.splitlines()
            if re.match(r"^\s*[-*•]\s+\S", ligne)
        ]
        if len(lignes) < 2:
            echecs.append(f"liste_a_puces ({len(lignes)} élément(s) < 2)")
    return {"reussi": not echecs, "echecs": echecs}


def scorer_reponse(cas: dict, reponse: object) -> dict:
    """Évaluer une réponse selon les attendus/interdits/format d'un cas.

    Returns:
        dict avec ``score`` (0..1), ``reussi`` (tous les contrôles), 
        ``checks_reussis``, ``checks_total`` et ``details``
        (``mots_cles_manquants``, ``interdits_trouves``, ``format``).
    """
    texte = "" if reponse is None else str(reponse)
    normalise = _normaliser_texte(texte)
    attendus = cas.get("attendus") or {}
    mots_cles = attendus.get("mots_cles") or []
    manquants: list[str] = []
    reussis_mots = 0
    for item in mots_cles:
        if isinstance(item, list):
            present = any(_terme_present(normalise, alt) for alt in item)
        else:
            present = _terme_present(normalise, str(item))
        if present:
            reussis_mots += 1
        else:
            manquants.append(_label_mot_cle(item))

    interdits = cas.get("interdit") or []
    trouves = [
        terme
        for terme in interdits
        if isinstance(terme, str) and _terme_present(normalise, terme)
    ]
    format_detail = _evaluer_format(attendus.get("format"), texte)

    total = len(mots_cles) + len(interdits)
    reussis = reussis_mots + (len(interdits) - len(trouves))
    if format_detail is not None:
        total += 1
        if format_detail["reussi"]:
            reussis += 1
    score = (reussis / total) if total else 0.0
    return {
        "score": round(score, 4),
        "reussi": total > 0 and reussis == total,
        "checks_reussis": reussis,
        "checks_total": total,
        "details": {
            "mots_cles_manquants": manquants,
            "interdits_trouves": trouves,
            "format": format_detail,
        },
    }


# --------------------------------------------------------------------------
# Fournisseurs (fake hors ligne ou adaptateurs réels configurés)
# --------------------------------------------------------------------------


def reponse_simulee(cas: dict) -> str:
    """Réponse synthétique conforme au cas — simulateur ``fake`` uniquement.

    Ne mesure aucun modèle : sert à vérifier le câblage du runner et à
    produire un rapport de démonstration hors ligne.
    """
    attendus = cas.get("attendus") or {}
    termes: list[str] = []
    for item in attendus.get("mots_cles") or []:
        if isinstance(item, str):
            termes.append(item)
        elif isinstance(item, list) and item:
            termes.append(str(item[0]))
    fmt = attendus.get("format") or {}
    if fmt.get("liste_numerotee"):
        while len(termes) < 2:
            termes.append("verification")
        lignes = [f"{i}. {terme}" for i, terme in enumerate(termes, start=1)]
        if len(lignes) < 3:
            lignes.append(f"{len(lignes) + 1}. verification")
        return "\n".join(lignes)
    if fmt.get("liste_a_puces"):
        while len(termes) < 2:
            termes.append("verification")
        return "\n".join(f"- {terme}" for terme in termes)
    if not termes:
        return "Reponse simulee hors ligne."
    return " ".join(termes) + "."


class FakeProvider(AIProvider):
    """Fournisseur factice hors ligne, réponses injectées par prompt."""

    def __init__(
        self,
        reponses: dict[str, str] | None = None,
        defaut: str = "Reponse factice hors ligne.",
    ) -> None:
        self._reponses = dict(reponses or {})
        self._defaut = defaut
        self.appels: list[list[dict[str, str]]] = []

    @property
    def name(self) -> str:
        return "fake"

    def is_available(self) -> bool:
        return True

    def chat(self, messages: list[dict[str, str]]) -> str:
        self.appels.append(
            [dict(m) for m in (messages or []) if isinstance(m, dict)]
        )
        contenu = ""
        for message in reversed(messages or []):
            if (
                isinstance(message, dict)
                and str(message.get("role", "")) == "user"
            ):
                contenu = str(message.get("content", ""))
                break
        return self._reponses.get(contenu, self._defaut)


def _charger_settings(config_path: str | None):
    from app.config.settings import Settings, SettingsError

    try:
        return Settings(config_path=config_path)
    except (SettingsError, OSError) as exc:
        raise ConfigurationProviderError(
            f"Configuration illisible ou invalide ({type(exc).__name__})."
        ) from exc


def construire_provider(
    nom: str,
    *,
    config_path: str | None = None,
    cas: list[dict] | None = None,
) -> AIProvider:
    """Construire le fournisseur d'évaluation demandé, sans réseau si non configuré.

    - ``fake`` : ``FakeProvider`` hors ligne (réponses simulées depuis ``cas``) ;
    - ``local`` : ``LocalProvider`` seulement si ``local_base_url`` et
      ``local_model`` sont explicitement configurés (les valeurs par défaut
      intégrées ne comptent pas comme une configuration ; aucun appel avant
      le premier ``chat``) ;
    - ``remote`` : ``RemoteProvider`` seulement si ``remote_base_url`` et
      ``remote_model`` sont explicitement configurés (les valeurs par défaut
      intégrées ne comptent pas comme une configuration) ;
    - ``openai_compat`` : ``OpenAICompatibleProvider`` seulement si URL HTTPS,
      modèle et clé sont fournis par l'environnement, ``.env`` ou ``--config``.

    Raises:
        ConfigurationProviderError: configuration absente/invalide ou nom
            inconnu (message sans secret, aucun appel réseau effectué).
    """
    choix = str(nom or "").strip().lower()
    if choix == "fake":
        reponses = {
            c["prompt"]: reponse_simulee(c)
            for c in (cas or [])
            if isinstance(c, dict) and isinstance(c.get("prompt"), str)
        }
        return FakeProvider(reponses=reponses)

    if choix == "local":
        from app.ai_providers.local import LocalProvider
        from app.config.settings import Settings

        settings = _charger_settings(config_path)
        defauts = Settings.DEFAULTS
        base_url = str(settings.get("local_base_url") or "").strip()
        model = str(settings.get("local_model") or "").strip()
        if not base_url or base_url == str(defauts.get("local_base_url", "")):
            base_url = ""
        if not model or model == str(defauts.get("local_model", "")):
            model = ""
        if not base_url or not model:
            raise ConfigurationProviderError(
                "Configuration locale incomplète : définir local_base_url et "
                "local_model (--config JSON ou variables MILES_LOCAL_*)."
            )
        return LocalProvider(
            base_url=base_url,
            model=model,
            api_key=settings.get("local_api_key"),
            timeout=int(settings.get("local_timeout", 60)),
        )

    if choix == "remote":
        from app.ai_providers.remote import RemoteProvider
        from app.config.settings import Settings

        settings = _charger_settings(config_path)
        defauts = Settings.DEFAULTS
        base_url = str(settings.get("remote_base_url") or "").strip()
        model = str(settings.get("remote_model") or "").strip()
        if not base_url or base_url == str(defauts.get("remote_base_url", "")):
            base_url = ""
        if not model or model == str(defauts.get("remote_model", "")):
            model = ""
        if not base_url or not model:
            raise ConfigurationProviderError(
                "Configuration distante incomplète : définir remote_base_url et "
                "remote_model (--config JSON ou variables MILES_REMOTE_*)."
            )
        api_key = settings.get("remote_api_key")
        return RemoteProvider(
            base_url=base_url,
            model=model,
            api_key=str(api_key).strip() if api_key else None,
            timeout=int(settings.get("remote_timeout", 30)),
        )

    if choix == "openai_compat":
        from app.ai_providers.registry import build_openai_compatible
        from app.config.provider_config import variable
        from app.config.settings import Settings

        settings = _charger_settings(config_path)
        defauts = Settings.DEFAULTS
        base_url = str(variable("MILES_OPENAI_COMPAT_BASE_URL") or "").strip()
        if not base_url:
            explicite = str(settings.get("remote_base_url") or "").strip()
            if explicite and explicite != str(defauts.get("remote_base_url", "")):
                base_url = explicite
        modele = str(
            variable("MILES_OPENAI_COMPAT_MODEL")
            or variable("MILES_MODEL_OPENAI_COMPAT")
            or ""
        ).strip()
        if not modele:
            explicite = str(settings.get("remote_model") or "").strip()
            if explicite and explicite != str(defauts.get("remote_model", "")):
                modele = explicite
        cle = str(
            variable("MILES_OPENAI_COMPAT_API_KEY")
            or variable("MILES_API_KEY_OPENAI_COMPAT")
            or ""
        ).strip()
        if not cle:
            explicite = str(settings.get("remote_api_key") or "").strip()
            if explicite:
                cle = explicite
        manquants = [
            nom_variable
            for nom_variable, valeur in (
                ("MILES_OPENAI_COMPAT_BASE_URL", base_url),
                ("MILES_OPENAI_COMPAT_MODEL", modele),
                ("MILES_OPENAI_COMPAT_API_KEY", cle),
            )
            if not valeur
        ]
        if manquants:
            raise ConfigurationProviderError(
                "Configuration openai_compat incomplète : renseigner "
                + ", ".join(manquants)
                + "."
            )
        try:
            return build_openai_compatible(
                model=modele,
                base_url=base_url,
                api_key=cle,
                timeout=int(settings.get("remote_timeout", 30)),
            )
        except (ValueError, TypeError) as exc:
            raise ConfigurationProviderError(
                f"Configuration openai_compat invalide : {sanitize_text(exc)}"
            ) from exc

    raise ConfigurationProviderError(
        f"Fournisseur d'évaluation inconnu : {choix!r}."
    )


# --------------------------------------------------------------------------
# Exécution et rapport
# --------------------------------------------------------------------------


def _apercu_reponse(reponse: str) -> str:
    propre = sanitize_text(reponse or "")
    if len(propre) <= LONGUEUR_APERCU:
        return propre
    return propre[: LONGUEUR_APERCU - 1] + "…"


def executer_evaluations(
    cas: list[dict],
    provider: Any,
    *,
    limite: int | None = None,
    provider_label: str | None = None,
    golden_label: str | None = None,
) -> dict:
    """Interroger ``provider`` sur les cas et produire le rapport complet.

    Args:
        cas: cas golden déjà validés.
        provider: objet exposant ``chat(messages) -> str`` (injectable).
        limite: nombre maximal de cas exécutés (les premiers de la liste).
        provider_label: libellé sûr pour le rapport (jamais une URL/clé).
        golden_label: chemin/libellé du golden set pour le rapport.

    Returns:
        Rapport dict sérialisable JSON (schéma 1) avec résumé global et
        ``par_langue``, et un résultat détaillé par cas.
    """
    selection = list(cas)
    if limite is not None:
        if isinstance(limite, bool) or not isinstance(limite, int) or limite < 1:
            raise ValueError("limite doit être un entier positif")
        selection = selection[:limite]

    resultats: list[dict] = []
    for item in selection:
        prompt = str(item.get("prompt", ""))
        reponse = ""
        erreur: str | None = None
        try:
            brut = provider.chat([{"role": "user", "content": prompt}])
        except Exception as exc:  # noqa: BLE001 — un cas en échec ne bloque pas le lot
            erreur = f"erreur_fournisseur:{type(exc).__name__}"
            brut = None
        if erreur is None:
            if brut is None:
                erreur = "reponse_vide"
            else:
                reponse = brut if isinstance(brut, str) else str(brut)
                if not reponse.strip():
                    erreur = "reponse_vide"

        if erreur is not None:
            attendus = item.get("attendus") or {}
            evaluation = {
                "score": 0.0,
                "reussi": False,
                "checks_reussis": 0,
                "checks_total": _compter_checks(item),
            }
            details = {
                "mots_cles_manquants": [
                    _label_mot_cle(m) for m in (attendus.get("mots_cles") or [])
                ],
                "interdits_trouves": [],
                "format": None,
            }
        else:
            evaluation = scorer_reponse(item, reponse)
            details = evaluation["details"]

        reussi = bool(evaluation["reussi"] and erreur is None)
        statut = "erreur" if erreur else ("ok" if reussi else "echec")
        resultats.append(
            {
                "id": item.get("id", ""),
                "langue": item.get("langue", ""),
                "categorie": item.get("categorie", ""),
                "score": evaluation["score"],
                "reussi": reussi,
                "statut": statut,
                "checks_reussis": evaluation["checks_reussis"],
                "checks_total": evaluation["checks_total"],
                "details": details,
                "erreur": erreur,
                "reponse_apercu": (
                    _apercu_reponse(reponse) if erreur is None else ""
                ),
            }
        )

    total = len(resultats)
    reussis = sum(1 for r in resultats if r["reussi"])
    score_moyen = (
        round(sum(r["score"] for r in resultats) / total, 4) if total else 0.0
    )
    par_langue: dict[str, dict[str, Any]] = {}
    for langue in _LANGUES:
        sous = [r for r in resultats if r["langue"] == langue]
        if not sous:
            continue
        par_langue[langue] = {
            "total": len(sous),
            "reussis": sum(1 for r in sous if r["reussi"]),
            "score_moyen": round(
                sum(r["score"] for r in sous) / len(sous), 4
            ),
        }
    return {
        "schema": SCHEMA_RAPPORT,
        "outil": "miles-evals",
        "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "provider": provider_label or type(provider).__name__,
        "golden": golden_label,
        "total": total,
        "reussis": reussis,
        "score_moyen": score_moyen,
        "par_langue": par_langue,
        "resultats": resultats,
    }


def construire_rapport_dry_run(
    cas: list[dict], golden_label: str | None = None
) -> dict:
    """Rapport minimal de validation du golden set (aucun appel fournisseur)."""
    par_langue: dict[str, int] = {}
    for langue in _LANGUES:
        nombre = sum(1 for c in cas if c.get("langue") == langue)
        if nombre:
            par_langue[langue] = nombre
    categories = sorted(
        {str(c["categorie"]) for c in cas if c.get("categorie")}
    )
    return {
        "schema": SCHEMA_RAPPORT,
        "outil": "miles-evals",
        "mode": "dry-run",
        "valide": True,
        "date_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "golden": golden_label,
        "total": len(cas),
        "par_langue": par_langue,
        "categories": categories,
    }


def ecrire_rapport_json(rapport: dict, chemin: str | Path) -> Path:
    """Écrire un rapport JSON UTF-8 lisible (crée les parents si besoin)."""
    cible = Path(chemin)
    if cible.parent and str(cible.parent) not in ("", "."):
        cible.parent.mkdir(parents=True, exist_ok=True)
    cible.write_text(
        json.dumps(rapport, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return cible


def _entier_positif(valeur: str) -> int:
    try:
        nombre = int(valeur)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("entier positif attendu") from exc
    if nombre < 1:
        raise argparse.ArgumentTypeError("entier positif attendu")
    return nombre


def _construire_parseur() -> argparse.ArgumentParser:
    parseur = argparse.ArgumentParser(
        description=(
            "Évaluations FR/EN MILES : golden set JSONL, scoring lexical, "
            "rapport JSON. Aucun appel réseau en --dry-run ou --provider fake."
        )
    )
    parseur.add_argument(
        "--provider",
        choices=("fake", "local", "remote", "openai_compat"),
        default="fake",
        help="fournisseur évalué (défaut : fake, hors ligne)",
    )
    parseur.add_argument(
        "--config",
        default=None,
        help="fichier de configuration JSON (Settings MILES)",
    )
    parseur.add_argument(
        "--json-out",
        default=None,
        help="chemin du rapport JSON à écrire",
    )
    parseur.add_argument(
        "--limit",
        type=_entier_positif,
        default=None,
        help="limiter l'évaluation aux N premiers cas",
    )
    parseur.add_argument(
        "--golden",
        default=str(GOLDEN_DEFAUT),
        help="golden set JSONL (défaut : evals/golden_fr_en.jsonl)",
    )
    parseur.add_argument(
        "--dry-run",
        action="store_true",
        help="valider le golden set sans aucun appel fournisseur",
    )
    return parseur


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée CLI ; retourne le code de sortie (0/1/2)."""
    args = _construire_parseur().parse_args(argv)
    golden_path = Path(args.golden)
    cas, erreurs = charger_golden(golden_path)
    if erreurs:
        print("Golden set invalide :", file=sys.stderr)
        for erreur in erreurs[:50]:
            print(f"  - {erreur}", file=sys.stderr)
        if len(erreurs) > 50:
            print(
                f"  ... et {len(erreurs) - 50} autre(s) erreur(s).",
                file=sys.stderr,
            )
        return 1

    if args.dry_run:
        rapport = construire_rapport_dry_run(cas, golden_label=str(golden_path))
        detail = ", ".join(
            f"{langue}={nombre}"
            for langue, nombre in rapport["par_langue"].items()
        )
        suffixe = f", {detail}" if detail else ""
        print(
            f"Dry-run : golden set valide ({len(cas)} cas{suffixe}). "
            "Aucun appel fournisseur."
        )
        if args.json_out:
            try:
                ecrire_rapport_json(rapport, args.json_out)
            except OSError as exc:
                print(
                    f"Ecriture du rapport impossible : {type(exc).__name__}",
                    file=sys.stderr,
                )
                return 1
            print(f"Rapport JSON : {args.json_out}")
        return 0

    try:
        provider = construire_provider(
            args.provider, config_path=args.config, cas=cas
        )
    except ConfigurationProviderError as exc:
        print(
            f"Configuration fournisseur invalide : {sanitize_text(exc)}",
            file=sys.stderr,
        )
        return 2

    rapport = executer_evaluations(
        cas,
        provider,
        limite=args.limit,
        provider_label=args.provider,
        golden_label=str(golden_path),
    )
    if args.json_out:
        try:
            ecrire_rapport_json(rapport, args.json_out)
        except OSError as exc:
            print(
                f"Ecriture du rapport impossible : {type(exc).__name__}",
                file=sys.stderr,
            )
            return 1

    for resultat in rapport["resultats"]:
        if resultat["reussi"]:
            marque = "OK"
        elif resultat["statut"] == "erreur":
            marque = "ERREUR"
        else:
            marque = "ECHEC"
        print(f"[{marque}] {resultat['id']} score={resultat['score']:.2f}")
    print(
        f"Resultat : {rapport['reussis']}/{rapport['total']} cas reussis, "
        f"score moyen {rapport['score_moyen']:.4f} "
        f"(fournisseur : {rapport['provider']})"
    )
    if args.json_out:
        print(f"Rapport JSON : {args.json_out}")
    return 0 if rapport["reussis"] == rapport["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
