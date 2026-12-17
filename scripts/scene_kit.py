"""scene_kit.py — SKILL 01 reusable 3D cartoon production kit.

Canonical copy lives in the skill:
    VIDEO-INTELLIGENCE/.opencode/skills/skill-01/production/blender/scene_kit.py
Projects vendor a copy. Fix bugs here (skill first), never in a delivered
project.

Design notes
------------
* Everything is built from ``bpy.data.*`` factories + explicit mesh data
  (no ``bpy.ops``), so the whole kit runs under a MagicMock ``bpy`` in
  local tests (same pattern as the shipped mystery-reel suite).
* Proven Blender pitfalls encoded here:
  - ``hide_render`` does NOT propagate parent->children -> use ``hide_tree``.
  - keyframed two-key curves drift between neighbors -> insert hold keys.
  - deterministic randomness only (``random.Random(seed)``) for CI shards.
* Target style: cinematic 3D cartoon (references/visual-style-guide.md).
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Low-level object/mesh/material factories
# ---------------------------------------------------------------------------


def _link(obj):
    import bpy
    coll = bpy.context.scene.collection
    coll.objects.link(obj)
    return obj


def make_mesh_obj(name, verts, faces, mat=None, loc=(0, 0, 0), scale=(1, 1, 1),
                  rot=(0, 0, 0), parent=None):
    """Create an object from raw verts/faces and link it to the scene."""
    import bpy
    mesh = bpy.data.meshes.new(name + "_mesh")
    mesh.from_pydata([tuple(v) for v in verts], [], [list(f) for f in faces])
    mesh.update()
    if mat is not None:
        mesh.materials.append(mat)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = loc
    obj.scale = scale
    obj.rotation_euler = rot
    if parent is not None:
        obj.parent = parent
    _link(obj)
    return obj


def make_empty(name, loc=(0, 0, 0), parent=None):
    import bpy
    obj = bpy.data.objects.new(name, None)
    obj.empty_display_size = 0.2
    obj.location = loc
    if parent is not None:
        obj.parent = parent
    _link(obj)
    return obj


def make_material(name, color, rough=0.7, metal=0.0, emit=None, emit_strength=0.0):
    import bpy
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = None
    try:
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
    except Exception:
        bsdf = None
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = (
            float(color[0]), float(color[1]), float(color[2]), 1.0)
        bsdf.inputs["Roughness"].default_value = rough
        bsdf.inputs["Metallic"].default_value = metal
        if emit is not None:
            for key in ("Emission Color", "Emission"):
                if key in bsdf.inputs:
                    bsdf.inputs[key].default_value = (
                        float(emit[0]), float(emit[1]), float(emit[2]), 1.0)
                    break
            if "Emission Strength" in bsdf.inputs:
                bsdf.inputs["Emission Strength"].default_value = emit_strength
    else:
        # mock-bpy fallback: record intent on the material itself
        mat.color = (float(color[0]), float(color[1]), float(color[2]), 1.0)
    return mat


# ---------------------------------------------------------------------------
# Primitive generators (pure python -> deterministic)
# ---------------------------------------------------------------------------

def cube_verts(size=(1, 1, 1)):
    sx, sy, sz = size[0] / 2, size[1] / 2, size[2] / 2
    return [(-sx, -sy, -sz), (sx, -sy, -sz), (sx, sy, -sz), (-sx, sy, -sz),
            (-sx, -sy, sz), (sx, -sy, sz), (sx, sy, sz), (-sx, sy, sz)]


CUBE_FACES = [(0, 1, 2, 3), (4, 7, 6, 5), (0, 4, 5, 1),
              (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]


def make_cube(name, size=(1, 1, 1), mat=None, loc=(0, 0, 0), scale=(1, 1, 1),
              rot=(0, 0, 0), parent=None):
    return make_mesh_obj(name, cube_verts(size), CUBE_FACES, mat, loc, scale,
                         rot, parent)


def uv_sphere(name, radius=0.5, segments=16, rings=10, mat=None, loc=(0, 0, 0),
              scale=(1, 1, 1), parent=None):
    verts, faces = [], []
    for r in range(rings + 1):
        phi = math.pi * r / rings
        z = radius * math.cos(phi)
        rr = radius * math.sin(phi)
        for s in range(segments):
            th = 2 * math.pi * s / segments
            verts.append((rr * math.cos(th), rr * math.sin(th), z))
    for r in range(rings):
        for s in range(segments):
            a = r * segments + s
            b = r * segments + (s + 1) % segments
            c = (r + 1) * segments + (s + 1) % segments
            d = (r + 1) * segments + s
            faces.append((a, b, c, d))
    return make_mesh_obj(name, verts, faces, mat, loc, scale, (0, 0, 0), parent)


def cylinder(name, radius=0.5, depth=1.0, segments=16, mat=None, loc=(0, 0, 0),
             scale=(1, 1, 1), rot=(0, 0, 0), parent=None):
    verts, faces = [], []
    hz = depth / 2
    for s in range(segments):
        th = 2 * math.pi * s / segments
        x, y = radius * math.cos(th), radius * math.sin(th)
        verts.append((x, y, -hz))
        verts.append((x, y, hz))
    verts.append((0, 0, -hz))
    verts.append((0, 0, hz))
    cb, ct = 2 * segments, 2 * segments + 1
    for s in range(segments):
        a = 2 * s
        b = 2 * ((s + 1) % segments)
        faces.append((a, b, b + 1, a + 1))
        faces.append((cb, b, a))
        faces.append((ct, a + 1, b + 1))
    return make_mesh_obj(name, verts, faces, mat, loc, scale, rot, parent)


def make_plane(name, size=(10, 10), mat=None, loc=(0, 0, 0), parent=None):
    hx, hy = size[0] / 2, size[1] / 2
    verts = [(-hx, -hy, 0), (hx, -hy, 0), (hx, hy, 0), (-hx, hy, 0)]
    return make_mesh_obj(name, verts, [(0, 1, 2, 3)], mat, loc, (1, 1, 1),
                         (0, 0, 0), parent)


# ---------------------------------------------------------------------------
# Proven helpers
# ---------------------------------------------------------------------------

def hide_tree(obj, hide=True):
    """Set hide_render on obj and ALL descendants.

    Blender does not propagate hide_render parent->children (verified on
    shipped projects) - this walks the tree explicitly.
    """
    if obj is None:
        return
    try:
        obj.hide_render = hide
        obj.hide_viewport = hide
    except Exception:
        pass
    children = getattr(obj, "children", None) or []
    for child in children:
        hide_tree(child, hide)


def set_interp(obj, mode="BEZIER", data_path=None):
    """Best-effort interpolation set on an object's fcurves."""
    try:
        act = obj.animation_data.action
        for fc in act.fcurves:
            if data_path is not None and fc.data_path != data_path:
                continue
            for kp in fc.keyframe_points:
                kp.interpolation = mode
    except Exception:
        pass  # mock-bpy / slotted-action differences: never fatal


def key_location(obj, frame, loc=None):
    if loc is not None:
        obj.location = loc
    obj.keyframe_insert("location", frame=frame)


def key_rotation(obj, frame, rot=None):
    if rot is not None:
        obj.rotation_euler = rot
    obj.keyframe_insert("rotation_euler", frame=frame)


def key_scale(obj, frame, scale=None):
    if scale is not None:
        obj.scale = scale
    obj.keyframe_insert("scale", frame=frame)


def hold_keys(obj, frame, path="location", margin=1):
    """Re-insert current value at frame+-margin to stop Bezier drift."""
    obj.keyframe_insert(path, frame=frame - margin)
    obj.keyframe_insert(path, frame=frame + margin)


# ---------------------------------------------------------------------------
# Characters — round white head, minimal features, bold shirt (style spec)
# ---------------------------------------------------------------------------

CHAR_COLORS = {
    "blue":   (0.13, 0.35, 0.85),
    "red":    (0.85, 0.16, 0.16),
    "green":  (0.18, 0.65, 0.30),
    "yellow": (0.95, 0.78, 0.12),
    "purple": (0.55, 0.30, 0.80),
}
SKIN_WHITE = (0.96, 0.96, 0.94)
LIMB_BLACK = (0.05, 0.05, 0.05)
HAIR_COLORS = {"black": (0.04, 0.04, 0.04), "brown": (0.28, 0.16, 0.08),
               "gray": (0.62, 0.62, 0.62), "none": None}


@dataclass
class Character:
    """Handle to a built character; all shot animation uses these refs."""
    name: str
    root: object
    head: object
    body: object
    arm_l: object = None
    arm_r: object = None
    leg_l: object = None
    leg_r: object = None
    eyes: list = field(default_factory=list)
    mouth: object = None
    hair: object = None
    scale: float = 1.0

    @property
    def chest_height(self):
        return 1.05 * self.scale


def make_character(name, shirt="blue", hair="black", scale=1.0,
                   mouth="smile", loc=(0, 0, 0), seed=0):
    """Build a stylized cartoon character. Deterministic for a given seed.

    Proportions (meters, before scale): total ~1.75; big head r=0.42 at
    z~1.45; capsule-ish torso; thin black limbs; 2 dot eyes + arc mouth.
    """
    shirt_rgb = CHAR_COLORS.get(shirt, CHAR_COLORS["blue"])
    m_shirt = make_material(name + "_shirt", shirt_rgb, rough=0.85)
    m_skin = make_material(name + "_skin", SKIN_WHITE, rough=0.55)
    m_limb = make_material(name + "_limb", LIMB_BLACK, rough=0.8)
    m_eye = make_material(name + "_eye", (0.02, 0.02, 0.02), rough=0.4)

    root = make_empty(name + "_root", loc=loc)
    # torso
    body = make_cube(name + "_body", size=(0.52, 0.30, 0.62), mat=m_shirt,
                     loc=(0, 0, 0.95), parent=root)
    # head
    head = uv_sphere(name + "_head", radius=0.42, segments=20, rings=12,
                     mat=m_skin, loc=(0, 0, 1.62), parent=root)
    # eyes (front = -Y, camera side)
    eyes = []
    for i, ex in enumerate((-0.15, 0.15)):
        e = uv_sphere(name + "_eye%d" % i, radius=0.055, segments=10, rings=6,
                      mat=m_eye, loc=(ex, -0.37, 1.68), parent=root)
        eyes.append(e)
    # mouth: small flattened sphere as default smile
    mouth = make_cube(name + "_mouth", size=(0.16, 0.03, 0.045), mat=m_eye,
                      loc=(0, -0.40, 1.50), parent=root)
    # arms / legs
    arm_l = cylinder(name + "_arm_l", radius=0.055, depth=0.52, mat=m_limb,
                     loc=(-0.33, 0, 1.02), rot=(0, math.radians(18), 0),
                     parent=root)
    arm_r = cylinder(name + "_arm_r", radius=0.055, depth=0.52, mat=m_limb,
                     loc=(0.33, 0, 1.02), rot=(0, math.radians(-18), 0),
                     parent=root)
    leg_l = cylinder(name + "_leg_l", radius=0.06, depth=0.62, mat=m_limb,
                     loc=(-0.14, 0, 0.33), parent=root)
    leg_r = cylinder(name + "_leg_r", radius=0.06, depth=0.62, mat=m_limb,
                     loc=(0.14, 0, 0.33), parent=root)
    # hands
    uv_sphere(name + "_hand_l", radius=0.08, segments=10, rings=6, mat=m_skin,
              loc=(-0.44, 0, 0.78), parent=root)
    uv_sphere(name + "_hand_r", radius=0.08, segments=10, rings=6, mat=m_skin,
              loc=(0.44, 0, 0.78), parent=root)

    hair_obj = None
    if hair in HAIR_COLORS and HAIR_COLORS[hair] is not None:
        m_hair = make_material(name + "_hair", HAIR_COLORS[hair], rough=0.9)
        hair_obj = uv_sphere(name + "_hair", radius=0.43, segments=20,
                             rings=8, mat=m_hair, loc=(0, 0.06, 1.70),
                             scale=(1.0, 1.0, 0.55), parent=root)

    if scale != 1.0:
        root.scale = (scale, scale, scale)
    return Character(name=name, root=root, head=head, body=body, arm_l=arm_l,
                     arm_r=arm_r, leg_l=leg_l, leg_r=leg_r, eyes=eyes,
                     mouth=mouth, hair=hair_obj, scale=scale)


# ---------------------------------------------------------------------------
# Environment kit — persistent street set
# ---------------------------------------------------------------------------

class StreetSet:
    """One village street: ground, road, sidewalk, houses, trees, hedges.

    All parts parented under root so a shot can show/hide the whole set.
    """

    def __init__(self, name="street", seed=7, ground_size=(60, 90)):
        self.name = name
        self.rng = random.Random(seed)
        self.root = make_empty(name + "_root")
        self.parts = []
        self.build(ground_size)

    def _p(self, obj):
        obj.parent = self.root
        self.parts.append(obj)
        return obj

    def build(self, ground_size):
        m_grass = make_material("m_grass", (0.24, 0.52, 0.22), rough=0.95)
        m_road = make_material("m_road", (0.32, 0.33, 0.35), rough=0.9)
        m_walk = make_material("m_walk", (0.72, 0.71, 0.68), rough=0.9)
        m_line = make_material("m_line", (0.92, 0.90, 0.55), rough=0.8)

        self._p(make_plane("ground", size=ground_size, mat=m_grass,
                           loc=(0, 0, 0)))
        # road runs along +Y at x=0, width 6
        self._p(make_cube("road", size=(6, ground_size[1], 0.08), mat=m_road,
                          loc=(0, 0, 0.04)))
        self._p(make_cube("walk_l", size=(2.4, ground_size[1], 0.14),
                          mat=m_walk, loc=(-4.4, 0, 0.07)))
        self._p(make_cube("walk_r", size=(2.4, ground_size[1], 0.14),
                          mat=m_walk, loc=(4.4, 0, 0.07)))
        # dashed center line
        y = -ground_size[1] / 2 + 2
        i = 0
        while y < ground_size[1] / 2:
            self._p(make_cube("line_%02d" % i, size=(0.16, 1.6, 0.02),
                              mat=m_line, loc=(0, y, 0.09)))
            y += 4.0
            i += 1

        house_colors = [(0.94, 0.92, 0.86), (0.90, 0.86, 0.78),
                        (0.86, 0.90, 0.88), (0.93, 0.88, 0.80)]
        shutter_colors = [(0.15, 0.35, 0.70), (0.16, 0.50, 0.35)]
        # houses both sides
        for side in (-1, 1):
            y = -26.0
            h = 0
            while y < 30:
                w = self.rng.uniform(5.5, 7.5)
                d = self.rng.uniform(5.0, 6.5)
                hh = self.rng.uniform(3.2, 4.6)
                x = side * (8.5 + d / 2)
                self.house("house_%s%d" % ("L" if side < 0 else "R", h),
                           w, d, hh, house_colors[h % len(house_colors)],
                           shutter_colors[h % 2], (x, y, 0))
                y += w + self.rng.uniform(2.0, 4.0)
                h += 1

        # hedges along sidewalks
        for side in (-1, 1):
            y = -24.0
            j = 0
            while y < 28:
                self._p(make_cube("hedge_%s%d" % ("L" if side < 0 else "R", j),
                                  size=(1.2, 3.0, 0.9),
                                  mat=make_material("m_hedge", (0.13, 0.42, 0.16),
                                                    rough=0.95),
                                  loc=(side * 6.3, y, 0.45)))
                y += 4.2
                j += 1

        # hero tree near camera focus + background trees
        self.tree("tree_hero", (7.6, -6.0, 0), scale=1.35)
        for k, (tx, ty) in enumerate([(-8.0, -18.0), (8.4, 6.0),
                                      (-8.6, 12.0), (8.0, 22.0),
                                      (-8.2, 26.0)]):
            self.tree("tree_%d" % k, (tx, ty, 0),
                      scale=self.rng.uniform(0.85, 1.15))

        # fence foreground
        m_fence = make_material("m_fence", (0.55, 0.42, 0.28), rough=0.9)
        x = -14.0
        i = 0
        while x < -6.5:
            self._p(make_cube("fence_post_%02d" % i, size=(0.14, 0.14, 1.1),
                              mat=m_fence, loc=(x, -14.0, 0.55)))
            x += 1.1
            i += 1
        self._p(make_cube("fence_rail_top", size=(7.8, 0.1, 0.12),
                          mat=m_fence, loc=(-10.4, -14.0, 0.95)))
        self._p(make_cube("fence_rail_bot", size=(7.8, 0.1, 0.12),
                          mat=m_fence, loc=(-10.4, -14.0, 0.45)))

    def house(self, name, w, d, h, wall, shutter, loc):
        m_wall = make_material("m_" + name + "_wall", wall, rough=0.85)
        m_roof = make_material("m_" + name + "_roof", (0.72, 0.36, 0.22),
                               rough=0.9)
        m_win = make_material("m_" + name + "_win", (0.65, 0.82, 0.95),
                              rough=0.25, metal=0.1)
        m_sh = make_material("m_" + name + "_sh", shutter, rough=0.75)
        m_door = make_material("m_" + name + "_door", (0.45, 0.28, 0.16),
                               rough=0.8)
        self._p(make_cube(name + "_body", size=(d, w, h), mat=m_wall,
                          loc=(loc[0], loc[1], loc[2] + h / 2)))
        # roof: squashed cube rotated 45deg reads as pitched cap
        self._p(make_cube(name + "_roof", size=(d * 1.12, w * 1.12, h * 0.42),
                          mat=m_roof,
                          loc=(loc[0], loc[1], loc[2] + h + h * 0.16),
                          rot=(0, math.radians(45), 0),
                          scale=(1.0, 1.0, 0.75)))
        # door on street side
        side = -1 if loc[0] > 0 else 1
        face_x = loc[0] + side * (d / 2 + 0.03)
        self._p(make_cube(name + "_door", size=(0.1, 1.1, 2.0), mat=m_door,
                          loc=(face_x, loc[1] - w * 0.18, 1.0)))
        # windows + shutters
        for wy in (loc[1] - w * 0.28, loc[1] + w * 0.24):
            self._p(make_cube(name + "_win", size=(0.08, 1.0, 1.1), mat=m_win,
                              loc=(face_x, wy, h * 0.62)))
            self._p(make_cube(name + "_sh_a", size=(0.06, 0.34, 1.16),
                              mat=m_sh, loc=(face_x, wy - 0.70, h * 0.62)))
            self._p(make_cube(name + "_sh_b", size=(0.06, 0.34, 1.16),
                              mat=m_sh, loc=(face_x, wy + 0.70, h * 0.62)))

    def tree(self, name, loc, scale=1.0):
        m_trunk = make_material("m_" + name + "_trunk", (0.36, 0.24, 0.14),
                                rough=0.95)
        m_leaf = make_material("m_" + name + "_leaf", (0.16, 0.46, 0.18),
                               rough=0.95)
        self._p(cylinder(name + "_trunk", radius=0.24 * scale,
                         depth=3.4 * scale, mat=m_trunk,
                         loc=(loc[0], loc[1], 1.7 * scale)))
        rng = self.rng
        for i in range(4):
            ox = rng.uniform(-0.9, 0.9) * scale
            oy = rng.uniform(-0.9, 0.9) * scale
            oz = rng.uniform(0.0, 1.1) * scale
            r = rng.uniform(1.1, 1.6) * scale
            self._p(uv_sphere("%s_leaf%d" % (name, i), radius=r,
                              segments=14, rings=9, mat=m_leaf,
                              loc=(loc[0] + ox, loc[1] + oy,
                                   3.6 * scale + oz)))

    def show(self, hide=False):
        hide_tree(self.root, hide)


# ---------------------------------------------------------------------------
# Lighting rigs
# ---------------------------------------------------------------------------

def light_day(sun_energy=3.5, sun_rot=(math.radians(50), 0,
                                      math.radians(35))):
    import bpy
    sun = bpy.data.lights.new("sun_day", type="SUN")
    sun.energy = sun_energy
    sun.angle = math.radians(2.5)          # soft shadow edge (verified)
    sun.color = (1.0, 0.97, 0.92)
    obj = bpy.data.objects.new("sun_day", sun)
    obj.rotation_euler = sun_rot
    _link(obj)
    world = bpy.context.scene.world
    if world is None:
        world = bpy.data.worlds.new("world")
        bpy.context.scene.world = world
    world.use_nodes = True
    try:
        bg = world.node_tree.nodes.get("Background")
        bg.inputs[0].default_value = (0.45, 0.65, 0.95, 1.0)
        bg.inputs[1].default_value = 0.6
    except Exception:
        pass
    return obj


def light_night():
    import bpy
    moon = bpy.data.lights.new("sun_night", type="SUN")
    moon.energy = 0.35
    moon.angle = math.radians(4)
    moon.color = (0.55, 0.65, 1.0)
    obj = bpy.data.objects.new("sun_night", moon)
    obj.rotation_euler = (math.radians(60), 0, math.radians(-140))
    _link(obj)
    world = bpy.context.scene.world
    if world is None:
        world = bpy.data.worlds.new("world")
        bpy.context.scene.world = world
    world.use_nodes = True
    try:
        bg = world.node_tree.nodes.get("Background")
        bg.inputs[0].default_value = (0.02, 0.04, 0.10, 1.0)
        bg.inputs[1].default_value = 0.35
    except Exception:
        pass
    return obj


# ---------------------------------------------------------------------------
# Camera rig — presets + shot dicts (references/cinematic-camera-system.md)
# ---------------------------------------------------------------------------

CAMERA_PRESETS = {
    "wide_establish": dict(lens=24, offset=(10.0, -14.0, 4.0), aim=(0, 0, 1.4)),
    "street_high":    dict(lens=28, offset=(6.0, -10.0, 7.0), aim=(0, 0, 1.2)),
    "medium_front":   dict(lens=35, offset=(0.0, -5.0, 1.6), aim=(0, 0, 1.45)),
    "medium_34":      dict(lens=35, offset=(3.0, -4.5, 1.6), aim=(0, 0, 1.45)),
    "close_face":     dict(lens=50, offset=(0.6, -2.2, 1.58), aim=(0, 0, 1.55)),
    "low_angle":      dict(lens=24, offset=(2.5, -4.0, 0.4), aim=(0, 0, 2.2)),
    "tracking_side":  dict(lens=35, offset=(5.5, 0.0, 1.5), aim=(0, 0, 1.3)),
    "over_shoulder":  dict(lens=40, offset=(-1.2, -3.4, 1.7), aim=(0, 0, 1.5)),
    "crane_up_wide":  dict(lens=24, offset=(8.0, -12.0, 2.0), aim=(0, 0, 1.6)),
}


def make_camera(name="cam_main", lens=35):
    import bpy
    cam = bpy.data.cameras.new(name)
    cam.lens = lens
    obj = bpy.data.objects.new(name, cam)
    _link(obj)
    return obj


class CameraRig:
    """Single camera for the whole project; cuts = re-key at shot bounds."""

    def __init__(self, camera=None, name="cam_main"):
        self.camera = camera or make_camera(name)
        self.aim = make_empty("cam_aim", loc=(0, 0, 1.4))

    def _apply_constraints(self, track=True):
        cam = self.camera
        try:
            for c in list(cam.constraints):
                cam.constraints.remove(c)
            if track:
                con = cam.constraints.new(type="TRACK_TO")
                con.target = self.aim
                con.track_axis = "TRACK_NEGATIVE_Z"
                con.up_axis = "UP_Y"
        except Exception:
            pass

    def shot(self, start, end, preset="medium_front", subject=None,
             offset=None, aim=None, move="none", move_amt=0.8, lens=None,
             track=True, aim_start=None, aim_end=None):
        """Key one shot. Absolute world positions when subject is None.

        aim_start/aim_end override the subject-derived aim at the shot's
        first/last keyed frame — required when the subject MOVES during the
        shot (tracking/pan shots), otherwise the camera aims at the
        subject's build-time position for the whole shot.
        """
        p = CAMERA_PRESETS.get(preset, CAMERA_PRESETS["medium_front"])
        off = offset if offset is not None else p["offset"]
        aimz = aim if aim is not None else p["aim"]

        # aim target: subject chest or fixed point (Character has .root;
        # plain props like the ball are world-positioned objects themselves)
        subj_root = getattr(subject, "root", subject)
        if subject is not None:
            base = list(subj_root.location)
            aim_pt = (base[0], base[1], base[2] + aimz[2])
        else:
            base = [0.0, 0.0, 0.0]
            aim_pt = tuple(aimz)
        if aim_start is not None:
            aim_pt = tuple(aim_start)
        aim_final = tuple(aim_end) if aim_end is not None else aim_pt
        self.aim.location = aim_pt
        key_location(self.aim, start, aim_pt)
        key_location(self.aim, end - 1, aim_final)

        cam_pos = (base[0] + off[0], base[1] + off[1], base[2] + off[2])
        if move == "push_in":
            d = math.hypot(off[0], off[1]) or 1.0
            k = move_amt / d
            end_pos = (base[0] + off[0] * (1 - k),
                       base[1] + off[1] * (1 - k), cam_pos[2])
        elif move == "crane_up":
            end_pos = (cam_pos[0], cam_pos[1], cam_pos[2] + move_amt)
        elif move == "follow":
            # dolly alongside the subject along +Y at subject speed
            end_pos = (cam_pos[0], cam_pos[1] + move_amt, cam_pos[2])
        elif move == "pan":
            end_pos = cam_pos  # handled via aim drift below
        else:
            end_pos = cam_pos

        self.camera.location = cam_pos
        key_location(self.camera, start, cam_pos)
        if move in ("push_in", "crane_up", "follow"):
            key_location(self.camera, end - 1, end_pos)
        elif move == "pan":
            key_location(self.camera, end - 1, cam_pos)
            # drift the aim sideways to simulate a pan (unless aim_end set)
            if aim_end is None:
                self.aim.location = aim_pt
                key_location(self.aim, end - 1,
                             (aim_pt[0] + move_amt, aim_pt[1], aim_pt[2]))
        else:
            key_location(self.camera, end - 1, cam_pos)

        # hold keys kill bezier drift between shots (verified pitfall)
        for f in (start + 1, end - 2):
            if f > start and f < end - 1:
                key_location(self.camera, f,
                             cam_pos if move == "none" else None)
        if lens is not None:
            self.camera.data.lens = lens
            try:
                self.camera.data.keyframe_insert("lens", frame=start)
            except Exception:
                pass
        self._apply_constraints(track=track)
        return self.camera


# ---------------------------------------------------------------------------
# Animation cycles (references/animation-techniques.md)
# ---------------------------------------------------------------------------

def walk_cycle(ch, start, end, stride=0.9, step_frames=12, direction=1.0,
               face_deg=90.0, axis="x"):
    """Key a walk from start to end; root translates along `axis` ('x' or 'y')."""
    import math as _m
    frames = list(range(start, end, step_frames))
    if not frames:
        frames = [start]
    x0 = ch.root.location.x
    y = ch.root.location.y
    z = ch.root.location.z
    ch.root.rotation_euler = (0, 0, _m.radians(face_deg))
    n = len(frames)
    for i, f in enumerate(frames):
        # root position: linear across the span
        t = (f - start) / max(1, (end - start))
        d = direction * stride * 3.0 * t
        if axis == "x":
            key_location(ch.root, f, (x0 + d, y, z))
        else:
            key_location(ch.root, f, (x0, y + d, z))
        # legs swing
        swing = _m.radians(25) * (1 if i % 2 == 0 else -1)
        for leg, sgn in ((ch.leg_l, 1), (ch.leg_r, -1)):
            if leg is not None:
                key_rotation(leg, f, (swing * sgn * direction, 0, 0))
        # arms counter-swing
        aswing = _m.radians(20) * (1 if i % 2 == 0 else -1)
        for arm, sgn in ((ch.arm_l, -1), (ch.arm_r, 1)):
            if arm is not None:
                key_rotation(arm, f, (aswing * sgn, 0, _m.radians(10 * sgn)))
        # body bob
        key_location(ch.body, f, (0, 0, 0.95 + (0.03 if i % 2 else 0.0)))
    # settle
    f = min(end, frames[-1] + step_frames)
    t = (f - start) / max(1, (end - start))
    d = direction * stride * 3.0 * min(t, 1.0)
    if axis == "x":
        key_location(ch.root, f, (x0 + d, y, z))
    else:
        key_location(ch.root, f, (x0, y + d, z))
    for leg in (ch.leg_l, ch.leg_r):
        if leg is not None:
            key_rotation(leg, f, (0, 0, 0))
    for arm in (ch.arm_l, ch.arm_r):
        if arm is not None:
            key_rotation(arm, f, (0, 0, 0))
    key_location(ch.body, f, (0, 0, 0.95))


def run_cycle(ch, start, end, distance=6.0, step_frames=8, direction=1.0,
              face_deg=90.0, axis="x"):
    """Run: faster cycle, forward lean, longer stride. axis='x'|'y'."""
    import math as _m
    frames = list(range(start, end, step_frames))
    if not frames:
        frames = [start]
    x0 = ch.root.location.x
    y0 = ch.root.location.y
    z = ch.root.location.z
    ch.root.rotation_euler = (0, _m.radians(10), _m.radians(face_deg))
    n = max(1, len(frames))
    for i, f in enumerate(frames):
        t = (f - start) / max(1, (end - start))
        d = direction * distance * t
        if axis == "x":
            key_location(ch.root, f, (x0 + d, y0, z))
        else:
            key_location(ch.root, f, (x0, y0 + d, z))
        swing = _m.radians(42) * (1 if i % 2 == 0 else -1)
        for leg, sgn in ((ch.leg_l, 1), (ch.leg_r, -1)):
            if leg is not None:
                key_rotation(leg, f, (swing * sgn * direction, 0, 0))
        aswing = _m.radians(38) * (1 if i % 2 == 0 else -1)
        for arm, sgn in ((ch.arm_l, -1), (ch.arm_r, 1)):
            if arm is not None:
                key_rotation(arm, f, (aswing * sgn, 0, _m.radians(14 * sgn)))
        key_location(ch.body, f, (0, 0, 0.95 + (0.05 if i % 2 else 0.0)))
    f = min(end, frames[-1] + step_frames)
    t = (f - start) / max(1, (end - start))
    d = direction * distance * min(t, 1.0)
    if axis == "x":
        key_location(ch.root, f, (x0 + d, y0, z))
    else:
        key_location(ch.root, f, (x0, y0 + d, z))
    ch.root.rotation_euler = (0, 0, _m.radians(face_deg))
    for leg in (ch.leg_l, ch.leg_r):
        if leg is not None:
            key_rotation(leg, f, (0, 0, 0))
    for arm in (ch.arm_l, ch.arm_r):
        if arm is not None:
            key_rotation(arm, f, (0, 0, 0))
    key_location(ch.body, f, (0, 0, 0.95))


def blink(ch, frame):
    """Single blink: eyes squash for ~3 frames."""
    for e in ch.eyes:
        key_scale(e, frame - 1, (1, 1, 1))
        key_scale(e, frame, (1, 1, 0.08))
        key_scale(e, frame + 2, (1, 1, 1))


def wave(ch, start, dur=30):
    """Raise right arm and wave it."""
    frames = list(range(start, start + dur, 6))
    for i, f in enumerate(frames):
        if ch.arm_r is not None:
            key_rotation(ch.arm_r, f,
                         (0, math.radians(-140),
                          math.radians(25 if i % 2 == 0 else -25)))
    if ch.arm_r is not None:
        key_rotation(ch.arm_r, start + dur, (0, math.radians(-18), 0))


def point(ch, start, dur=24):
    if ch.arm_l is not None:
        key_rotation(ch.arm_l, start, (0, math.radians(75), 0))
        key_rotation(ch.arm_l, start + dur, (0, math.radians(18), 0))


def bounce_prop(obj, start, end, base_z, height=1.2, period=18):
    """Ball-style bounce: parabolic hops every `period` frames."""
    f = start
    while f < end:
        steps = min(period, end - f)
        for k in range(steps + 1):
            t = k / period
            z = base_z + height * 4 * t * (1 - t)
            key_location(obj, f + k, (obj.location.x, obj.location.y, z))
        f += period


def roll_move(obj, start, end, frm, to):
    """Roll a ball between two xy points; rotation follows distance."""
    dist = math.hypot(to[0] - frm[0], to[1] - frm[1])
    key_location(obj, start, (frm[0], frm[1], frm[2]))
    key_location(obj, end, (to[0], to[1], to[2]))
    key_rotation(obj, start, (0, 0, 0))
    key_rotation(obj, end, (0, dist / 0.35, 0))  # r=0.35 ball
    set_interp(obj, "LINEAR", "location")
    set_interp(obj, "LINEAR", "rotation_euler")


# ---------------------------------------------------------------------------
# Render configuration (references/lighting-and-rendering.md)
# ---------------------------------------------------------------------------

RENDER_PRESETS = {
    # name: (res_x, res_y, samples, fps)
    "preview":  (540, 960, 4, 30),
    "final":    (1080, 1920, 16, 30),
    "standard": (1080, 1920, 32, 30),
    "4k":       (2160, 3840, 32, 30),
}


def configure_render(preset="final", frame_start=1, frame_end=90,
                     out_dir="output/frames"):
    import bpy
    rx, ry, spp, fps = RENDER_PRESETS.get(preset, RENDER_PRESETS["final"])
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.render.resolution_x = rx
    sc.render.resolution_y = ry
    sc.render.resolution_percentage = 100
    sc.render.fps = fps
    sc.render.fps_base = 1.0
    sc.frame_start = frame_start
    sc.frame_end = frame_end
    sc.render.filepath = out_dir + "/"
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    try:
        sc.cycles.device = "CPU"
        sc.cycles.samples = spp
        sc.cycles.use_denoising = True
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
        try:
            sc.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        except Exception:
            pass
        sc.cycles.adaptive_threshold = 0.01
        sc.cycles.max_bounces = 4
        sc.render.film_transparent = False
    except Exception:
        pass
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Punchy"
    except Exception:
        try:
            sc.view_settings.view_transform = "Filmic"
        except Exception:
            pass
    return sc


def dump_scene(out_path):
    """Dump object hierarchy for QC diffing (character/set consistency)."""
    import json
    import bpy
    rows = []
    for obj in bpy.data.objects:
        mat = None
        try:
            if getattr(obj.data, "materials", None):
                m = obj.data.materials[0]
                if m is not None and hasattr(m, "color"):
                    mat = tuple(round(c, 3) for c in m.color)
        except Exception:
            pass
        rows.append(dict(name=obj.name, type=obj.type,
                         parent=obj.parent.name if obj.parent else None,
                         loc=[round(v, 3) for v in obj.location],
                         scale=[round(v, 3) for v in obj.scale],
                         color=mat))
    with open(out_path, "w") as fh:
        json.dump(rows, fh, indent=1)
    return out_path
