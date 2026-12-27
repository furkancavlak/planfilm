"""Stairwell geometry, landings and contiguous floor openings."""

import math

from mathutils import Matrix


def geometry(item):
    x, y, w, d = item["rect"]
    r = item.get("rotation", 0)
    return (x + w / 2, y + d / 2, r, d, w) if r % 180 else (x + w / 2, y + d / 2, r, w, d)


def paired(a, b):
    x, y, r, w, d = geometry(a)
    u, v, s, p, q = geometry(b)
    side, along = (abs(x - u), abs(y - v)) if r % 180 == 0 else (abs(y - v), abs(x - u))
    return (
        (r - s) % 360 == 180 and abs(d - q) < 0.3 and along < 0.2 and abs(side - (w + p) / 2) < 0.33
    )


def accessible(level, item):
    x, y, r, _w, d = geometry(item)
    x -= math.sin(math.radians(r)) * (d / 2 + 0.32)
    y += math.cos(math.radians(r)) * (d / 2 + 0.32)
    return any(
        room["kind"] not in ("terrace", "stairs") and u <= x <= u + p and v <= y <= v + q
        for room in level["rooms"]
        for u, v, p, q in [room["rect"]]
    )


def _walled(level, a, b, reach=0.3):
    """Where walls stand along the line from ``a`` to ``b``: stretches of its length."""
    i = 0 if abs(a[1] - b[1]) < 1e-6 else 1
    start, end = sorted((a[i], b[i]))
    found = []
    for wall in level["walls"]:
        p, q, thick = wall[:2], wall[2:4], wall[4]
        if abs(p[1 - i] - q[1 - i]) > 1e-6 or abs(p[1 - i] - a[1 - i]) > thick / 2 + reach:
            continue
        low, high = max(start, min(p[i], q[i])), min(end, max(p[i], q[i]))
        if high > low:
            found.append((low, high, p[1 - i], thick))
    return sorted(found)


def _open(level, a, b, gaps=(), reach=0.3):
    """The stretches of a line with no wall along it, without the ``gaps``."""
    i = 0 if abs(a[1] - b[1]) < 1e-6 else 1
    at, end = sorted((a[i], b[i]))
    free = []
    walls = [wall[:2] for wall in _walled(level, a, b, reach)]
    for low, high in sorted([*walls, *gaps, (end, end)]):
        if low - at > 0.12:
            free.append((at, low))
        at = max(at, high)
    return i, free


def _open_sides(level, item):
    """The sides of a single flight, -1 left and 1 right of the climb, that need a rail."""
    x, y, r, w, d = geometry(item)
    c, s = round(math.cos(math.radians(r))), round(math.sin(math.radians(r)))
    sides = []
    for side in (-1, 1):
        u, v = x + side * c * w / 2, y + side * s * w / 2
        ends = [(u - k * s * d / 2, v + k * c * d / 2) for k in (-1, 1)]
        if sum(b - a for a, b in _open(level, *ends)[1]) > 0.25 * d:
            sides.append(side)
    return sides or [1]


def _sides(rect):
    x, y, w, d = rect
    return (
        ((x, y), (x + w, y), -1), ((x, y + d), (x + w, y + d), 1),
        ((x, y), (x, y + d), -1), ((x + w, y), (x + w, y + d), 1),
    )


def _touched(a, b, outward, rects):
    """The stretches of a side that have one of ``rects`` right behind them."""
    i = 0 if abs(a[1] - b[1]) < 1e-6 else 1
    line = a[1 - i] + outward * 0.02
    return [
        (rect[i], rect[i] + rect[i + 2]) for rect in rects
        if rect[1 - i] <= line <= rect[1 - i] + rect[3 - i]
        and min(b[i], rect[i] + rect[i + 2]) - max(a[i], rect[i]) > 1e-6
    ]


def corner(item, items):
    """The landing behind a flight that another one goes on from round a corner, or None."""
    climb = item.get("climb")
    x, y, w, d = item["rect"]
    r = item.get("rotation", 0)
    for other in items:
        after = other.get("climb")
        if not climb or not after or abs(after[0] - climb[1]) > 1e-4 or other is item:
            continue
        u, v, p, q = other["rect"]
        found = {
            0: (x, y - q, w, q), 180: (x, y + d, w, q), 90: (x + w, y, p, d), 270: (x - p, y, p, d),
        }[r]
        if any(_touched(a, b, out, [other["rect"]]) for a, b, out in _sides(found)):
            return found
    return None


def openings(level):
    """The stairs rooms above narrow flights: the holes in the floor of this storey."""
    stairs = [it for it in level.get("items", []) if it["kind"] == "stairs"]
    single = [it["rect"] for it in stairs if not any(paired(it, other) for other in stairs)]
    return [
        r["rect"] for r in level["rooms"] if r["kind"] == "stairs"
        and any(
            min(x + w, u + p) - max(x, u) > 0.01 and min(y + d, v + q) - max(y, v) > 0.01
            for u, v, p, q in [r["rect"]] for x, y, w, d in single
        )
    ]


def guard(model, level):
    """Railing and finished edge round the opening of a narrow stair, but for its head."""
    holes = openings(level)
    if not holes:
        return
    model.datum = Matrix.Identity(4)
    model.collection("00 | Stairs")
    heads = []
    for item in level["items"]:
        if item["kind"] == "stairs" and item.get("climb", (0, 1))[1] > 0.999:
            x, y, r, w, d = geometry(item)
            c, s = round(math.cos(math.radians(r))), round(math.sin(math.radians(r)))
            heads.append(((x + s * d / 2, y - c * d / 2), 0 if s == 0 else 1, w))
    for hole in holes:
        for a, b, outward in _sides(hole):
            i = 0 if a[1] == b[1] else 1
            line = a[1 - i]
            joined = _touched(a, b, outward, [other for other in holes if other is not hole])
            gaps = joined + [
                (at[i] - w / 2 - 0.12, at[i] + w / 2 + 0.12)
                for at, axis, w in heads if axis == i and abs(line - at[1 - i]) < 0.35
            ]
            # Plaster over the edge of the floor, on the side of the opening.
            edges = [] if joined else [
                (low, high, at - outward * thick / 2)
                for low, high, at, thick in _walled(level, a, b)
            ]
            for low, high in _open(level, a, b, gaps)[1]:
                _railing(model, i, low, high, line)
                edges.append((low, high, line))
            for low, high, at in edges:
                along, across = (low + high) / 2, at - outward * 0.007
                spot = (along, -across) if i == 0 else (across, -along)
                size = (high - low, 0.012) if i == 0 else (0.012, high - low)
                model.box(*spot, -0.215, *size, 0.214, "trim")


def _shaft(model, rects, depth):
    """Closed sides and a floor below openings, where the storey below is not built."""
    model.datum = Matrix.Identity(4)
    for rect in rects:
        x, y, w, d = rect
        model.box(x + w / 2, -y - d / 2, -depth - 0.2, w, d, 0.2, "walnut")
        for a, b, outward in _sides(rect):
            i = 0 if a[1] == b[1] else 1
            at, end = a[i], b[i]
            covered = _touched(a, b, outward, [other for other in rects if other is not rect])
            for low, high in sorted([*covered, (end, end)]):
                if low - at > 0.01:
                    along, across = (at + min(low, end)) / 2, a[1 - i] + outward * 0.021
                    spot = (along, -across) if i == 0 else (across, -along)
                    long = min(low, end) - at
                    size = (long, 0.042) if i == 0 else (0.042, long)
                    model.box(*spot, -depth, *size, depth - 0.01, "wall")
                at = max(at, high)


def _railing(model, i, low, high, across, base=0):
    def box(along, z, length, height, thick, material, bevel=0):
        at = (along, -across) if i == 0 else (across, -along)
        size = (length, thick) if i == 0 else (thick, length)
        model.box(*at, base + z, *size, height, material, bevel)

    for along in (low + 0.03, high - 0.03):
        box(along, 0, 0.05, 0.95, 0.05, "walnut", 0.004)
    box((low + high) / 2, 0.92, high - low, 0.045, 0.06, "walnut", 0.01)
    box((low + high) / 2, 0.07, high - low, 0.03, 0.03, "walnut", 0.004)
    count = max(1, round((high - low) / 0.11))
    for k in range(1, count):
        box(low + (high - low) * k / count, 0.09, 0.02, 0.84, 0.02, "black")


def flight(model, width, length, rise, rail, riser=0.18):
    b = model.box
    n = max(2, math.ceil(rise / riser))
    rails = rail if isinstance(rail, list) else [rail] if rail else []
    step = length / n
    dh = rise / n
    for i in range(n):
        y = step * (i + 0.5)
        z = dh * (i + 1)
        b(0, y, z - dh - 0.14, width, step, dh + 0.108, "trim")
        b(0, y - 0.012, z - 0.032, width, step + 0.024, 0.032, "oak", 0.005)
        b(
            0,
            y - step / 2 - 0.011,
            z - 0.007,
            width - 0.012,
            0.029,
            0.008,
            "walnut",
            0.001,
        )
        for side in rails:
            b(side * (width / 2 - 0.043), y, z, 0.02, 0.02, 0.783, "black")
    for side in rails:
        b(
            side * (width / 2 - 0.043),
            length / 2,
            rise / 2 + 0.77 + dh / 2,
            0.055,
            math.hypot(length, rise),
            0.052,
            "walnut",
            0.012,
            (math.atan2(rise, length), 0, 0),
        )


def _landing(model, level, rect, height, flights, railed):
    """The floor between two flights round a corner, with a rail where no wall stands."""
    x, y, w, d = rect
    model.datum = Matrix.Identity(4)
    model.box(x + w / 2, -y - d / 2, height - 0.18, w, d, 0.149, "trim")
    model.box(x + w / 2, -y - d / 2, height - 0.031, w, d, 0.031, "oak")
    for a, b, outward in _sides(rect) if railed else ():
        i, free = _open(level, a, b, _touched(a, b, outward, flights))
        for low, high in free:
            _railing(model, i, low, high, a[1 - i] - outward * 0.043, height)


def build(model, level, frame, below=None):
    stairs = [it for it in level.get("items", []) if it["kind"] == "stairs"]
    holes = []
    narrow = [it for it in stairs if not any(paired(it, other) for other in stairs)]
    model.collection("00 | Stairs")
    while stairs:
        first = stairs.pop(0)
        other = next((it for it in stairs if paired(first, it)), None)
        if other:
            stairs.remove(other)
            if not accessible(level, first) and accessible(level, other):
                first, other = other, first
        x, y, r, w, d = geometry(first)
        rise = (below or level)["height"]
        z = -rise if below else 0
        origin = frame(x, -y, z, -math.radians(r)) @ frame(0, -d / 2)
        model.datum = origin
        if other:
            u, v, _, p, _ = geometry(other)
            delta = (origin.inverted() @ frame(u, -v)).translation.x
            side = 1 if delta > 0 else -1
            landing = min(0.96, d * 0.32)
            run = d - landing
            flight(model, w, run, rise / 2, side)
            full_width = abs(delta) + (p + w) / 2
            mid = (delta + side * (p - w) / 2) / 2
            model.box(
                mid,
                d - landing / 2,
                rise / 2 - 0.18,
                full_width,
                landing,
                0.149,
                "trim",
            )
            model.box(
                mid,
                d - landing / 2,
                rise / 2 - 0.031,
                full_width,
                landing,
                0.031,
                "oak",
            )
            model.datum = origin @ frame(delta, run, rise / 2, math.pi)
            flight(model, p, run, rise / 2, side)
        else:
            start, end = first.get("climb", (0, 1))
            model.datum = origin @ frame(0, 0, start * rise)
            sides = [1] if below else _open_sides(level, first)
            flight(model, w, d, (end - start) * rise, sides, 0.195)
            landing = corner(first, narrow)
            if landing:
                rects = [it["rect"] for it in narrow]
                _landing(model, level, landing, z + end * rise, rects, not below)
            continue
        if below:
            model.datum = origin
            # The unseen level is represented by the closed stairwell.
            model.box(mid, d / 2, -0.2, full_width, d, 0.2, "walnut")
            for sign in (-1, 1):
                model.box(
                    mid + sign * (full_width / 2 + 0.021),
                    d / 2,
                    0,
                    0.042,
                    d,
                    rise,
                    "wall",
                )
            model.box(mid, d + 0.021, 0, full_width, 0.042, rise, "wall")
            model.box(mid, -0.021, 0, full_width, 0.042, rise, "wall")
            x, y, _ = (origin @ frame(mid, d / 2)).translation
            a, b = (d, full_width) if r % 180 else (full_width, d)
            holes.append((x - a / 2, -y - b / 2, a, b))
    if below and narrow:
        voids = openings(level)
        landings = [corner(it, narrow) for it in narrow]
        rects = [*voids, *(it["rect"] for it in narrow), *(rect for rect in landings if rect)]
        _shaft(model, [tuple(rect) for rect in rects], below["height"])
        holes += voids
    model.datum = Matrix.Identity(4)
    return holes
