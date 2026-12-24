"""Light of the film: sun, sky, room lamps and exposure, all in one place.

Pure standard library; ``blend_film`` sets it up in Blender.
"""

import math

# Bearings are plan bearings: 0 up the sheet (-y, the back), 90 right, 180 the
# front (+y). The canonical plan always has its entrance on the front.

# Sun over the front lawn: bearing, elevation, strength, colour, sky strength, exposure.
OUTSIDE = dict(bearing=225, elevation=19, power=8.0, color=(1.0, 0.70, 0.42), sky=0.9, exposure=0.95)
INSIDE = dict(elevation=28, power=9.0, color=(1.0, 0.86, 0.68), sky=1.3, exposure=1.35)
SKY_BEARING = 232
# Built-in room lamps against their usual strength: the sun does the work.
LAMPS = 0.6
# The bright end of a room (this quantile of its pixels) is brought to this level.
METER = dict(quantile=0.85, target=0.80, gain=4.0, step=1.5, low=-1.5, high=2.5)


def box(level):
    """(left, back, right, front) of the walls' centre lines."""
    walls = level["walls"]
    xs = [v for w in walls for v in (w[0], w[2])]
    ys = [v for w in walls for v in (w[1], w[3])]
    return min(xs), min(ys), max(xs), max(ys)


def outer_windows(level, rects):
    """(width, bearing) of the outside windows of a room given by its rectangles."""
    left, back, right, front = box(level)
    interior = [r["rect"] for r in level["rooms"] if r["kind"] not in ("terrace", "balcony")]

    def indoors(x, y):
        return any(a <= x <= a + w and b <= y <= b + d for a, b, w, d in interior)

    out = []
    for o in level["openings"]:
        if o["kind"] != "window":
            continue
        x, y, u, v, thickness = level["walls"][o["wall"]]
        length = math.hypot(u - x, v - y)
        if length < 1e-6:
            continue
        px, py = x + (u - x) * o["offset"] / length, y + (v - y) * o["offset"] / length
        nx, ny = (v - y) / length, -(u - x) / length
        reach = thickness / 2 + 0.25
        for sign in (1, -1):
            inside = (px - nx * sign * reach, py - ny * sign * reach)
            outside = (px + nx * sign * reach, py + ny * sign * reach)
            if indoors(*outside) or not indoors(*inside):
                continue
            if any(a - 0.1 <= inside[0] <= a + w + 0.1 and b - 0.1 <= inside[1] <= b + d + 0.1
                   for a, b, w, d in rects):
                out.append((o["width"], math.degrees(math.atan2(nx * sign, -ny * sign)) % 360))
    return out


def room_sun(level, room, yaw):
    """Bearing the sun shines from in a room setup, or None when it has no outside window.

    The sun comes through a wide window that the camera sees at an angle, and slants to
    the side away from the lens so its patches lie across the floor in view. ``yaw`` is
    the heading of the camera (0 towards the back, 90 to the right).
    """
    name, kind = level["rooms"][room]["name"], level["rooms"][room]["kind"]
    rects = [r["rect"] for r in level["rooms"] if r["name"] == name and r["kind"] == kind]
    best = None
    for width, bearing in outer_windows(level, rects):
        facing = math.cos(math.radians(bearing - yaw))
        score = width * (1.2 - abs(facing - 0.25))
        if best is None or score > best[0]:
            slant = -28 if math.cos(math.radians(bearing + 28 - yaw)) > facing else 28
            best = (score, (bearing + slant) % 360)
    return None if best is None else best[1]


def meter(values, exposure):
    """Next exposure (stops) of a room from the brightness of a small test picture."""
    ordered = sorted(values)
    level = ordered[min(len(ordered) - 1, int(len(ordered) * METER["quantile"]))]
    step = max(-METER["step"], min(METER["step"], (METER["target"] - level) * METER["gain"]))
    return max(METER["low"], min(METER["high"], exposure + step)), level
