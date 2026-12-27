"""Tests de l'adaptateur vocal local réel Vosk/Piper (binaires simulés).

Aucun binaire réel, aucun modèle et aucun réseau ne sont nécessaires :
`subprocess.run` est remplacé par des doubles déterministes.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest import mock

from app.voice.base import VoiceUnavailableError, VoskPiperVoice
from app.voice.engine import (
    MAX_AUDIO_BYTES,
    MAX_AUDIO_SECONDS,
    MAX_SYNTHESIS_BYTES,
    MAX_TEXT_CHARS,
)


def make_wav(
    seconds: float = 0.2,
    rate: int = 16000,
    channels: int = 1,
    width: int = 2,
) -> bytes:
    frames = int(rate * seconds)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(channels)
        handle.setsampwidth(width)
        handle.setframerate(rate)
        handle.writeframes(b"\x00" * frames * channels * width)
    return buffer.getvalue()


def create_engine_files(base: Path) -> dict[str, Path]:
    """Créer des fichiers factices aux emplacements attendus par le moteur."""
    venv = base / "venv" / "bin" / "python"
    venv.parent.mkdir(parents=True, exist_ok=True)
    venv.write_text("", encoding="utf-8")
    piper = base / "venv" / "bin" / "piper"
    piper.write_text("", encoding="utf-8")
    model_dir = base / "models" / "vosk-fr"
    model_dir.mkdir(parents=True, exist_ok=True)
    onnx = base / "models" / "piper" / "fr_FR-siwis-medium.onnx"
    onnx.parent.mkdir(parents=True, exist_ok=True)
    onnx.write_bytes(b"x")
    helper = base / "vosk_transcribe.py"
    helper.write_text("", encoding="utf-8")
    return {
        "venv": venv,
        "piper": piper,
        "vosk_model": model_dir,
        "piper_model": onnx,
        "helper": helper,
    }


def env_for(files: dict[str, Path]) -> dict[str, str]:
    return {
        "MILES_VOSK_PYTHON": str(files["venv"]),
        "MILES_VOSK_MODEL": str(files["vosk_model"]),
        "MILES_VOSK_HELPER": str(files["helper"]),
        "MILES_PIPER_BIN": str(files["piper"]),
        "MILES_PIPER_MODEL": str(files["piper_model"]),
    }


class _FakeSettings:
    def __init__(self, values: dict[str, object]) -> None:
        self._values = values

    def get(self, key: str, default=None):
        return self._values.get(key, default)


class TestVoskPiperVoiceAvailability(unittest.TestCase):
    def test_moteurs_absents(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            voice = VoskPiperVoice(
                voice_dir=base,
                vosk_python=base / "absent-python",
                vosk_model=base / "absent-model",
                vosk_helper=base / "absent-helper.py",
                piper_bin=base / "absent-piper",
                piper_model=base / "absent.onnx",
            )
            self.assertFalse(voice.available())
            self.assertFalse(voice.stt_available())
            self.assertFalse(voice.tts_available())
            status = voice.status()
        self.assertFalse(status["available"])
        self.assertFalse(status["stt"])
        self.assertFalse(status["tts"])
        self.assertEqual(status["stt_engine"], "vosk")
        self.assertEqual(status["tts_engine"], "piper")

    def test_moteurs_detectes_via_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            files = create_engine_files(Path(tmp))
            env = env_for(files)
            with mock.patch.dict(os.environ, env, clear=True):
                voice = VoskPiperVoice()
            self.assertTrue(voice.available())
            self.assertTrue(voice.stt_available())
            self.assertTrue(voice.tts_available())
            status = voice.status()
            self.assertTrue(status["available"])
            self.assertTrue(status["stt"])
            self.assertTrue(status["tts"])
            # Les chemins ne sont pas exposés dans l'état public.
            self.assertNotIn("path", status)
            self.assertNotIn(str(files["venv"]), json.dumps(status))

    def test_moteur_partiel_stt_seul(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            files = create_engine_files(Path(tmp))
            env = env_for(files)
            env["MILES_PIPER_BIN"] = str(Path(tmp) / "absent-piper")
            with mock.patch.dict(os.environ, env, clear=True):
                voice = VoskPiperVoice()
            self.assertTrue(voice.stt_available())
            self.assertFalse(voice.tts_available())
            self.assertTrue(voice.available())

    def test_settings_prioritaires_sur_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            files = create_engine_files(base / "env")
            settings_dir = base / "settings"
            settings_files = create_engine_files(settings_dir)
            env = env_for(files)
            settings = _FakeSettings(
                {
                    "voice_vosk_python": str(settings_files["venv"]),
                    "voice_vosk_model": str(settings_files["vosk_model"]),
                    "voice_vosk_helper": str(settings_files["helper"]),
                    "voice_piper_bin": str(settings_files["piper"]),
                    "voice_piper_model": str(settings_files["piper_model"]),
                }
            )
            with mock.patch.dict(os.environ, env, clear=True):
                voice = VoskPiperVoice(settings=settings)
            self.assertEqual(voice.vosk_python, settings_files["venv"])
            self.assertEqual(voice.vosk_model, settings_files["vosk_model"])
            self.assertEqual(voice.vosk_helper, settings_files["helper"])
            self.assertEqual(voice.piper_bin, settings_files["piper"])
            self.assertEqual(voice.piper_model, settings_files["piper_model"])

    def test_delais_bornes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            files = create_engine_files(Path(tmp))
            env = env_for(files)
            env["MILES_VOSK_TIMEOUT"] = "9999"
            env["MILES_PIPER_TIMEOUT"] = "2.5"
            with mock.patch.dict(os.environ, env, clear=True):
                voice = VoskPiperVoice()
            self.assertEqual(voice.transcribe_timeout, 300.0)
            self.assertEqual(voice.synthesize_timeout, 2.5)
            env["MILES_VOSK_TIMEOUT"] = "pas-un-nombre"
            env["MILES_PIPER_TIMEOUT"] = "-3"
            with mock.patch.dict(os.environ, env, clear=True):
                voice = VoskPiperVoice()
            self.assertEqual(voice.transcribe_timeout, 45.0)
            self.assertEqual(voice.synthesize_timeout, 60.0)


class TestVoskPiperVoiceTranscribe(unittest.TestCase):
    def _voice(self, tmp: str) -> tuple[VoskPiperVoice, dict[str, Path], Path]:
        base = Path(tmp)
        files = create_engine_files(base)
        voice = VoskPiperVoice(
            voice_dir=base,
            vosk_python=files["venv"],
            vosk_model=files["vosk_model"],
            vosk_helper=files["helper"],
            piper_bin=files["piper"],
            piper_model=files["piper_model"],
        )
        return voice, files, base

    def test_transcription_depuis_octets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, files, base = self._voice(tmp)
            captured: dict[str, object] = {}

            def fake_run(command, input=None, capture_output=None, timeout=None, env=None):
                captured["command"] = list(command)
                captured["timeout"] = timeout
                captured["env"] = env
                wav_path = Path(command[-1])
                captured["wav_exists"] = wav_path.is_file()
                captured["wav_prefix"] = wav_path.read_bytes()[:4]
                return subprocess.CompletedProcess(
                    args=command,
                    returncode=0,
                    stdout=json.dumps({"text": "bonjour miles"}).encode("utf-8"),
                    stderr=b"",
                )

            with mock.patch("subprocess.run", side_effect=fake_run):
                text = voice.transcribe(make_wav(0.2))
        self.assertEqual(text, "bonjour miles")
        command = captured["command"]
        self.assertEqual(command[0], str(files["venv"]))
        self.assertEqual(command[1], str(files["helper"]))
        self.assertIn("--model", command)
        self.assertIn(str(files["vosk_model"]), command)
        self.assertTrue(captured["wav_exists"])
        self.assertEqual(captured["wav_prefix"], b"RIFF")
        self.assertEqual(captured["timeout"], 45.0)
        self.assertEqual(captured["env"]["HOME"], str(base))

    def test_transcription_depuis_chemin(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, base = self._voice(tmp)
            wav_path = base / "entree.wav"
            wav_path.write_bytes(make_wav(0.2))
            fake = subprocess.CompletedProcess(
                args=[],
                returncode=0,
                stdout=json.dumps({"text": "chemin wav"}).encode("utf-8"),
                stderr=b"",
            )
            with mock.patch("subprocess.run", return_value=fake):
                text = voice.transcribe(str(wav_path))
                text_path = voice.transcribe_file(wav_path)
        self.assertEqual(text, "chemin wav")
        self.assertEqual(text_path, "chemin wav")

    def test_transcription_refusee_si_vosk_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            voice = VoskPiperVoice(
                voice_dir=base,
                vosk_python=base / "absent-python",
                vosk_model=base / "absent-model",
                vosk_helper=base / "absent-helper.py",
                piper_bin=base / "absent-piper",
                piper_model=base / "absent.onnx",
            )
            with mock.patch("subprocess.run") as run:
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.transcribe(make_wav(0.2))
        self.assertIn("indisponible", str(ctx.exception).lower())
        run.assert_not_called()

    def test_transcription_wav_invalide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            with mock.patch("subprocess.run") as run:
                with self.assertRaises(VoiceUnavailableError):
                    voice.transcribe(b"pas un wav")
                with self.assertRaises(VoiceUnavailableError):
                    voice.transcribe(make_wav(0.2, rate=44100))
                with self.assertRaises(VoiceUnavailableError):
                    voice.transcribe(make_wav(0.2, channels=2))
                with self.assertRaises(VoiceUnavailableError):
                    voice.transcribe(make_wav(16.0))
        run.assert_not_called()

    def test_transcription_fichier_absent_ou_trop_gros(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, base = self._voice(tmp)
            with self.assertRaises(VoiceUnavailableError):
                voice.transcribe(base / "absent.wav")
            too_big = base / "trop-gros.wav"
            too_big.write_bytes(b"RIFF" + b"\x00" * 800_000)
            with mock.patch("subprocess.run") as run:
                with self.assertRaises(VoiceUnavailableError):
                    voice.transcribe(too_big)
        run.assert_not_called()

    def test_transcription_chemin_avec_espaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "dossier voix"
            files = create_engine_files(base)
            voice = VoskPiperVoice(
                voice_dir=base,
                vosk_python=files["venv"],
                vosk_model=files["vosk_model"],
                vosk_helper=files["helper"],
                piper_bin=files["piper"],
                piper_model=files["piper_model"],
            )
            wav_dir = base / "audio entrant"
            wav_dir.mkdir()
            wav_path = wav_dir / "mon entree.wav"
            wav_path.write_bytes(make_wav(0.2))
            captured: dict[str, object] = {}

            def fake_run(command, input=None, capture_output=None, timeout=None, env=None):
                captured["command"] = list(command)
                captured["env"] = env
                return subprocess.CompletedProcess(
                    args=command,
                    returncode=0,
                    stdout=json.dumps({"text": "espaces ok"}).encode("utf-8"),
                    stderr=b"",
                )

            with mock.patch("subprocess.run", side_effect=fake_run):
                text = voice.transcribe(wav_path)
        self.assertEqual(text, "espaces ok")
        command = captured["command"]
        self.assertEqual(command[0], str(files["venv"]))
        self.assertEqual(command[1], str(files["helper"]))
        self.assertIn(str(files["vosk_model"]), command)
        self.assertEqual(captured["env"]["HOME"], str(base))

    def test_transcription_source_invalide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            with self.assertRaises(VoiceUnavailableError):
                voice.transcribe(123)  # type: ignore[arg-type]

    def test_transcription_echec_sous_processus(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            failed = subprocess.CompletedProcess(
                args=[], returncode=2, stdout=b"", stderr=b"erreur"
            )
            with mock.patch("subprocess.run", return_value=failed):
                with self.assertRaises(VoiceUnavailableError):
                    voice.transcribe(make_wav(0.2))
            with mock.patch(
                "subprocess.run",
                return_value=subprocess.CompletedProcess(
                    args=[], returncode=0, stdout=b"", stderr=b""
                ),
            ):
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.transcribe(make_wav(0.2))
            self.assertIn("vide", str(ctx.exception).lower())
            with mock.patch(
                "subprocess.run",
                return_value=subprocess.CompletedProcess(
                    args=[], returncode=0, stdout=b"pas du json", stderr=b""
                ),
            ):
                with self.assertRaises(VoiceUnavailableError):
                    voice.transcribe(make_wav(0.2))
            with mock.patch(
                "subprocess.run",
                return_value=subprocess.CompletedProcess(
                    args=[], returncode=0, stdout=b'{"error": "modele"}', stderr=b""
                ),
            ):
                with self.assertRaises(VoiceUnavailableError):
                    voice.transcribe(make_wav(0.2))

    def test_transcription_delai_et_oserror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            with mock.patch(
                "subprocess.run",
                side_effect=subprocess.TimeoutExpired(cmd="vosk", timeout=45),
            ):
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.transcribe(make_wav(0.2))
            self.assertIn("délai", str(ctx.exception))
            with mock.patch("subprocess.run", side_effect=OSError("absent")):
                with self.assertRaises(VoiceUnavailableError):
                    voice.transcribe(make_wav(0.2))


class TestVoskPiperVoiceSynthesize(unittest.TestCase):
    def _voice(self, tmp: str) -> tuple[VoskPiperVoice, dict[str, Path], Path]:
        base = Path(tmp)
        files = create_engine_files(base)
        voice = VoskPiperVoice(
            voice_dir=base,
            vosk_python=files["venv"],
            vosk_model=files["vosk_model"],
            vosk_helper=files["helper"],
            piper_bin=files["piper"],
            piper_model=files["piper_model"],
        )
        return voice, files, base

    def test_synthese_piper(self) -> None:
        wav = make_wav(0.2)
        with tempfile.TemporaryDirectory() as tmp:
            voice, files, base = self._voice(tmp)
            captured: dict[str, object] = {}

            def fake_run(command, input=None, capture_output=None, timeout=None, env=None):
                captured["command"] = list(command)
                captured["payload"] = input
                captured["timeout"] = timeout
                captured["env"] = env
                output = Path(command[command.index("-f") + 1])
                output.write_bytes(wav)
                return subprocess.CompletedProcess(
                    args=command, returncode=0, stdout=b"", stderr=b""
                )

            with mock.patch("subprocess.run", side_effect=fake_run):
                result = voice.synthesize("Bonjour, je suis MILES.")
        self.assertEqual(result, wav)
        command = captured["command"]
        self.assertEqual(command[0], str(files["piper"]))
        self.assertIn("-m", command)
        self.assertIn(str(files["piper_model"]), command)
        self.assertIn("Bonjour, je suis MILES.".encode("utf-8"), captured["payload"])
        self.assertEqual(captured["timeout"], 60.0)
        self.assertEqual(captured["env"]["HOME"], str(base))

    def test_synthese_repli_anciens_arguments_piper(self) -> None:
        wav = make_wav(0.2)
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            calls: list[list[str]] = []

            def fake_run(command, input=None, capture_output=None, timeout=None, env=None):
                calls.append(list(command))
                if "--output_file" in command:
                    output = Path(command[command.index("--output_file") + 1])
                    output.write_bytes(wav)
                    return subprocess.CompletedProcess(
                        args=command, returncode=0, stdout=b"", stderr=b""
                    )
                return subprocess.CompletedProcess(
                    args=command, returncode=1, stdout=b"", stderr=b"option inconnue"
                )

            with mock.patch("subprocess.run", side_effect=fake_run):
                result = voice.synthesize("Bonjour")
        self.assertEqual(result, wav)
        self.assertEqual(len(calls), 2)
        self.assertIn("--model", calls[1])
        self.assertIn("--output_file", calls[1])

    def test_synthese_refusee_si_piper_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            files = create_engine_files(base)
            voice = VoskPiperVoice(
                voice_dir=base,
                vosk_python=files["venv"],
                vosk_model=files["vosk_model"],
                vosk_helper=files["helper"],
                piper_bin=base / "absent-piper",
                piper_model=base / "absent.onnx",
            )
            with mock.patch("subprocess.run") as run:
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.synthesize("Bonjour")
        self.assertIn("indisponible", str(ctx.exception).lower())
        run.assert_not_called()

    def test_synthese_texte_long_tronque(self) -> None:
        wav = make_wav(0.2)
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            captured: dict[str, object] = {}

            def fake_run(command, input=None, capture_output=None, timeout=None, env=None):
                captured["payload"] = input
                output = Path(command[command.index("-f") + 1])
                output.write_bytes(wav)
                return subprocess.CompletedProcess(
                    args=command, returncode=0, stdout=b"", stderr=b""
                )

            long_text = "a" * (MAX_TEXT_CHARS + 300)
            with mock.patch("subprocess.run", side_effect=fake_run):
                result = voice.synthesize(long_text)
        self.assertEqual(MAX_TEXT_CHARS, 1200)
        self.assertEqual(len(captured["payload"]), MAX_TEXT_CHARS)
        self.assertEqual(captured["payload"], b"a" * MAX_TEXT_CHARS)
        self.assertEqual(result, wav)

    def test_synthese_audio_trop_volumineux_rejete(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            oversized = b"RIFF" + b"\x00" * MAX_SYNTHESIS_BYTES

            def fake_run(command, input=None, capture_output=None, timeout=None, env=None):
                output = Path(command[command.index("-f") + 1])
                output.write_bytes(oversized)
                return subprocess.CompletedProcess(
                    args=command, returncode=0, stdout=b"", stderr=b""
                )

            with mock.patch("subprocess.run", side_effect=fake_run):
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.synthesize("Bonjour")
        self.assertEqual(MAX_SYNTHESIS_BYTES, 4 * 1024 * 1024)
        self.assertIn("volumineux", str(ctx.exception).lower())

    def test_synthese_texte_vide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            with mock.patch("subprocess.run") as run:
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.synthesize("   ")
        self.assertIn("vide", str(ctx.exception).lower())
        run.assert_not_called()

    def test_synthese_echec_ou_audio_invalide(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            failed = subprocess.CompletedProcess(
                args=[], returncode=1, stdout=b"", stderr=b"erreur"
            )
            with mock.patch("subprocess.run", return_value=failed) as run:
                with self.assertRaises(VoiceUnavailableError):
                    voice.synthesize("Bonjour")
            self.assertEqual(run.call_count, 2)

            def fake_invalid(command, input=None, capture_output=None, timeout=None, env=None):
                output = Path(command[command.index("-f") + 1])
                output.write_bytes(b"not-a-wav")
                return subprocess.CompletedProcess(
                    args=command, returncode=0, stdout=b"", stderr=b""
                )

            with mock.patch("subprocess.run", side_effect=fake_invalid):
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.synthesize("Bonjour")
            self.assertIn("invalide", str(ctx.exception).lower())

    def test_synthese_delai_et_oserror(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            voice, _files, _base = self._voice(tmp)
            with mock.patch(
                "subprocess.run",
                side_effect=subprocess.TimeoutExpired(cmd="piper", timeout=60),
            ):
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.synthesize("Bonjour")
            self.assertIn("délai", str(ctx.exception))
            with mock.patch("subprocess.run", side_effect=OSError("absent")):
                with self.assertRaises(VoiceUnavailableError):
                    voice.synthesize("Bonjour")


class TestVoskPiperVoiceMicrophone(unittest.TestCase):
    def test_microphone_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            voice = VoskPiperVoice(voice_dir=base)
            with mock.patch.object(
                VoskPiperVoice, "microphone_available", return_value=False
            ):
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.transcribe_microphone()
        self.assertIn("microphone", str(ctx.exception).lower())

    def test_transcribe_microphone_verifie_vosk_avant_capture(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            voice = VoskPiperVoice(
                voice_dir=base,
                vosk_python=base / "absent-python",
                vosk_model=base / "absent-model",
                vosk_helper=base / "absent-helper.py",
                piper_bin=base / "absent-piper",
                piper_model=base / "absent.onnx",
            )
            with mock.patch.object(
                VoskPiperVoice, "microphone_available", return_value=True
            ), mock.patch.object(
                VoskPiperVoice, "capture_microphone_wav"
            ) as capture:
                with self.assertRaises(VoiceUnavailableError) as ctx:
                    voice.transcribe_microphone()
            capture.assert_not_called()
        self.assertIn("vosk", str(ctx.exception).lower())
        self.assertIn("indisponible", str(ctx.exception).lower())

    def test_capture_microphone_wav_bornee(self) -> None:
        class FakeRecording:
            def __init__(self, frames: int) -> None:
                self._frames = frames

            def tobytes(self) -> bytes:
                return b"\x00\x00" * self._frames

        calls: dict[str, object] = {}

        class FakeSoundDevice:
            @staticmethod
            def rec(frames, samplerate=16000, channels=1, dtype="int16"):
                calls["frames"] = frames
                calls["samplerate"] = samplerate
                calls["channels"] = channels
                calls["dtype"] = dtype
                return FakeRecording(frames)

            @staticmethod
            def wait():
                calls["wait"] = True

        with tempfile.TemporaryDirectory() as tmp:
            voice = VoskPiperVoice(voice_dir=Path(tmp))
            with mock.patch.dict(sys.modules, {"sounddevice": FakeSoundDevice}):
                data = voice.capture_microphone_wav(seconds=999)
                calls_long = dict(calls)
                calls.clear()
                short = voice.capture_microphone_wav(seconds=0)
                calls_short = dict(calls)
        self.assertEqual(MAX_AUDIO_SECONDS, 15)
        self.assertEqual(MAX_AUDIO_BYTES, 700_000)
        self.assertEqual(calls_long["frames"], 16000 * MAX_AUDIO_SECONDS)
        self.assertEqual(calls_long["samplerate"], 16000)
        self.assertEqual(calls_long["channels"], 1)
        self.assertEqual(calls_long["dtype"], "int16")
        self.assertTrue(calls_long["wait"])
        self.assertLessEqual(len(data), MAX_AUDIO_BYTES)
        with wave.open(io.BytesIO(data), "rb") as handle:
            self.assertEqual(handle.getnframes(), 16000 * MAX_AUDIO_SECONDS)
            self.assertEqual(handle.getframerate(), 16000)
            self.assertEqual(handle.getnchannels(), 1)
            self.assertEqual(handle.getsampwidth(), 2)
        self.assertEqual(calls_short["frames"], int(16000 * 0.2))
        self.assertLessEqual(len(short), MAX_AUDIO_BYTES)


if __name__ == "__main__":
    unittest.main()
