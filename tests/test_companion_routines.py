"""Tests du planificateur de routines du Companion.

Aucun réseau : les tests utilisent une base SQLite temporaire, un serveur
Companion sur 127.0.0.1 et des exécuteurs factices. Le calcul d'échéance est
en heure locale simple, sans dépendance externe.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from app.interface.companion import auth, plans, routines
from app.interface.companion import server as companion
from app.interface.companion import store as store_module
from app.interface.companion.miles_client import MilesError
from tests.companion_test_support import CompanionStoreCase, CompanionTestServer


def _local_ts(
    year: int,
    month: int,
    day: int,
    hour: int = 0,
    minute: int = 0,
    second: int = 0,
) -> float:
    return dt.datetime(year, month, day, hour, minute, second).timestamp()


class ComputeNextRunTest(unittest.TestCase):
    """Calcul pur des échéances en heure locale."""

    def test_interval_ajoute_les_minutes(self) -> None:
        base = 1_700_000_000.0
        self.assertEqual(
            routines.compute_next_run(base, "interval", 15), base + 900.0
        )
        self.assertEqual(
            routines.compute_next_run(base, "interval", 10080), base + 604800.0
        )

    def test_hourly_est_strictement_future(self) -> None:
        base = _local_ts(2026, 3, 10, 14, 30, 0)  # mardi
        self.assertEqual(
            routines.compute_next_run(base, "hourly", minute=0),
            _local_ts(2026, 3, 10, 15, 0, 0),
        )
        # À l'heure pile et minute demandée déjà atteinte : heure suivante.
        self.assertEqual(
            routines.compute_next_run(base, "hourly", minute=30),
            _local_ts(2026, 3, 10, 15, 30, 0),
        )

    def test_daily_respecte_l_heure_locale(self) -> None:
        base = _local_ts(2026, 3, 10, 8, 0, 0)
        self.assertEqual(
            routines.compute_next_run(base, "daily", hour=9, minute=0),
            _local_ts(2026, 3, 10, 9, 0, 0),
        )
        apres = _local_ts(2026, 3, 10, 14, 30, 0)
        self.assertEqual(
            routines.compute_next_run(apres, "daily", hour=9, minute=0),
            _local_ts(2026, 3, 11, 9, 0, 0),
        )
        # Égalité exacte : la prochaine échéance est le lendemain.
        pile = _local_ts(2026, 3, 10, 9, 0, 0)
        self.assertEqual(
            routines.compute_next_run(pile, "daily", hour=9, minute=0),
            _local_ts(2026, 3, 11, 9, 0, 0),
        )

    def test_weekly_respecte_le_jour_local(self) -> None:
        mardi = _local_ts(2026, 3, 10, 14, 30, 0)
        # Lundi 16 mars 2026, 08:15 (0 = lundi).
        self.assertEqual(
            routines.compute_next_run(
                mardi, "weekly", hour=8, minute=15, weekday=0
            ),
            _local_ts(2026, 3, 16, 8, 15, 0),
        )
        lundi_avant = _local_ts(2026, 3, 9, 7, 0, 0)
        self.assertEqual(
            routines.compute_next_run(
                lundi_avant, "weekly", hour=8, minute=0, weekday=0
            ),
            _local_ts(2026, 3, 9, 8, 0, 0),
        )
        lundi_apres = _local_ts(2026, 3, 9, 9, 0, 0)
        self.assertEqual(
            routines.compute_next_run(
                lundi_apres, "weekly", hour=8, minute=0, weekday=0
            ),
            _local_ts(2026, 3, 16, 8, 0, 0),
        )

    def test_frequence_et_bornes_invalides(self) -> None:
        base = 1_700_000_000.0
        for args in (
            (base, "yearly", None),
            (base, "daily", 15),
            (base, "interval", 0),
            (base, "interval", 10081),
            (base, "interval", None),
            (base, "interval", True),
            (base, "interval", "15"),
        ):
            with self.subTest(args=args):
                with self.assertRaises(routines.RoutineError):
                    routines.compute_next_run(*args)
        with self.assertRaises(routines.RoutineError):
            routines.compute_next_run(base, "daily", hour=24)
        with self.assertRaises(routines.RoutineError):
            routines.compute_next_run(base, "daily", minute=60)
        with self.assertRaises(routines.RoutineError):
            routines.compute_next_run(base, "weekly", weekday=7)
        with self.assertRaises(routines.RoutineError):
            routines.compute_next_run(base, "daily", hour=True)

    def test_alias_public(self) -> None:
        base = 1_700_000_000.0
        self.assertEqual(
            routines.next_run_at(base, "interval", 5),
            routines.compute_next_run(base, "interval", 5),
        )


class RoutineCrudTest(CompanionStoreCase):
    """CRUD, validation, migration et planification en base temporaire."""

    def setUp(self) -> None:
        super().setUp()
        self.now = _local_ts(2026, 3, 10, 14, 30, 0)

    def test_creation_daily_calcule_la_prochaine_echeance(self) -> None:
        account = auth.create_account(
            "routine_owner", "MotDePasseTest123!", role="user", store=self.store
        )
        created = routines.create(
            "  Résumé matin  ",
            "  Résumer mes messages  ",
            created_by=account["id"],
            now=self.now,
            store=self.store,
        )
        self.assertRegex(created["id"], r"^[a-f0-9]{16}$")
        self.assertEqual(created["name"], "Résumé matin")
        self.assertEqual(created["objective"], "Résumer mes messages")
        self.assertEqual(created["created_by"], account["id"])
        self.assertTrue(created["enabled"])
        self.assertEqual(created["frequency"], "daily")
        self.assertEqual(created["hour"], 14)
        self.assertEqual(created["minute"], 30)
        self.assertEqual(created["interval_minutes"], None)
        self.assertEqual(created["last_run_at"], None)
        self.assertEqual(
            created["next_run_at"],
            _local_ts(2026, 3, 11, 14, 30, 0),
        )

    def test_creation_intervalle_desactive_puis_toggle(self) -> None:
        created = routines.create(
            "Veille",
            "Surveiller la boîte",
            frequency="interval",
            interval_minutes=30,
            enabled=False,
            now=self.now,
            store=self.store,
        )
        self.assertFalse(created["enabled"])
        self.assertIsNone(created["next_run_at"])
        self.assertEqual(created["interval_minutes"], 30)

        active = routines.toggle(
            created["id"], now=self.now + 10, store=self.store
        )
        self.assertTrue(active["enabled"])
        self.assertEqual(active["next_run_at"], self.now + 10 + 1800)
        # Le toggle sans valeur refait bascule.
        paused = routines.toggle(
            created["id"], now=self.now + 20, store=self.store
        )
        self.assertFalse(paused["enabled"])
        self.assertIsNone(paused["next_run_at"])

    def test_creation_weekly_et_hourly(self) -> None:
        weekly = routines.create(
            "Bilan",
            "Bilan hebdomadaire",
            frequency="weekly",
            weekday=0,
            hour=8,
            minute=15,
            now=self.now,
            store=self.store,
        )
        self.assertEqual(weekly["frequency"], "weekly")
        self.assertEqual(weekly["weekday"], 0)
        self.assertEqual(
            weekly["next_run_at"], _local_ts(2026, 3, 16, 8, 15, 0)
        )
        hourly = routines.create(
            "Pouls",
            "Vérifier l'état",
            frequency="hourly",
            minute=5,
            now=self.now,
            store=self.store,
        )
        self.assertEqual(
            hourly["next_run_at"], _local_ts(2026, 3, 10, 15, 5, 0)
        )

    def test_validation_stricte_des_entrees(self) -> None:
        cas = [
            {"name": "", "objective": "ok"},
            {"name": "   ", "objective": "ok"},
            {"name": 12, "objective": "ok"},
            {"name": "x" * 81, "objective": "ok"},
            {"name": "ok", "objective": ""},
            {"name": "ok", "objective": 42},
            {"name": "ok", "objective": "x" * 2001},
            {"name": "ok", "objective": "ok", "frequency": "yearly"},
            {"name": "ok", "objective": "ok", "frequency": "interval"},
            {
                "name": "ok",
                "objective": "ok",
                "frequency": "interval",
                "interval_minutes": 0,
            },
            {
                "name": "ok",
                "objective": "ok",
                "frequency": "interval",
                "interval_minutes": 10081,
            },
            {
                "name": "ok",
                "objective": "ok",
                "frequency": "interval",
                "interval_minutes": True,
            },
            {
                "name": "ok",
                "objective": "ok",
                "frequency": "daily",
                "interval_minutes": 15,
            },
            {"name": "ok", "objective": "ok", "enabled": "oui"},
            {"name": "ok", "objective": "ok", "hour": 24},
            {"name": "ok", "objective": "ok", "minute": 60},
            {"name": "ok", "objective": "ok", "weekday": 7},
            {"name": "ok", "objective": "ok", "created_by": 123},
        ]
        for kwargs in cas:
            with self.subTest(kwargs=kwargs):
                params = dict(kwargs)
                name = params.pop("name")
                objective = params.pop("objective")
                with self.assertRaises(routines.RoutineError):
                    routines.create(
                        name, objective, now=self.now, store=self.store, **params
                    )
        self.assertEqual(routines.list_routines(store=self.store), [])

    def test_modification_et_recalcul(self) -> None:
        created = routines.create(
            "Routine",
            "Objectif initial",
            frequency="interval",
            interval_minutes=10,
            now=self.now,
            store=self.store,
        )
        initial_next = created["next_run_at"]
        renamed = routines.update(
            created["id"],
            name="Routine renommée",
            objective="Objectif modifié",
            now=self.now + 5,
            store=self.store,
        )
        self.assertEqual(renamed["name"], "Routine renommée")
        self.assertEqual(renamed["objective"], "Objectif modifié")
        self.assertEqual(renamed["next_run_at"], initial_next)

        daily = routines.update(
            created["id"],
            frequency="daily",
            hour=7,
            minute=0,
            now=self.now,
            store=self.store,
        )
        self.assertEqual(daily["frequency"], "daily")
        self.assertEqual(daily["interval_minutes"], None)
        self.assertEqual(
            daily["next_run_at"], _local_ts(2026, 3, 11, 7, 0, 0)
        )

        with self.assertRaises(routines.RoutineError):
            routines.update(created["id"], store=self.store)
        with self.assertRaises(routines.RoutineNotFound):
            routines.update("deadbeefdeadbeef", name="X", store=self.store)
        with self.assertRaises(routines.RoutineError):
            routines.update(
                created["id"],
                frequency="interval",
                interval_minutes=0,
                store=self.store,
            )

    def test_liste_due_mark_run(self) -> None:
        due = routines.create(
            "Due",
            "À lancer",
            frequency="interval",
            interval_minutes=1,
            now=self.now,
            store=self.store,
        )
        not_due = routines.create(
            "Plus tard",
            "Pas encore",
            frequency="daily",
            hour=23,
            minute=59,
            now=self.now,
            store=self.store,
        )
        disabled = routines.create(
            "Pause",
            "Désactivée",
            frequency="interval",
            interval_minutes=1,
            enabled=False,
            now=self.now,
            store=self.store,
        )
        self.assertEqual(
            [r["id"] for r in routines.due_routines(self.now + 59, store=self.store)],
            [],
        )
        eligibles = routines.due_routines(self.now + 60, store=self.store)
        self.assertEqual([r["id"] for r in eligibles], [due["id"]])
        self.assertNotIn(not_due["id"], [r["id"] for r in eligibles])
        self.assertNotIn(disabled["id"], [r["id"] for r in eligibles])

        marked = routines.mark_run(
            due["id"], self.now + 60, store=self.store
        )
        self.assertEqual(marked["last_run_at"], self.now + 60)
        self.assertEqual(marked["next_run_at"], self.now + 120)
        self.assertEqual(
            routines.due_routines(self.now + 60, store=self.store), []
        )
        self.assertEqual(
            [r["id"] for r in routines.due_routines(self.now + 120, store=self.store)],
            [due["id"]],
        )
        with self.assertRaises(routines.RoutineNotFound):
            routines.mark_run("deadbeefdeadbeef", self.now, store=self.store)

        # Une routine désactivée ne reçoit pas de nouvelle échéance.
        paused = routines.toggle(due["id"], now=self.now + 120, store=self.store)
        self.assertIsNone(paused["next_run_at"])
        after = routines.mark_run(due["id"], self.now + 130, store=self.store)
        self.assertIsNone(after["next_run_at"])

    def test_run_routine_avec_et_sans_executeur(self) -> None:
        created = routines.create(
            "Test",
            "Tester le lancement",
            frequency="interval",
            interval_minutes=5,
            now=self.now,
            store=self.store,
        )
        appels: list[dict[str, object]] = []

        def launcher(routine: dict[str, object]) -> dict[str, object]:
            appels.append(routine)
            return {"mission_id": "m-1"}

        launched = routines.run_routine(
            created["id"],
            now=self.now + 30,
            launcher=launcher,
            store=self.store,
        )
        self.assertEqual(launched["status"], "launched")
        self.assertTrue(launched["executed"])
        self.assertEqual(launched["result"], {"mission_id": "m-1"})
        self.assertEqual(len(appels), 1)
        self.assertEqual(appels[0]["objective"], "Tester le lancement")
        self.assertEqual(launched["routine"]["last_run_at"], self.now + 30)
        self.assertEqual(launched["routine"]["next_run_at"], self.now + 330)

        recorded = routines.run_routine(
            created["id"], now=self.now + 60, store=self.store
        )
        self.assertEqual(recorded["status"], "recorded")
        self.assertFalse(recorded["executed"])
        self.assertEqual(recorded["routine"]["last_run_at"], self.now + 60)
        self.assertEqual(recorded["routine"]["next_run_at"], self.now + 360)

        routines.toggle(created["id"], enabled=False, store=self.store)
        with self.assertRaises(routines.RoutineError):
            routines.run_routine(created["id"], now=self.now, store=self.store)

    def test_run_due_traite_les_echeances_sans_arret_sur_erreur(self) -> None:
        first = routines.create(
            "Un",
            "Première",
            frequency="interval",
            interval_minutes=1,
            now=self.now,
            store=self.store,
        )
        second = routines.create(
            "Deux",
            "Deuxième",
            frequency="interval",
            interval_minutes=1,
            now=self.now,
            store=self.store,
        )

        def launcher(routine: dict[str, object]) -> str:
            if routine["id"] == first["id"]:
                raise RuntimeError("échec simulé")
            return "ok"

        summary = routines.run_due(
            self.now + 60, launcher=launcher, store=self.store
        )
        self.assertEqual(summary["due"], 2)
        self.assertEqual(summary["failed"], 1)
        self.assertEqual(summary["launched"], 1)
        # L'échec ne marque pas l'exécution : la routine reste due.
        self.assertEqual(
            [r["id"] for r in routines.due_routines(self.now + 60, store=self.store)],
            [first["id"]],
        )
        # La réussite a avancé la deuxième.
        self.assertEqual(
            routines.get(second["id"], store=self.store)["next_run_at"],
            self.now + 120,
        )

    def test_suppression_et_aliases(self) -> None:
        created = routines.create(
            "À supprimer",
            "Objectif",
            now=self.now,
            store=self.store,
        )
        self.assertIsNotNone(routines.get(created["id"], store=self.store))
        self.assertEqual(len(routines.list(store=self.store)), 1)
        self.assertTrue(routines.delete(created["id"], self.store))
        self.assertFalse(routines.delete(created["id"], self.store))
        self.assertIsNone(routines.get(created["id"], store=self.store))

    def test_liste_filtree_par_createur(self) -> None:
        account_a = auth.create_account(
            "filtre_a", "MotDePasseTest123!", store=self.store
        )
        account_b = auth.create_account(
            "filtre_b", "MotDePasseTest123!", store=self.store
        )
        routines.create(
            "A", "Objectif A", created_by=account_a["id"], now=self.now, store=self.store
        )
        routines.create(
            "B", "Objectif B", created_by=account_b["id"], now=self.now, store=self.store
        )
        routines.create(
            "Sans auteur", "Objectif", now=self.now, store=self.store
        )
        self.assertEqual(len(routines.list_routines(store=self.store)), 3)
        self.assertEqual(
            [r["name"] for r in routines.list_routines(store=self.store, created_by=account_a["id"])],
            ["A"],
        )
        self.assertEqual(
            [r["name"] for r in routines.list_routines(store=self.store, created_by=account_b["id"])],
            ["B"],
        )
        self.assertEqual(
            routines.list_routines(store=self.store, created_by="inconnu"), []
        )


class RoutineMigrationTest(unittest.TestCase):
    """Migration idempotente des schémas existants."""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.now = _local_ts(2026, 3, 10, 14, 30, 0)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def _columns(self, path: Path) -> set[str]:
        conn = sqlite3.connect(str(path))
        try:
            return {
                str(row[1])
                for row in conn.execute("PRAGMA table_info(routines)").fetchall()
            }
        finally:
            conn.close()

    def test_migration_depuis_ancien_schema_et_idempotence(self) -> None:
        path = self.tmp / "ancien.db"
        conn = sqlite3.connect(str(path))
        try:
            conn.execute(
                "CREATE TABLE routines ("
                "id TEXT PRIMARY KEY, name TEXT NOT NULL, objective TEXT NOT NULL, "
                "created_by TEXT, created_at REAL NOT NULL)"
            )
            conn.execute(
                "INSERT INTO routines (id, name, objective, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                ("abcdef0123456789", "Ancienne", "Objectif historique", None, 1000.0),
            )
            conn.commit()
        finally:
            conn.close()

        db = store_module.Store(path)
        try:
            routines.ensure_schema(db, now=self.now)
            routines.ensure_schema(db, now=self.now + 100)
            self.assertTrue(
                {
                    "frequency",
                    "interval_minutes",
                    "at_hour",
                    "at_minute",
                    "weekday",
                    "next_run_at",
                    "last_run_at",
                    "enabled",
                }.issubset(self._columns(path))
            )
            legacy = routines.get("abcdef0123456789", store=db)
            self.assertIsNotNone(legacy)
            assert legacy is not None
            self.assertFalse(legacy["enabled"])
            self.assertEqual(legacy["frequency"], "daily")
            self.assertEqual(legacy["interval_minutes"], None)
            self.assertIsNone(legacy["last_run_at"])
            self.assertIsNone(legacy["next_run_at"])

            # La base migrée accepte ensuite les créations normales.
            created = routines.create(
                "Nouvelle", "Objectif", now=self.now, store=db
            )
            self.assertTrue(created["enabled"])
            self.assertIsNotNone(created["next_run_at"])
        finally:
            db.close()

    def test_migration_ancien_schema_enabled_default_1_desactive_les_legacy(
        self,
    ) -> None:
        """Le VRAI ancien schéma de store.py (enabled DEFAULT 1) est migré."""
        path = self.tmp / "legacy-enabled.db"
        conn = sqlite3.connect(str(path))
        try:
            conn.execute(
                "CREATE TABLE routines ("
                "id TEXT PRIMARY KEY, name TEXT NOT NULL, objective TEXT NOT NULL, "
                "created_by TEXT REFERENCES accounts(id) ON DELETE SET NULL, "
                "created_at REAL NOT NULL, last_run_at REAL, "
                "enabled INTEGER NOT NULL DEFAULT 1)"
            )
            # Insertion sans préciser enabled : l'ancien DEFAULT 1 s'applique.
            conn.execute(
                "INSERT INTO routines (id, name, objective, created_by, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                ("aaaabbbbccccdddd", "Legacy active", "Objectif historique", None, 1000.0),
            )
            # Même une ligne historique explicitement à 1 est legacy (pas de
            # colonne frequency) : aucune routine d'avant le planificateur ne
            # doit rester active sans activation post-migration.
            conn.execute(
                "INSERT INTO routines "
                "(id, name, objective, created_by, created_at, enabled) "
                "VALUES (?, ?, ?, ?, ?, 1)",
                ("eeeeffff00001111", "Legacy explicite", "Objectif", None, 1001.0),
            )
            conn.commit()
            before = {
                str(row[0]): int(row[1])
                for row in conn.execute(
                    "SELECT id, enabled FROM routines"
                ).fetchall()
            }
            self.assertEqual(
                before,
                {"aaaabbbbccccdddd": 1, "eeeeffff00001111": 1},
            )
        finally:
            conn.close()

        db = store_module.Store(path)
        try:
            routines.ensure_schema(db, now=self.now)
            for routine_id in ("aaaabbbbccccdddd", "eeeeffff00001111"):
                legacy = routines.get(routine_id, store=db)
                assert legacy is not None
                self.assertFalse(legacy["enabled"])
                self.assertIsNone(legacy["next_run_at"])
                self.assertIsNone(legacy["last_run_at"])
                self.assertEqual(legacy["frequency"], "daily")
            self.assertEqual(
                routines.due_routines(self.now + 86400, store=db), []
            )

            # Une routine créée explicitement enabled=1 après la migration
            # reste active, y compris lors d'un ensure_schema ultérieur.
            created = routines.create(
                "Nouvelle explicite",
                "Objectif",
                enabled=1,
                now=self.now,
                store=db,
            )
            self.assertTrue(created["enabled"])
            self.assertIsNotNone(created["next_run_at"])
            routines.ensure_schema(db, now=self.now + 500)
            again = routines.get(created["id"], store=db)
            assert again is not None
            self.assertTrue(again["enabled"])
            self.assertEqual(again["next_run_at"], created["next_run_at"])
            self.assertEqual(
                [r["id"] for r in routines.due_routines(self.now + 86400, store=db)],
                [created["id"]],
            )
        finally:
            db.close()

    def test_backfill_des_routines_activees_sans_echeance(self) -> None:
        """Schéma déjà migré (frequency présent) : backfill puis idempotence."""
        path = self.tmp / "actif.db"
        conn = sqlite3.connect(str(path))
        try:
            conn.execute(
                "CREATE TABLE routines ("
                "id TEXT PRIMARY KEY, name TEXT NOT NULL, objective TEXT NOT NULL, "
                "created_by TEXT, created_at REAL NOT NULL, last_run_at REAL, "
                "enabled INTEGER NOT NULL DEFAULT 1, "
                "frequency TEXT NOT NULL DEFAULT 'daily', "
                "interval_minutes INTEGER, at_hour INTEGER NOT NULL DEFAULT 0, "
                "at_minute INTEGER NOT NULL DEFAULT 0, "
                "weekday INTEGER NOT NULL DEFAULT 0, next_run_at REAL)"
            )
            conn.execute(
                "INSERT INTO routines (id, name, objective, created_at, enabled) "
                "VALUES (?, ?, ?, ?, 1)",
                ("1111222233334444", "Active", "Objectif", 1000.0),
            )
            conn.commit()
        finally:
            conn.close()

        db = store_module.Store(path)
        try:
            routines.ensure_schema(db, now=self.now)
            row = routines.get("1111222233334444", store=db)
            assert row is not None
            self.assertTrue(row["enabled"])
            self.assertEqual(row["frequency"], "daily")
            self.assertEqual(row["next_run_at"], _local_ts(2026, 3, 11, 0, 0, 0))
            # Deuxième passage : l'échéance déjà calculée n'est pas écrasée.
            routines.ensure_schema(db, now=self.now + 500)
            again = routines.get("1111222233334444", store=db)
            assert again is not None
            self.assertEqual(again["next_run_at"], row["next_run_at"])
        finally:
            db.close()


class _UnavailableClient:
    available = False

    def request(self, *args, **kwargs):  # pragma: no cover - ne doit pas être appelé
        raise AssertionError("aucun appel réseau attendu")


class _FakeMilesClient:
    def __init__(self) -> None:
        self.available = True
        self.calls: list[tuple[str, str, dict[str, object]]] = []

    def request(self, method: str, path: str, payload: dict[str, object]):
        self.calls.append((method, path, payload))
        return 200, {"mission_id": "mission-42", "state": "created"}


class RoutineRoutesTest(CompanionStoreCase):
    """Routes HTTP Companion : auth, CSRF, audit, aucun réseau réel."""

    def setUp(self) -> None:
        super().setUp()
        self.admin_account = auth.create_account(
            "admin1", "mot-de-passe-admin1", role="admin", store=self.store
        )
        self.user1_account = auth.create_account(
            "user1", "mot-de-passe-user1", store=self.store
        )
        self.user2_account = auth.create_account(
            "user2", "mot-de-passe-user2", store=self.store
        )
        self.server = CompanionTestServer()
        self.addCleanup(self.server.close)

    def _login(self, username: str) -> str:
        result = self.server.login(username, "mot-de-passe-" + username)
        self.assertEqual(result["status"], 200, result["body"])
        return str(result["csrf"])

    def _create(self, csrf: str, **payload):
        body = {
            "name": "Routine test",
            "objective": "Objectif de test",
            "frequency": "interval",
            "interval_minutes": 15,
            "enabled": True,
        }
        body.update(payload)
        return self.server.request(
            "/api/companion/routines", method="POST", body=body, csrf=csrf
        )

    def test_auth_session_csrf_et_origine(self) -> None:
        self.assertEqual(
            self.server.request("/api/companion/routines")["status"], 401
        )
        csrf = self._login("admin1")
        sans_csrf = self.server.request(
            "/api/companion/routines",
            method="POST",
            body={"name": "X", "objective": "Y"},
        )
        self.assertEqual(sans_csrf["status"], 403)
        origine = self.server.request(
            "/api/companion/routines",
            method="POST",
            body={"name": "X", "objective": "Y"},
            csrf=csrf,
            origin="http://attaquant.example",
        )
        self.assertEqual(origine["status"], 403)

    def test_cycle_creation_liste_toggle_modification_suppression(self) -> None:
        csrf = self._login("admin1")
        created = self._create(csrf, name="Veille", interval_minutes=20)
        self.assertEqual(created["status"], 201, created["body"])
        routine = created["json"]["routine"]
        routine_id = created["json"]["id"]
        self.assertEqual(routine["id"], routine_id)
        self.assertEqual(routine["name"], "Veille")
        self.assertTrue(routine["enabled"])
        self.assertEqual(routine["frequency"], "interval")
        self.assertEqual(routine["interval_minutes"], 20)
        self.assertIsNotNone(routine["next_run_at"])
        self.assertIsNone(routine["last_run_at"])

        listed = self.server.request("/api/companion/routines")
        self.assertEqual(listed["status"], 200)
        entries = listed["json"]["routines"]
        self.assertEqual(len(entries), 1)
        for key in ("next_run_at", "enabled", "last_run_at", "frequency", "objective"):
            self.assertIn(key, entries[0])
        self.assertEqual(entries[0]["id"], routine_id)

        toggled = self.server.request(
            "/api/companion/routines/%s/toggle" % routine_id,
            method="POST",
            csrf=csrf,
        )
        self.assertEqual(toggled["status"], 200, toggled["body"])
        self.assertFalse(toggled["json"]["routine"]["enabled"])
        self.assertIsNone(toggled["json"]["routine"]["next_run_at"])
        retoggled = self.server.request(
            "/api/companion/routines/%s/toggle" % routine_id,
            method="POST",
            body={},
            csrf=csrf,
        )
        self.assertEqual(retoggled["status"], 200, retoggled["body"])
        self.assertTrue(retoggled["json"]["routine"]["enabled"])
        self.assertIsNotNone(retoggled["json"]["routine"]["next_run_at"])

        patched = self.server.request(
            "/api/companion/routines/%s" % routine_id,
            method="PATCH",
            body={
                "name": "Veille quotidienne",
                "frequency": "daily",
                "hour": 6,
                "minute": 45,
            },
            csrf=csrf,
        )
        self.assertEqual(patched["status"], 200, patched["body"])
        updated = patched["json"]["routine"]
        self.assertEqual(updated["name"], "Veille quotidienne")
        self.assertEqual(updated["frequency"], "daily")
        self.assertEqual(updated["hour"], 6)
        self.assertEqual(updated["minute"], 45)
        self.assertIsNone(updated["interval_minutes"])
        self.assertIsNotNone(updated["next_run_at"])

        via_post = self.server.request(
            "/api/companion/routines/%s/update" % routine_id,
            method="POST",
            body={"objective": "Nouvel objectif"},
            csrf=csrf,
        )
        self.assertEqual(via_post["status"], 200, via_post["body"])
        self.assertEqual(
            via_post["json"]["routine"]["objective"], "Nouvel objectif"
        )
        via_alias = self.server.request(
            "/api/companion/routines/%s" % routine_id,
            method="POST",
            body={"enabled": False},
            csrf=csrf,
        )
        self.assertEqual(via_alias["status"], 200, via_alias["body"])
        self.assertFalse(via_alias["json"]["routine"]["enabled"])

        deleted = self.server.request(
            "/api/companion/routines/%s" % routine_id,
            method="DELETE",
            csrf=csrf,
        )
        self.assertEqual(deleted["status"], 200, deleted["body"])
        self.assertEqual(
            self.server.request("/api/companion/routines")["json"]["routines"], []
        )
        again = self.server.request(
            "/api/companion/routines/%s" % routine_id,
            method="DELETE",
            csrf=csrf,
        )
        self.assertEqual(again["status"], 404)

    def test_validation_http(self) -> None:
        csrf = self._login("admin1")
        invalides = [
            {"objective": "Sans nom"},
            {"name": "x" * 81, "objective": "ok"},
            {"name": "ok", "objective": "x" * 2001},
            {"name": "ok", "objective": "ok", "frequency": "yearly"},
            {
                "name": "ok",
                "objective": "ok",
                "frequency": "interval",
                "interval_minutes": 0,
            },
            {
                "name": "ok",
                "objective": "ok",
                "frequency": "interval",
                "interval_minutes": 10081,
            },
            {
                "name": "ok",
                "objective": "ok",
                "frequency": "daily",
                "interval_minutes": 30,
            },
            {"name": "ok", "objective": "ok", "enabled": "oui"},
            {"name": "ok", "objective": "ok", "hour": 24},
        ]
        for payload in invalides:
            with self.subTest(payload=payload):
                result = self.server.request(
                    "/api/companion/routines",
                    method="POST",
                    body=payload,
                    csrf=csrf,
                )
                self.assertEqual(result["status"], 400, result["body"])
                self.assertIn("error", result["json"])
        self.assertEqual(
            self.server.request("/api/companion/routines")["json"]["routines"], []
        )

    def test_utilisateur_simple_modifie_toggle_et_supprime_la_sienne(
        self,
    ) -> None:
        csrf = self._login("user1")
        created = self._create(csrf, name="Routine utilisateur")
        self.assertEqual(created["status"], 201, created["body"])
        routine_id = created["json"]["id"]
        patched = self.server.request(
            "/api/companion/routines/%s" % routine_id,
            method="PATCH",
            body={"name": "Renommée"},
            csrf=csrf,
        )
        self.assertEqual(patched["status"], 200, patched["body"])
        toggled = self.server.request(
            "/api/companion/routines/%s/toggle" % routine_id,
            method="POST",
            csrf=csrf,
        )
        self.assertEqual(toggled["status"], 200, toggled["body"])
        # Le créateur peut supprimer sa propre routine.
        deleted = self.server.request(
            "/api/companion/routines/%s" % routine_id,
            method="DELETE",
            csrf=csrf,
        )
        self.assertEqual(deleted["status"], 200, deleted["body"])
        # CSRF obligatoire pour PATCH aussi.
        created2 = self._create(csrf, name="Routine utilisateur 2")
        routine_id2 = created2["json"]["id"]
        no_csrf = self.server.request(
            "/api/companion/routines/%s" % routine_id2,
            method="PATCH",
            body={"name": "Interdit"},
        )
        self.assertEqual(no_csrf["status"], 403)

    def test_get_filtre_et_droits_createur_ou_admin(self) -> None:
        csrf_a = self._login("user1")
        created_a = self._create(csrf_a, name="Routine A")
        self.assertEqual(created_a["status"], 201, created_a["body"])
        id_a = created_a["json"]["id"]

        csrf_b = self._login("user2")
        created_b = self._create(csrf_b, name="Routine B")
        self.assertEqual(created_b["status"], 201, created_b["body"])
        id_b = created_b["json"]["id"]

        csrf_admin = self._login("admin1")
        created_admin = self._create(csrf_admin, name="Routine admin")
        self.assertEqual(created_admin["status"], 201, created_admin["body"])
        id_admin = created_admin["json"]["id"]

        # GET filtré : chacun ne voit que ses routines, admin voit tout.
        csrf_a = self._login("user1")
        ids_a = [
            r["id"]
            for r in self.server.request("/api/companion/routines")["json"]["routines"]
        ]
        self.assertEqual(ids_a, [id_a])
        csrf_b = self._login("user2")
        ids_b = [
            r["id"]
            for r in self.server.request("/api/companion/routines")["json"]["routines"]
        ]
        self.assertEqual(ids_b, [id_b])
        csrf_admin = self._login("admin1")
        ids_admin = {
            r["id"]
            for r in self.server.request("/api/companion/routines")["json"]["routines"]
        }
        self.assertEqual(ids_admin, {id_a, id_b, id_admin})

        # A ne peut ni modifier, ni toggle, ni run, ni supprimer la routine de B.
        csrf_a = self._login("user1")
        for method, path, body in (
            ("PATCH", "/api/companion/routines/%s" % id_b, {"name": "Hack"}),
            ("POST", "/api/companion/routines/%s/update" % id_b, {"name": "Hack"}),
            ("POST", "/api/companion/routines/%s/toggle" % id_b, {}),
            ("POST", "/api/companion/routines/%s" % id_b, {"name": "Hack"}),
            ("POST", "/api/companion/routines/%s/run" % id_b, None),
            ("DELETE", "/api/companion/routines/%s" % id_b, None),
        ):
            with self.subTest(method=method, path=path):
                result = self.server.request(
                    path, method=method, body=body, csrf=csrf_a
                )
                self.assertEqual(result["status"], 403, result["body"])
        row_b = routines.get(id_b, store=self.store)
        assert row_b is not None
        self.assertTrue(row_b["enabled"])
        self.assertEqual(row_b["name"], "Routine B")
        self.assertIsNone(row_b["last_run_at"])

        # B peut modifier, toggle et supprimer la sienne.
        csrf_b = self._login("user2")
        patched_b = self.server.request(
            "/api/companion/routines/%s" % id_b,
            method="PATCH",
            body={"name": "B modifiée"},
            csrf=csrf_b,
        )
        self.assertEqual(patched_b["status"], 200, patched_b["body"])
        toggled_b = self.server.request(
            "/api/companion/routines/%s/toggle" % id_b,
            method="POST",
            body={},
            csrf=csrf_b,
        )
        self.assertEqual(toggled_b["status"], 200, toggled_b["body"])
        self.assertFalse(toggled_b["json"]["routine"]["enabled"])
        deleted_b = self.server.request(
            "/api/companion/routines/%s" % id_b,
            method="DELETE",
            csrf=csrf_b,
        )
        self.assertEqual(deleted_b["status"], 200, deleted_b["body"])

        # Admin peut modifier, toggle et supprimer la routine d'un autre.
        csrf_admin = self._login("admin1")
        patched_a = self.server.request(
            "/api/companion/routines/%s" % id_a,
            method="PATCH",
            body={"name": "A modifiée par admin"},
            csrf=csrf_admin,
        )
        self.assertEqual(patched_a["status"], 200, patched_a["body"])
        toggled_a = self.server.request(
            "/api/companion/routines/%s/toggle" % id_a,
            method="POST",
            body={},
            csrf=csrf_admin,
        )
        self.assertEqual(toggled_a["status"], 200, toggled_a["body"])
        self.assertFalse(toggled_a["json"]["routine"]["enabled"])
        deleted_a = self.server.request(
            "/api/companion/routines/%s" % id_a,
            method="DELETE",
            csrf=csrf_admin,
        )
        self.assertEqual(deleted_a["status"], 200, deleted_a["body"])
        self.assertIsNone(routines.get(id_a, store=self.store))

    def test_gate_requise_sur_patch_et_delete_routines(self) -> None:
        csrf = self._login("admin1")
        created = self._create(csrf, name="Gate")
        self.assertEqual(created["status"], 201, created["body"])
        routine_id = created["json"]["id"]
        for cookie in list(self.server.jar):
            if cookie.name == companion.COOKIE_GATE:
                self.server.jar.clear(cookie.domain, cookie.path, cookie.name)
        patched = self.server.request(
            "/api/companion/routines/%s" % routine_id,
            method="PATCH",
            body={"name": "Sans porte"},
            csrf=csrf,
        )
        self.assertEqual(patched["status"], 403, patched["body"])
        self.assertTrue(patched["json"].get("gate"))
        deleted = self.server.request(
            "/api/companion/routines/%s" % routine_id,
            method="DELETE",
            csrf=csrf,
        )
        self.assertEqual(deleted["status"], 403, deleted["body"])
        self.assertTrue(deleted["json"].get("gate"))
        # La routine est restée intacte.
        row = routines.get(routine_id, store=self.store)
        assert row is not None
        self.assertEqual(row["name"], "Gate")

    def test_run_droits_et_controles_forfait_quota(self) -> None:
        csrf_b = self._login("user2")
        created_b = self._create(csrf_b, name="Routine B", objective="Mission B")
        self.assertEqual(created_b["status"], 201, created_b["body"])
        id_b = created_b["json"]["id"]

        # A (pourtant avec forfait actif) ne peut pas lancer la routine de B.
        plans.select_plan(self.user1_account["id"], "gratuit")
        plans.select_plan(self.user2_account["id"], "gratuit")
        fake = _FakeMilesClient()
        csrf_a = self._login("user1")
        with mock.patch.object(companion, "get_client", return_value=fake), mock.patch.object(
            companion.plans, "configured_providers", return_value=["groq"]
        ):
            refuse_a = self.server.request(
                "/api/companion/routines/%s/run" % id_b,
                method="POST",
                csrf=csrf_a,
            )
        self.assertEqual(refuse_a["status"], 403, refuse_a["body"])
        self.assertEqual(fake.calls, [])
        row_b = routines.get(id_b, store=self.store)
        assert row_b is not None
        self.assertIsNone(row_b["last_run_at"])

        # B peut lancer sa propre routine.
        csrf_b = self._login("user2")
        with mock.patch.object(companion, "get_client", return_value=fake), mock.patch.object(
            companion.plans, "configured_providers", return_value=["groq"]
        ):
            ok_b = self.server.request(
                "/api/companion/routines/%s/run" % id_b,
                method="POST",
                csrf=csrf_b,
            )
        self.assertEqual(ok_b["status"], 200, ok_b["body"])
        self.assertEqual(ok_b["json"]["status"], "launched")
        self.assertEqual(len(fake.calls), 1)

        # Admin (forfait actif) peut lancer la routine de B.
        plans.select_plan(self.admin_account["id"], "gratuit")
        csrf_admin = self._login("admin1")
        with mock.patch.object(companion, "get_client", return_value=fake), mock.patch.object(
            companion.plans, "configured_providers", return_value=["groq"]
        ):
            ok_admin = self.server.request(
                "/api/companion/routines/%s/run" % id_b,
                method="POST",
                csrf=csrf_admin,
            )
        self.assertEqual(ok_admin["status"], 200, ok_admin["body"])
        self.assertEqual(len(fake.calls), 2)

        # Sans forfait actif : 403, /mission non appelé, exécution non marquée.
        csrf_a = self._login("user1")
        created_a = self._create(csrf_a, name="Routine A", objective="Mission A")
        self.assertEqual(created_a["status"], 201, created_a["body"])
        id_a = created_a["json"]["id"]
        self.store.execute(
            "DELETE FROM subscriptions WHERE account_id = ?",
            (self.user1_account["id"],),
        )
        fake2 = _FakeMilesClient()
        with mock.patch.object(companion, "get_client", return_value=fake2), mock.patch.object(
            companion.plans, "configured_providers", return_value=["groq"]
        ):
            refuse_plan = self.server.request(
                "/api/companion/routines/%s/run" % id_a,
                method="POST",
                csrf=csrf_a,
            )
        self.assertEqual(refuse_plan["status"], 403, refuse_plan["body"])
        self.assertEqual(refuse_plan["json"]["code"], "plan_required")
        self.assertEqual(fake2.calls, [])
        row_a = routines.get(id_a, store=self.store)
        assert row_a is not None
        self.assertIsNone(row_a["last_run_at"])
        self.assertIsNotNone(row_a["next_run_at"])
        self.assertTrue(row_a["enabled"])

        # Quota épuisé : 403, /mission non appelé, exécution non marquée.
        plans.select_plan(self.user1_account["id"], "gratuit")
        plans.add_usage(self.user1_account["id"], 10_001, 1, provider="groq")
        with mock.patch.object(companion, "get_client", return_value=fake2), mock.patch.object(
            companion.plans, "configured_providers", return_value=["groq"]
        ):
            refuse_quota = self.server.request(
                "/api/companion/routines/%s/run" % id_a,
                method="POST",
                csrf=csrf_a,
            )
        self.assertEqual(refuse_quota["status"], 403, refuse_quota["body"])
        self.assertEqual(refuse_quota["json"]["code"], "quota_exceeded")
        self.assertEqual(fake2.calls, [])
        row_a2 = routines.get(id_a, store=self.store)
        assert row_a2 is not None
        self.assertIsNone(row_a2["last_run_at"])

    def test_run_sans_miles_enregistre_sans_reseau(self) -> None:
        csrf = self._login("admin1")
        created = self._create(csrf, name="Lancer", objective="Mission test")
        routine_id = created["json"]["id"]
        client = _UnavailableClient()
        with mock.patch.object(companion, "get_client", return_value=client):
            result = self.server.request(
                "/api/companion/routines/%s/run" % routine_id,
                method="POST",
                csrf=csrf,
            )
        self.assertEqual(result["status"], 200, result["body"])
        self.assertTrue(result["json"]["ok"])
        self.assertEqual(result["json"]["status"], "recorded")
        self.assertFalse(result["json"]["executed"])
        self.assertNotIn("mission", result["json"])
        updated = result["json"]["routine"]
        self.assertIsNotNone(updated["last_run_at"])
        self.assertIsNotNone(updated["next_run_at"])
        listed = self.server.request("/api/companion/routines")["json"]["routines"]
        self.assertEqual(listed[0]["last_run_at"], updated["last_run_at"])

        log = Path(os.environ["COMPANION_AUDIT_LOG"]).read_text(encoding="utf-8")
        evenements = [json.loads(line) for line in log.splitlines() if line.strip()]
        self.assertTrue(
            any(event["event"] == "routine.run" for event in evenements)
        )
        self.assertTrue(
            any(event["event"] == "routine.create" for event in evenements)
        )

    def test_run_avec_miles_appelle_mission_et_marque(self) -> None:
        csrf = self._login("admin1")
        plans.select_plan(self.admin_account["id"], "gratuit")
        created = self._create(csrf, name="Lancer", objective="Mission réelle")
        routine_id = created["json"]["id"]
        fake = _FakeMilesClient()
        with mock.patch.object(companion, "get_client", return_value=fake), mock.patch.object(
            companion.plans, "configured_providers", return_value=["groq"]
        ):
            result = self.server.request(
                "/api/companion/routines/%s/run" % routine_id,
                method="POST",
                csrf=csrf,
            )
        self.assertEqual(result["status"], 200, result["body"])
        self.assertEqual(result["json"]["status"], "launched")
        self.assertTrue(result["json"]["executed"])
        self.assertEqual(
            result["json"]["mission"]["mission_id"], "mission-42"
        )
        self.assertEqual(
            fake.calls,
            [("POST", "/mission", {"objective": "Mission réelle"})],
        )
        self.assertIsNotNone(result["json"]["routine"]["last_run_at"])

    def test_run_erreurs_et_refus(self) -> None:
        csrf = self._login("admin1")
        plans.select_plan(self.admin_account["id"], "gratuit")
        created = self._create(csrf, name="Lancer", objective="Mission")
        routine_id = created["json"]["id"]
        # Routine désactivée : refus sans appel exécuteur.
        self.server.request(
            "/api/companion/routines/%s/toggle" % routine_id,
            method="POST",
            csrf=csrf,
        )
        fake = _FakeMilesClient()
        with mock.patch.object(companion, "get_client", return_value=fake):
            disabled = self.server.request(
                "/api/companion/routines/%s/run" % routine_id,
                method="POST",
                csrf=csrf,
            )
        self.assertEqual(disabled["status"], 409)
        self.assertEqual(fake.calls, [])

        inconnue = self.server.request(
            "/api/companion/routines/deadbeefdeadbeef/run",
            method="POST",
            csrf=csrf,
        )
        self.assertEqual(inconnue["status"], 404)

        # Une erreur MILES est remontée sans marquer l'exécution.
        self.server.request(
            "/api/companion/routines/%s/toggle" % routine_id,
            method="POST",
            csrf=csrf,
        )

        class _ErreurClient(_FakeMilesClient):
            def request(self, method, path, payload):
                raise MilesError("MILES indisponible.", 503)

        with mock.patch.object(
            companion, "get_client", return_value=_ErreurClient()
        ), mock.patch.object(
            companion.plans, "configured_providers", return_value=["groq"]
        ):
            erreur = self.server.request(
                "/api/companion/routines/%s/run" % routine_id,
                method="POST",
                csrf=csrf,
            )
        self.assertEqual(erreur["status"], 503)
        self.assertEqual(erreur["json"]["status"], "error")
        self.assertIsNone(
            self.server.request("/api/companion/routines")["json"]["routines"][0][
                "last_run_at"
            ]
        )


if __name__ == "__main__":
    unittest.main()
