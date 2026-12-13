"""Stairwell geometry, landings and contiguous floor openings."""

import math

from mathutils import Matrix


def subtract(rect, holes):
    """Split a rectangle around a set of axis-aligned voids."""
    pieces = [rect]
    for u, v, a, b in holes:
        next_pieces = []
        for x, y, w, d in pieces:
            p, q = max(x, u), max(y, v)
            r, s = min(x + w, u + a), min(y + d, v + b)
            if p >= r or q >= s:
                next_pieces.append((x, y, w, d))
                continue
            next_pieces.extend(
                t
                for t in [
                    (x, y, p - x, d),
                    (r, y, x + w - r, d),
                    (p, y, r - p, q - y),
                    (p, s, r - p, y + d - s),
                ]
                if min(t[2:]) > 0.001
            )
        pieces = next_pieces
    return pieces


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


def flight(model, width, length, rise, rail):
    b = model.box
    n = max(2, math.ceil(rise / 0.18))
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
        if rail:
            b(rail * (width / 2 - 0.043), y, z, 0.02, 0.02, 0.783, "black")
    if rail:
        b(
            rail * (width / 2 - 0.043),
            length / 2,
            rise / 2 + 0.77 + dh / 2,
            0.055,
            math.hypot(length, rise),
            0.052,
            "walnut",
            0.012,
            (math.atan2(rise, length), 0, 0),
        )


def build(model, level, frame, below=None):
    stairs = [it for it in level.get("items", []) if it["kind"] == "stairs"]
    holes = []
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
            full_width, mid = w, 0
            flight(model, w, d, rise, 1)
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
    model.datum = Matrix.Identity(4)
    return holes
