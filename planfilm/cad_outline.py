"""Envelopes of fragmented double-line CAD outlines.

The rectangle search in :mod:`planfilm.double_lines` needs a single paired
stroke along most of every side. Exported plans often interrupt a facade at
an entrance or step it around an L-shaped recess. These helpers first chain
collinear paired pieces into rectangle sides and, failing that, flood a grid
of long wall axes from outside to find a rectilinear footprint.

Interruptions are bridged only to define the envelope. They are returned as
opening candidates, so the drawing itself decides whether a doorway is there.
Every function works on first-pass ``[axis, start, end, thickness]`` walls.
"""

import bisect

import cv2
import numpy as np

# Pieces combined into one rectangle side; bounds the candidate count.
_MAX_PIECES = 8


def _union(spans):
    merged = []
    for s, e in sorted(spans):
        if merged and s <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], e)
        else:
            merged.append([s, e])
    return merged


def _covered(spans, lo, hi):
    return sum(max(0.0, min(hi, e) - max(lo, s)) for s, e in spans)


def _holes(spans, lo, hi):
    """Uncovered intervals of [lo, hi] for sorted disjoint spans."""
    holes, cur = [], lo
    for s, e in spans:
        if s > cur:
            holes.append((cur, min(s, hi)))
        cur = max(cur, e)
        if cur >= hi:
            break
    if cur < hi:
        holes.append((cur, hi))
    return [(a, b) for a, b in holes if b > a]


def _weighted(group):
    weight = sum(w[2] - w[1] for w in group)
    return sum(w[0] * (w[2] - w[1]) for w in group) / weight


def _groups(walls, tol):
    groups = []
    for wall in sorted(walls):
        if groups and wall[0] - groups[-1][0][0] <= tol:
            groups[-1].append(wall)
        else:
            groups.append([wall])
    return groups


def _inner(hor, ver, left, top, right, bottom, tol):
    return sum(
        w[2] - w[1]
        for walls, lo, hi in ((hor, top, bottom), (ver, left, right))
        for w in walls
        if lo + tol < w[0] < hi - tol
    )


def _chains(walls, short, tol=2.5):
    """Runs of consecutive collinear pieces as (axis, start, end, covered, holes)."""
    found = []
    for group in _groups(walls, tol):
        spans = _union((w[1], w[2]) for w in group)
        axis = _weighted(group)
        for i in range(len(spans)):
            for j in range(i, min(len(spans), i + _MAX_PIECES)):
                part = spans[i : j + 1]
                start, end = part[0][0], part[-1][1]
                covered = sum(e - s for s, e in part)
                if end - start < short * 0.2 or covered < 0.6 * (end - start):
                    continue
                holes = [(a[1], b[0]) for a, b in zip(part, part[1:])]
                found.append((axis, start, end, covered, holes))
    return found


def _fits(chain, lo, hi, tol):
    """A chained side stays within the corners, mostly drawn, with no wide hole."""
    _, start, end, covered, holes = chain
    span = hi - lo
    if start < lo - tol or end > hi + tol or covered < 0.6 * span:
        return False
    widest = max([b - a for a, b in holes] + [start - lo, hi - end])
    return widest <= 0.2 * span


def chain_frame(hor, ver, short, extent):
    """Smallest rectangle whose sides are chains of collinear paired pieces.

    Returns ((left, top, right, bottom), gaps) with gaps as
    (vertical, axis, start, end) interruptions along the sides, or None.
    """
    hs, vs = _chains(hor, short), _chains(ver, short)
    if not hs or not vs or max(len(hs), len(vs)) > 48:
        return None
    best = None
    for top in hs:
        for bottom in hs:
            height = bottom[0] - top[0]
            if height < short * 0.15:
                continue
            # Prefilter with the loosest tolerance any width could give.
            loose = 0.03 * max(height, extent)
            sides = [c for c in vs if _fits(c, top[0], bottom[0], loose)]
            for left in sides:
                for right in sides:
                    width = right[0] - left[0]
                    if width < short * 0.25 or (best is not None and width * height >= best[0]):
                        continue
                    tol = 0.03 * max(width, height)
                    if not (
                        _fits(top, left[0], right[0], tol)
                        and _fits(bottom, left[0], right[0], tol)
                        and _fits(left, top[0], bottom[0], tol)
                        and _fits(right, top[0], bottom[0], tol)
                    ):
                        continue
                    if _inner(hor, ver, left[0], top[0], right[0], bottom[0], tol) < 0.4 * (
                        width + height
                    ):
                        continue
                    best = (width * height, (left, top, right, bottom))
    if best is None:
        return None
    left, top, right, bottom = best[1]
    gaps = []
    for vertical, chain, lo, hi in (
        (True, left, top[0], bottom[0]),
        (True, right, top[0], bottom[0]),
        (False, top, left[0], right[0]),
        (False, bottom, left[0], right[0]),
    ):
        ends = [(lo, chain[1]), (chain[2], hi)]
        gaps.extend((vertical, chain[0], a, b) for a, b in chain[4] + ends if b - a > 2)
    return (left[0], top[0], right[0], bottom[0]), gaps


class Footprint:
    """Rectilinear building outline on a grid of wall axes."""

    def __init__(self, xs, ys, inside, edges, gaps):
        self.xs, self.ys, self.inside = list(xs), list(ys), inside
        self.edges, self.gaps = edges, gaps

    @property
    def bounds(self):
        return self.xs[0], self.ys[0], self.xs[-1], self.ys[-1]

    def remap(self, xmap, ymap):
        """Move envelope axes to refined positions, keeping the grid order."""
        xs = [xmap.get(x, x) for x in self.xs]
        ys = [ymap.get(y, y) for y in self.ys]
        if xs != sorted(xs) or ys != sorted(ys):
            return self
        edges = []
        for vertical, axis, s, e in self.edges:
            across, along = (xmap, ymap) if vertical else (ymap, xmap)
            edges.append((vertical, across.get(axis, axis), along.get(s, s), along.get(e, e)))
        return Footprint(xs, ys, self.inside, edges, self.gaps)

    def clip(self, vertical, axis, start, end, pad):
        """Parts of a wall that lie inside the footprint, allowing ``pad`` slack."""
        across, along = (self.xs, self.ys) if vertical else (self.ys, self.xs)
        grid = self.inside.T if vertical else self.inside
        rows = [r for r in range(len(across) - 1) if across[r] - pad <= axis <= across[r + 1] + pad]
        if not rows:
            return []
        spans = []
        for c in range(len(along) - 1):
            if any(grid[r, c] for r in rows):
                spans.append((along[c], along[c + 1]))
        return [
            (max(start, s), min(end, e)) for s, e in _union(spans) if min(end, e) > max(start, s)
        ]

    def contains(self, x, y):
        col = bisect.bisect_right(self.xs, x) - 1
        row = bisect.bisect_right(self.ys, y) - 1
        rows, cols = self.inside.shape
        return 0 <= row < rows and 0 <= col < cols and bool(self.inside[row, col])


def _clusters(walls, loose, short):
    """Nearby parallel axes as (axis, union of spans) when long enough to matter."""
    groups = []
    for wall in sorted(walls):
        if groups and wall[0] - groups[-1][-1][0] <= loose:
            groups[-1].append(wall)
        else:
            groups.append([wall])
    found = []
    for group in groups:
        spans = _union((w[1], w[2]) for w in group)
        if sum(e - s for s, e in spans) >= short * 0.2:
            found.append((_weighted(group), spans))
    return found


def _bridged(clusters, crossing, door):
    """Close doorway-sized holes and corner gaps, for the envelope only."""
    result = []
    for axis, spans in clusters:
        merged = []
        for s, e in spans:
            if merged and s - merged[-1][1] <= door:
                merged[-1][1] = max(merged[-1][1], e)
            else:
                merged.append([s, e])
        meets = [c for c, other in crossing if any(s - door <= axis <= e + door for s, e in other)]
        for span in merged:
            before = [c for c in meets if span[0] - door <= c <= span[0]]
            after = [c for c in meets if span[1] <= c <= span[1] + door]
            span[0] = max(before, default=span[0])
            span[1] = min(after, default=span[1])
        result.append((axis, _union(merged)))
    return result


def _runs(flags):
    runs, begin = [], None
    for i, flag in enumerate(list(flags) + [False]):
        if flag and begin is None:
            begin = i
        elif not flag and begin is not None:
            runs.append((begin, i))
            begin = None
    return runs


def _flood(xc, yc, hor, ver, short, width_m):
    xs, ys = [a for a, _ in xc], [a for a, _ in yc]
    if len(xs) < 3 or len(ys) < 3 or len(xs) * len(ys) > 4000:
        return None
    width, height = xs[-1] - xs[0], ys[-1] - ys[0]
    if min(width, height) < short * 0.25:
        return None
    ppm = width / width_m
    door = min(2.6 * ppm, 0.2 * short)
    xb, yb = _bridged(xc, yc, door), _bridged(yc, xc, door)
    rows, cols = len(ys) - 1, len(xs) - 1
    grid = np.ones((rows * 2 + 3, cols * 2 + 3), np.uint8)
    grid[1::2, 1::2] = 0
    for i, (_, spans) in enumerate(xb):
        for j in range(rows):
            if _covered(spans, ys[j], ys[j + 1]) >= 0.6 * (ys[j + 1] - ys[j]):
                grid[2 * j + 2, 2 * i + 1] = 0
    for j, (_, spans) in enumerate(yb):
        for i in range(cols):
            if _covered(spans, xs[i], xs[i + 1]) >= 0.6 * (xs[i + 1] - xs[i]):
                grid[2 * j + 1, 2 * i + 2] = 0
    _, labels = cv2.connectedComponents(grid, connectivity=4)
    inside = labels[2:-1:2, 2:-1:2] != labels[0, 0]
    if not inside.any() or cv2.connectedComponents(inside.astype(np.uint8), connectivity=4)[0] != 2:
        return None
    # Dimension lines may extend the grid beyond the enclosed building.
    r, c = np.flatnonzero(inside.any(axis=1)), np.flatnonzero(inside.any(axis=0))
    inside = inside[r[0] : r[-1] + 1, c[0] : c[-1] + 1]
    xs, xc = xs[c[0] : c[-1] + 2], xc[c[0] : c[-1] + 2]
    ys, yc = ys[r[0] : r[-1] + 2], yc[r[0] : r[-1] + 2]
    width, height = xs[-1] - xs[0], ys[-1] - ys[0]
    if min(width, height) < short * 0.25:
        return None
    padded = np.pad(inside, 1)
    vb = padded[1:-1, :-1] != padded[1:-1, 1:]
    hb = padded[:-1, 1:-1] != padded[1:, 1:-1]
    nv = np.pad(vb, ((1, 1), (0, 0)))
    nv = nv[:-1].astype(int) + nv[1:]
    nh = np.pad(hb, ((0, 0), (1, 1)))
    nh = nh[:, :-1].astype(int) + nh[:, 1:]
    if ((nv == 2) & (nh == 2)).any():
        return None
    corners = int(((nv == 1) & (nh == 1)).sum())
    edges, gaps = [], []
    drawn = total = 0.0
    for vertical, flags, clusters, along in ((True, vb.T, xc, ys), (False, hb, yc, xs)):
        for i, line in enumerate(flags):
            axis, spans = clusters[i]
            for a, b in _runs(line):
                s, e = along[a], along[b]
                edges.append((vertical, axis, s, e))
                total += e - s
                drawn += _covered(spans, s, e)
                gaps.extend(
                    (vertical, axis, p, q) for p, q in _holes(spans, s, e) if q - p >= 0.4 * ppm
                )
    area = sum((xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j]) for j, i in zip(*np.nonzero(inside)))
    shape = Footprint(xs, ys, inside, edges, gaps)
    if corners == 4:
        return "box"
    if not 6 <= corners <= 8 or drawn < 0.7 * total or area < 0.45 * width * height:
        return None
    tol = 0.03 * max(width, height)

    def on_edge(vertical, wall):
        return any(
            v == vertical and abs(wall[0] - a) <= tol and min(e, wall[2]) - max(s, wall[1]) > 0
            for v, a, s, e in edges
        )

    inner = 0.0
    for vertical, walls in ((False, hor), (True, ver)):
        for wall in walls:
            mid = (wall[1] + wall[2]) / 2
            point = (wall[0], mid) if vertical else (mid, wall[0])
            if not on_edge(vertical, wall) and shape.contains(*point):
                inner += wall[2] - wall[1]
    if inner < 0.4 * (width + height):
        return None
    return shape


def footprint(hor, ver, short, width_m):
    """Rectilinear (L, T, stepped) envelope of long paired axes, or None.

    The outline must be one simple polygon with 6 to 8 corners, mostly drawn
    with paired strokes and with partitions inside. A closed rectangle such as
    a sheet border is peeled off once so a stepped building inside is found.
    """
    loose = max(4, round(short * 0.03))
    xc, yc = _clusters(ver, loose, short), _clusters(hor, loose, short)
    for _ in range(2):
        found = _flood(xc, yc, hor, ver, short, width_m)
        if found != "box":
            return found
        xc, yc = xc[1:-1], yc[1:-1]
    return None
