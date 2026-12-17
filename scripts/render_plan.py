"""render_plan.py — split TOTAL_FRAMES into N shards for CI matrix jobs.

Canonical copy: skill-01/production/ci/render_plan.py
stdlib-only, testable locally (no bpy).

  python3 render_plan.py --plan 24 --preset final \
      --plan-out plan.json --matrix-out matrix.json
"""
from __future__ import annotations

import argparse
import json
import sys

# mirrors build_demo.TOTAL_FRAMES without importing it (no bpy needed)
TOTAL_FRAMES = 1080
PRESET_FPS = {"preview": 30, "final": 30, "standard": 30, "4k": 30}


def make_shards(total, n):
    """Split 1..total into n contiguous shards (inclusive bounds)."""
    n = max(1, min(n, total))
    base, extra = divmod(total, n)
    shards, start = [], 1
    for i in range(n):
        size = base + (1 if i < extra else 0)
        shards.append(dict(index=i, name="shard-%02d" % i,
                           start=start, end=start + size - 1))
        start += size
    return shards


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--plan", type=int, default=24, help="number of shards")
    ap.add_argument("--preset", default="final", choices=sorted(PRESET_FPS))
    ap.add_argument("--total", type=int, default=TOTAL_FRAMES)
    ap.add_argument("--plan-out", default="output/plan.json")
    ap.add_argument("--matrix-out", default="output/matrix.json")
    args = ap.parse_args(argv)

    shards = make_shards(args.total, args.plan)
    plan = dict(total_frames=args.total, preset=args.preset,
                fps=PRESET_FPS[args.preset], shards=shards)
    import os
    os.makedirs(os.path.dirname(args.plan_out) or ".", exist_ok=True)
    os.makedirs(os.path.dirname(args.matrix_out) or ".", exist_ok=True)
    with open(args.plan_out, "w") as fh:
        json.dump(plan, fh, indent=1)
        fh.write("\n")
    with open(args.matrix_out, "w") as fh:
        json.dump({"include": shards}, fh)
        fh.write("\n")   # trailing newline: keeps heredoc delimiters on their
                         # own line when the workflow cats this into
                         # $GITHUB_OUTPUT
    print("plan: %d frames -> %d shards (%s)" %
          (args.total, len(shards), args.preset))
    return 0


if __name__ == "__main__":
    sys.exit(main())
