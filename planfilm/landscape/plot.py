"""The plot the house stands on: its outline, the wall round it and what fits inside.

Pure data, no Blender. The plan's optional ``site.plot`` is ``{"corners": [[x, y], ...],
"wall": 1.2, "heights": [0.4, ...]}``: the outline in plan metres, the same coordinates as the
rooms, in either direction, the height of the boundary wall (0 for none) and, on a slope, how
far the natural land at each corner lies above the garden (negative below it). The garden itself
stays level. No address, plot number, map coordinate or height above the sea belongs there. A
plan without it keeps the open garden.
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
DROP = 8.0  # the land at a corner is at most this far above or below the garden
STEEP = 1.0  # metres of height for a metre of outline
FLAT = 0.1  # a difference one walks over without a step
BANK = 0.25  # a wall that holds the higher land stands this far above it
RISER, TREAD, LANDING = 0.17, 0.3, 0.9
CHEEK = 0.2  # walls beside steps that go down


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


def side_at(ring, x, y):
    """Number of the side nearest to a point."""
    return min(range(len(ring)), key=lambda i: _to_side(x, y, *_sides(ring)[i]))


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


def heights(plan):
    """How far the natural land at each corner lies above the garden, or None on level land."""
    own = ((plan.get("site") or {}).get("plot") or {}).get("heights")
    return [float(v) for v in own] if own and any(abs(v) > FLAT for v in own) else None


def check(plan):
    """Refuse a plot that is no plot, or one the ground floor does not fit on."""
    own = plan["site"]["plot"]
    if not isinstance(own, dict) or not set(own) <= {"corners", "wall", "heights"}:
        raise ValueError("Arsa yalnız corners (köşeler), wall (duvar yüksekliği) ve heights (köşe yükseklikleri) içerebilir.")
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
    if "heights" not in own:
        return
    land = own["heights"]
    if not isinstance(land, list) or len(land) != len(ring) or not all(_number(v) and abs(v) <= DROP for v in land):
        raise ValueError("Her köşeye bir yükseklik yazılmalı. Arazi bahçeden en çok 8 m yüksek ya da alçak olabilir.")
    if any(abs(u - v) > STEEP * math.dist(a, b) for (a, b), u, v in zip(sides, land, land[1:] + land[:1])):
        raise ValueError("Arsanın bir kenarı 45 dereceden dik çıkıyor. Köşe yüksekliklerini denetle.")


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
    from . import around

    free = around.free(plan)
    return [t for t in trees if -room(ring, t[0], t[1]) > (1.2 if t[2] > 6 else 0.3 + 0.5 * t[3])
            and free(t[0], t[1], 0.4 + 0.3 * t[3], 0.4 + (0.1 if t[2] > 6 else 0.4) * t[3])]


# ---------------------------------------------------------------- the slope


class Land:
    """Height of the natural land above the garden, anywhere outside the outline.

    It has the given heights along the outline. Further away it follows the plane that fits the
    corners best, and levels out before it becomes a mountain or a pit."""

    FAR = 12.0

    def __init__(self, ring, high):
        self.ring, self.high = ring, high
        n = len(ring)
        self.x, self.y = sum(p[0] for p in ring) / n, sum(p[1] for p in ring) / n
        self.z = sum(high) / n
        xx = sum((p[0] - self.x) ** 2 for p in ring)
        yy = sum((p[1] - self.y) ** 2 for p in ring)
        xy = sum((p[0] - self.x) * (p[1] - self.y) for p in ring)
        xz = sum((p[0] - self.x) * h for p, h in zip(ring, high))
        yz = sum((p[1] - self.y) * h for p, h in zip(ring, high))
        det = xx * yy - xy * xy
        self.u, self.v = (xz * yy - yz * xy) / det, (yz * xx - xz * xy) / det
        self.knots = []
        for side, (a, b) in enumerate(_sides(ring)):
            count = max(1, round(math.dist(a, b)))
            for i in range(count):
                t = i / count
                x, y = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
                self.knots.append((x, y, self.along(side, t) - self._plane(x, y)))

    def along(self, side, share):
        """Height at a share of a side, 0 at its first corner."""
        a, b = self.high[side], self.high[(side + 1) % len(self.high)]
        return a + (b - a) * share

    def _plane(self, x, y):
        z = self.z + self.u * (x - self.x) + self.v * (y - self.y)
        return self.FAR * math.tanh(z / self.FAR)

    def __call__(self, x, y):
        near, at = min((_to_side(x, y, a, b), i) for i, (a, b) in enumerate(_sides(self.ring)))
        if near < 0.02:
            a, b = _sides(self.ring)[at]
            return self.along(at, min(1.0, math.dist(a, (x, y)) / math.dist(a, b)))
        total = off = 0.0
        for u, v, rest in self.knots:
            weight = 1 / ((x - u) ** 2 + (y - v) ** 2 + 1e-6) ** 1.5
            total, off = total + weight, off + weight * rest
        return self._plane(x, y) + off / total * math.exp(-near / 9)


def land(plan):
    """The natural land round the plot, or None when it is as level as the garden."""
    ring, high = corners(plan), heights(plan)
    return Land(ring, high) if ring and high else None


def rising(plan):
    """``rise(x, y)`` of the ground in the finished film: the level garden, the natural land
    round it and the hills behind."""
    from . import around

    slope, box, calm = land(plan), ground(plan), around.calm(plan)

    def rise(x, y):
        out = site_layout.rise(box, x, y) * calm(x, y)
        return out + slope(x, y) if slope and room(slope.ring, x, y) < 0 else out

    return around.over(plan, rise)


def level(plan):
    """The plan with its plot alone on level land, for the films that show no surroundings."""
    from . import around

    if not heights(plan) and not around.given(plan):
        return plan
    own = {k: v for k, v in plan["site"]["plot"].items() if k != "heights"}
    return {**plan, "site": {**{k: v for k, v in plan["site"].items() if k != "around"}, "plot": own}}


def crest(plan):
    """Top of the highest piece of the wall above the garden, 0 without a wall."""
    slope, high = land(plan), height(plan)
    if not slope:
        return high
    return max(high, max(slope.high) + BANK if max(slope.high) > FLAT else 0.0)


def stairs(plan, x, width, y):
    """Steps of the front walk between the gate and the garden, or None where none are needed.

    ``x``, ``width`` and ``y`` are the walk and where it begins at the house. The result has
    ``rect`` (the ground they take up, to the outline and a little beyond), ``count``, ``rise``
    (height of the street above the garden) and ``fits``; steps that do not fit leave no gate."""
    slope = land(plan)
    if not slope:
        return None
    at, end = way_out(slope.ring, x + width / 2, y), walk_end(slope.ring, x, width, y)
    if at is None or end is None:
        return None
    rise = slope(x + width / 2, at)
    if abs(rise) <= FLAT:
        return None
    count = max(1, math.ceil(abs(rise) / RISER))
    near = min(v for v in (way_out(slope.ring, x + width * k, y) for k in (0.0, 0.5, 1.0)) if v is not None)
    start = near - THICK - LANDING - count * TREAD
    fits = start >= y + 0.6 and holds(slope.ring, box(x - CHEEK, start, width + 2 * CHEEK, near - THICK - 0.1 - start), THICK)
    return {"rect": (x, start, width, end - start), "count": count, "rise": rise, "fits": fits, "gate": near - THICK}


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


def stretches(ring, cuts, grow=0.0, only=None):
    """The wall seen from above, as four-cornered pieces between the ``cuts``.

    ``grow`` widens it to both sides, for the coping; ``only`` gives the pieces of one side."""
    outer, inner = inset(ring, -grow) if grow else ring, inset(ring, THICK + grow)
    sign, out = 1 if area(ring) > 0 else -1, []
    for side, (a, b) in enumerate(_sides(ring)):
        if only not in (None, side):
            continue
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


def front_walk(plan):
    """(x, y, width) of the walk from the house to the street, or None."""
    from . import explore_site, yard

    entry = yard.entrance(plan)
    if (plan.get("yard") or {}).get("path"):
        return tuple(plan["yard"]["path"][:3])
    if not entry:
        return None
    court = explore_site.forecourt(plan["floors"], (*entry, 0))
    return court.path_x - court.path_width / 2, court.step_start + 0.78, court.path_width


def walk_stairs(plan):
    """The steps between gate and garden that are really built, or None."""
    walk = front_walk(plan) if heights(plan) else None
    steps = stairs(plan, walk[0], walk[2], walk[1]) if walk else None
    return steps if steps and steps["fits"] else None


def shut(plan):
    """Whether the steps to the street find no room, so that the wall has no gate."""
    from planfilm.shared import orient

    try:
        turned, _ = orient.canonical(plan)
        walk = front_walk(turned)
    except (ValueError, KeyError, IndexError, TypeError):
        return False  # without a front door there is no walk
    steps = stairs(turned, walk[0], walk[2], walk[1]) if walk else None
    return bool(steps and not steps["fits"])


def wall(plan):
    """What to build round the plot, or None: outline, height, cuts and the gate's cut.

    On a slope also ``sides``, the foot and the top of each side above the garden, and
    ``stairs``. A side is None where neither a wall is wanted nor land has to be held."""
    ring, high, slope = corners(plan), height(plan), land(plan)
    if not ring or not high and not slope:
        return None
    walk, way, corner = front_walk(plan), None, []
    if walk:
        x, y, w = walk
        way = gate(ring, x, w, y)
        end = walk_end(ring, x, w, y)
        if way and end:
            corner = _under(ring, (x - 0.2, y, w + 0.4, end - y + 0.2))
    cuts = closed(ring, [r["rect"] for r in plan["floors"][0]["rooms"]])
    more = {}
    if slope:
        steps = stairs(plan, walk[0], walk[2], walk[1]) if walk else None
        more = {"sides": [_held(slope, side, high) for side in range(len(ring))], "stairs": steps if steps and steps["fits"] else None}
        if steps and not steps["fits"]:
            return {"ring": ring, "height": high, "cuts": cuts, "gate": None, **more}
    if way and any(c[0] == way[0] and c[1] < way[2] and way[1] < c[2] for c in cuts):
        way = None  # the house stands on the pavement: its door is the gate
    if way and len(corner) > 1:  # the outline turns within the walk: open, without a gate
        return {"ring": ring, "height": high, "cuts": cuts + corner, "gate": None, **more}
    return {"ring": ring, "height": high, "cuts": cuts + ([way] if way else []), "gate": way, **more}


def _held(slope, side, high):
    """(foot, top) of a side above the garden, or None."""
    a, b = sorted((slope.along(side, 0), slope.along(side, 1)))
    low, top = min(a, 0.0), max(high, b + BANK if b > FLAT else 0.0)
    if not top and low < -FLAT:
        top = 0.08  # the edge of a garden that is held up
    return (low, top) if top else None
