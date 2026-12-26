"""Study and dressing-room details for the finished exploration only."""

import math

import bpy
from mathutils import Matrix, Vector

from planfilm.furniture.blend import blend_furniture, blend_soft
from planfilm import blender_scene as studio


def _print(model, width, side):
    """A pair of original cut-paper landscapes, with raised walnut frames."""
    h = width * 1.24
    b = model.box
    b(0, -0.009, 0, width, 0.016, h, "cotton", 0.002)
    for sign in (-1, 1):
        b(sign * (width / 2 - 0.009), -0.023, 0, 0.018, 0.044, h, "walnut", 0.002)
    for z in (0, h - 0.018):
        b(0, -0.023, z, width - 0.036, 0.044, 0.018, "walnut", 0.002)

    def shape(points, layer, material):
        verts = [(x * width, -0.019 - layer * 0.0008, z * h) for x, z in points]
        model.mesh(verts, [tuple(range(len(verts)))], "Horizon", Matrix.Identity(4), material)

    shape(
        [(-0.42, 0.07), (0.42, 0.07), (0.42, 0.93), (-0.42, 0.93)],
        0,
        "paper" if side < 0 else "sky",
    )
    angles = [math.tau * i / 64 for i in range(64)]
    shape(
        [(0.16 * side + 0.143 * math.cos(a), 0.7 + 0.115 * math.sin(a)) for a in angles],
        1,
        "earth" if side < 0 else "cotton",
    )
    for i, mat in enumerate(("sage", "ocean", "rust") if side < 0 else ("earth", "paper", "ocean")):
        line = [(-0.42, 0.07), (0.42, 0.07)]
        for j in range(49):
            x = 0.42 - 0.84 * j / 48
            z = 0.49 - i * 0.133 + 0.091 * math.sin(x * 5.1 + side * 1.8 + 2.3 * i)
            line.append((x, z))
        shape(line, 2 + i, mat)


def _diptych(model, level, room, desk_x, base):
    left, rear, w, _ = room["rect"]
    for i, (a, y, b, v, t) in enumerate(level["walls"]):
        if abs(y - rear) > 0.04 or abs(y - v) > 0.001 or i in level.get("parapets", []):
            continue
        lo, hi = max(left, min(a, b)) + 0.32, min(left + w, max(a, b)) - 0.32
        width = min(0.9, (hi - lo - 0.15) / 2, (level["height"] - 1.57) / 1.24)
        if width < 0.54:
            continue
        span = width + 0.075
        center = min(hi - span, max(lo + span, desk_x))
        for opening in level["openings"]:
            if opening["wall"] == i:
                x = a + math.copysign(opening["offset"], b - a)
                if abs(center - x) < span + opening["width"] / 2 + 0.22:
                    return
        for item in level["items"]:
            x, q, p, d = item["rect"]
            if (
                item["kind"] != "desk"
                and q < rear + t / 2 + 0.1
                and q + d > rear
                and x < center + span
                and x + p > center - span
            ):
                return
        for side in (-1, 1):
            x = center + side * (width + 0.15) / 2
            model.datum = studio.frame(x, -y - t / 2, base + 1.27)
            _print(model, width, side)
        return


def _lamp(model, x):
    z = 0.76
    model.round(x, 0, z, 0.196, 0.196, 0.018, "brass")
    model.round(x, 0, z + 0.018, 0.139, 0.139, 0.021, "marble")
    model.round(x, 0, z + 0.039, 0.017, 0.017, 0.285, "brass")
    blend_soft.lathe(
        model,
        x,
        0,
        z + 0.324,
        [
            (0.155, 0),
            (0.156, 0.006),
            (0.146, 0.028),
            (0.116, 0.066),
            (0.076, 0.09),
            (0.042, 0.101),
            (0.015, 0.103),
        ],
        "brass",
        n=64,
    )
    model.round(x, 0, z + 0.427, 0.03, 0.03, 0.012, "brass")
    model.round(x, 0, z + 0.318, 0.283, 0.283, 0.006, "light")
    light = bpy.data.lights.new("Reading lamp", "AREA")
    light.energy, light.color, light.shape, light.size = 2.8, (1, 0.64, 0.33), "DISK", 0.19
    obj = bpy.data.objects.new(light.name, light)
    model.group.objects.link(obj)
    obj.location = model.datum @ Vector((x, 0, z + 0.306))
    obj.visible_glossy = False


def _checkers(model):
    # Inlaid game board between the books and tray on larger coffee tables.
    pitch = 0.039
    model.box(0, 0, 0.39, 0.342, 0.342, 0.014, "walnut", 0.004)
    for i in range(8):
        for j in range(8):
            x, y = (i - 3.5) * pitch, (j - 3.5) * pitch
            dark = (i + j) % 2
            model.box(x, y, 0.404, pitch, pitch, 0.002, "walnut" if dark else "ash", 0)
            if dark and (j < 3 or j > 4):
                colour = "black" if j < 3 else "cotton"
                model.round(x, y, 0.406, 0.031, 0.031, 0.009, colour)
                model.round(x, y, 0.415, 0.026, 0.026, 0.0015, colour)


def _details(model, level, base):
    hung = set()
    for item in level.get("items", []):
        if item["kind"] not in {"desk", "cabinet", "coffee"}:
            continue
        x, y, w, d = item["rect"]
        cx, cy = x + w / 2, y + d / 2
        room = next(
            (
                r
                for r in level["rooms"]
                for a, q, p, h in [r["rect"]]
                if a < cx < a + p and q < cy < q + h
            ),
            None,
        )
        if not room:
            continue
        angle = item.get("rotation", 0)
        if angle % 180:
            w, d = d, w
        model.datum = studio.frame(cx, -cy, base, -math.radians(angle))
        if room["kind"] == "play" and item["kind"] == "coffee" and w >= 1.65 and d >= 0.52:
            _checkers(model)
        if (
            room["kind"] == "closet"
            and item["kind"] == "cabinet"
            and w > 1.4
            and d > 0.43
            and level["height"] > 2.72
        ):
            for i, mat in enumerate(("linen", "sage", "linen")):
                u = (i - 1) * 0.383
                model.box(u, 0, 2.19, 0.35, 0.371, 0.182, mat, 0.009)
                model.box(u, 0, 2.372, 0.36, 0.383, 0.022, mat, 0.004)
                model.box(u, -0.188, 2.26, 0.082, 0.005, 0.036, "brass", 0.002)
        if item["kind"] != "desk" or w < 1.65 or not 0.47 <= d <= 0.95:
            continue
        if room["kind"] in {"study", "bedroom"}:
            blend_furniture.books(model, -w * 0.215, 0, 0.76, 3)
            _lamp(model, w * 0.315)
        if room["kind"] == "study" and id(room) not in hung and cy - room["rect"][1] < 0.9:
            _diptych(model, level, room, cx, base)
            hung.add(id(room))


def setup(model, plan):
    old_group, old_datum = model.group, model.datum
    try:
        model.collection("16 | Study and dressing")
        base = 0.0
        for level in plan["floors"]:
            _details(model, level, base)
            base += level["height"]
    finally:
        model.group, model.datum = old_group, old_datum
