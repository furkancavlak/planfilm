"""Exact floor outlines for plans with inclined walls.

Standard library only. Plan metres throughout (+x right,
+y down); ``prisms`` alone converts to Blender axes (x, -y, z).

On an oblique floor the room rectangles approximate the sloped perimeter with
stair steps. ``outline`` rebuilds the footprint from evidence already in the
validated plan: the union of the room cells and the wall bodies, with the
steps along every exterior inclined wall trimmed outside its face and filled
inside it. Outline edges are then fitted onto the wall faces they follow, so
corners are wall intersections rather than raster guesses. Enclosed voids
wider than a corridor (courtyards, light wells) stay open; only slivers and
small pockets are closed. Nothing is read from meshes or images.

``cover`` splits the outline into convex pieces labelled with the finish of
the room that owns them, ``finish`` lays global plank and tile courses over
those pieces, and ``prisms`` extrudes polygons into mesh data.
"""

import math
import random

TOOTH = 0.75  # deepest stair step of rectangle cells along an inclined wall (m)
SPUR = 0.3  # wall stubs narrower than this outside the rooms are not floor
POCKET = 2.0  # enclosed voids up to this area (m²) are closed
NARROW = 0.9  # enclosed voids narrower than this (m) are closed
DEBRIS = 0.25  # isolated floor fragments below this area (m²) are dropped
TILED = ("bath", "kitchen", "terrace")
LIMITS = {"walls": 500, "rooms": 300, "holes": 100, "points": 5000}
COLLINEAR = 0.005  # outline vertices this close to their neighbours' chord are merged (m)


def unnamed(level, least=1.0):
    """Rectangles of the space that walls close off but no room names.

    Such a space belongs to the house: left out, its storey would look open there and the
    storey below would get a roof in the middle of the facade. A space with house on every
    side is a court or a light well and stays open, as does one an open passage leads into
    from outside. Upright and level walls only."""
    rooms = [r["rect"] for r in level.get("rooms", [])]
    rails = set(level.get("parapets", []))
    walls = [(i, w) for i, w in enumerate(level.get("walls", [])) if i not in rails]
    if not rooms or not walls or any(slanted(w) for _, w in walls):
        return []

    def lines(axis):
        values = [r[axis] for r in rooms] + [r[axis] + r[axis + 2] for r in rooms]
        values = sorted(values + [w[axis] for _, w in walls] + [w[axis + 2] for _, w in walls])
        out = values[:1]
        for v in values:
            if v - out[-1] > 0.15:
                out.append(v)
        return [out[0] - 1.0, *out, out[-1] + 1.0]

    xs, ys = lines(0), lines(1)

    def closed(x, y, across):
        """Whether a wall stands on the grid line at (x, y); ``across`` is its axis."""
        for i, (x1, y1, x2, y2, *_rest) in walls:
            ends = (x1, x2) if across else (y1, y2)
            line, at, along = (y1, y, x) if across else (x1, x, y)
            level_wall = abs(y2 - y1) < abs(x2 - x1)
            if level_wall != across or abs(line - at) > 0.2 or not min(ends) - 0.01 <= along <= max(ends) + 0.01:
                continue
            spot = math.hypot(x - x1, y - y1)
            if any(
                o["wall"] == i and o["kind"] == "passage" and abs(spot - o["offset"]) <= o["width"] / 2
                for o in level.get("openings", [])
            ):
                continue
            return True
        return False

    cells = [(i, j) for i in range(len(xs) - 1) for j in range(len(ys) - 1)]
    middle = {(i, j): ((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2) for i, j in cells}
    named = {
        c for c, (x, y) in middle.items()
        if any(u <= x <= u + w and v <= y <= v + d for u, v, w, d in rooms)
    }

    def sides(cell):
        i, j = cell
        x, y = middle[cell]
        for other, px, py, across in (
            ((i - 1, j), xs[i], y, False), ((i + 1, j), xs[i + 1], y, False),
            ((i, j - 1), x, ys[j], True), ((i, j + 1), x, ys[j + 1], True),
        ):
            if other in middle:
                yield other, closed(px, py, across)

    def region(start, taken):
        found, todo = {start}, [start]
        while todo:
            for other, wall in sides(todo.pop()):
                if not wall and other not in found and other not in taken:
                    found.add(other)
                    todo.append(other)
        return found

    outside = region((0, 0), named)
    out, seen = [], set(outside)
    for cell in cells:
        if cell in seen or cell in named:
            continue
        space = region(cell, named)
        seen |= space
        size = sum((xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j]) for i, j in space)
        if size < least or not any(o in outside for c in space for o, _ in sides(c)):
            continue
        # Runs of cells along x, joined with the same run of the row before.
        runs = {}
        for j in range(len(ys) - 1):
            row = sorted(i for i, k in space if k == j)
            while row:
                n = next((n for n in range(1, len(row)) if row[n] != row[0] + n), len(row))
                key, row = (row[0], row[n - 1]), row[n:]
                if key in runs and runs[key][-1][1] == j:
                    runs[key][-1][1] = j + 1
                else:
                    runs.setdefault(key, []).append([j, j + 1])
        for (a, b), spans in runs.items():
            for low, high in spans:
                out.append([xs[a], ys[low], xs[b + 1] - xs[a], ys[high] - ys[low]])
    return out


def slanted(wall):
    return min(abs(wall[2] - wall[0]), abs(wall[3] - wall[1])) >= 1e-4


def applies(level):
    """True when the floor has inclined walls and needs an exact outline."""
    return any(_wall(w) is not None and slanted(w) for w in level.get("walls", []))


def area(poly):
    return (
        sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(poly, list(poly[1:]) + list(poly[:1])))
        / 2
    )


def inside(rings, x, y):
    """Even-odd point test over all rings (outer boundaries and voids)."""
    hit = False
    for ring in rings:
        for (ax, ay), (bx, by) in zip(ring, ring[1:] + ring[:1]):
            if (ay > y) != (by > y) and x < ax + (y - ay) * (bx - ax) / (by - ay):
                hit = not hit
    return hit


def clip(subject, clipper):
    """Sutherland-Hodgman: ``subject`` (any simple polygon) inside convex ``clipper``."""
    sign = 1 if area(clipper) > 0 else -1
    out = list(subject)
    for a, b in zip(clipper, list(clipper[1:]) + list(clipper[:1])):
        if not out:
            break
        ex, ey = b[0] - a[0], b[1] - a[1]
        values = [sign * (ex * (p[1] - a[1]) - ey * (p[0] - a[0])) for p in out]
        result = []
        prev, fp = out[-1], values[-1]
        for cur, fc in zip(out, values):
            if (fc >= 0) != (fp >= 0):
                t = fp / (fp - fc)
                result.append((prev[0] + t * (cur[0] - prev[0]), prev[1] + t * (cur[1] - prev[1])))
            if fc >= 0:
                result.append(cur)
            prev, fp = cur, fc
        out = result
    return _clean(out)


def _clean(poly, eps=1e-9):
    out = []
    for p in poly:
        p = (float(p[0]), float(p[1]))
        if not out or abs(p[0] - out[-1][0]) > eps or abs(p[1] - out[-1][1]) > eps:
            out.append(p)
    while (
        len(out) > 1 and abs(out[0][0] - out[-1][0]) <= eps and abs(out[0][1] - out[-1][1]) <= eps
    ):
        out.pop()
    return out if len(out) >= 3 and abs(area(out)) > 1e-9 else []


def _number(v, limit=1e4):
    return (
        isinstance(v, (int, float))
        and not isinstance(v, bool)
        and math.isfinite(v)
        and abs(v) <= limit
    )


def _wall(w):
    if not isinstance(w, (list, tuple)) or len(w) < 5 or not all(_number(v) for v in w[:5]):
        return None
    x1, y1, x2, y2, t = (float(v) for v in w[:5])
    if not 0.005 <= t <= 3 or math.hypot(x2 - x1, y2 - y1) < 0.009:
        return None
    return x1, y1, x2, y2, t


def _rooms(level):
    rooms = []
    for index, room in enumerate(level.get("rooms", [])):
        rect = room.get("rect") if isinstance(room, dict) else None
        if not isinstance(rect, (list, tuple)) or len(rect) != 4 or not all(map(_number, rect)):
            raise ValueError("Oda dikdörtgeni geçersiz; zemin dış hattı çıkarılamadı.")
        x, y, w, d = (float(v) for v in rect)
        if w <= 0 or d <= 0:
            raise ValueError("Oda dikdörtgeni geçersiz; zemin dış hattı çıkarılamadı.")
        kind = room.get("kind")
        rooms.append((x, y, x + w, y + d, kind if isinstance(kind, str) else "other", index))
    return rooms


def _walls(level):
    walls = []
    for w in level.get("walls", []):
        wall = _wall(w)
        if wall is None:
            raise ValueError("Duvar ölçüsü geçersiz; zemin dış hattı çıkarılamadı.")
        walls.append(wall)
    return walls


# Raster of cell centres. Rows are bytearrays so morphology runs on slices.


class _Grid:
    def __init__(self, x0, y0, res, nx, ny):
        self.x0, self.y0, self.res, self.nx, self.ny = x0, y0, res, nx, ny
        self.rows = [bytearray(nx) for _ in range(ny)]

    def copy(self):
        grid = _Grid(self.x0, self.y0, self.res, self.nx, self.ny)
        grid.rows = [bytearray(r) for r in self.rows]
        return grid

    def _span(self, low, high, origin, count):
        a = max(0, math.ceil((low - origin) / self.res - 0.5))
        b = min(count - 1, math.floor((high - origin) / self.res - 0.5))
        return a, b

    def rect(self, x0, y0, x1, y1, value=1):
        i0, i1 = self._span(y0, y1, self.y0, self.ny)
        j0, j1 = self._span(x0, x1, self.x0, self.nx)
        if j1 < j0:
            return
        fill = bytes([value]) * (j1 - j0 + 1)
        for i in range(i0, i1 + 1):
            self.rows[i][j0 : j1 + 1] = fill

    def convex(self, poly, value=1):
        ys = [p[1] for p in poly]
        i0, i1 = self._span(min(ys), max(ys), self.y0, self.ny)
        edges = list(zip(poly, poly[1:] + poly[:1]))
        for i in range(i0, i1 + 1):
            yc = self.y0 + (i + 0.5) * self.res
            xs = []
            for (ax, ay), (bx, by) in edges:
                if min(ay, by) <= yc <= max(ay, by):
                    if ay == by:
                        xs += [ax, bx]
                    else:
                        xs.append(ax + (yc - ay) * (bx - ax) / (by - ay))
            if xs:
                j0, j1 = self._span(min(xs), max(xs), self.x0, self.nx)
                if j1 >= j0:
                    self.rows[i][j0 : j1 + 1] = bytes([value]) * (j1 - j0 + 1)

    def index(self, x, y):
        i = math.floor((y - self.y0) / self.res)
        j = math.floor((x - self.x0) / self.res)
        return (i, j) if 0 <= i < self.ny and 0 <= j < self.nx else None

    def at(self, x, y):
        cell = self.index(x, y)
        return self.rows[cell[0]][cell[1]] if cell else 0

    def put(self, x, y, value):
        cell = self.index(x, y)
        if cell:
            self.rows[cell[0]][cell[1]] = value


def _runs(row):
    n, j = len(row), 0
    while j < n:
        a = row.find(1, j)
        if a < 0:
            return
        b = row.find(0, a)
        if b < 0:
            b = n
        yield a, b
        j = b


def _shift(rows, r, grow):
    out = []
    for row in rows:
        n, new = len(row), bytearray(len(row))
        for a, b in _runs(row):
            a, b = (max(0, a - r), min(n, b + r)) if grow else (a + r, b - r)
            if b > a:
                new[a:b] = b"\x01" * (b - a)
        out.append(new)
    return out


def _transpose(rows):
    return [bytearray(col) for col in zip(*rows)]


def _morph(rows, r, grow):
    """Separable square erosion or dilation with a (2r + 1)² window."""
    if r <= 0:
        return [bytearray(row) for row in rows]
    return _transpose(_shift(_transpose(_shift(rows, r, grow)), r, grow))


def _regions(rows, value):
    """4-connected components of cells equal to ``value``, as flat index lists."""
    ny, nx = len(rows), len(rows[0])
    flat = bytearray(b"".join(rows))
    want = value
    seen = bytearray(nx * ny)
    regions = []
    for start in range(nx * ny):
        if seen[start] or flat[start] != want:
            continue
        seen[start] = 1
        stack, cells = [start], []
        while stack:
            k = stack.pop()
            cells.append(k)
            i, j = divmod(k, nx)
            for n, ok in (
                (k - nx, i > 0),
                (k + nx, i < ny - 1),
                (k - 1, j > 0),
                (k + 1, j < nx - 1),
            ):
                if ok and not seen[n] and flat[n] == want:
                    seen[n] = 1
                    stack.append(n)
        regions.append(cells)
    return regions


def _trace(rows):
    """Closed boundary loops in corner coordinates (column, row), filled cells on the right."""
    ny = len(rows)
    edges = {}

    def add(a, b):
        edges.setdefault(a, []).append(b)

    for i, row in enumerate(rows):
        up = rows[i - 1] if i else None
        down = rows[i + 1] if i + 1 < ny else None
        for a, b in _runs(row):
            add((a, i + 1), (a, i))
            add((b, i), (b, i + 1))
            for j in range(a, b):
                if up is None or not up[j]:
                    add((j, i), (j + 1, i))
                if down is None or not down[j]:
                    add((j + 1, i + 1), (j, i + 1))
    loops = []
    while edges:
        start = next(iter(edges))
        loop, current, heading = [start], start, None
        while True:
            ends = edges.get(current)
            if not ends:
                break
            if len(ends) > 1 and heading:
                # Pinch vertex: turn right to stay on the current cell.
                right = (-heading[1], heading[0])
                ends.sort(key=lambda e: (e[0] - current[0], e[1] - current[1]) != right)
            nxt = ends.pop(0)
            if not ends:
                del edges[current]
            heading = (nxt[0] - current[0], nxt[1] - current[1])
            current = nxt
            if current == start:
                break
            loop.append(current)
        corners = [
            p
            for k, p in enumerate(loop)
            if (p[0] - loop[k - 1][0]) * (loop[(k + 1) % len(loop)][1] - p[1])
            != (p[1] - loop[k - 1][1]) * (loop[(k + 1) % len(loop)][0] - p[0])
        ]
        if len(corners) >= 4:
            loops.append(corners)
    return loops


def _segment_distance(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    n = dx * dx + dy * dy
    if n == 0:
        return math.dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / n))
    return math.dist(p, (ax + t * dx, ay + t * dy))


def _douglas(points, tol):
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        best, index = -1.0, None
        for k in range(a + 1, b):
            d = _segment_distance(points[k], points[a], points[b])
            if d > best:
                best, index = d, k
        if index is not None and best > tol:
            keep[index] = True
            stack += [(a, index), (index, b)]
    return [p for p, k in zip(points, keep) if k]


def _simplify(ring, tol):
    if len(ring) <= 4:
        return ring
    far = max(range(len(ring)), key=lambda k: math.dist(ring[0], ring[k]))
    first = _douglas(ring[: far + 1], tol)
    second = _douglas(ring[far:] + ring[:1], tol)
    return first[:-1] + second[:-1]


def _intersect(p, u, q, v):
    det = u[0] * v[1] - u[1] * v[0]
    if abs(det) < 1e-12:
        return None
    t = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / det
    return p[0] + t * u[0], p[1] + t * u[1]


def _project(point, origin, direction):
    t = (point[0] - origin[0]) * direction[0] + (point[1] - origin[1]) * direction[1]
    return origin[0] + t * direction[0], origin[1] + t * direction[1]


def _crosses(a, b, c, d):
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return (orient(a, b, c) > 1e-12) != (orient(a, b, d) > 1e-12) and (orient(c, d, a) > 1e-12) != (
        orient(c, d, b) > 1e-12
    )


def _simple(ring):
    n = len(ring)
    if n < 3:
        return False
    for i in range(n):
        a, b = ring[i], ring[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            if _crosses(a, b, ring[j], ring[(j + 1) % n]):
                return False
    return True


def _faces(walls):
    faces = []
    for x1, y1, x2, y2, t in walls:
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        for side in (-1, 1):
            faces.append(
                ((x1 - side * uy * t / 2, y1 + side * ux * t / 2), (ux, uy), length, t / 2)
            )
    return faces


def _fit(ring, faces, rects, res):
    """Move raster edges onto the wall faces or room edges they follow."""
    tol = max(2.5 * res, 0.1)
    xs = sorted({v for r in rects for v in (r[0], r[2])})
    ys = sorted({v for r in rects for v in (r[1], r[3])})
    lines, free, gaps = [], 0, []
    n = len(ring)
    for k in range(n):
        p, q = ring[k], ring[(k + 1) % n]
        length = math.dist(p, q)
        if length < 1e-9:
            lines.append(None)
            continue
        e = ((q[0] - p[0]) / length, (q[1] - p[1]) / length)
        best = None
        for origin, u, span, half in faces:
            if abs(u[0] * e[1] - u[1] * e[0]) > math.sin(math.radians(6)):
                continue
            dp = abs(u[0] * (p[1] - origin[1]) - u[1] * (p[0] - origin[0]))
            dq = abs(u[0] * (q[1] - origin[1]) - u[1] * (q[0] - origin[0]))
            if max(dp, dq) > tol:
                continue
            sp = (p[0] - origin[0]) * u[0] + (p[1] - origin[1]) * u[1]
            sq = (q[0] - origin[0]) * u[0] + (q[1] - origin[1]) * u[1]
            overlap = min(max(sp, sq), span + half) - max(min(sp, sq), -half)
            if overlap < 0.4 * length:
                continue
            if best is None or dp + dq < best[0]:
                best = dp + dq, origin, u
        if best:
            lines.append((best[1], best[2], "face"))
            continue
        if abs(e[1]) < 1e-9 or abs(e[0]) < 1e-9:
            horizontal = abs(e[1]) < 1e-9
            value = p[1] if horizontal else p[0]
            near = min(ys if horizontal else xs, key=lambda c: abs(c - value), default=value)
            if abs(near - value) <= 1.5 * res:
                value = near
            origin = (p[0], value) if horizontal else (value, p[1])
            lines.append((origin, e, "axis"))
            continue
        lines.append((p, e, "free"))
    sharp = math.sin(math.radians(8))

    def turn(a, b):
        return abs(a[1][0] * b[1][1] - a[1][1] * b[1][0])

    def face(k):
        return lines[k % n] is not None and lines[k % n][2] == "face"

    # Short raster jogs between two wall faces are wall-end nubs, not features:
    # the corner is where the faces meet.
    drop, corner, skip = set(), {}, set()
    for f in range(n):
        if not face(f):
            continue
        run, j = [], f + 1
        while not face(j) and len(run) < 3 and math.dist(ring[j % n], ring[(j + 1) % n]) < 0.2:
            run.append(j % n)
            j += 1
        if not run or not face(j) or j % n == f or turn(lines[f], lines[j % n]) <= sharp:
            continue
        x = _intersect(lines[f][0], lines[f][1], lines[j % n][0], lines[j % n][1])
        if x and math.dist(x, ring[run[0]]) <= 0.3:
            drop.update(run)
            corner[run[0]] = x
            skip.update((r + 1) % n for r in run)
    for k in range(n):
        if k in drop or lines[k] is None or lines[k][2] == "face":
            continue
        p, q = ring[k], ring[(k + 1) % n]
        if math.dist(p, q) > 0.6:
            gaps.append([*p, *q])
        if lines[k][2] == "free" and math.dist(p, q) > 0.3:
            free += 1
    out = []
    for k in range(n):
        if k in corner:
            out.append(corner[k])
            continue
        if k in skip:
            continue
        v, before, after = ring[k], lines[k - 1], lines[k]
        if before is None or after is None or before[2] == after[2] == "free":
            out.append(v)
            continue
        if turn(before, after) > sharp:
            x = _intersect(before[0], before[1], after[0], after[1])
            out.append(x if x and math.dist(x, v) <= max(0.5, 4 * res) else v)
        else:
            out += [_project(v, before[0], before[1]), _project(v, after[0], after[1])]
    fitted = _clean(out, 1e-6)
    merged = _straighten(fitted, COLLINEAR)
    if len(merged) < len(fitted) and _simple(merged):
        fitted = merged
    return fitted, free, gaps


def _straighten(ring, tol):
    """Drop vertices that lie on the chord between their neighbours.

    Consecutive edges fitted onto the same wall face meet at a vertex on that
    face; merging them keeps one straight edge per face. Only vertices within
    ``tol`` of the chord and between its ends are removed.
    """
    out = list(ring)
    changed = True
    while changed and len(out) > 3:
        changed = False
        k = 0
        while k < len(out) and len(out) > 3:
            a, b, c = out[k - 1], out[k], out[(k + 1) % len(out)]
            dx, dy = c[0] - a[0], c[1] - a[1]
            span = dx * dx + dy * dy
            along = (b[0] - a[0]) * dx + (b[1] - a[1]) * dy
            off = abs(dx * (b[1] - a[1]) - dy * (b[0] - a[0]))
            if span > 1e-12 and 0 < along < span and off <= tol * math.sqrt(span):
                del out[k]
                changed = True
            else:
                k += 1
    return out


def _grid(rooms, walls):
    xs = [v for r in rooms for v in (r[0], r[2])]
    ys = [v for r in rooms for v in (r[1], r[3])]
    for x1, y1, x2, y2, t in walls:
        xs += [x1 - t, x2 - t, x1 + t, x2 + t]
        ys += [y1 - t, y2 - t, y1 + t, y2 + t]
    margin = TOOTH + 1.0
    x0, y0 = min(xs) - margin, min(ys) - margin
    width, height = max(xs) + margin - x0, max(ys) + margin - y0
    res = max(0.05, math.sqrt(width * height / 400000))
    return _Grid(x0, y0, res, math.ceil(width / res) + 1, math.ceil(height / res) + 1)


def _shelter(index, walls, far):
    """Stretches of a wall's sides faced by a parallel wall within ``far``.

    A partition beside an exterior wall sees the exterior wall there, so its
    corridor is never mistaken for a stair step outside the building.
    """
    x1, y1, x2, y2, t = walls[index]
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    out = []
    for j, (a, b, c, d, u) in enumerate(walls):
        if j == index:
            continue
        span = math.hypot(c - a, d - b)
        if abs(ux * (d - b) - uy * (c - a)) > math.sin(math.radians(20)) * span:
            continue
        near = [ux * (y - y1) - uy * (x - x1) for x, y in ((a, b), (c, d))]
        mean = sum(near) / 2
        if near[0] * near[1] <= 0 or not t / 2 + u / 2 + 0.02 < abs(mean) <= far + u / 2:
            continue
        along = [ux * (x - x1) + uy * (y - y1) for x, y in ((a, b), (c, d))]
        out.append((1 if mean > 0 else -1, min(along) - u, max(along) + u))
    return out


def _trim(mask, body, walls):
    """Square stair steps off the outside of exterior inclined walls, fill them inside."""
    probe = mask.copy()
    res = mask.res
    step = res / 2
    for index, (x1, y1, x2, y2, t) in enumerate(walls):
        if not slanted((x1, y1, x2, y2)):
            continue
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 0.3:
            continue
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        nx, ny = -uy, ux
        h = t / 2
        reach = h + TOOTH
        far = reach + 0.2
        sheltered = _shelter(index, walls, far)
        extra = min(0.25, 0.25 * length)
        count = int((length + 2 * extra) / step) + 1
        for k in range(count):
            s = -extra + k * step
            px, py = x1 + ux * s, y1 + uy * s

            def ray(sign, start, end, pace=step):
                d, samples = start, []
                while d <= end + 1e-9:
                    samples.append((px + sign * nx * d, py + sign * ny * d, d))
                    d += pace
                return samples

            rays = {sign: ray(sign, h + res / 2, far, res) for sign in (-1, 1)}
            filled = {sign: [probe.at(x, y) for x, y, _ in rays[sign]] for sign in (-1, 1)}
            outward = None
            for sign in (-1, 1):
                if filled[sign][-1] or not filled[-sign][-1]:
                    continue
                if any(side == sign and a <= s <= b for side, a, b in sheltered):
                    continue
                # Steps reach at most TOOTH; floor beyond that is a separate part.
                cells = filled[sign]
                if any(v for (_, _, d), v in zip(rays[sign], cells) if d > reach):
                    continue
                first = cells.index(0)
                # Floor followed by another wall is a room, not a stair step.
                floor = blocked = False
                for x, y, _ in rays[sign][:first]:
                    if body.at(x, y):
                        blocked = floor
                        if blocked:
                            break
                    else:
                        floor = True
                if blocked:
                    continue
                outward = sign
            if outward is None:
                continue
            for x, y, _ in ray(outward, h, reach):
                if not body.at(x, y):
                    mask.put(x, y, 0)
            if -0.01 <= s <= length + 0.01:
                for x, y, d in ray(-outward, 0, TOOTH):
                    if d > h + 2 * res and body.at(x, y):
                        break
                    mask.put(x, y, 1)


def outline(level):
    """Return the exact footprint of a level.

    ``{"rings": [[(x, y), ...], ...], "voids": n, "free": n, "gaps": [...],
    "notes": [...]}``. Rings use the even-odd rule: outer boundaries and the
    enclosed voids that were kept open. ``free`` counts inclined edges that
    follow no wall; ``gaps`` lists outline edges without a wall face. Raises
    ``ValueError`` for malformed geometry.
    """
    walls, rooms = _walls(level), _rooms(level)
    if len(walls) > LIMITS["walls"] or len(rooms) > LIMITS["rooms"]:
        raise ValueError("Kat çok fazla duvar veya oda içeriyor; zemin dış hattı çıkarılamadı.")
    if not rooms:
        raise ValueError("Zemin dış hattı için en az bir oda gerekli.")
    grid = _grid(rooms, walls)
    res = grid.res
    for x0, y0, x1, y1, _, _ in rooms:
        grid.rect(x0, y0, x1, y1)
    cells = grid.copy()
    body = _Grid(grid.x0, grid.y0, res, grid.nx, grid.ny)
    square = _Grid(grid.x0, grid.y0, res, grid.nx, grid.ny)
    for x1, y1, x2, y2, t in walls:
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length * t / 2, (y2 - y1) / length * t / 2
        quad = [
            (x1 - ux + uy, y1 - uy - ux),
            (x2 + ux + uy, y2 + uy - ux),
            (x2 + ux - uy, y2 + uy + ux),
            (x1 - ux - uy, y1 - uy + ux),
        ]
        body.convex(quad)
        grid.convex(quad)
        if not slanted((x1, y1, x2, y2)):
            square.convex(quad)
    # Wall stubs that stand alone outside the rooms are not floor.
    spur = max(1, round(SPUR / 2 / res))
    opened = _morph(_morph(grid.rows, spur, False), spur, True)
    kept = [_union(a, b) for a, b in zip(opened, cells.rows)]
    # Inclined walls are handled by _trim; axis walls spanning a gap stay.
    _bridges(kept, grid.rows, square.rows)
    grid.rows = kept
    _trim(grid, body, walls)
    # Close slivers and pockets; keep wide enclosed voids open.
    width = grid.nx
    voids = 0
    holes = [r for r in _regions(grid.rows, 0) if not any(_border(k, grid.nx, grid.ny) for k in r)]
    hole_rows = [bytearray(grid.nx) for _ in range(grid.ny)]
    for region in holes:
        for k in region:
            i, j = divmod(k, width)
            hole_rows[i][j] = 1
    wide = _morph(hole_rows, max(1, round(NARROW / 2 / res)), False)
    for region in holes:
        big = len(region) * res * res > POCKET
        if big and any(wide[k // width][k % width] for k in region):
            voids += 1
            continue
        for k in region:
            grid.rows[k // width][k % width] = 1
    for region in _regions(grid.rows, 1):
        if len(region) * res * res < DEBRIS:
            for k in region:
                grid.rows[k // width][k % width] = 0
    faces = _faces(walls)
    rings, free, gaps = [], 0, []
    for loop in _trace(grid.rows):
        raw = _simplify([(grid.x0 + j * res, grid.y0 + i * res) for j, i in loop], 1.1 * res)
        if len(raw) < 3 or abs(area(raw)) < DEBRIS:
            continue
        fitted, loose, missing = _fit(raw, faces, rooms, res)
        if (
            len(fitted) >= 3
            and _simple(fitted)
            and (area(fitted) > 0) == (area(raw) > 0)
            and abs(area(fitted) - area(raw)) <= 0.08 * abs(area(raw)) + 1.0
        ):
            rings.append(fitted)
            free += loose
            gaps += missing
        else:
            rings.append(raw)
            free += sum(
                1
                for k in range(len(raw))
                if math.dist(raw[k - 1], raw[k]) > 0.3
                and raw[k - 1][0] != raw[k][0]
                and raw[k - 1][1] != raw[k][1]
            )
    notes = []
    if voids:
        notes.append(
            f"{voids} kapalı boşluk (avlu veya ışıklık olabilir) zeminsiz bırakıldı. Kontrol edin."
        )
    if free:
        notes.append(
            f"Eğik dış hatta {free} kenar bir duvara oturmuyor; zemin orada yaklaşık. Duvarları kontrol edin."
        )
    return dict(rings=rings, voids=voids, free=free, gaps=gaps, notes=notes)


def _bridges(kept, full, walls):
    """Restore wall pieces the stub opening cut that join floor on two sides.

    A stub sticks out of the building and touches the floor once. A wall
    across a gap between room cells touches it at both ends and still
    separates inside from outside, so cutting it would open a false slit
    from an enclosed gap or courtyard to the outside.
    """
    ny, nx = len(kept), len(kept[0])
    cut = []
    for k, f, w in zip(kept, full, walls):
        bits = int.from_bytes(f, "big") & int.from_bytes(w, "big") & ~int.from_bytes(k, "big")
        cut.append(bytearray(bits.to_bytes(nx, "big")))
    if not any(any(row) for row in cut):
        return
    for region in _regions(cut, 1):
        touch = set()
        for k in region:
            i, j = divmod(k, nx)
            for a, b in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
                if 0 <= a < ny and 0 <= b < nx and kept[a][b]:
                    touch.add((a, b))
        groups = 0
        while touch and groups < 2:
            groups += 1
            stack = [touch.pop()]
            while stack:
                a, b = stack.pop()
                for c in ((a + da, b + db) for da in (-1, 0, 1) for db in (-1, 0, 1)):
                    if c in touch:
                        touch.discard(c)
                        stack.append(c)
        if groups >= 2:
            for k in region:
                kept[k // nx][k % nx] = 1


def _union(a, b):
    n = len(a)
    return bytearray((int.from_bytes(a, "big") | int.from_bytes(b, "big")).to_bytes(n, "big"))


def _border(k, nx, ny):
    i, j = divmod(k, nx)
    return i == 0 or j == 0 or i == ny - 1 or j == nx - 1


def _bands(rings, cuts):
    """Yield (top, bottom, [trapezoid, ...]) strips of the even-odd region."""
    edges = [(a, b) for ring in rings for a, b in zip(ring, ring[1:] + ring[:1]) if a[1] != b[1]]
    if not any(rings):
        return
    ys = sorted({p[1] for ring in rings for p in ring} | set(cuts))
    low, high = min(p[1] for r in rings for p in r), max(p[1] for r in rings for p in r)
    ys = [y for y in ys if low <= y <= high]
    for top, bottom in zip(ys, ys[1:]):
        if bottom - top < 1e-7:
            continue
        mid = (top + bottom) / 2
        hits = []
        for (ax, ay), (bx, by) in edges:
            if (ay <= mid) != (by <= mid):
                slope = (bx - ax) / (by - ay)
                hits.append(
                    (ax + (mid - ay) * slope, ax + (top - ay) * slope, ax + (bottom - ay) * slope)
                )
        hits.sort()
        traps = []
        for left, right in zip(hits[::2], hits[1::2]):
            traps.append(
                _clean([(left[1], top), (right[1], top), (right[2], bottom), (left[2], bottom)])
            )
        yield top, bottom, [t for t in traps if t]


def _gap_kind(c, d, intervals, centre, rooms):
    best = None
    for a, b, kind, index in intervals:
        if kind is None:
            continue
        gap = max(0.0, a - d, c - b)
        if best is None or gap < best[0]:
            best = gap, kind, index
    if best:
        return best[1], best[2]
    x, y = centre
    best = None
    for x0, y0, x1, y1, kind, index in rooms:
        gap = math.hypot(max(0.0, x0 - x, x - x1), max(0.0, y0 - y, y - y1))
        if best is None or gap < best[0]:
            best = gap, kind, index
    return (best[1], best[2]) if best else ("other", None)


def cover(level, holes=(), shape=None):
    """Convex pieces ``(kind, room_index, polygon)`` that tile the footprint.

    Room cells are clipped to the outline, so steps beyond an inclined wall
    disappear; the strips between steps and the wall take the finish of the
    nearest room in the same strip. Earlier rooms win where cells overlap.
    ``holes`` are ``(x, y, w, d)`` stair voids left uncovered.
    """
    rooms = _rooms(level)
    holes = list(holes or ())
    if len(rooms) > LIMITS["rooms"] or len(holes) > LIMITS["holes"]:
        raise ValueError("Kat çok fazla oda veya boşluk içeriyor; zemin kaplaması çıkarılamadı.")
    shape = shape or outline(level)
    rings = _valid_rings(shape)
    voids = []
    for hole in holes:
        if (
            isinstance(hole, (list, tuple))
            and len(hole) == 4
            and all(map(_number, hole))
            and hole[2] > 0
            and hole[3] > 0
        ):
            x, y, w, d = (float(v) for v in hole)
            voids.append((x, y, x + w, y + d, None, None))
    cells = voids + rooms
    cuts = {v for r in cells for v in (r[1], r[3])}
    pieces = []
    for top, bottom, traps in _bands(rings, cuts):
        intervals = []
        for x0, y0, x1, y1, kind, index in cells:
            if y0 >= bottom - 1e-7 or y1 <= top + 1e-7:
                continue
            parts = [(x0, x1)]
            for a, b, _, _ in intervals:
                parts = [
                    piece
                    for c, d in parts
                    for piece in ((c, min(d, a)), (max(c, b), d))
                    if piece[1] - piece[0] > 1e-7
                ]
            intervals += [(c, d, kind, index) for c, d in parts]
        intervals.sort(key=lambda item: item[0])
        for trap in traps:
            low, high = min(p[0] for p in trap), max(p[0] for p in trap)
            # Only cells in this strip of floor lend their finish to its gaps.
            local = [item for item in intervals if item[1] > low and item[0] < high]
            cursor = low
            for a, b, kind, index in local:
                if a > cursor:
                    _emit(pieces, trap, cursor, a, top, bottom, local, rooms)
                if kind is not None:
                    poly = clip(trap, [(a, top), (b, top), (b, bottom), (a, bottom)])
                    if poly and abs(area(poly)) > 1e-6:
                        pieces.append((kind, index, poly))
                cursor = max(cursor, b)
            if cursor < high:
                _emit(pieces, trap, cursor, high, top, bottom, local, rooms)
    return pieces


def _valid_rings(shape):
    """Outline rings as float tuples; bounded so banding stays tractable."""
    message = "Zemin dış hattı geçersiz veya çok karmaşık; zemin kaplaması çıkarılamadı."
    rings = shape.get("rings") if isinstance(shape, dict) else None
    if not isinstance(rings, (list, tuple)) or len(rings) > LIMITS["points"]:
        raise ValueError(message)
    out, count = [], 0
    for ring in rings:
        if not isinstance(ring, (list, tuple)):
            raise ValueError(message)
        count += len(ring)
        if count > LIMITS["points"]:
            raise ValueError(message)
        points = []
        for p in ring:
            if (
                not isinstance(p, (list, tuple))
                or len(p) != 2
                or not all(_number(v, 1e5) for v in p)
            ):
                raise ValueError(message)
            points.append((float(p[0]), float(p[1])))
        if len(points) >= 3:
            out.append(points)
    return out


def _emit(pieces, trap, c, d, top, bottom, intervals, rooms):
    poly = clip(trap, [(c, top), (d, top), (d, bottom), (c, bottom)])
    if poly and abs(area(poly)) > 1e-6:
        kind, index = _gap_kind(c, d, intervals, ((c + d) / 2, (top + bottom) / 2), rooms)
        pieces.append((kind, index, poly))


def convex(rings):
    """Convex pieces of the outline alone, e.g. for a roof plate."""
    return [t for _, _, traps in _bands(rings, ()) for t in traps]


def _stagger(row):
    return random.Random(row * 7919 + 17).uniform(0.2, 1.7)


def finish(pieces, origin=(0.0, 0.0)):
    """Lay continuous board courses over the pieces.

    Returns ``{key: (material, [polygon, ...])}``: one entry per plank or tile,
    holding its fragments in plan metres. Planks run along +x in 0.196 m
    courses of 1.87 m boards with a staggered start per course; bath, kitchen
    and terrace floors use 0.65 m tiles. Joints are 1 mm.
    """
    groups = {}
    ox, oy = origin
    for kind, _, poly in pieces:
        tile = kind in TILED
        depth, width = (0.65, 0.65) if tile else (0.196, 1.87)
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        for row in range(math.floor((min(ys) - oy) / depth), math.ceil((max(ys) - oy) / depth)):
            shift = 0.0 if tile else _stagger(row)
            y0 = oy + row * depth
            first = math.floor((min(xs) - ox + shift) / width)
            last = math.ceil((max(xs) - ox + shift) / width)
            for col in range(first, last):
                x0 = ox - shift + col * width
                board = [
                    (x0 + 0.0005, y0 + 0.0005),
                    (x0 + width - 0.0005, y0 + 0.0005),
                    (x0 + width - 0.0005, y0 + depth - 0.0005),
                    (x0 + 0.0005, y0 + depth - 0.0005),
                ]
                part = clip(board, poly)
                if not part or abs(area(part)) < 1e-7:
                    continue
                if tile:
                    material = "slate" if kind == "terrace" else "tile"
                else:
                    material = "plank" + str(random.Random(row * 100003 + col).randrange(4))
                key = ("tile" if tile else "plank", material, row, col)
                groups.setdefault(key, (material, []))[1].append(part)
    return groups


def prisms(polys, z0, z1, offset=(0.0, 0.0)):
    """Mesh data ``(verts, faces)`` in Blender axes for extruded plan polygons.

    Plan (x, y) maps to (x - ox, -(y - oy)). Tops face +Z, sides face out;
    bottoms are omitted because slabs and boards rest on other geometry.
    """
    verts, faces = [], []
    ox, oy = offset
    for poly in polys:
        ring = [(x - ox, -(y - oy)) for x, y in poly]
        if area(ring) < 0:
            ring.reverse()
        n, base = len(ring), len(verts)
        verts += [(x, y, z0) for x, y in ring] + [(x, y, z1) for x, y in ring]
        faces.append(tuple(base + n + k for k in range(n)))
        for k in range(n):
            a, b = base + k, base + (k + 1) % n
            faces.append((a, b, b + n, a + n))
    return verts, faces
