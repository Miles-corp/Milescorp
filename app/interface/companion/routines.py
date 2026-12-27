"""Planificateur minimal des routines du Companion.

Ce module complète le stockage des routines (table SQLite ``routines``) avec :

- un modèle enrichi : fréquence (``hourly``, ``daily``, ``weekly`` ou
  ``interval``), intervalle en minutes, heure/minute/jour local simples,
  ``next_run_at``, ``last_run_at`` et ``enabled`` ;
- une migration idempotente des bases existantes (colonnes manquantes
  ajoutées par ``ALTER TABLE``) ;
- des fonctions pures de calcul d'échéance en heure locale naïve, sans
  dépendance externe (``datetime`` de la bibliothèque standard uniquement).
  Les fuseaux horaires et changements d'heure (DST) ne sont pas gérés :
  l'heure de référence est l'heure locale naïve de la machine, et une
  échéance tombant dans une heure inexistante ou ambiguë lors d'un
  changement d'heure peut être décalée ;
- des opérations CRUD validées strictement ;
- ``due_routines(now)`` et ``mark_run(id, now)`` pour un déclenchement
  externe (cron, tâche planifiée, appel explicite).

Aucun réseau, aucun démon, aucun thread d'arrière-plan n'est créé ici.
L'exécution réelle d'une routine est déléguée à un appelant (``launcher``)
ou, côté Companion, relayée vers MILES si celui-ci est configuré.
"""

from __future__ import annotations

import datetime as dt
import math
import secrets
import sqlite3
import threading
import time
from typing import Any, Callable, Optional

from app.interface.companion import store as store_module

MAX_NAME = 80
MAX_OBJECTIVE = 2000
FREQUENCIES = ("hourly", "daily", "weekly", "interval")
DEFAULT_FREQUENCY = "daily"
MIN_INTERVAL_MINUTES = 1
MAX_INTERVAL_MINUTES = 10080  # 7 jours
MIN_HOUR = 0
MAX_HOUR = 23
MIN_MINUTE = 0
MAX_MINUTE = 59
MIN_WEEKDAY = 0  # lundi
MAX_WEEKDAY = 6  # dimanche

_SCHEMA_LOCK = threading.RLock()
_UNSET = object()

_CREATE_TABLE = """
CREATE TABLE IF NOT EXISTS routines (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    objective TEXT NOT NULL,
    created_by TEXT REFERENCES accounts(id) ON DELETE SET NULL,
    created_at REAL NOT NULL,
    last_run_at REAL,
    enabled INTEGER NOT NULL DEFAULT 0,
    frequency TEXT NOT NULL DEFAULT 'daily',
    interval_minutes INTEGER,
    at_hour INTEGER NOT NULL DEFAULT 0,
    at_minute INTEGER NOT NULL DEFAULT 0,
    weekday INTEGER NOT NULL DEFAULT 0,
    next_run_at REAL
);
"""

#: Colonnes ajoutées aux bases existantes, dans un ordre stable.
#
# ``enabled`` est ajouté avec la valeur par défaut 0 (désactivé) lorsqu'il
# manque : une routine créée avant le planificateur n'est jamais exécutée
# sans une activation explicite. La fréquence par défaut est ``daily``.
_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("created_by", "TEXT"),
    ("last_run_at", "REAL"),
    ("enabled", "INTEGER NOT NULL DEFAULT 0"),
    ("frequency", "TEXT NOT NULL DEFAULT 'daily'"),
    ("interval_minutes", "INTEGER"),
    ("at_hour", "INTEGER NOT NULL DEFAULT 0"),
    ("at_minute", "INTEGER NOT NULL DEFAULT 0"),
    ("weekday", "INTEGER NOT NULL DEFAULT 0"),
    ("next_run_at", "REAL"),
)


class RoutineError(ValueError):
    """Entrée de routine invalide (message sûr, sans secret)."""


class RoutineNotFound(RoutineError):
    """Routine absente de la base."""


def _store(store: Optional[store_module.Store] = None) -> store_module.Store:
    return store if store is not None else store_module.get_store()


def _raw(row: Any, key: str, default: Any = None) -> Any:
    try:
        value = row[key]
    except (IndexError, KeyError, TypeError):
        return default
    return default if value is None else value


def _schedule_of_row(row: Any) -> tuple[str, Optional[int]]:
    frequency = str(_raw(row, "frequency", DEFAULT_FREQUENCY) or DEFAULT_FREQUENCY)
    interval = _raw(row, "interval_minutes")
    try:
        return _normalize_frequency(frequency, interval)
    except RoutineError:
        return DEFAULT_FREQUENCY, None


def ensure_schema(
    store: Optional[store_module.Store] = None,
    *,
    now: Optional[float] = None,
) -> None:
    """Créer la table si besoin et migrer les colonnes manquantes.

    L'opération est idempotente : les colonnes déjà présentes ne sont pas
    recréées. Les routines déjà activées sans ``next_run_at`` reçoivent une
    échéance calculée à partir de ``now`` (ou de l'heure courante).

    Migration des routines historiques : si la colonne ``frequency`` manque
    AVANT l'ajout des colonnes, la table provient de l'ancien schéma (dont
    ``enabled`` valait 1 par défaut). Toutes les lignes existantes sont alors
    désactivées (``enabled = 0``) avant tout backfill : une routine jamais
    exécutée ne doit pas être activée sans un geste explicite de son
    utilisateur. Les routines créées explicitement ensuite avec ``enabled=1``
    restent actives, car ``frequency`` existe déjà lors des passages suivants.
    """
    db = _store(store)
    with _SCHEMA_LOCK:
        db.execute(_CREATE_TABLE)
        columns = {
            str(row[1]) for row in db.query("PRAGMA table_info(routines)")
        }
        # Détection AVANT l'ALTER TABLE : c'est le marqueur fiable de
        # l'ancien schéma (les nouvelles tables créées par _CREATE_TABLE ont
        # déjà frequency).
        legacy_schema = "frequency" not in columns
        for name, ddl in _MIGRATION_COLUMNS:
            if name in columns:
                continue
            try:
                db.execute("ALTER TABLE routines ADD COLUMN %s %s" % (name, ddl))
            except sqlite3.OperationalError as exc:
                # Course possible avec un autre processus : la colonne vient
                # d'être ajoutée, la migration reste idempotente.
                if "duplicate column" not in str(exc).lower():
                    raise
            columns.add(name)

        if legacy_schema:
            # L'ancien schéma déclarait enabled NOT NULL DEFAULT 1 : les
            # lignes historiques valent donc 1 sans activation volontaire.
            # On les désactive avant le backfill ci-dessous (qui ne recalcule
            # next_run_at que pour enabled = 1).
            db.execute("UPDATE routines SET enabled = 0")

        rows = db.query(
            "SELECT * FROM routines WHERE enabled = 1 AND next_run_at IS NULL"
        )
        if rows:
            reference = _as_time(now)
            for row in rows:
                frequency, interval = _schedule_of_row(row)
                try:
                    next_run = compute_next_run(
                        reference,
                        frequency,
                        interval,
                        hour=int(_raw(row, "at_hour", 0) or 0),
                        minute=int(_raw(row, "at_minute", 0) or 0),
                        weekday=int(_raw(row, "weekday", 0) or 0),
                    )
                except RoutineError:
                    next_run = compute_next_run(reference, DEFAULT_FREQUENCY, None)
                db.execute(
                    "UPDATE routines SET next_run_at = ? WHERE id = ?",
                    (next_run, row["id"]),
                )


# ---------------------------------------------------------------- validation
def _validate_name(value: Any) -> str:
    if not isinstance(value, str):
        raise RoutineError("Nom requis (texte).")
    cleaned = value.strip()
    if not cleaned:
        raise RoutineError("Nom requis.")
    if len(cleaned) > MAX_NAME:
        raise RoutineError(
            "Nom trop long (%d caractères maximum)." % MAX_NAME
        )
    if any(ord(char) < 32 for char in cleaned):
        raise RoutineError("Nom invalide.")
    return cleaned


def _validate_objective(value: Any) -> str:
    if not isinstance(value, str):
        raise RoutineError("Objectif requis (texte).")
    cleaned = value.strip()
    if not cleaned:
        raise RoutineError("Objectif requis.")
    if len(cleaned) > MAX_OBJECTIVE:
        raise RoutineError(
            "Objectif trop long (%d caractères maximum)." % MAX_OBJECTIVE
        )
    if "\x00" in cleaned:
        raise RoutineError("Objectif invalide.")
    return cleaned


def _parse_enabled(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and value in (0, 1):
        return bool(value)
    raise RoutineError("Valeur enabled invalide (booléen attendu).")


def _parse_int_range(
    value: Any,
    label: str,
    low: int,
    high: int,
    *,
    default: Optional[int] = None,
) -> int:
    if value is None:
        if default is None:
            raise RoutineError("%s requis." % label)
        return default
    if isinstance(value, bool) or not isinstance(value, int):
        raise RoutineError("%s doit être un entier." % label)
    if value < low or value > high:
        raise RoutineError(
            "%s hors bornes (%d à %d)." % (label, low, high)
        )
    return value


def _normalize_frequency(
    frequency: Any, interval_minutes: Any
) -> tuple[str, Optional[int]]:
    if frequency is None or (
        isinstance(frequency, str) and not frequency.strip()
    ):
        freq = "interval" if interval_minutes is not None else DEFAULT_FREQUENCY
    elif isinstance(frequency, str):
        freq = frequency.strip().lower()
    else:
        raise RoutineError("Fréquence invalide.")
    if freq not in FREQUENCIES:
        raise RoutineError(
            "Fréquence invalide (hourly, daily, weekly ou interval)."
        )
    if freq == "interval":
        if interval_minutes is None:
            raise RoutineError(
                "interval_minutes requis pour frequency=interval."
            )
        if isinstance(interval_minutes, bool) or not isinstance(
            interval_minutes, int
        ):
            raise RoutineError("interval_minutes doit être un entier.")
        if (
            interval_minutes < MIN_INTERVAL_MINUTES
            or interval_minutes > MAX_INTERVAL_MINUTES
        ):
            raise RoutineError(
                "interval_minutes hors bornes (%d à %d)."
                % (MIN_INTERVAL_MINUTES, MAX_INTERVAL_MINUTES)
            )
        return "interval", int(interval_minutes)
    if interval_minutes is not None:
        raise RoutineError(
            "interval_minutes n'est valide qu'avec frequency=interval."
        )
    return freq, None


def _as_time(value: Any) -> float:
    if value is None:
        return time.time()
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RoutineError("Horodatage invalide.")
    timestamp = float(value)
    if not math.isfinite(timestamp):
        raise RoutineError("Horodatage invalide.")
    return timestamp


# ------------------------------------------------------- calcul d'échéance
def compute_next_run(
    now: float,
    frequency: str = DEFAULT_FREQUENCY,
    interval_minutes: Optional[int] = None,
    *,
    hour: int = 0,
    minute: int = 0,
    weekday: int = 0,
) -> float:
    """Calculer la prochaine échéance strictement postérieure à ``now``.

    Heure locale naïve (``datetime.fromtimestamp``), sans dépendance
    externe :

    - ``hourly`` : chaque heure à la minute ``minute`` ;
    - ``daily`` : chaque jour à ``hour:minute`` ;
    - ``weekly`` : chaque semaine le jour ``weekday`` (0=lundi) à
      ``hour:minute`` ;
    - ``interval`` : ``now + interval_minutes * 60``.

    Limite assumée : aucun fuseau horaire ni changement d'heure (DST) n'est
    géré. Le calcul utilise l'heure locale naïve de la machine ; lors d'un
    passage heure d'été/hiver, l'échéance peut être décalée d'une heure ou
    tomber sur une heure locale inexistante/ambiguë. Pour un besoin fiable
    multi-fuseaux, il faudra passer une timezone explicite (``zoneinfo``).
    """
    base = _as_time(now)
    freq, interval = _normalize_frequency(frequency, interval_minutes)
    at_hour = _parse_int_range(hour, "hour", MIN_HOUR, MAX_HOUR, default=0)
    at_minute = _parse_int_range(
        minute, "minute", MIN_MINUTE, MAX_MINUTE, default=0
    )
    at_weekday = _parse_int_range(
        weekday, "weekday", MIN_WEEKDAY, MAX_WEEKDAY, default=0
    )

    if freq == "interval":
        return base + float(interval) * 60.0

    # Heure locale naïve : pas de tzinfo ni de gestion DST (voir docstring).
    local = dt.datetime.fromtimestamp(base)
    if freq == "hourly":
        candidate = local.replace(
            minute=at_minute, second=0, microsecond=0
        )
        if candidate.timestamp() <= base:
            candidate += dt.timedelta(hours=1)
        return candidate.timestamp()
    if freq == "daily":
        candidate = local.replace(
            hour=at_hour,
            minute=at_minute,
            second=0,
            microsecond=0,
        )
        if candidate.timestamp() <= base:
            candidate += dt.timedelta(days=1)
        return candidate.timestamp()
    # weekly
    days_ahead = (at_weekday - local.weekday()) % 7
    target_date = (local + dt.timedelta(days=days_ahead)).date()
    candidate = dt.datetime.combine(target_date, dt.time(at_hour, at_minute))
    if candidate.timestamp() <= base:
        candidate += dt.timedelta(days=7)
    return candidate.timestamp()


# --------------------------------------------------------------- sérialisation
def serialize_row(row: Any) -> dict[str, Any]:
    """Convertir une ligne SQLite en dictionnaire JSON stable."""
    enabled = bool(_raw(row, "enabled", 0))
    last_run = _raw(row, "last_run_at")
    next_run = _raw(row, "next_run_at")
    interval = _raw(row, "interval_minutes")
    created_at = _raw(row, "created_at", 0.0)
    return {
        "id": str(_raw(row, "id", "")),
        "name": str(_raw(row, "name", "")),
        "objective": str(_raw(row, "objective", "")),
        "created_by": _raw(row, "created_by"),
        "created_at": float(created_at) if created_at is not None else 0.0,
        "last_run_at": float(last_run) if last_run is not None else None,
        "enabled": enabled,
        "frequency": str(_raw(row, "frequency", DEFAULT_FREQUENCY) or DEFAULT_FREQUENCY),
        "interval_minutes": int(interval) if interval is not None else None,
        "hour": int(_raw(row, "at_hour", 0) or 0),
        "minute": int(_raw(row, "at_minute", 0) or 0),
        "weekday": int(_raw(row, "weekday", 0) or 0),
        "next_run_at": float(next_run) if next_run is not None else None,
    }


def _fetch(db: store_module.Store, routine_id: Any) -> dict[str, Any]:
    row = db.query_one(
        "SELECT * FROM routines WHERE id = ?", (str(routine_id or ""),)
    )
    if row is None:
        raise RoutineNotFound("Routine inconnue.")
    return serialize_row(row)


# ------------------------------------------------------------------- CRUD
def create(
    name: Any,
    objective: Any,
    *,
    frequency: Any = DEFAULT_FREQUENCY,
    interval_minutes: Any = None,
    enabled: Any = True,
    created_by: Optional[str] = None,
    hour: Any = None,
    minute: Any = None,
    weekday: Any = None,
    now: Optional[float] = None,
    store: Optional[store_module.Store] = None,
) -> dict[str, Any]:
    """Créer une routine validée et calculer sa première échéance."""
    db = _store(store)
    ensure_schema(db)
    now_ts = _as_time(now)
    clean_name = _validate_name(name)
    clean_objective = _validate_objective(objective)
    freq, interval = _normalize_frequency(frequency, interval_minutes)
    enabled_bool = _parse_enabled(enabled)
    if created_by is not None:
        if not isinstance(created_by, str) or len(created_by) > 80:
            raise RoutineError("Auteur invalide.")

    # Valeurs par défaut en heure locale naïve (pas de gestion DST/fuseau).
    local = dt.datetime.fromtimestamp(now_ts)
    if freq == "interval":
        at_hour = _parse_int_range(
            hour, "hour", MIN_HOUR, MAX_HOUR, default=0
        )
        at_minute = _parse_int_range(
            minute, "minute", MIN_MINUTE, MAX_MINUTE, default=0
        )
        at_weekday = _parse_int_range(
            weekday, "weekday", MIN_WEEKDAY, MAX_WEEKDAY, default=local.weekday()
        )
    elif freq == "hourly":
        at_hour = _parse_int_range(
            hour, "hour", MIN_HOUR, MAX_HOUR, default=0
        )
        at_minute = _parse_int_range(
            minute, "minute", MIN_MINUTE, MAX_MINUTE, default=local.minute
        )
        at_weekday = _parse_int_range(
            weekday, "weekday", MIN_WEEKDAY, MAX_WEEKDAY, default=local.weekday()
        )
    else:
        at_hour = _parse_int_range(
            hour, "hour", MIN_HOUR, MAX_HOUR, default=local.hour
        )
        minute_default = 0 if hour is not None else local.minute
        at_minute = _parse_int_range(
            minute, "minute", MIN_MINUTE, MAX_MINUTE, default=minute_default
        )
        at_weekday = _parse_int_range(
            weekday,
            "weekday",
            MIN_WEEKDAY,
            MAX_WEEKDAY,
            default=local.weekday(),
        )

    next_run = (
        compute_next_run(
            now_ts,
            freq,
            interval,
            hour=at_hour,
            minute=at_minute,
            weekday=at_weekday,
        )
        if enabled_bool
        else None
    )
    routine_id = secrets.token_hex(8)
    while db.query_one(
        "SELECT 1 FROM routines WHERE id = ?", (routine_id,)
    ) is not None:  # pragma: no cover - collision improbable
        routine_id = secrets.token_hex(8)

    db.execute(
        "INSERT INTO routines "
        "(id, name, objective, created_by, created_at, last_run_at, enabled, "
        "frequency, interval_minutes, at_hour, at_minute, weekday, next_run_at) "
        "VALUES (?, ?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)",
        (
            routine_id,
            clean_name,
            clean_objective,
            created_by,
            now_ts,
            int(enabled_bool),
            freq,
            interval,
            at_hour,
            at_minute,
            at_weekday,
            next_run,
        ),
    )
    return _fetch(db, routine_id)


def update(
    routine_id: Any,
    *,
    name: Any = _UNSET,
    objective: Any = _UNSET,
    frequency: Any = _UNSET,
    interval_minutes: Any = _UNSET,
    enabled: Any = _UNSET,
    hour: Any = _UNSET,
    minute: Any = _UNSET,
    weekday: Any = _UNSET,
    now: Optional[float] = None,
    store: Optional[store_module.Store] = None,
) -> dict[str, Any]:
    """Modifier partiellement une routine et recalculer l'échéance si besoin."""
    db = _store(store)
    ensure_schema(db)
    existing = _fetch(db, routine_id)
    now_ts = _as_time(now)

    if all(
        value is _UNSET
        for value in (
            name,
            objective,
            frequency,
            interval_minutes,
            enabled,
            hour,
            minute,
            weekday,
        )
    ):
        raise RoutineError("Aucune modification.")

    updates: dict[str, Any] = {}
    if name is not _UNSET:
        updates["name"] = _validate_name(name)
    if objective is not _UNSET:
        updates["objective"] = _validate_objective(objective)

    old_frequency = str(existing["frequency"] or DEFAULT_FREQUENCY)
    old_interval = existing["interval_minutes"]
    new_frequency = old_frequency
    new_interval = old_interval
    schedule_changed = False
    if frequency is not _UNSET or interval_minutes is not _UNSET:
        if frequency is _UNSET:
            if interval_minutes is None:
                if old_frequency == "interval":
                    raise RoutineError(
                        "interval_minutes requis pour frequency=interval."
                    )
                new_frequency, new_interval = old_frequency, None
            else:
                new_frequency, new_interval = _normalize_frequency(
                    "interval", interval_minutes
                )
        else:
            raw_interval = (
                interval_minutes if interval_minutes is not _UNSET else None
            )
            if (
                isinstance(frequency, str)
                and frequency.strip().lower() == "interval"
                and interval_minutes is _UNSET
                and old_frequency == "interval"
                and old_interval is not None
            ):
                raw_interval = old_interval
            new_frequency, new_interval = _normalize_frequency(
                frequency, raw_interval
            )
        if (
            new_frequency != old_frequency
            or new_interval != old_interval
        ):
            schedule_changed = True
        updates["frequency"] = new_frequency
        updates["interval_minutes"] = new_interval

    old_hour = int(existing["hour"])
    old_minute = int(existing["minute"])
    old_weekday = int(existing["weekday"])
    new_hour, new_minute, new_weekday = old_hour, old_minute, old_weekday
    if hour is not _UNSET:
        new_hour = _parse_int_range(hour, "hour", MIN_HOUR, MAX_HOUR)
        updates["at_hour"] = new_hour
        schedule_changed = True
    if minute is not _UNSET:
        new_minute = _parse_int_range(
            minute, "minute", MIN_MINUTE, MAX_MINUTE
        )
        updates["at_minute"] = new_minute
        schedule_changed = True
    if weekday is not _UNSET:
        new_weekday = _parse_int_range(
            weekday, "weekday", MIN_WEEKDAY, MAX_WEEKDAY
        )
        updates["weekday"] = new_weekday
        schedule_changed = True

    old_enabled = bool(existing["enabled"])
    new_enabled = old_enabled
    if enabled is not _UNSET:
        new_enabled = _parse_enabled(enabled)
        if new_enabled != old_enabled:
            updates["enabled"] = int(new_enabled)
            schedule_changed = True

    if new_enabled:
        if (
            schedule_changed
            or not old_enabled
            or existing["next_run_at"] is None
        ):
            updates["next_run_at"] = compute_next_run(
                now_ts,
                new_frequency,
                new_interval,
                hour=new_hour,
                minute=new_minute,
                weekday=new_weekday,
            )
    else:
        updates["next_run_at"] = None

    if updates:
        assignments = ", ".join("%s = ?" % key for key in updates)
        params = [*updates.values(), str(routine_id or "")]
        db.execute(
            "UPDATE routines SET %s WHERE id = ?" % assignments, params
        )
    return _fetch(db, routine_id)


def toggle(
    routine_id: Any,
    *,
    enabled: Any = None,
    now: Optional[float] = None,
    store: Optional[store_module.Store] = None,
) -> dict[str, Any]:
    """Activer/pauser une routine (bascule si ``enabled`` est omis)."""
    db = _store(store)
    ensure_schema(db)
    existing = _fetch(db, routine_id)
    target = (
        not bool(existing["enabled"])
        if enabled is None
        else _parse_enabled(enabled)
    )
    return update(routine_id, enabled=target, now=now, store=db)


def delete(
    routine_id: Any,
    store: Optional[store_module.Store] = None,
) -> bool:
    """Supprimer une routine ; retourne True si une ligne a été supprimée."""
    db = _store(store)
    ensure_schema(db)
    cursor = db.execute(
        "DELETE FROM routines WHERE id = ?", (str(routine_id or ""),)
    )
    return bool(cursor.rowcount)


def get(
    routine_id: Any,
    store: Optional[store_module.Store] = None,
) -> Optional[dict[str, Any]]:
    """Lire une routine par identifiant (None si absente)."""
    db = _store(store)
    ensure_schema(db)
    row = db.query_one(
        "SELECT * FROM routines WHERE id = ?", (str(routine_id or ""),)
    )
    return serialize_row(row) if row is not None else None


def list_routines(
    store: Optional[store_module.Store] = None,
    *,
    created_by: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Lister les routines (plus récentes d'abord).

    Avec ``created_by``, ne retourne que les routines de ce compte (filtrage
    de propriété côté Companion) ; sans, retourne toutes les routines.
    """
    db = _store(store)
    ensure_schema(db)
    if created_by is None:
        rows = db.query(
            "SELECT * FROM routines ORDER BY created_at DESC, id ASC"
        )
    else:
        rows = db.query(
            "SELECT * FROM routines WHERE created_by = ? "
            "ORDER BY created_at DESC, id ASC",
            (str(created_by),),
        )
    return [serialize_row(row) for row in rows]


# ------------------------------------------------------------ planification
def due_routines(
    now: Optional[float] = None,
    store: Optional[store_module.Store] = None,
    *,
    limit: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Routines actives dont l'échéance est atteinte à ``now``."""
    db = _store(store)
    ensure_schema(db)
    reference = _as_time(now)
    sql = (
        "SELECT * FROM routines "
        "WHERE enabled = 1 AND next_run_at IS NOT NULL AND next_run_at <= ? "
        "ORDER BY next_run_at ASC, created_at ASC"
    )
    params: tuple[Any, ...] = (reference,)
    if limit is not None:
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise RoutineError("limit doit être un entier positif.")
        sql += " LIMIT ?"
        params = (reference, limit)
    rows = db.query(sql, params)
    return [serialize_row(row) for row in rows]


def mark_run(
    routine_id: Any,
    now: Optional[float] = None,
    store: Optional[store_module.Store] = None,
) -> dict[str, Any]:
    """Enregistrer une exécution et avancer ``next_run_at``."""
    db = _store(store)
    ensure_schema(db)
    existing = _fetch(db, routine_id)
    now_ts = _as_time(now)
    frequency, interval = _schedule_of_row(existing)
    if existing["enabled"]:
        next_run = compute_next_run(
            now_ts,
            frequency,
            interval,
            hour=int(existing["hour"]),
            minute=int(existing["minute"]),
            weekday=int(existing["weekday"]),
        )
    else:
        next_run = None
    db.execute(
        "UPDATE routines SET last_run_at = ?, next_run_at = ? WHERE id = ?",
        (now_ts, next_run, str(routine_id or "")),
    )
    return _fetch(db, routine_id)


def run_routine(
    routine_id: Any,
    *,
    now: Optional[float] = None,
    launcher: Optional[Callable[[dict[str, Any]], Any]] = None,
    store: Optional[store_module.Store] = None,
) -> dict[str, Any]:
    """Déclencher une routine sans thread ni réseau propre.

    - avec ``launcher`` : appelle-le avec la routine, puis marque
      l'exécution (``status="launched"``) ;
    - sans ``launcher`` : aucun exécuteur n'est disponible, l'exécution est
      seulement enregistrée dans ``last_run_at`` et ``next_run_at`` avance
      (``status="recorded"``, ``executed=False``).
    """
    db = _store(store)
    ensure_schema(db)
    routine = _fetch(db, routine_id)
    if not routine["enabled"]:
        raise RoutineError("Routine désactivée.")
    now_ts = _as_time(now)
    if launcher is None:
        updated = mark_run(routine_id, now_ts, db)
        return {
            "status": "recorded",
            "executed": False,
            "routine": updated,
            "message": (
                "Aucun exécuteur disponible : exécution enregistrée "
                "sans lancement."
            ),
        }
    if not callable(launcher):
        raise RoutineError("Exécuteur invalide.")
    result = launcher(dict(routine))
    updated = mark_run(routine_id, now_ts, db)
    return {
        "status": "launched",
        "executed": True,
        "routine": updated,
        "result": result,
    }


def run_due(
    now: Optional[float] = None,
    launcher: Optional[Callable[[dict[str, Any]], Any]] = None,
    store: Optional[store_module.Store] = None,
    *,
    limit: Optional[int] = None,
) -> dict[str, Any]:
    """Traiter les routines échues (point d'entrée pour un cron externe)."""
    db = _store(store)
    ensure_schema(db)
    reference = _as_time(now)
    rows = due_routines(reference, db, limit=limit)
    counts: dict[str, int] = {
        "due": len(rows),
        "launched": 0,
        "recorded": 0,
        "failed": 0,
    }
    results: list[dict[str, Any]] = []
    for routine in rows:
        try:
            outcome = run_routine(
                routine["id"], now=reference, launcher=launcher, store=db
            )
            status = str(outcome["status"])
            counts[status] = counts.get(status, 0) + 1
            results.append(
                {
                    "id": routine["id"],
                    "status": status,
                    "routine": outcome.get("routine"),
                }
            )
        except Exception as exc:  # noqa: BLE001 - un échec n'arrête pas les autres
            counts["failed"] += 1
            results.append(
                {
                    "id": routine["id"],
                    "status": "error",
                    "error": type(exc).__name__,
                }
            )
    return {"now": reference, **counts, "results": results}


# Alias pratiques (le prompt de conception parle de create/update/toggle/list).
create_routine = create
update_routine = update
toggle_routine = toggle
delete_routine = delete
get_routine = get
list = list_routines
next_due = compute_next_run
next_run = compute_next_run
next_run_at = compute_next_run
next_occurrence = compute_next_run

__all__ = [
    "DEFAULT_FREQUENCY",
    "FREQUENCIES",
    "MAX_INTERVAL_MINUTES",
    "MAX_NAME",
    "MAX_OBJECTIVE",
    "MIN_INTERVAL_MINUTES",
    "RoutineError",
    "RoutineNotFound",
    "compute_next_run",
    "create",
    "create_routine",
    "delete",
    "delete_routine",
    "due_routines",
    "ensure_schema",
    "get",
    "get_routine",
    "list",
    "list_routines",
    "mark_run",
    "next_due",
    "next_occurrence",
    "next_run",
    "next_run_at",
    "run_due",
    "run_routine",
    "serialize_row",
    "toggle",
    "toggle_routine",
    "update",
    "update_routine",
]
