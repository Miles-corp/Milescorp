"""Configuration multi-fournisseurs de MILES (S6/mission multi-IA, L1).

Conventions (harmonisées avec `--setup` déjà livré, MI-008) :
- ``MILES_API_KEY_<PROVIDER>`` : clé par fournisseur (GROQ, OPENAI,
  ANTHROPIC, GEMINI) ; pour ``openai_compat`` : ``MILES_OPENAI_COMPAT_API_KEY``
  (alias lu : ``MILES_API_KEY_OPENAI_COMPAT``) ;
- ``MILES_MODEL_<PROVIDER>`` : modèle choisi par fournisseur ; pour
  ``openai_compat`` : ``MILES_OPENAI_COMPAT_MODEL`` (alias lu :
  ``MILES_MODEL_OPENAI_COMPAT``) et URL HTTPS validée
  ``MILES_OPENAI_COMPAT_BASE_URL`` ;
- ``MILES_REMOTE_PROVIDER`` : fournisseur distant actif ;
- rétrocompatibilité stricte : ``MILES_REMOTE_API_KEY`` et
  ``MILES_REMOTE_MODEL`` restent **le fournisseur actif** (le pipeline
  historique RemoteProvider fonctionne sans modification) ;
- priorité **environnement > .env** : si une variable du fournisseur est
  déjà définie dans l'environnement du processus, l'écriture dans `.env`
  n'aurait aucun effet visible avant redémarrage — l'opération le signale.

Sécurité (invariants) :
- **aucune clé** dans un retour, une exception ou un journal ;
- état d'une clé = « configuree (n=X) » ou None ;
- écriture **atomique** et préservation de tous les paramètres non
  concernés (réutilisation de `app.config.setup.write_env`).
"""

from __future__ import annotations

import ipaddress
import os
import re
import urllib.parse
from typing import Any

from app.config.setup import write_env

#: Fournisseurs pris en charge par la mission (étendre ici pour ajouter).
#: ``openai_compat`` (fournisseur générique compatible OpenAI) utilise des
#: noms de variables dédiés (``MILES_OPENAI_COMPAT_*``) avec les alias
#: historiques ``MILES_API_KEY_OPENAI_COMPAT`` / ``MILES_MODEL_OPENAI_COMPAT``.
PROVIDERS_SUPPORTES: tuple[str, ...] = (
    "groq",
    "openai",
    "anthropic",
    "gemini",
    "openai_compat",
)

#: Noms de variables par fournisseur ; le premier nom est la forme canonique
#: écrite dans le ``.env``, les suivants restent lus pour compatibilité.
_VARIABLES_PAR_FOURNISSEUR: dict[str, dict[str, tuple[str, ...]]] = {
    "openai_compat": {
        "key": ("MILES_OPENAI_COMPAT_API_KEY", "MILES_API_KEY_OPENAI_COMPAT"),
        "model": ("MILES_OPENAI_COMPAT_MODEL", "MILES_MODEL_OPENAI_COMPAT"),
        "base_url": ("MILES_OPENAI_COMPAT_BASE_URL",),
    },
}

#: Caractères interdits dans une clé ou un identifiant de modèle (MI-008).
_CARACTERES_INTERDITS = ("\"", "'", "\\", "\n", "\r")

#: Formes d'hôte numériques ambiguës (IPv4 raccourcie, hexadécimale, décimale)
#: que les résolveurs système acceptent mais qui ne sont pas des IP littérales
#: canoniques (ex. ``127.1``, ``0x7f000001``, ``2130706433``).
_HOTE_NUMERIQUE_AMBIGU = re.compile(r"^(?:0[xX][0-9a-fA-F]+|[0-9]+)$")

_NON_FOURNI = object()


def _env_path(env_path: str | None) -> str:
    return env_path or os.environ.get("MILES_ENV_FILE", ".env")


def _lire_env(env_path: str) -> dict[str, str]:
    """Lire le .env en dictionnaire local (jamais retourné au clair)."""
    valeurs: dict[str, str] = {}
    chemin = _env_path(env_path)
    if not os.path.isfile(chemin):
        return valeurs
    try:
        with open(chemin, "r", encoding="utf-8") as fh:
            for ligne in fh:
                ligne = ligne.strip()
                if not ligne or ligne.startswith("#") or "=" not in ligne:
                    continue
                cle, valeur = ligne.split("=", 1)
                valeurs[cle.strip()] = valeur.strip()
    except OSError:
        return valeurs
    return valeurs


def _content(chemin: str) -> str:
    """Contenu brut du .env pour la fusion (écriture préservante)."""
    if not os.path.isfile(chemin):
        return ""
    try:
        with open(chemin, "r", encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def _noms_variables(provider: str, genre: str) -> tuple[str, ...]:
    spec = _VARIABLES_PAR_FOURNISSEUR.get(provider)
    if spec is not None and genre in spec:
        return spec[genre]
    if genre == "key":
        return (f"MILES_API_KEY_{provider.upper()}",)
    if genre == "model":
        return (f"MILES_MODEL_{provider.upper()}",)
    return ()


def _key_names(provider: str) -> tuple[str, ...]:
    return _noms_variables(provider, "key")


def _model_names(provider: str) -> tuple[str, ...]:
    return _noms_variables(provider, "model")


def _base_url_names(provider: str) -> tuple[str, ...]:
    return _noms_variables(provider, "base_url")


def _key_name(provider: str) -> str:
    return _key_names(provider)[0]


def _model_name(provider: str) -> str:
    return _model_names(provider)[0]


def _lire_valeur(noms: tuple[str, ...], valeurs: dict[str, str]) -> str | None:
    """Lire la première variable renseignée : environnement d'abord, puis .env."""
    for nom in noms:
        brut = os.environ.get(nom)
        if brut is not None and str(brut).strip():
            return str(brut).strip()
    for nom in noms:
        brut = valeurs.get(nom)
        if brut is not None and str(brut).strip():
            return str(brut).strip()
    return None


def _sans_variables(contenu: str, noms: tuple[str, ...]) -> str:
    """Retirer du contenu les lignes ``NOM=...`` listées (noms d'alias)."""
    if not noms:
        return contenu
    cibles = tuple(f"{nom}=" for nom in noms)
    lignes = [
        ligne
        for ligne in contenu.splitlines()
        if not any(ligne.strip().startswith(cible) for cible in cibles)
    ]
    return "\n".join(lignes) + ("\n" if lignes else "")


def _valider_provider(provider: str) -> str:
    p = (provider or "").strip().lower()
    if p not in PROVIDERS_SUPPORTES:
        raise ValueError(
            f"Fournisseur inconnu : {provider!r} "
            f"(supportes : {', '.join(PROVIDERS_SUPPORTES)})"
        )
    return p


def valider_cle(api_key: str) -> str:
    key = str(api_key or "")
    if (
        not key
        or len(key) > 512
        or any(c in key for c in _CARACTERES_INTERDITS)
        # Caracteres de controle (NUL, tabulation, retour arriere) : acceptes
        # jusqu'ici, ils etaient ecrits tels quels dans le `.env` et le
        # corrompaient pour tout consommateur autre que ce module. Un jeton
        # machine n'en contient jamais ; une cle avec espace est une erreur
        # de copier-coller, on la refuse plutot que de la stocker telle quelle.
        or any(c.isspace() or not c.isprintable() for c in key)
    ):
        raise ValueError("Cle API invalide (vide ou caracteres interdits).")
    return key


_valider_cle = valider_cle


def valider_modele(model: str) -> str:
    """Valider un identifiant de modèle (message sans secret)."""
    modele = str(model or "").strip()
    if (
        not modele
        or len(modele) > 200
        or any(c in modele for c in _CARACTERES_INTERDITS)
        or any(not c.isprintable() for c in modele)
    ):
        raise ValueError("Modele invalide (vide ou caracteres interdits).")
    return modele


def valider_base_url(url: str) -> str:
    """Valider une URL de base compatible OpenAI (HTTPS, sans identifiants).

    Validation syntaxique uniquement (aucune résolution DNS ni appel réseau
    à l'écriture) : la résolution et le refus des adresses privées restent
    faits par l'adaptateur au moment de la sonde. Les messages d'erreur ne
    contiennent jamais l'URL fournie (qui pourrait porter un secret).
    """
    texte = str(url or "").strip()
    if not texte:
        raise ValueError("URL de base manquante.")
    if len(texte) > 2048 or any(c.isspace() or not c.isprintable() for c in texte):
        raise ValueError("URL de base invalide (caracteres interdits).")
    if any(c in texte for c in _CARACTERES_INTERDITS):
        raise ValueError("URL de base invalide (caracteres interdits).")
    try:
        parsed = urllib.parse.urlsplit(texte)
        port = parsed.port
    except ValueError as exc:
        raise ValueError("URL de base refusee : URL mal formee.") from exc
    if parsed.scheme.lower() != "https":
        raise ValueError("URL de base refusee : HTTPS obligatoire.")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL de base refusee : identifiants interdits dans l'URL.")
    if parsed.query or parsed.fragment:
        raise ValueError("URL de base refusee : parametres ou fragment interdits.")
    hote = (parsed.hostname or "").strip().lower().rstrip(".")
    if not hote:
        raise ValueError("URL de base refusee : hote absent.")
    if hote in ("localhost", "localhost.localdomain") or hote.endswith(
        (".localhost", ".local", ".internal")
    ):
        raise ValueError("URL de base refusee : hote local interdit.")
    if port is None:
        port = 443
    if not 1 <= int(port) <= 65535:
        raise ValueError("URL de base refusee : port invalide.")
    try:
        adresse = ipaddress.ip_address(hote)
    except ValueError:
        adresse = None
    if adresse is not None:
        if (
            not adresse.is_global
            or adresse.is_private
            or adresse.is_loopback
            or adresse.is_link_local
            or adresse.is_multicast
            or adresse.is_unspecified
            or adresse.is_reserved
        ):
            raise ValueError(
                "URL de base refusee : adresse privee ou non publique interdite."
            )
    else:
        labels = [label for label in hote.split(".") if label]
        if labels and all(_HOTE_NUMERIQUE_AMBIGU.match(label) for label in labels):
            raise ValueError(
                "URL de base refusee : forme d'hote numerique non litterale interdite."
            )
    return texte.rstrip("/")


def statut(env_path: str | None = None) -> list[dict[str, Any]]:
    """Etat de chaque fournisseur, SANS reveler aucun secret.

    Chaque entree : {provider, cle, modele, actif} avec
    cle = "configuree (n=X)" ou None.
    """
    valeurs = _lire_env(env_path)
    actif = (os.environ.get("MILES_REMOTE_PROVIDER")
             or valeurs.get("MILES_REMOTE_PROVIDER", "groq")).lower()
    resultat = []
    for provider in PROVIDERS_SUPPORTES:
        key = _lire_valeur(_key_names(provider), valeurs)
        modele = _lire_valeur(_model_names(provider), valeurs)
        resultat.append({
            "provider": provider,
            "cle": f"configuree (n={len(key)})" if key else None,
            "modele": modele or None,
            "actif": provider == actif,
        })
    return resultat


def _ecrire_champs(provider: str, champs: dict[str, str], chemin: str) -> None:
    """Ecrire plusieurs champs d'un fournisseur en une seule ecriture atomique."""
    contenu = _content(chemin)
    maj: dict[str, str] = {}
    for genre, valeur in champs.items():
        noms = _noms_variables(provider, genre)
        if not noms:
            raise ValueError("Champ non configurable pour ce fournisseur.")
        contenu = _sans_variables(contenu, noms[1:])
        maj[noms[0]] = valeur
    if maj:
        write_env(chemin, maj, contenu)


def configurer(
    provider: str,
    *,
    api_key: Any = _NON_FOURNI,
    model: Any = _NON_FOURNI,
    base_url: Any = _NON_FOURNI,
    env_path: str | None = None,
) -> str | None:
    """Valider tous les champs puis les ecrire en une seule ecriture atomique.

    Aucune ecriture n'a lieu si l'un des champs fournis est invalide. Retourne
    "nouvelle" ou "remplacee" si ``api_key`` est fournie, sinon None.
    """
    provider = _valider_provider(provider)
    champs: dict[str, str] = {}
    if api_key is not _NON_FOURNI:
        champs["key"] = valider_cle(api_key)
    if model is not _NON_FOURNI:
        champs["model"] = valider_modele(model)
    if base_url is not _NON_FOURNI:
        if not _base_url_names(provider):
            raise ValueError("URL de base non configurable pour ce fournisseur.")
        champs["base_url"] = valider_base_url(base_url)
    chemin = _env_path(env_path)
    action: str | None = None
    if api_key is not _NON_FOURNI:
        valeurs = _lire_env(env_path)
        noms = _key_names(provider)
        existait = any((valeurs.get(nom) or "").strip() for nom in noms)
        action = "remplacee" if existait else "nouvelle"
    if champs:
        _ecrire_champs(provider, champs, chemin)
    return action


def set_key(provider: str, api_key: str, env_path: str | None = None) -> str:
    """Ajouter ou remplacer la cle d'un fournisseur (retour sans secret).

    Returns:
        "nouvelle" ou "remplacee".
    Raises:
        ValueError: fournisseur ou cle invalide (message sans secret).
    """
    action = configurer(provider, api_key=api_key, env_path=env_path)
    return action or "nouvelle"


def set_model(provider: str, model: str, env_path: str | None = None) -> None:
    """Definir le modele d'un fournisseur (identifiant saisi, jamais invenie)."""
    configurer(provider, model=model, env_path=env_path)


def set_base_url(provider: str, base_url: str, env_path: str | None = None) -> None:
    """Definir l'URL de base d'un fournisseur generique (openai_compat)."""
    configurer(provider, base_url=base_url, env_path=env_path)


def snapshot_env(env_path: str | None = None) -> tuple[str, str | None]:
    """Instantane exact du .env (contenu None si le fichier est absent)."""
    chemin = _env_path(env_path)
    if not os.path.exists(chemin):
        return chemin, None
    with open(chemin, "r", encoding="utf-8", newline="") as fh:
        return chemin, fh.read()


def restore_env(snapshot: tuple[str, str | None]) -> None:
    """Restaurer un instantane pris par ``snapshot_env`` (atomique)."""
    chemin, contenu = snapshot
    if contenu is None:
        try:
            os.unlink(chemin)
        except FileNotFoundError:
            pass
        return
    _ecrire(chemin, contenu)


def remove_key(provider: str, env_path: str | None = None) -> bool:
    """Supprimer la cle d'un fournisseur (parametres non concernes preserves).

    Si le fournisseur etait l'actif, la ligne MILES_REMOTE_API_KEY est aussi
    retiree : une ancienne cle ne doit jamais continuer a servir silencieusement.
    Retourne False si aucune cle n'etait enregistree.
    """
    provider = _valider_provider(provider)
    chemin = _env_path(env_path)
    valeurs = _lire_env(env_path)
    noms = _key_names(provider)
    present = bool(
        any(valeurs.get(nom) for nom in noms)
        or any(os.environ.get(nom) for nom in noms)
    )
    if not present:
        return False
    cibles = list(noms)
    actif = (os.environ.get("MILES_REMOTE_PROVIDER")
             or valeurs.get("MILES_REMOTE_PROVIDER", "")).lower()
    if actif == provider:
        cibles.append("MILES_REMOTE_API_KEY")
    contenu = _sans_variables(_content(chemin), tuple(cibles))
    _ecrire(chemin, contenu)
    return True


def _ecrire(chemin: str, contenu: str) -> None:
    """Ecriture atomique locale (retraits geres par remove_key)."""
    import tempfile
    dossier = os.path.dirname(os.path.abspath(chemin)) or "."
    fd, tmp = tempfile.mkstemp(prefix=".miles-cfg-", suffix=".tmp", dir=dossier)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(contenu)
        os.replace(tmp, chemin)
    except OSError:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def activate(
    provider: str,
    env_path: str | None = None,
    *,
    api_key: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Activer un fournisseur distant : configuration suffisante exigee.

    Ecrit MILES_REMOTE_PROVIDER et recopie la cle vers MILES_REMOTE_API_KEY
    + le modele vers MILES_REMOTE_MODEL (et, pour ``openai_compat``, l'URL
    validee vers MILES_REMOTE_BASE_URL) : le pipeline historique reste
    inchange (retrocompatibilite). Les parametres explicites (cle du coffre,
    modele/URL deja resolus par l'appelant) ne sont jamais renvoyes.

    Returns:
        dict sans secret {provider, modele, active_sur}.
    Raises:
        ValueError: fournisseur inconnu ou configuration insuffisante/invalide
        — la configuration PRECEDENTE est preservee (echec = aucun changement).
    """
    provider = _valider_provider(provider)
    chemin = _env_path(env_path)
    valeurs = _lire_env(env_path)
    cle = _valider_cle(api_key) if api_key is not None else _lire_valeur(
        _key_names(provider), valeurs
    )
    if not cle:
        raise ValueError(
            f"Configuration insuffisante : aucune cle pour {provider} "
            f"(utilisez /api add {provider}). La configuration precedente est conservee."
        )
    modele = (
        (_lire_valeur(_model_names(provider), valeurs) or "")
        if model is None
        else str(model or "").strip()
    )
    maj: dict[str, str] = {
        "MILES_PROVIDER": "remote",
        "MILES_REMOTE_PROVIDER": provider,
        "MILES_REMOTE_API_KEY": cle,
    }
    if provider == "openai_compat":
        if not modele:
            raise ValueError(
                "Configuration insuffisante : modele requis pour openai_compat "
                "(MILES_OPENAI_COMPAT_MODEL). La configuration precedente est conservee."
            )
        modele = valider_modele(modele)
        url_brute = (
            _lire_valeur(_base_url_names(provider), valeurs)
            if base_url is None
            else str(base_url or "").strip()
        )
        if not url_brute:
            raise ValueError(
                "Configuration insuffisante : URL de base requise pour openai_compat "
                "(MILES_OPENAI_COMPAT_BASE_URL). La configuration precedente est conservee."
            )
        maj["MILES_REMOTE_BASE_URL"] = valider_base_url(url_brute)
        maj["MILES_REMOTE_MODEL"] = modele
    else:
        maj["MILES_REMOTE_MODEL"] = modele or valeurs.get("MILES_REMOTE_MODEL", "")
    write_env(chemin, maj, _content(chemin))
    return {"provider": provider, "modele": modele or None, "active_sur": "MILES_REMOTE_*"}


def environnement_prioritaire(provider: str) -> list[str]:
    """Variables de ce fournisseur deja definies dans l'ENVIRONNEMENT.

    Priorite environnement > .env : ces variables masquent l'ecriture du
    `.env` tant que le processus vit — l'interface doit le signaler.
    """
    noms = (
        *_key_names(provider),
        *_model_names(provider),
        *_base_url_names(provider),
        "MILES_REMOTE_PROVIDER",
        "MILES_REMOTE_API_KEY",
        "MILES_REMOTE_BASE_URL",
    )
    return [cle for cle in dict.fromkeys(noms) if os.environ.get(cle)]


def modele_fournisseur(provider: str, env_path: str | None = None) -> str | None:
    """Modele enregistre pour ce fournisseur (env puis .env), ou None."""
    provider = _valider_provider(provider)
    valeurs = _lire_env(env_path)
    return _lire_valeur(_model_names(provider), valeurs)


def cle_pour(provider: str, env_path: str | None = None) -> str | None:
    """Cle interne au processus pour construire un adaptateur.

    USAGE INTERNE UNIQUE : ce retour n'est jamais affiche, journalise ni
    transmis — seuls les appelsants qui construisent un adaptateur
    l'utilisent (la couche interface n'imprime jamais cette valeur).
    """
    provider = _valider_provider(provider)
    valeurs = _lire_env(env_path)
    return _lire_valeur(_key_names(provider), valeurs)


def fournisseur_actif(env_path: str | None = None,
                      defaut: str | None = "groq") -> str | None:
    """Fournisseur distant actif (environnement puis .env).

    Args:
        defaut: valeur retournée si rien n'est defini — None pour le
            routage (miles.py) qui doit alors suivre la voie
            retrocompatible historique, "groq" pour l'affichage.
    """
    valeurs = _lire_env(env_path)
    return (os.environ.get("MILES_REMOTE_PROVIDER")
            or valeurs.get("MILES_REMOTE_PROVIDER") or defaut)


def modele_actif(env_path: str | None = None) -> str | None:
    """Modele distant actif (environnement puis .env), ou None si absent."""
    valeurs = _lire_env(env_path)
    return (os.environ.get("MILES_REMOTE_MODEL")
            or valeurs.get("MILES_REMOTE_MODEL")) or None


def variable(nom: str, env_path: str | None = None) -> str | None:
    """Lire une variable MILES (environnement puis .env), ou None.

    Lecture seule, sans journalisation : la valeur n'est jamais retournee
    par une interface ; elle sert uniquement a construire un adaptateur
    (ex. fournisseur compatible OpenAI generique).
    """
    valeurs = _lire_env(env_path)
    return (os.environ.get(nom) or valeurs.get(nom)) or None
