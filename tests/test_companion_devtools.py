"""Tests des outils du mode développeur (liste fermée, lectures honnêtes)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.interface.companion import devtools


class CommandsTest(unittest.TestCase):
    def test_catalogue_est_ferme(self) -> None:
        ids = [item["id"] for item in devtools.commands_catalog()]
        self.assertEqual(ids, ["/status", "/provider", "/memory", "/help"])

    def test_commande_hors_liste_refusee(self) -> None:
        for command in ("rm -rf /", "/quit", "cat /etc/shadow", ""):
            result = devtools.run_miles_command(command)
            self.assertFalse(result["ok"], command)
            self.assertIn("non autorisée", result["error"])

    def test_sortie_bornee_et_encodee(self) -> None:
        # La commande autorisée est exécutée pour de vrai ; on vérifie
        # seulement la forme du résultat, pas le contenu (qui dépend du poste).
        result = devtools.run_miles_command("/help")
        self.assertIn("command", result)
        self.assertIn("ok", result)
        if result.get("output") is not None:
            self.assertIsInstance(result["output"], str)
            self.assertLessEqual(len(result["output"]), devtools._MAX_OUTPUT)


class DataTest(unittest.TestCase):
    def test_taille_reelle_sans_lire_le_contenu(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.json").write_text("{}", encoding="utf-8")
            (root / "sub").mkdir()
            (root / "sub" / "b.txt").write_text("abc", encoding="utf-8")
            state = devtools.data_state(root)
            self.assertTrue(state["available"])
            self.assertEqual(state["total_bytes"], 5)
            names = sorted(item["name"] for item in state["files"])
            self.assertEqual(names, ["a.json", "sub/b.txt"])

    def test_dossier_absent_declare_indisponible(self) -> None:
        state = devtools.data_state(Path("Z:/chemin/qui/n/existe/pas"))
        self.assertFalse(state["available"])
        self.assertTrue(state["reason"])


class LogsTest(unittest.TestCase):
    def test_journaux_ne_levent_jamais(self) -> None:
        result = devtools.system_logs(20)
        self.assertIn("available", result)
        self.assertIsInstance(result["content"], str)
        if not result["available"]:
            self.assertTrue(result["reason"])


if __name__ == "__main__":
    unittest.main()
