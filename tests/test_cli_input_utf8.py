"""Lecture CLI tolérante aux octets UTF-8 invalides."""

from __future__ import annotations

import io
import sys
import unittest
from unittest.mock import patch

from app.config.settings import Settings
from app.interface.cli import CLI


class _StdinNonTty:
    """Entrée redirigée avec un buffer binaire, sans terminal."""

    def __init__(self, donnees: bytes, encoding: str = "utf-8") -> None:
        self.buffer = io.BytesIO(donnees)
        self.encoding = encoding

    def isatty(self) -> bool:
        return False


class TestLectureEntreeInvalide(unittest.TestCase):
    def setUp(self) -> None:
        self.cli = CLI(settings=Settings())

    def test_octet_invalide_conserve_sans_exception(self) -> None:
        faux = _StdinNonTty(b"caf\xe9\n")
        with patch.object(sys, "stdin", faux):
            ligne = self.cli._read_input()
        self.assertEqual(ligne, "caf\udce9")

    def test_fin_de_flux_leve_eof(self) -> None:
        faux = _StdinNonTty(b"")
        with patch.object(sys, "stdin", faux):
            with self.assertRaises(EOFError):
                self.cli._read_input()


if __name__ == "__main__":
    unittest.main()
