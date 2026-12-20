#!/usr/bin/env python3
"""Transcription locale d'un fichier WAV avec Vosk (exécuté dans le venv voix).

Accepte tout WAV PCM 16 bits mono/stéréo et le rééchantillonne en 16 kHz mono
(utilisé notamment pour le test de bout en bout Piper -> Vosk).
"""

from __future__ import annotations

import argparse
import array
import json
import sys
import wave


def read_pcm16k(path: str) -> bytes:
    """Lire un WAV PCM 16 bits et retourner du PCM mono 16 kHz 16 bits little-endian."""
    with wave.open(path, "rb") as handle:
        channels = handle.getnchannels()
        width = handle.getsampwidth()
        rate = handle.getframerate()
        frames = handle.getnframes()
        raw = handle.readframes(frames)
    if width != 2:
        raise ValueError("WAV PCM 16 bits requis")
    samples = array.array("h")
    samples.frombytes(raw)
    if sys.byteorder != "little":
        samples.byteswap()
    if channels > 1:
        count = len(samples) // channels
        mono = array.array("h", [0]) * count
        for i in range(count):
            base = i * channels
            total = 0
            for channel in range(channels):
                total += samples[base + channel]
            mono[i] = int(total / channels)
        samples = mono
    if rate != 16000 and len(samples) > 1:
        ratio = rate / 16000.0
        length = max(1, int(len(samples) / ratio))
        resampled = array.array("h", [0]) * length
        last = len(samples) - 1
        for i in range(length):
            position = i * ratio
            index = int(position)
            fraction = position - index
            a = samples[index]
            b = samples[index + 1] if index < last else a
            resampled[i] = int(a + (b - a) * fraction)
        samples = resampled
    if sys.byteorder != "little":
        samples.byteswap()
    return samples.tobytes()


def main() -> int:
    parser = argparse.ArgumentParser(description="Transcription Vosk hors ligne")
    parser.add_argument("--model", required=True)
    parser.add_argument("wav")
    args = parser.parse_args()
    try:
        from vosk import KaldiRecognizer, Model, SetLogLevel
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": "vosk indisponible: " + type(exc).__name__}))
        return 2
    try:
        SetLogLevel(-1)
        model = Model(args.model)
        pcm = read_pcm16k(args.wav)
        if not pcm:
            print(json.dumps({"error": "audio vide"}))
            return 2
        recognizer = KaldiRecognizer(model, 16000)
        recognizer.SetWords(False)
        parts: list[str] = []
        step = 8000
        for offset in range(0, len(pcm), step):
            if recognizer.AcceptWaveform(pcm[offset : offset + step]):
                try:
                    part = json.loads(recognizer.Result() or "{}")
                except ValueError:
                    part = {}
                text = str(part.get("text") or "").strip()
                if text:
                    parts.append(text)
        try:
            final = json.loads(recognizer.FinalResult() or "{}")
        except ValueError:
            final = {}
        text = str(final.get("text") or "").strip()
        if text:
            parts.append(text)
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"error": "transcription impossible: " + type(exc).__name__}))
        return 1
    print(json.dumps({"text": " ".join(parts).strip()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
