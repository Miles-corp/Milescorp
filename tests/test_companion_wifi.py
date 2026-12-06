"""Tests du client Wi-Fi et de l'expurgation du PSK."""

from __future__ import annotations

import unittest

from app.interface.companion import audit, wifi


class WifiClientTest(unittest.TestCase):
    def test_commande_inconnue_refusee(self) -> None:
        with self.assertRaises(wifi.WifiError):
            wifi.call("reboot")

    def test_charge_trop_longue_refusee(self) -> None:
        with self.assertRaises(wifi.WifiError):
            wifi.call("connect", ssid="a", psk="x" * 5000)

    def test_helper_indisponible_leve_wifi_error(self) -> None:
        # Sur un poste sans helper (Windows, CI), l'appel doit lever
        # WifiError — jamais AttributeError/FileNotFoundError brut.
        try:
            wifi.call("status")
        except wifi.WifiError as exc:
            self.assertTrue(str(exc))
        else:  # pragma: no cover - seulement sur une box avec helper
            self.skipTest("helper présent sur ce poste")


class AuditRedactionTest(unittest.TestCase):
    def test_psk_jamais_conserve(self) -> None:
        payload = audit._redact(
            {"ssid": "Maison", "psk": "mot-de-passe-secret", "passphrase": "autre"}
        )
        texte = str(payload)
        self.assertNotIn("mot-de-passe-secret", texte)
        self.assertNotIn("autre", texte)


if __name__ == "__main__":
    unittest.main()
