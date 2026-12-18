"""build_mix.py — deterministic audio timeline: music bed + shot-synced SFX.

Canonical copy: skill-01/production/audio/build_mix.py
stdlib-only (wave/math), testable locally. SFX events reference the shot
table of build_demo.py (frames @ 30 fps) so sound is keyed to animation
events, not "around there" (references/sound-design.md).

  python3 build_mix.py --audio-dir audio --out audio/mix.wav --duration 36
"""
from __future__ import annotations

import argparse
import os
import wave

SR = 48000

# (frame, sfx_file, gain) — frames from build_demo.SHOTS
SFX_EVENTS = [
    (120, "bounce.wav", 0.9),    # s02: first ball bounce
    (136, "bounce.wav", 0.85),
    (152, "bounce.wav", 0.8),
    (168, "bounce.wav", 0.75),
    (240, "whoosh.wav", 0.9),    # s03: ball escapes
    (396, "pop.wav", 0.7),       # s04: Sam reacts/points
    (450, "step.wav", 0.6),      # s04: running steps (every ~0.4 s)
    (462, "step.wav", 0.6),
    (474, "step.wav", 0.6),
    (486, "step.wav", 0.6),
    (498, "step.wav", 0.6),
    (516, "step.wav", 0.65),     # s05: tracking run
    (528, "step.wav", 0.65),
    (540, "step.wav", 0.65),
    (552, "step.wav", 0.65),
    (564, "step.wav", 0.65),
    (576, "step.wav", 0.65),
    (588, "step.wav", 0.65),
    (600, "step.wav", 0.65),
    (612, "step.wav", 0.65),
    (624, "step.wav", 0.65),
    (636, "step.wav", 0.65),
    (648, "step.wav", 0.65),
    (726, "impact.wav", 0.85),   # s06: ball hits the stop
    (820, "pop.wav", 0.8),       # s07: grab moment
    (960, "pop.wav", 0.7),       # s08: celebration
    (975, "pop.wav", 0.75),
]

MUSIC_GAIN = 0.42      # ~12 dB under SFX events; voice would sit above both
SFX_MASTER = 0.85


def read_wav(path):
    with wave.open(path, "rb") as w:
        assert w.getnchannels() == 1 and w.getsampwidth() == 2, path
        data = w.readframes(w.getnframes())
        sr = w.getframerate()
    samples = [int.from_bytes(data[i:i + 2], "little", signed=True) / 32767.0
               for i in range(0, len(data), 2)]
    return sr, samples


def write_wav(path, samples, sr=SR):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        frames = bytearray()
        for v in samples:
            v = max(-1.0, min(1.0, v))
            frames += int(v * 32767).to_bytes(2, "little", signed=True)
        w.writeframes(bytes(frames))


def resample(samples, src_sr, dst_sr=SR):
    if src_sr == dst_sr:
        return list(samples)
    n_out = int(len(samples) * dst_sr / src_sr)
    out = []
    for i in range(n_out):
        pos = i * src_sr / dst_sr
        j = int(pos)
        frac = pos - j
        a = samples[j]
        b = samples[j + 1] if j + 1 < len(samples) else a
        out.append(a + (b - a) * frac)
    return out


def build_mix(audio_dir, duration_s, events=None, music_gain=MUSIC_GAIN,
              sfx_master=SFX_MASTER):
    events = SFX_EVENTS if events is None else events
    n = int(SR * duration_s)
    out = [0.0] * n

    music_path = os.path.join(audio_dir, "music.wav")
    if os.path.exists(music_path):
        sr, music = read_wav(music_path)
        music = resample(music, sr)
        for i in range(min(n, len(music))):
            out[i] += music[i] * music_gain

    for frame, fname, gain in events:
        path = os.path.join(audio_dir, fname)
        if not os.path.exists(path):
            continue
        sr, sfx = read_wav(path)
        sfx = resample(sfx, sr)
        i0 = int(frame / 30.0 * SR)
        for k, v in enumerate(sfx):
            idx = i0 + k
            if 0 <= idx < n:
                out[idx] += v * gain * sfx_master

    # soft-clip + normalize to -1.5 dBFS peak
    peak = max(1e-6, max(abs(v) for v in out))
    target = 10 ** (-1.5 / 20)
    scale = min(1.0, target / peak)
    return [v * scale for v in out]


def master_loudness(wav_path, i_lufs=-14.0, tp_db=-1.5, lra=11.0):
    """EBU R128 mastering pass via ffmpeg loudnorm (dynamic mode).

    Peak-normalized mixes land far below the -14 LUFS delivery target
    (measured -23.4 LUFS on the demo, 2026-12-18); loudnorm raises the
    integrated level and holds true peak under the ceiling. Returns a
    dict of measured values, or None when ffmpeg is unavailable (caller
    keeps the unmastered file).
    """
    import shutil, subprocess, tempfile
    if not shutil.which("ffmpeg"):
        return None
    tmp = wav_path + ".master.wav"
    # extra TP headroom below the delivery ceiling so the correction
    # trim can raise loudness without breaching -1.0 dBFS
    filt = ("loudnorm=I=%.1f:TP=%.1f:LRA=%.1f:print_format=summary"
            % (i_lufs, tp_db - 0.7, lra))
    rc = subprocess.call(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
         "-i", wav_path, "-af", filt,
         "-ar", "48000", "-c:a", "pcm_s16le", tmp],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if rc != 0 or not os.path.exists(tmp) or os.path.getsize(tmp) == 0:
        if os.path.exists(tmp):
            os.remove(tmp)
        return None
    os.replace(tmp, wav_path)

    def _measure():
        p = subprocess.run(
            ["ffmpeg", "-hide_banner", "-i", wav_path, "-af",
             "ebur128=peak=true", "-f", "null", "-"],
            capture_output=True, text=True)
        text = p.stdout + p.stderr
        import re
        m = re.search(r"I:\s*(-?[\d.]+)\s*LUFS", text.split("Summary:")[-1])
        tp = re.findall(r"Peak:\s*(-?[\d.]+)\s*dBFS",
                        text.split("Summary:")[-1])
        return (float(m.group(1)) if m else None,
                float(tp[-1]) if tp else None)

    # dynamic loudnorm undershoots the target by ~1 dB on transient-heavy
    # mixes; trim linearly (loudnorm ran with extra TP headroom so the
    # trim can never push true peak past the -1.0 dBFS delivery ceiling)
    for _ in range(2):
        lufs, tp = _measure()
        if lufs is None:
            break
        gain = i_lufs - lufs
        if gain <= 0.05:
            break
        if tp is not None:
            # trim as much as fits under the delivery true-peak ceiling
            gain = min(gain, (-1.15) - tp)
            if gain <= 0.05:
                break
        subprocess.call(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
             "-i", wav_path, "-af", "volume=%.2fdB" % gain,
             "-c:a", "pcm_s16le", tmp],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(tmp) and os.path.getsize(tmp) > 0:
            os.replace(tmp, wav_path)
    lufs, tp = _measure()
    return dict(integrated_lufs=lufs, true_peak_db=tp)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--audio-dir", default="audio")
    ap.add_argument("--out", default="audio/mix.wav")
    ap.add_argument("--duration", type=float, default=36.0)
    ap.add_argument("--no-master", action="store_true",
                    help="skip the EBU R128 loudnorm pass")
    args = ap.parse_args()
    samples = build_mix(args.audio_dir, args.duration)
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    write_wav(args.out, samples)
    print("wrote %s (%.1f s)" % (args.out, args.duration))
    if not args.no_master:
        res = master_loudness(args.out)
        if res is None:
            print("warning: loudnorm pass skipped (ffmpeg missing) -- "
                  "mix is peak-normalized only")
        else:
            print("mastered: I=%s LUFS true_peak=%s dBFS"
                  % (res["integrated_lufs"], res["true_peak_db"]))


if __name__ == "__main__":
    main()
