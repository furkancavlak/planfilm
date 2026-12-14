"""Finished, hollow bathtubs and compact fittings for the exploration shot only."""

from math import copysign, cos, pi, sin, tau

import bpy
from mathutils import Matrix, Vector


def _bowl(model, a, b):
    # Continuous section from the foot up over the rolled rim to the recessed floor.
    rings = (
        (0.86, 0.78, 0.018),
        (0.90, 0.84, 0.026),
        (0.93, 0.89, 0.056),
        (0.95, 0.92, 0.104),
        (0.995, 0.985, 0.480),
        (1.0, 1.0, 0.531),
        (0.997, 0.995, 0.546),
        (0.984, 0.971, 0.553),
        (0.920, 0.897, 0.553),
        (0.901, 0.863, 0.545),
        (0.892, 0.847, 0.530),
        (0.868, 0.808, 0.470),
        (0.760, 0.681, 0.202),
        (0.719, 0.646, 0.148),
        (0.674, 0.596, 0.120),
        (0.635, 0.544, 0.108),
        (0.590, 0.503, 0.105),
        (0.540, 0.460, 0.105),
    )
    points, faces = [], []
    count = 96
    for row, (rx, ry, z) in enumerate(rings):
        for i in range(count):
            angle = tau * i / count
            x, y = cos(angle), sin(angle)
            points.append(
                (a * rx * copysign(abs(x) ** 0.53, x), b * ry * copysign(abs(y) ** 0.53, y), z)
            )
            if row:
                j = row * count + i
                k = row * count + (i + 1) % count
                faces.append((j - count, k - count, k, j))
    faces += [tuple(reversed(range(count))), tuple(range(len(points) - count, len(points)))]
    model.mesh(points, faces, "Bath | rolled porcelain", Matrix.Identity(4), "ceramic", smooth=True)
    model.box(0, 0, 0, a * 1.39, b * 1.23, 0.022, "black", 0.008)
    model.round(-a * 0.39, 0, 0.105, 0.066, 0.066, 0.003, "black")
    model.round(-a * 0.39, 0, 0.108, 0.057, 0.057, 0.003, "brass")


def _tap(model, a, b):
    # A bent brass tube with its foot entirely on the flat deck.
    x = -0.95 * a
    radius = min(0.083, a * 0.15)
    path = [(x, 0.554, 0.0)]
    for i in range(25):
        angle = pi * i / 24
        path.append((x + radius * (1 - cos(angle)), 0.704 + radius * sin(angle), angle))
    path.append((x + 2 * radius, 0.671, pi))
    points, faces = [], []
    for row, (u, z, angle) in enumerate(path):
        for i in range(16):
            t = tau * i / 16
            points.append(
                (u + 0.012 * cos(t) * cos(angle), 0.012 * sin(t), z - 0.012 * cos(t) * sin(angle))
            )
            if row:
                j, k = row * 16 + i, row * 16 + (i + 1) % 16
                faces.append((j - 16, k - 16, k, j))
    model.mesh(points, faces, "Bath | arch spout", Matrix.Identity(4), "brass", smooth=True)
    model.round(x, 0, 0.552, 0.042, 0.042, 0.012, "brass")
    model.round(x + 2 * radius, 0, 0.668, 0.019, 0.019, 0.005, "black")
    for y in (-b * 0.33, b * 0.33):
        model.round(x, y, 0.551, 0.038, 0.038, 0.044, "brass")
        model.box(x + 0.018, y, 0.591, 0.065, 0.014, 0.012, "brass", 0.004)


def _tray(model, a, b):
    x = 0.47 * a
    model.box(x, 0, 0.553, 0.243, b * 1.97, 0.022, "walnut", 0.006)
    for side in (-1, 1):
        model.box(x + side * 0.115, 0, 0.573, 0.011, b * 1.94, 0.011, "walnut", 0.003)
    for i in range(2):
        model.box(x, -0.39 * b, 0.575 + 0.036 * i, 0.194, 0.195, 0.039, "cotton", 0.018)
    model.round(x - 0.031, 0.48 * b, 0.575, 0.077, 0.077, 0.132, "earth")
    model.round(x - 0.031, 0.48 * b, 0.707, 0.035, 0.035, 0.023, "brass")
    model.round(x - 0.031, 0.48 * b, 0.730, 0.011, 0.011, 0.017, "black")
    model.box(x - 0.009, 0.48 * b, 0.747, 0.063, 0.015, 0.009, "black", 0.003)
    model.round(x + 0.043, 0.19 * b, 0.575, 0.088, 0.088, 0.058, "ceramic")
    model.round(x + 0.043, 0.19 * b, 0.633, 0.09, 0.09, 0.011, "oak")


def _towel(model, level, a, b):
    # Fit a rail only on a continuous, opening-free wall behind the tap.
    inv = model.datum.inverted()
    for index, (x, y, u, v, thick) in enumerate(level["walls"]):
        p = inv @ Vector((x, -y, 0))
        q = inv @ Vector((u, -v, 0))
        wall = p.x + thick / 2
        if abs(p.x - q.x) > 0.001 or not -a - 0.28 <= wall <= -a + 0.01:
            continue
        if min(p.y, q.y) > -0.30 or max(p.y, q.y) < 0.30 or index in level.get("parapets", []):
            continue
        if any(
            o["wall"] == index and abs(abs(p.y) - o["offset"]) < o["width"] / 2 + 0.30
            for o in level["openings"]
        ):
            continue
        width = min(0.54, 1.62 * b)
        rail = wall + 0.079
        for side in (-1, 1):
            model.box(wall + 0.04, side * width * 0.46, 1.50, 0.08, 0.021, 0.021, "brass")
        model.round(rail, 0, 1.51 - width / 2, 0.019, 0.019, width, "brass", (pi / 2, 0, 0))
        profile = [(-0.018, 1.04), (-0.018, 1.48)]
        profile.extend(
            (-0.018 * cos(pi * i / 12), 1.51 + 0.018 * sin(pi * i / 12)) for i in range(13)
        )
        profile.extend((0.018, z) for z in (1.47, 1.26, 1.04, 0.984, 0.977, 0.969, 0.962, 0.924))
        points, faces = [], []
        for j, (dx, z) in enumerate(profile):
            for i in range(41):
                t = i / 40
                fold = (1.53 - z) * 0.018 * sin(7 * pi * t)
                points.append((rail + dx + fold, (t - 0.5) * width * 0.73, z + 0.42 * fold))
                if j and i:
                    n = len(points) - 1
                    faces.append((n - 42, n - 1, n, n - 41))
        cloth = model.mesh(
            points, faces, "Bath | hand towel", Matrix.Identity(4), "cotton", smooth=True
        )
        cloth.data.materials.append(model.materials["linen"])
        for face in cloth.data.polygons:
            if face.index // 40 in (len(profile) - 5, len(profile) - 3):
                face.material_index = 1
        cloth.modifiers.new("Folded edge", "SOLIDIFY").thickness = 0.003
        return


def setup(model, plan):
    """Replace only matching tub meshes after the showcase animation has settled."""
    old_group, old_datum = model.group, model.datum
    scene = bpy.context.scene
    if any(c.get("explore_bath") for c in scene.collection.children):
        return
    base = 0
    try:
        for level in plan["floors"]:
            for index, item in enumerate(level.get("items", [])):
                if item["kind"] != "tub":
                    continue
                x, y, w, d = item["rect"]
                if min(w, d) < 0.48 or max(w, d) < 0.95:
                    continue
                if model.group == old_group:
                    model.collection("16 | Explore bath")
                    model.group["explore_bath"] = True
                for obj in scene.objects:
                    if obj.type != "MESH" or obj.get("item_id") != index:
                        continue
                    p = obj.matrix_world.translation
                    if x <= p.x <= x + w and y <= -p.y <= y + d and base <= p.z <= base + 0.60:
                        obj.hide_render = True
                center = (x + w / 2, -y - d / 2, base)
                model.datum = Matrix.Translation(center) @ Matrix.Rotation(
                    0 if w >= d else pi / 2, 4, "Z"
                )
                a, b = max(w, d) / 2, min(w, d) / 2
                _bowl(model, a, b)
                _tap(model, a, b)
                _tray(model, a, b)
                _towel(model, level, a, b)
            base += level["height"]
    finally:
        model.group, model.datum = old_group, old_datum
