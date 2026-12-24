"""Carve titled rooms out of merged line-art cells along partial CAD partitions.

Thin double-line CAD plans often trace a partition only where both faces are
long and clean. A bath or bedroom whose door side is short or broken then merges
with a hallway or living area into one traced room. This module looks for
rectangles of the existing wall grid that are closed on all four sides: at least
three sides by traced walls, the remaining side by printed wall ink with at most
one door-sized gap. Such a cell becomes its own room only when a printed room
title inside it is separated from the titles of the rooms it cuts. Walls and
openings are never changed, so no partition is forced across a doorway.

An enclosed cell without a readable title is not invented as a room. It only
marks the rooms it cuts as unresolved so their heuristic names (corridor) are not
applied and the floor stays under review.
"""

import re
from dataclasses import dataclass, field

import cv2
import numpy as np

STRONG = 102  # an exact printed title read with reasonable confidence
MAX_LINES = 30  # grid lines per axis; denser grids are left for review
MAX_CELLS = 3000
MAX_DOOR = 1.25  # metres; widest gap that still counts as a doorway in a partition
MIN_SIDE = 0.9
MIN_AREA = 1.5
MAX_CARVES = 6
MAX_REREADS = 4
MAX_SHARE = 0.75  # a carved cell keeps at least a quarter of the rooms it cuts
HATCH = 0.2  # long-stroke ink share above which the sheet is too dense to judge
_TOL = 1e-6


@dataclass
class Split:
    """Rooms after carving.

    ``origin[i]`` is the source index of an unchanged room, ``parent[i]`` the
    source index of a room that lost a carved cell (both None for a carved
    cell). ``flagged`` holds new indexes of rooms cut by an untitled enclosed
    cell; ``hits`` are labels read again inside carved cells.
    """

    rooms: list
    origin: list
    parent: list
    flagged: set = field(default_factory=set)
    hits: list = field(default_factory=list)


def unknown(room):
    return room.get("kind") == "other" and re.fullmatch(r"Oda \d+", room.get("name", "")) is not None


def _edges(rect):
    x, y, w, h = rect
    return x, y, x + w, y + h


def _area(box):
    return max(0.0, box[2] - box[0]) * max(0.0, box[3] - box[1])


def _overlap(a, b):
    w = min(a[2], b[2]) - max(a[0], b[0])
    h = min(a[3], b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _within(inner, outer, tol=1e-4):
    return (
        inner[0] >= outer[0] - tol
        and inner[1] >= outer[1] - tol
        and inner[2] <= outer[2] + tol
        and inner[3] <= outer[3] + tol
    )


def _inside(point, box):
    return box[0] < point[0] < box[2] and box[1] < point[1] < box[3]


def _walls(floor):
    vertical, horizontal = [], []
    for wall in floor.get("walls", []):
        if len(wall) != 5:
            continue
        a, b, c, d, t = wall
        if abs(a - c) < 1e-4 and abs(b - d) >= 0.05:
            vertical.append((a, min(b, d), max(b, d), t))
        elif abs(b - d) < 1e-4 and abs(a - c) >= 0.05:
            horizontal.append((b, min(a, c), max(a, c), t))
    return vertical, horizontal


def _grid(values, lo, hi):
    out = []
    for v in sorted(values):
        if lo - 0.01 <= v <= hi + 0.01 and (not out or v - out[-1] > 0.01):
            out.append(v)
    return out


def _gaps(segment):
    padded = np.concatenate(([1], segment.astype(np.int8), [1]))
    step = np.diff(padded)
    return np.flatnonzero(step == 1) - np.flatnonzero(step == -1)


class _Evidence:
    """Per grid line coverage by traced walls and by long printed strokes."""

    def __init__(self, image, floor, left, top):
        self.ppm = ppm = float(floor["px_per_m"])
        sx, sy = floor["source_box"][:2]
        self.origin = {"v": sy - top, "h": sx - left}  # pixel of metre 0 along each line
        self.across = {"v": sx - left, "h": sy - top}
        ink = (image < 170).astype(np.uint8)
        run = max(5, round(0.2 * ppm))
        self.ink = {
            "v": cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((run, 1), np.uint8)),
            "h": cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, run), np.uint8)),
        }
        self.dense = float(np.mean(self.ink["v"] | self.ink["h"])) > HATCH
        self.band = max(2, round(0.12 * ppm))
        vertical, horizontal = _walls(floor)
        self.walls = {"v": vertical, "h": horizontal}
        self.masks, self.sides = {}, {}

    def _mask(self, axis, value):
        key = (axis, value)
        if key not in self.masks:
            strokes = self.ink[axis]
            length, width = strokes.shape if axis == "v" else strokes.shape[::-1]
            centre = round(self.across[axis] + value * self.ppm)
            lo, hi = max(0, centre - self.band), min(width, centre + self.band + 1)
            if lo >= hi:
                seen = np.zeros(length, bool)
            elif axis == "v":
                seen = strokes[:, lo:hi].any(axis=1)
            else:
                seen = strokes[lo:hi, :].any(axis=0)
            traced = np.zeros(length, bool)
            for coord, a, b, t in self.walls[axis]:
                if abs(coord - value) <= max(0.05, t / 2):
                    r0 = max(0, round(self.origin[axis] + a * self.ppm))
                    r1 = min(length, round(self.origin[axis] + b * self.ppm) + 1)
                    traced[r0:r1] = True
            self.masks[key] = traced, traced | seen
        return self.masks[key]

    def side(self, axis, value, a, b):
        """Return (closed, traced share) for a side from a to b metres along a grid line."""
        key = (axis, value, a, b)
        if key not in self.sides:
            traced, full = self._mask(axis, value)
            r0 = round(self.origin[axis] + a * self.ppm)
            r1 = round(self.origin[axis] + b * self.ppm)
            if r0 < 0 or r1 > len(full) or r1 - r0 < 3:
                self.sides[key] = False, 0.0
            else:
                segment, wall = full[r0:r1], traced[r0:r1]
                gaps = _gaps(segment) / self.ppm
                # The untraced part must itself show printed wall ink, so a
                # traced wall end next to an open passage never closes a cell.
                loose = np.count_nonzero(~wall)
                printed = np.count_nonzero(segment & ~wall)
                closed = bool(
                    segment.mean() >= 0.3
                    and gaps.max(initial=0) <= MAX_DOOR
                    and np.count_nonzero(gaps > 0.3) <= 1
                    and (loose <= 0.3 * self.ppm or printed >= 0.3 * loose)
                )
                self.sides[key] = closed, float(wall.mean())
        return self.sides[key]

    def enclosed(self, x0, y0, x1, y1):
        traced = 0
        for axis, value, a, b in (
            ("v", x0, y0, y1),
            ("v", x1, y0, y1),
            ("h", y0, x0, x1),
            ("h", y1, x0, x1),
        ):
            closed, share = self.side(axis, value, a, b)
            if not closed:
                return False
            traced += share >= 0.5
        return traced >= 3


@dataclass
class _Cell:
    box: tuple
    touched: list
    cuts: list


def _cells(evidence, rooms, open_rooms):
    """Closed grid rectangles lying entirely inside unread rooms."""
    boxes = {i: _edges(rooms[i]["rect"]) for i in open_rooms}
    named = [_edges(r["rect"]) for i, r in enumerate(rooms) if i not in boxes]
    lo_x = min(b[0] for b in boxes.values())
    lo_y = min(b[1] for b in boxes.values())
    hi_x = max(b[2] for b in boxes.values())
    hi_y = max(b[3] for b in boxes.values())
    vertical, horizontal = evidence.walls["v"], evidence.walls["h"]
    xs = _grid(
        [w[0] for w in vertical]
        + [v for w in horizontal for v in w[1:3]]
        + [v for b in boxes.values() for v in (b[0], b[2])],
        lo_x,
        hi_x,
    )
    ys = _grid(
        [w[0] for w in horizontal]
        + [v for w in vertical for v in w[1:3]]
        + [v for b in boxes.values() for v in (b[1], b[3])],
        lo_y,
        hi_y,
    )
    if len(xs) > MAX_LINES or len(ys) > MAX_LINES:
        return None
    found = []
    for i, x0 in enumerate(xs):
        for x1 in xs[i + 1 :]:
            if x1 - x0 < MIN_SIDE:
                continue
            for k, y0 in enumerate(ys):
                for y1 in ys[k + 1 :]:
                    box = (x0, y0, x1, y1)
                    if y1 - y0 < MIN_SIDE or _area(box) < MIN_AREA:
                        continue
                    if not evidence.enclosed(*box):
                        continue
                    area = _area(box)
                    if sum(_overlap(box, b) for b in boxes.values()) < 0.995 * area:
                        continue
                    if any(_overlap(box, b) > 0.01 for b in named):
                        continue
                    touched = [j for j, b in boxes.items() if _overlap(box, b) > 0.01]
                    cuts = [j for j in touched if not _within(boxes[j], box)]
                    found.append(_Cell(box, touched, cuts))
                    if len(found) > MAX_CELLS:
                        return None
    return found


def _subtract(box, holes):
    """Rectangles covering box minus holes, merged in rows then columns."""
    x0, y0, x1, y1 = box
    xs = sorted({x0, x1, *(v for h in holes for v in (h[0], h[2]) if x0 < v < x1)})
    ys = sorted({y0, y1, *(v for h in holes for v in (h[1], h[3]) if y0 < v < y1)})
    spans, rects = {}, []
    for ya, yb in zip(ys, ys[1:]):
        runs = []
        for xa, xb in zip(xs, xs[1:]):
            centre = ((xa + xb) / 2, (ya + yb) / 2)
            if any(_inside(centre, h) for h in holes):
                continue
            if runs and abs(runs[-1][1] - xa) < _TOL:
                runs[-1][1] = xb
            else:
                runs.append([xa, xb])
        current = {}
        for xa, xb in runs:
            start = spans.get((xa, xb))
            current[(xa, xb)] = [start[0], yb] if start and abs(start[1] - ya) < _TOL else [ya, yb]
        for key, span in spans.items():
            if key not in current or current[key][0] != span[0]:
                rects.append((key, span))
        spans = current
    rects.extend(spans.items())
    return [
        [round(xa, 6), round(ya, 6), round(xb - xa, 6), round(yb - ya, 6)]
        for (xa, xb), (ya, yb) in rects
        if xb - xa > 0.001 and yb - ya > 0.001
    ]


def carve(rooms, floor, image, left, top, hits, reread=None):
    """Split unread rooms at enclosed, titled CAD cells. Returns a Split or None.

    ``hits`` are room labels in sheet pixels (kind, name, score, x, y). ``reread``
    optionally reads a sheet pixel box and returns more labels; it is called for
    at most MAX_REREADS enclosed cells that have no title yet.
    """
    if "source_box" not in floor or not floor.get("px_per_m") or not floor.get("walls"):
        return None
    open_rooms = [i for i, room in enumerate(rooms) if unknown(room)]
    if not open_rooms or image is None or image.ndim != 2 or min(image.shape) < 8:
        return None
    evidence = _Evidence(image, floor, left, top)
    if evidence.dense:
        return None
    cells = _cells(evidence, rooms, open_rooms)
    if not cells:
        return None
    ppm = evidence.ppm
    sx, sy = floor["source_box"][:2]

    def metres(label):
        return (label.x - sx) / ppm, (label.y - sy) / ppm

    points = [(label, metres(label)) for label in hits]
    boxes = {i: _edges(rooms[i]["rect"]) for i in open_rooms}

    def region(cell):
        """Unread rooms sharing a name with the rooms this cell cuts (one traced region)."""
        names = {rooms[i]["name"] for i in cell.cuts}
        return [i for i in open_rooms if rooms[i]["name"] in names]

    def outside(cell, found):
        return [
            label
            for label, p in found
            if label.score >= STRONG
            and not _inside(p, cell.box)
            and any(_inside(p, boxes[i]) for i in region(cell))
        ]

    def acceptable(cell, inside, chosen):
        if not cell.cuts or any(_overlap(cell.box, c.box) > 0.01 for c in chosen):
            return False
        if len({label.kind for label, _ in inside}) != 1:
            return False
        if not any(label.score >= STRONG for label, _ in inside):
            return False
        host = sum(_area(boxes[i]) for i in cell.touched)
        return _area(cell.box) <= MAX_SHARE * host

    chosen = []
    for label, p in sorted(points, key=lambda item: -item[0].score):
        if label.score < STRONG or len(chosen) >= MAX_CARVES:
            continue
        around = [c for c in cells if _inside(p, c.box)]
        if not around:
            continue
        cell = min(around, key=lambda c: _area(c.box))
        if cell in chosen:
            continue
        inside = [(t, q) for t, q in points if _inside(q, cell.box)]
        if acceptable(cell, inside, chosen) and outside(cell, points):
            chosen.append(cell)

    # Untitled minimal cells: read them once more, never invent a room without a title.
    empty = [
        c
        for c in cells
        if c.cuts
        and not any(_inside(p, c.box) for _, p in points)
        and not any(o is not c and _within(o.box, c.box) for o in cells)
        and not any(_overlap(c.box, k.box) > 0.01 for k in chosen)
    ]
    empty.sort(key=lambda c: _area(c.box))
    flagged, extra = set(), []
    for n, cell in enumerate(empty):
        found = []
        if reread is not None and n < MAX_REREADS and len(chosen) < MAX_CARVES:
            x0, y0, x1, y1 = cell.box
            box = (sx + x0 * ppm, sy + y0 * ppm, sx + x1 * ppm, sy + y1 * ppm)
            found = [(t, metres(t)) for t in reread(box)]
            found = [(t, q) for t, q in found if _inside(q, cell.box)]
        evidence_elsewhere = outside(cell, points)
        untitled_region = not any(
            any(_inside(p, boxes[i]) for i in region(cell)) for _, p in points
        )
        if (
            found
            and acceptable(cell, found, chosen)
            and (evidence_elsewhere or untitled_region)
        ):
            chosen.append(cell)
            extra.extend(t for t, _ in found)
        else:
            flagged.update(cell.cuts)
    if not chosen and not flagged:
        return None
    holes = [c.box for c in chosen]
    numbers = [
        int(match.group(1))
        for r in rooms
        if (match := re.fullmatch(r"Oda (\d+)", str(r.get("name", ""))))
    ]
    counter = max(numbers, default=0) + 1
    result, origin, parent = [], [], []
    for i, room in enumerate(rooms):
        box = _edges(room["rect"])
        cutters = [h for h in holes if _overlap(box, h) > 1e-9]
        if not cutters:
            result.append(room)
            origin.append(i)
            parent.append(None)
            continue
        for piece in _subtract(box, cutters):
            result.append(dict(room, rect=piece))
            origin.append(None)
            parent.append(i)
    for x0, y0, x1, y1 in holes:
        rect = [round(x0, 6), round(y0, 6), round(x1 - x0, 6), round(y1 - y0, 6)]
        result.append({"name": f"Oda {counter}", "kind": "other", "rect": rect})
        origin.append(None)
        parent.append(None)
        counter += 1
    if len(result) > 300:
        return None
    flagged = {
        k for k in range(len(result)) if origin[k] in flagged or parent[k] in flagged
    }
    return Split(result, origin, parent, flagged, extra)
