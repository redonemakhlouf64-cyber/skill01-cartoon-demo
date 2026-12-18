"""qc_video.py — programmatic QC for SKILL 01 deliveries.

Canonical copy: skill-01/production/qc/qc_video.py
Runs local ffprobe/ffmpeg checks, writes qc_report.json with per-check
state (verified/unsupported) + pass flags + all_checks_pass.

Usage:
  python3 qc_video.py final.mp4 --target-duration 36.0 --target-fps 30 \
      --target-size 1080x1920 --out qc_report.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess


def _run(cmd, timeout=600):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", "tool not found: " + cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def _ffprobe_facts(path):
    rc, out, err = _run([
        "ffprobe", "-v", "error", "-print_format", "json",
        "-show_format", "-show_streams", path])
    if rc != 0:
        return None, err
    return json.loads(out), None


def check_container(path):
    facts, err = _ffprobe_facts(path)
    if facts is None:
        return dict(check="container", state="unsupported", pass_=False, detail=err)
    v = next((s for s in facts["streams"] if s.get("codec_type") == "video"), None)
    a = next((s for s in facts["streams"] if s.get("codec_type") == "audio"), None)
    fmt = facts.get("format", {})
    detail = dict(
        format_name=fmt.get("format_name"),
        duration=float(fmt.get("duration") or 0),
        bitrate=int(fmt.get("bit_rate") or 0),
        video=(v or {}).get("codec_name"),
        pix_fmt=(v or {}).get("pix_fmt"),
        width=(v or {}).get("width"),
        height=(v or {}).get("height"),
        avg_fps=(v or {}).get("avg_frame_rate"),
        audio=(a or {}).get("codec_name"),
        sample_rate=(a or {}).get("sample_rate"),
        channels=(a or {}).get("channels"),
    )
    ok = v is not None and v.get("codec_name") == "h264" and \
        (a is None or a.get("codec_name") in ("aac", "pcm_s16le"))
    return dict(check="container", state="verified", pass_=ok, detail=detail)


def check_duration_facts(path, target_dur, target_fps, target_size):
    facts, _ = _ffprobe_facts(path)
    if facts is None:
        return dict(check="duration_fps_resolution", state="unsupported",
                    pass_=False, detail="ffprobe failed")
    v = next((s for s in facts["streams"] if s.get("codec_type") == "video"), None)
    fmt = facts.get("format", {})
    dur = float(fmt.get("duration") or 0)
    fps = None
    if v and v.get("avg_frame_rate") and "/" in v["avg_frame_rate"]:
        num, den = v["avg_frame_rate"].split("/")
        if float(den) > 0:
            fps = float(num) / float(den)
    size = "%sx%s" % ((v or {}).get("width"), (v or {}).get("height"))
    dur_ok = abs(dur - target_dur) <= 0.25
    fps_ok = fps is not None and abs(fps - target_fps) <= 0.05
    size_ok = size == target_size
    return dict(check="duration_fps_resolution", state="verified",
                pass_=(dur_ok and fps_ok and size_ok),
                detail=dict(duration=dur, target_duration=target_dur,
                            fps=fps, target_fps=target_fps,
                            size=size, target_size=target_size,
                            dur_ok=dur_ok, fps_ok=fps_ok, size_ok=size_ok))


def check_frame_count(path, target_frames):
    rc, out, err = _run(["ffprobe", "-v", "error", "-count_frames",
                         "-select_streams", "v:0",
                         "-show_entries", "stream=nb_read_frames",
                         "-print_format", "csv=p=0", path])
    if rc != 0:
        return dict(check="frame_count", state="unsupported", pass_=False,
                    detail=err)
    m = re.search(r"(\d+)", out)
    if not m:
        return dict(check="frame_count", state="unsupported", pass_=False,
                    detail=out)
    n = int(m.group(1))
    return dict(check="frame_count", state="verified", pass_=(n == target_frames),
                detail=dict(frames=n, target=target_frames))


def check_black_freeze(path):
    detail = {}
    rc, out, err = _run(["ffmpeg", "-hide_banner", "-i", path,
                         "-vf", "blackdetect=d=0.5:pix_th=0.10,freezedetect=d=1.0",
                         "-an", "-f", "null", "-"], timeout=900)
    if rc not in (0, 1):
        return dict(check="black_freeze", state="unsupported", pass_=False,
                    detail=err[-400:])
    blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", out)
    freezes = re.findall(r"freeze_start:([\d.]+) freeze_end:([\d.]+)", out)
    detail = dict(black_segments=[(float(a), float(b)) for a, b in blacks],
                  freeze_segments=[(float(a), float(b)) for a, b in freezes])
    return dict(check="black_freeze", state="verified",
                pass_=(len(blacks) == 0 and len(freezes) == 0), detail=detail)


def check_loudness(path, target_lufs=-14.0, tolerance=1.0, max_tp=-1.0):
    rc, out, err = _run(["ffmpeg", "-hide_banner", "-i", path,
                         "-map", "0:a:0", "-af",
                         "ebur128=peak=true", "-f", "null", "-"], timeout=900)
    # ebur128 prints its summary on STDERR (was reading stdout -> always
    # "unsupported"; fixed 2026-12-18)
    text = (out or "") + (err or "")
    if rc not in (0, 1) or "I:" not in text:
        return dict(check="loudness", state="unsupported", pass_=False,
                    detail=text[-400:])
    m = re.search(r"I:\s*(-?[\d.]+)\s*LUFS", text.split("Summary:")[-1])
    tp = re.findall(r"Peak:\s*(-?[\d.]+)\s*dBFS", text.split("Summary:")[-1])
    lufs = float(m.group(1)) if m else None
    true_peak = float(tp[-1]) if tp else None
    loud_ok = lufs is not None and abs(lufs - target_lufs) <= tolerance
    tp_ok = true_peak is None or true_peak <= max_tp
    return dict(check="loudness", state="verified",
                pass_=(loud_ok and tp_ok),
                detail=dict(integrated_lufs=lufs, target_lufs=target_lufs,
                            true_peak_db=true_peak, max_tp=max_tp,
                            loud_ok=loud_ok, tp_ok=tp_ok))


def check_avsync(path):
    """Proxy: first audio onset vs first scene change within a 1.0 s window."""
    rc1, out_a, err_a = _run(["ffmpeg", "-hide_banner", "-i", path,
                              "-map", "0:a:0", "-af",
                              "silencedetect=noise=-35dB:d=0.15",
                              "-f", "null", "-"], timeout=600)
    atext = (out_a or "") + (err_a or "")
    rc2, out_v, err_v = _run(["ffmpeg", "-hide_banner", "-i", path,
                              "-vf", "select='gt(scene,0.10)',showinfo",
                              "-map", "0:v:0", "-f", "null", "-"], timeout=900)
    onset = None
    ends = re.findall(r"silence_end:([\d.]+)", atext)
    if ends:
        onset = float(ends[0])
    elif rc1 == 0:
        onset = 0.0
    # showinfo logs to stderr (was reading stdout -> always empty; fixed
    # 2026-12-18, same class of bug as the ebur128 check)
    vtext = (out_v or "") + (err_v or "")
    cuts = [float(x) for x in re.findall(r"pts_time:([\d.]+)", vtext)]
    # drop duplicate detections at the same cut boundary (adjacent frames)
    dedup = []
    for c in cuts:
        if not dedup or c - dedup[-1] > 0.2:
            dedup.append(c)
    cuts = dedup
    if onset is None or not cuts:
        return dict(check="avsync", state="unsupported", pass_=False,
                    detail=dict(onset=onset, cuts=cuts[:5]))
    first_cut = cuts[0]
    ok = (onset <= first_cut + 1.0) if onset <= first_cut else \
        (onset - first_cut <= 1.0)
    return dict(check="avsync", state="verified", pass_=bool(ok),
                detail=dict(first_audio_onset=onset, first_scene_change=first_cut,
                            window_s=1.0))


def check_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return dict(check="sha256", state="verified", pass_=True,
                detail=dict(sha256=h.hexdigest()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--target-duration", type=float, required=True)
    ap.add_argument("--target-fps", type=float, default=30.0)
    ap.add_argument("--target-size", default="1080x1920")
    ap.add_argument("--out", default="qc_report.json")
    args = ap.parse_args()

    target_frames = int(round(args.target_duration * args.target_fps))
    checks = [
        check_container(args.video),
        check_duration_facts(args.video, args.target_duration,
                             args.target_fps, args.target_size),
        check_frame_count(args.video, target_frames),
        check_black_freeze(args.video),
        check_loudness(args.video),
        check_avsync(args.video),
        check_sha256(args.video),
    ]
    report = dict(video=args.video, checks=checks,
                  all_checks_pass=all(c["pass_"] for c in checks),
                  note="state=unsupported counts as fail; visual QC is separate "
                       "(references/quality-control.md)")
    with open(args.out, "w") as fh:
        json.dump(report, fh, indent=2)
    print(json.dumps(report, indent=2))
    return 0 if report["all_checks_pass"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
