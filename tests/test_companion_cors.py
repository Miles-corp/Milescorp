"""Tests CORS et cookies cross-site du Companion (site public Netlify)."""

from __future__ import annotations

import os
import unittest
from typing import Any

from app.interface.companion import pairing
from tests.companion_test_support import CompanionStoreCase, CompanionTestServer

NETLIFY = "https://miles-companion.netlify.app"
FOREIGN = "https://example.invalid"


def _headers(result: dict[str, Any]) -> dict[str, str]:
    return {key.lower(): value for key, value in result["headers"].items()}


class CorsTest(CompanionStoreCase):
    def setUp(self) -> None:
        super().setUp()
        self._previous_origins = os.environ.get("COMPANION_ALLOWED_ORIGINS")
        os.environ["COMPANION_ALLOWED_ORIGINS"] = NETLIFY

    def tearDown(self) -> None:
        if self._previous_origins is None:
            os.environ.pop("COMPANION_ALLOWED_ORIGINS", None)
        else:
            os.environ["COMPANION_ALLOWED_ORIGINS"] = self._previous_origins
        super().tearDown()

    def test_origine_netlify_autorisee(self) -> None:
        with CompanionTestServer(gate=False) as server:
            result = server.request("/api/companion/gate", origin=NETLIFY)
            self.assertEqual(result["status"], 200)
            headers = _headers(result)
            self.assertEqual(headers.get("access-control-allow-origin"), NETLIFY)
            self.assertEqual(headers.get("access-control-allow-credentials"), "true")

    def test_origine_etrangere_sans_cors(self) -> None:
        with CompanionTestServer(gate=False) as server:
            result = server.request("/api/companion/gate", origin=FOREIGN)
            headers = _headers(result)
            self.assertNotIn("access-control-allow-origin", headers)

    def test_preflight_autorise(self) -> None:
        with CompanionTestServer(gate=False) as server:
            result = server.request(
                "/api/companion/gate", method="OPTIONS", origin=NETLIFY
            )
            self.assertEqual(result["status"], 204)
            headers = _headers(result)
            self.assertEqual(headers.get("access-control-allow-origin"), NETLIFY)
            self.assertIn("X-CSRF-Token", headers.get("access-control-allow-headers", ""))
            self.assertIn("ngrok-skip-browser-warning", headers.get("access-control-allow-headers", ""))

    def test_preflight_etranger_refuse(self) -> None:
        with CompanionTestServer(gate=False) as server:
            result = server.request(
                "/api/companion/gate", method="OPTIONS", origin=FOREIGN
            )
            self.assertEqual(result["status"], 403)
            self.assertNotIn("access-control-allow-origin", _headers(result))

    def test_cookie_cross_site_par_tunnel(self) -> None:
        with CompanionTestServer(gate=False) as server:
            code = pairing.gate_code(pairing.get_identity())
            result = server.request(
                "/api/companion/gate",
                method="POST",
                body={"code": code},
                origin=NETLIFY,
                headers={"X-Forwarded-Proto": "https"},
            )
            self.assertEqual(result["status"], 200)
            cookie = _headers(result).get("set-cookie", "")
            self.assertIn("SameSite=None", cookie)
            self.assertIn("Secure", cookie)

    def test_cookie_strict_en_lan_http(self) -> None:
        with CompanionTestServer(gate=False) as server:
            code = pairing.gate_code(pairing.get_identity())
            result = server.request(
                "/api/companion/gate",
                method="POST",
                body={"code": code},
                origin=NETLIFY,
            )
            self.assertEqual(result["status"], 200)
            cookie = _headers(result).get("set-cookie", "")
            self.assertIn("SameSite=Strict", cookie)
            self.assertNotIn("Secure", cookie)


if __name__ == "__main__":
    unittest.main()
