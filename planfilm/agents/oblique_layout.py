"""Conservative furniture for rooms bounded by inclined walls.

On an oblique floor each room is an axis-aligned rectangle fitted among
inclined walls. The bounding box of an inclined wall covers most of such a
rectangle, so the ordinary placer finds no floor for a bed. These helpers test
every piece against the true wall bodies instead: finite segments with their
thickness, the real door swing and low glazing zones along any wall direction,
and the interior reachable from the room's own connections (cells may protrude
past an inclined wall face; that floor is never used). Every connection that
was walkable before stays walkable afterwards, with an approach strip kept
beside each bed. When a check cannot be met nothing is placed and the room
stays empty for review.

Plan metres throughout (+x right, +y down). ``seeds`` are ``(key, (x, y))``
points just inside the room at its connections; ``key`` names the neighbour.
"""

import math

from planfilm.camera import tour

from . import rooms
from .adviser import _overlap
from .contract import vector

STEP = 0.05  # navigation grid (m)
WALK = 0.2  # half the width of a person passing furniture (m)
WALL_GAP = 0.03  # furniture keeps clear of wall faces (m)
CHAIR_GAP = 0.2  # dining chairs need room to be pulled out (m)
INSET = 0.05  # distance from the cell boundary (m)
SIDE = 0.6  # clear strip along a long side of a bed (m)
FOOT = 0.35  # a bed never spans the whole cell (m)
NIGHT = (0.38, 0.39, 0.04)  # bedside table width, depth and gap to the bed (m)
NIGHT_ZONE = 0.45  # the side strip starts beyond the bedside tables (m)
BEDS = (("bed", 1.62, 2.03), ("single", 0.96, 1.98))
# Table length, depth, chairs per long side and whether the ends are seated.
TABLES = ((1.80, 0.90, 2, True), (1.40, 0.85, 2, False))
CHAIR = (0.46, 0.49, 0.14)  # width, depth and gap to the table (m)
AISLE = 0.75  # a dining group keeps this passage to other furniture (m)
PORTAL = 0.6  # ... and to the room's connections (m)
LOW_SILL = 0.45  # glazing this low works as a door and stays free
BED_TRIES = 240
DINING_TRIES = 20


def _inclined(wall):
    return min(abs(wall[2] - wall[0]), abs(wall[3] - wall[1])) >= 1e-4


def slanted(level, rects):
    """True when the bounding box of an inclined wall covers part of a cell.

    Only then does the ordinary box test reject floor that may be free.
    """
    boxes = [
        box
        for wall, box in zip(level["walls"], rooms._wall_footprints(level["walls"]))
        if _inclined(wall)
    ]
    return any(_overlap(rect, box) for rect in rects for box in boxes)


def _corners(rect):
    x, y, w, d = rect
    return ((x, y), (x + w, y), (x + w, y + d), (x, y + d))


def _bounds(poly):
    xs, ys = [p[0] for p in poly], [p[1] for p in poly]
    return min(xs), min(ys), max(xs), max(ys)


def _crosses(a, b):
    """Convex polygons ``a`` and ``b`` share area; touching does not count."""
    for poly in (a, b):
        for (px, py), (qx, qy) in zip(poly, poly[1:] + poly[:1]):
            nx, ny = py - qy, qx - px
            norm = math.hypot(nx, ny)
            if norm < 1e-12:
                continue
            nx, ny = nx / norm, ny / norm
            pa = [nx * x + ny * y for x, y in a]
            pb = [nx * x + ny * y for x, y in b]
            if max(pa) <= min(pb) + 1e-7 or max(pb) <= min(pa) + 1e-7:
                return False
    return True


def _wall_body(wall, gap=0.0):
    """The wall as an oriented rectangle, grown by ``gap`` on every side."""
    x0, y0, x1, y1, thickness = wall
    length = math.hypot(x1 - x0, y1 - y0)
    if length < 1e-9:
        return None
    ux, uy = (x1 - x0) / length, (y1 - y0) / length
    half = thickness / 2 + gap
    ax, ay, bx, by = x0 - ux * half, y0 - uy * half, x1 + ux * half, y1 + uy * half
    nx, ny = -uy * half, ux * half
    return ((ax + nx, ay + ny), (bx + nx, by + ny), (bx - nx, by - ny), (ax - nx, ay - ny))


def crosses_wall(rect, wall, gap=0.0):
    """True when ``rect`` comes closer than ``gap`` to the finite wall body."""
    body = _wall_body(wall, gap)
    return body is not None and _crosses(_corners(rect), body)


def _hit(rect, shapes):
    x, y, w, d = rect
    poly = _corners(rect)
    for shape, (a, b, c, e) in shapes:
        if a < x + w and x < c and b < y + d and y < e and _crosses(poly, shape):
            return True
    return False


def _distance(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    span = dx * dx + dy * dy
    s = 0.0 if span < 1e-18 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / span))
    return math.hypot(px - ax - s * dx, py - ay - s * dy)


def _strip(cx, cy, ux, uy, along, across):
    nx, ny = -uy, ux
    poly = (
        (cx - ux * along + nx * across, cy - uy * along + ny * across),
        (cx + ux * along + nx * across, cy + uy * along + ny * across),
        (cx + ux * along - nx * across, cy + uy * along - ny * across),
        (cx - ux * along - nx * across, cy - uy * along - ny * across),
    )
    return poly, _bounds(poly)


def _zones(level):
    """Door approaches, low glazing and all glazing, oriented along their walls."""
    doors, low, glass = [], [], []
    for opening in level["openings"]:
        x0, y0, x1, y1, thickness = level["walls"][opening["wall"]]
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 1e-9:
            continue
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        cx, cy = x0 + ux * opening["offset"], y0 + uy * opening["offset"]
        width = opening["width"]
        if opening["kind"] == "window":
            zone = _strip(cx, cy, ux, uy, width / 2, thickness / 2 + 0.38)
            glass.append(zone)
            if opening.get("sill", 0.86) < LOW_SILL:
                low.append(zone)
        else:
            # Swing direction is not stored: reserve both sides, as rooms does.
            across = (max(0.85, width) if opening["kind"] == "door" else 0.8) + thickness / 2
            doors.append(_strip(cx, cy, ux, uy, width / 2 + 0.12, across))
    return doors, low, glass


def _span(low, high, origin, count):
    """Grid indices whose cell centres lie within [low, high]."""
    first = max(0, math.ceil((low - origin) / STEP - 0.5 - 1e-9))
    last = min(count, math.floor((high - origin) / STEP - 0.5 + 1e-9) + 1)
    return first, max(first, last)


def _label(mask, nx):
    labels = [0] * len(mask)
    sizes = [0]
    total = len(mask)
    for start in range(total):
        if not mask[start] or labels[start]:
            continue
        label = len(sizes)
        labels[start] = label
        queue, count = [start], 0
        while queue:
            k = queue.pop()
            count += 1
            i = k % nx
            for m in (k - 1 if i else -1, k + 1 if i + 1 < nx else -1, k - nx, k + nx):
                if 0 <= m < total and mask[m] and not labels[m]:
                    labels[m] = label
                    queue.append(m)
        sizes.append(count)
    return labels, sizes


def _steps(low, high, step):
    if high < low - 1e-9:
        return []
    count = int((high - low) / step + 1e-9)
    values = [low + n * step for n in range(count + 1)]
    if high - values[-1] > 1e-6:
        values.append(high)
    return values


def _gap(a, b):
    dx = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]), 0.0)
    dy = max(b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]), 0.0)
    return math.hypot(dx, dy)


def _point_gap(rect, point):
    return _gap(rect, (point[0], point[1], 0.0, 0.0))


class _Site:
    """True wall geometry, interior and walkable floor of a set of room cells."""

    def __init__(self, level, rects, seeds):
        self.level = level
        rects = [tuple(rect) for rect in rects]
        x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
        x1, y1 = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
        self.box = x0, y0, x1 - x0, y1 - y0
        self.x0, self.y0 = x0, y0
        self.nx = nx = max(1, math.ceil((x1 - x0) / STEP))
        self.ny = ny = max(1, math.ceil((y1 - y0) / STEP))
        total = nx * ny
        region = bytearray(total)
        for rx, ry, rw, rd in rects:
            i0, i1 = _span(rx, rx + rw, x0, nx)
            j0, j1 = _span(ry, ry + rd, y0, ny)
            for j in range(j0, j1):
                region[j * nx + i0 : j * nx + i1] = b"\x01" * (i1 - i0)
        body = [1.0] * total
        face = [1.0] * total
        self.walls = []
        for wall in level["walls"]:
            ax, ay, bx, by, thickness = wall
            if math.hypot(bx - ax, by - ay) < 1e-9:
                continue
            reach = thickness / 2 + 1.2
            lower, upper = (x0 - reach, y0 - reach), (x1 + reach, y1 + reach)
            if tour._clip_interval((ax, ay), (bx, by), lower, upper) is None:
                continue
            self.walls.append(wall)
            band = thickness / 2 + WALK + STEP
            # A blocked band at least 0.08 m wide cannot be skipped by the grid.
            solid = max(thickness / 2, 0.04)
            i0, i1 = _span(min(ax, bx) - band, max(ax, bx) + band, x0, nx)
            j0, j1 = _span(min(ay, by) - band, max(ay, by) + band, y0, ny)
            for j in range(j0, j1):
                cy = y0 + (j + 0.5) * STEP
                row = j * nx
                for i in range(i0, i1):
                    k = row + i
                    if not region[k]:
                        continue
                    d = _distance(x0 + (i + 0.5) * STEP, cy, ax, ay, bx, by)
                    if d - solid < body[k]:
                        body[k] = d - solid
                    if d - thickness / 2 < face[k]:
                        face[k] = d - thickness / 2
        interior = bytearray(1 if region[k] and body[k] > 0 else 0 for k in range(total))
        labels, sizes = _label(interior, nx)
        main = max(range(1, len(sizes)), key=sizes.__getitem__) if len(sizes) > 1 else 0
        # Floor beyond an inclined wall face is cut off from the main interior.
        self.room = bytearray(1 if main and labels[k] == main else 0 for k in range(total))
        self.free = bytearray(1 if self.room[k] and face[k] > WALK else 0 for k in range(total))
        self.doors, self.low, self.glass = _zones(level)
        self.solids = [item["rect"] for item in level["items"] if item["kind"] != "rug"]
        self.anchors = {}
        self.points = []
        for key, (px, py) in seeds:
            k = self._cell(px, py)
            if k is None or not self.room[k]:
                continue
            cells = [c for c in self._near(px, py, 0.35) if self.free[c]]
            if cells:
                self.anchors.setdefault(key, []).extend(cells)
                self.points.append((px, py))
        self._bodies = {}
        self._before = None

    def _cell(self, x, y):
        i = math.floor((x - self.x0) / STEP)
        j = math.floor((y - self.y0) / STEP)
        if 0 <= i < self.nx and 0 <= j < self.ny:
            return j * self.nx + i
        return None

    def _near(self, x, y, radius):
        i0, i1 = _span(x - radius, x + radius, self.x0, self.nx)
        j0, j1 = _span(y - radius, y + radius, self.y0, self.ny)
        return [
            j * self.nx + i
            for j in range(j0, j1)
            for i in range(i0, i1)
            if math.hypot(self.x0 + (i + 0.5) * STEP - x, self.y0 + (j + 0.5) * STEP - y) <= radius
        ]

    def inside(self, rect):
        x, y, w, d = rect
        e = min(0.05, w / 2, d / 2)
        for u in (x + e, x + w / 2, x + w - e):
            for v in (y + e, y + d / 2, y + d - e):
                k = self._cell(u, v)
                if k is None or not self.room[k]:
                    return False
        return True

    def hits_wall(self, rect, gap):
        if gap not in self._bodies:
            shapes = []
            for wall in self.walls:
                body = _wall_body(wall, gap)
                if body is not None:
                    shapes.append((body, _bounds(body)))
            self._bodies[gap] = shapes
        return _hit(rect, self._bodies[gap])

    def solid(self, rect, others=(), gap=WALL_GAP):
        """A piece of furniture fits: walls, openings, existing items, interior."""
        return (
            vector(list(rect), 4)
            and not any(_overlap(rect, item["rect"]) for item in self.level["items"])
            and not any(_overlap(rect, other) for other in others)
            and not _hit(rect, self.doors)
            and not _hit(rect, self.low)
            and not self.hits_wall(rect, gap)
            and self.inside(rect)
        )

    def walkway(self, rect):
        return (
            not any(_overlap(rect, other) for other in self.solids)
            and not self.hits_wall(rect, 0.0)
            and self.inside(rect)
        )

    def glazed(self, rect):
        return _hit(rect, self.glass)

    def crowded(self, items):
        """Connection points that new furniture would crowd."""
        rects = [item["rect"] for item in items if item["kind"] != "rug"]
        return sum(
            1 for point in self.points if any(_point_gap(r, point) < WALK + 0.25 for r in rects)
        )

    def gap_behind(self, points, out):
        """Mean distance from points to the nearest wall face along ``out`` (capped)."""
        total = 0.0
        for px, py in points:
            gap = 1.0
            for n in range(1, 21):
                qx, qy = px + out[0] * n * 0.05, py + out[1] * n * 0.05
                if any(_distance(qx, qy, *wall[:4]) <= wall[4] / 2 + 0.02 for wall in self.walls):
                    gap = n * 0.05
                    break
            total += gap
        return total / len(points)

    def _labels(self, rects):
        mask = bytearray(self.free)
        for x, y, w, d in rects:
            i0, i1 = _span(x - WALK, x + w + WALK, self.x0, self.nx)
            j0, j1 = _span(y - WALK, y + d + WALK, self.y0, self.ny)
            for j in range(j0, j1):
                mask[j * self.nx + i0 : j * self.nx + i1] = bytes(i1 - i0)
        return _label(mask, self.nx)[0]

    def _groups(self, labels):
        return {key: {labels[k] for k in cells if labels[k]} for key, cells in self.anchors.items()}

    def connected(self, items, targets):
        """Connections linked before stay linked; every target is reachable."""
        if self._before is None:
            self._before = self._groups(self._labels(self.solids))
        before = self._before
        if not any(before.values()):
            return False
        solid = [item["rect"] for item in items if item["kind"] != "rug"]
        labels = self._labels(self.solids + solid)
        after = self._groups(labels)
        keys = list(before)
        for n, key in enumerate(keys):
            if before[key] and not after[key]:
                return False
            for other in keys[:n]:
                if before[key] & before[other] and not after[key] & after[other]:
                    return False
        reached = set().union(*after.values())
        for x, y, w, d in targets:
            i0, i1 = _span(x, x + w, self.x0, self.nx)
            j0, j1 = _span(y, y + d, self.y0, self.ny)
            if not any(
                labels[j * self.nx + i] in reached
                for j in range(j0, j1)
                for i in range(i0, i1)
                if labels[j * self.nx + i]
            ):
                return False
        return True


class _Frame:
    """Cell axes seen from one side: ``u`` runs along it, ``v`` into the room."""

    def __init__(self, rect, side):
        x, y, w, d = rect
        self.side = side
        self.rotation = 90 * side
        self.left, self.top = x + INSET, y + INSET
        self.right, self.bottom = x + w - INSET, y + d - INSET
        width, depth = self.right - self.left, self.bottom - self.top
        self.along, self.depth = (width, depth) if side % 2 == 0 else (depth, width)
        self.out = ((0, -1), (1, 0), (0, 1), (-1, 0))[side]

    def point(self, u, v):
        if self.side == 0:
            return self.left + u, self.top + v
        if self.side == 1:
            return self.right - v, self.top + u
        if self.side == 2:
            return self.left + u, self.bottom - v
        return self.left + v, self.top + u

    def rect(self, u, v, du, dv):
        (ax, ay), (bx, by) = self.point(u, v), self.point(u + du, v + dv)
        return [
            round(min(ax, bx), 6),
            round(min(ay, by), 6),
            round(abs(bx - ax), 6),
            round(abs(by - ay), 6),
        ]

    def item(self, kind, u, v, du, dv):
        return {"kind": kind, "rotation": self.rotation, "rect": self.rect(u, v, du, dv)}

    def fits(self, u, du):
        return u >= -1e-9 and u + du <= self.along + 1e-9


def _subsets(tables):
    if len(tables) == 2:
        return [tables, tables[:1], tables[1:], []]
    return [tables, []] if tables else [[]]


def _copy(items):
    return [dict(item, rect=list(item["rect"])) for item in items]


def furnish_bedroom(level, rect, protected, seeds, *, single=False):
    """Return a bed (double where it fits) and bedside tables for one cell, or []."""
    beds = BEDS[1:] if single else BEDS
    feasible = any(
        frame.along >= bw + SIDE - 1e-9 and frame.depth >= bl + FOOT - 1e-9
        for _, bw, bl in beds
        for frame in (_Frame(rect, side) for side in range(4))
    )
    if not feasible or len(level["items"]) + 3 > 400:
        return []
    site = _Site(level, [rect], seeds)
    if not site.anchors:
        return []
    width, depth, gap = NIGHT
    for kind, bw, bl in beds:
        options = []
        for side in range(4):
            frame = _Frame(rect, side)
            if frame.along < bw + SIDE - 1e-9 or frame.depth < bl + FOOT - 1e-9:
                continue
            for s in _steps(0.0, frame.along - bw, 0.05):
                bed = frame.item(kind, s, 0, bw, bl)
                if not site.solid(bed["rect"]):
                    continue
                strips = [
                    frame.rect(u, NIGHT_ZONE, SIDE, bl - NIGHT_ZONE)
                    for u in (s - SIDE, s + bw)
                    if frame.fits(u, SIDE)
                ]
                strips = [strip for strip in strips if site.walkway(strip)]
                if not strips:
                    continue
                tables = [
                    frame.item("coffee", u, 0, width, depth)
                    for u in (s - gap - width, s + bw + gap)
                    if frame.fits(u, width)
                ]
                tables = [t for t in tables if site.solid(t["rect"], [bed["rect"]])]
                head = [frame.point(s + bw * (n + 0.5) / 5, 0) for n in range(5)]
                backing = round(site.gap_behind(head, frame.out) / 0.2)
                glare = site.glazed(frame.rect(s, 0, bw, 0.3))
                centre = round(abs(s + bw / 2 - frame.along / 2), 2)
                for chosen in _subsets(tables):
                    items = [bed, *chosen]
                    if rooms._blocks_route(items, protected, level["height"]):
                        continue
                    key = (
                        site.crowded(items),
                        backing,
                        -len(strips),
                        -len(chosen),
                        glare,
                        centre,
                        side,
                        round(s, 3),
                    )
                    options.append((key, items, strips))
        options.sort(key=lambda option: option[0])
        for _, items, strips in options[:BED_TRIES]:
            if site.connected(items, strips):
                return _copy(items)
    return []


def _dining(length, depth, per_side, ends, turned):
    cw, cd, cg = CHAIR
    left = cd + cg if ends else 0.0
    fw, fd = 2 * left + length, 2 * (cd + cg) + depth
    layout = [("table", left, cd + cg, length, depth, 0)]
    for n in range(per_side):
        u = left + length * (n + 0.5) / per_side - cw / 2
        layout.append(("chair", u, 0.0, cw, cd, 0))
        layout.append(("chair", u, fd - cd, cw, cd, 180))
    if ends:
        v = cd + cg + depth / 2 - cw / 2
        layout.append(("chair", 0.0, v, cd, cw, 270))
        layout.append(("chair", fw - cd, v, cd, cw, 90))
    if turned:
        swap = {0: 270, 180: 90, 270: 0, 90: 180}
        layout = [
            (kind, v, u, d, w, 90 if kind == "table" else swap[angle])
            for kind, u, v, w, d, angle in layout
        ]
        fw, fd = fd, fw
    return (fw, fd), layout


def side_dining(level, rects, protected, seeds, kitchens=()):
    """Return a dining group beside an existing sofa and TV, or [].

    The group keeps an aisle to other furniture and to the room's connections,
    stays clear of true walls, doors and low glazing, and leaves every
    connection walkable.
    """
    rects = [tuple(rect) for rect in rects]

    def within(item):
        x, y, w, d = item["rect"]
        cx, cy = x + w / 2, y + d / 2
        return any(rx <= cx <= rx + rw and ry <= cy <= ry + rd for rx, ry, rw, rd in rects)

    present = {item["kind"] for item in level["items"] if within(item)}
    if not {"sofa", "tv"} <= present or present & {"table", "island", "bed", "single"}:
        return []
    if len(level["items"]) + 7 > 400:
        return []
    seeds = list(seeds)
    site = _Site(level, rects, seeds)
    if not site.anchors:
        return []
    every = [item["rect"] for item in level["items"]]
    portals = [point for _, point in seeds]
    x0, y0, w0, d0 = site.box
    options = []
    for rank, spec in enumerate(TABLES):
        for turned in (False, True):
            (fw, fd), layout = _dining(*spec, turned)
            for gx in _steps(x0, x0 + w0 - fw, 0.1):
                for gy in _steps(y0, y0 + d0 - fd, 0.1):
                    foot = (gx, gy, fw, fd)
                    if not site.inside(foot) or any(_overlap(foot, r) for r in every):
                        continue
                    clear = min((_gap(foot, r) for r in site.solids), default=9.0)
                    calm = min((_point_gap(foot, p) for p in portals), default=9.0)
                    if clear < AISLE or calm < PORTAL:
                        continue
                    items = [
                        {
                            "kind": kind,
                            "rotation": angle,
                            "rect": [round(gx + u, 6), round(gy + v, 6), w, d],
                        }
                        for kind, u, v, w, d, angle in layout
                    ]
                    if not all(
                        site.solid(
                            item["rect"], gap=CHAIR_GAP if item["kind"] == "chair" else WALL_GAP
                        )
                        for item in items
                    ):
                        continue
                    if rooms._blocks_route(items, protected, level["height"]):
                        continue
                    centre = (gx + fw / 2, gy + fd / 2)
                    near = min((_point_gap(k, centre) for k in kitchens), default=0.0)
                    key = (
                        rank,
                        -round(min(clear, 1.0) / 0.25),
                        -round(min(calm, 3.0) / 0.5),
                        round(near),
                        round(gy, 2),
                        round(gx, 2),
                    )
                    options.append((key, items, foot))
    options.sort(key=lambda option: option[0])
    for _, items, (x, y, w, d) in options[:DINING_TRIES]:
        if site.connected(items, [(x - 0.5, y - 0.5, w + 1.0, d + 1.0)]):
            return _copy(items)
    return []
