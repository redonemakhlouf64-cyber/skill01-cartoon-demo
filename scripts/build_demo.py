"""build_demo.py — SKILL 01 demo: "The Lost Ball" (3D cartoon, 9:16, ~36 s).

Vendored from the skill (production/blender/build_demo.py). Story:

  01 s   establish street (crane push)            frames   1-119
  04 s   Mia bounces the ball (medium 3/4)                  120-239
  08 s   ball escapes, rolls down the street (pan)          240-389
  13 s   Sam sees it, starts running (low angle)            390-509
  17 s   Sam runs down the street (side dolly)              510-659
  22 s   ball rolls to a stop by the tree (close)           660-779
  26 s   Sam grabs it (medium front)                        780-929
  31 s   both wave (wide crane up)                          930-1079

36 s @ 30 fps = 1080 frames. Two characters, persistent street set,
day lighting, moving cameras. Street runs along Y; characters run on Y.

Run inside Blender:
  blender -b -P build_demo.py -- --start 1 --end 1080 --out output/frames \\
          --preset final --dump output/scene_dump.json
"""
from __future__ import annotations

import argparse
import math
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import scene_kit as kit  # noqa: E402

TOTAL_FRAMES = 1080
FPS = 30

# shot boundaries (inclusive start, exclusive end)
SHOTS = [
    ("s01_establish", 1, 120),
    ("s02_mia_ball", 120, 240),
    ("s03_ball_escapes", 240, 390),
    ("s04_sam_starts", 390, 510),
    ("s05_sam_runs", 510, 660),
    ("s06_ball_stops", 660, 780),
    ("s07_sam_grabs", 780, 930),
    ("s08_wave", 930, 1080),
]

# world anchors (must match StreetSet: road along Y, tree_hero ~ (7.6,-6),
# tree_3 at (8.4,6.0) — ball stops near it)
MIA_HOME = (-2.2, -7.0, 0)
SAM_HOME = (2.4, -3.0, 0)
BALL_HOME = (-1.9, -7.0, 0.35)
BALL_ESCAPE = (0.4, 4.0, 0.35)      # end of s03 roll
BALL_STOP = (6.6, 7.2, 0.35)        # end of s06 roll, near tree_3
BALL_HAND = (5.95, 7.35, 1.05)      # in Sam's hand after grab
SAM_GRAB = (5.6, 7.6, 0)            # repositioned for the grab
MIA_JOIN = (4.4, 8.4, 0)            # joins for the finale


def build():
    """Build the whole scene once; shots keyframe the same objects."""
    # Deterministic scene: wipe the factory startup (default Cube/Camera/
    # Light) exactly like the shipped mystery-reel pipeline does. Without
    # this, renders silently use the default startup camera — which sat
    # inside the hero tree's foliage (verified black-frame root cause,
    # 2026-12-17).
    import bpy
    bpy.ops.wm.read_factory_settings(use_empty=True)

    kit.configure_render(preset="final", frame_start=1, frame_end=TOTAL_FRAMES,
                         out_dir="output/frames")
    kit.light_day()

    street = kit.StreetSet(name="street", seed=7)
    street.show()

    mia = kit.make_character("mia", shirt="blue", hair="brown", loc=MIA_HOME)
    sam = kit.make_character("sam", shirt="red", hair="black", loc=SAM_HOME)

    ball_mat = kit.make_material("m_ball", (0.95, 0.55, 0.10), rough=0.45)
    ball = kit.uv_sphere("ball", radius=0.35, segments=16, rings=10,
                         mat=ball_mat, loc=BALL_HOME)

    rig = kit.CameraRig(name="cam_main")
    bpy.context.scene.camera = rig.camera   # required: renders pick THIS cam
    return dict(street=street, mia=mia, sam=sam, ball=ball, rig=rig)


def animate(ctx):
    mia, sam, ball, rig = ctx["mia"], ctx["sam"], ctx["ball"], ctx["rig"]

    # characters rest facing -Y (camera side)
    for ch in (mia, sam):
        ch.root.rotation_euler = (0, 0, 0)

    # ---------------- s01 establish: wide, crane push ----------------------
    s, e = SHOTS[0][1], SHOTS[0][2]
    rig.shot(s, e, preset="wide_establish", subject=mia,
             offset=(9.5, -16.0, 5.5), aim=(0, 0, 1.2), move="push_in",
             move_amt=2.2, lens=26)
    kit.blink(mia, s + 40)
    kit.blink(sam, s + 80)

    # ---------------- s02 Mia bounces the ball ----------------------------
    s, e = SHOTS[1][1], SHOTS[1][2]
    rig.shot(s, e, preset="medium_34", subject=mia,
             offset=(2.6, -4.4, 1.7), aim=(0, 0, 1.4), move="push_in",
             move_amt=0.5, lens=38)
    kit.bounce_prop(ball, s, e - 30, base_z=0.35, height=1.0, period=16)
    kit.key_location(ball, e - 1, BALL_HOME)
    for f in range(s, e - 30, 16):
        kit.key_rotation(mia.arm_r, f, (0, math.radians(-35), 0))
        kit.key_rotation(mia.arm_r, f + 8, (0, math.radians(-5), 0))
    kit.blink(mia, s + 60)

    # ---------------- s03 ball escapes, rolls down street ------------------
    s, e = SHOTS[2][1], SHOTS[2][2]
    rig.shot(s, e, preset="tracking_side", subject=ball,
             offset=(5.2, -1.5, 1.2), aim=(0, 0, 0.4), move="none",
             lens=32, aim_end=(BALL_ESCAPE[0], BALL_ESCAPE[1], 0.55))
    kit.roll_move(ball, s, e - 1, BALL_HOME, BALL_ESCAPE)
    # Mia reacts: arms up, watches it go
    kit.key_rotation(mia.arm_l, s, (0, math.radians(15), 0))
    kit.key_rotation(mia.arm_l, s + 12, (0, math.radians(120), 0))
    kit.key_rotation(mia.arm_r, s + 12, (0, math.radians(-120), 0))
    kit.key_rotation(mia.arm_l, e - 2, (0, math.radians(15), 0))
    kit.key_rotation(mia.arm_r, e - 2, (0, 0, 0))
    kit.blink(mia, s + 90)

    # ---------------- s04 Sam starts running (low angle) ------------------
    s, e = SHOTS[3][1], SHOTS[3][2]
    rig.shot(s, e, preset="low_angle", subject=sam,
             offset=(3.2, -3.4, 0.35), aim=(0, 0, 2.0), move="push_in",
             move_amt=0.6, lens=24,
             aim_end=(SAM_HOME[0], SAM_HOME[1] + 5.0, 2.0))
    kit.point(sam, s + 6, dur=18)          # points at the runaway ball
    kit.run_cycle(sam, s + 30, e, distance=5.0, step_frames=8,
                  direction=1.0, face_deg=180.0, axis="y")
    kit.blink(sam, s + 20)

    # ---------------- s05 Sam runs (side dolly) ---------------------------
    s, e = SHOTS[4][1], SHOTS[4][2]
    rig.shot(s, e, preset="tracking_side", subject=sam,
             offset=(5.4, 0.0, 1.5), aim=(0, 0, 1.25), move="follow",
             move_amt=6.0, lens=35,
             aim_end=(SAM_HOME[0], SAM_HOME[1] + 5.0 + 6.0, 1.25))
    kit.run_cycle(sam, s, e, distance=6.0, step_frames=8, direction=1.0,
                  face_deg=180.0, axis="y")
    kit.blink(sam, s + 50)

    # ---------------- s06 ball rolls to a stop (close follow) -------------
    s, e = SHOTS[5][1], SHOTS[5][2]
    # camera sits north of the road so the view ray to BALL_STOP passes
    # through the 1.2 m gap in the hedge row (y 6.9..8.1) — the original
    # y=5.0 position clipped the hedge corner and occluded the ball
    # (verified on storyboard stills 2026-12-17)
    rig.shot(s, e, preset="tracking_side", subject=ball,
             offset=(2.6, 3.4, 1.1), aim=(0, 0, 0.35), move="push_in",
             move_amt=0.5, lens=40,
             aim_end=(BALL_STOP[0], BALL_STOP[1], 0.55))
    kit.roll_move(ball, s, e - 20, BALL_ESCAPE, BALL_STOP)
    kit.key_location(ball, e - 1, BALL_STOP)
    kit.key_rotation(ball, e - 1, (0, math.hypot(6.2, 3.2) / 0.35, 0))

    # ---------------- s07 Sam grabs the ball ------------------------------
    s, e = SHOTS[6][1], SHOTS[6][2]
    # hold old pose to 778, jump Sam next to the ball at 779 (on the cut;
    # camera is on the ball during s06, Sam's jump is off-frame)
    kit.key_location(sam.root, s - 2, (SAM_HOME[0], SAM_HOME[1] + 11.0, 0))
    kit.key_location(sam.root, s - 1, SAM_GRAB)
    sam.root.rotation_euler = (0, 0, math.radians(60))
    rig.shot(s, e, preset="medium_front", subject=sam,
             offset=(1.8, -3.6, 1.6), aim=(0, 0, 1.35), move="push_in",
             move_amt=0.45, lens=40)
    # Sam bends and reaches; ball lifts into his hand
    kit.key_rotation(sam.root, s + 10, (0, 0, math.radians(60)))
    kit.key_rotation(sam.root, s + 24, (math.radians(38), 0, math.radians(60)))
    kit.key_rotation(sam.root, s + 46, (0, 0, math.radians(60)))
    kit.key_rotation(sam.arm_l, s + 10, (0, 0, 0))
    kit.key_rotation(sam.arm_l, s + 26, (math.radians(70), math.radians(35), 0))
    kit.key_rotation(sam.arm_l, s + 46, (math.radians(25), math.radians(15), 0))
    kit.key_location(ball, s + 24, BALL_STOP)
    kit.key_location(ball, s + 34, BALL_HAND)
    kit.key_location(ball, e - 1, BALL_HAND)
    kit.key_rotation(ball, s + 24, (0, math.hypot(6.2, 3.2) / 0.35, 0))
    kit.key_rotation(ball, e - 1, (0, math.hypot(6.2, 3.2) / 0.35, 0))
    kit.blink(sam, s + 70)

    # ---------------- s08 both wave, crane up wide ------------------------
    s, e = SHOTS[7][1], SHOTS[7][2]
    # Mia joins Sam: hold until 928 (Sam close-up, Mia off-frame), jump 929
    kit.key_location(mia.root, s - 2, MIA_HOME)
    kit.key_location(mia.root, s - 1, MIA_JOIN)
    mia.root.rotation_euler = (0, 0, math.radians(-35))
    sam.root.rotation_euler = (0, 0, math.radians(-25))
    # offset west of the house band (houses span x 8.5..15): the original
    # +7.5 x offset put the camera INSIDE a house (brown-wall frames,
    # verified on storyboard stills 2026-12-17). x=4.6 keeps the whole
    # view ray west of the hedge row (x 5.7..6.9) and east sidewalk clear.
    rig.shot(s, e, preset="crane_up_wide", subject=sam,
             offset=(-1.0, -8.6, 2.8), aim=(0, 0, 1.5), move="crane_up",
             move_amt=4.5, lens=26)
    kit.wave(sam, s + 20, dur=55)
    kit.wave(mia, s + 35, dur=45)
    kit.blink(mia, s + 60)
    kit.blink(sam, s + 90)

    # final holds: nothing drifts off the last frame
    kit.key_location(ball, TOTAL_FRAMES, BALL_HAND)
    kit.key_location(mia.root, TOTAL_FRAMES, MIA_JOIN)
    kit.key_location(sam.root, TOTAL_FRAMES, SAM_GRAB)
    kit.key_rotation(sam.arm_r, TOTAL_FRAMES, (0, math.radians(-18), 0))
    kit.key_rotation(mia.arm_r, TOTAL_FRAMES, (0, math.radians(-18), 0))


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=int, default=1)
    ap.add_argument("--end", type=int, default=TOTAL_FRAMES)
    ap.add_argument("--out", default="output/frames")
    ap.add_argument("--preset", default="final")
    ap.add_argument("--dump", default="")
    ap.add_argument("--stills", default="",
                    help="storyboard mode: render 3 stills per shot here")
    args = ap.parse_args(argv)

    ctx = build()
    animate(ctx)

    if args.stills:
        os.makedirs(args.stills, exist_ok=True)
        import bpy
        kit.configure_render(preset=args.preset, frame_start=1,
                             frame_end=TOTAL_FRAMES, out_dir=args.stills)
        bpy.context.scene.render.image_settings.file_format = "PNG"
        for name, s, e in SHOTS:
            for tag, fr in (("a", s + 2), ("b", (s + e) // 2), ("c", e - 3)):
                bpy.context.scene.frame_set(fr)
                bpy.context.scene.render.filepath = os.path.join(
                    args.stills, "%s_%s_%04d" % (name, tag, fr))
                bpy.ops.render.render(write_still=True)
        print("STILLS_DONE", args.stills)
        return

    kit.configure_render(preset=args.preset, frame_start=args.start,
                         frame_end=args.end, out_dir=args.out)
    if args.dump:
        os.makedirs(os.path.dirname(args.dump) or ".", exist_ok=True)
        kit.dump_scene(args.dump)

    import bpy
    os.makedirs(args.out, exist_ok=True)
    bpy.ops.render.render(animation=True)
    print("RENDER_DONE %s frames %d-%d" % (args.preset, args.start, args.end))


if __name__ == "__main__":
    main()
