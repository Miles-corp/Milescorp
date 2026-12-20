"""Voix locale hors ligne sur la box (Vosk pour la reconnaissance, Piper pour la synthèse).

Les binaires et modèles vivent sur la partition persistante
`/var/lib/miles-data/miles/voice` (appartenant à `miles`) afin de survivre
aux mises à jour A/B sans nécessiter de privilège root.
Le Companion appelle ces fonctions uniquement pour une session authentifiée.
Aucun audio n'est conservé : les fichiers temporaires sont supprimés.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

VOICE_DIR = Path(os.environ.get("MILES_VOICE_DIR", "/var/lib/miles-data/miles/voice"))
VENV_PYTHON = VOICE_DIR / "venv" / "bin" / "python"
PIPER_BIN = VOICE_DIR / "venv" / "bin" / "piper"
VOSK_MODEL = VOICE_DIR / "models" / "vosk-fr"
PIPER_MODEL = VOICE_DIR / "models" / "piper" / "fr_FR-siwis-medium.onnx"
HELPER_DIR = Path(__file__).resolve().parents[2] / "voice"
VOSK_HELPER = HELPER_DIR / "vosk_transcribe.py"

MAX_AUDIO_SECONDS = 15
MAX_AUDIO_BYTES = 700_000
MAX_TEXT_CHARS = 1200


class VoiceLocalError(RuntimeError):
    """Moteur vocal local indisponible ou requête invalide."""


def status() -> dict[str, Any]:
    """État des moteurs locaux, sans jamais exposer de chemin sensible."""
    stt = bool(VENV_PYTHON.is_file() and VOSK_MODEL.is_dir() and VOSK_HELPER.is_file())
    tts = bool(VENV_PYTHON.is_file() and PIPER_BIN.is_file() and PIPER_MODEL.is_file())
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


def _check_wav(data: bytes) -> None:
    if not data or len(data) < 44:
        raise VoiceLocalError("Audio vide ou tronqué.")
    if len(data) > MAX_AUDIO_BYTES:
        raise VoiceLocalError("Enregistrement trop long (15 s maximum).")
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise VoiceLocalError("Format WAV requis.")
    try:
        with wave.open(io.BytesIO(data), "rb") as handle:
            channels = handle.getnchannels()
            width = handle.getsampwidth()
            rate = handle.getframerate()
            frames = handle.getnframes()
    except (wave.Error, EOFError) as exc:
        raise VoiceLocalError("Fichier WAV illisible.") from exc
    if channels != 1 or width != 2 or rate != 16000:
        raise VoiceLocalError("Format audio attendu : WAV 16 kHz mono 16 bits.")
    if frames <= 0:
        raise VoiceLocalError("Audio vide.")
    if frames / float(rate) > MAX_AUDIO_SECONDS + 0.5:
        raise VoiceLocalError("Enregistrement trop long (15 s maximum).")


def _run(command: list[str], payload: bytes | None = None, timeout: float = 45.0) -> subprocess.CompletedProcess:
    env = {
        "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
        "LANG": "C.UTF-8",
        "HOME": str(VOICE_DIR),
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
        raise VoiceLocalError("Le moteur vocal local a dépassé le délai.") from exc
    except OSError as exc:
        raise VoiceLocalError("Moteur vocal local indisponible.") from exc


def transcribe_wav_bytes(data: bytes) -> str:
    """Transcrire un WAV 16 kHz mono avec Vosk, hors ligne."""
    _check_wav(data)
    if not (VENV_PYTHON.is_file() and VOSK_MODEL.is_dir() and VOSK_HELPER.is_file()):
        raise VoiceLocalError("Reconnaissance vocale locale non installée sur la box.")
    with tempfile.TemporaryDirectory(prefix="miles-stt-") as tmp:
        wav_path = Path(tmp) / "input.wav"
        wav_path.write_bytes(data)
        proc = _run([str(VENV_PYTHON), str(VOSK_HELPER), "--model", str(VOSK_MODEL), str(wav_path)])
    if proc.returncode != 0:
        raise VoiceLocalError("Transcription locale impossible.")
    raw = proc.stdout.decode("utf-8", "replace").strip().splitlines()
    if not raw:
        raise VoiceLocalError("Réponse de transcription vide.")
    try:
        payload = json.loads(raw[-1])
    except ValueError as exc:
        raise VoiceLocalError("Réponse de transcription invalide.") from exc
    if isinstance(payload, dict) and payload.get("error"):
        raise VoiceLocalError("Transcription locale impossible.")
    text = str(payload.get("text") or "").strip() if isinstance(payload, dict) else ""
    return text[:4000]


def synthesize_wav_bytes(text: str) -> bytes:
    """Synthétiser un texte en WAV avec Piper, hors ligne."""
    clean = " ".join(str(text or "").split())
    if not clean:
        raise VoiceLocalError("Texte vide.")
    clean = clean[:MAX_TEXT_CHARS]
    if not (VENV_PYTHON.is_file() and PIPER_BIN.is_file() and PIPER_MODEL.is_file()):
        raise VoiceLocalError("Synthèse vocale locale non installée sur la box.")
    with tempfile.TemporaryDirectory(prefix="miles-tts-") as tmp:
        output = Path(tmp) / "reply.wav"
        payload = clean.encode("utf-8")
        proc = _run(
            [str(PIPER_BIN), "-m", str(PIPER_MODEL), "-f", str(output)],
            payload=payload,
            timeout=60.0,
        )
        if proc.returncode != 0 or not output.is_file():
            # Autres versions de Piper : --model / --output_file
            proc = _run(
                [str(PIPER_BIN), "--model", str(PIPER_MODEL), "--output_file", str(output)],
                payload=payload,
                timeout=60.0,
            )
        if proc.returncode != 0 or not output.is_file():
            raise VoiceLocalError("Synthèse vocale locale impossible.")
        data = output.read_bytes()
    if len(data) < 44 or data[:4] != b"RIFF":
        raise VoiceLocalError("Audio synthétisé invalide.")
    if len(data) > 4 * 1024 * 1024:
        raise VoiceLocalError("Audio synthétisé trop volumineux.")
    return data
