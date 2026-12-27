"""Interface vocale optionnelle de MILES.

Ce composant est isolé : s'il n'est pas disponible, le programme fonctionne
normalement en mode texte. Aucune dépendance vocale tierce n'est requise pour
démarrer : l'adaptateur local réel s'appuie sur les binaires et modèles
Vosk/Piper déjà présents sur la machine (aucun téléchargement réseau).

``VoiceInterface`` est conservée pour compatibilité (imports et tests
existants). ``VoskPiperVoice`` expose l'adaptateur local configurable.
"""

from __future__ import annotations

import io
import os
import wave
from pathlib import Path
from typing import Any

from app.voice.engine import (
    DEFAULT_SYNTHESIZE_TIMEOUT,
    DEFAULT_TRANSCRIBE_TIMEOUT,
    DEFAULT_VOICE_DIR,
    MAX_AUDIO_BYTES,
    MAX_AUDIO_SECONDS,
    LocalVoiceEngine,
    VoiceEngineConfig,
    VoiceEngineError,
    clamp_timeout,
)


class VoiceUnavailableError(Exception):
    """Le composant vocal n'est pas disponible."""


def _setting_value(settings: Any, key: str) -> str | None:
    if settings is None:
        return None
    if isinstance(settings, dict):
        value = settings.get(key)
    else:
        getter = getattr(settings, "get", None)
        if not callable(getter):
            return None
        try:
            value = getter(key)
        except Exception:  # noqa: BLE001 — réglage illisible = absent
            return None
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _env_value(name: str) -> str | None:
    value = os.environ.get(name)
    if value is None:
        return None
    text = value.strip()
    return text or None


def _first_value(settings: Any, settings_keys: tuple[str, ...], env_names: tuple[str, ...]) -> str | None:
    for key in settings_keys:
        candidate = _setting_value(settings, key)
        if candidate:
            return candidate
    for name in env_names:
        candidate = _env_value(name)
        if candidate:
            return candidate
    return None


def _resolve_path(
    settings: Any,
    settings_keys: tuple[str, ...],
    env_names: tuple[str, ...],
    default: Path,
) -> Path:
    candidate = _first_value(settings, settings_keys, env_names)
    if candidate:
        return Path(candidate).expanduser()
    return default


class VoskPiperVoice:
    """Adaptateur vocal local réel (Vosk pour STT, Piper pour TTS).

    Les chemins et délais sont configurables par settings (clés
    ``voice_vosk_python``, ``voice_vosk_model``, ``voice_vosk_helper``,
    ``voice_piper_bin``, ``voice_piper_model``, ``voice_vosk_timeout``,
    ``voice_piper_timeout``, ``voice_dir``) ou par variables d'environnement
    (``MILES_VOSK_PYTHON``, ``MILES_VOSK_MODEL``, ``MILES_VOSK_HELPER``,
    ``MILES_VOSK_TIMEOUT``, ``MILES_PIPER_BIN``, ``MILES_PIPER_MODEL``,
    ``MILES_PIPER_TIMEOUT``, ``MILES_VOICE_DIR``). Les valeurs par défaut
    reprennent l'organisation de la box
    (``/var/lib/miles-data/miles/voice``).

    Aucun accès réseau n'est effectué. Les sous-processus sont exécutés sans
    shell, avec un environnement minimal et un délai borné.
    """

    def __init__(
        self,
        settings: Any = None,
        *,
        voice_dir: str | Path | None = None,
        vosk_python: str | Path | None = None,
        vosk_model: str | Path | None = None,
        vosk_helper: str | Path | None = None,
        piper_bin: str | Path | None = None,
        piper_model: str | Path | None = None,
        transcribe_timeout: float | None = None,
        synthesize_timeout: float | None = None,
        runner: Any = None,
    ) -> None:
        if voice_dir is not None:
            resolved_dir = Path(voice_dir).expanduser()
        else:
            base = _first_value(settings, ("voice_dir",), ("MILES_VOICE_DIR",))
            resolved_dir = Path(base).expanduser() if base else Path(DEFAULT_VOICE_DIR)

        default_python = resolved_dir / "venv" / "bin" / "python"
        default_piper = resolved_dir / "venv" / "bin" / "piper"
        default_vosk_model = resolved_dir / "models" / "vosk-fr"
        default_piper_model = (
            resolved_dir / "models" / "piper" / "fr_FR-siwis-medium.onnx"
        )
        default_helper = Path(__file__).resolve().parent / "vosk_transcribe.py"

        resolved_python = (
            Path(vosk_python).expanduser()
            if vosk_python is not None
            else _resolve_path(
                settings,
                ("voice_vosk_python",),
                ("MILES_VOSK_PYTHON",),
                default_python,
            )
        )
        resolved_vosk_model = (
            Path(vosk_model).expanduser()
            if vosk_model is not None
            else _resolve_path(
                settings,
                ("voice_vosk_model",),
                ("MILES_VOSK_MODEL",),
                default_vosk_model,
            )
        )
        resolved_helper = (
            Path(vosk_helper).expanduser()
            if vosk_helper is not None
            else _resolve_path(
                settings,
                ("voice_vosk_helper",),
                ("MILES_VOSK_HELPER",),
                default_helper,
            )
        )
        resolved_piper = (
            Path(piper_bin).expanduser()
            if piper_bin is not None
            else _resolve_path(
                settings,
                ("voice_piper_bin",),
                ("MILES_PIPER_BIN",),
                default_piper,
            )
        )
        resolved_piper_model = (
            Path(piper_model).expanduser()
            if piper_model is not None
            else _resolve_path(
                settings,
                ("voice_piper_model",),
                ("MILES_PIPER_MODEL",),
                default_piper_model,
            )
        )

        if transcribe_timeout is None:
            transcribe_timeout = _first_value(
                settings,
                ("voice_vosk_timeout", "voice_transcribe_timeout"),
                ("MILES_VOSK_TIMEOUT",),
            )
        if synthesize_timeout is None:
            synthesize_timeout = _first_value(
                settings,
                ("voice_piper_timeout", "voice_synthesize_timeout"),
                ("MILES_PIPER_TIMEOUT",),
            )
        resolved_transcribe_timeout = clamp_timeout(
            transcribe_timeout, DEFAULT_TRANSCRIBE_TIMEOUT
        )
        resolved_synthesize_timeout = clamp_timeout(
            synthesize_timeout, DEFAULT_SYNTHESIZE_TIMEOUT
        )

        self._config = VoiceEngineConfig(
            voice_dir=resolved_dir,
            venv_python=resolved_python,
            vosk_model=resolved_vosk_model,
            vosk_helper=resolved_helper,
            piper_bin=resolved_piper,
            piper_model=resolved_piper_model,
            transcribe_timeout=resolved_transcribe_timeout,
            synthesize_timeout=resolved_synthesize_timeout,
        )
        self._engine = LocalVoiceEngine(self._config, runner=runner)

    # --- Lecture seule de la configuration (diagnostic) ---

    @property
    def vosk_python(self) -> Path:
        return self._config.venv_python

    @property
    def vosk_model(self) -> Path:
        return self._config.vosk_model

    @property
    def vosk_helper(self) -> Path:
        return self._config.vosk_helper

    @property
    def piper_bin(self) -> Path:
        return self._config.piper_bin

    @property
    def piper_model(self) -> Path:
        return self._config.piper_model

    @property
    def transcribe_timeout(self) -> float:
        return self._config.transcribe_timeout

    @property
    def synthesize_timeout(self) -> float:
        return self._config.synthesize_timeout

    # --- Disponibilité ---

    def stt_available(self) -> bool:
        """Vosk (interpréteur, helper et modèle) est-il présent ?"""
        return self._config.stt_available()

    def tts_available(self) -> bool:
        """Piper (interpréteur, binaire et modèle) est-il présent ?"""
        return self._config.tts_available()

    def available(self) -> bool:
        """Vrai si au moins un moteur local (Vosk ou Piper) est disponible."""
        return self._engine.available()

    def status(self) -> dict[str, Any]:
        """État des moteurs, sans jamais exposer de chemin sensible."""
        return self._engine.status()

    # --- Transcription ---

    def transcribe(self, source: bytes | bytearray | memoryview | str | Path) -> str:
        """Transcrire un WAV (octets ou chemin), hors ligne.

        Lève ``VoiceUnavailableError`` si Vosk est absent, si le WAV est
        invalide ou si le sous-processus échoue/dépasse le délai.
        """
        if not self.stt_available():
            raise VoiceUnavailableError(
                "Reconnaissance vocale locale indisponible "
                "(Vosk non installé ou modèle absent)."
            )
        if isinstance(source, (bytes, bytearray, memoryview)):
            data = bytes(source)
        elif isinstance(source, (str, Path)):
            path = Path(source).expanduser()
            try:
                if not path.is_file():
                    raise VoiceUnavailableError(
                        f"Fichier WAV introuvable : {path.name or path}"
                    )
                if path.stat().st_size > MAX_AUDIO_BYTES:
                    raise VoiceUnavailableError(
                        "Enregistrement trop long (15 s maximum)."
                    )
                with path.open("rb") as handle:
                    data = handle.read(MAX_AUDIO_BYTES + 1)
            except VoiceUnavailableError:
                raise
            except OSError as exc:
                raise VoiceUnavailableError(
                    "Lecture du fichier WAV impossible."
                ) from exc
        else:
            raise VoiceUnavailableError(
                "Source audio invalide : attendu des octets WAV ou un chemin."
            )
        try:
            return self._engine.transcribe_wav_bytes(data)
        except VoiceEngineError as exc:
            raise VoiceUnavailableError(str(exc)) from exc

    def transcribe_file(self, path: str | Path) -> str:
        """Alias explicite de ``transcribe`` pour un fichier WAV."""
        return self.transcribe(path)

    # --- Synthèse ---

    def synthesize(self, text: str) -> bytes:
        """Synthétiser un texte en WAV (octets), hors ligne."""
        if not self.tts_available():
            raise VoiceUnavailableError(
                "Synthèse vocale locale indisponible "
                "(Piper non installé ou modèle absent)."
            )
        try:
            return self._engine.synthesize_wav_bytes(text)
        except VoiceEngineError as exc:
            raise VoiceUnavailableError(str(exc)) from exc

    # --- Microphone optionnel (aucune dépendance obligatoire) ---

    @staticmethod
    def microphone_available() -> bool:
        """Indiquer si une capture micro optionnelle (sounddevice) est présente."""
        try:
            import sounddevice  # noqa: F401 — détection uniquement
            return True
        except Exception:  # noqa: BLE001 — module absent ou inutilisable
            return False

    def capture_microphone_wav(self, seconds: float = 5.0) -> bytes:
        """Capturer quelques secondes en WAV 16 kHz mono si un backend existe."""
        try:
            import sounddevice as sd
        except Exception as exc:  # noqa: BLE001
            raise VoiceUnavailableError(
                "Microphone indisponible (aucun backend de capture installé). "
                "Utilisez /listen <fichier.wav>."
            ) from exc
        try:
            bounded = max(0.2, min(float(seconds), float(MAX_AUDIO_SECONDS)))
            frames = int(16000 * bounded)
            recording = sd.rec(frames, samplerate=16000, channels=1, dtype="int16")
            sd.wait()
            raw = recording.tobytes()
        except Exception as exc:  # noqa: BLE001 — erreur matérielle/backend
            raise VoiceUnavailableError("Capture microphone impossible.") from exc
        buffer = io.BytesIO()
        with wave.open(buffer, "wb") as handle:
            handle.setnchannels(1)
            handle.setsampwidth(2)
            handle.setframerate(16000)
            handle.writeframes(raw)
        return buffer.getvalue()

    def transcribe_microphone(self, seconds: float = 5.0) -> str:
        """Capturer puis transcrire le microphone (si backend disponible)."""
        if not self.microphone_available():
            raise VoiceUnavailableError(
                "Microphone indisponible (aucun backend de capture installé). "
                "Utilisez /listen <fichier.wav>."
            )
        # Vérifier Vosk AVANT la capture : pas d'enregistrement inutile de 5 s
        # si le moteur de reconnaissance est absent.
        if not self.stt_available():
            raise VoiceUnavailableError(
                "Reconnaissance vocale locale indisponible "
                "(Vosk non installé ou modèle absent)."
            )
        return self.transcribe(self.capture_microphone_wav(seconds))


class VoiceInterface:
    """Interface vocale optionnelle (compatibilité historique).

    S'appuie désormais sur ``VoskPiperVoice`` : si aucun moteur local n'est
    présent et que ``enabled=True``, ``VoiceUnavailableError`` est levée.
    """

    def __init__(self, enabled: bool = False, settings: Any = None) -> None:
        self._voice = VoskPiperVoice(settings=settings)
        self.enabled = bool(enabled) and self._check_dependencies()
        if enabled and not self.enabled:
            raise VoiceUnavailableError(
                "Dépendances vocales non installées. "
                "Le programme fonctionne en mode texte uniquement."
            )

    def _check_dependencies(self) -> bool:
        """Vérifier si au moins un moteur vocal local est disponible."""
        return self._voice.available()

    def speak(self, text: str) -> bytes:
        """Synthétiser le texte en WAV et retourner les octets (sans lecture audio)."""
        if not self.enabled:
            raise VoiceUnavailableError("Interface vocale non activée.")
        return self._voice.synthesize(text)

    def listen(self) -> str:
        """Écouter le microphone et retourner le texte reconnu."""
        if not self.enabled:
            raise VoiceUnavailableError("Interface vocale non activée.")
        return self._voice.transcribe_microphone()
