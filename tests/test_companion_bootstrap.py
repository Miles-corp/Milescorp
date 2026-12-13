"""Premier compte administrateur : création locale et session."""

from __future__ import annotations

import unittest

from app.interface.companion import auth
from tests.companion_test_support import CompanionStoreCase, CompanionTestServer

PASSWORD = "MotDePasseTest123!"


class BootstrapTest(CompanionStoreCase):
    def test_status_before_first_account(self) -> None:
        with CompanionTestServer() as server:
            result = server.request("/api/companion/auth/bootstrap")
            self.assertEqual(result["status"], 200)
            self.assertEqual(result["json"]["needs_admin"], True)
            self.assertEqual(result["json"]["can_bootstrap"], True)

    def test_bootstrap_creates_admin_and_opens_session(self) -> None:
        with CompanionTestServer() as server:
            created = server.request(
                "/api/companion/auth/bootstrap",
                method="POST",
                body={"username": "admin", "password": PASSWORD},
            )
            self.assertEqual(created["status"], 200, created["body"])
            self.assertEqual(created["json"]["account"]["username"], "admin")
            self.assertEqual(created["json"]["account"]["role"], "admin")
            self.assertTrue(created["json"]["csrf_token"])

            me = server.request("/api/companion/me")
            self.assertEqual(me["status"], 200, me["body"])
            self.assertEqual(me["json"]["account"]["username"], "admin")

            status = server.request("/api/companion/auth/bootstrap")
            self.assertEqual(status["status"], 200)
            self.assertEqual(status["json"]["needs_admin"], False)
            self.assertEqual(status["json"]["can_bootstrap"], False)

            again = server.request(
                "/api/companion/auth/bootstrap",
                method="POST",
                body={"username": "second", "password": PASSWORD},
            )
            self.assertEqual(again["status"], 409)

    def test_short_password_is_refused_without_account(self) -> None:
        with CompanionTestServer() as server:
            result = server.request(
                "/api/companion/auth/bootstrap",
                method="POST",
                body={"username": "admin", "password": "court"},
            )
            self.assertEqual(result["status"], 400)
            self.assertEqual(auth.list_accounts(store=self.store), [])

    def test_existing_account_blocks_bootstrap(self) -> None:
        auth.create_account("alice", "mot-de-passe-alice", role="admin", store=self.store)
        with CompanionTestServer() as server:
            result = server.request(
                "/api/companion/auth/bootstrap",
                method="POST",
                body={"username": "admin", "password": PASSWORD},
            )
            self.assertEqual(result["status"], 409)
            self.assertEqual(len(auth.list_accounts(store=self.store)), 1)


if __name__ == "__main__":
    unittest.main()
