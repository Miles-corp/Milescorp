"""Tests du client tunnel ngrok et de l'expurgation du jeton."""

from __future__ import annotations

import unittest

from app.interface.companion import audit, tunnel


class TunnelClientTest(unittest.TestCase):
    def test_commande_inconnue_refusee(self) -> None:
        with self.assertRaises(tunnel.TunnelError):
            tunnel.call("reboot")

    def test_charge_trop_longue_refusee(self) -> None:
        with self.assertRaises(tunnel.TunnelError):
            tunnel.call(
                "set", domain="miles-box.ngrok-free.app", token="x" * 5000
            )

    def test_helper_indisponible_leve_tunnel_error(self) -> None:
        # Sur un poste sans helper (Windows, CI), l'appel doit lever
        # TunnelError - jamais AttributeError/FileNotFoundError brut.
        try:
            tunnel.call("status")
        except tunnel.TunnelError as exc:
            self.assertTrue(str(exc))
        else:  # pragma: no cover - seulement sur une box avec helper
            self.skipTest("helper présent sur ce poste")


class AuditRedactionTunnelTest(unittest.TestCase):
    def test_jeton_jamais_conserve(self) -> None:
        payload = audit._redact(
            {
                "domain": "miles-box.ngrok-free.app",
                "token": "jeton-ngrok-secret",
                "authtoken": "autre-jeton-secret",
            }
        )
        texte = str(payload)
        self.assertNotIn("jeton-ngrok-secret", texte)
        self.assertNotIn("autre-jeton-secret", texte)


if __name__ == "__main__":
    unittest.main()
