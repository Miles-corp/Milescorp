"""Tests du client de mise à jour (helper absent sous Windows)."""

from __future__ import annotations

import unittest

from app.interface.companion import updates


class UpdatesClientTest(unittest.TestCase):
    def test_commande_inconnue_refusee(self) -> None:
        with self.assertRaises(updates.UpdateError):
            updates.call("install")

    def test_charge_trop_longue_refusee(self) -> None:
        with self.assertRaises(updates.UpdateError):
            updates.call("apply", version="x" * 5000)

    def test_helper_indisponible_leve_update_error(self) -> None:
        try:
            updates.call("status")
        except updates.UpdateError as exc:
            self.assertTrue(str(exc))
        else:  # pragma: no cover - seulement sur une box avec helper
            self.skipTest("helper présent sur ce poste")


if __name__ == "__main__":
    unittest.main()
