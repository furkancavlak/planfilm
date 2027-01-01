"""Mountains and the sea far beyond the plot.

Pure data, no Blender. ``site.around.view`` is a list of ``{"kind": "mountain", "from": 300,
"to": 40, "distance": 900, "height": 250}`` and ``{"kind": "sea", "from": 120, "to": 220,
"distance": 300, "drop": 40}``. The angles are degrees clockwise from the top of the drawing,
from the first to the second; distances are metres from the house. The shape of a mountain is
made up; its direction, width, distance and height are what the plan says.
"""

import math
import random

from . import plot, site_layout

VIEWS = 8
KEYS = {"mountain": {"kind", "from", "to", "distance", "height"}, "sea": {"kind", "from", "to", "distance", "drop"}}
NEAREST = {"mountain": 250.0, "sea": 120.0}
FARTHEST = 5000.0
TALLEST, DEEPEST = 2000.0, 400.0
END = 7000.0  # the land is modelled this far
SEABED = 4.0
WILD = (62.0, 620.0)  # metres from the house between which single trees and copses stand
FADE = (34.0, 96.0)  # metres from the house over which the garden's ground turns into open land
SCRUB = (30.0, 520.0)  # metres from the house between which bushes stand
SOFT = 24.0  # degrees over which a mountain or a coast begins beside its angles


def views(plan):
    site = plan.get("site") if isinstance(plan, dict) else None
    return ((site.get("around") if isinstance(site, dict) else None) or {}).get("view") or []


def check(plan):
    own = plan["site"]["around"]["view"]
    if not isinstance(own, list) or len(own) > VIEWS:
        raise ValueError(f"Uzaktaki manzara en çok {VIEWS} dağ ve denizden oluşan bir liste olmalı.")
    for number, view in enumerate(own, 1):
        name = f"{number}. manzaranın "
        kind = view.get("kind") if isinstance(view, dict) else None
        if kind not in KEYS or set(view) != KEYS[kind]:
            raise ValueError(name + "bilgileri eksik ya da fazla: dağda (mountain) from, to, distance, height; denizde (sea) from, to, distance, drop.")
        if not all(plot._number(view[k]) for k in KEYS[kind] - {"kind"}):
            raise ValueError(name + "değerleri sayı olmalı.")
        if not all(0 <= view[k] <= 360 for k in ("from", "to")) or not 5 <= width(view) <= 360:
            raise ValueError(name + "yönü 0–360 derece ve en az 5 derece geniş olmalı.")
        if not NEAREST[kind] <= view["distance"] <= FARTHEST:
            raise ValueError(name + f"uzaklığı {NEAREST[kind]:.0f}–{FARTHEST:.0f} m olmalı.")
        if kind == "mountain" and not 10 <= view["height"] <= min(TALLEST, view["distance"]):
            raise ValueError(name + f"yüksekliği 10–{TALLEST:.0f} m olmalı ve uzaklığını geçmemeli.")
        if kind == "sea" and not 2 <= view["drop"] <= min(DEEPEST, view["distance"] / 2):
            raise ValueError(name + f"alçaklığı (drop) 2–{DEEPEST:.0f} m olmalı ve uzaklığının yarısını geçmemeli.")
    if len({view["drop"] for view in own if view["kind"] == "sea"}) > 1:
        raise ValueError("Denizlerin hepsi aynı alçaklıkta (drop) olmalı.")


def width(view):
    """Degrees from the first angle clockwise to the second; the same angle twice is all round."""
    return (view["to"] - view["from"]) % 360 or 360.0


def turned(view, degrees):
    return {**view, "from": (view["from"] + degrees) % 360, "to": (view["to"] + degrees) % 360}


def middle(plan):
    left, rear, right, front = site_layout.bounds(plan["floors"][:1])
    return (left + right) / 2, (rear + front) / 2


def _ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _dot(i, j, seed):
    n = (i * 374761393 + j * 668265263 + seed * 974711) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFF) / 0xFFFF


def noise(x, y, seed=0):
    """Smooth value noise, 0 to 1, a cell a unit wide."""
    i, j = math.floor(x), math.floor(y)
    u, v = _ease(x - i), _ease(y - j)
    a = _dot(i, j, seed) * (1 - u) + _dot(i + 1, j, seed) * u
    b = _dot(i, j + 1, seed) * (1 - u) + _dot(i + 1, j + 1, seed) * u
    return a * (1 - v) + b * v


def ridges(x, y, seed=0, octaves=5):
    """Ridged noise, 0 to 1: sharp crests with valleys between them."""
    out = total = 0.0
    size, weight = 1.0, 1.0
    for k in range(octaves):
        # Every octave is turned a little, so no crest follows the grid.
        c, s = math.cos(0.7 * k + 0.3), math.sin(0.7 * k + 0.3)
        out += weight * (1 - abs(2 * noise((x * c - y * s) * size, (x * s + y * c) * size, seed + k) - 1)) ** 1.6
        total += weight
        size, weight = size * 2.03, weight * 0.42
    return out / total


class Far:
    """Height the far land adds to the ground at a spot, 0 near the house."""

    def __init__(self, plan):
        self.x, self.y = middle(plan)
        self.views, self.ring = views(plan), plot.corners(plan)

    def share(self, view, angle):
        """1 within the angles of a view, fading out beside them."""
        wide = width(view)
        if wide >= 360:
            return 1.0
        off = abs(math.remainder(angle - view["from"] - wide / 2, 360)) - wide / 2
        return 1 - _ease(off / min(SOFT, max(4.0, (360 - wide) / 2)) + 0.25)

    def __call__(self, x, y):
        u, v = x - self.x, y - self.y
        r = math.hypot(u, v)
        beside = 1.0 if r > 300 else _ease(-plot.room(self.ring, x, y) / 25)
        if not beside or not self.views:
            return 0.0  # the plot has the heights the plan gives it
        angle, out = math.degrees(math.atan2(u, -v)), 0.0
        for number, view in enumerate(self.views):
            far = view["distance"]
            if view["kind"] == "sea":
                share = self.share(view, angle)
                if share:
                    # Beside its angles the coast runs away from the house, it does not end.
                    shore = far * (0.93 + 0.14 * noise(u / (far * 0.35), v / (far * 0.35), 41 + number)) * (1 + 9 * (1 - share) ** 2)
                    out -= (view["drop"] + SEABED) * min(1.0, 4 * share) * _ease((r - 0.15 * far) / (0.87 * shore)) ** 1.3
                continue
            start = 0.42 * far
            if r <= start:
                continue
            share = self.share(view, angle)
            if not share:
                continue
            size = far * 0.42
            crest = 0.62 + 0.5 * noise(angle / 17, 0.5, 7 + number)
            up = _ease((r - start) / (far - start)) ** 1.25
            shape = ridges(u / size, v / size, 11 * number)
            fall = 1 - 0.45 * _ease((r - far) / (1.4 * far))
            out += view["height"] * share * up * fall * min(1.0, crest * (0.66 + 0.62 * shape))
        return out * beside


def sea(plan):
    """[(level, from, to, near)] of every water surface: height below the garden, angles, first metre.

    No two of them cover the same spot: two surfaces at one height would flicker.
    """
    own = [v for v in views(plan) if v["kind"] == "sea"]
    if not own:
        return []
    level, near = -own[0]["drop"], 0.3 * min(v["distance"] for v in own)
    spans = []
    for begin, end in sorted(((v["from"] - SOFT) % 360, (v["from"] - SOFT) % 360 + width(v) + 2 * SOFT) for v in own):
        if spans and begin <= spans[-1][1]:
            spans[-1][1] = max(spans[-1][1], end)
        else:
            spans.append([begin, end])
    # The last one may reach round into the first ones.
    while len(spans) > 1 and spans[-1][1] - 360 >= spans[0][0]:
        spans[-1][1] = max(spans[-1][1], spans.pop(0)[1] + 360)
    return [(level, begin, min(end, begin + 360), near) for begin, end in spans]


def trees(plan, ground):
    """(x, y, height, width, yaw, species) of the trees on the open land before the view."""
    own = views(plan)
    if not own:
        return []
    from . import around

    rng, free, ring = random.Random(6007), around.free(plan), plot.corners(plan)
    x, y = middle(plan)
    water, out = _water(plan), []
    for _ in range(1500):
        r, a = rng.uniform(*WILD), rng.uniform(0, math.tau)
        u, v = x + r * math.sin(a), y - r * math.cos(a)
        height, wide = rng.uniform(3.2, 9.5), rng.uniform(1.0, 1.5)
        yaw, species = rng.uniform(-math.pi, math.pi), rng.randrange(3)
        # Copses with open grass between them; a tree on its own here and there.
        if noise(u / 55, v / 55, 71) < 0.56 and rng.random() > 0.12:
            continue
        crown = 0.5 * wide * height
        if -plot.room(ring, u, v) > 40 and free(u, v, 1 + crown, 1 + crown) and ground(u, v) > water:
            out.append((u, v, height, wide * height, yaw, species))
    return out


def _water(plan):
    """Height below which the land is under the sea, seen from the garden."""
    return max((-v["drop"] for v in views(plan) if v["kind"] == "sea"), default=-math.inf) + 1.5


def scrub(plan, ground, kinds):
    """(x, y, turn, scale, pick) of the bushes on the open land, in thickets with gaps between."""
    from . import around

    rng, free, ring = random.Random(6011), around.free(plan), plot.corners(plan)
    (x, y), water, out = middle(plan), _water(plan), []
    for _ in range(14000):
        # As many near the house as far out: what stands near is seen best.
        r, a = SCRUB[0] + (SCRUB[1] - SCRUB[0]) * rng.random() ** 1.6, rng.uniform(0, math.tau)
        u, v = x + r * math.sin(a), y - r * math.cos(a)
        turn, size, pick, lone = rng.uniform(0, math.tau), rng.random(), rng.randrange(kinds), rng.random()
        # High in the middle of a thicket, low at its edge; single ones are small.
        thick = 0.65 * noise(u / 41, v / 41, 73) + 0.35 * noise(u / 13, v / 13, 79) - 0.56
        if thick < 0 and lone > 0.035:
            continue
        scale = 0.06 + 0.1 * size + 0.9 * min(0.16, max(0.0, thick))
        if -plot.room(ring, u, v) > 14 and free(u, v, 2.0, 1.5) and ground(u, v) > water:
            out.append((u, v, turn, scale, pick))
    return out


def rings(start):
    """Radii of the far land's grid: fine near the plot, coarse at the end."""
    out, r = [], start
    while r < END:
        out.append(r)
        r *= 1.045
    return [*out, END]
