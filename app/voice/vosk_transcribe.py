#!/usr/bin/env python3
"""Transcription locale d'un fichier WAV avec Vosk (exécuté dans le venv voix)."""

from __future__ import annotations

import argparse
import json
import sys
import wave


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
        with wave.open(args.wav, "rb") as handle:
            if (
                handle.getnchannels() != 1
                or handle.getsampwidth() != 2
                or handle.getframerate() != 16000
            ):
                print(json.dumps({"error": "format attendu: WAV 16 kHz mono 16 bits"}))
                return 2
            recognizer = KaldiRecognizer(model, handle.getframerate())
            recognizer.SetWords(False)
            parts: list[str] = []
            while True:
                data = handle.readframes(4000)
                if not data:
                    break
                if recognizer.AcceptWaveform(data):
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
