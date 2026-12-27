"""Tests des identités box MILES Cloud (jeton haché SHA-256, rotation, révocation)."""

from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from app.miles_cloud.storage import default_db_path
from app.miles_cloud.tenants import (
    BOX_ID_PATTERN,
    TOKEN_PREFIX,
    IssuedCredential,
    TenantError,
    TenantStore,
    generate_token,
    hash_token,
    validate_box_id,
)


class _Clock:
    def __init__(self, value: float = 1000.0) -> None:
        self.value = value

    def __call__(self) -> float:
        return self.value


class _TenantCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.db_path = self.tmp / "cloud" / "miles_cloud.db"
        self.clock = _Clock()
        self.store = TenantStore(self.db_path, clock=self.clock)
        self.addCleanup(self._cleanup)

    def _cleanup(self) -> None:
        self.store.close()
        self._tmp.cleanup()


class TestIdentitesEtJetons(_TenantCase):
    def test_emission_jeton_remis_une_fois_et_hache_en_base(self) -> None:
        cred = self.store.issue("box-001")
        self.assertIsInstance(cred, IssuedCredential)
        self.assertEqual(cred.box_id, "box-001")
        self.assertEqual(cred.created_at, 1000.0)
        self.assertTrue(cred.token.startswith(TOKEN_PREFIX))
        self.assertGreaterEqual(len(cred.token), 40)
        # Le repr masque le jeton.
        self.assertNotIn(cred.token, repr(cred))
        self.assertNotIn(cred.token, str(cred))
        # Métadonnées publiques sans jeton ni hachage.
        info = self.store.get("box-001")
        self.assertIsNotNone(info)
        assert info is not None
        self.assertEqual(
            set(info.keys()),
            {"box_id", "created_at", "rotated_at", "revoked_at", "active"},
        )
        self.assertTrue(info["active"])
        self.assertIsNone(info["rotated_at"])
        self.assertIsNone(info["revoked_at"])
        self.assertEqual(info["created_at"], 1000.0)
        self.assertNotIn(cred.token, repr(info))
        self.assertNotIn(hash_token(cred.token), repr(info))
        # Seul le SHA-256 est stocké dans la table.
        conn = sqlite3.connect(str(self.db_path))
        try:
            row = conn.execute(
                "SELECT token_hash FROM miles_cloud_tenants WHERE box_id = ?",
                ("box-001",),
            ).fetchone()
        finally:
            conn.close()
        self.assertEqual(row[0], hash_token(cred.token))
        self.assertEqual(len(row[0]), 64)
        # Le jeton en clair n'apparaît dans aucun fichier SQLite.
        for suffix in ("", "-wal", "-shm"):
            path = Path(str(self.db_path) + suffix)
            if path.exists():
                self.assertNotIn(cred.token.encode("utf-8"), path.read_bytes())

    def test_generate_token_et_hash_token(self) -> None:
        t1 = generate_token()
        t2 = generate_token()
        self.assertNotEqual(t1, t2)
        self.assertTrue(t1.startswith(TOKEN_PREFIX))
        self.assertEqual(len(hash_token(t1)), 64)
        self.assertNotEqual(hash_token(t1), t1)
        for bad in ("", None, 12):
            with self.assertRaises(ValueError):
                hash_token(bad)  # type: ignore[arg-type]

    def test_verification_temps_constant_et_refus(self) -> None:
        cred = self.store.issue("box-001")
        self.assertTrue(self.store.verify("box-001", cred.token))
        for bad in ("", "mc_faux", cred.token + "x", cred.token[:-1], None, 123, "x" * 1000):
            with self.subTest(bad=bad):
                self.assertFalse(self.store.verify("box-001", bad))
        self.assertFalse(self.store.verify("box-inconnue", cred.token))
        self.assertFalse(self.store.verify("box avec espace", cred.token))
        self.assertFalse(self.store.verify(123, cred.token))
        other = self.store.issue("box-002")
        self.assertFalse(self.store.verify("box-001", other.token))
        self.assertTrue(self.store.verify("box-002", other.token))

    def test_doublon_et_identifiants_invalides(self) -> None:
        self.store.issue("box-001")
        with self.assertRaises(TenantError):
            self.store.issue("box-001")
        for bad in ("", " ", "-box", "box avec espace", "a" * 65, "box/1", "b\x00x", 12, None):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    validate_box_id(bad)
                with self.assertRaises(ValueError):
                    self.store.issue(bad)  # type: ignore[arg-type]
                with self.assertRaises(ValueError):
                    self.store.get(bad)  # type: ignore[arg-type]
        self.assertIsNone(self.store.get("box-inconnue"))
        self.assertTrue(BOX_ID_PATTERN.match("box.A-1_x"))
        self.assertEqual(validate_box_id("a"), "a")

    def test_liste_et_creation_schema_idempotente(self) -> None:
        cred = self.store.issue("box-b")
        self.store.issue("box-a")
        listed = self.store.list_tenants()
        self.assertEqual([x["box_id"] for x in listed], ["box-a", "box-b"])
        self.assertTrue(all("token_hash" not in x for x in listed))
        # Réouverture du même fichier : schéma idempotent, jeton toujours valide.
        self.store.close()
        reopened = TenantStore(self.db_path, clock=self.clock)
        try:
            self.assertTrue(reopened.verify("box-b", cred.token))
            with self.assertRaises(TenantError):
                reopened.issue("box-b")
            self.assertEqual(len(reopened.list_tenants()), 2)
        finally:
            reopened.close()
        # Rouvrir encore ne casse rien.
        third = TenantStore(self.db_path)
        try:
            self.assertTrue(third.verify("box-b", cred.token))
        finally:
            third.close()

    def test_fermeture_fail_closed_sur_verification(self) -> None:
        cred = self.store.issue("box-001")
        self.store.close()
        self.assertFalse(self.store.verify("box-001", cred.token))


class TestRotationEtRevocation(_TenantCase):
    def test_rotation_invalide_ancien_jeton(self) -> None:
        old = self.store.issue("box-001")
        self.clock.value = 2000.0
        new = self.store.rotate("box-001")
        self.assertNotEqual(old.token, new.token)
        self.assertEqual(new.token[: len(TOKEN_PREFIX)], TOKEN_PREFIX)
        self.assertFalse(self.store.verify("box-001", old.token))
        self.assertTrue(self.store.verify("box-001", new.token))
        info = self.store.get("box-001")
        assert info is not None
        self.assertEqual(info["rotated_at"], 2000.0)
        self.assertEqual(info["created_at"], 1000.0)
        self.assertTrue(info["active"])
        self.assertNotIn(new.token, repr(new))
        with self.assertRaises(TenantError):
            self.store.rotate("box-inconnue")
        with self.assertRaises(ValueError):
            self.store.rotate("box avec espace")

    def test_revocation_immediate_et_idempotente(self) -> None:
        cred = self.store.issue("box-001")
        self.clock.value = 3000.0
        self.assertTrue(self.store.revoke("box-001"))
        self.assertFalse(self.store.verify("box-001", cred.token))
        info = self.store.get("box-001")
        assert info is not None
        self.assertFalse(info["active"])
        self.assertEqual(info["revoked_at"], 3000.0)
        # Révocation idempotente : deuxième appel -> False, date conservée.
        self.clock.value = 4000.0
        self.assertFalse(self.store.revoke("box-001"))
        self.assertEqual(self.store.get("box-001")["revoked_at"], 3000.0)  # type: ignore[index]
        self.assertFalse(self.store.revoke("box-inconnue"))
        with self.assertRaises(TenantError):
            self.store.rotate("box-001")
        with self.assertRaises(TenantError):
            self.store.issue("box-001")
        with self.assertRaises(ValueError):
            self.store.revoke("box/1")

    def test_rotation_concurrente(self) -> None:
        self.store.issue("box-001")
        tokens: list[str] = []
        errors: list[BaseException] = []
        lock = threading.Lock()

        def worker() -> None:
            try:
                value = self.store.rotate("box-001").token
                with lock:
                    tokens.append(value)
            except BaseException as exc:  # pragma: no cover
                with lock:
                    errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(len(tokens), 8)
        self.assertEqual(len(set(tokens)), 8)
        valid = [t for t in tokens if self.store.verify("box-001", t)]
        self.assertEqual(len(valid), 1)

    def test_emission_concurrente_meme_box_et_boxes_distinctes(self) -> None:
        # Plusieurs connexions au même fichier : une seule émission par box_id.
        stores = [TenantStore(self.db_path) for _ in range(4)]
        for s in stores:
            self.addCleanup(s.close)
        results: list[str] = []
        errors: list[str] = []
        lock = threading.Lock()

        def try_issue(store: TenantStore) -> None:
            try:
                store.issue("box-partagee")
                with lock:
                    results.append("ok")
            except TenantError:
                with lock:
                    results.append("existe")
            except BaseException as exc:  # pragma: no cover
                with lock:
                    errors.append(type(exc).__name__)

        threads = [threading.Thread(target=try_issue, args=(s,)) for s in stores]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(sorted(results), ["existe", "existe", "existe", "ok"])

        # Émissions de box distinctes en parallèle : toutes réussissent.
        issued: list[str] = []
        errors2: list[BaseException] = []

        def issue_unique(index: int, store: TenantStore) -> None:
            try:
                cred = store.issue(f"box-{index:02d}")
                issued.append(cred.token)
            except BaseException as exc:  # pragma: no cover
                errors2.append(exc)

        threads2 = [
            threading.Thread(target=issue_unique, args=(i, stores[i % len(stores)]))
            for i in range(12)
        ]
        for t in threads2:
            t.start()
        for t in threads2:
            t.join()
        self.assertEqual(errors2, [])
        self.assertEqual(len(issued), 12)
        self.assertEqual(len(set(issued)), 12)
        self.assertEqual(len(self.store.list_tenants()), 13)


class TestConfigurationStockage(_TenantCase):
    def test_chemin_par_defaut_et_variable_environnement(self) -> None:
        with mock.patch.dict(os.environ, {"MILES_CLOUD_DB": ""}):
            self.assertTrue(
                str(default_db_path()).endswith(os.path.join("data", "miles_cloud.db"))
            )
        with mock.patch.dict(os.environ, {"MILES_CLOUD_DB": str(self.tmp / "env.db")}):
            self.assertEqual(default_db_path(), self.tmp / "env.db")
            store = TenantStore()
            try:
                cred = store.issue("box-env")
                self.assertTrue(store.verify("box-env", cred.token))
                self.assertEqual(store.path, self.tmp / "env.db")
            finally:
                store.close()
            self.assertTrue((self.tmp / "env.db").exists())

    def test_plusieurs_instances_meme_fichier(self) -> None:
        cred = self.store.issue("box-001")
        other = TenantStore(self.db_path)
        try:
            self.assertTrue(other.verify("box-001", cred.token))
            rotated = other.rotate("box-001")
            self.assertFalse(self.store.verify("box-001", cred.token))
            self.assertTrue(self.store.verify("box-001", rotated.token))
        finally:
            other.close()


if __name__ == "__main__":
    unittest.main()
