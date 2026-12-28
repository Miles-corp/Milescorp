#!/usr/bin/env python3
"""Rétention des releases MILES : garder l'ancienne version 14 jours.

Politique appliquée :
- la version publiée la plus récente est la **principale** (statut ``actif``) et
  n'est jamais supprimée par ``prune`` ;
- quand une nouvelle version est enregistrée, l'ancienne devient
  ``précédent`` et son ``retire_at`` est fixé à la date de publication de la
  nouvelle + 14 jours (elle reste donc disponible deux semaines entières) ;
- à partir de ``retire_at`` (inclus), une version non principale est
  ``expiré`` : ``prune --apply`` peut alors supprimer son fichier ;
- ``prune`` est en **dry-run par défaut** ; il ne supprime que les fichiers
  expirés explicitement listés dans le manifeste, vérifie que la cible reste
  dans le répertoire racine autorisé (par défaut le dossier du manifeste),
  refuse les liens symboliques et les empreintes divergentes, et journalise
  chaque action dans un journal JSONL (``--log``, défaut
  ``<dossier-du-manifeste>/retention.log``).

Manifeste JSON (configurable par ``--manifest``, défaut
``releases/retention-manifest.json``) :
  {
    "schema": 1,
    "retention_days": 14,
    "releases": [
      {
        "version": "1.2.0",
        "file": "miles-api-1.2.0.tar.gz",   # relatif à la racine autorisée
        "published_at": "2026-12-01T10:00:00Z",
        "retire_at": "2026-12-15T10:00:00Z",
        "sha256": "...",
        "size": 12345,
        "registered_at": "...",
        "superseded_by": "...",             # présent une fois remplacée
        "superseded_at": "...",
        "removed_at": "..."                 # posé par prune --apply
      }
    ]
  }

Commandes :
  register --version V --file F --published-at ISO
  list [--now ISO] [--json]
  prune [--apply] [--now ISO] [--log F]
  check

Le manifeste et les gros binaires vivent dans ``releases/`` (ignoré par Git) :
aucun binaire n'est versionné. Bibliothèque standard uniquement.

Concurrence : ce script ne pose **aucun verrou** sur le manifeste. Deux
opérations ``register``/``prune --apply`` simultanées liraient le même état et
la dernière écriture (remplacement atomique) écraserait l'autre. À lancer
séparément (cron unique ou opérateur), jamais en parallèle.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Optional

RACINE = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = RACINE / "releases" / "retention-manifest.json"
RETENTION_DAYS = 14
RETENTION = dt.timedelta(days=RETENTION_DAYS)
SCHEMA_VERSION = 1

STATUS_ACTIVE = "actif"
STATUS_PREVIOUS = "précédent"
STATUS_EXPIRED = "expiré"

_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,79}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class RetentionError(ValueError):
    """Erreur de rétention avec message sûr (sans secret)."""


class ManifestError(RetentionError):
    """Manifeste absent, illisible ou incohérent."""


# --------------------------------------------------------------------- dates
def parse_datetime(value: Any) -> dt.datetime:
    """Analyser une date ISO 8601 en datetime UTC conscient du fuseau.

    Les dates sans fuseau sont considérées UTC (contrairement à ``--now`` du
    déclencheur de routines, qui suit l'heure locale du planificateur). Le
    suffixe ``Z`` est accepté.
    """
    if isinstance(value, dt.datetime):
        parsed = value
    else:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("date absente ou invalide")
        text = value.strip()
        if text.endswith(("Z", "z")):
            text = text[:-1] + "+00:00"
        try:
            parsed = dt.datetime.fromisoformat(text)
        except ValueError as exc:
            raise ValueError("date ISO 8601 invalide") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def format_datetime(value: dt.datetime) -> str:
    """Formater en UTC avec suffixe ``Z`` (précision conservée)."""
    normalized = value.astimezone(dt.timezone.utc)
    return normalized.isoformat().replace("+00:00", "Z")


def utcnow() -> dt.datetime:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0)


def _coerce_now(value: Any) -> dt.datetime:
    if value is None:
        return utcnow()
    if isinstance(value, dt.datetime):
        return value.astimezone(dt.timezone.utc) if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)
    try:
        return parse_datetime(str(value))
    except ValueError as exc:
        raise RetentionError("horodatage invalide : %s" % exc) from exc


# ------------------------------------------------------------------ fichiers
def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(65536), b""):
            digest.update(block)
    return digest.hexdigest()


def resolve_root(manifest_path: Any, root: Any = None) -> Path:
    """Racine autorisée : ``--root`` ou le dossier du manifeste, résolue."""
    base = Path(root) if root else Path(manifest_path).resolve().parent
    return base.resolve()


def _entry_target(root: Path, relative: Any) -> Path:
    """Résoudre l'entrée du manifeste en refusant toute sortie de racine.

    Refuse : chemin vide, non texte, absolu, séparateur inverse, remontée
    ``..``, lien symbolique, cible hors de ``root`` (après résolution réelle).
    """
    if not isinstance(relative, str) or not relative.strip():
        raise RetentionError("chemin vide")
    if "\\" in relative:
        raise RetentionError("séparateur de chemin interdit")
    rel = Path(relative)
    if rel.is_absolute() or rel.anchor:
        raise RetentionError("chemin absolu refusé")
    if any(part == ".." for part in rel.parts):
        raise RetentionError("remontée de répertoire refusée")
    candidate = root / rel
    # Vérifier chaque composant du chemin (un lien symbolique intermédiaire
    # doit aussi être refusé, pas seulement la cible finale).
    current = root
    for part in rel.parts:
        current = current / part
        if current.is_symlink():
            raise RetentionError("lien symbolique refusé")
    try:
        resolved = candidate.resolve(strict=False)
    except OSError as exc:
        raise RetentionError("chemin irrésolvable") from exc
    try:
        resolved.relative_to(root)
    except ValueError as exc:
        raise RetentionError("hors de la racine autorisée") from exc
    if resolved == root:
        raise RetentionError("cible invalide")
    return resolved


# ------------------------------------------------------------------ manifeste
def empty_manifest() -> dict[str, Any]:
    return {
        "schema": SCHEMA_VERSION,
        "retention_days": RETENTION_DAYS,
        "releases": [],
    }


def _validate_entry(entry: Any, index: int) -> None:
    if not isinstance(entry, dict):
        raise ManifestError("entrée %d invalide (objet attendu)" % index)
    for field in ("version", "file", "published_at", "retire_at", "sha256"):
        value = entry.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ManifestError("entrée %d : champ %s manquant" % (index, field))
    if not _VERSION_RE.match(entry["version"]):
        raise ManifestError("entrée %d : version invalide" % index)
    try:
        published = parse_datetime(entry["published_at"])
        retire = parse_datetime(entry["retire_at"])
    except ValueError as exc:
        raise ManifestError("entrée %d : %s" % (index, exc)) from exc
    if retire < published:
        raise ManifestError("entrée %d : retire_at antérieur à published_at" % index)
    digest = entry["sha256"]
    if not isinstance(digest, str) or not _SHA256_RE.match(digest.lower()):
        raise ManifestError("entrée %d : empreinte sha256 invalide" % index)
    if "size" in entry and (
        isinstance(entry["size"], bool)
        or not isinstance(entry["size"], int)
        or entry["size"] < 0
    ):
        raise ManifestError("entrée %d : taille invalide" % index)
    for field in ("registered_at", "superseded_at", "removed_at"):
        if field in entry and entry[field] is not None:
            try:
                parse_datetime(entry[field])
            except ValueError as exc:
                raise ManifestError(
                    "entrée %d : %s invalide" % (index, field)
                ) from exc
    if "superseded_by" in entry and (
        not isinstance(entry["superseded_by"], str)
        or not _VERSION_RE.match(entry["superseded_by"])
    ):
        raise ManifestError("entrée %d : superseded_by invalide" % index)


def validate_manifest(manifest: Any) -> dict[str, Any]:
    if not isinstance(manifest, dict):
        raise ManifestError("le manifeste doit être un objet JSON")
    if manifest.get("schema") != SCHEMA_VERSION:
        raise ManifestError("schéma de manifeste non pris en charge")
    if manifest.get("retention_days") != RETENTION_DAYS:
        raise ManifestError(
            "retention_days doit valoir %d (politique 2 semaines)"
            % RETENTION_DAYS
        )
    releases = manifest.get("releases")
    if not isinstance(releases, list):
        raise ManifestError("releases doit être une liste")
    versions: set[str] = set()
    files: set[str] = set()
    for index, entry in enumerate(releases):
        _validate_entry(entry, index)
        version = entry["version"]
        if version in versions:
            raise ManifestError("version en double : %s" % version)
        versions.add(version)
        if entry["file"] in files:
            raise ManifestError("fichier en double dans le manifeste : %s" % entry["file"])
        files.add(entry["file"])
    return manifest


def load_manifest(
    manifest_path: Any, *, allow_missing: bool = True
) -> dict[str, Any]:
    path = Path(manifest_path)
    if not path.exists():
        if allow_missing:
            return empty_manifest()
        raise ManifestError("manifeste introuvable : %s" % path)
    if not path.is_file():
        raise ManifestError("le manifeste n'est pas un fichier ordinaire")
    try:
        raw = path.read_text(encoding="utf-8")
        data = json.loads(raw)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise ManifestError("manifeste illisible ou JSON invalide (%s)" % type(exc).__name__) from exc
    return validate_manifest(data)


def save_manifest(manifest_path: Any, manifest: dict[str, Any]) -> None:
    """Écrire le manifeste de façon atomique (fichier temporaire + remplacement)."""
    validate_manifest(manifest)
    path = Path(manifest_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    fd, tmp_name = tempfile.mkstemp(
        prefix=path.name + ".", suffix=".tmp", dir=str(path.parent)
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


# ------------------------------------------------------------------- statuts
def _principal_index(releases: list[dict[str, Any]]) -> Optional[int]:
    if not releases:
        return None
    return max(
        range(len(releases)),
        key=lambda index: (parse_datetime(releases[index]["published_at"]), index),
    )


def release_status(
    entry: dict[str, Any], *, principal: bool, now: dt.datetime
) -> str:
    if principal:
        return STATUS_ACTIVE
    return STATUS_EXPIRED if now >= parse_datetime(entry["retire_at"]) else STATUS_PREVIOUS


def list_releases(
    manifest_path: Any, *, now: Any = None, root: Any = None
) -> list[dict[str, Any]]:
    """Lister les releases avec statut ``actif``, ``précédent`` ou ``expiré``."""
    path = Path(manifest_path)
    manifest = load_manifest(path)
    releases = manifest["releases"]
    now_dt = _coerce_now(now)
    root_path = resolve_root(path, root)
    principal_index = _principal_index(releases)
    result: list[dict[str, Any]] = []
    for index, entry in enumerate(releases):
        principal = index == principal_index
        item = dict(entry)
        item["status"] = release_status(entry, principal=principal, now=now_dt)
        item["principal"] = principal
        try:
            target = _entry_target(root_path, entry["file"])
            item["file_exists"] = target.is_file()
        except RetentionError:
            item["file_exists"] = False
        result.append(item)
    return result


# ------------------------------------------------------------------ register
def register_release(
    manifest_path: Any,
    version: str,
    file_path: Any,
    published_at: Any,
    *,
    root: Any = None,
    now: Any = None,
) -> dict[str, Any]:
    """Enregistrer une release et appliquer la politique de rétention.

    - ``retire_at`` de la nouvelle version = ``published_at`` + 14 jours ;
    - si une version principale existait, elle devient ``précédent`` avec
      ``superseded_by`` / ``superseded_at`` et son ``retire_at`` est repoussé à
      ``published_at`` (de la nouvelle) + 14 jours : elle reste deux semaines ;
    - le fichier doit exister, être ordinaire, sans lien symbolique, et se
      trouver dans la racine autorisée ; son sha256 est calculé et stocké.
    """
    path = Path(manifest_path)
    clean_version = str(version).strip() if isinstance(version, str) else ""
    if not _VERSION_RE.match(clean_version):
        raise RetentionError(
            "version invalide (lettres/chiffres/._+- uniquement, 80 caractères max)"
        )
    try:
        published = parse_datetime(published_at)
    except ValueError as exc:
        raise RetentionError("date de publication invalide : %s" % exc) from exc

    root_path = resolve_root(path, root)
    raw_file = Path(file_path)
    if raw_file.is_absolute():
        candidates = [raw_file]
    else:
        candidates = [Path.cwd() / raw_file, root_path / raw_file]
    found = next((candidate for candidate in candidates if candidate.exists() or candidate.is_symlink()), None)
    if found is None:
        raise RetentionError("fichier introuvable : %s" % file_path)
    if found.is_symlink():
        raise RetentionError("lien symbolique refusé")
    if not found.is_file():
        raise RetentionError("le fichier doit être un fichier ordinaire")
    resolved = found.resolve()
    try:
        relative = resolved.relative_to(root_path)
    except ValueError as exc:
        raise RetentionError(
            "fichier hors de la racine autorisée (%s)" % root_path
        ) from exc
    relative_posix = relative.as_posix()
    if not relative_posix or relative_posix == ".":
        raise RetentionError("chemin relatif invalide")

    manifest = load_manifest(path)
    releases = manifest["releases"]
    if any(entry["version"] == clean_version for entry in releases):
        raise RetentionError("version déjà enregistrée : %s" % clean_version)
    if any(entry["file"] == relative_posix for entry in releases):
        raise RetentionError(
            "fichier déjà enregistré dans le manifeste : %s" % relative_posix
        )

    principal_index = _principal_index(releases)
    if principal_index is not None:
        principal = releases[principal_index]
        if parse_datetime(principal["published_at"]) > published:
            raise RetentionError(
                "date de publication antérieure à la version principale (%s)"
                % principal["version"]
            )

    try:
        digest = sha256_file(resolved)
        size = resolved.stat().st_size
    except OSError as exc:
        raise RetentionError(
            "lecture du fichier impossible (%s)" % type(exc).__name__
        ) from exc

    published_iso = format_datetime(published)
    retire_iso = format_datetime(published + RETENTION)
    if principal_index is not None:
        previous = releases[principal_index]
        previous["superseded_by"] = clean_version
        previous["superseded_at"] = published_iso
        previous["retire_at"] = retire_iso

    entry = {
        "version": clean_version,
        "file": relative_posix,
        "published_at": published_iso,
        "retire_at": retire_iso,
        "sha256": digest,
        "size": size,
        "registered_at": format_datetime(_coerce_now(now)),
    }
    releases.append(entry)
    save_manifest(path, manifest)
    return dict(entry)


# ---------------------------------------------------------------------- prune
def _append_journal(log_path: Path, records: list[dict[str, Any]]) -> None:
    if not records:
        return
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")


def prune(
    manifest_path: Any,
    *,
    apply: bool = False,
    now: Any = None,
    root: Any = None,
    log_path: Any = None,
) -> dict[str, Any]:
    """Purger les fichiers expirés listés dans le manifeste.

    Dry-run par défaut (``apply=False``) : aucune suppression, aucune écriture.
    Avec ``apply=True`` : suppression des seules entrées expirées non
    principales, dont la cible est dans la racine autorisée, n'est pas un lien
    symbolique et dont le sha256 correspond toujours au manifeste ; le
    manifeste est mis à jour (``removed_at``) et l'action est journalisée.
    """
    path = Path(manifest_path)
    now_dt = _coerce_now(now)
    root_path = resolve_root(path, root)
    manifest = load_manifest(path)
    releases = manifest["releases"]
    principal_index = _principal_index(releases)
    if log_path is None:
        log_path = path.parent / "retention.log"
    log_path = Path(log_path)

    summary: dict[str, Any] = {
        "dry_run": not apply,
        "manifest": str(path),
        "root": str(root_path),
        "deleted": [],
        "would_delete": [],
        "absent": [],
        "refused": [],
        "errors": [],
        "log_path": str(log_path),
    }
    changed = False
    records: list[dict[str, Any]] = []

    def record(outcome: str, entry: dict[str, Any], reason: str = "") -> None:
        item: dict[str, Any] = {
            "at": format_datetime(now_dt),
            "action": "prune",
            "outcome": outcome,
            "version": entry.get("version"),
            "file": entry.get("file"),
            "sha256": entry.get("sha256"),
            "applied": bool(apply),
        }
        if reason:
            item["reason"] = reason
        records.append(item)

    for index, entry in enumerate(releases):
        if entry.get("removed_at"):
            continue
        principal = index == principal_index
        status = release_status(entry, principal=principal, now=now_dt)
        if status != STATUS_EXPIRED:
            continue
        version = entry["version"]
        relative = entry["file"]
        try:
            target = _entry_target(root_path, relative)
        except RetentionError as exc:
            summary["refused"].append(
                {"version": version, "file": relative, "reason": str(exc)}
            )
            record("refused", entry, str(exc))
            continue
        if not target.exists():
            summary["absent"].append({"version": version, "file": relative})
            record("absent", entry, "fichier déjà absent")
            if apply:
                entry["removed_at"] = format_datetime(now_dt)
                changed = True
            continue
        if not target.is_file():
            reason = "n'est pas un fichier ordinaire"
            summary["refused"].append(
                {"version": version, "file": relative, "reason": reason}
            )
            record("refused", entry, reason)
            continue
        try:
            actual_digest = sha256_file(target)
        except OSError as exc:
            summary["errors"].append(
                {
                    "version": version,
                    "file": relative,
                    "reason": "lecture impossible (%s)" % type(exc).__name__,
                }
            )
            record("error", entry, "lecture impossible")
            continue
        if actual_digest != entry["sha256"].lower():
            reason = "empreinte sha256 différente du manifeste"
            summary["refused"].append(
                {"version": version, "file": relative, "reason": reason}
            )
            record("refused", entry, reason)
            continue
        if not apply:
            summary["would_delete"].append(
                {"version": version, "file": relative, "sha256": entry["sha256"]}
            )
            continue
        try:
            target.unlink()
        except OSError as exc:
            reason = "suppression impossible (%s)" % type(exc).__name__
            summary["errors"].append(
                {"version": version, "file": relative, "reason": reason}
            )
            record("error", entry, reason)
            continue
        entry["removed_at"] = format_datetime(now_dt)
        changed = True
        summary["deleted"].append(
            {"version": version, "file": relative, "sha256": entry["sha256"]}
        )
        record("deleted", entry)

    if apply and changed:
        save_manifest(path, manifest)
    if apply and records:
        _append_journal(log_path, records)
    return summary


# ---------------------------------------------------------------------- check
def check_manifest(
    manifest_path: Any, *, root: Any = None
) -> list[str]:
    """Contrôler la cohérence fichiers/manifeste ; retourne les problèmes."""
    path = Path(manifest_path)
    if not path.is_file():
        return ["manifeste introuvable : %s" % path]
    try:
        manifest = load_manifest(path, allow_missing=False)
    except ManifestError as exc:
        return ["manifeste invalide : %s" % exc]

    problems: list[str] = []
    root_path = resolve_root(path, root)
    releases = manifest["releases"]
    versions = {entry["version"] for entry in releases}
    for entry in releases:
        label = "%s (%s)" % (entry["version"], entry["file"])
        try:
            target = _entry_target(root_path, entry["file"])
        except RetentionError as exc:
            problems.append("%s : %s" % (label, exc))
            continue

        removed_at = entry.get("removed_at")
        if removed_at:
            if target.exists() or target.is_symlink():
                problems.append(
                    "%s : marquée supprimée mais fichier encore présent" % label
                )
        else:
            if not target.exists() and not target.is_symlink():
                problems.append("%s : fichier manquant" % label)
            elif target.is_symlink() or not target.is_file():
                problems.append("%s : n'est pas un fichier ordinaire" % label)
            else:
                try:
                    actual = sha256_file(target)
                except OSError as exc:
                    problems.append(
                        "%s : lecture impossible (%s)" % (label, type(exc).__name__)
                    )
                else:
                    if actual != entry["sha256"].lower():
                        problems.append("%s : empreinte sha256 différente" % label)
                    elif (
                        "size" in entry
                        and target.stat().st_size != entry["size"]
                    ):
                        problems.append("%s : taille différente du manifeste" % label)

        superseded_by = entry.get("superseded_by")
        if superseded_by:
            if superseded_by not in versions:
                problems.append(
                    "%s : version remplaçante inconnue (%s)"
                    % (label, superseded_by)
                )
            try:
                superseded_at = parse_datetime(entry["superseded_at"])
                retire_at = parse_datetime(entry["retire_at"])
            except (KeyError, ValueError):
                problems.append("%s : dates de remplacement incohérentes" % label)
            else:
                if retire_at != superseded_at + RETENTION:
                    problems.append(
                        "%s : retire_at n'est pas superseded_at + %d jours"
                        % (label, RETENTION_DAYS)
                    )
    return problems


# ------------------------------------------------------------------------ CLI
def _common_parent() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--manifest",
        default=None,
        help="Chemin du manifeste JSON (défaut : %s)." % DEFAULT_MANIFEST,
    )
    common.add_argument(
        "--root",
        default=None,
        help="Racine autorisée (défaut : dossier du manifeste).",
    )
    return common


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Rétention des releases MILES : l'ancienne version reste 14 jours "
            "après la publication de la nouvelle, puis peut être supprimée."
        )
    )
    parser.add_argument(
        "--manifest",
        dest="manifest_global",
        default=None,
        help="Chemin du manifeste JSON (alternative avant la commande).",
    )
    parser.add_argument(
        "--root",
        dest="root_global",
        default=None,
        help="Racine autorisée (alternative avant la commande).",
    )
    common = _common_parent()
    subparsers = parser.add_subparsers(dest="command", required=True)

    register_parser = subparsers.add_parser(
        "register", parents=[common], help="Enregistrer une nouvelle release."
    )
    register_parser.add_argument("--version", required=True, help="Version publiée.")
    register_parser.add_argument("--file", required=True, help="Fichier de la release.")
    register_parser.add_argument(
        "--published-at",
        required=True,
        help="Date de publication ISO 8601 (ex. 2026-12-01T10:00:00Z).",
    )

    list_parser = subparsers.add_parser(
        "list", parents=[common], help="Lister les releases et leur statut."
    )
    list_parser.add_argument(
        "--now", default=None, help="Horodatage de référence ISO 8601 (tests)."
    )
    list_parser.add_argument(
        "--json", action="store_true", help="Sortie JSON."
    )

    prune_parser = subparsers.add_parser(
        "prune",
        parents=[common],
        help="Purger les fichiers expirés (dry-run par défaut).",
    )
    prune_parser.add_argument(
        "--apply",
        action="store_true",
        help="Appliquer réellement les suppressions (sinon dry-run).",
    )
    prune_parser.add_argument(
        "--now", default=None, help="Horodatage de référence ISO 8601 (tests)."
    )
    prune_parser.add_argument(
        "--log", default=None, help="Journal JSONL (défaut : <manifeste>/retention.log)."
    )

    subparsers.add_parser(
        "check", parents=[common], help="Vérifier la cohérence fichiers/manifeste."
    )
    return parser


def _print_list(items: list[dict[str, Any]], as_json: bool) -> None:
    if as_json:
        print(json.dumps(items, ensure_ascii=False, indent=2))
        return
    if not items:
        print("Aucune release enregistrée.")
        return
    print("VERSION\tSTATUT\tPUBLIÉE\tRETRAIT\tFICHIER\tSHA256")
    for item in items:
        print(
            "%s\t%s\t%s\t%s\t%s\t%s"
            % (
                item.get("version", ""),
                item.get("status", ""),
                item.get("published_at", ""),
                item.get("retire_at", ""),
                item.get("file", ""),
                str(item.get("sha256", ""))[:12],
            )
        )


def _print_prune(summary: dict[str, Any]) -> None:
    dry_run = bool(summary.get("dry_run"))
    for item in summary.get("would_delete", []):
        print(
            "SERAIT SUPPRIMÉ (dry-run) : %s (%s)"
            % (item.get("version"), item.get("file"))
        )
    for item in summary.get("deleted", []):
        print("SUPPRIMÉ : %s (%s)" % (item.get("version"), item.get("file")))
    for item in summary.get("absent", []):
        print("DÉJÀ ABSENT : %s (%s)" % (item.get("version"), item.get("file")))
    for item in summary.get("refused", []):
        print(
            "REFUS : %s (%s) : %s"
            % (item.get("version"), item.get("file"), item.get("reason")),
            file=sys.stderr,
        )
    for item in summary.get("errors", []):
        print(
            "ERREUR : %s (%s) : %s"
            % (item.get("version"), item.get("file"), item.get("reason")),
            file=sys.stderr,
        )
    if dry_run:
        print(
            "Dry-run : %d fichier(s) expiré(s) seraient supprimé(s) "
            "(relancer avec --apply pour agir)."
            % len(summary.get("would_delete", []))
        )
    else:
        print(
            "Prune : %d supprimé(s), %d déjà absent(s), %d refus, %d erreur(s)."
            % (
                len(summary.get("deleted", [])),
                len(summary.get("absent", [])),
                len(summary.get("refused", [])),
                len(summary.get("errors", [])),
            )
        )


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    manifest_path = Path(
        getattr(args, "manifest", None)
        or getattr(args, "manifest_global", None)
        or DEFAULT_MANIFEST
    )
    root = getattr(args, "root", None) or getattr(args, "root_global", None)

    try:
        if args.command == "register":
            entry = register_release(
                manifest_path,
                args.version,
                args.file,
                args.published_at,
                root=root,
            )
            print("Release enregistrée : %s" % entry["version"])
            print("fichier   : %s" % entry["file"])
            print("sha256    : %s" % entry["sha256"])
            print("publiée   : %s" % entry["published_at"])
            print("retrait   : %s (+%d jours)" % (entry["retire_at"], RETENTION_DAYS))
            return 0

        if args.command == "list":
            items = list_releases(manifest_path, now=args.now, root=root)
            _print_list(items, bool(args.json))
            return 0

        if args.command == "prune":
            summary = prune(
                manifest_path,
                apply=bool(args.apply),
                now=args.now,
                root=root,
                log_path=args.log,
            )
            _print_prune(summary)
            if summary.get("refused") or summary.get("errors"):
                return 1
            return 0

        if args.command == "check":
            problems = check_manifest(manifest_path, root=root)
            if problems:
                for problem in problems:
                    print("PROBLÈME : %s" % problem, file=sys.stderr)
                return 1
            count = len(load_manifest(manifest_path, allow_missing=False)["releases"])
            print("OK : manifeste cohérent (%d release(s))." % count)
            return 0
    except (RetentionError, ManifestError, ValueError, OSError) as exc:
        print("ERREUR : %s" % exc, file=sys.stderr)
        return 1
    parser.error("commande inconnue")
    return 2


if __name__ == "__main__":
    sys.exit(main())
