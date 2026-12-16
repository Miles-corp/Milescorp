"""Bande son synthétisée de l'intro MILES (10 s, 48 kHz stéréo, WAV 16 bits).

Repères synchronisés avec build_intro.py :
  0.0-1.8  nappe sombre, montée douce
  1.8-5.1  souffle de descente + bourdonnement du médaillon
  5.16     « clic » d'emboîtement : impact métallique, sub, shimmer, nappe bleue
  6.67     déclic de détachement + whoosh de vol vers le logo de l'interface
  8.8      chime de pose discret, fondu au silence
"""

from __future__ import annotations

import math
import wave
from pathlib import Path

import numpy as np

SR = 48000
DURATION = 10.0
N = int(SR * DURATION)
T = np.arange(N) / SR
OUT = Path(__file__).resolve().parent / "intro_audio.wav"


def env_ar(start: float, attack: float, decay: float, end: float | None = None) -> np.ndarray:
    e = np.zeros(N)
    mask = T >= start
    x = T[mask] - start
    e[mask] = np.minimum(x / max(attack, 1e-4), 1.0) * np.exp(-x / max(decay, 1e-4))
    if end is not None:
        e *= np.clip((end - T) / max(end - start, 1e-4), 0.0, 1.0)
    return e


def window(start: float, end: float, fade_in: float, fade_out: float) -> np.ndarray:
    w = np.zeros(N)
    mask = (T >= start) & (T <= end)
    x = T[mask]
    a = np.clip((x - start) / max(fade_in, 1e-4), 0.0, 1.0)
    b = np.clip((end - x) / max(fade_out, 1e-4), 0.0, 1.0)
    w[mask] = np.minimum(a, b)
    return w


def tone(freq: float, detune: float = 0.0) -> np.ndarray:
    return np.sin(2 * math.pi * (freq + detune) * T)


def noise_low(seed: int = 3) -> np.ndarray:
    rng = np.random.default_rng(seed)
    raw = rng.standard_normal(N)
    # Filtre passe-bas doux par FFT (garde les basses pour la nappe).
    spec = np.fft.rfft(raw)
    freqs = np.fft.rfftfreq(N, 1 / SR)
    spec *= 1.0 / (1.0 + (freqs / 700.0) ** 2)
    return np.fft.irfft(spec, N) / 6.0


def noise_band(seed: int = 5, f0: float = 250.0, f1: float = 2500.0,
               sweep_start: float = 1.8, sweep_end: float = 5.1) -> np.ndarray:
    rng = np.random.default_rng(seed)
    raw = rng.standard_normal(N)
    spec = np.fft.rfft(raw)
    freqs = np.fft.rfftfreq(N, 1 / SR)
    # Bruit filtré autour d'une fréquence centrale qui monte doucement.
    center = f0 + (f1 - f0) * np.clip((freqs - 200) / 4000, 0, 1)
    resp = np.exp(-((freqs - center) / (center * 0.65 + 1)) ** 2)
    spec *= resp
    return np.fft.irfft(spec, N) / 8.0


def click(center: float, strength: float = 1.0, low: float = 65.0) -> np.ndarray:
    out = np.zeros(N)
    # Impact sec (bruit court) + résonances métalliques + sub.
    for start, dur, amp in ((0.0, 0.018, 0.9), (0.008, 0.05, 0.35)):
        local_t = T - (center + start)
        m = (local_t >= 0) & (local_t < dur)
        rng = np.random.default_rng(int(center * 1000) + int(start * 1000))
        out[m] += amp * rng.standard_normal(m.sum()) * np.exp(-local_t[m] / (dur * 0.28))
    for freq, amp, dec in ((1480.0, 0.55, 0.075), (2360.0, 0.38, 0.055), (3420.0, 0.22, 0.04)):
        local_t = T - center
        m = local_t >= 0
        out[m] += amp * np.sin(2 * math.pi * freq * local_t[m]) * np.exp(-local_t[m] / dec)
    local_t = T - center
    m = local_t >= 0
    phase = 2 * math.pi * (low * local_t[m] + 0.5 * (low * 1.8) * np.maximum(local_t[m], 0) * 0)
    sweep = low + 28.0 * np.exp(-local_t[m] / 0.08)
    out[m] += 0.95 * np.sin(2 * math.pi * np.cumsum(sweep) / SR) * np.exp(-local_t[m] / 0.22)
    return out * strength


def main() -> int:
    left = np.zeros(N)
    right = np.zeros(N)

    # 1) Nappe sombre d'ouverture.
    pad_env = window(0.0, 7.4, 1.1, 2.6)
    pad = (
        0.28 * tone(55.0)
        + 0.20 * tone(82.5)
        + 0.15 * tone(110.0, 0.15)
        + 0.07 * tone(164.8, -0.2)
    )
    left += pad * pad_env * 0.55
    right += pad * pad_env * (0.55 + 0.03 * np.sin(2 * math.pi * 0.13 * T))
    low_noise = noise_low()
    left += low_noise * window(0.0, 5.4, 1.4, 1.8) * 1.2
    right += low_noise * window(0.0, 5.4, 1.4, 1.8) * 1.2

    # 2) Descente du médaillon : souffle montant + bourdon.
    rise_env = window(1.8, 5.16, 1.6, 0.3) ** 1.4
    whoosh = noise_band()
    shimmer_rise = (tone(196.0) * 0.22 + tone(293.66) * 0.14) * window(2.4, 5.14, 1.5, 0.25)
    left += whoosh * rise_env * 0.55 + shimmer_rise * 0.5
    right += np.roll(whoosh, 240) * rise_env * 0.55 + shimmer_rise * 0.45

    # 3) Emboîtement à 5.16 s.
    snap = click(5.16, 1.0, 62.0)
    left += snap * 0.62
    right += snap * 0.62
    # Shimmer lumineux (partiels de cloche) + nappe bleue qui s'ouvre.
    bell = np.zeros(N)
    local = T - 5.16
    m = local >= 0
    for freq, amp, dec in (
        (659.25, 0.32, 1.3),
        (987.77, 0.24, 1.1),
        (1318.51, 0.18, 0.9),
        (1975.53, 0.10, 0.7),
    ):
        bell[m] += amp * np.sin(2 * math.pi * freq * local[m]) * np.exp(-local[m] / dec)
    left += bell * 0.45
    right += np.roll(bell, 160) * 0.45
    blue_env = window(5.16, 8.2, 0.35, 2.4)
    chord = (
        0.28 * tone(110.0)
        + 0.20 * tone(164.81)
        + 0.16 * tone(220.0, 0.2)
        + 0.11 * tone(329.63, -0.2)
        + 0.05 * tone(440.0, 0.3)
    )
    left += chord * blue_env * 0.55
    right += chord * blue_env * 0.50 + 0.08 * bell
    # Onde lumineuse (souffle doux après l'impact).
    wave_env = env_ar(5.16, 0.12, 0.9, end=7.0)
    left += noise_band(seed=9, f0=500, f1=1800) * wave_env * 0.32
    right += noise_band(seed=10, f0=500, f1=1800) * wave_env * 0.28

    # 4) Détachement à 6.67 s.
    detach = click(6.67, 0.55, 96.0)
    left += detach * 0.42
    right += detach * 0.42
    fly_env = window(6.70, 9.35, 0.38, 1.05) ** 1.25
    fly_noise = noise_band(seed=21, f0=420, f1=2200)
    pan = np.clip((T - 6.7) / 2.2, 0.0, 1.0)
    left += fly_noise * fly_env * (0.5 - 0.22 * pan)
    right += np.roll(fly_noise, 300) * fly_env * (0.28 + 0.22 * pan)
    fly_tone = (tone(246.94) * 0.12 + tone(370.0) * 0.07) * fly_env
    left += fly_tone * 0.5
    right += fly_tone * 0.45

    # 5) Pose du logo dans l'interface à 8.8 s.
    settle_env = env_ar(9.05, 0.02, 0.95, end=10.0)
    settle = (
        0.28 * np.sin(2 * math.pi * 1318.51 * np.maximum(T - 9.05, 0))
        + 0.18 * np.sin(2 * math.pi * 1760.0 * np.maximum(T - 9.05, 0))
        + 0.10 * np.sin(2 * math.pi * 2637.02 * np.maximum(T - 9.05, 0))
    ) * settle_env
    left += settle * 0.55
    right += settle * 0.50

    # Fondu global début/fin et normalisation douce.
    master = np.clip(T / 0.35, 0.0, 1.0) * np.clip((DURATION - T) / 0.8, 0.0, 1.0)
    left *= master
    right *= master
    stereo = np.stack([left, right], axis=1)
    peak = float(np.max(np.abs(stereo))) or 1.0
    stereo = stereo / peak * 0.82  # ~-1,7 dBFS
    pcm = np.int16(np.clip(stereo, -1.0, 1.0) * 32767)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUT), "wb") as handle:
        handle.setnchannels(2)
        handle.setsampwidth(2)
        handle.setframerate(SR)
        handle.writeframes(pcm.tobytes())
    print("WAV:", OUT, OUT.stat().st_size, "octets")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
