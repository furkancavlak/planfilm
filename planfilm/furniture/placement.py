"""Find what is wrong with a furnished floor without drawing it. Pure data, no Blender.

``faults(level, items, records)`` looks at every piece of a set that lays its own rooms
(``arrange.py``) and says what a visitor would trip over or laugh at: pieces inside each
other or inside a wall, a piece before a door or a window, a way that is too narrow, a piece
that hangs in the air, looks at a wall or stands with its back to the room, and an empty
room. The arranger asks the same rules before it puts a piece down, so a finished floor has
no faults; the checker is there for every plan nobody has looked at.

A piece is an item of the plan with a few more keys::

    model   record name        z      bottom above the floor (0)
    tall    its height         yaw    turn in degrees when it is not a quarter turn
    group   what it belongs to: a chair to its table, a lamp to its nightstand

A record (``models/<id>.json``) says how a piece is used: ``back`` stands with its back to a
wall, ``body`` height of the solid part (a tap or a vase above it may stand before a window),
``top`` height of the surface other things lie on, ``mount`` floor, wall or ceiling.
Lengths are metres, x to the right and y down the drawing, as in the plan.
"""

import math
from typing import NamedTuple

FRONT = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}
FLAT = ("rug",)
# Floor kept free before an opening, on both sides, and before the front door.
DOOR, ENTRY = 0.6, 0.9
# Narrowest way a person walks through a furnished room.
WALK = 0.56
EASY = 0.7  # a comfortable way: wished for when two places are equally good, never asked
STEP = 0.1
HEAD = 1.95  # what hangs higher is walked under
TOUCH = 0.015
WINDOW = 0.12  # a solid part may rise this much above the sill
# Rooms that must not stay empty, with the smallest floor (m2) this is asked of.
LIVED = {"living": 4, "dining": 4, "kitchen": 2.5, "bedroom": 4, "bath": 1.6, "study": 4, "play": 4}
SOLID_BACK = 0.12


class Fault(NamedTuple):
    kind: str  # overlap, wall, outside, door, window, float, back, front, way, reach, empty
    index: int | None  # the item, or None for a room
    text: str


def corners(item):
    """Footprint corners of a piece, turned as it stands."""
    x, y, w, d = item["rect"]
    yaw, turn = item.get("yaw"), item.get("rotation", 0)
    if yaw is None or abs(yaw - turn) < 0.01:
        return [(x, y), (x + w, y), (x + w, y + d), (x, y + d)]
    if turn % 180:
        w, d = d, w
    cx, cy = x + item["rect"][2] / 2, y + item["rect"][3] / 2
    a = math.radians(yaw)
    c, s = math.cos(a), math.sin(a)
    return [(cx + u * c - v * s, cy + u * s + v * c) for u, v in
            ((-w / 2, -d / 2), (w / 2, -d / 2), (w / 2, d / 2), (-w / 2, d / 2))]


def box(points):
    xs, ys = zip(*points)
    return min(xs), min(ys), max(xs), max(ys)


def depth(a, b):
    """How far two convex footprints reach into each other; negative when they are apart."""
    best = 9.0
    for shape in (a, b):
        for i, (x, y) in enumerate(shape):
            u, v = shape[(i + 1) % len(shape)]
            length = math.hypot(u - x, v - y)
            if length < 1e-9:
                continue
            nx, ny = (v - y) / length, (x - u) / length
            pa, pb = [nx * p + ny * q for p, q in a], [nx * p + ny * q for p, q in b]
            best = min(best, min(max(pa), max(pb)) - max(min(pa), min(pb)))
            if best < -0.5:
                return best
    return best


def rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def distance(x, y, shape):
    """From a point to a convex footprint; 0 inside it."""
    inside, best = True, 9e9
    turn = 0
    for i, (ax, ay) in enumerate(shape):
        bx, by = shape[(i + 1) % len(shape)]
        ux, uy = bx - ax, by - ay
        cross = ux * (y - ay) - uy * (x - ax)
        if cross * turn < 0:
            inside = False
        turn = turn or cross
        t = max(0.0, min(1.0, ((x - ax) * ux + (y - ay) * uy) / (ux * ux + uy * uy or 1)))
        best = min(best, math.hypot(ax + t * ux - x, ay + t * uy - y))
    return 0.0 if inside else best


class Opening(NamedTuple):
    kind: str
    wall: int
    flat: bool  # in a wall along x
    line: float  # middle of the wall
    thick: float
    low: float
    high: float
    sill: float
    top: float
    slant: tuple | None = None  # (x, y, ux, uy) of its middle and direction in a wall that runs askew

    def strip(self, deep, inset=0.0):
        """Footprint of the opening reaching ``deep`` to both sides of the wall's middle line."""
        half = (self.high - self.low) / 2 - inset
        if self.slant:
            return quad(*self.slant, half, deep)
        a, b = self.low + inset, self.high - inset
        return rect(a, self.line - deep, b, self.line + deep) if self.flat else rect(self.line - deep, a, self.line + deep, b)

    def off(self, out):
        """Point ``out`` metres off the middle of the opening, square to the wall."""
        if self.slant:
            x, y, ux, uy = self.slant
            return x - uy * out, y + ux * out
        middle = (self.low + self.high) / 2
        return (middle, self.line + out) if self.flat else (self.line + out, middle)


def askew(wall):
    """True for a wall that runs neither along x nor along y."""
    x1, y1, x2, y2 = wall[:4]
    return min(abs(x2 - x1), abs(y2 - y1)) > 0.03


def quad(x, y, ux, uy, half, deep):
    """Footprint about (x, y), ``half`` to each side along (ux, uy) and ``deep`` across it."""
    return [(x + ux * a - uy * b, y + uy * a + ux * b) for a, b in ((-half, -deep), (half, -deep), (half, deep), (-half, deep))]


def straight(shape):
    (x0, y0), (x1, y1) = shape[:2]
    return min(abs(x1 - x0), abs(y1 - y0)) < 1e-6


def reach(px, py, fx, fy, shape):
    """(near, far) of a ray through a convex footprint, or None when it misses."""
    near, far = -9e9, 9e9
    cx, cy = sum(p[0] for p in shape) / len(shape), sum(p[1] for p in shape) / len(shape)
    for i, (x, y) in enumerate(shape):
        u, v = shape[(i + 1) % len(shape)]
        nx, ny = v - y, x - u
        if nx * (cx - x) + ny * (cy - y) > 0:
            nx, ny = -nx, -ny
        gap, speed = nx * (px - x) + ny * (py - y), nx * fx + ny * fy
        if abs(speed) < 1e-12:
            if gap > 1e-6:
                return None
        elif speed < 0:
            near = max(near, -gap / speed)
        else:
            far = min(far, -gap / speed)
    return (near, far) if near <= far else None


def openings(level):
    out = []
    for o in level.get("openings", []):
        x1, y1, x2, y2, t = level["walls"][o["wall"]]
        flat = abs(y2 - y1) < abs(x2 - x1)
        start, end = (x1, x2) if flat else (y1, y2)
        middle = start + o["offset"] * (1 if end >= start else -1)
        window = o["kind"] == "window"
        sill = o.get("sill", 0.86 if window else 0.0)
        if askew((x1, y1, x2, y2)):
            long = math.hypot(x2 - x1, y2 - y1)
            ux, uy = (x2 - x1) / long, (y2 - y1) / long
            x, y = x1 + ux * o["offset"], y1 + uy * o["offset"]
            half = o["width"] / 2
            out.append(Opening(o["kind"], o["wall"], flat, y if flat else x, t, (x if flat else y) - half, (x if flat else y) + half,
                               sill, sill + o.get("height", 1.38 if window else 2.18), (x, y, ux, uy)))
            continue
        out.append(Opening(o["kind"], o["wall"], flat, (y1 + y2) / 2 if flat else (x1 + x2) / 2, t,
                           middle - o["width"] / 2, middle + o["width"] / 2,
                           sill, sill + o.get("height", 1.38 if window else 2.18)))
    return out


def walls(level):
    """Solid wall pieces as footprints, doors and passages left out."""
    holes = {}
    for o in openings(level):
        if o.kind != "window":
            if o.slant:
                at = math.dist(o.slant[:2], level["walls"][o.wall][:2])
                holes.setdefault(o.wall, []).append((at - (o.high - o.low) / 2, at + (o.high - o.low) / 2))
            else:
                holes.setdefault(o.wall, []).append((o.low, o.high))
    out = []
    for index, (x1, y1, x2, y2, t) in enumerate(level["walls"]):
        if askew((x1, y1, x2, y2)):
            long, cursor = math.hypot(x2 - x1, y2 - y1), 0.0
            ux, uy = (x2 - x1) / long, (y2 - y1) / long
            for a, b in sorted(holes.get(index, [])) + [(long, long)]:
                if a - cursor > 0.01:
                    m = (a + cursor) / 2
                    out.append(quad(x1 + ux * m, y1 + uy * m, ux, uy, (a - cursor) / 2, t / 2))
                cursor = max(cursor, b)
            continue
        flat = abs(y2 - y1) < abs(x2 - x1)
        low, high = sorted((x1, x2) if flat else (y1, y2))
        line, cursor = (y1 + y2) / 2 if flat else (x1 + x2) / 2, low
        for a, b in sorted(holes.get(index, [])) + [(high, high)]:
            if a - cursor > 0.01:
                span = (cursor, line - t / 2, a, line + t / 2) if flat else (line - t / 2, cursor, line + t / 2, a)
                out.append(rect(*span))
            cursor = max(cursor, b)
    return out


def outer(level, o):
    """True when an opening leads outside: no room on one of its sides."""
    return any(room_at(level, *o.off(s * 0.35)) is None for s in (-1, 1))


def zones(level):
    """(footprint, opening) of the floor that stays free before every door and passage."""
    for o in openings(level):
        if o.kind == "window":
            continue
        deep = (ENTRY if outer(level, o) else DOOR) + o.thick / 2
        yield o.strip(deep, 0.02), o


def room_at(level, x, y):
    for i, r in enumerate(level["rooms"]):
        u, v, w, d = r["rect"]
        if u <= x <= u + w and v <= y <= v + d:
            return i
    return None


def middle(item):
    x, y, w, d = item["rect"]
    return x + w / 2, y + d / 2


def height(item, record):
    return item.get("tall") or (record or {}).get("size_m", (0, 0, 0.8))[2]


def facing(item):
    a = math.radians(item.get("yaw", item.get("rotation", 0)))
    return -math.sin(a), math.cos(a)


class Floor:
    """The still parts of a floor, worked out once, and the rules for one piece in it."""

    def __init__(self, level, records, walk=WALK):
        self.level, self.records, self.walk = level, records, walk
        self.walls = walls(level)
        self.lines = walls({**level, "openings": []})
        self.slants = [shape for shape in self.lines if not straight(shape)]
        self.zones = list(zones(level))
        self.windows = [o for o in openings(level) if o.kind == "window"]
        self.grid = None

    def record(self, item):
        return self.records.get(item.get("model")) or {}

    def span(self, item):
        """(bottom, top) of a piece above the floor."""
        z = item.get("z", 0.0)
        return z, z + height(item, self.record(item))

    # -- one piece -----------------------------------------------------------

    def alone(self, item):
        """Faults of a piece that do not depend on the other pieces: (kind, text)."""
        shape, record = corners(item), self.record(item)
        low, high = self.span(item)
        x0, y0, x1, y1 = box(shape)
        if item["kind"] in FLAT:
            for wall in self.lines:  # a rug does not lie across a doorway either
                if depth(shape, wall) > 0.03:
                    yield "wall", "halı duvarın içinde"
                    break
            return
        cx, cy = middle(item)
        room = room_at(self.level, cx, cy)
        if room is None:
            yield "outside", "evin dışında"
            return
        if self.slants:  # behind a slanted wall a room's rectangle still counts as the room
            x, y, w, d = self.level["rooms"][room]["rect"]
            away = math.hypot(cx - x - w / 2, cy - y - d / 2)
            if away > 0.01:
                step = (cx - x - w / 2) / away, (cy - y - d / 2) / away
                for wall in self.slants:
                    hit = reach(x + w / 2, y + d / 2, *step, wall)
                    if hit and hit[1] > 0 and hit[0] < away:
                        yield "outside", "evin dışında"
                        return
        if low < HEAD:
            for wall in self.walls:
                if depth(shape, wall) > TOUCH:
                    yield "wall", "duvarın içinde"
                    break
            for zone, o in self.zones:
                if low < o.top and depth(shape, zone) > TOUCH:
                    yield "door", "kapının önünde"
                    break
        solid = low + (item.get("body") or record.get("body") or high - low)
        for o in self.windows:
            if solid <= o.sill + WINDOW or low >= o.top:
                continue
            if o.slant:
                if depth(shape, o.strip(o.thick / 2 + 0.3)) > 0.04:
                    yield "window", "pencerenin önünde"
                    break
                continue
            along = (x0, x1) if o.flat else (y0, y1)
            across = (y0, y1) if o.flat else (x0, x1)
            near = min(abs(across[0] - o.line), abs(across[1] - o.line)) - o.thick / 2
            if min(along[1], o.high) - max(along[0], o.low) > 0.04 and near < 0.3:
                yield "window", "pencerenin önünde"
                break
        if record.get("back") or record.get("mount") == "wall":
            if self.behind(item) > item.get("gap", record.get("gap", SOLID_BACK)):
                yield "back", "sırtı duvarda değil"
        if low < 0.05 and record.get("front", 0):
            if self.ahead(item) < record["front"]:
                yield "front", "önü duvara bakıyor"

    def behind(self, item):
        """Gap between the back of a piece and the nearest wall behind it."""
        return self._ray(item, -1)

    def ahead(self, item):
        """Free length before the front of a piece, up to a wall."""
        return self._ray(item, 1)

    def _ray(self, item, sign):
        turn = item.get("rotation", 0) % 360
        fx, fy = FRONT.get(turn, (0, 1))
        fx, fy = fx * sign, fy * sign
        x, y, w, d = item["rect"]
        cx, cy = x + w / 2, y + d / 2
        half = (w if fx else d) / 2
        best = 9.0
        for off in (-0.3, 0.3):
            px, py = cx + fx * half + (0 if fx else off * w), cy + fy * half + (0 if fy else off * d)
            hit = 9.0
            for wall in self.walls:
                x0, y0, x1, y1 = box(wall)
                if not straight(wall):
                    crossing = reach(px, py, fx, fy, wall)
                    if not crossing:
                        continue
                    near, far = crossing
                elif fx and y0 - 1e-6 <= py <= y1 + 1e-6:
                    near = (x0 - px) if fx > 0 else (px - x1)
                    far = (x1 - px) if fx > 0 else (px - x0)
                elif fy and x0 - 1e-6 <= px <= x1 + 1e-6:
                    near = (y0 - py) if fy > 0 else (py - y1)
                    far = (y1 - py) if fy > 0 else (py - y0)
                else:
                    continue
                if far > 0:
                    hit = min(hit, max(0.0, near))
            best = min(best, hit) if sign > 0 else (hit if off < 0 else max(best, hit))
        return best

    # -- two pieces ----------------------------------------------------------

    def clash(self, a, b, gap=0.0):
        """True when two pieces are inside each other, or closer than ``gap``."""
        if (a["kind"] in FLAT) != (b["kind"] in FLAT):
            return False
        (a0, a1), (b0, b1) = self.span(a), self.span(b)
        if a["kind"] not in FLAT and (min(a1, b1) - max(a0, b0) < 0.012):
            return False
        if a["kind"] not in FLAT and gap <= 0 and (self._tucked(a, b) or self._seated(a, b)):
            return False
        limit = TOUCH if gap <= 0 else -gap
        if a.get("group") is not None and a.get("group") == b.get("group"):
            rims = [self.record(p).get("counter") for p in (a, b)]
            if all(rims):  # units under one worktop: their feet may stand in each other
                limit = TOUCH + max(map(sum, (r[1:] for r in rims)))
        return depth(corners(a), corners(b)) > limit

    def _seated(self, a, b):
        """A small piece on the seat of a sofa, clear of its arms and its back."""
        for small, sofa in ((a, b), (b, a)):
            seat, top = self.seat(sofa), sofa.get("top") or self.record(sofa).get("top")
            if seat and top and abs(sofa.get("z", 0.0) + top - small.get("z", 0.0)) < 0.035:
                return all(distance(x, y, seat) < TOUCH for x, y in corners(small))
        return False

    def seat(self, item):
        """Corners of the soft part of a sofa, between its arms and before its back, or None."""
        record = self.record(item)
        if not record.get("seat"):
            return None
        arm, back = (v * item.get("scale", 1) for v in record["seat"])
        x, y, w, d = item["rect"]
        fx, fy = FRONT[item.get("rotation", 0) % 360]
        side = (arm, 0) if fy else (0, arm)
        return rect(x + side[0] + back * (fx > 0), y + side[1] + back * (fy > 0),
                    x + w - side[0] - back * (fx < 0), y + d - side[1] - back * (fy < 0))

    def _tucked(self, a, b):
        """A chair pushed under its own table."""
        for chair, table in ((a, b), (b, a)):
            if chair["kind"] == "chair" and table["kind"] in ("table", "desk", "island") and (
                chair.get("group") is not None and chair.get("group") == table.get("group")
            ):
                return distance(*middle(chair), corners(table)) > 0.05
        return False

    def carried(self, item, items):
        """True when a raised piece lies on another one, hangs on a wall or from the ceiling."""
        z = item.get("z", 0.0)
        mount = item.get("mount") or self.record(item).get("mount", "floor")
        if z < 0.03 or mount == "ceiling":
            return True
        if mount == "wall":
            return True  # its back is checked in alone()
        cx, cy = middle(item)
        for other in items:
            top = other.get("top") or self.record(other).get("top")
            if other is not item and top is not None and abs(other.get("z", 0.0) + top - z) < 0.035:
                if distance(cx, cy, corners(other)) == 0:
                    return True
        return False

    # -- the way through -----------------------------------------------------

    def _cells(self):
        """Grid of the floor that is walkable when it is empty."""
        if self.grid is None:
            rects = [r["rect"] for r in self.level["rooms"] if r["kind"] != "stairs"]
            x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
            nx = int((max(r[0] + r[2] for r in rects) - x0) / STEP) + 1
            ny = int((max(r[1] + r[3] for r in rects) - y0) / STEP) + 1
            free = set()
            for u, v, w, d in rects:
                for i in range(max(0, int((u - x0) / STEP)), min(nx, int((u + w - x0) / STEP) + 1)):
                    for j in range(max(0, int((v - y0) / STEP)), min(ny, int((v + d - y0) / STEP) + 1)):
                        free.add((i, j))
            # A doorway narrower than the usual way is still a way.
            for wall in self.walls:
                free -= self._near(wall, self.walk / 2 - 0.03, x0, y0)
            for zone, o in self.zones:
                line = o.strip(o.thick / 2 + self.walk / 2 + STEP, (o.high - o.low) / 2 - 0.01)
                free |= {c for c in self._near(line, STEP * 0.75, x0, y0)
                         if room_at(self.level, x0 + c[0] * STEP, y0 + c[1] * STEP) is not None}
            # Only the furniture changes between trials. Number the walkable cells once
            # so that each step of a search uses list indices instead of coordinate pairs.
            index = {cell: n for n, cell in enumerate(free)}
            self._index = index
            self._neighbors = [
                tuple(index[q] for q in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)) if q in index)
                for i, j in index
            ]
            self._doors = list(self._door_cells(x0, y0))
            self.grid = free, x0, y0
        return self.grid

    @staticmethod
    def _near(shape, reach, x0, y0):
        """Grid cells closer than ``reach`` to a footprint."""
        a, b, c, d = box(shape)
        out = set()
        for i in range(math.floor((a - reach - x0) / STEP), math.ceil((c + reach - x0) / STEP) + 1):
            for j in range(math.floor((b - reach - y0) / STEP), math.ceil((d + reach - y0) / STEP) + 1):
                if distance(x0 + i * STEP, y0 + j * STEP, shape) < reach:
                    out.add((i, j))
        return out

    def blocks(self, item):
        """Cells a person cannot stand on because of a piece."""
        low, high = self.span(item)
        if item["kind"] in FLAT or low > HEAD or high < 0.05:
            return set()
        _, x0, y0 = self._cells()
        return self._near(corners(item), self.walk / 2 - 0.02, x0, y0)

    def _door_cells(self, x0, y0):
        """The room and nearby cell indices on each indoor side of a door or passage."""
        for _, opening in self.zones:
            for sign in (-1, 1):
                point = opening.off(sign * (opening.thick / 2 + self.walk / 2))
                room = room_at(self.level, *point)
                if room is not None:
                    yield room, [self._index[c] for c in self._around(point, x0, y0) if c in self._index]

    def _components(self, taken):
        """Label each connected part of the floor by the index of its first cell."""
        neighbors = self._neighbors
        labels = [None] * len(neighbors)  # unvisited
        for cell in taken:
            n = self._index.get(cell)
            if n is not None:
                labels[n] = -1  # blocked
        for start, label in enumerate(labels):
            if label is not None:
                continue
            labels[start] = start
            stack = [start]
            while stack:
                for q in neighbors[stack.pop()]:
                    if labels[q] is None:
                        labels[q] = start
                        stack.append(q)
        return labels

    @property
    def parts(self):
        """The last search by coordinate, built only when inspecting the whole floor."""
        return {cell: label for cell, label in zip(self._index, self._labels) if label != -1}

    def ways(self, taken):
        """Faults of the ways when the cells in ``taken`` are blocked: (kind, room, text)."""
        self._cells()
        labels = self._labels = self._components(taken)
        found = set()
        for room, nearby in self._doors:
            cells = {labels[i] for i in nearby if labels[i] != -1}
            if not cells:
                yield "way", room, "kapıdan geçilmiyor"
            found.update(cells)
        self.ways_found = found
        if len(found) > 1:
            yield "way", None, "kapılar arasında yol kapalı"

    @staticmethod
    def _around(p, x0, y0):
        i, j = round((p[0] - x0) / STEP), round((p[1] - y0) / STEP)
        return [(i + a, j + b) for a in (-1, 0, 1) for b in (-1, 0, 1)]

    def reached(self, item):
        """After ``ways``: True when a person gets to the front (or a side) of a piece."""
        fx, fy = FRONT.get(item.get("rotation", 0) % 360, (0, 1))
        x, y, w, d = item["rect"]
        cx, cy = x + w / 2, y + d / 2
        _, x0, y0 = self._cells()
        ahead = self.walk / 2 + 0.05
        spots = [(cx + fx * (w / 2 + ahead) + fy * q * w / 2, cy + fy * (d / 2 + ahead) + fx * q * d / 2) for q in (-0.7, 0, 0.7)]
        if item["kind"] in ("bed", "single", "sofa"):
            for s in (-1, 1):
                for q in (-0.3, 0, 0.3):
                    spots.append((cx + fy * s * (w / 2 + ahead) + fx * q * w, cy + fx * s * (d / 2 + ahead) + fy * q * d))
        return any((i := self._index.get(c)) is not None and self._labels[i] in self.ways_found
                   for p in spots for c in self._around(p, x0, y0))


def astray(item, points, slack=0.02):
    """How a built piece differs from its place in the plan, or None.

    ``points`` are the corners of its box in the scene as (x, y, z) in plan metres."""
    turn = math.radians(item.get("yaw", item.get("rotation", 0)))
    cx, cy = middle(item)
    c, s = math.cos(turn), math.sin(turn)
    own = [((x - cx) * c + (y - cy) * s, (y - cy) * c - (x - cx) * s, z) for x, y, z in points]
    w, d = item["rect"][2:]
    if item.get("rotation", 0) % 180:
        w, d = d, w
    z = item.get("z", 0.0)
    want = (-w / 2, w / 2), (-d / 2, d / 2), (z, z + item["tall"])
    off = max(max(abs(min(p[k] for p in own) - low), abs(max(p[k] for p in own) - high)) for k, (low, high) in enumerate(want))
    return f"plandaki yerinden ya da ölçüsünden {round(off * 100)} cm farklı" if off > slack else None


def faults(level, items=None, records=None):
    """Every ``Fault`` of a furnished floor; an empty list means it is fine."""
    items = level.get("items", []) if items is None else items
    ours = [(i, it) for i, it in enumerate(items) if it.get("model") or it["kind"] in FLAT or it.get("placed")]
    floor, out = Floor(level, records or {}), []

    def name(item):
        return floor.record(item).get("name") or item["kind"]

    taken = set()
    for i, item in enumerate(items):
        if item["kind"] != "stairs":
            taken |= floor.blocks(item)
    for i, item in ours:
        out += [Fault(kind, i, f"{name(item)} {text}") for kind, text in floor.alone(item)]
        if item["kind"] not in FLAT and not floor.carried(item, items):
            out.append(Fault("float", i, f"{name(item)} havada duruyor"))
        for j, other in enumerate(items):
            if j != i and (j > i or not (other.get("model") or other["kind"] in FLAT or other.get("placed"))):
                if floor.clash(item, other):
                    out.append(Fault("overlap", i, f"{name(item)} ile {name(other)} iç içe"))
        target = item.get("faces")
        if target:
            fx, fy = facing(item)
            cx, cy = middle(item)
            dx, dy = target[0] - cx, target[1] - cy
            if fx * dx + fy * dy < 0.5 * math.hypot(dx, dy):
                out.append(Fault("front", i, f"{name(item)} yanlış yöne bakıyor"))
    ways = list(floor.ways(taken))
    out += [Fault(kind, None, text) for kind, _, text in ways]
    for i, item in ours:
        if floor.record(item).get("use") and item.get("z", 0) < 0.05 and not floor.reached(item):
            out.append(Fault("reach", i, f"{name(item)} önüne varılmıyor"))
    for room in level["rooms"]:
        x, y, w, d = room["rect"]
        if w * d >= LIVED.get(room["kind"], 1e9) and not any(
            it["kind"] not in FLAT and x <= middle(it)[0] <= x + w and y <= middle(it)[1] <= y + d for it in items
        ):
            out.append(Fault("empty", None, f"{room.get('name') or room['kind']} boş"))
    return out
