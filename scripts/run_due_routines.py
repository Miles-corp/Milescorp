#!/usr/bin/env python3
"""Déclencheur externe des routines planifiées du Companion MILES.

Le planificateur ``app.interface.companion.routines`` reste passif (aucun
démon, aucun thread) : ce script est le point d'entrée à lancer par un timer
systemd ou par cron (exemples fournis dans ``hardware/packages/pc-miles/`` et
``scripts/cron/``, non activés par défaut).

Contrat :
- ouvre la base Companion avec la même configuration que
  ``app.interface.companion.store`` (``COMPANION_DB`` ou ``data/companion.db``,
  surchargeable par ``--db``) ;
- prend un verrou de fichier simple (``<base>.routines.lock``) avant de
  travailler : ``run_due`` n'est pas atomique et deux exécutions simultanées
  lanceraient deux fois la même routine ;
- en mode normal, appelle ``routines.run_due(now, launcher)`` avec un lanceur
  HTTP branché sur l'API locale de MILES (``POST /mission`` via
  ``MilesClient``, jeton lu dans l'environnement ou ``.env``, jamais journalisé
  ni affiché) ;
- en mode ``--dry-run``, liste seulement les routines dues sans rien lancer ni
  modifier la base : la base est ouverte en lecture seule (URI ``mode=ro``,
  aucune création de base ni de schéma, aucun fichier de verrou ; SQLite peut
  seulement créer ses fichiers annexes WAL/SHM si la base est en mode WAL) et
  une base absente est refusée (code 1) ;
- journalisation limitée : identifiants, statuts et types d'erreur seulement
  (ni objectif de routine, ni jeton, ni réponse complète de MILES) ;
- aucune dépendance hors bibliothèque standard.

Codes de sortie :
  0  succès (ou dry-run réussi)
  1  erreur locale (base inaccessible, argument invalide côté exécution)
  2  erreur d'utilisation (argparse)
  3  verrou déjà détenu par une autre exécution
  4  au moins une routine due n'a pas pu être lancée

Usage :
  python3 scripts/run_due_routines.py --dry-run
  python3 scripts/run_due_routines.py --timeout 30
"""

from __future__ import annotations

import argparse
import datetime as dt
import logging
import math
import os
import sqlite3
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.interface.companion import routines  # noqa: E402
from app.interface.companion import store as companion_store  # noqa: E402
from app.interface.companion.miles_client import MilesClient, MilesError  # noqa: E402

LOG = logging.getLogger("miles.routines")

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_LOCKED = 3
EXIT_LAUNCH_FAILED = 4

DEFAULT_TIMEOUT = 30.0
MAX_TIMEOUT = 3600.0
MIN_NOW = 0.0  # 1970-01-01T00:00:00Z
MAX_NOW = 4102444800.0  # 2100-01-01T00:00:00Z


class LaunchError(RuntimeError):
    """Échec de lancement HTTP, message sûr (aucun secret, aucune réponse brute)."""


class FileLock:
    """Verrou exclusif simple et portable sur un fichier.

    Le verrou est porté par le système (``msvcrt`` sous Windows, ``flock``
    ailleurs) : il est libéré automatiquement si le processus meurt, donc un
    fichier de verrou résiduel ne bloque pas les exécutions suivantes.
    """

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._fh: Any = None
        #: ``"busy"`` si le verrou est détenu ailleurs, ``"error"`` si le fichier
        #: de verrou n'a pas pu être ouvert (permissions, disque...).
        self.failure: Optional[str] = None

    def acquire(self) -> bool:
        """Tenter de prendre le verrou sans attendre ; True si obtenu."""
        self.failure = None
        if self._fh is not None:
            return True
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fh = open(self.path, "a+b")
        except OSError:
            self.failure = "error"
            return False
        try:
            fh.seek(0, os.SEEK_END)
            if fh.tell() == 0:
                fh.write(b"0")
                fh.flush()
            fh.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            try:
                fh.close()
            except OSError:
                pass
            self.failure = "busy"
            return False
        self._fh = fh
        return True

    def release(self) -> None:
        fh, self._fh = self._fh, None
        if fh is None:
            return
        try:
            fh.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        finally:
            try:
                fh.close()
            except OSError:
                pass

    def __enter__(self) -> "FileLock":
        if not self.acquire():
            raise RuntimeError("Verrou déjà détenu.")
        return self

    def __exit__(self, *exc: object) -> None:
        self.release()


def parse_now(value: Optional[str]) -> float:
    """Convertir ``--now`` (epoch ou ISO 8601) en horodatage epoch.

    Une date ISO sans fuseau est interprétée dans l'heure locale de la machine,
    comme le planificateur lui-même. ``None`` donne l'heure courante.
    """
    if value is None:
        return time.time()
    text = str(value).strip()
    if not text:
        raise ValueError("valeur horaire vide")
    try:
        timestamp = float(text)
    except ValueError:
        pass
    else:
        if not math.isfinite(timestamp):
            raise ValueError("horodatage non fini")
        if timestamp < MIN_NOW or timestamp > MAX_NOW:
            raise ValueError("horodatage hors bornes (1970-2100)")
        return timestamp
    normalized = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = dt.datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError("horodatage ISO invalide") from exc
    timestamp = parsed.timestamp()
    if not math.isfinite(timestamp) or timestamp < MIN_NOW or timestamp > MAX_NOW:
        raise ValueError("horodatage hors bornes (1970-2100)")
    return timestamp


def parse_timeout(value: str) -> float:
    """Valider ``--timeout`` (secondes, fini, strictement positif)."""
    try:
        timeout = float(str(value).strip())
    except (TypeError, ValueError) as exc:
        raise ValueError("délai invalide") from exc
    if not math.isfinite(timeout) or timeout <= 0 or timeout > MAX_TIMEOUT:
        raise ValueError("délai hors bornes (0 < timeout <= %d)" % int(MAX_TIMEOUT))
    return timeout


def build_http_launcher(
    *,
    client: Optional[Any] = None,
    timeout: float = DEFAULT_TIMEOUT,
) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """Construire le lanceur HTTP local (API MILES, ``POST /mission``).

    ``client`` est injectable pour les tests ; par défaut un ``MilesClient``
    lit l'URL locale (``COMPANION_MILES_URL``, défaut ``http://127.0.0.1:8080``)
    et le jeton dans l'environnement ou ``.env`` (jamais journalisé). Le même
    chemin HTTP est utilisé par l'action ``routine.run`` du Companion.
    """
    effective_timeout = parse_timeout(str(timeout))
    effective_client = client if client is not None else MilesClient()

    def launcher(routine: dict[str, Any]) -> dict[str, Any]:
        objective = str(routine.get("objective") or "")
        if not objective.strip():
            raise LaunchError("objectif de routine vide")
        try:
            status, payload = effective_client.request(
                "POST",
                "/mission",
                {"objective": objective},
                timeout=effective_timeout,
            )
        except MilesError as exc:
            raise LaunchError(
                "MILES HTTP indisponible (statut %s)"
                % getattr(exc, "status", "?")
            ) from exc
        if not isinstance(status, int) or status < 200 or status >= 300:
            raise LaunchError("MILES /mission a répondu HTTP %s" % status)
        if isinstance(payload, dict) and payload.get("error"):
            raise LaunchError("MILES /mission a refusé la mission")
        mission_id = None
        if isinstance(payload, dict):
            mission_id = payload.get("mission_id") or payload.get("id")
        return {"http_status": status, "mission_id": mission_id}

    return launcher


def _format_local_timestamp(timestamp: Any) -> str:
    try:
        value = float(timestamp)
    except (TypeError, ValueError):
        return "?"
    if not math.isfinite(value):
        return "?"
    return dt.datetime.fromtimestamp(value).isoformat(timespec="seconds")


def default_lock_path(db_path: Path) -> Path:
    return Path(str(db_path) + ".routines.lock")


def _dry_run_due(db_path: Path, now: float, log: logging.Logger) -> int:
    """Lister les routines dues en lecture seule, sans aucune écriture.

    - base absente : refusée (code 1), rien n'est créé ;
    - ouverture SQLite en URI ``mode=ro`` (aucune migration, aucune écriture
      dans la base ; seuls les fichiers annexes WAL/SHM peuvent apparaître) ;
    - table ou colonne ``next_run_at`` absente : aucune routine planifiée.
    """
    if not db_path.is_file():
        log.error("Base Companion introuvable : %s.", db_path.name)
        return EXIT_ERROR
    try:
        uri = db_path.resolve().as_uri() + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
    except (sqlite3.Error, OSError, ValueError) as exc:
        log.error("Ouverture en lecture seule impossible : %s.", type(exc).__name__)
        return EXIT_ERROR
    try:
        table = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'routines'"
        ).fetchone()
        columns = (
            {str(row[1]) for row in conn.execute("PRAGMA table_info(routines)")}
            if table is not None
            else set()
        )
        if "next_run_at" not in columns:
            rows: list[Any] = []
        else:
            rows = list(
                conn.execute(
                    "SELECT * FROM routines "
                    "WHERE enabled = 1 AND next_run_at IS NOT NULL "
                    "AND next_run_at <= ? "
                    "ORDER BY next_run_at ASC, created_at ASC",
                    (float(now),),
                )
            )
    except sqlite3.Error as exc:
        log.error("Lecture en lecture seule impossible : %s.", type(exc).__name__)
        return EXIT_ERROR
    finally:
        try:
            conn.close()
        except sqlite3.Error:
            pass
    due = [routines.serialize_row(row) for row in rows]
    log.info(
        "Dry-run : %d routine(s) due(s) à %s.",
        len(due),
        _format_local_timestamp(now),
    )
    for routine in due:
        print(
            "%s\t%s\t%s"
            % (
                routine.get("id", ""),
                routine.get("name", ""),
                _format_local_timestamp(routine.get("next_run_at")),
            )
        )
    return EXIT_OK


def run_due_routines(
    db_path: Path,
    *,
    now: float,
    dry_run: bool = False,
    timeout: float = DEFAULT_TIMEOUT,
    launcher: Optional[Callable[[dict[str, Any]], Any]] = None,
    lock_file: Optional[Path] = None,
    logger: Optional[logging.Logger] = None,
) -> int:
    """Exécuter le cycle complet et retourner un code de sortie.

    ``launcher`` est injectable (tests) ; en mode normal sans injection, le
    lanceur HTTP local est construit avec ``timeout``. Le mode ``dry_run`` ne
    prend aucun verrou et n'écrit rien (lecture seule).
    """
    log = logger or LOG
    db_path = Path(db_path)
    if dry_run:
        return _dry_run_due(db_path, now, log)
    lock_path = Path(lock_file) if lock_file is not None else default_lock_path(db_path)
    lock = FileLock(lock_path)
    if not lock.acquire():
        if lock.failure == "error":
            log.error(
                "Fichier de verrou inaccessible (%s).",
                lock_path.name,
            )
            return EXIT_ERROR
        log.warning(
            "Verrou déjà détenu (%s) : une autre exécution est en cours.",
            lock_path.name,
        )
        return EXIT_LOCKED

    store = None
    try:
        store = companion_store.Store(db_path)
        effective_launcher = (
            launcher
            if launcher is not None
            else build_http_launcher(timeout=timeout)
        )
        summary = routines.run_due(now, effective_launcher, store=store)
        for item in summary.get("results", []):
            status = str(item.get("status") or "")
            if status == "error":
                log.error(
                    "Routine %s : échec (%s).",
                    item.get("id"),
                    item.get("error") or "erreur",
                )
            else:
                log.info("Routine %s : %s.", item.get("id"), status)
        log.info(
            "Résumé : dues=%d lancées=%d enregistrées=%d échouées=%d.",
            int(summary.get("due", 0)),
            int(summary.get("launched", 0)),
            int(summary.get("recorded", 0)),
            int(summary.get("failed", 0)),
        )
        if int(summary.get("failed", 0)) > 0:
            return EXIT_LAUNCH_FAILED
        return EXIT_OK
    except Exception as exc:  # noqa: BLE001 - pas de détail sensible au journal
        log.error("Déclenchement impossible : %s.", type(exc).__name__)
        return EXIT_ERROR
    finally:
        if store is not None:
            try:
                store.close()
            except Exception:  # noqa: BLE001
                pass
        lock.release()


def _positive_timeout_arg(value: str) -> float:
    try:
        return parse_timeout(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def _now_arg(value: str) -> float:
    try:
        return parse_now(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Déclenche les routines Companion MILES dont l'échéance est atteinte "
            "(planificateur passif, verrou de fichier, lanceur HTTP local)."
        )
    )
    parser.add_argument(
        "--db",
        help=(
            "Chemin de la base Companion (défaut : COMPANION_DB ou "
            "data/companion.db, comme companion/store.py)."
        ),
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help=(
            "Lister seulement les routines dues, en lecture seule (aucune "
            "écriture, aucun verrou ; base absente refusée)."
        ),
    )
    parser.add_argument(
        "--now",
        type=_now_arg,
        default=None,
        help="Horodatage de référence (epoch ou ISO 8601) — pour les tests.",
    )
    parser.add_argument(
        "--timeout",
        type=_positive_timeout_arg,
        default=DEFAULT_TIMEOUT,
        help="Délai HTTP du lanceur en secondes (défaut : %(default)s).",
    )
    parser.add_argument(
        "--lock-file",
        help="Chemin du verrou (défaut : <base>.routines.lock).",
    )
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    log = LOG
    log.setLevel(logging.INFO)
    if not logging.getLogger().handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(levelname)s %(message)s",
            stream=sys.stderr,
        )

    try:
        now = parse_now(args.now) if args.now is not None else time.time()
    except ValueError as exc:
        parser.error("--now : %s" % exc)
    try:
        timeout = parse_timeout(str(args.timeout))
    except ValueError as exc:
        parser.error("--timeout : %s" % exc)

    if args.db:
        db_path = Path(args.db)
    else:
        db_path = companion_store.db_path()

    lock_path = Path(args.lock_file) if args.lock_file else None
    return run_due_routines(
        db_path,
        now=now,
        dry_run=bool(args.dry_run),
        timeout=timeout,
        lock_file=lock_path,
        logger=log,
    )


if __name__ == "__main__":
    sys.exit(main())
