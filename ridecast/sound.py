"""Original background music for the weekly Reel, generated in code.

Nothing here is sampled or downloaded, so there's no licence to track. Three
styles; pick one with `reel_sound` in routes.yaml.

    python -m ridecast.sound pluck out.wav 12
"""
from __future__ import annotations

import sys
import wave

import numpy as np

SR = 48000


def _t(n):
    return np.arange(n) / SR


def note(name: str) -> float:
    names = {"C": 0, "C#": 1, "D": 2, "Eb": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "Ab": 8, "A": 9, "Bb": 10, "B": 11}
    pitch, octave = name[:-1], int(name[-1])
    return 440.0 * 2 ** ((names[pitch] + 12 * (octave + 1) - 69) / 12)


def pluck(freq, dur, bright=0.5, rng=None):
    """Karplus-Strong plucked string."""
    rng = rng or np.random.default_rng(1)
    n = int(dur * SR)
    period = max(2, int(SR / freq))
    buf = rng.uniform(-1, 1, period)
    out = np.empty(n)
    decay = 0.996 - 0.004 * (1 - bright)
    idx = 0
    for i in range(n):
        out[i] = buf[idx]
        nxt = (idx + 1) % period
        buf[idx] = decay * (bright * buf[idx] + (1 - bright) * 0.5 * (buf[idx] + buf[nxt]))
        idx = nxt
    return out * np.exp(-_t(n) * 1.2)


def pad(freqs, dur, attack=0.6, release=0.8):
    n = int(dur * SR)
    t = _t(n)
    sig = np.zeros(n)
    for f in freqs:
        for det in (-0.12, 0.0, 0.12):  # gently detuned saw-ish stack
            ff = f * 2 ** (det / 12)
            sig += sum(np.sin(2 * np.pi * ff * k * t) / k for k in range(1, 6))
    env = np.minimum(1, t / attack) * np.minimum(1, (dur - t) / release)
    return sig * np.clip(env, 0, 1) / (len(freqs) * 3)


def kick(dur=0.35):
    t = _t(int(dur * SR))
    f = 110 * np.exp(-t * 18) + 45
    return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 9)


def hat(dur=0.08, rng=None):
    rng = rng or np.random.default_rng(2)
    t = _t(int(dur * SR))
    x = rng.uniform(-1, 1, len(t))
    x = np.diff(x, prepend=0)  # crude high-pass
    return x * np.exp(-t * 60) * 0.4


def clap(dur=0.2, rng=None):
    rng = rng or np.random.default_rng(3)
    t = _t(int(dur * SR))
    x = rng.uniform(-1, 1, len(t))
    env = np.exp(-t * 25) * (1 + 0.6 * (np.sin(2 * np.pi * 90 * t) > 0))
    return np.diff(x, prepend=0) * env * 0.5


def bell(freq=1800, dur=1.6):
    """Bicycle-bell 'ding': inharmonic partials, fast attack."""
    t = _t(int(dur * SR))
    parts = [(1.0, 1.0, 3.0), (2.76, 0.5, 4.5), (5.4, 0.25, 7.0), (1.003, 0.6, 2.5)]
    return sum(a * np.sin(2 * np.pi * freq * r * t) * np.exp(-t * d) for r, a, d in parts) * 0.35


def place(track, sig, at):
    i = int(at * SR)
    j = min(len(track), i + len(sig))
    if i < len(track):
        track[i:j] += sig[: j - i]


CHORDS = [["C3", "E3", "G3", "B3"], ["A2", "C3", "E3", "G3"], ["F2", "A2", "C3", "E3"], ["G2", "B2", "D3", "E3"]]


def render(style: str, seconds: float) -> np.ndarray:
    n = int(seconds * SR)
    mix = np.zeros(n)
    rng = np.random.default_rng(7)
    if style == "pluck":            # mellow lo-fi: plucked arpeggio, soft kick and hats
        bpm = 92
        beat = 60 / bpm
        bar = 4 * beat
        for b in range(int(seconds / bar) + 1):
            ch = CHORDS[b % 4]
            mix_bass = pluck(note(ch[0]) / 2, bar, bright=0.2, rng=rng) * 0.5
            place(mix, mix_bass, b * bar)
            for s in range(8):
                f = note(ch[[0, 1, 2, 3, 2, 1, 3, 2][s]]) * 2
                place(mix, pluck(f, beat * 1.5, bright=0.6, rng=rng) * 0.28, b * bar + s * beat / 2)
            for q in range(4):
                place(mix, kick() * (0.5 if q % 2 == 0 else 0.0), b * bar + q * beat)
                place(mix, hat(rng=rng) * (0.5 if q % 2 else 0.3), b * bar + q * beat + beat / 2)
    elif style == "bell":            # calm pad, a bike-bell ding on the downbeats, light shaker
        bpm = 80
        beat = 60 / bpm
        bar = 4 * beat
        for b in range(int(seconds / bar) + 1):
            ch = CHORDS[b % 4]
            place(mix, pad([note(x) for x in ch], bar + 0.6) * 0.5, b * bar)
            for q in range(8):
                place(mix, hat(0.05, rng) * 0.35, b * bar + q * beat / 2)
        place(mix, bell(1800), 0.05)
        place(mix, bell(2400) * 0.6, 0.22)
        place(mix, bell(1800) * 0.8, seconds - 2.4)
    elif style == "bright":          # upbeat strum with claps
        bpm = 112
        beat = 60 / bpm
        bar = 4 * beat
        pattern = [0, 0.75, 1.5, 2, 2.5, 3.25]
        for b in range(int(seconds / bar) + 1):
            ch = CHORDS[b % 4]
            for p in pattern:
                for k, x in enumerate(ch):
                    place(mix, pluck(note(x) * 2, beat * 1.2, bright=0.75, rng=rng) * 0.14, b * bar + p * beat + k * 0.012)
            place(mix, pluck(note(ch[0]) / 2, bar, bright=0.3, rng=rng) * 0.45, b * bar)
            for q in range(4):
                place(mix, kick() * 0.55, b * bar + q * beat)
                if q % 2:
                    place(mix, clap(rng=rng), b * bar + q * beat)
    else:
        raise ValueError(style)
    # gentle fades and soft limiting
    t = _t(n)
    mix *= np.minimum(1, t / 0.4) * np.minimum(1, (seconds - t) / 1.5)
    mix = np.tanh(mix * 1.4) / np.tanh(1.4)
    return mix / (np.max(np.abs(mix)) + 1e-9) * 0.8


def write_wav(path, mono: np.ndarray):
    stereo = np.stack([mono, mono], axis=1)
    data = (stereo * 32767).astype("<i2").tobytes()
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(data)


if __name__ == "__main__":
    style, out, secs = sys.argv[1], sys.argv[2], float(sys.argv[3])
    write_wav(out, render(style, secs))
