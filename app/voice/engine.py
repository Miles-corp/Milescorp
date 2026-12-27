"""Moteur vocal local hors ligne Vosk/Piper (bibliothèque standard uniquement).

Ce module factorise la logique historiquement portée par
``app/interface/companion/voice_local.py`` : validation WAV, exécution
bornée des sous-processus locaux, transcription Vosk et synthèse Piper.
Aucun téléchargement réseau n'est effectué : les binaires et modèles
doivent être présents localement.
"""

from __future__ import annotations

import io
import json
import math
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

MAX_AUDIO_SECONDS = 15
MAX_AUDIO_BYTES = 700_000
MAX_TEXT_CHARS = 1200
MAX_SYNTHESIS_BYTES = 4 * 1024 * 1024
DEFAULT_TRANSCRIBE_TIMEOUT = 45.0
DEFAULT_SYNTHESIZE_TIMEOUT = 60.0
MIN_TIMEOUT = 1.0
MAX_TIMEOUT = 300.0
DEFAULT_VOICE_DIR = "/var/lib/miles-data/miles/voice"


class VoiceEngineError(RuntimeError):
    """Moteur vocal local indisponible ou requête invalide."""


def clamp_timeout(value: Any, default: float) -> float:
    """Borner un délai fourni par la configuration dans [1 s, 300 s]."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number) or number <= 0:
        return default
    return max(MIN_TIMEOUT, min(MAX_TIMEOUT, number))


@dataclass(frozen=True)
class VoiceEngineConfig:
    """Chemins et délais du moteur vocal local."""

    voice_dir: Path
    venv_python: Path
    vosk_model: Path
    vosk_helper: Path
    piper_bin: Path
    piper_model: Path
    transcribe_timeout: float = DEFAULT_TRANSCRIBE_TIMEOUT
    synthesize_timeout: float = DEFAULT_SYNTHESIZE_TIMEOUT

    def stt_available(self) -> bool:
        return bool(
            self.venv_python.is_file()
            and self.vosk_model.is_dir()
            and self.vosk_helper.is_file()
        )

    def tts_available(self) -> bool:
        return bool(
            self.venv_python.is_file()
            and self.piper_bin.is_file()
            and self.piper_model.is_file()
        )

    def status(self) -> dict[str, Any]:
        """État des moteurs, sans jamais exposer de chemin sensible."""
        stt = self.stt_available()
        tts = self.tts_available()
        return {
            "available": bool(stt or tts),
            "stt": stt,
            "tts": tts,
            "stt_engine": "vosk",
            "tts_engine": "piper",
            "stt_model": "vosk-model-small-fr-0.22",
            "tts_model": "fr_FR-siwis-medium",
            "max_seconds": MAX_AUDIO_SECONDS,
        }


def check_wav(data: bytes) -> None:
    """Vérifier qu'un WAV est mono 16 kHz 16 bits et borné en durée/taille."""
    if not data or len(data) < 44:
        raise VoiceEngineError("Audio vide ou tronqué.")
    if len(data) > MAX_AUDIO_BYTES:
        raise VoiceEngineError("Enregistrement trop long (15 s maximum).")
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise VoiceEngineError("Format WAV requis.")
    try:
        with wave.open(io.BytesIO(data), "rb") as handle:
            channels = handle.getnchannels()
            width = handle.getsampwidth()
            rate = handle.getframerate()
            frames = handle.getnframes()
    except (wave.Error, EOFError) as exc:
        raise VoiceEngineError("Fichier WAV illisible.") from exc
    if channels != 1 or width != 2 or rate != 16000:
        raise VoiceEngineError("Format audio attendu : WAV 16 kHz mono 16 bits.")
    if frames <= 0:
        raise VoiceEngineError("Audio vide.")
    if frames / float(rate) > MAX_AUDIO_SECONDS + 0.5:
        raise VoiceEngineError("Enregistrement trop long (15 s maximum).")


def run_subprocess(
    command: list[str],
    payload: bytes | None = None,
    timeout: float = DEFAULT_TRANSCRIBE_TIMEOUT,
    home_dir: Path | str | None = None,
) -> subprocess.CompletedProcess:
    """Exécuter un binaire local avec un environnement fixe et un délai borné."""
    env = {
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
        "LANG": "C.UTF-8",
        "HOME": str(home_dir if home_dir is not None else DEFAULT_VOICE_DIR),
        "PYTHONNOUSERSITE": "1",
    }
    try:
        return subprocess.run(
            command,
            input=payload,
            capture_output=True,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise VoiceEngineError("Le moteur vocal local a dépassé le délai.") from exc
    except OSError as exc:
        raise VoiceEngineError("Moteur vocal local indisponible.") from exc


def _decode_stdout(stdout: Any) -> str:
    if stdout is None:
        return ""
    if isinstance(stdout, bytes):
        return stdout.decode("utf-8", "replace")
    return str(stdout)


class LocalVoiceEngine:
    """Exécution Vosk/Piper paramétrée par une configuration immuable."""

    def __init__(
        self,
        config: VoiceEngineConfig,
        runner: Callable[..., Any] | None = None,
    ) -> None:
        self.config = config
        self._runner = runner

    def status(self) -> dict[str, Any]:
        return self.config.status()

    def available(self) -> bool:
        return bool(self.config.stt_available() or self.config.tts_available())

    def _run(
        self,
        command: list[str],
        payload: bytes | None = None,
        timeout: float = DEFAULT_TRANSCRIBE_TIMEOUT,
    ) -> Any:
        if self._runner is not None:
            return self._runner(command, payload=payload, timeout=timeout)
        return run_subprocess(
            command,
            payload=payload,
            timeout=timeout,
            home_dir=self.config.voice_dir,
        )

    def transcribe_wav_bytes(self, data: bytes) -> str:
        """Transcrire un WAV 16 kHz mono avec Vosk, hors ligne."""
        check_wav(data)
        if not self.config.stt_available():
            raise VoiceEngineError(
                "Reconnaissance vocale locale non installée sur la box."
            )
        cfg = self.config
        with tempfile.TemporaryDirectory(prefix="miles-stt-") as tmp:
            wav_path = Path(tmp) / "input.wav"
            wav_path.write_bytes(data)
            proc = self._run(
                [
                    str(cfg.venv_python),
                    str(cfg.vosk_helper),
                    "--model",
                    str(cfg.vosk_model),
                    str(wav_path),
                ],
                timeout=cfg.transcribe_timeout,
            )
        if proc.returncode != 0:
            raise VoiceEngineError("Transcription locale impossible.")
        raw = _decode_stdout(proc.stdout).strip().splitlines()
        if not raw:
            raise VoiceEngineError("Réponse de transcription vide.")
        try:
            payload = json.loads(raw[-1])
        except ValueError as exc:
            raise VoiceEngineError("Réponse de transcription invalide.") from exc
        if isinstance(payload, dict) and payload.get("error"):
            raise VoiceEngineError("Transcription locale impossible.")
        text = (
            str(payload.get("text") or "").strip()
            if isinstance(payload, dict)
            else ""
        )
        return text[:4000]

    def synthesize_wav_bytes(self, text: str) -> bytes:
        """Synthétiser un texte en WAV avec Piper, hors ligne."""
        clean = " ".join(str(text or "").split())
        if not clean:
            raise VoiceEngineError("Texte vide.")
        clean = clean[:MAX_TEXT_CHARS]
        if not self.config.tts_available():
            raise VoiceEngineError("Synthèse vocale locale non installée sur la box.")
        cfg = self.config
        with tempfile.TemporaryDirectory(prefix="miles-tts-") as tmp:
            output = Path(tmp) / "reply.wav"
            payload = clean.encode("utf-8")
            proc = self._run(
                [str(cfg.piper_bin), "-m", str(cfg.piper_model), "-f", str(output)],
                payload=payload,
                timeout=cfg.synthesize_timeout,
            )
            if proc.returncode != 0 or not output.is_file():
                # Autres versions de Piper : --model / --output_file
                proc = self._run(
                    [
                        str(cfg.piper_bin),
                        "--model",
                        str(cfg.piper_model),
                        "--output_file",
                        str(output),
                    ],
                    payload=payload,
                    timeout=cfg.synthesize_timeout,
                )
            if proc.returncode != 0 or not output.is_file():
                raise VoiceEngineError("Synthèse vocale locale impossible.")
            data = output.read_bytes()
        if len(data) < 44 or data[:4] != b"RIFF":
            raise VoiceEngineError("Audio synthétisé invalide.")
        if len(data) > MAX_SYNTHESIS_BYTES:
            raise VoiceEngineError("Audio synthétisé trop volumineux.")
        return data
