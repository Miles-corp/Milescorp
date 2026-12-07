"""Tests de l'ouverture LAN et de la création du premier administrateur."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest import mock

from app.interface.companion import auth, pairing, server
from app.interface.companion import store as store_module


class LanGateTest(unittest.TestCase):
    def test_refuse_sans_les_drapeaux(self) -> None:
        with mock.patch.dict(os.environ, {}, clear=False):
            for key in ("COMPANION_ALLOW_LAN", "COMPANION_LAN_AUDITED", "COMPANION_LAN_HOST"):
                os.environ.pop(key, None)
            self.assertFalse(server._lan_allowed())

    def test_accepte_toutes_interfaces_quand_autorise(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "COMPANION_ALLOW_LAN": "1",
                "COMPANION_LAN_AUDITED": "1",
                "COMPANION_LAN_HOST": "0.0.0.0",
            },
        ):
            self.assertTrue(server._lan_allowed())

    def test_refuse_une_adresse_publique(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "COMPANION_ALLOW_LAN": "1",
                "COMPANION_LAN_AUDITED": "1",
                "COMPANION_LAN_HOST": "8.8.8.8",
            },
        ):
            self.assertFalse(server._lan_allowed())

    def test_accepte_une_adresse_privee(self) -> None:
        with mock.patch.dict(
            os.environ,
            {
                "COMPANION_ALLOW_LAN": "1",
                "COMPANION_LAN_AUDITED": "1",
                "COMPANION_LAN_HOST": "192.168.1.42",
            },
        ):
            self.assertTrue(server._lan_allowed())


class GateTest(unittest.TestCase):
    def test_code_et_cookie(self) -> None:
        identity = {"token": "jeton-de-test"}
        code = pairing.gate_code(identity)
        self.assertTrue(code)
        self.assertTrue(pairing.gate_matches(code.lower(), identity))
        self.assertFalse(pairing.gate_matches("MAUVAIS", identity))
        cookie = pairing.gate_cookie(identity)
        self.assertTrue(pairing.gate_cookie_matches(cookie, identity))
        self.assertFalse(pairing.gate_cookie_matches("forge", identity))

    def test_code_stable_pour_une_identite(self) -> None:
        identity = {"token": "abc"}
        self.assertEqual(pairing.gate_code(identity), pairing.gate_code(identity))
        autre = {"token": "abd"}
        self.assertNotEqual(pairing.gate_code(identity), pairing.gate_code(autre))


class CreateAccountHashTest(unittest.TestCase):
    def test_creation_avec_hash_puis_verification(self) -> None:
        import shutil

        tmp = tempfile.mkdtemp()
        # Windows garde le fichier SQLite ouvert : nettoyage tolérant.
        self.addCleanup(lambda: shutil.rmtree(tmp, ignore_errors=True))
        store = store_module.Store(os.path.join(tmp, "companion.db"))
        password_hash = auth.hash_password("MotDePasseTest123!")
        account = auth.create_account_hash(
            "admin", password_hash, role="admin", store=store
        )
        self.assertEqual(account["role"], "admin")
        self.assertEqual(account["username"], "admin")
        row = store.query_one(
            "SELECT password_hash FROM accounts WHERE id = ?", (account["id"],)
        )
        self.assertIsNotNone(row)
        self.assertTrue(auth.verify_password("MotDePasseTest123!", row["password_hash"]))
        self.assertFalse(auth.verify_password("mauvais", row["password_hash"]))


if __name__ == "__main__":
    unittest.main()
