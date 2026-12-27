"""A place for a narrow stair between two storeys, where the drawing shows one.

Many houses have a single narrow flight along a wall or round a corner, and often neither
drawing closes it off as a room. ``find`` looks round the drawn stair for a flight that a
person could climb: clear of walls and doors, with headroom, a free foot below, a free head
above, and no room cut off on either storey. ``lay`` puts it in and cuts the rooms round it.
"""

import json
import math
from functools import lru_cache
from itertools import groupby, product

import cv2
import numpy as np

from planfilm.shared.rects import subtract

from . import rooms as furnishing

RISER = 0.195  # highest step (m)
GOINGS = (0.24, 0.22, 0.205)  # depth of a step (m), the most comfortable first
WIDTHS = (1.0, 0.9, 0.82, 0.75)
HEADROOM = 1.88  # above every step, below the upper floor
DOORWAY = 1.95  # below the flight where a door opens under it
SLAB = 0.2  # upper floor with the ceiling under it
LANDING = 0.75  # free floor at the foot and at the head
GRID = 0.05
BELOW = ("hall", "stairs", "living", "dining", "other")
ABOVE = ("hall", "stairs", "other")


def _overlap(a, b, least=1e-6):
    return (
        min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0]) > least
        and min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) > least
    )


def _shared(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    d = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0, w) * max(0, d)


class _Storey:
    """Walls, doors and the walkable floor of one storey."""

    def __init__(self, level, upper):
        self.level = level
        self.walls = [
            (x + 0.03, y + 0.03, w - 0.06, d - 0.06)
            for x, y, w, d in furnishing._wall_footprints(
                # The nib a wall leaves at a doorway is no obstacle to a flight beside it.
                w for w in level["walls"] if max(abs(w[2] - w[0]), abs(w[3] - w[1])) > 0.15
            )
        ]
        self.rooms = [r for r in level["rooms"] if r["kind"] != "terrace"]
        rects = [r["rect"] for r in self.rooms]
        self.x0, self.y0 = min(r[0] for r in rects), min(r[1] for r in rects)
        self.shape = (
            math.ceil((max(r[1] + r[3] for r in rects) - self.y0) / GRID) + 1,
            math.ceil((max(r[0] + r[2] for r in rects) - self.x0) / GRID) + 1,
        )
        # A way out of an upper storey, without a terrace behind it, needs no approach.
        self.doors = [
            rect
            for rect, opening in zip(
                furnishing._door_clearances(level, 0.03),
                (o for o in level["openings"] if o["kind"] != "window"),
            )
            if not (upper and None in self.beside(opening))
        ]
        free = np.zeros(self.shape, np.uint8)
        for rect in rects:
            self._fill(free, rect, 1)
        for rect in self.walls:
            self._fill(free, rect, 0)
        for opening in level["openings"]:
            if opening["kind"] != "window" and opening["wall"] not in level.get("parapets", []):
                self._fill(free, self._gap(opening), 1)
        self.free = free

    def _gap(self, opening):
        x, y, u, v, t = self.level["walls"][opening["wall"]]
        scale = opening["offset"] / math.hypot(u - x, v - y)
        cx, cy = x + (u - x) * scale, y + (v - y) * scale
        half, deep = opening["width"] / 2, t / 2 + GRID
        w, d = (half, deep) if abs(u - x) > abs(v - y) else (deep, half)
        return cx - w, cy - d, 2 * w, 2 * d

    def approach(self, opening, deep=0.5):
        """The opening with some floor on both sides of its wall."""
        x, y, w, d = self._gap(opening)
        wall = self.level["walls"][opening["wall"]]
        if abs(wall[2] - wall[0]) > 1e-6:
            return x, y - deep, w, d + 2 * deep
        return x - deep, y, w + 2 * deep, d

    def beside(self, opening):
        """The rooms on the two sides of an opening; None is outside."""
        x, y, w, d = self.approach(opening, 0.2)
        wall = self.level["walls"][opening["wall"]]
        if abs(wall[2] - wall[0]) > 1e-6:
            return self.room(x + w / 2, y), self.room(x + w / 2, y + d)
        return self.room(x, y + d / 2), self.room(x + w, y + d / 2)

    def room(self, x, y):
        for room in self.level["rooms"]:
            u, v, w, d = room["rect"]
            if u <= x <= u + w and v <= y <= v + d:
                return room
        return None

    def _fill(self, grid, rect, value):
        x, y, w, d = rect
        a, b = round((x - self.x0) / GRID), round((y - self.y0) / GRID)
        c, e = round((x + w - self.x0) / GRID), round((y + d - self.y0) / GRID)
        grid[max(0, b) : max(0, e), max(0, a) : max(0, c)] = value

    def reached(self, start, blocked=None):
        """The rooms a person can walk to from a rectangle, by position in ``rooms``."""
        free = self.free
        if blocked:
            free = free.copy()
            for rect in blocked:
                self._fill(free, rect, 0)
        body = cv2.erode(free, np.ones((9, 9), np.uint8), borderValue=0)
        _, labels = cv2.connectedComponents(body, connectivity=4)
        mark = np.zeros(self.shape, np.uint8)
        self._fill(mark, start, 1)
        ours = set(np.unique(labels[(mark > 0) & (body > 0)])) - {0}
        inside = np.isin(labels, list(ours)) if ours else np.zeros(self.shape, bool)
        found = set()
        for i, room in enumerate(self.rooms):
            x, y, w, d = room["rect"]
            mark[:] = 0
            self._fill(mark, (x + 0.1, y + 0.1, max(0.05, w - 0.2), max(0.05, d - 0.2)), 1)
            if (inside & (mark > 0)).any():
                found.add(i)
        return found


def _evidence(lower, upper):
    """Where either drawing shows a stair: a room for it, or its treads in another room."""
    return [
        tuple(rect) for level in (lower, upper)
        for rect in (
            *(r["rect"] for r in level["rooms"] if r["kind"] == "stairs"),
            *level.get("treads", ()),
        )
    ]


def _within(rect, allowed):
    """Whether a rectangle lies in the allowed ones, but for a hair."""
    left = sum(w * d for *_, w, d in subtract(rect, allowed))
    return left <= 0.03 * rect[2] * rect[3]


class _Shape:
    """One or two flights with a landing in the corner between them, as rectangles of the plan."""

    def __init__(self, start, turn, width, counts, going, steps, second=0):
        # ``start`` is the corner landing for two flights, or the low corner of the only one.
        self.width, self.counts, self.going, self.steps = width, counts, going, steps
        self.items = []  # (rect, rotation, first riser, risers)
        if second:
            square = start
            low = self._flight(self._before(square, turn, counts[0] * going), turn, 0, counts[0])
            self.square = square
            after = (turn + second) % 360
            self._flight(self._beyond(square, after, counts[1] * going), after, *counts)
            self.first = low
        else:
            self.square = None
            run = counts[0] * going
            size = (width, run) if turn % 180 == 0 else (run, width)
            self.first = self._flight((*start, *size), turn, 0, counts[0])
        last, turned = self.items[-1][:2]
        self.base = self._before(self.first, self.items[0][1], LANDING)
        self.head = self._beyond(last, turned, LANDING)

    @staticmethod
    def _beyond(rect, turn, reach):
        """The floor behind the back of a rectangle, where a flight turned so arrives."""
        x, y, w, d = rect
        return {
            0: (x, y - reach, w, reach), 180: (x, y + d, w, reach),
            90: (x + w, y, reach, d), 270: (x - reach, y, reach, d),
        }[turn]

    def _before(self, rect, turn, reach):
        return self._beyond(rect, (turn + 180) % 360, reach)

    def _flight(self, rect, turn, first, count):
        self.items.append((rect, turn, first, count))
        return rect

    def _span(self, rect, turn, start, end):
        """The part of a flight between two distances from its foot."""
        x, y, w, d = rect
        return {
            0: (x, y + d - end, w, end - start), 180: (x, y + start, w, end - start),
            90: (x + start, y, end - start, d), 270: (x + w - end, y, end - start, d),
        }[turn]

    def part(self, low, high):
        """The rectangles of the treads from ``low`` to ``high`` risers, joined by flight."""
        found = []
        for n, (rect, turn, first, count) in enumerate(self.items):
            a, b = max(low, first + 1) - first, min(high, first + count) - first
            square = n == 0 and self.square and low <= count <= high
            if a > b:
                if square:
                    found.append(self.square)
                continue
            deep = self.square[3 if turn % 180 == 0 else 2] if square else 0
            end = b * self.going + deep
            found.append(self._span(rect, turn, (a - 1) * self.going, end))
        return found


def _grown(rect, across, along):
    x, y, w, d = rect
    return x - across, y - along, w + 2 * across, d + 2 * along


def _edges(walls, spot, along_x):
    """Lines a flight can lean on: the faces of the walls and the sides of the drawn stair."""
    low, wide = (spot[0], spot[2]) if along_x else (spot[1], spot[3])
    edges = {(low, 1), (low + wide, -1)}
    for x, y, w, d in walls:
        face, size = (x, w) if along_x else (y, d)
        if size < 0.5:
            edges |= {(face + size, 1), (face, -1)}
    return edges


def _places(edges, width, low, high):
    """Positions of a strip that leans on an edge, with its middle between two bounds."""
    found = {round(e + 0.02 if side > 0 else e - 0.02 - width, 3) for e, side in edges}
    return sorted(p for p in found if low < p + width / 2 < high)


def _straight(walls, seen, steps):
    for spot in seen:
        for turn in (0, 180, 90, 270):
            upright = turn % 180 == 0
            low, wide = (spot[0], spot[2]) if upright else (spot[1], spot[3])
            start, long = (spot[1], spot[3]) if upright else (spot[0], spot[2])
            edges = _edges(walls, spot, upright)
            for width in WIDTHS:
                for across in _places(edges, width, low - 0.35, low + wide + 0.35):
                    for going in GOINGS:
                        for at in np.arange(start - going * steps + 0.4, start + long - 0.4, 0.02):
                            corner = (across, float(at)) if upright else (float(at), across)
                            yield _Shape(corner, turn, width, (steps,), going, steps)


def _cornered(walls, solid, seen, steps):
    """Two flights round a corner, with the landing in it."""
    corners = set()
    for spot in seen:
        x, y, w, d = spot
        across, along = _edges(walls, spot, True), _edges(walls, spot, False)
        for wide, deep in product(WIDTHS, WIDTHS):
            corners |= {
                (a, b, wide, deep)
                for a in _places(across, wide, x - 1.2, x + w + 1.2)
                for b in _places(along, deep, y - 1.2, y + d + 1.2)
            }
    least = 3 * GOINGS[-1]
    for corner in sorted(corners):
        # Sides of the corner with room for the shortest flight, by the way out of it.
        near = [wall for wall in solid if _overlap(wall, _grown(corner, least, least))]
        if any(_overlap(corner, wall) for wall in near):
            continue
        clear = {
            turn for turn in (0, 90, 180, 270)
            if not any(_overlap(_Shape._beyond(corner, turn, least), wall) for wall in near)
        }
        for turn, second in product((0, 90, 180, 270), (90, 270)):
            if not {(turn + 180) % 360, (turn + second) % 360} <= clear:
                continue
            for going, first in product(GOINGS[1:], range(3, steps - 2)):
                yield _Shape(corner, turn, sum(corner[2:]) / 2, (first, steps - first),
                             going, steps, second)


def _fits(shape, lower, upper, seen, blocked):
    """The parts of a flight that keep every rule but the ways through, or None."""
    rise = lower.level["height"] / shape.steps
    flights = shape.part(1, shape.steps)
    if any(_overlap(r, w) for w in lower.walls for r in (*flights, shape.base)):
        return None
    # The first tread that is too high to stand on below the upper floor opens the void.
    clear = math.floor((lower.level["height"] - SLAB - HEADROOM) / rise)
    void = shape.part(clear + 1, shape.steps)
    if any(_overlap(r, w) for w in upper.walls for r in (*void, shape.head)):
        return None
    wide = [_grown(s, 0.2, 0.2) for s in seen]
    roofed = [r["rect"] for r in upper.rooms]
    below = [r["rect"] for r in lower.rooms if r["kind"] in BELOW]
    above = [r["rect"] for r in upper.rooms if r["kind"] in ABOVE]
    halls = [r["rect"] for r in upper.rooms if r["kind"] in (*ABOVE, "living", "dining")]
    if not (
        all(_within(r, below) for r in (*flights, shape.base))
        and all(_within(r, above + wide) and _within(r, roofed) for r in void)
        and _within(shape.head, halls)
    ):
        return None
    # Below a door or a way in, the flight must be high enough to walk under.
    solid = shape.part(1, math.ceil((DOORWAY + SLAB) / rise) - 1)
    if any(_overlap(r, d) for d in (*lower.doors, *blocked) for r in solid):
        return None
    if any(_overlap(r, d) for d in upper.doors for r in void):
        return None
    for storey, parts in ((lower, (*flights, shape.base)), (upper, (*void, shape.head))):
        items = [i["rect"] for i in storey.level["items"] if i["kind"] != "rug"]
        if any(_overlap(r, i) for i in items for r in parts):
            return None
    return flights, void, solid


def find(lower_level, upper_level, blocked=()):
    """The best place for a flight, straight or round a corner, or None.

    ``blocked`` holds plan rectangles of the lower storey that must stay free, such as the
    way in from the front door.
    """
    seen = _evidence(lower_level, upper_level)
    if not seen:
        return None
    lower, upper = _Storey(lower_level, False), _Storey(upper_level, True)
    steps = math.ceil(lower_level["height"] / RISER)
    windows = [lower._gap(o) for o in lower_level["openings"] if o["kind"] == "window"]
    walls = lower.walls + upper.walls
    for shapes in (_straight(walls, seen, steps), _cornered(walls, lower.walls, seen, steps)):
        ranked = []
        for shape in shapes:
            whole = shape.part(1, steps)
            area = sum(w * d for *_, w, d in whole)
            proof = max(
                sum(_shared(r, s) for r in whole) / min(s[2] * s[3], area) for s in seen
            )
            if proof < 0.6:
                continue
            parts = _fits(shape, lower, upper, seen, blocked)
            if parts:
                hidden = sum(any(_shared(r, w) > 0 for r in parts[2]) for w in windows)
                drawn = sum(_shared(r, s) for r in whole for s in seen) / area
                # A flight stands against a wall of its own storey, not a hand away from it.
                leaning = sum(
                    any(_overlap(_grown(r, *((0.1, 0) if turn % 180 == 0 else (0, 0.1))), wall)
                        for wall in lower.walls)
                    for r, turn, *_ in shape.items
                )
                score = (
                    proof + drawn + 2 * shape.width + 4 * shape.going - 0.15 * hidden
                    + 0.3 * leaning / len(shape.items)
                )
                ranked.append((score, shape, *parts))
        ranked.sort(key=lambda c: (-c[0], c[1].first, c[1].head))
        whole = {}
        for _, shape, flights, void, solid in ranked[:60]:
            if all(
                _passable(storey, start, gone, whole)
                for storey, start, gone in (
                    (lower, shape.base, solid), (upper, shape.head, void),
                )
            ):
                return shape, flights, void
    return None


@lru_cache(maxsize=16)
def fits(pair):
    """Whether two storeys, as JSON, have a place for a narrow stair."""
    return find(*json.loads(pair)) is not None


def _passable(storey, start, gone, whole):
    """Whether every room that could be walked to still can be, with the stair in place."""
    key = storey, start
    if key not in whole:
        whole[key] = storey.reached(start)
    lost = {
        i for i, r in enumerate(storey.rooms)
        if r["kind"] == "stairs"
        or sum(_shared(r["rect"], g) for g in gone) > 0.4 * r["rect"][2] * r["rect"][3]
    }
    now = storey.reached(start, gone)
    return bool(now) and not whole[key] - now - lost


def _snapped(rect, level):
    """Grown to the lines of the walls beside it, as the rooms round it are drawn."""
    x, y, w, d = rect
    sides = [x, y, x + w, y + d]
    # A strip of floor shorter than a step behind either end would be no use to anybody.
    aside, ends = 0.16, 0.45
    for a, b, u, v, t in level["walls"]:
        if a == u and min(y + d, max(b, v)) - max(y, min(b, v)) > 0.3:
            for i, near in ((0, x), (2, x + w)):
                if abs(a - near) <= t / 2 + (aside if d > w else ends):
                    sides[i] = a
        if b == v and min(x + w, max(a, u)) - max(x, min(a, u)) > 0.3:
            for i, near in ((1, y), (3, y + d)):
                if abs(b - near) <= t / 2 + (ends if d > w else aside):
                    sides[i] = b
    return sides[0], sides[1], sides[2] - sides[0], sides[3] - sides[1]


def _carve(level, hole, landing=None):
    """Cut a stair room out of the rooms of a storey; what is left keeps its name."""
    others = [r for r in level["rooms"] if r["kind"] not in ("stairs", "terrace")]
    x, y, w, d = landing or hole
    beside = min(
        others,
        key=lambda r: (
            r["kind"] != "hall",
            math.dist(
                (min(max(x + w / 2, r["rect"][0]), r["rect"][0] + r["rect"][2]),
                 min(max(y + d / 2, r["rect"][1]), r["rect"][1] + r["rect"][3])),
                (x + w / 2, y + d / 2),
            ),
        ),
        default=None,
    )
    extra = []
    for room in list(level["rooms"]):
        if room["kind"] == "terrace":
            continue
        pieces = [p for p in subtract(tuple(room["rect"]), [hole])]
        if pieces == [tuple(room["rect"])]:
            continue
        pieces = [list(p) for p in pieces if min(p[2:]) >= 0.05]
        kept = dict(room)
        if room["kind"] == "stairs":
            # Floor in front of the head belongs to the hall; a closed end stays a shaft.
            made = [
                dict(kept, rect=p, **(
                    {"name": beside["name"], "kind": beside["kind"]}
                    if beside and landing and _overlap(p, landing, 0.05) else {}
                ))
                for p in pieces
            ]
        else:
            made = [dict(kept, rect=p) for p in pieces]
        if made:
            room.clear()
            room.update(made[0])
            extra += made[1:]
        else:
            room.update(name="Merdiven", kind="stairs", rect=list(hole))
    level["rooms"] += extra
    if not any(
        r["kind"] == "stairs" and all(abs(a - b) < 1e-5 for a, b in zip(r["rect"], hole))
        for r in level["rooms"]
    ):
        level["rooms"].append(
            {"name": "Merdiven", "kind": "stairs", "rect": list(hole)}
        )


def _close_off(level, holes):
    """Thin walls where an opening in the floor would lie bare in a private room."""
    storey = _Storey(level, True)
    for x, y, w, d in holes:
        for a, b, out in (
            ((x, y), (x + w, y), -1), ((x, y + d), (x + w, y + d), 1),
            ((x, y), (x, y + d), -1), ((x + w, y), (x + w, y + d), 1),
        ):
            i = 0 if a[1] == b[1] else 1
            line, bare = a[1 - i], []
            count = max(1, round((b[i] - a[i]) / GRID))
            for n in range(count):
                at = a[i] + (n + 0.5) * (b[i] - a[i]) / count
                spot = [(at, line + out * far)[:: 1 - 2 * i] for far in (0.1, 0.03, -0.1)]
                beyond = storey.room(*spot[0])
                private = beyond and beyond["kind"] not in (*ABOVE, "living", "dining")
                if private and not any(
                    u - 0.03 <= p <= u + s + 0.03 and v - 0.03 <= q <= v + t + 0.03
                    for u, v, s, t in storey.walls for p, q in spot
                ):
                    bare.append(n)
            for _, run in groupby(enumerate(bare), lambda pair: pair[1] - pair[0]):
                run = [n for _, n in run]
                ends = (a[i] + n * (b[i] - a[i]) / count for n in (run[0], run[-1] + 1))
                # Into the wall or the corner at either end, so that no slit is left.
                low, high = (min(max(e + s, a[i]), b[i]) for e, s in zip(ends, (-0.1, 0.1)))
                level["walls"].append([
                    round(v, 6) for p in (low, high) for v in (p, line)[:: 1 - 2 * i]
                ] + [0.1])


def lay(lower, upper, blocked=()):
    """Put a narrow stair between two storeys, in place. True when there was a place."""
    found = find(lower, upper, blocked)
    if not found:
        return False
    shape, flights, void = found
    for rect in flights:
        _carve(lower, _snapped(rect, lower))
    holes = [_snapped(rect, upper) for rect in void]
    for hole in holes:
        _carve(upper, hole, shape.head)
    _close_off(upper, holes)
    # Nobody hangs a leaf between the hall and the head of the stair.
    storey = _Storey(upper, True)
    for opening in upper["openings"]:
        if opening["kind"] == "door" and _overlap(storey.approach(opening), shape.head):
            if all(r and r["kind"] == "hall" for r in storey.beside(opening)):
                opening["kind"] = "passage"
    for rect, turn, first, count in shape.items:
        item = {"kind": "stairs", "rotation": turn, "rect": [round(v, 6) for v in rect]}
        if count < shape.steps:
            item["climb"] = [round(first / shape.steps, 6), round((first + count) / shape.steps, 6)]
        lower["items"].append(item)
        upper["items"].append(dict(item, rect=list(item["rect"])))
    return True
