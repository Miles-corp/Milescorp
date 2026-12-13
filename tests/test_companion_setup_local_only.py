"""Le formulaire de clé fournisseur est réservé à la box, jamais au tunnel."""

from __future__ import annotations

import re
import unittest
import urllib.parse
import urllib.request

from tests.companion_test_support import CompanionStoreCase, CompanionTestServer


class CompanionSetupLocalOnlyTest(CompanionStoreCase):
    def test_setup_page_remains_available_from_direct_loopback(self) -> None:
        with CompanionTestServer() as server:
            response = server.request("/setup")
        self.assertEqual(response["status"], 200)
        self.assertIn("Connecter un fournisseur IA", response["body"])

    def test_setup_post_remains_available_from_direct_loopback(self) -> None:
        with CompanionTestServer() as server:
            page = server.request("/setup")
            self.assertEqual(page["status"], 200)
            match = re.search(r'name="csrf" value="([^"]+)"', page["body"])
            self.assertIsNotNone(match)
            form = urllib.parse.urlencode(
                {
                    "csrf": match.group(1),
                    "provider": "openai",
                    "api_key": "test-not-a-real-key",
                    "model": "test-model",
                }
            ).encode("utf-8")
            request = urllib.request.Request(
                server.origin + "/setup",
                data=form,
                headers={
                    "Content-Type": "application/x-www-form-urlencoded",
                    "Origin": server.origin,
                },
                method="POST",
            )
            with server.opener.open(request, timeout=15) as response:
                body = response.read().decode("utf-8", "replace")
                status = response.status
        self.assertEqual(status, 200)
        self.assertIn("Clé enregistrée", body)
        self.assertNotIn("test-not-a-real-key", body)

    def test_setup_page_rejects_loopback_reverse_proxy_headers(self) -> None:
        forwarded_headers = (
            {"X-Forwarded-For": "203.0.113.10"},
            {"X-Forwarded-Proto": "https"},
            {"Forwarded": "for=203.0.113.10;proto=https"},
            {
                "X-Forwarded-For": "203.0.113.10",
                "X-Forwarded-Host": "miles.example.ngrok-free.app",
                "X-Forwarded-Proto": "https",
            },
        )
        with CompanionTestServer() as server:
            for headers in forwarded_headers:
                with self.subTest(headers=tuple(headers)):
                    response = server.request("/setup", headers=headers)
                    self.assertEqual(response["status"], 403)

    def test_setup_post_rejects_forwarded_request_before_reading_secret(self) -> None:
        with CompanionTestServer() as server:
            response = server.request(
                "/setup",
                method="POST",
                body={
                    "csrf": "not-a-real-token",
                    "provider": "openai",
                    "api_key": "test-not-a-secret",
                    "model": "test-model",
                },
                headers={
                    "X-Forwarded-For": "203.0.113.10",
                    "X-Forwarded-Proto": "https",
                },
            )
        self.assertEqual(response["status"], 403)
        self.assertNotIn("test-not-a-secret", response["body"])


if __name__ == "__main__":
    unittest.main()
