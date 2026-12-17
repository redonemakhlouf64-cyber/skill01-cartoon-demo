"""Tests for SKILL 01 production code — run WITHOUT Blender.

``bpy`` is replaced by an attribute-accurate fake (same pattern as the
shipped mystery-reel suite): scene_kit/build_demo only use ``bpy.data.*``
factories + explicit mesh data, so the fake stands in faithfully while
asserting real geometry, keyframe coverage and shot continuity.

Run:  python3 -m unittest discover -s tests -v
"""
import json
import math
import os
import random
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

ROOT = Path(__file__).resolve().parent.parent
# works in the skill layout (production/{blender,audio,ci,qc}) and in a
# vendored project layout (scripts/ holding every module)
if (ROOT / "production").exists():
    _DIRS = [ROOT / "production" / d
             for d in ("blender", "audio", "ci", "qc")]
else:
    _DIRS = [ROOT / "scripts"]
for p in _DIRS:
    sys.path.insert(0, str(p))


# ---------------------------------------------------------------------------
# Fake Blender
# ---------------------------------------------------------------------------

class V:
    """Vector-ish triple (Blender locations are indexable + have .x/.y/.z)."""
    __slots__ = ("x", "y", "z")

    def __init__(self, v=(0, 0, 0)):
        self.x, self.y, self.z = float(v[0]), float(v[1]), float(v[2])

    def __iter__(self):
        return iter((self.x, self.y, self.z))

    def __getitem__(self, i):
        return (self.x, self.y, self.z)[i]

    def __len__(self):
        return 3

    def __repr__(self):
        return "V(%.3f, %.3f, %.3f)" % (self.x, self.y, self.z)


class FakeInput:
    def __init__(self):
        self.default_value = 0.0


class FakeInputs:
    def __init__(self):
        self._cache = {}

    def __getitem__(self, key):
        if key not in self._cache:
            self._cache[key] = FakeInput()
        return self._cache[key]

    def __contains__(self, key):
        return True


class FakeNode:
    def __init__(self, name="node"):
        self.name = name
        self.inputs = FakeInputs()


class FakeNodes:
    def get(self, name, default=None):
        return FakeNode(name)


class FakeNodeTree:
    def __init__(self):
        self.nodes = FakeNodes()


class FakeMaterial:
    kind = "material"

    def __init__(self, name):
        self.name = name
        self.use_nodes = False
        self.node_tree = FakeNodeTree()
        self.color = (0.5, 0.5, 0.5, 1.0)


class FakeMesh:
    kind = "mesh"

    def __init__(self, name):
        self.name = name
        self.materials = []
        self.verts = []
        self.faces = []

    def from_pydata(self, verts, edges, faces):
        self.verts = list(verts)
        self.faces = list(faces)

    def update(self):
        pass


class FakeCamera:
    kind = "camera"

    def __init__(self, name):
        self.name = name
        self.lens = 50.0

    def keyframe_insert(self, path, frame=None):
        pass


class FakeLight:
    kind = "light"

    def __init__(self, name, type="SUN"):
        self.name = name
        self.type = type
        self.energy = 1.0
        self.angle = 0.0
        self.color = (1, 1, 1)


class FakeWorld:
    kind = "world"

    def __init__(self, name):
        self.name = name
        self.use_nodes = False
        self.node_tree = FakeNodeTree()


class FakeConstraint:
    def __init__(self, type):
        self.type = type
        self.target = None
        self.track_axis = ""
        self.up_axis = ""


class FakeConstraints(list):
    def new(self, type="TRACK_TO"):
        c = FakeConstraint(type)
        self.append(c)
        return c


class FakeObject:
    def __init__(self, name, data=None):
        self.name = name
        self.data = data
        self.type = (getattr(data, "kind", "EMPTY").upper()
                     if data is not None else "EMPTY")
        self.children = []
        self._parent = None
        self._loc = V()
        self._scale = V((1, 1, 1))
        self._rot = V()
        self.hide_render = False
        self.hide_viewport = False
        self.empty_display_size = 1.0
        self.constraints = FakeConstraints()
        self.keys = {}
        self.keyvals = {}
        self.animation_data = types.SimpleNamespace(
            action=types.SimpleNamespace(fcurves=[]))

    # vector properties ----------------------------------------------------
    @property
    def location(self):
        return self._loc

    @location.setter
    def location(self, v):
        self._loc = V(v)

    @property
    def scale(self):
        return self._scale

    @scale.setter
    def scale(self, v):
        self._scale = V(v)

    @property
    def rotation_euler(self):
        return self._rot

    @rotation_euler.setter
    def rotation_euler(self, v):
        self._rot = V(v)

    @property
    def parent(self):
        return self._parent

    @parent.setter
    def parent(self, p):
        self._parent = p
        if p is not None and self not in p.children:
            p.children.append(self)

    # animation ------------------------------------------------------------
    def keyframe_insert(self, path, frame=None):
        self.keys.setdefault(path, []).append(frame)
        cur = {"location": self._loc, "rotation_euler": self._rot,
               "scale": self._scale}.get(path)
        self.keyvals.setdefault(path, []).append(
            tuple(cur) if cur is not None else None)


class FakeObjects:
    def __init__(self):
        self._items = []

    def new(self, name, data=None):
        o = FakeObject(name, data)
        self._items.append(o)
        return o

    def __iter__(self):
        return iter(list(self._items))

    def __len__(self):
        return len(self._items)

    def __getitem__(self, i):
        return self._items[i]


class FakeNamed:
    def __init__(self, factory):
        self._factory = factory
        self._items = []

    def new(self, name, *args, **kwargs):
        obj = self._factory(name, *args, **kwargs)
        self._items.append(obj)
        return obj


class FakeCollection:
    def __init__(self, registry):
        self._registry = registry

    @property
    def objects(self):
        reg = self._registry

        class _Linker:
            def link(self, obj):
                if obj not in reg._items:
                    reg._items.append(obj)
        return _Linker()


class FakeScene:
    def __init__(self, registry):
        self.collection = FakeCollection(registry)
        self.world = None
        self.frame_start = 1
        self.frame_end = 250
        self.frame_current = 1
        self.camera = None
        self.render = types.SimpleNamespace(
            engine="", resolution_x=0, resolution_y=0,
            resolution_percentage=100, fps=30, fps_base=1.0, filepath="",
            film_transparent=False,
            image_settings=types.SimpleNamespace(file_format="", color_mode=""))
        self.cycles = types.SimpleNamespace(
            samples=0, use_denoising=False, adaptive_threshold=0, max_bounces=0)
        self.view_settings = types.SimpleNamespace(view_transform="", look="")

    def frame_set(self, f):
        self.frame_current = f


def make_fake_bpy():
    bpy = types.ModuleType("bpy")
    bpy.data = types.SimpleNamespace(
        objects=FakeObjects(),
        meshes=FakeNamed(FakeMesh),
        materials=FakeNamed(FakeMaterial),
        cameras=FakeNamed(FakeCamera),
        lights=FakeNamed(FakeLight),
        worlds=FakeNamed(FakeWorld),
    )
    bpy.context = types.SimpleNamespace(scene=FakeScene(bpy.data.objects))
    bpy.ops = types.SimpleNamespace(
        render=types.SimpleNamespace(render=MagicMock()),
        wm=types.SimpleNamespace(read_factory_settings=MagicMock()))
    return bpy


def fresh_bpy():
    bpy = make_fake_bpy()
    sys.modules["bpy"] = bpy
    return bpy


import build_demo  # noqa: E402  (needs sys.path set; bpy imported lazily)
import scene_kit as kit  # noqa: E402


def walk(obj):
    yield obj
    for c in obj.children:
        yield from walk(c)


# ---------------------------------------------------------------------------
# Kit tests
# ---------------------------------------------------------------------------

class TestMeshFactories(unittest.TestCase):
    def setUp(self):
        self.bpy = fresh_bpy()

    def test_cube_geometry(self):
        o = kit.make_cube("c", size=(2, 4, 6))
        self.assertEqual(len(o.data.verts), 8)
        self.assertEqual(len(o.data.faces), 6)
        self.assertEqual(o.type, "MESH")
        self.assertIn(o, list(self.bpy.data.objects))

    def test_sphere_geometry(self):
        o = kit.uv_sphere("s", radius=0.5, segments=12, rings=8)
        self.assertEqual(len(o.data.verts), 9 * 12)
        self.assertGreater(len(o.data.faces), 80)

    def test_material_attaches(self):
        m = kit.make_material("m", (1, 0, 0))
        o = kit.make_cube("c", mat=m)
        self.assertEqual(o.data.materials, [m])

    def test_parent_children_link(self):
        p = kit.make_empty("p")
        c = kit.make_cube("c", parent=p)
        self.assertIs(c.parent, p)
        self.assertIn(c, p.children)


class TestHideTree(unittest.TestCase):
    def setUp(self):
        self.bpy = fresh_bpy()

    def test_hide_propagates(self):
        street = kit.StreetSet(name="st", seed=3)
        street.show(hide=True)
        hidden = [o for o in walk(street.root) if o.hide_render]
        self.assertGreater(len(hidden), 50)
        # unhide restores
        street.show(hide=False)
        self.assertTrue(all(not o.hide_render for o in walk(street.root)))


class TestCharacter(unittest.TestCase):
    def setUp(self):
        self.bpy = fresh_bpy()

    def test_structure(self):
        ch = kit.make_character("hero", shirt="red", hair="black")
        self.assertIsNotNone(ch.root)
        self.assertIsNotNone(ch.head)
        self.assertIsNotNone(ch.body)
        self.assertEqual(len(ch.eyes), 2)
        self.assertIsNotNone(ch.arm_l)
        self.assertIsNotNone(ch.leg_r)
        self.assertIsNotNone(ch.hair)

    def test_scale_applies(self):
        ch = kit.make_character("big", scale=1.4)
        self.assertEqual(tuple(ch.root.scale), (1.4, 1.4, 1.4))

    def test_no_hair_option(self):
        ch = kit.make_character("bald", hair="none")
        self.assertIsNone(ch.hair)


class TestCycles(unittest.TestCase):
    def setUp(self):
        self.bpy = fresh_bpy()

    def test_walk_axis_y(self):
        ch = kit.make_character("w", loc=(1, 2, 0))
        kit.walk_cycle(ch, 10, 70, axis="y", face_deg=180)
        vals = ch.root.keyvals["location"]
        self.assertTrue(all(abs(v[0] - 1) < 1e-9 for v in vals))
        self.assertGreater(vals[-1][1], 2)
        self.assertTrue(ch.root.keys["location"])

    def test_run_axis_x_distance(self):
        ch = kit.make_character("r", loc=(0, 0, 0))
        kit.run_cycle(ch, 0, 80, distance=6.0, axis="x")
        ys = [v[1] for v in ch.root.keyvals["location"]]
        self.assertTrue(all(abs(y) < 1e-9 for y in ys))
        self.assertAlmostEqual(ch.root.keyvals["location"][-1][0], 6.0,
                               delta=0.01)

    def test_legs_alternate(self):
        ch = kit.make_character("a")
        kit.walk_cycle(ch, 0, 48)
        l = ch.leg_l.keyvals["rotation_euler"]
        self.assertGreaterEqual(len(l), 4)
        self.assertNotEqual(l[0][0], l[1][0])   # swing alternates

    def test_blink_keys_scale(self):
        ch = kit.make_character("b")
        kit.blink(ch, 30)
        for e in ch.eyes:
            self.assertIn(30, e.keys["scale"])

    def test_wave_keys_arm(self):
        ch = kit.make_character("wv")
        kit.wave(ch, 10, dur=30)
        self.assertIn(10, ch.arm_r.keys["rotation_euler"])


class TestCameraRig(unittest.TestCase):
    def setUp(self):
        self.bpy = fresh_bpy()

    def test_shot_keys_camera_and_aim(self):
        ch = kit.make_character("s", loc=(2, 3, 0))
        rig = kit.CameraRig()
        rig.shot(10, 70, preset="medium_front", subject=ch, move="push_in")
        self.assertEqual(rig.camera.keys["location"][0], 10)
        self.assertIn(69, rig.camera.keys["location"])
        self.assertIn(10, rig.aim.keys["location"])
        self.assertTrue(any(c.type == "TRACK_TO" for c in rig.camera.constraints))

    def test_aim_end_overrides(self):
        ch = kit.make_character("s")
        rig = kit.CameraRig()
        rig.shot(0, 60, subject=ch, aim_end=(5, 7, 1.25))
        end_key = rig.aim.keyvals["location"][-1]
        self.assertEqual(end_key, (5.0, 7.0, 1.25))

    def test_follow_move_dollies(self):
        ch = kit.make_character("s", loc=(0, 0, 0))
        rig = kit.CameraRig()
        rig.shot(0, 60, subject=ch, move="follow", move_amt=6.0)
        cam = rig.camera.keyvals["location"]
        self.assertAlmostEqual(cam[-1][1] - cam[0][1], 6.0, places=5)

    def test_presets_cover_shot_vocabulary(self):
        needed = {"wide_establish", "medium_34", "low_angle",
                  "tracking_side", "crane_up_wide", "close_face"}
        self.assertTrue(needed.issubset(set(kit.CAMERA_PRESETS)))


class TestRenderConfig(unittest.TestCase):
    def setUp(self):
        self.bpy = fresh_bpy()

    def test_final_preset(self):
        sc = kit.configure_render("final", 1, 1080, "out")
        self.assertEqual(sc.render.engine, "CYCLES")
        self.assertEqual(sc.render.resolution_x, 1080)
        self.assertEqual(sc.render.resolution_y, 1920)
        self.assertEqual(sc.render.fps, 30)
        self.assertEqual((sc.frame_start, sc.frame_end), (1, 1080))
        self.assertTrue(sc.cycles.use_denoising)

    def test_preview_preset(self):
        sc = kit.configure_render("preview")
        self.assertEqual((sc.render.resolution_x, sc.render.resolution_y),
                         (540, 960))


# ---------------------------------------------------------------------------
# Demo tests
# ---------------------------------------------------------------------------

class TestDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bpy = fresh_bpy()
        cls.ctx = build_demo.build()
        build_demo.animate(cls.ctx)

    def test_shots_contiguous(self):
        shots = build_demo.SHOTS
        self.assertEqual(shots[0][1], 1)
        for i in range(len(shots) - 1):
            self.assertEqual(shots[i][2], shots[i + 1][1],
                             "gap/overlap at %s" % shots[i][0])
        self.assertEqual(shots[-1][2], build_demo.TOTAL_FRAMES)

    def test_two_characters_present(self):
        names = {o.name for o in self.bpy.data.objects}
        self.assertIn("mia_root", names)
        self.assertIn("sam_root", names)
        self.assertIn("ball", names)
        self.assertGreater(len(names), 60)

    def test_scene_camera_assigned(self):
        # regression: unset scene.camera made renders use the default
        # startup camera (which sat inside the hero tree -> black frames)
        self.assertIs(self.bpy.context.scene.camera, self.ctx["rig"].camera)

    def test_camera_animated_across_all_shots(self):
        rig = self.ctx["rig"]
        keys = rig.camera.keys["location"]
        self.assertGreaterEqual(len(keys), 16)      # >= 2 per shot
        starts = [s for _, s, _ in build_demo.SHOTS]
        for s in starts:
            self.assertIn(s, keys, "camera not keyed at shot start %d" % s)

    def test_aim_animated(self):
        rig = self.ctx["rig"]
        self.assertGreaterEqual(len(rig.aim.keys["location"]), 16)

    def test_characters_actually_move(self):
        mia = self.ctx["mia"].root.keyvals["location"]
        sam = self.ctx["sam"].root.keyvals["location"]
        mia_span = max(v[1] for v in mia) - min(v[1] for v in mia)
        sam_span = max(v[1] for v in sam) - min(v[1] for v in sam)
        self.assertGreater(sam_span, 9.0, "Sam should run ~11 m")
        self.assertGreater(mia_span, 3.0, "Mia repositions for finale")

    def test_ball_moves_and_stops(self):
        ball = self.ctx["ball"].root.keyvals["location"] \
            if hasattr(self.ctx["ball"], "root") else None
        # ball is a plain object; keys live on it
        b = self.ctx["ball"]
        locs = b.keyvals["location"]
        self.assertGreater(len(locs), 20)
        self.assertAlmostEqual(locs[-1][0], build_demo.BALL_HAND[0], places=3)
        self.assertAlmostEqual(locs[-1][2], build_demo.BALL_HAND[2], places=3)

    def test_ball_escape_reaches_target(self):
        b = self.ctx["ball"]
        ys = [v[1] for v in b.keyvals["location"]]
        self.assertGreater(max(ys), 6.0, "ball must roll down the street")

    def test_sfx_events_in_range(self):
        import build_mix
        for frame, fname, gain in build_mix.SFX_EVENTS:
            self.assertGreaterEqual(frame, 0)
            self.assertLess(frame, build_demo.TOTAL_FRAMES)
            self.assertGreater(gain, 0)

    def test_dump_scene(self):
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "dump.json")
            kit.dump_scene(path)
            rows = json.load(open(path))
            self.assertGreater(len(rows), 60)
            self.assertTrue(any(r["name"] == "mia_root" for r in rows))


# ---------------------------------------------------------------------------
# CI / audio / QC tests
# ---------------------------------------------------------------------------

class TestRenderPlan(unittest.TestCase):
    def test_shards_contiguous(self):
        import render_plan
        shards = render_plan.make_shards(1080, 24)
        self.assertEqual(len(shards), 24)
        self.assertEqual(shards[0]["start"], 1)
        self.assertEqual(shards[-1]["end"], 1080)
        total = sum(s["end"] - s["start"] + 1 for s in shards)
        self.assertEqual(total, 1080)
        for a, b in zip(shards, shards[1:]):
            self.assertEqual(a["end"] + 1, b["start"])

    def test_shards_clamp(self):
        import render_plan
        self.assertEqual(len(render_plan.make_shards(10, 50)), 10)
        self.assertEqual(render_plan.make_shards(10, 0)[0]["end"], 10)

    def test_plan_main_writes_files(self):
        import render_plan
        with tempfile.TemporaryDirectory() as td:
            rc = render_plan.main([
                "--plan", "4", "--preset", "preview",
                "--plan-out", os.path.join(td, "plan.json"),
                "--matrix-out", os.path.join(td, "matrix.json")])
            self.assertEqual(rc, 0)
            plan = json.load(open(os.path.join(td, "plan.json")))
            matrix = json.load(open(os.path.join(td, "matrix.json")))
            self.assertEqual(plan["preset"], "preview")
            self.assertEqual(len(matrix["include"]), 4)


class TestFinalize(unittest.TestCase):
    def test_order_frames_numeric(self):
        import finalize
        with tempfile.TemporaryDirectory() as td:
            for n in (10, 2, 1, 100):
                open(os.path.join(td, "f_%04d.png" % n), "wb").close()
            ordered = finalize.order_frames(td)
            nums = [int(os.path.basename(p).split("_")[1].split(".")[0])
                    for p in ordered]
            self.assertEqual(nums, [1, 2, 10, 100])

    def test_order_frames_empty_raises(self):
        import finalize
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(SystemExit):
                finalize.order_frames(td)

    def test_sha256_matches_hashlib(self):
        import hashlib
        import finalize
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "x.bin")
            data = b"skill01" * 1000
            open(p, "wb").write(data)
            self.assertEqual(finalize.sha256_file(p),
                             hashlib.sha256(data).hexdigest())


class TestSoundGen(unittest.TestCase):
    def test_deterministic(self):
        import sound_gen
        a = sound_gen.gen_bounce(random.Random(7))
        b = sound_gen.gen_bounce(random.Random(7))
        self.assertEqual(a, b)

    def test_lengths(self):
        import sound_gen
        self.assertEqual(len(sound_gen.gen_step(random.Random(1))),
                         int(sound_gen.SR * 0.09))
        self.assertEqual(len(sound_gen.gen_music(random.Random(2), dur=2.0)),
                         int(sound_gen.SR * 2.0))

    def test_samples_in_range(self):
        import sound_gen
        rng = random.Random(3)
        for fn in (sound_gen.gen_step, sound_gen.gen_bounce,
                   sound_gen.gen_whoosh, sound_gen.gen_pop,
                   sound_gen.gen_impact, sound_gen.gen_rain):
            for v in fn(rng):
                self.assertLessEqual(abs(v), 1.0, fn.__name__)

    def test_music_deterministic(self):
        import sound_gen
        a = sound_gen.gen_music(random.Random(5), dur=1.0)
        b = sound_gen.gen_music(random.Random(5), dur=1.0)
        self.assertEqual(a, b)


class TestBuildMix(unittest.TestCase):
    def _make_audio_dir(self, td):
        import sound_gen
        adir = os.path.join(td, "audio")
        os.makedirs(adir)
        for name, fn in (("music.wav", lambda r: sound_gen.gen_music(r, dur=2.0)),
                         ("bounce.wav", sound_gen.gen_bounce),
                         ("whoosh.wav", sound_gen.gen_whoosh),
                         ("pop.wav", sound_gen.gen_pop),
                         ("step.wav", sound_gen.gen_step),
                         ("impact.wav", sound_gen.gen_impact)):
            sound_gen._write_wav(os.path.join(adir, name),
                                 fn(random.Random(11)))
        return adir

    def test_mix_length_and_peak(self):
        import build_mix
        with tempfile.TemporaryDirectory() as td:
            adir = self._make_audio_dir(td)
            mix = build_mix.build_mix(adir, 2.0)
            self.assertEqual(len(mix), int(build_mix.SR * 2.0))
            peak = max(abs(v) for v in mix)
            self.assertLessEqual(peak, 10 ** (-1.4 / 20) + 1e-6)

    def test_events_add_energy(self):
        import build_mix
        with tempfile.TemporaryDirectory() as td:
            adir = self._make_audio_dir(td)
            ev = [(10, "bounce.wav", 1.0), (40, "whoosh.wav", 0.8)]
            with_events = build_mix.build_mix(adir, 2.0, events=ev)
            no_events = build_mix.build_mix(adir, 2.0, events=[])
            diff = sum(abs(a - b) for a, b in zip(with_events, no_events))
            self.assertGreater(diff, 1.0)

    def test_writes_file(self):
        import build_mix
        with tempfile.TemporaryDirectory() as td:
            adir = self._make_audio_dir(td)
            out = os.path.join(td, "mix.wav")
            sys.argv = ["build_mix.py", "--audio-dir", adir, "--out", out,
                        "--duration", "2.0"]
            try:
                build_mix.main()
            finally:
                sys.argv = ["test"]
            self.assertTrue(os.path.exists(out))


class TestQC(unittest.TestCase):
    def test_sha256_check_passes(self):
        import qc_video
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "v.mp4")
            open(p, "wb").write(b"data")
            res = qc_video.check_sha256(p)
            self.assertEqual(res["state"], "verified")
            self.assertTrue(res["pass_"])
            self.assertEqual(len(res["detail"]["sha256"]), 64)

    def test_container_missing_file_unsupported(self):
        import qc_video
        res = qc_video.check_container("/nonexistent/file.mp4")
        self.assertEqual(res["state"], "unsupported")
        self.assertFalse(res["pass_"])

    def test_duration_check_missing_file(self):
        import qc_video
        res = qc_video.check_duration_facts("/nope.mp4", 36.0, 30, "1080x1920")
        self.assertEqual(res["state"], "unsupported")

    def test_black_freeze_missing_file(self):
        import qc_video
        res = qc_video.check_black_freeze("/nope.mp4")
        self.assertIn(res["state"], ("unsupported",))


if __name__ == "__main__":
    unittest.main()
