"""Tests du déclencheur externe des routines Companion (scripts/run_due_routines.py).

Aucun réseau réel : la base est SQLite temporaire, le lanceur est factice ou
un client HTTP simulé. Les tests vérifient le dry-run, le verrou, le lancement,
l'avancement des échéances, ``--now`` et l'absence de fuite dans les journaux.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

RACINE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RACINE / "scripts"))
import run_due_routines as rdr  # noqa: E402

from app.interface.companion import routines  # noqa: E402
from app.interface.companion import store as companion_store  # noqa: E402
from app.interface.companion.miles_client import MilesError  # noqa: E402


def _ts(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> float:
    return dt.datetime(year, month, day, hour, minute, 0).timestamp()


class FakeClient:
    def __init__(self, response=(200, {"mission_id": "m-1"}), error=None):
        self.response = response
        self.error = error
        self.calls = []

    def request(self, method, path, payload=None, *, timeout=None):
        self.calls.append(
            {"method": method, "path": path, "payload": payload, "timeout": timeout}
        )
        if self.error is not None:
            raise self.error
        return self.response


class RunDueRoutinesTest(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory(prefix="miles_routines_")
        self.tmp = Path(self._tmp.name)
        self.db_path = self.tmp / "companion.db"
        self.store = companion_store.Store(self.db_path)
        self.now = _ts(2026, 12, 1, 10, 0)

    def tearDown(self) -> None:
        try:
            self.store.close()
        except Exception:
            pass
        self._tmp.cleanup()

    def _create_due(self, name="Routine test", interval_minutes=10):
        return routines.create(
            name,
            "Objectif confidentiel de test",
            frequency="interval",
            interval_minutes=interval_minutes,
            now=self.now,
            store=self.store,
        )

    def _reopen(self):
        return companion_store.Store(self.db_path)

    # ------------------------------------------------------------- dry-run
    def test_dry_run_liste_les_routines_dues_sans_rien_modifier(self) -> None:
        due = self._create_due("Routine due")
        future = routines.create(
            "Routine future",
            "Plus tard",
            frequency="interval",
            interval_minutes=60,
            now=self.now + 30 * 60,
            store=self.store,
        )
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = rdr.main(
                ["--db", str(self.db_path), "--dry-run", "--now", str(self.now + 600)]
            )
        self.assertEqual(code, rdr.EXIT_OK)
        lines = [line for line in output.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)
        self.assertIn(due["id"], lines[0])
        self.assertIn("Routine due", lines[0])
        self.assertNotIn(future["id"], output.getvalue())

        # Aucune écriture : la routine est toujours due, last_run_at intact.
        stored = routines.get(due["id"], store=self.store)
        self.assertIsNone(stored["last_run_at"])
        self.assertEqual(stored["next_run_at"], self.now + 600)

    def test_dry_run_avant_echeance_ne_liste_rien(self) -> None:
        self._create_due()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = rdr.main(
                ["--db", str(self.db_path), "--dry-run", "--now", str(self.now + 599)]
            )
        self.assertEqual(code, rdr.EXIT_OK)
        self.assertEqual(output.getvalue().strip(), "")

    def test_dry_run_base_absente_refusee_sans_creation(self) -> None:
        missing = self.tmp / "absente.db"
        with self.assertLogs("miles.routines", level="INFO") as captured:
            code = rdr.main(["--db", str(missing), "--dry-run", "--now", str(self.now)])
        self.assertEqual(code, rdr.EXIT_ERROR)
        self.assertFalse(missing.exists())
        self.assertFalse(rdr.default_lock_path(missing).exists())
        self.assertIn("introuvable", "\n".join(r.getMessage() for r in captured.records))

    def test_dry_run_aucune_ecriture_ni_fichier_de_verrou(self) -> None:
        import hashlib

        due = self._create_due("Sans ecriture")
        self.store.close()
        before_hash = hashlib.sha256(self.db_path.read_bytes()).hexdigest()
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = rdr.main(
                ["--db", str(self.db_path), "--dry-run", "--now", str(self.now + 600)]
            )
        self.assertEqual(code, rdr.EXIT_OK)
        self.assertIn(due["id"], output.getvalue())
        self.assertFalse(rdr.default_lock_path(self.db_path).exists())
        self.assertEqual(
            hashlib.sha256(self.db_path.read_bytes()).hexdigest(), before_hash
        )
        self.store = self._reopen()

    def test_db_par_defaut_respecte_companion_db(self) -> None:
        due = self._create_due()
        output = io.StringIO()
        with mock.patch.dict(os.environ, {"COMPANION_DB": str(self.db_path)}):
            with contextlib.redirect_stdout(output):
                code = rdr.main(["--dry-run", "--now", str(self.now + 600)])
        self.assertEqual(code, rdr.EXIT_OK)
        self.assertIn(due["id"], output.getvalue())

    # --------------------------------------------------------------- verrou
    def test_verrou_empeche_une_deuxieme_execution(self) -> None:
        due = self._create_due()
        lock_path = rdr.default_lock_path(self.db_path)
        called = []

        def fake_launcher(routine):
            called.append(routine["id"])
            return "ok"

        with rdr.FileLock(lock_path) as holder:
            self.assertTrue(holder.acquire())
            with mock.patch.object(
                rdr, "build_http_launcher", side_effect=AssertionError("ne doit pas être appelé")
            ):
                code = rdr.main(
                    ["--db", str(self.db_path), "--now", str(self.now + 600)]
                )
        self.assertEqual(code, rdr.EXIT_LOCKED)
        self.assertEqual(called, [])
        self.assertIsNone(routines.get(due["id"], store=self.store)["last_run_at"])

        # Une fois le verrou libéré, l'exécution passe.
        with mock.patch.object(rdr, "build_http_launcher", return_value=fake_launcher):
            code = rdr.main(["--db", str(self.db_path), "--now", str(self.now + 600)])
        self.assertEqual(code, rdr.EXIT_OK)
        self.assertEqual(called, [due["id"]])

    def test_fichier_de_verrou_inaccessible_retourne_erreur_locale(self) -> None:
        self._create_due()
        blocker = self.tmp / "pas-un-dossier"
        blocker.write_text("x", encoding="utf-8")
        with self.assertLogs("miles.routines", level="INFO") as captured:
            code = rdr.main(
                [
                    "--db",
                    str(self.db_path),
                    "--lock-file",
                    str(blocker / "x.lock"),
                    "--now",
                    str(self.now + 600),
                ]
            )
        self.assertEqual(code, rdr.EXIT_ERROR)
        self.assertIn("inaccessible", "\n".join(r.getMessage() for r in captured.records))

    def test_file_lock_refuse_un_second_verrou(self) -> None:
        lock_path = self.tmp / "x.lock"
        first = rdr.FileLock(lock_path)
        second = rdr.FileLock(lock_path)
        self.assertTrue(first.acquire())
        try:
            self.assertFalse(second.acquire())
        finally:
            first.release()
        self.assertTrue(second.acquire())
        second.release()

    # ------------------------------------------------------------- lancement
    def test_lancement_avec_launcher_factice_marque_l_execution(self) -> None:
        due = self._create_due()
        received = []

        def fake_launcher(routine):
            received.append(dict(routine))
            return {"mission_id": "m-1"}

        with mock.patch.object(rdr, "build_http_launcher", return_value=fake_launcher) as builder:
            with self.assertLogs("miles.routines", level="INFO") as captured:
                code = rdr.main(
                    ["--db", str(self.db_path), "--now", str(self.now + 600), "--timeout", "12.5"]
                )
        self.assertEqual(code, rdr.EXIT_OK)
        builder.assert_called_once_with(timeout=12.5)
        self.assertEqual(len(received), 1)
        self.assertEqual(received[0]["id"], due["id"])
        self.assertEqual(received[0]["objective"], "Objectif confidentiel de test")

        reopened = self._reopen()
        try:
            stored = routines.get(due["id"], store=reopened)
        finally:
            reopened.close()
        self.assertEqual(stored["last_run_at"], self.now + 600)
        self.assertEqual(stored["next_run_at"], self.now + 1200)
        logs = "\n".join(record.getMessage() for record in captured.records)
        self.assertIn(due["id"], logs)
        self.assertIn("lancées=1", logs)
        # Journalisation limitée : ni objectif de routine ni secret.
        self.assertNotIn("Objectif confidentiel", logs)

    def test_echec_du_lanceur_compte_failed_et_laisse_la_routine_due(self) -> None:
        due = self._create_due()

        def failing_launcher(routine):
            raise RuntimeError("message interne qui ne doit pas fuiter")

        with mock.patch.object(rdr, "build_http_launcher", return_value=failing_launcher):
            with self.assertLogs("miles.routines", level="INFO") as captured:
                code = rdr.main(["--db", str(self.db_path), "--now", str(self.now + 600)])
        self.assertEqual(code, rdr.EXIT_LAUNCH_FAILED)
        stored = routines.get(due["id"], store=self.store)
        self.assertIsNone(stored["last_run_at"])
        due_after = routines.due_routines(self.now + 600, store=self.store)
        self.assertEqual([item["id"] for item in due_after], [due["id"]])
        logs = "\n".join(record.getMessage() for record in captured.records)
        self.assertIn("RuntimeError", logs)
        self.assertNotIn("message interne", logs)

    # ----------------------------------------------------------- lanceur HTTP
    def test_lanceur_http_appelle_post_mission_avec_timeout(self) -> None:
        client = FakeClient(response=(200, {"mission_id": "m-42"}))
        launcher = rdr.build_http_launcher(client=client, timeout=7.5)
        result = launcher({"id": "r1", "objective": "Faire le point"})
        self.assertEqual(result, {"http_status": 200, "mission_id": "m-42"})
        self.assertEqual(
            client.calls,
            [
                {
                    "method": "POST",
                    "path": "/mission",
                    "payload": {"objective": "Faire le point"},
                    "timeout": 7.5,
                }
            ],
        )

    def test_lanceur_http_refuse_les_reponses_en_erreur(self) -> None:
        cases = (
            (FakeClient(response=(503, {"error": "indisponible"})), "HTTP 503"),
            (FakeClient(response=(200, {"error": "refusé"})), "refusé"),
        )
        for client, expected in cases:
            with self.subTest(expected=expected):
                launcher = rdr.build_http_launcher(client=client, timeout=3.0)
                with self.assertRaises(rdr.LaunchError) as ctx:
                    launcher({"id": "r1", "objective": "But"})
                self.assertIn(expected, str(ctx.exception))

        failing = FakeClient(error=MilesError("jeton secret-ne-doit-pas-fuiter", 503))
        launcher = rdr.build_http_launcher(client=failing, timeout=3.0)
        with self.assertRaises(rdr.LaunchError) as ctx:
            launcher({"id": "r1", "objective": "But"})
        self.assertNotIn("secret-ne-doit-pas-fuiter", str(ctx.exception))

    def test_lanceur_http_refuse_objectif_vide(self) -> None:
        launcher = rdr.build_http_launcher(client=FakeClient(), timeout=3.0)
        with self.assertRaises(rdr.LaunchError):
            launcher({"id": "r1", "objective": "   "})

    # ----------------------------------------------------------- horodatage
    def test_parse_now_epoch_iso_et_invalide(self) -> None:
        self.assertEqual(rdr.parse_now("1700000000"), 1700000000.0)
        self.assertEqual(
            rdr.parse_now("2026-12-01T10:00:00Z"),
            dt.datetime(2026, 12, 1, 10, 0, tzinfo=dt.timezone.utc).timestamp(),
        )
        self.assertEqual(
            rdr.parse_now("2026-12-01T11:00:00+01:00"),
            dt.datetime(2026, 12, 1, 10, 0, tzinfo=dt.timezone.utc).timestamp(),
        )
        self.assertEqual(rdr.parse_now("2026-12-01"), _ts(2026, 12, 1, 0, 0))
        for bad in ("", "abc", "nan", "inf", "-1", "99999999999", "2200-01-01"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    rdr.parse_now(bad)

    def test_timeout_invalide_refuse(self) -> None:
        for bad in ("0", "-1", "nan", "inf", "3601", "abc"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    rdr.parse_timeout(bad)
        with self.assertRaises(SystemExit) as ctx:
            rdr.main(["--timeout", "0", "--dry-run"])
        self.assertEqual(ctx.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
