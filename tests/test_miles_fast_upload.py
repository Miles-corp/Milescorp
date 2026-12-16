"""Tests du transfert parallèle/annulable (sans réseau)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import miles_fast_upload as fast  # noqa: E402


class FakeSocket:
    def __init__(self) -> None:
        self.shutdown_calls = 0
        self.close_calls = 0

    def shutdown(self, how: int) -> None:
        self.shutdown_calls += 1

    def close(self) -> None:
        self.close_calls += 1


class FastUploadTest(unittest.TestCase):
    def test_cancel_token_ferme_les_sockets_et_leve(self) -> None:
        token = fast.CancelToken()
        sock = FakeSocket()
        token.register(sock)  # type: ignore[arg-type]
        token.cancel()
        self.assertTrue(token.cancelled())
        self.assertEqual(sock.shutdown_calls, 1)
        self.assertEqual(sock.close_calls, 1)
        with self.assertRaises(fast.CancelledUpload):
            token.raise_if_cancelled()
        with self.assertRaises(fast.CancelledUpload):
            token.register(FakeSocket())  # type: ignore[arg-type]

    def test_petit_fichier_passe_en_direct(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "small.bin"
            path.write_bytes(b"abc")
            phases: list[str] = []
            with mock.patch.dict(os.environ, {"MILES_PARALLEL_THRESHOLD": "1000000"}), mock.patch.object(
                fast, "_upload_direct", return_value={"id": 1, "name": "small.bin"}
            ) as direct, mock.patch.object(fast, "_upload_parallel") as parallel:
                result = fast.upload_release_file(
                    "Miles-corp/miles-iso-private",
                    "bundles",
                    "tok",
                    10,
                    path,
                    "small.bin",
                    phase_callback=phases.append,
                )
            self.assertEqual(result["id"], 1)
            direct.assert_called_once()
            parallel.assert_not_called()
            self.assertEqual(phases, ["uploading", "done"])

    def test_gros_fichier_passe_en_parallele_avec_sha(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "big.bin"
            path.write_bytes(b"x" * 2048)
            phases: list[str] = []
            with mock.patch.dict(os.environ, {"MILES_PARALLEL_THRESHOLD": "1000"}), mock.patch.object(
                fast, "_upload_parallel", return_value={"id": 2, "name": "big.bin"}
            ) as parallel:
                result = fast.upload_release_file(
                    "Miles-corp/miles-iso-private",
                    "bundles",
                    "tok",
                    10,
                    path,
                    "big.bin",
                    sha256="a" * 64,
                    phase_callback=phases.append,
                )
            self.assertEqual(result["id"], 2)
            parallel.assert_called_once()
            self.assertEqual(phases, ["uploading", "done"])

    def test_upload_direct_annule_avant_connexion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "x.bin"
            path.write_bytes(b"abc")
            token = fast.CancelToken()
            token.cancel()
            with self.assertRaises(fast.CancelledUpload):
                fast._upload_direct("r", "t", 1, path, "x.bin", None, token)


if __name__ == "__main__":
    unittest.main()
