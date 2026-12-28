"""The plot the house stands on: its outline, the wall round it and what fits inside.

Pure data, no Blender. The plan's optional ``site.plot`` is ``{"corners": [[x, y], ...],
"wall": 1.2}``: the outline in plan metres, the same coordinates as the rooms, in either
direction, and the height of the boundary wall (0 for none). No address, plot number or map
coordinate belongs there. A plan without it keeps the open garden.
"""

import math

from . import site_layout

CORNERS = 40
AREA = 30.0, 10000.0
SIDE = 0.5  # shortest side
SHARP = math.radians(20)
HEIGHT = 1.2  # of the wall when the plan does not say
TALLEST = 3.0
THICK = 0.3  # the wall stands inside the outline
ROOM = 0.15  # free ground between the wall and what stands in the garden
LOW = -0.55  # foot of the wall, a little under the lawn
GROUND = -0.43


# ---------------------------------------------------------------- shapes


def area(ring):
    """Signed: positive when the corners run clockwise on a plan whose y points down."""
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1])) / 2


def _sides(ring):
    return list(zip(ring, ring[1:] + ring[:1]))


def _to_side(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy)
    t = min(1.0, max(0.0, t))
    return math.hypot(x - a[0] - t * dx, y - a[1] - t * dy)


def _within(ring, x, y):
    hit = False
    for (a, b), (p, q) in _sides(ring):
        if (b > y) != (q > y) and x < (p - a) * (y - b) / (q - b) + a:
            hit = not hit
    return hit


def _cross(a, b, c, d):
    def turn(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return turn(a, b, c) * turn(a, b, d) < 0 and turn(c, d, a) * turn(c, d, b) < 0


def _clip(a, b, x, y, w, d):
    """The piece of a segment inside a rectangle, or None."""
    lo, hi = 0.0, 1.0
    for start, step, low, high in ((a[0], b[0] - a[0], x, x + w), (a[1], b[1] - a[1], y, y + d)):
        if abs(step) < 1e-9:
            if not low < start < high:
                return None
            continue
        t, u = sorted(((low - start) / step, (high - start) / step))
        lo, hi = max(lo, t), min(hi, u)
    if hi - lo < 1e-9:
        return None
    return tuple((a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for t in (lo, hi))


def room(ring, x, y):
    """Metres from a point to the outline; negative outside it."""
    away = min(_to_side(x, y, a, b) for a, b in _sides(ring))
    return away if _within(ring, x, y) else -away


def holds(ring, shape, gap=0.0):
    """Whether a convex shape lies inside with ``gap`` metres to every side."""
    if not all(room(ring, x, y) >= gap - 1e-9 for x, y in shape):
        return False
    edges = _sides(list(shape))
    if any(_cross(a, b, c, d) for a, b in edges for c, d in _sides(ring)):
        return False
    # A corner of the plot that points inwards may reach the middle of a side.
    return all(not _within(list(shape), x, y) and min(_to_side(x, y, a, b) for a, b in edges) >= gap - 1e-9 for x, y in ring)


def box(x, y, w, d):
    return [(x, y), (x + w, y), (x + w, y + d), (x, y + d)]


def inset(ring, by):
    """The outline moved inwards, its corners mitred."""
    sign, out = 1 if area(ring) > 0 else -1, []
    for before, p, after in zip(ring[-1:] + ring[:-1], ring, ring[1:] + ring[:1]):
        a, b = math.dist(before, p), math.dist(p, after)
        ax, ay = (p[0] - before[0]) / a, (p[1] - before[1]) / a
        bx, by_ = (after[0] - p[0]) / b, (after[1] - p[1]) / b
        nx, ny = -ay - by_, ax + bx  # sum of both inward normals
        reach = by * 2 / (nx * nx + ny * ny) * sign
        out.append((p[0] + nx * reach, p[1] + ny * reach))
    return out


# ---------------------------------------------------------------- the plan's own data


def _number(v):
    return type(v) in (int, float) and math.isfinite(v)


def corners(plan):
    """The outline of a valid plan as [(x, y)], or None."""
    site = plan.get("site") if isinstance(plan, dict) else None
    own = site.get("plot") if isinstance(site, dict) else None
    return [tuple(p) for p in own["corners"]] if own else None


def height(plan):
    """Height of the boundary wall in metres."""
    return float(((plan.get("site") or {}).get("plot") or {}).get("wall", HEIGHT))


def check(plan):
    """Refuse a plot that is no plot, or one the ground floor does not fit on."""
    own = plan["site"]["plot"]
    if not isinstance(own, dict) or not set(own) <= {"corners", "wall"}:
        raise ValueError("Arsa yalnız corners (köşeler) ve wall (duvar yüksekliği) içerebilir.")
    ring, wall = own.get("corners"), own.get("wall", HEIGHT)
    if not isinstance(ring, list) or not 3 <= len(ring) <= CORNERS or not all(
        isinstance(p, list) and len(p) == 2 and all(_number(v) and abs(v) <= 1000 for v in p) for p in ring
    ):
        raise ValueError("Arsanın 3–40 köşesi olmalı. Her köşe metre olarak [x, y] yazılır.")
    if not _number(wall) or wall and not 0.3 <= wall <= TALLEST:
        raise ValueError("Arsa duvarı 0,3–3 m yüksek olmalı. Duvar istenmiyorsa 0 yazılır.")
    sides = _sides(ring)
    if any(math.dist(a, b) < SIDE for a, b in sides):
        raise ValueError("Arsanın her kenarı en az 0,5 m olmalı.")
    touch = any(
        _to_side(*p, *side) < THICK for i, p in enumerate(ring) for k, side in enumerate(sides) if k not in (i, (i - 1) % len(ring))
    )
    if touch or any(_cross(*a, *b) for i, a in enumerate(sides) for b in sides[i + 1:]):
        raise ValueError("Arsanın kenarları birbirini kesiyor ya da birbirine değiyor. Köşeleri sırayla yaz.")
    for (a, b), (_, c) in zip(sides, sides[1:] + sides[:1]):
        u, v = (a[0] - b[0], a[1] - b[1]), (c[0] - b[0], c[1] - b[1])
        if abs(math.atan2(u[0] * v[1] - u[1] * v[0], u[0] * v[0] + u[1] * v[1])) < SHARP:
            raise ValueError("Arsanın bir köşesi çok sivri. Köşeleri denetle.")
    if not AREA[0] <= abs(area(ring)) <= AREA[1]:
        raise ValueError("Arsa 30–10.000 m² olmalı.")


def outside(plan):
    """[(side number from 1, metres)] of the sides the ground floor reaches over."""
    ring, over = corners(plan), {}
    rects = [r["rect"] for r in plan["floors"][0]["rooms"]]
    for rect in rects:
        for x, y in box(*rect):
            if room(ring, x, y) < -0.005:
                side = min(range(len(ring)), key=lambda i: _to_side(x, y, *_sides(ring)[i]))
                over[side] = max(over.get(side, 0), -room(ring, x, y))
        for i, (x, y) in enumerate(ring):  # an inward corner that reaches into a room
            deep = min(x - rect[0], rect[0] + rect[2] - x, y - rect[1], rect[1] + rect[3] - y)
            if deep > 0.005:
                over[i] = max(over.get(i, 0), deep)
        for i, side in enumerate(_sides(ring)):  # a side that runs right through a room
            part = _clip(*side, *rect)
            if part and i not in over:
                x, y = ((p + q) / 2 for p, q in zip(*part))
                deep = min(x - rect[0], rect[0] + rect[2] - x, y - rect[1], rect[1] + rect[3] - y)
                if deep > 0.005:
                    over[i] = deep
    return sorted((i + 1, round(deep, 2)) for i, deep in over.items())


# ---------------------------------------------------------------- the ground round it


def ground(plan, levels=None):
    """The box the land is level in, for ``site_layout.rise``: the house and its plot."""
    left, rear, right, front = site_layout.bounds(levels or plan["floors"])
    ring = corners(plan)
    if not ring:
        return left, rear, right, front
    xs, ys = [p[0] for p in ring], [p[1] for p in ring]
    # Before the house the land is level for a further site_layout.APRON metres.
    return min(left, *xs), min(rear, *ys), max(right, *xs), max(front, max(ys) - site_layout.APRON)


def woods(plan, levels=None):
    """The trees round the house; on a plot they stand beyond its wall."""
    trees, ring = site_layout.planting(ground(plan, levels)), corners(plan)
    if not ring:
        return trees
    return [t for t in trees if -room(ring, t[0], t[1]) > (1.2 if t[2] > 6 else 0.3 + 0.5 * t[3])]


# ---------------------------------------------------------------- wall and gate


def way_out(ring, x, y):
    """How far down the front walk at ``x`` the outline is crossed, from ``y`` towards the street."""
    found = []
    for a, b in _sides(ring):
        if (a[0] > x) != (b[0] > x):
            at = a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])
            if at > y:
                found.append(at)
    return min(found, default=None)


def walk_end(ring, x, width, y):
    """Where a front walk of this width has passed the wall everywhere, or None."""
    ends = [way_out(ring, x + width * k, y) for k in (0.0, 0.5, 1.0)]
    return None if None in ends else max(ends)


def gate(ring, x, width, y):
    """(side, from, to): the stretch of the outline the walk needs, or None."""
    middle = x + width / 2
    at = way_out(ring, middle, y)
    if at is None:
        return None
    side = min(range(len(ring)), key=lambda i: _to_side(middle, at, *_sides(ring)[i]))
    a, b = _sides(ring)[side]
    long = math.dist(a, b)
    slant = max(abs(b[0] - a[0]) / long, 0.5)
    half = min((width + 0.12) / slant, long - 0.2) / 2
    u = min(max(math.dist(a, (middle, at)), half + 0.1), long - half - 0.1)
    return side, u - half, u + half


def _under(ring, rect):
    """The stretches of the outline inside a rectangle, as cuts."""
    out = []
    for i, (a, b) in enumerate(_sides(ring)):
        part = _clip(a, b, *rect)
        if part:
            out.append((i, *sorted(math.dist(a, p) for p in part)))
    return out


def closed(ring, rects, step=0.1):
    """[(side, from, to)] where the house itself stands on the outline: no wall there."""
    out = []
    for side, (a, b) in enumerate(_sides(ring)):
        long, start = math.dist(a, b), None
        dx, dy = (b[0] - a[0]) / long, (b[1] - a[1]) / long
        count = max(1, round(long / step))
        for i in range(count + 1):
            u = long * i / count
            x, y = a[0] + dx * u, a[1] + dy * u
            near = any(
                math.hypot(max(r[0] - x, 0, x - r[0] - r[2]), max(r[1] - y, 0, y - r[1] - r[3])) < THICK + 0.1 for r in rects
            )
            if near and start is None:
                start = u
            if start is not None and (not near or i == count):
                if u - start > step:
                    out.append((side, start, u))
                start = None
    return out


def stretches(ring, cuts, grow=0.0):
    """The wall seen from above, as four-cornered pieces between the ``cuts``.

    ``grow`` widens it to both sides, for the coping."""
    outer, inner = inset(ring, -grow) if grow else ring, inset(ring, THICK + grow)
    sign, out = 1 if area(ring) > 0 else -1, []
    for side, (a, b) in enumerate(_sides(ring)):
        long, after = math.dist(a, b), (side + 1) % len(ring)
        dx, dy = (b[0] - a[0]) / long, (b[1] - a[1]) / long

        def ends(u):
            x, y = a[0] + dx * u, a[1] + dy * u
            return tuple((x - dy * sign * k, y + dx * sign * k) for k in (-grow, THICK + grow))

        start = outer[side], inner[side]
        for _, u, v in sorted(c for c in cuts if c[0] == side):
            if u > 0.05:
                out.append((start[0], ends(u)[0], ends(u)[1], start[1]))
            start = ends(v) if v < long - 0.05 else None
            if start is None:
                break
        if start:
            out.append((start[0], outer[after], inner[after], start[1]))
    return out


def openings(ring, cuts):
    """The cuts as ``laying.faces`` wants them, open from the ground to the sky."""
    sign, out = 1 if area(ring) > 0 else -1, []
    for side, u, v in cuts:
        a, b = _sides(ring)[side]
        long = math.dist(a, b)
        dx, dy, m = (b[0] - a[0]) / long, (b[1] - a[1]) / long, (u + v) / 2
        x, y = a[0] + dx * m - dy * sign * THICK / 2, a[1] + dy * m + dx * sign * THICK / 2
        out.append((x, y, dx, dy, v - u, -9.0, 9.0))
    return out


def wall(plan):
    """What to build round the plot, or None: outline, height, cuts and the gate's cut."""
    ring, high = corners(plan), height(plan)
    if not ring or not high:
        return None
    from . import explore_site, yard

    entry, walk, way = yard.entrance(plan), None, None
    if (plan.get("yard") or {}).get("path"):
        walk = plan["yard"]["path"][:3]
    elif entry:
        court = explore_site.forecourt(plan["floors"], (*entry, 0))
        walk = court.path_x - court.path_width / 2, court.step_start + 0.78, court.path_width
    corner = []
    if walk:
        x, y, w = walk
        way = gate(ring, x, w, y)
        end = walk_end(ring, x, w, y)
        if way and end:
            corner = _under(ring, (x - 0.2, y, w + 0.4, end - y + 0.2))
    cuts = closed(ring, [r["rect"] for r in plan["floors"][0]["rooms"]])
    if way and any(c[0] == way[0] and c[1] < way[2] and way[1] < c[2] for c in cuts):
        way = None  # the house stands on the pavement: its door is the gate
    if way and len(corner) > 1:  # the outline turns within the walk: open, without a gate
        return {"ring": ring, "height": high, "cuts": cuts + corner, "gate": None}
    return {"ring": ring, "height": high, "cuts": cuts + ([way] if way else []), "gate": way}
