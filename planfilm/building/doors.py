"""Door leaves: which way each drawn door opens, and what the leaf is made of.

Every ``door`` opening gets a leaf that stands open at 90 degrees, so the camera walk
is never blocked. The swing side and the hinge side are chosen per door so that the
open leaf clears the walls, the furniture and the camera route (the plan's
``tour.path`` and ``tour.walk`` eyes). A wide exterior door is a glazed leaf, and a door
of a metre or more is a double leaf.

Pure standard library. Blender imports this file by path (see blend_doors.py).
"""

import math

# Wall-local geometry shared with blender_scene.walls: the jamb posts are 44 mm wide
# and sit 22 mm inside the opening edge.
JAMB = 0.044
CLEAR = 0.045  # leaf width = opening width - this much on each side of the clear width
DOUBLE_AT = 1.0
GLAZED_AT = 0.8
LEAF_THICK = 0.04
OPEN = math.radians(90)

# The front door (blend_facade.leaf): its gap to the posts and the head, and the stop behind it.
ENTRY_GAP = 0.008
HEAD_GAP = 0.009
STOP_LAP = 0.012  # how far the stop reaches behind the leaf
STOP_DEEP = 0.022


def entry_stop(width, top, face):
    """The strips the closed front door rests against, as boxes ``(x, y, z, w, d, h)``.

    In the hinge frame: the leaf runs from x 0 to ``-width`` and up to ``top``, and ``face`` is
    the y of its outer side. The door opens inwards (+y), so the strips sit outside it. Without
    them daylight shines through the gap round the leaf.
    """
    side, y = ENTRY_GAP + STOP_LAP, face - 0.002 - STOP_DEEP / 2
    head = top + HEAD_GAP
    return [
        ((ENTRY_GAP - STOP_LAP) / 2, y, 0.009, side, STOP_DEEP, head - 0.009),
        (-width + (STOP_LAP - ENTRY_GAP) / 2, y, 0.009, side, STOP_DEEP, head - 0.009),
        (-width / 2, y, top - STOP_LAP, width - 2 * STOP_LAP, STOP_DEEP, HEAD_GAP + STOP_LAP),
    ]


def _along(wall):
    x1, y1, x2, y2, t = wall
    length = math.hypot(x2 - x1, y2 - y1)
    return (x1, y1), ((x2 - x1) / length, (y2 - y1) / length), length, t


def _frame(wall):
    """Origin, unit direction and unit normal (blender local +y) of a wall in plan metres."""
    origin, u, length, t = _along(wall)
    return origin, u, (u[1], -u[0]), length, t


def _inside(rooms, x, y):
    return any(
        r["kind"] != "terrace" and a <= x <= a + w and b <= y <= b + d
        for r in rooms
        for a, b, w, d in [r["rect"]]
    )


def exterior(level, index, op):
    """True when one side of the door is not an indoor room (outside, or a terrace)."""
    origin, u, n, length, t = _frame(level["walls"][index])
    cx, cy = origin[0] + u[0] * op["offset"], origin[1] + u[1] * op["offset"]
    probe = t / 2 + 0.3
    sides = [
        _inside(level["rooms"], cx + n[0] * probe * s, cy + n[1] * probe * s) for s in (1, -1)
    ]
    return not all(sides)


def _point_segment(p, a, b):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    span = dx * dx + dy * dy
    k = 0.0 if span < 1e-12 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / span))
    return math.hypot(p[0] - (ax + k * dx), p[1] - (ay + k * dy))


def _samples(a, b, step=0.04):
    n = max(1, math.ceil(math.dist(a, b) / step))
    return [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]


def routes(plan):
    """Camera polylines in plan metres at ground level: the tour path and the walk eyes."""
    tour = (plan or {}).get("tour") or {}
    lines = []
    path = [tuple(p[:2]) for p in tour.get("path") or [] if len(p) >= 2]
    if len(path) > 1:
        lines.append(path)
    eyes = [tuple(s["eye"][:2]) for s in tour.get("walk") or [] if s.get("eye")]
    if len(eyes) > 1:
        lines.append(eyes)
    return lines


def _swing_score(level, index, seg, lines, own_thick, inward=0):
    """Higher is better: (wall clearance ok, fewer pieces hit, camera clearance, inward)."""
    pts = _samples(*seg)
    walls_ok = 1
    for j, (x1, y1, x2, y2, t) in enumerate(level["walls"]):
        if j == index:
            continue
        for p in pts[1:]:
            if _point_segment(p, (x1, y1), (x2, y2)) < t / 2 + LEAF_THICK / 2 + 0.01:
                walls_ok = 0
                break
        if not walls_ok:
            break
    hit = 0
    for item in level.get("items", []):
        if item.get("kind") == "rug":
            continue
        a, b, w, d = item["rect"]
        if any(a - 0.03 <= x <= a + w + 0.03 and b - 0.03 <= y <= b + d + 0.03 for x, y in pts):
            hit += 1
    clear = 9.0
    for line in lines:
        for p, q in zip(line, line[1:]):
            for s in _samples(p, q, 0.1):
                clear = min(clear, min(_point_segment(s, *seg), 9.0))
    return (walls_ok, -hit, min(clear, 0.45), inward)


def standing(plan):
    """[[x1, y1, x2, y2], ...] of the open inner door leaves of every floor, as ``hang`` leaves them."""
    entry = ((plan or {}).get("tour") or {}).get("entry")
    out = []
    for f, level in enumerate(plan["floors"]):
        found = []
        for k, op in enumerate(level.get("openings", [])):
            layout = None if f == 0 and k == entry else hang(level, op["wall"], op, plan, ground=f == 0)
            if not layout:
                continue
            (ox, oy), u, n, _, _ = _frame(level["walls"][op["wall"]])
            for leaf in layout["leaves"]:
                x, y = ox + u[0] * leaf["hinge"], oy + u[1] * leaf["hinge"]
                reach = leaf["swing"] * leaf["width"]
                found.append([round(v, 4) for v in (x, y, x + n[0] * reach, y + n[1] * reach)])
        out.append(found)
    return out


def glass(plan):
    """[[opening index, ...], ...] of every floor's outside doors that are built with glass."""
    entry = ((plan or {}).get("tour") or {}).get("entry")
    return [
        [
            k for k, op in enumerate(level.get("openings", []))
            if not (f == 0 and k == entry) and (hang(level, op["wall"], op) or {}).get("glazed")
        ]
        for f, level in enumerate(plan["floors"])
    ]


def hang(level, index, op, plan=None, ground=False):
    """Leaf layout of the door ``op`` on wall ``index`` of ``level``, or None.

    ``ground`` marks the ground floor, where the camera route applies.
    ``{"double", "glazed", "exterior", "leaves": [{"hinge", "width", "free", "swing"}]}``
    in wall-local metres: ``hinge`` and ``free`` are positions along the wall, ``swing``
    is +1 when the open leaf points to the wall's local +y side, else -1.
    """
    if op.get("kind") != "door":
        return None
    w = op["width"]
    height = op.get("height", 2.18)
    if w < 0.32 or height < 1.72:
        return None
    wall = level["walls"][index]
    origin, u, n, length, t = _frame(wall)
    m = op["offset"]
    out = exterior(level, index, op)
    double = w >= DOUBLE_AT
    glazed = out and w >= GLAZED_AT
    inner = w - 2 * JAMB  # clear width between the two jamb posts
    lines = routes(plan) if ground else []
    cx, cy = origin[0] + u[0] * m, origin[1] + u[1] * m
    probe = t / 2 + 0.3
    # 1 for the swing side that is an indoor room: exterior doors prefer to open inwards.
    indoor = {
        s: int(_inside(level["rooms"], cx + n[0] * probe * s, cy + n[1] * probe * s))
        for s in (1, -1)
    }
    options = []
    if double:
        leaf = (inner - 0.01) / 2
        for swing in (1, -1):
            hinges = [(m - inner / 2, 1), (m + inner / 2, -1)]
            segs = [
                (
                    (origin[0] + u[0] * a, origin[1] + u[1] * a),
                    (
                        origin[0] + u[0] * a + n[0] * swing * leaf,
                        origin[1] + u[1] * a + n[1] * swing * leaf,
                    ),
                )
                for a, _ in hinges
            ]
            score = tuple(
                map(min, zip(*[_swing_score(level, index, g, lines, t, indoor[swing]) for g in segs]))
            )
            options.append(
                (score, swing, [(a, side, leaf) for a, side in hinges])
            )
    else:
        leaf = inner - 0.01
        for side in (1, -1):  # side of the hinge: +1 = at the higher offset
            a = m + side * inner / 2
            for swing in (1, -1):
                seg = (
                    (origin[0] + u[0] * a, origin[1] + u[1] * a),
                    (
                        origin[0] + u[0] * a + n[0] * swing * leaf,
                        origin[1] + u[1] * a + n[1] * swing * leaf,
                    ),
                )
                options.append((_swing_score(level, index, seg, lines, t, indoor[swing]), swing, [(a, -side, leaf)]))
    # max() keeps the first best option, so ties fall back to a stable order.
    score, swing, hinges = max(options, key=lambda o: o[0])
    leaves = [
        {"hinge": round(a, 4), "free": round(a + side * leaf, 4), "width": round(leaf, 4), "swing": swing}
        for a, side, leaf in hinges
    ]
    return {
        "double": double,
        "glazed": glazed,
        "exterior": out,
        "height": height,
        "leaves": leaves,
    }
