"""Where every single roof tile, facing stone and brick goes. Plain numbers, no Blender.

Works from the outline of a storey and the slopes of a roof, so any house is covered the
same way: slanted walls, courtyards, several storeys. Lengths are metres. Walls are seen
from outside: ``u`` runs along the face, ``z`` goes up.
"""

import math
import random
from dataclasses import dataclass

TILE_WIDTH = 0.215
TILE_ROW = 0.335  # one row of tiles shows this much of its length
TILE_LENGTH = 0.42
RAFTERS = 0.62  # distance between rafters
CAP_ROW = 0.36  # one ridge tile shows this much of its length
SHEET = 0.46  # width of a standing seam sheet

STONE_JOINT = 0.0065  # half a joint
STONE_ROW = 0.23
QUOIN = (0.52, 0.30)  # long and short side of a corner stone
RELIEF = 0.03  # how far the facing stands out of the wall, on average


# ---------------------------------------------------------------- roof slopes


def inside(u, v, polygon):
    hit, j = False, len(polygon) - 1
    for i, (x, y) in enumerate(polygon):
        p, q = polygon[j]
        if (y > v) != (q > v) and u < (p - x) * (v - y) / (q - y) + x:
            hit = not hit
        j = i
    return hit


def tiles(slope, walled=False):
    """[(u, v)] of the lower end of every tile; ``v`` goes up the slope from the eave.

    ``walled`` when the slope ends at a wall: there the last row lies further down, over the
    one below it, so that no tile runs through the wall."""
    lo, hi, top = _reach(slope)
    count = max(1, int((hi - lo) / TILE_WIDTH))
    first = lo + (hi - lo - count * TILE_WIDTH) / 2
    out = []
    for row in range(int(top / TILE_ROW) + 1):
        v = row * TILE_ROW - 0.03
        for k in range(count + 1):
            u = first + k * TILE_WIDTH
            if any(inside(u, min(max(v + d, 0.01), top - 0.01), slope) for d in (0.05, TILE_LENGTH / 2)):
                end = _span(slope, min(max(u, lo + 0.01), hi - 0.01), 1) if walled else None
                out.append((u, min(v, end[1] - TILE_LENGTH + 0.03) if end else v))
    return out


def timbers(slope):
    """Rafters ``[(u, length)]`` and battens ``[(v, from u, to u)]`` under the tiles."""
    lo, hi, top = _reach(slope)
    count = max(1, int((hi - lo) / RAFTERS))
    rafters, battens = [], []
    for k in range(count + 1):
        u = lo + 0.05 + (hi - lo - 0.1) * k / count
        length = _span(slope, u, 1)
        if length and length[1] - length[0] > 0.25 and length[0] < 0.05:
            rafters.append((u, length[1]))
    for row in range(int(top / (2 * TILE_ROW)) + 1):
        v = 0.06 + row * 2 * TILE_ROW
        width = _span(slope, min(v, top - 0.02), 0)
        if width and width[1] - width[0] > 0.3:
            battens.append((v, *width))
    return rafters, battens


def sheets(slope):
    """Middle and width of the metal sheets on a plain rectangular slope, else []."""
    lo, hi, top = _reach(slope)
    if len(slope) != 4 or any(min(u - lo, hi - u) > 0.02 or min(abs(v), top - v) > 0.02 for u, v in slope):
        return []
    count = max(1, round((hi - lo) / SHEET))
    width = (hi - lo) / count
    return [(lo + (k + 0.5) * width, width) for k in range(count)]


def _reach(slope):
    us = [u for u, _ in slope]
    return min(us), max(us), max(v for _, v in slope)


def _span(slope, at, axis):
    """First and last crossing of the polygon with the line where the other axis is ``at``."""
    found = []
    for a, b in zip(slope, slope[1:] + slope[:1]):
        p, q = a[1 - axis], b[1 - axis]
        if (p > at) != (q > at):
            found.append(a[axis] + (b[axis] - a[axis]) * (at - p) / (q - p))
    return (min(found), max(found)) if len(found) > 1 else None


# ---------------------------------------------------------------- outside walls


@dataclass
class Face:
    """One straight outside face of a storey; the house lies to its left."""

    x: float
    y: float
    dx: float
    dy: float
    length: float
    corners: tuple = (True, True)  # does the wall turn away from the viewer at start, end
    openings: tuple = ()  # (from u, to u, bottom, top)

    @property
    def angle(self):
        return math.atan2(self.dy, self.dx)

    @property
    def out(self):
        return self.dy, -self.dx

    def at(self, u):
        return self.x + self.dx * u, self.y + self.dy * u


def faces(outer, holes=(), openings=()):
    """Faces of an outline given in plan metres (y down), in scene axes (y up).

    ``openings`` are (x, y, wall direction x, y, width, bottom, top) in plan metres, at
    the middle of the wall.
    """
    out = []
    for ring, sign in [(outer, 1)] + [(h, -1) for h in holes]:
        points = [(x, -y) for x, y in ring]
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(points, points[1:] + points[:1]))
        if area * sign < 0:
            points.reverse()
        points = _straight(points)
        sides = []
        for a, b in zip(points, points[1:] + points[:1]):
            length = math.dist(a, b)
            sides.append(Face(*a, (b[0] - a[0]) / length, (b[1] - a[1]) / length, length))
        turns = [
            before.dx * after.dy - before.dy * after.dx > 0.05
            for before, after in zip(sides[-1:] + sides[:-1], sides)
        ]
        for k, side in enumerate(sides):
            side.corners = turns[k], turns[(k + 1) % len(sides)]
            side.openings = tuple(sorted(filter(None, (_seen(side, o) for o in openings))))
        out += sides
    return out


def _straight(points):
    """The ring without repeated points and without points in the middle of a side."""
    points = [p for p, q in zip(points, points[1:] + points[:1]) if math.dist(p, q) > 0.01]
    out = []
    for before, p, after in zip(points[-1:] + points[:-1], points, points[1:] + points[:1]):
        a, b = math.dist(before, p), math.dist(p, after)
        turn = (p[0] - before[0]) * (after[1] - p[1]) - (p[1] - before[1]) * (after[0] - p[0])
        if abs(turn) > 0.02 * a * b:
            out.append(p)
    return out


def _seen(face, opening):
    x, y, dx, dy, width, bottom, top = opening
    y, dy = -y, -dy
    if abs(face.dx * dy - face.dy * dx) > 0.05:
        return None
    rx, ry = x - face.x, y - face.y
    u, away = rx * face.dx + ry * face.dy, rx * face.out[0] + ry * face.out[1]
    if not -0.35 < away < 0.05 or not 0 < u < face.length:
        return None
    return u - width / 2, u + width / 2, bottom, top


def rows(walls, bottom, top, height, seed=61):
    """Heights where the courses meet, uneven, with a joint at common sills and lintels."""
    pick = random.Random(seed)
    seen = {}
    for wall in walls:
        for a, b, lo, hi in wall.openings:
            for z in (lo, hi):
                seen[round(z, 2)] = seen.get(round(z, 2), 0) + b - a
    marks = [bottom, top]
    for z, _ in sorted(seen.items(), key=lambda kv: -kv[1]):
        if all(abs(z - m) > 0.25 for m in marks) and bottom < z < top:
            marks.append(z)
    marks.sort()
    out = [bottom]
    for a, b in zip(marks, marks[1:]):
        weights = [pick.uniform(0.75, 1.3) for _ in range(max(1, round((b - a) / height)))]
        for w in weights:
            out.append(out[-1] + (b - a) * w / sum(weights))
    return out


def free(wall, lo, hi, start, end, margin=0.0):
    """Parts of a course between ``start`` and ``end`` that no opening cuts."""
    out, u = [], start
    for a, b, bottom, top in wall.openings:
        if hi <= bottom + 0.03 or lo >= top - 0.03:
            continue
        if a - margin > u:
            out.append((u, a - margin))
        u = max(u, b + margin)
    if end > u:
        out.append((u, end))
    return out


def stones(walls, bottom, top, seed=61):
    """Facing stones ``[(wall index, u, z, width, height, is corner stone)]``, centre points."""
    pick, out = random.Random(seed), []
    levels = rows(walls, bottom, top, STONE_ROW, seed)
    for k, wall in enumerate(walls):
        above = []
        for row, (lo, hi) in enumerate(zip(levels, levels[1:])):
            z, h = (lo + hi) / 2, hi - lo
            start, end = 0.0, wall.length
            # The two faces of one corner take the long and the short side in turn.
            for side, turned in enumerate(wall.corners):
                size = QUOIN[(row + side) % 2]
                if not turned or wall.length < 2 * sum(QUOIN):
                    continue
                u = size / 2 if not side else wall.length - size / 2
                if not free(wall, lo, hi, u - size / 2, u + size / 2) == [(u - size / 2, u + size / 2)]:
                    continue
                out.append((k, u, z, size, h, True))
                start, end = (size, end) if not side else (start, end - size)
            joints = []
            for a, b in free(wall, lo, hi, start, end, 0.06):
                u = a
                while u < b - 0.02:
                    for _ in range(6):
                        w = pick.uniform(0.22, 0.55)
                        if b - u - w < 0.17:
                            w = b - u
                        if w == b - u or all(abs(u + w - j) > 0.05 for j in above):
                            break
                    out.append((k, u + w / 2, z, w, h, False))
                    u += w
                    joints.append(u)
            above = joints
    return out


def bricks(walls, bottom, top, width, height):
    """Bricks ``[(wall index, u, z, width, height, course)]`` in running bond."""
    out = []
    for k, wall in enumerate(walls):
        for row in range(math.floor(bottom / height), math.ceil(top / height)):
            lo, hi = max(bottom, row * height), min(top, (row + 1) * height)
            if hi - lo < 0.04:
                continue
            shift = width / 2 if row % 2 else 0.0
            for a, b in free(wall, lo, hi, 0.0, wall.length):
                for n in range(math.floor((a - shift) / width), math.ceil((b - shift) / width)):
                    p, q = max(a, shift + n * width), min(b, shift + (n + 1) * width)
                    if q - p > 0.04:
                        out.append((k, (p + q) / 2, (lo + hi) / 2, q - p, hi - lo, row))
    return out
