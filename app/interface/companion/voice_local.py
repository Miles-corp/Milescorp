"""Voix locale hors ligne sur la box (Vosk pour la reconnaissance, Piper pour la synthèse).

Les binaires et modèles vivent sur la partition persistante
`/var/lib/miles-data/miles/voice` (appartenant à `miles`) afin de survivre
aux mises à jour A/B sans nécessiter de privilège root.
Le Companion appelle ces fonctions uniquement pour une session authentifiée.
Aucun audio n'est conservé : les fichiers temporaires sont supprimés.

La logique commune est factorisée dans `app.voice.engine` ; ce module conserve
les noms historiques (`VoiceLocalError`, `VENV_PYTHON`, `_run`, etc.) et les
surcharges utilisées par les tests existants.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Any

from app.voice.engine import (
    DEFAULT_SYNTHESIZE_TIMEOUT,
    DEFAULT_TRANSCRIBE_TIMEOUT,
    MAX_AUDIO_BYTES,
    MAX_AUDIO_SECONDS,
    MAX_TEXT_CHARS,
    LocalVoiceEngine,
    VoiceEngineConfig,
    VoiceEngineError,
    check_wav,
    run_subprocess,
)

VOICE_DIR = Path(os.environ.get("MILES_VOICE_DIR", "/var/lib/miles-data/miles/voice"))
VENV_PYTHON = VOICE_DIR / "venv" / "bin" / "python"
PIPER_BIN = VOICE_DIR / "venv" / "bin" / "piper"
VOSK_MODEL = VOICE_DIR / "models" / "vosk-fr"
PIPER_MODEL = VOICE_DIR / "models" / "piper" / "fr_FR-siwis-medium.onnx"
HELPER_DIR = Path(__file__).resolve().parents[2] / "voice"
VOSK_HELPER = HELPER_DIR / "vosk_transcribe.py"

# Conservés pour compatibilité d'import (mêmes valeurs que le moteur).
__all__ = [
    "MAX_AUDIO_BYTES",
    "MAX_AUDIO_SECONDS",
    "MAX_TEXT_CHARS",
    "PIPER_BIN",
    "PIPER_MODEL",
    "VENV_PYTHON",
    "VOICE_DIR",
    "VOSK_HELPER",
    "VOSK_MODEL",
    "VoiceLocalError",
    "status",
    "synthesize_wav_bytes",
    "transcribe_wav_bytes",
]


class VoiceLocalError(RuntimeError):
    """Moteur vocal local indisponible ou requête invalide."""


def _engine() -> LocalVoiceEngine:
    config = VoiceEngineConfig(
        voice_dir=VOICE_DIR,
        venv_python=VENV_PYTHON,
        vosk_model=VOSK_MODEL,
        vosk_helper=VOSK_HELPER,
        piper_bin=PIPER_BIN,
        piper_model=PIPER_MODEL,
        transcribe_timeout=DEFAULT_TRANSCRIBE_TIMEOUT,
        synthesize_timeout=DEFAULT_SYNTHESIZE_TIMEOUT,
    )
    # Le runner résout `_run` au moment de l'appel : les tests qui remplacent
    # `voice_local._run` continuent de fonctionner.
    return LocalVoiceEngine(config, runner=_run)


def status() -> dict[str, Any]:
    """État des moteurs locaux, sans jamais exposer de chemin sensible."""
    return _engine().status()


def _check_wav(data: bytes) -> None:
    try:
        check_wav(data)
    except VoiceEngineError as exc:
        raise VoiceLocalError(str(exc)) from exc


def _run(
    command: list[str],
    payload: bytes | None = None,
    timeout: float = 45.0,
) -> subprocess.CompletedProcess:
    try:
        return run_subprocess(command, payload=payload, timeout=timeout, home_dir=VOICE_DIR)
    except VoiceEngineError as exc:
        raise VoiceLocalError(str(exc)) from exc


def transcribe_wav_bytes(data: bytes) -> str:
    """Transcrire un WAV 16 kHz mono avec Vosk, hors ligne."""
    try:
        return _engine().transcribe_wav_bytes(data)
    except VoiceEngineError as exc:
        raise VoiceLocalError(str(exc)) from exc


def synthesize_wav_bytes(text: str) -> bytes:
    """Synthétiser un texte en WAV avec Piper, hors ligne."""
    try:
        return _engine().synthesize_wav_bytes(text)
    except VoiceEngineError as exc:
        raise VoiceLocalError(str(exc)) from exc
