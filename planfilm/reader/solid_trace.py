"""Trace continuous axial walls on solid, tinted or textured plan renders.

Walls are long dark strokes of a bounded, consistent width. Each darkness
cut yields one candidate: line openings keep straight runs, a transverse
run-length test drops fills and hairlines, collinear pieces are snapped and
bridged across doors and windows, and unanchored strokes are pruned. All
kernels are expressed in metres so native and reduced inputs agree.
"""

import cv2
import numpy as np

from . import vision
from .structure import Line

_CUTS = (215, 190, 165, 140, 120)


def _odd(n):
    return max(1, int(round(n)) | 1)


def _runlen(m):
    """Length of the horizontal run containing each pixel of a binary image."""
    h, w = m.shape
    p = np.zeros((h, w + 2), np.int8)
    p[:, 1:-1] = m > 0
    d = np.diff(p, axis=1)
    s, e = np.argwhere(d == 1), np.argwhere(d == -1)
    acc = np.zeros((h, w + 1), np.int32)
    n = e[:, 1] - s[:, 1]
    acc[s[:, 0], s[:, 1]] = n
    acc[e[:, 0], e[:, 1]] = -n
    return np.cumsum(acc, axis=1, dtype=np.int32)[:, :w]


def _strokes(ink, cut, ppm):
    b = (ink >= cut).astype(np.uint8)
    k = _odd(0.05 * ppm)
    b = cv2.morphologyEx(b, cv2.MORPH_CLOSE, np.ones((k, k), np.uint8))
    span = _odd(0.3 * ppm)
    tmin, tmax = max(2.0, 0.05 * ppm), max(4.0, 0.6 * ppm)
    kernel = np.ones((1, span), np.uint8)
    lines = []
    for vertical in (False, True):
        m = np.ascontiguousarray(b.T if vertical else b)
        run = cv2.morphologyEx(m, cv2.MORPH_OPEN, kernel)
        depth = _runlen(np.ascontiguousarray(run.T)).T
        keep = ((run > 0) & (depth >= tmin) & (depth <= tmax)).astype(np.uint8)
        keep = cv2.morphologyEx(keep, cv2.MORPH_OPEN, kernel)
        _, _, stats, cents = cv2.connectedComponentsWithStats(keep, connectivity=4)
        for (x, y, w, h, area), (_, cy) in zip(stats[1:].tolist(), cents[1:].tolist()):
            if w >= span and h <= tmax and w >= 2 * h:
                t = max(1, int(round(area / w)))
                lines.append(Line(vertical, int(round(cy)), int(x), int(x + w - 1), t))
    return lines


def _wmedian(values, weights):
    order = np.argsort(values)
    c = np.cumsum(np.asarray(weights, float)[order])
    return np.asarray(values)[order][np.searchsorted(c, c[-1] / 2)]


def _snap_axes(lines, tol):
    out = []
    for v in (False, True):
        clusters = []
        for line in sorted(
            (segment for segment in lines if segment.vertical == v),
            key=lambda segment: segment.axis,
        ):
            if clusters and line.axis - clusters[-1][0].axis <= tol:
                clusters[-1].append(line)
            else:
                clusters.append([line])
        for c in clusters:
            w = [max(1, segment.length) * segment.thickness for segment in c]
            a = int(round(np.average([segment.axis for segment in c], weights=w)))
            out += [Line(v, a, segment.start, segment.end, segment.thickness) for segment in c]
    return out


def _merge(lines, gap, closable=None):
    by = {}
    for line in lines:
        by.setdefault((line.vertical, line.axis), []).append(line)
    out = []
    for (v, a), group in by.items():
        group.sort(key=lambda segment: segment.start)
        merged = [Line(v, a, group[0].start, group[0].end, group[0].thickness)]
        for line in group[1:]:
            c = merged[-1]
            if line.start <= c.end + gap or (closable and closable(c, line)):
                c.end = max(c.end, line.end)
                c.thickness = max(c.thickness, line.thickness)
            else:
                merged.append(Line(v, a, line.start, line.end, line.thickness))
        out += merged
    return out


def _snap_ends(lines, d):
    for line in lines:
        perp = [
            o.axis
            for o in lines
            if o.vertical != line.vertical and o.start - d <= line.axis <= o.end + d
        ]
        for attr in ("start", "end"):
            p = getattr(line, attr)
            near = [a for a in perp if abs(a - p) <= d]
            if near:
                setattr(line, attr, min(near, key=lambda a: abs(a - p)))
    return [segment for segment in lines if segment.end > segment.start]


def _corner(line, p, lines, d):
    """Side of a perpendicular wall that ends at this endpoint, else 0."""
    for o in lines:
        if o.vertical != line.vertical and abs(o.axis - p) <= d:
            if abs(o.start - line.axis) <= d and o.end - line.axis > d:
                return 1
            if abs(o.end - line.axis) <= d and line.axis - o.start > d:
                return -1
    return 0


def _closer(lines, ink, ppm, d):
    def closable(a, b):
        low, high = a.end, b.start
        gap = high - low
        if gap > 5.5 * ppm:
            return False
        for line, p in ((a, low), (b, high)):
            side = _corner(line, p, lines, d)
            # A corner with a parallel wall just behind it is a notch or recess.
            if side and any(
                q.vertical == a.vertical
                and d < (q.axis - a.axis) * side <= 1.6 * ppm
                and min(high, q.end) - max(low, q.start) >= 0.7 * gap
                for q in lines
            ):
                return False
        if gap <= 3.3 * ppm:
            return True
        # Wide spans such as garage doors need drawn evidence inside the band.
        field = ink.T if a.vertical else ink
        r = max(1, max(a.thickness, b.thickness) // 2)
        band = field[max(0, a.axis - r) : a.axis + r + 1, low:high]
        return band.size > 0 and np.mean(band.max(axis=0) >= 90) >= 0.6

    return closable


def _anchored(line, p, lines, d):
    return any(
        o is not line
        and o.vertical != line.vertical
        and abs(o.axis - p) <= d
        and o.start - d <= line.axis <= o.end + d
        for o in lines
    )


def _main(lines, d):
    parent = list(range(len(lines)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, a in enumerate(lines):
        for j in range(i + 1, len(lines)):
            if vision._joins(a, lines[j], d):
                parent[find(i)] = find(j)
    sizes = {}
    for i, line in enumerate(lines):
        sizes[find(i)] = sizes.get(find(i), 0) + line.length
    best = max(sizes, key=sizes.get)
    return [segment for i, segment in enumerate(lines) if find(i) == best]


def _prune(lines, shape, ppm, d):
    h, w = shape
    lines = [segment for segment in lines if 2 < segment.axis < (w if segment.vertical else h) - 3]
    for _ in range(3):
        if not lines:
            break
        lines = [
            segment
            for segment in lines
            if segment.length >= 0.25 * ppm
            and (
                segment.length >= 3 * ppm
                or _anchored(segment, segment.start, lines, d)
                or _anchored(segment, segment.end, lines, d)
            )
        ]
        if lines:
            lines = _main(lines, d)
    return lines


def _glazing(ink, lines, ppm, d):
    """Close a free pair of ends or a short return only on twin drawn rails."""

    def rails(vertical, axis, start, end):
        field = ink.T if vertical else ink
        top = max(0, round(axis - 0.23 * ppm))
        band = field[top : round(axis + 0.23 * ppm) + 1, start:end]
        if not band.size:
            return None
        full = (band > 82).mean(axis=1) > 0.75
        changes = np.diff(full.astype(np.int8), prepend=0, append=0)
        spans = [
            (a + b - 1) / 2
            for a, b in zip(np.flatnonzero(changes == 1), np.flatnonzero(changes == -1))
        ]
        if len(spans) == 2 and 0.07 * ppm <= spans[1] - spans[0] <= 0.26 * ppm:
            return top + round(sum(spans) / 2), round(spans[1] - spans[0]) + 1
        return None

    for line in lines.copy():
        for side in ("start", "end"):
            tip = getattr(line, side)
            if _anchored(line, tip, lines, d):
                continue
            if line.length >= 2 * ppm:
                other = min(
                    (
                        o
                        for o in lines
                        if o.vertical == line.vertical
                        and 1.2 * ppm <= o.axis - line.axis <= 5.5 * ppm
                        and o.length >= 2 * ppm
                        and abs(getattr(o, side) - tip) <= d
                        and not _anchored(o, getattr(o, side), lines, d)
                    ),
                    key=lambda o: o.axis,
                    default=None,
                )
                if other is None:
                    continue
                rail = rails(
                    not line.vertical, (tip + getattr(other, side)) / 2, line.axis, other.axis
                )
                if rail:
                    axis, thick = rail
                    setattr(line, side, axis)
                    setattr(other, side, axis)
                    lines.append(Line(not line.vertical, axis, line.axis, other.axis, thick))
            elif line.length < 0.8 * ppm:
                direction = -1 if side == "start" else 1
                beyond = [
                    o
                    for o in lines
                    if o.vertical != line.vertical
                    and o.start <= line.axis <= o.end
                    and 0.8 * ppm < direction * (o.axis - tip) <= 5.5 * ppm
                ]
                if beyond:
                    end = min(beyond, key=lambda o: abs(o.axis - tip)).axis
                    rail = rails(line.vertical, line.axis, min(end, tip), max(end, tip))
                    if rail:
                        line.axis, line.thickness = rail
                        setattr(line, side, end)


def _drop_furniture(lines, ink, cut, ppm):
    """Reject short, floating returns merged through a shared wall across two rooms."""
    drop = set()
    for i, line in enumerate(lines):
        if line.length < 3 * ppm:
            continue
        across = [
            (j, o)
            for j, o in enumerate(lines)
            if o.vertical != line.vertical
            and line.start <= o.axis <= line.end
            and o.start <= line.axis <= o.end
        ]
        spines = [o for j, o in across if o.start + 0.5 * ppm < line.axis < o.end - 0.5 * ppm]
        if len(spines) != 1 or min(spines[0].axis - line.start, line.end - spines[0].axis) < ppm:
            continue
        returns = [(j, o) for j, o in across if o is not spines[0]]
        if not returns or any(
            o.length > 2 * ppm
            or any(
                _anchored(o, q, lines, 0.2 * ppm)
                for q in (o.start, o.end)
                if abs(q - line.axis) > 0.2 * ppm
            )
            for j, o in returns
        ):
            continue
        k = max(1, round(0.35 * line.thickness))
        band = (ink.T if line.vertical else ink)[
            max(0, line.axis - k) : line.axis + k + 1, line.start : line.end
        ]
        if band.size and (band >= cut).mean() < 0.4:
            drop.add(i)
            drop.update(j for j, o in returns)
    return [line for i, line in enumerate(lines) if i not in drop]


def _square_corners(lines, ppm, tol):
    """Draw a clipped corner of the house square.

    Under a sloping roof the outer walls stop short of the corner and a short
    wall steps in between them. Joined with the step at the next corner it would
    be a second outer wall inside the first. A recess with both sides drawn stays.
    """
    low, high = tol, 0.6 * ppm
    near = tol + max((line.thickness for line in lines), default=0) / 2
    for near_x in (min, max):
        for near_y in (min, max):
            long = [line for line in lines if line.length >= ppm]
            if len({line.vertical for line in long}) < 2:
                return lines
            x = near_x(line.axis for line in long if line.vertical)
            y = near_y(line.axis for line in long if not line.vertical)

            def reach(vertical, axis, corner, pick):
                """The wall on this axis next to the corner, its end and what is missing."""
                side = "start" if pick is min else "end"
                walls = [w for w in lines if w.vertical == vertical and w.axis == axis]
                wall = pick(walls, key=lambda w: getattr(w, side))
                missing = getattr(wall, side) - corner
                return wall, side, missing if pick is min else -missing

            upright, end_y, gap_y = reach(True, x, y, near_y)
            level, end_x, gap_x = reach(False, y, x, near_x)
            if not (low < gap_x <= high and low < gap_y <= high):
                continue
            steps = [
                line
                for line in lines
                # In a plain corner each wall may stop at the face of the other.
                if line is not upright
                and line is not level
                and line.length <= 1.5 * ppm
                and (
                    abs(line.axis - getattr(level, end_x)) <= near
                    and min(abs(line.start - y), abs(line.end - y)) <= near
                    if line.vertical
                    else abs(line.axis - getattr(upright, end_y)) <= near
                    and min(abs(line.start - x), abs(line.end - x)) <= near
                )
            ]
            if len({line.vertical for line in steps}) == 1:
                setattr(upright, end_y, y)
                setattr(level, end_x, x)
                lines = [line for line in lines if line not in steps]
    return lines


def _corner_windows(lines, ink, ppm, tol):
    """Walls that are window all the way from one corner to the next, as beside a bay."""
    found = []
    for vertical in (False, True):
        field = ink.T if vertical else ink
        along = [o for o in lines if o.vertical == vertical]
        across = sorted((o for o in lines if o.vertical != vertical), key=lambda o: o.axis)
        for i, a in enumerate(across):
            for b in across[i + 1 :]:
                if not 0.5 * ppm <= b.axis - a.axis <= 1.8 * ppm:
                    continue
                ends = [(p, q) for p in (a.start, a.end) for q in (b.start, b.end)]
                p, q = min(ends, key=lambda pair: abs(pair[0] - pair[1]))
                if abs(p - q) > tol + (a.thickness + b.thickness) / 2:
                    continue
                axis = round((p + q) / 2)
                beside = [
                    o
                    for o in along
                    if min(o.end, b.axis) - max(o.start, a.axis) > 0.5 * (b.axis - a.axis)
                ]
                # Only the outside of the house, where no wall lies further out.
                if any(o.axis <= axis + 2 * tol for o in beside) and any(
                    o.axis >= axis - 2 * tol for o in beside
                ):
                    continue
                stub = min(along, key=lambda o: abs(o.axis - axis), default=None)
                if stub and abs(stub.axis - axis) <= 2 * tol:
                    axis = stub.axis
                thick = max(2, min(a.thickness, b.thickness))
                band = field[max(0, axis - thick) : axis + thick + 1, a.axis : b.axis]
                if band.size and ((band > 90).mean(axis=1) > 0.85).any():
                    found.append(Line(vertical, axis, a.axis, b.axis, thick))
    return lines + found


def _candidate(ink, cut, ppm):
    tol, d = max(2.0, 0.12 * ppm), max(3.0, 0.3 * ppm)
    lines = _strokes(ink, cut, ppm)
    if not 4 <= len(lines) <= 350:
        return None
    ref = [segment for segment in lines if segment.length >= ppm] or lines
    med = _wmedian([segment.thickness for segment in ref], [segment.length for segment in ref])
    lines = [segment for segment in lines if segment.thickness >= 0.45 * med]
    # Join two short door jambs before snapping. Otherwise the shorter jamb
    # can collapse onto a nearby junction and the porch is bridged instead.
    lines = _merge(_snap_axes(lines, tol), 2)
    lines = _square_corners(lines, ppm, tol)
    jambs = _merge(lines, 1.8 * ppm)
    lines = _merge(lines, 2, _closer(jambs, ink, ppm, d))
    lines = _snap_ends(lines, d)
    lines = _merge(lines, 2, _closer(lines, ink, ppm, d))
    lines = _corner_windows(_merge(_snap_ends(lines, d), 2), ink, ppm, tol)
    lines = _merge(_snap_ends(lines, d), 2)
    lines = _prune(lines, ink.shape, ppm, d)
    lines = _drop_furniture(lines, ink, cut, ppm)
    if min(sum(segment.vertical == v for segment in lines) for v in (True, False)) < 2:
        return None
    xs0, ys0, xs1, ys1 = zip(*(segment.coords() for segment in lines))
    bounds = (min(xs0), min(ys0), max(xs1), max(ys1))
    if vision._rooms(lines, bounds)[1]:
        _glazing(ink, lines, ppm, d)
    return bounds, lines


def trace(ink, width_m):
    """Strongest strokes first, stopping as soon as geometry and entry agree."""
    ppm = 0.9 * ink.shape[1] / width_m
    if not 8 <= ppm <= 300:
        return
    for cut in _CUTS:
        candidate = _candidate(ink, cut, ppm)
        if candidate:
            yield candidate
