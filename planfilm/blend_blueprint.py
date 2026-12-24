"""Plan-space linework for the opening shot. All distances are in metres."""

from math import cos, hypot, pi, radians, sin

import bpy
from mathutils import Matrix

from planfilm.blend_stairs import geometry


class Layer:
    """One mesh per pen weight. Flip plan Y only at the mesh boundary."""

    def __init__(self, name, height, tint):
        self.name, self.height, self.tint = name, height, tint
        self.points, self.faces = [], []

    def line(self, a, b, weight, extend=0):
        x, y = a
        dx, dy = b[0] - x, b[1] - y
        length = hypot(dx, dy)
        if length < 0.00001:
            return
        ux, uy = dx / length, dy / length
        i = len(self.points)
        for t, s in ((-extend, 1), (length + extend, 1), (length + extend, -1), (-extend, -1)):
            self.points.append(
                (x + t * ux - s * uy * weight / 2, -y - t * uy - s * ux * weight / 2, self.height)
            )
        self.faces.append((i, i + 1, i + 2, i + 3))

    def path(self, points, weight):
        for a, b in zip(points, points[1:]):
            self.line(a, b, weight, weight * 0.34)

    def emit(self, model):
        name = "Blueprint | " + self.name
        mat = bpy.data.materials.new(name)
        mat.use_nodes = True
        mat.diffuse_color = (*self.tint, 1)
        tree = mat.node_tree
        tree.nodes.clear()
        out = tree.nodes.new("ShaderNodeOutputMaterial")
        shader = tree.nodes.new("ShaderNodeEmission")
        shader.inputs["Color"].default_value = (*self.tint, 1)
        shader.location.x = -250
        tree.links.new(shader.outputs[0], out.inputs["Surface"])
        if hasattr(getattr(mat, "cycles", None), "emission_sampling"):
            mat.cycles.emission_sampling = "NONE"
        model.materials[name] = mat
        obj = model.mesh(self.points, self.faces, name, Matrix.Identity(4), name)
        obj.visible_diffuse = obj.visible_glossy = obj.visible_shadow = False
        obj.visible_transmission = obj.visible_volume_scatter = False
        return obj


def furniture(layer, item, pen):
    x, y, r, w, d = geometry(item)
    c, s = cos(radians(r)), sin(radians(r))
    kind = item["kind"]

    def point(u, v):
        dx, dy = (u - 0.5) * w, (v - 0.5) * d
        return x + c * dx - s * dy, y + s * dx + c * dy

    def path(*coords):
        layer.path([point(*p) for p in coords], pen)

    def box(u, v, p, q):
        path((u, v), (p, v), (p, q), (u, q), (u, v))

    def oval(cx, cy, a, b):
        path(*[(cx + a * cos(i * pi / 12), cy + b * sin(i * pi / 12)) for i in range(25)])

    if kind == "plant":
        oval(0.5, 0.5, 0.2, 0.2)
        path(
            *[
                (
                    0.5 + (0.48 if i % 2 else 0.29) * cos(i * pi / 10),
                    0.5 + (0.48 if i % 2 else 0.29) * sin(i * pi / 10),
                )
                for i in range(21)
            ]
        )
        return
    if kind in ("chair", "coffee"):
        if kind == "coffee":
            oval(0.5, 0.5, 0.48, 0.48)
        else:
            path(
                (0.04, 0.82),
                (0.04, 0.2),
                (0.18, 0.03),
                (0.82, 0.03),
                (0.96, 0.2),
                (0.96, 0.82),
                (0.85, 0.97),
                (0.15, 0.97),
                (0.04, 0.82),
            )
            path((0.04, 0.31), (0.24, 0.22), (0.76, 0.22), (0.96, 0.31))
        return
    box(0.01, 0.01, 0.99, 0.99)
    if kind in ("bed", "single"):
        box(0.08, 0.06, 0.46 if kind == "bed" else 0.92, 0.25)
        if kind == "bed":
            box(0.54, 0.06, 0.92, 0.25)
        path((0.01, 0.35), (0.99, 0.35), (0.71, 0.55), (0.01, 0.55))
    elif kind == "sofa":
        box(0.10, 0.24, 0.90, 0.96)
        n = max(1, round(w / 0.8))
        for i in range(1, n):
            u = 0.1 + 0.8 * i / n
            path((u, 0.24), (u, 0.96))
    elif kind == "stairs":
        n = max(3, round(d / 0.28))
        for i in range(1, n):
            path((0.01, i / n), (0.99, i / n))
        path((0.5, 0.86), (0.5, 0.14))
        path((0.4, 0.23), (0.5, 0.14), (0.6, 0.23))
    elif kind in ("sink", "toilet", "tub"):
        oval(0.5, 0.5, 0.36, 0.34)
    elif kind in ("cabinet", "shower"):
        path((0.01, 0.01), (0.99, 0.99))
        path((0.01, 0.99), (0.99, 0.01))


def architecture(level, fill, ink, pen, centre, entry):
    if not level["walls"]:
        for room in level["rooms"]:
            x, y, w, d = room["rect"]
            ink.path([(x, y), (x + w, y), (x + w, y + d), (x, y + d), (x, y)], pen)
        return
    for i, (x, y, u, v, t) in enumerate(level["walls"]):
        length = hypot(u - x, v - y)
        if length < 1e-6:
            continue
        dx, dy = (u - x) / length, (v - y) / length

        def at(p, h=0):
            return x + dx * p - dy * h, y + dy * p + dx * h

        def segment(a, b):
            if b <= a:
                return
            fill.line(at(a), at(b), t)
            ink.path(
                [at(a, -t / 2), at(b, -t / 2), at(b, t / 2), at(a, t / 2), at(a, -t / 2)],
                1.34 * pen,
            )

        last = -t / 2
        openings = (o for o in level.get("openings", []) if o["wall"] == i)
        for opening in sorted(openings, key=lambda o: o["offset"]):
            mid, w = opening["offset"], opening["width"]
            left, right = mid - w / 2, mid + w / 2
            segment(last, left)
            last = right
            if opening["kind"] == "window":
                for h in (-t * 0.21, t * 0.21):
                    ink.line(at(left, h), at(right, h), pen)
                n = max(1, round(w / 1.15))
                for j in range(1, n):
                    p = left + w * j / n
                    ink.line(at(p, -t * 0.33), at(p, t * 0.33), pen)
            elif opening["kind"] == "door":
                # Swing direction is illustrative. Turn inward on exterior walls.
                cx, cy = centre
                side = 1 if dx * (cy - y) - dy * (cx - x) >= 0 else -1
                for sign in (1, -1):
                    px, py = at(mid, sign * w * 0.5)
                    if any(
                        a < px < a + b and z < py < z + d
                        for room in level["rooms"]
                        if room["kind"] != "terrace"
                        for a, z, b, d in [room["rect"]]
                    ):
                        side = sign
                        break
                hinge, reach = left, w
                if opening is entry:
                    # Match the animated leaf, hinged at larger X and opening into -Y.
                    side = -1 if dx > 0 else 1
                    if dx > 0:
                        hinge, reach = right, -w
                ink.line(at(hinge), at(hinge, side * w), pen * 1.8)
                ink.path(
                    [
                        at(hinge + reach * cos(j * pi / 40), side * w * sin(j * pi / 40))
                        for j in range(21)
                    ],
                    pen * 0.76,
                )
        segment(last, length + t / 2)


# Single-stroke numerals in a 6 by 10 cell, independent of installed fonts.
DIGITS = {
    "0": "105061695A1A090110",
    "1": "02303A",
    "2": "020110506163080A6A",
    "3": "0050616455255566695A1A09",
    "4": "5A500767",
    "5": "6000055566695A1A09",
    "6": "605004091A5A6966551506",
    "7": "00602A",
    "8": "15556461501001041506091A5A696655",
    "9": "6455150401105061695A0A",
    ".": "393A",
}


def dimensions(layer, cuts, edge, vertical, pen):
    def p(u, v):
        return (edge - v, u) if vertical else (u, edge - v)

    cuts = sorted(set(cuts))
    marks = [cuts[0]]
    if not vertical:
        for u in cuts[1:-1]:
            if u - marks[-1] > 0.99 and cuts[-1] - u > 0.99:
                marks.append(u)
    marks.append(cuts[-1])
    layer.line(p(marks[0] - 0.14, 0.58), p(marks[-1] + 0.14, 0.58), pen * 0.75)
    for u in marks:
        layer.line(p(u, 0.17), p(u, 0.83), pen * 0.66)
        layer.line(p(u - 0.075, 0.5), p(u + 0.075, 0.66), pen * 1.32)
    for a, b in zip(marks, marks[1:]):
        label = f"{b - a:.2f}"
        scale = min(0.021, (b - a) / (10 * len(label)))
        if scale < 0.005:
            continue
        for i, char in enumerate(label):
            encoded = DIGITS[char]
            origin = 9 * i - (9 * len(label) - 3) / 2
            path = []
            for k in range(0, len(encoded), 2):
                along = scale * (origin + int(encoded[k]))
                above = 0.73 + scale * (10 - int(encoded[k + 1], 16))
                path.append(p((a + b) / 2 + (-along if vertical else along), above))
            layer.path(path, min(pen, 1.21 * scale))


def build(model, level, entry):
    """Emit the sheet and ink meshes in order, with no animation or camera changes."""
    points = [(x, y) for a, b, c, d, _ in level["walls"] for x, y in ((a, b), (c, d))]
    for room in level["rooms"]:
        x, y, w, d = room["rect"]
        points.extend([(x, y), (x + w, y + d)])
    xs, ys = zip(*points)
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    pen = max(0.012, min(0.035, span * 0.0016))
    radius = max(50, span * 3)
    sheet = Layer("Paper", 0.018, (2.45, 2.34, 2.13))
    sheet.line((cx - radius, cy), (cx + radius, cy), 2 * radius)
    items = Layer("Furniture", 0.019, (0.092, 0.112, 0.119))
    fill = Layer("Section", 0.020, (0.11, 0.128, 0.134))
    ink = Layer("Walls", 0.021, (0.011, 0.018, 0.024))
    marks = Layer("Dimensions", 0.022, (0.042, 0.059, 0.067))
    for item in level.get("items", []):
        furniture(items, item, 1.45 * pen)
    architecture(level, fill, ink, pen, (cx, cy), entry)
    for vertical, cuts, edges in ((False, xs, ys), (True, ys, xs)):
        if max(cuts) - min(cuts) > 0.5:
            dimensions(marks, cuts, min(edges), vertical, pen)
    old_group, old_datum = model.group, model.datum
    try:
        model.collection("07 | Blueprint")
        model.datum = Matrix.Identity(4)
        return [layer.emit(model) for layer in (sheet, items, fill, ink, marks) if layer.faces]
    finally:
        model.group, model.datum = old_group, old_datum
