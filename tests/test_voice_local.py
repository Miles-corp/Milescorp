"""Tests du moteur vocal local Companion (Vosk/Piper) sans dépendances externes."""

from __future__ import annotations

import io
import json
import subprocess
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from app.interface.companion import voice_local


def make_wav(seconds: float = 0.2, rate: int = 16000, channels: int = 1, width: int = 2) -> bytes:
    frames = int(rate * seconds)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(width)
        handle.setframerate(rate)
        handle.writeframes(b"\x00" * frames * channels * width)
    return buffer.getvalue()


class VoiceLocalTest(unittest.TestCase):
    def test_status_sans_moteurs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with mock.patch.object(voice_local, "VENV_PYTHON", base / "absent"), \
                    mock.patch.object(voice_local, "VOSK_MODEL", base / "model"), \
                    mock.patch.object(voice_local, "PIPER_BIN", base / "piper"), \
                    mock.patch.object(voice_local, "PIPER_MODEL", base / "voice.onnx"):
                status = voice_local.status()
        self.assertFalse(status["stt"])
        self.assertFalse(status["tts"])
        self.assertFalse(status["available"])

    def test_status_detecte_les_moteurs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            venv = base / "venv" / "bin" / "python"
            venv.parent.mkdir(parents=True)
            venv.write_text("", encoding="utf-8")
            piper = base / "venv" / "bin" / "piper"
            piper.write_text("", encoding="utf-8")
            model_dir = base / "models" / "vosk-fr"
            model_dir.mkdir(parents=True)
            onnx = base / "models" / "piper" / "fr_FR-siwis-medium.onnx"
            onnx.parent.mkdir(parents=True)
            onnx.write_bytes(b"x")
            helper = base / "vosk_transcribe.py"
            helper.write_text("", encoding="utf-8")
            with mock.patch.object(voice_local, "VENV_PYTHON", venv), \
                    mock.patch.object(voice_local, "PIPER_BIN", piper), \
                    mock.patch.object(voice_local, "VOSK_MODEL", model_dir), \
                    mock.patch.object(voice_local, "PIPER_MODEL", onnx), \
                    mock.patch.object(voice_local, "VOSK_HELPER", helper):
                status = voice_local.status()
        self.assertTrue(status["stt"])
        self.assertTrue(status["tts"])
        self.assertTrue(status["available"])

    def test_wav_valide_et_invalide(self) -> None:
        good = make_wav(0.2)
        voice_local._check_wav(good)
        with self.assertRaises(voice_local.VoiceLocalError):
            voice_local._check_wav(b"")
        with self.assertRaises(voice_local.VoiceLocalError):
            voice_local._check_wav(make_wav(0.2, rate=44100))
        with self.assertRaises(voice_local.VoiceLocalError):
            voice_local._check_wav(make_wav(0.2, channels=2))
        with self.assertRaises(voice_local.VoiceLocalError):
            voice_local._check_wav(make_wav(16.0))

    def test_transcription_vosk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            venv = base / "venv" / "bin" / "python"
            venv.parent.mkdir(parents=True)
            venv.write_text("", encoding="utf-8")
            model_dir = base / "models" / "vosk-fr"
            model_dir.mkdir(parents=True)
            helper = base / "vosk_transcribe.py"
            helper.write_text("", encoding="utf-8")
            fake = subprocess.CompletedProcess(
                args=[], returncode=0, stdout=json.dumps({"text": "bonjour miles"}).encode("utf-8"), stderr=b""
            )
            with mock.patch.object(voice_local, "VENV_PYTHON", venv), \
                    mock.patch.object(voice_local, "VOSK_MODEL", model_dir), \
                    mock.patch.object(voice_local, "VOSK_HELPER", helper), \
                    mock.patch.object(voice_local, "_run", return_value=fake) as run:
                text = voice_local.transcribe_wav_bytes(make_wav(0.2))
        self.assertEqual(text, "bonjour miles")
        self.assertIn(str(venv), run.call_args[0][0][0])

    def test_transcription_refusee_si_moteur_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with mock.patch.object(voice_local, "VENV_PYTHON", base / "absent"), \
                    mock.patch.object(voice_local, "VOSK_MODEL", base / "model"):
                with self.assertRaises(voice_local.VoiceLocalError):
                    voice_local.transcribe_wav_bytes(make_wav(0.2))

    def test_synthese_piper(self) -> None:
        wav = make_wav(0.2)
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            venv = base / "venv" / "bin" / "python"
            venv.parent.mkdir(parents=True)
            venv.write_text("", encoding="utf-8")
            piper = base / "venv" / "bin" / "piper"
            piper.write_text("", encoding="utf-8")
            onnx = base / "models" / "piper" / "fr_FR-siwis-medium.onnx"
            onnx.parent.mkdir(parents=True)
            onnx.write_bytes(b"x")

            def fake_run(command, payload=None, timeout=45.0):
                out = Path(command[command.index("-f") + 1])
                out.write_bytes(wav)
                return subprocess.CompletedProcess(args=command, returncode=0, stdout=b"", stderr=b"")

            with mock.patch.object(voice_local, "VENV_PYTHON", venv), \
                    mock.patch.object(voice_local, "PIPER_BIN", piper), \
                    mock.patch.object(voice_local, "PIPER_MODEL", onnx), \
                    mock.patch.object(voice_local, "_run", side_effect=fake_run) as run:
                result = voice_local.synthesize_wav_bytes("Bonjour, je suis MILES.")
        self.assertEqual(result, wav)
        self.assertIn("Bonjour, je suis MILES.".encode("utf-8"), run.call_args.kwargs["payload"])

    def test_synthese_refusee_si_moteur_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with mock.patch.object(voice_local, "PIPER_BIN", base / "absent"), \
                    mock.patch.object(voice_local, "PIPER_MODEL", base / "absent.onnx"):
                with self.assertRaises(voice_local.VoiceLocalError):
                    voice_local.synthesize_wav_bytes("Bonjour")

    def test_helper_vosk_reechantillonne_en_16k(self) -> None:
        import importlib.util

        path = Path(__file__).resolve().parents[1] / "app" / "voice" / "vosk_transcribe.py"
        spec = importlib.util.spec_from_file_location("vosk_transcribe_test", path)
        assert spec and spec.loader
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / "piper.wav"
            frames = 22050
            with wave.open(str(wav), "wb") as handle:
                handle.setnchannels(1)
                handle.setsampwidth(2)
                handle.setframerate(22050)
                handle.writeframes(b"\x00\x01" * frames)
            pcm = helper.read_pcm16k(str(wav))
        self.assertEqual(len(pcm), 16000 * 2)


if __name__ == "__main__":
    unittest.main()
