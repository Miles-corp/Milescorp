"""Tests des commandes CLI optionnelles de voix locale (/voice, /say, /listen)."""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from app.config.settings import Settings
from app.interface.cli import CLI
from app.voice.base import VoiceUnavailableError


def make_wav(seconds: float = 0.2) -> bytes:
    import wave

    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(16000)
        handle.writeframes(b"\x00" * int(16000 * seconds) * 2)
    return buffer.getvalue()


def run_command(cli: CLI, command: str) -> str:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        cli._handle_command(command)
    return buffer.getvalue()


def create_engine_files(base: Path) -> dict[str, Path]:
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


class FakeVoice:
    def __init__(
        self,
        *,
        stt: bool = True,
        tts: bool = True,
        transcript: str = "bonjour miles",
        microphone_transcript: str | None = None,
        audio: bytes | None = None,
        transcribe_error: Exception | None = None,
        synthesize_error: Exception | None = None,
    ) -> None:
        self._stt = stt
        self._tts = tts
        self.transcript = transcript
        self.microphone_transcript = microphone_transcript
        self.audio = audio if audio is not None else make_wav()
        self.transcribe_error = transcribe_error
        self.synthesize_error = synthesize_error
        self.transcribed: list[object] = []
        self.synthesized: list[str] = []

    def status(self) -> dict[str, object]:
        return {
            "available": bool(self._stt or self._tts),
            "stt": self._stt,
            "tts": self._tts,
        }

    def available(self) -> bool:
        return bool(self._stt or self._tts)

    def transcribe(self, source) -> str:
        self.transcribed.append(source)
        if self.transcribe_error is not None:
            raise self.transcribe_error
        return self.transcript

    def synthesize(self, text: str) -> bytes:
        self.synthesized.append(text)
        if self.synthesize_error is not None:
            raise self.synthesize_error
        return self.audio

    def transcribe_microphone(self) -> str:
        if self.microphone_transcript is None:
            raise VoiceUnavailableError(
                "Microphone indisponible (aucun backend de capture installé). "
                "Utilisez /listen <fichier.wav>."
            )
        return self.microphone_transcript


class TestCliVoiceCommands(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.output_dir = Path(self.tmp.name) / "out"
        self.env_patch = mock.patch.dict(
            os.environ,
            {
                "MILES_VOICE_ENABLED": "false",
                "MILES_VOICE_OUTPUT_DIR": str(self.output_dir),
                "MILES_VOSK_PYTHON": str(Path(self.tmp.name) / "absent-python"),
                "MILES_VOSK_MODEL": str(Path(self.tmp.name) / "absent-model"),
                "MILES_VOSK_HELPER": str(Path(self.tmp.name) / "absent-helper.py"),
                "MILES_PIPER_BIN": str(Path(self.tmp.name) / "absent-piper"),
                "MILES_PIPER_MODEL": str(Path(self.tmp.name) / "absent.onnx"),
            },
            clear=False,
        )
        self.env_patch.start()
        self.addCleanup(self.env_patch.stop)
        self.settings = Settings()

    def _cli(self, voice=None) -> CLI:
        return CLI(settings=self.settings, provider=None, voice=voice)

    def test_voice_desactivee_par_defaut(self) -> None:
        cli = self._cli(FakeVoice(stt=False, tts=False))
        self.assertFalse(cli._voice_enabled)
        output = run_command(cli, "/voice status")
        self.assertIn("désactivée", output)
        self.assertIn("Vosk", output)
        self.assertIn("Piper", output)
        self.assertIn("indisponible", output)

    def test_voice_status_sans_binaires_reels_ne_plante_pas(self) -> None:
        cli = self._cli()  # VoskPiperVoice réel, binaires absents
        output = run_command(cli, "/voice status")
        self.assertIn("Voix locale : désactivée", output)
        self.assertIn("Reconnaissance vocale (Vosk) : indisponible", output)
        self.assertIn("Synthèse vocale (Piper) : indisponible", output)

    def test_voice_on_off_status(self) -> None:
        cli = self._cli(FakeVoice(stt=True, tts=True))
        output_on = run_command(cli, "/voice on")
        self.assertTrue(cli._voice_enabled)
        self.assertIn("Voix activée", output_on)
        self.assertIn("Reconnaissance vocale (Vosk) : disponible", output_on)
        self.assertIn("Synthèse vocale (Piper) : disponible", output_on)
        output_status = run_command(cli, "/voice status")
        self.assertIn("Voix locale : activée", output_status)
        output_off = run_command(cli, "/voice off")
        self.assertFalse(cli._voice_enabled)
        self.assertIn("désactivée", output_off)
        output_after = run_command(cli, "/voice status")
        self.assertIn("Voix locale : désactivée", output_after)

    def test_voice_on_sans_moteurs_ne_plante_pas(self) -> None:
        cli = self._cli(FakeVoice(stt=False, tts=False))
        output = run_command(cli, "/voice on")
        self.assertTrue(cli._voice_enabled)
        self.assertIn("indisponible", output)
        self.assertIn("mode texte reste utilisable", output)

    def test_voice_commande_invalide(self) -> None:
        cli = self._cli(FakeVoice())
        output = run_command(cli, "/voice peut-etre")
        self.assertIn("Usage : /voice on | /voice off | /voice status", output)

    def test_voice_arguments_surnumeraires_refuses(self) -> None:
        cli = self._cli(FakeVoice())
        output = run_command(cli, "/voice on extra")
        self.assertIn("Usage : /voice on | /voice off | /voice status", output)
        self.assertFalse(cli._voice_enabled)
        output_status = run_command(cli, "/voice status extra")
        self.assertIn("Usage : /voice on | /voice off | /voice status", output_status)

    def test_say_refuse_si_voix_desactivee(self) -> None:
        voice = FakeVoice()
        cli = self._cli(voice)
        output = run_command(cli, "/say Bonjour")
        self.assertIn("Voix désactivée", output)
        self.assertEqual(voice.synthesized, [])
        self.assertFalse(self.output_dir.exists())

    def test_say_sans_texte_affiche_usage(self) -> None:
        voice = FakeVoice()
        cli = self._cli(voice)
        run_command(cli, "/voice on")
        output = run_command(cli, "/say")
        self.assertIn("Usage : /say <texte>", output)
        self.assertEqual(voice.synthesized, [])

    def test_say_ecrit_le_fichier_wav(self) -> None:
        wav = make_wav(0.2)
        voice = FakeVoice(audio=wav)
        cli = self._cli(voice)
        run_command(cli, "/voice on")
        output = run_command(cli, "/say Bonjour MILES")
        self.assertEqual(voice.synthesized, ["Bonjour MILES"])
        self.assertIn("Audio synthétisé", output)
        files = list(self.output_dir.glob("say-*.wav"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_bytes(), wav)
        self.assertIn(str(files[0]), output)

    def test_say_erreur_moteur_sans_crash(self) -> None:
        voice = FakeVoice(
            synthesize_error=VoiceUnavailableError("Piper absent")
        )
        cli = self._cli(voice)
        run_command(cli, "/voice on")
        output = run_command(cli, "/say Bonjour")
        self.assertIn("Synthèse vocale indisponible", output)
        self.assertIn("Piper absent", output)
        self.assertFalse(self.output_dir.exists())

    def test_listen_refuse_si_voix_desactivee(self) -> None:
        voice = FakeVoice()
        cli = self._cli(voice)
        output = run_command(cli, "/listen fichier.wav")
        self.assertIn("Voix désactivée", output)
        self.assertEqual(voice.transcribed, [])

    def test_listen_fichier_wav_transcrit(self) -> None:
        wav_path = Path(self.tmp.name) / "entree.wav"
        wav_path.write_bytes(make_wav(0.2))
        voice = FakeVoice(transcript="ouvre le dossier")
        cli = self._cli(voice)
        run_command(cli, "/voice on")
        output = run_command(cli, f"/listen {wav_path}")
        self.assertIn("Transcription : ouvre le dossier", output)
        self.assertEqual(len(voice.transcribed), 1)
        self.assertEqual(Path(voice.transcribed[0]), wav_path)

    def test_listen_fichier_introuvable(self) -> None:
        voice = FakeVoice()
        cli = self._cli(voice)
        run_command(cli, "/voice on")
        output = run_command(cli, "/listen absent.wav")
        self.assertIn("introuvable", output)
        self.assertEqual(voice.transcribed, [])

    def test_listen_micro_indisponible_message_clair(self) -> None:
        voice = FakeVoice(microphone_transcript=None)
        cli = self._cli(voice)
        run_command(cli, "/voice on")
        output = run_command(cli, "/listen")
        self.assertIn("Microphone indisponible", output)
        self.assertIn("/listen <fichier.wav>", output)

    def test_listen_micro_disponible_transcrit(self) -> None:
        voice = FakeVoice(microphone_transcript="allume la lampe")
        cli = self._cli(voice)
        run_command(cli, "/voice on")
        output = run_command(cli, "/listen")
        self.assertIn("Transcription : allume la lampe", output)

    def test_listen_echec_initialisation_voix_sans_crash(self) -> None:
        cli = self._cli()
        cli._voice_enabled = True
        with mock.patch.object(
            CLI, "_get_voice", side_effect=VoiceUnavailableError("initialisation ratée")
        ):
            out_unavailable = run_command(cli, "/listen")
        self.assertIn(
            "Reconnaissance vocale indisponible : initialisation ratée",
            out_unavailable,
        )
        with mock.patch.object(
            CLI, "_get_voice", side_effect=RuntimeError("panne")
        ):
            out_runtime = run_command(cli, "/listen")
        self.assertIn("Reconnaissance vocale impossible : RuntimeError.", out_runtime)
        self.assertNotIn("Traceback", out_unavailable + out_runtime)

    def test_chemins_avec_espaces_wav_et_sortie(self) -> None:
        base = Path(self.tmp.name) / "dossier avec espaces"
        base.mkdir(parents=True, exist_ok=True)
        wav = make_wav(0.2)
        wav_path = base / "entree voix.wav"
        wav_path.write_bytes(wav)
        output_dir = base / "sortie audio"
        voice = FakeVoice(transcript="chemin espaces", audio=wav)
        with mock.patch.dict(
            os.environ, {"MILES_VOICE_OUTPUT_DIR": str(output_dir)}, clear=False
        ):
            cli = CLI(settings=Settings(), provider=None, voice=voice)
            run_command(cli, "/voice on")
            say_output = run_command(cli, "/say Bonjour")
            listen_output = run_command(cli, f"/listen {wav_path}")
        self.assertIn("Audio synthétisé", say_output)
        files = list(output_dir.glob("say-*.wav"))
        self.assertEqual(len(files), 1)
        self.assertEqual(files[0].read_bytes(), wav)
        self.assertIn("Transcription : chemin espaces", listen_output)
        self.assertEqual(Path(voice.transcribed[0]), wav_path)

    def test_listen_erreur_moteur_sans_crash(self) -> None:
        wav_path = Path(self.tmp.name) / "entree.wav"
        wav_path.write_bytes(make_wav(0.2))
        voice = FakeVoice(
            transcribe_error=VoiceUnavailableError("Vosk absent")
        )
        cli = self._cli(voice)
        run_command(cli, "/voice on")
        output = run_command(cli, f"/listen {wav_path}")
        self.assertIn("Reconnaissance vocale indisponible", output)
        self.assertIn("Vosk absent", output)
        self.assertNotIn("Traceback", output)

    def test_help_mentionne_les_commandes_vocales(self) -> None:
        cli = self._cli(FakeVoice())
        output = run_command(cli, "/help")
        self.assertIn("/voice on|off|status", output)
        self.assertIn("/listen", output)
        self.assertIn("/say", output)

    def test_chaine_complete_cli_adapter_avec_subprocess_simule(self) -> None:
        base = Path(self.tmp.name)
        files = create_engine_files(base)
        wav = make_wav(0.2)
        wav_path = base / "entree.wav"
        wav_path.write_bytes(wav)
        env = {
            "MILES_VOICE_ENABLED": "false",
            "MILES_VOICE_OUTPUT_DIR": str(self.output_dir),
            "MILES_VOSK_PYTHON": str(files["venv"]),
            "MILES_VOSK_MODEL": str(files["vosk_model"]),
            "MILES_VOSK_HELPER": str(files["helper"]),
            "MILES_PIPER_BIN": str(files["piper"]),
            "MILES_PIPER_MODEL": str(files["piper_model"]),
        }

        def fake_run(command, input=None, capture_output=None, timeout=None, env=None):
            if command[0] == str(files["piper"]):
                output = Path(command[command.index("-f") + 1])
                output.write_bytes(wav)
                return subprocess.CompletedProcess(
                    args=command, returncode=0, stdout=b"", stderr=b""
                )
            return subprocess.CompletedProcess(
                args=command,
                returncode=0,
                stdout=json.dumps({"text": "transcription test"}).encode("utf-8"),
                stderr=b"",
            )

        with mock.patch.dict(os.environ, env, clear=False):
            cli = CLI(settings=Settings(), provider=None)
            status = run_command(cli, "/voice status")
            self.assertIn("Vosk) : disponible", status)
            self.assertIn("Piper) : disponible", status)
            run_command(cli, "/voice on")
            with mock.patch("subprocess.run", side_effect=fake_run) as run:
                say_output = run_command(cli, "/say Bonjour")
                listen_output = run_command(cli, f"/listen {wav_path}")
        self.assertIn("Audio synthétisé", say_output)
        self.assertEqual(len(list(self.output_dir.glob("say-*.wav"))), 1)
        self.assertIn("Transcription : transcription test", listen_output)
        self.assertEqual(run.call_count, 2)


if __name__ == "__main__":
    unittest.main()
