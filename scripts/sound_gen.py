"""sound_gen.py — procedural SFX + music bed for SKILL 01 productions.

Canonical copy: skill-01/production/audio/sound_gen.py
stdlib-only (wave + math + random), deterministic per seed, runs in Termux.

Usage:
  python3 sound_gen.py --out-dir audio/ --seed 42
Writes: step.wav, bounce.wav, whoosh.wav, pop.wav, rain.wav, impact.wav,
music.wav  (48 kHz stereo 16-bit)
"""
from __future__ import annotations

import argparse
import math
import os
import random
import wave

SR = 48000


def _write_wav(path, samples, sr=SR):
    """samples: list of floats -1..1 (mono)."""
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        frames = bytearray()
        for v in samples:
            v = max(-1.0, min(1.0, v))
            frames += int(v * 32767).to_bytes(2, "little", signed=True)
        w.writeframes(bytes(frames))


def _env(n, a=0.005, r=0.5):
    """Attack/decay envelope (fractions of n)."""
    na, nr = max(1, int(n * a)), max(1, int(n * r))
    out = []
    for i in range(n):
        if i < na:
            out.append(i / na)
        elif i > n - nr:
            out.append((n - i) / nr)
        else:
            out.append(1.0)
    return out


def _lowpass(samples, cutoff_hz, sr=SR):
    """One-pole low-pass."""
    dt = 1.0 / sr
    rc = 1.0 / (2 * math.pi * cutoff_hz)
    a = dt / (rc + dt)
    y, prev = [], 0.0
    for x in samples:
        prev = prev + a * (x - prev)
        y.append(prev)
    return y


def _bandpass(samples, lo, hi, sr=SR):
    lowpassed = _lowpass(samples, hi, sr)
    hp = [samples[i] - lowpassed[i] for i in range(len(samples))]
    return _lowpass(hp, lo, sr)


def gen_step(rng, dur=0.09):
    n = int(SR * dur)
    noise = [rng.uniform(-1, 1) for _ in range(n)]
    filt = _lowpass(noise, 900)
    body = [math.sin(2 * math.pi * (80 - 30 * i / n) * i / SR)
            * math.exp(-4 * i / n) for i in range(n)]
    env = _env(n, 0.02, 0.7)
    return [max(-1.0, min(1.0, filt[i] * 0.55 * env[i] + body[i] * 0.7 * env[i]))
            for i in range(n)]


def gen_bounce(rng, dur=0.16):
    n = int(SR * dur)
    out = []
    for i in range(n):
        t = i / SR
        f = 300 * math.exp(-3.5 * i / n) + 90
        s = math.sin(2 * math.pi * f * t)
        s += rng.uniform(-1, 1) * 0.25 * math.exp(-40 * i / n)  # click
        out.append(max(-1.0, min(1.0, s * math.exp(-5 * i / n))))
    return out


def gen_whoosh(rng, dur=0.45):
    n = int(SR * dur)
    noise = [rng.uniform(-1, 1) for _ in range(n)]
    # sweeping band-pass approximated by crossfading two bandpasses
    low = _bandpass(noise, 300, 1200)
    high = _bandpass(noise, 1500, 5000)
    out = []
    for i in range(n):
        t = i / n
        v = (low[i] * (1 - t) + high[i] * t) * math.sin(math.pi * t) * 1.4
        out.append(max(-1.0, min(1.0, v)))
    return out


def gen_pop(rng, dur=0.07):
    n = int(SR * dur)
    return [math.sin(2 * math.pi * (900 - 500 * i / n) * i / SR)
            * math.exp(-8 * i / n) for i in range(n)]


def gen_rain(rng, dur=3.0):
    n = int(SR * dur)
    noise = [rng.uniform(-1, 1) for _ in range(n)]
    filt = _lowpass(noise, 3000)
    out = []
    for i in range(n):
        shimmer = 0.75 + 0.25 * math.sin(2 * math.pi * 0.7 * i / SR)
        out.append(filt[i] * 0.5 * shimmer)
    return out


def gen_impact(rng, dur=0.65):
    n = int(SR * dur)
    noise = [rng.uniform(-1, 1) for _ in range(n)]
    crackle = [max(0.0, x - 0.4) * 3 for x in noise]
    out = []
    for i in range(n):
        t = i / SR
        thud = math.sin(2 * math.pi * (70 * math.exp(-2 * t) + 35) * t)
        v = thud * math.exp(-4 * t) * 0.9 + crackle[i] * math.exp(-12 * t) * 0.5
        out.append(max(-1.0, min(1.0, v)))
    return out


def gen_music(rng, dur=36.0, bpm=96):
    """I–V–vi–IV loop, soft pad + kick/hat pattern. Mono, loopable."""
    n = int(SR * dur)
    beat = 60.0 / bpm
    # C major-ish roots (midi): C4=261.63
    roots = [261.63, 196.00, 220.00, 174.61]
    chords = [  # triads relative to root
        (1.0, 1.2599, 1.4983),   # maj
        (1.0, 1.1892, 1.4983),   # min
        (1.0, 1.1892, 1.4983),   # min
        (1.0, 1.2599, 1.4983),   # maj
    ]
    out = [0.0] * n
    bar = beat * 4
    # pad
    for bar_i in range(int(dur / bar) + 1):
        ci = bar_i % 4
        root = roots[ci]
        b0 = int(bar_i * bar * SR)
        b1 = min(n, int((bar_i + 1) * bar * SR))
        for i in range(b0, b1):
            t = (i - b0) / SR
            fade = min(1.0, t / 0.08, ((b1 - b0) / SR - t) / 0.3)
            v = 0.0
            for k, ratio in enumerate(chords[ci]):
                f = root * ratio
                v += math.sin(2 * math.pi * f * t + k) * 0.16
                v += math.sin(2 * math.pi * f * 2 * t) * 0.03
            out[i] += v * max(0.0, fade)
    # kick on beats 1 & 3, hat on offbeats
    step = beat / 2
    s = 0.0
    while s < dur:
        i0 = int(s * SR)
        kick = (s % bar) < step or abs((s % bar) - 2 * beat) < 1e-6
        if kick:
            for i in range(i0, min(n, i0 + int(0.12 * SR))):
                t = (i - i0) / SR
                out[i] += math.sin(2 * math.pi * 110 * math.exp(-6 * t) * t) \
                    * math.exp(-14 * t) * 0.55
        else:
            for i in range(i0, min(n, i0 + int(0.03 * SR))):
                t = (i - i0) / SR
                out[i] += rng.uniform(-1, 1) * math.exp(-90 * t) * 0.16
        s += step
    # gentle master fade
    fade_in, fade_out = int(0.5 * SR), int(1.5 * SR)
    for i in range(min(fade_in, n)):
        out[i] *= i / fade_in
    for i in range(max(0, n - fade_out), n):
        out[i] *= (n - i) / fade_out
    peak = max(1e-6, max(abs(v) for v in out))
    return [v / peak * 0.72 for v in out]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", default="audio")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--music-dur", type=float, default=36.0)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    rng = random.Random(args.seed)

    generators = {
        "step.wav": gen_step,
        "bounce.wav": gen_bounce,
        "whoosh.wav": gen_whoosh,
        "pop.wav": gen_pop,
        "rain.wav": gen_rain,
        "impact.wav": gen_impact,
    }
    for fname, fn in generators.items():
        path = os.path.join(args.out_dir, fname)
        _write_wav(path, fn(rng))
        print("wrote", path)

    mpath = os.path.join(args.out_dir, "music.wav")
    _write_wav(mpath, gen_music(random.Random(args.seed + 1),
                                dur=args.music_dur))
    print("wrote", mpath)


if __name__ == "__main__":
    main()
