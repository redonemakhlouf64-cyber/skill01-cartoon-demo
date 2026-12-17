"""finalize.py — concat rendered PNG shards -> mp4, mux audio, sha256.

Canonical copy: skill-01/production/ci/finalize.py
Runs in the CI finalize job (ffmpeg required). Frames arrive merged from
all shard artifacts with GLOBAL frame numbers (Blender names by frame), so
we order numerically and renumber sequentially for the image2 demuxer.

  python3 finalize.py --preset final --frames output/frames \
      [--audio audio/mix.wav] --out output/demo_final.mp4 \
      --report output/finalize_report.json
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

FPS_BY_PRESET = {"preview": 30, "final": 30, "standard": 30, "4k": 30}
RES_BY_PRESET = {
    "preview": "540x960",
    "final": "1080x1920",
    "standard": "1080x1920",
    "4k": "2160x3840",
}


def _run(cmd, timeout=3600):
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0:
        raise RuntimeError("command failed (%d): %s\n%s" %
                           (p.returncode, " ".join(cmd), p.stderr[-2000:]))
    return p.stdout


def order_frames(frames_dir):
    files = glob.glob(os.path.join(frames_dir, "*.png")) + \
        glob.glob(os.path.join(frames_dir, "*.jpg"))
    if not files:
        raise SystemExit("no frames found in %s" % frames_dir)
    numbered = []
    for f in files:
        m = re.search(r"(\d+)\.(png|jpg)$", os.path.basename(f))
        if m:
            numbered.append((int(m.group(1)), f))
    numbered.sort()
    return [f for _, f in numbered]


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--preset", default="final", choices=sorted(FPS_BY_PRESET))
    ap.add_argument("--frames", required=True)
    ap.add_argument("--audio", default="")
    ap.add_argument("--out", required=True)
    ap.add_argument("--report", default="")
    args = ap.parse_args(argv)

    ordered = order_frames(args.frames)
    fps = FPS_BY_PRESET[args.preset]
    expected = None

    with tempfile.TemporaryDirectory() as tmp:
        for i, src in enumerate(ordered, start=1):
            dst = os.path.join(tmp, "seq_%05d.png" % i)
            os.link(src, dst)
        cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
               "-framerate", str(fps), "-i", os.path.join(tmp, "seq_%05d.png")]
        if args.audio and os.path.exists(args.audio):
            cmd += ["-i", args.audio, "-c:v", "libx264", "-preset", "medium",
                    "-crf", "16", "-pix_fmt", "yuv420p", "-r", str(fps),
                    "-c:a", "aac", "-b:a", "160k", "-shortest",
                    "-movflags", "+faststart"]
        else:
            cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "16",
                    "-pix_fmt", "yuv420p", "-r", str(fps),
                    "-movflags", "+faststart"]
        cmd += [args.out]
        _run(cmd)

    digest = sha256_file(args.out)
    with open(args.out + ".sha256", "w") as fh:
        fh.write("%s  %s\n" % (digest, os.path.basename(args.out)))

    probe = _run(["ffprobe", "-v", "error", "-print_format", "json",
                  "-show_format", "-show_streams", args.out])
    facts = json.loads(probe)
    report = dict(
        out=args.out, preset=args.preset, fps=fps,
        frames=len(ordered), sha256=digest,
        audio=bool(args.audio and os.path.exists(args.audio)),
        resolution=RES_BY_PRESET[args.preset],
        duration=float(facts["format"].get("duration", 0)),
        size_bytes=os.path.getsize(args.out),
    )
    if args.report:
        os.makedirs(os.path.dirname(args.report) or ".", exist_ok=True)
        with open(args.report, "w") as fh:
            json.dump(report, fh, indent=2)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
