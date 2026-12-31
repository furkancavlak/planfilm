"""How the pieces of a staged build fly in: where they wait, which goes where, and when.

Plain numbers, no Blender. A brick, a beam or a panel leaves a stand beside the house, rises
in an arc, turns in the air and comes to rest in its place. ``bricks`` cuts the walls of a
storey into whole bricks over their full thickness, bonded at the corners, with a lintel over
every opening; ``landings`` lets the rear of the house grow a few courses ahead of the front,
so the walls climb in steps towards the camera. Scene axes (y up on the plan), metres.
"""

import math
import random
from dataclasses import dataclass

from planfilm.shared.rects import subtract

OUT = 1.25  # m from the house to the middle of a stand
APART = 4.6  # m between two stands on one side of the house
SPARE = 0.62  # half the room a stand needs
LEAD = 7.0  # courses the rear walls are ahead of the front
SLIVER = 0.014  # smaller remainders of a brick are left to the mortar
BEARING = 0.2  # a lintel lies on the wall this far on either side
LINTEL = 0.06  # its least height; it ends with a course
RAIL = 0.94  # height of a parapet, as Model.walls builds it


@dataclass
class Brick:
    x: float
    y: float
    z: float
    angle: float
    width: float
    depth: float
    height: float
    row: int
    lintel: bool = False


# ---------------------------------------------------------------- walls


def _ends(walls, i):
    """What each end of wall ``i`` meets: (thickness of the other wall, "corner" or "side", its number)."""
    x1, y1, x2, y2 = walls[i][:4]
    found = []
    for x, y in ((x1, y1), (x2, y2)):
        met = None
        for j, (p, q, u, v, thick) in enumerate(w[:5] for w in walls):
            if j == i:
                continue
            length = math.hypot(u - p, v - q)
            if length < 1e-6 or abs((x2 - x1) * (v - q) - (y2 - y1) * (u - p)) < 0.02 * length * math.hypot(x2 - x1, y2 - y1):
                # The same line goes on in the next wall.
                if length > 1e-6 and min(math.dist((x, y), (p, q)), math.dist((x, y), (u, v))) < 0.035:
                    met = met or (0.0, "line", j)
                continue
            t = ((x - p) * (u - p) + (y - q) * (v - q)) / length
            across = ((x - p) * (v - q) - (y - q) * (u - p)) / length
            if abs(across) > 0.035 or not -0.035 <= t <= length + 0.035:
                continue
            met = (thick, "corner" if min(t, length - t) < 0.035 else "side", j)
            break
        found.append(met)
    return found


def _reach(met, i, row, thick):
    """How far a course runs beyond the end point of its wall. At a corner the two walls take turns."""
    if met is None:
        return thick / 2
    other, kind, j = met
    if kind == "line":
        return 0.0
    return other / 2 if kind == "corner" and (row % 2 == 0) == (i < j) else -other / 2


def _holes(level, index, full):
    """[(from, to, bottom, top)] of the openings of a wall and [(...)] of the lintels over them."""
    found = []
    for o in level.get("openings", []):
        if o.get("wall") != index:
            continue
        window = o["kind"] == "window"
        sill = o.get("sill", 0.86 if window else 0)
        head = min(full, sill + o.get("height", 1.38 if window else 2.18))
        if sill < full:
            found.append((o["offset"] - o["width"] / 2, o["offset"] + o["width"] / 2, sill, head))
    return sorted(found)


def bricks(level, width, height, base=0.0):
    """Every brick and lintel of a storey, over the full thickness of its walls."""
    walls, out = level.get("walls", []), []
    rails = set(level.get("parapets", []))
    for i, (x1, y1, x2, y2, thick) in enumerate(w[:5] for w in walls):
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 0.05:
            continue
        full = RAIL if i in rails else level["height"]
        dx, dy = (x2 - x1) / length, (y2 - y1) / length
        ends, holes = _ends(walls, i), _holes(level, i, full)
        cuts = [(a, lo, b - a, hi - lo) for a, b, lo, hi in holes]

        def put(u, z, w, h, row, lintel=False, dx=dx, dy=dy, x1=x1, y1=y1, thick=thick):
            out.append(Brick(x1 + dx * u, -(y1 + dy * u), z, math.atan2(-dy, dx), w, thick, h, row, lintel))

        for k, (a, b, lo, hi) in enumerate(holes):
            top = min(full, height * math.ceil((hi + LINTEL) / height - 1e-6))
            left = max(a - BEARING, holes[k - 1][1] if k else -_reach(ends[0], i, 0, thick), 0.0)
            right = min(b + BEARING, holes[k + 1][0] if k + 1 < len(holes) else length)
            if top - hi < 0.03 or right - left < 0.2:
                continue
            cuts.append((left, hi, right - left, top - hi))
            put((left + right) / 2, (hi + top) / 2, right - left, top - hi, math.floor(hi / height + 1e-6), True)
        for row in range(math.floor(base / height), math.ceil(full / height - 1e-6)):
            lo, hi = max(base, row * height), min(full, (row + 1) * height)
            a, b = -_reach(ends[0], i, row, thick), length + _reach(ends[1], i, row, thick)
            shift = width / 2 if row % 2 else 0.0
            for n in range(math.floor((a - shift) / width), math.ceil((b - shift) / width)):
                p, q = max(a, shift + n * width), min(b, shift + (n + 1) * width)
                if q - p < SLIVER:
                    continue
                whole = (p, lo, q - p, hi - lo)
                near = [c for c in cuts if c[0] < q and c[0] + c[2] > p and c[1] < hi and c[1] + c[3] > lo]
                for u, z, w, h in subtract(whole, near) if near else [whole]:
                    if min(w, h) >= SLIVER:
                        put(u + w / 2, z + h / 2, w, h, row)
    return out


# ---------------------------------------------------------------- when


def ahead(x, y, bounds):
    """0 at the rear left of the house, 1 at the front right."""
    left, low, right, high = bounds
    return 0.24 * (x - left) / max(right - left, 1.0) + 0.76 * (high - y) / max(high - low, 1.0)


def landings(pieces, bounds, first, last, seed=5):
    """The moment each brick comes to rest; the lowest at the rear first, all by ``last``."""
    pick = random.Random(seed)
    rows = max((p.row for p in pieces), default=0) + 1
    out = []
    for p in pieces:
        turn = p.row + LEAD * ahead(p.x, p.y, bounds) + pick.uniform(0, 0.9)
        share = min(1.0, max(0.0, turn / (rows + LEAD)))
        # A calm start, a steady climb, and no crowd at the end.
        out.append(first + (last - first) * (0.25 * share * share * (3 - 2 * share) + 0.75 * share))
    return out


# ---------------------------------------------------------------- where from


def stands(box, allowed=lambda x, y: True, apart=APART):
    """Places ``(x, y, turn)`` for the stacks round a house; ``box`` is left, low, right, high."""
    left, low, right, high = box
    out = []
    for a, b, fixed, across in ((left, right, low - OUT, False), (left, right, high + OUT, False),
                                (low, high, left - OUT, True), (low, high, right + OUT, True)):
        count = max(1, round((b - a) / apart))
        for k in range(count):
            at = a + (b - a) * (k + 0.5) / count
            x, y = (fixed, at) if across else (at, fixed)
            if allowed(x, y):
                out.append((x, y, math.pi / 2 if across else 0.0))
    return out


def source(places, x, y, pick):
    """Number of the stand a piece comes from: the nearest, now and then the next one."""
    near = sorted(range(len(places)), key=lambda k: math.dist(places[k][:2], (x, y)))
    return near[1] if len(near) > 1 and pick.random() < 0.3 else near[0]


def lift(start, end, top):
    """How far above its start a piece is thrown: over the walls that stand by then."""
    far = math.dist(start[:2], end[:2])
    return max(1.0, 1.35 * (max(top, end[2]) - start[2]) + 0.12 * far)
