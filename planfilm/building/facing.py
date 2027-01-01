"""Facing courses and the short ledges where two wall finishes meet, in scene metres."""

import math

from . import facades, footprint, heads, laying


def interior(spec, level):
    """Stepped room cells can cross the face of a chamfered corner."""
    if (spec.get("head") in ("arched", "segment") or "upper_finish" in spec) and footprint.applies(level):
        outer, holes = facades.outline(level)
        if outer:
            return lambda x, y: footprint.inside([outer, *holes], x, y)
    cells = [r["rect"] for r in facades.covered(level)]
    return lambda x, y: any(u - 0.01 <= x <= u + w + 0.01 and v - 0.01 <= y <= v + d + 0.01
                            for u, v, w, d in cells)


def outward(inside, x1, y1, ux, uy, length, t):
    """Plan normal at the first section with rooms on only one side."""
    for k in range(5):
        s = length * (k + 0.5) / 5
        cx, cy = x1 + ux * s, y1 + uy * s
        for nx, ny in ((-uy, ux), (uy, -ux)):
            if not inside(cx + nx * (t / 2 + 0.25), cy + ny * (t / 2 + 0.25)) and inside(
                cx - nx * (t / 2 + 0.25), cy - ny * (t / 2 + 0.25)
            ):
                return nx, ny
    return None


def band(face, a, b, z, left=0, right=0):
    """Project far enough to cap even the deep corner blocks."""
    vertices, faces = heads.prism(heads.rectangle(a, b, z - 0.065, z + 0.015), -0.055, 0.01)
    vertices = [(x + y * (left if x == a else -right), y, h) for x, y, h in vertices]
    return [(face.x + face.dx * x - face.dy * y, face.y + face.dy * x + face.dx * y, h)
            for x, y, h in vertices], faces


def _mitre(before, after):
    """Tangent of the half turn, also for angled corners."""
    if not before or not after:
        return 0
    cross = before.dx * after.dy - before.dy * after.dx
    dot = before.dx * after.dx + before.dy * after.dy
    return cross / max(0.1, 1 + dot)


def bands(spec, level, above):
    """Only where the next storey continues this wall, never across a setback."""
    if above is None or spec.get("upper", spec["wall"]) == spec["wall"]:
        return []
    lower, upper = [facades.outline(floor) for floor in (level, above)]
    if not lower[0] or not upper[0]:
        return []
    runs = []
    following = laying.faces(*upper)
    for wall in laying.faces(*lower):
        for side in following:
            if wall.dx * side.dx + wall.dy * side.dy < 0.99999:
                continue
            dx, dy = side.x - wall.x, side.y - wall.y
            if abs(dx * wall.dy - dy * wall.dx) > 0.045:
                continue
            start = dx * wall.dx + dy * wall.dy
            a, b = max(0, start), min(wall.length, start + side.length)
            if b - a > 0.01:
                runs.append((wall, a, b))

    def key(face, u):
        return tuple(round(x, 5) for x in face.at(u))

    starts = {key(w, a): w for w, a, b in runs}
    ends = {key(w, b): w for w, a, b in runs}
    return [band(w, a, b, level["height"], _mitre(ends.get(key(w, a)), w), _mitre(w, starts.get(key(w, b))))
            for w, a, b in runs]


def gables(roof, slab):
    """Vertical faces in scene axes, trimmed above the exposed edge of the roof slab."""
    for indices, tag in zip(roof.faces, roof.tags):
        if tag != "gable_end":
            continue
        points = [roof.vertices[i] for i in indices]
        low = min(p[2] for p in points)
        a, b = next((p, q) for p, q in zip(points, points[1:] + points[:1]) if p[2] == q[2] == low)
        length = math.dist(a, b)
        face = laying.Face(*a[:2], (b[0] - a[0]) / length, (b[1] - a[1]) / length, length)
        section = [((x - a[0]) * face.dx + (y - a[1]) * face.dy, z) for x, y, z in points]
        shape = laying._cut(section, 1, low + slab, 1)
        if len(shape) >= 3:
            yield face, shape


def gable_meshes(roof, spec, slab):
    """Meshes of the upper finish, with a band only above a different finish."""
    finish = spec["upper_finish"]
    for face, shape in gables(roof, slab):
        def place(x, y, z, face=face):
            return face.x + face.dx * x - face.dy * y, face.y + face.dy * x + face.dx * y, z

        yield finish["wall"], [place(x, 0, z) for x, z in shape], [tuple(range(len(shape)))]
        low, high = min(z for x, z in shape), max(z for x, z in shape)
        if spec["wall"] != finish["wall"]:
            ends = [x for x, z in shape if abs(z - low) < 1e-6]
            yield spec["surround"], *band(face, min(ends), max(ends), low)
        if finish["wall_pieces"] == "stones":
            levels = laying.rows([face], low, high, laying.STONE_ROW)
            stone = finish["wall"].replace("fx_stone", "fx_laid_stone")
            for piece in courses(shape, levels, 0.38):
                vertices, faces = heads.prism(piece, -0.03, 0.002)
                yield stone, [place(*v) for v in vertices], faces


def courses(shape, levels, width, start=0, joint=laying.STONE_JOINT):
    """Keep the bond of the surrounding masonry up to the cut edge."""
    lo, hi = min(x for x, z in shape), max(x for x, z in shape)
    for k, (bottom, top) in enumerate(zip(levels, levels[1:])):
        if top <= min(z for x, z in shape) or bottom >= max(z for x, z in shape):
            continue
        x = start - (width / 2 if k % 2 else 0)
        x += math.floor((lo - x) / width) * width
        while x < hi:
            piece = heads.clip(shape, x + joint, x + width - joint, bottom + joint, top - joint)
            if piece:
                yield piece
            x += width


def cut_stones(walls, bottom, top, arches):
    """The same bed joints as laying.stones. Continue through its 6 cm reveal allowance."""
    levels = laying.rows(walls, bottom, top, laying.STONE_ROW)
    for k, wall in enumerate(walls):
        for opening, head in arches:
            seen = laying._seen(wall, opening)
            if not seen:
                continue
            a, b, sill, lintel = seen
            # laying.stones leaves out the whole course that the lintel cuts: fill it to its top.
            # A course that starts less than 3 cm below the lintel is laid there.
            joint = next((z for z in levels if z >= lintel - 0.03), lintel)
            head_joint = max(joint, lintel)
            for side, corner in zip((-1, 1), head.corners()):
                shape = [(x + (a + b) / 2, z + sill) for x, z in corner]
                crown = (shape[-2] if side < 0 else shape[0])[0]
                edge = a if side < 0 else b
                far = edge + side * (0.06 - laying.STONE_JOINT)
                # The crown belongs to both halves, so each ends on its own side of it.
                if side < 0:
                    shape = [(far, sill + head.spring), *shape[:-1], (crown, head_joint), (far, head_joint)]
                else:
                    shape = [*shape[:-1], (far, sill + head.spring), (far, head_joint), (crown, head_joint)]
                for piece in courses(shape, [z for z in levels if z <= joint], 0.38):
                    yield k, piece
