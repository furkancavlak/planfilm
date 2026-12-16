"""Find secondary outlines in orthogonal drawings using local raster evidence."""

from dataclasses import dataclass, replace

import cv2
import numpy as np


@dataclass
class Line:
    vertical: bool
    axis: int
    start: int
    end: int
    thickness: int

    @property
    def length(self):
        return self.end - self.start

    def coords(self):
        if self.vertical:
            return self.axis, self.start, self.axis, self.end
        return self.start, self.axis, self.end, self.axis


def _deck(ink, line, wall):
    # A railing beside a row of dimensions has few evenly spaced transverse strokes.
    left, right = sorted((line.axis, wall))
    # Dimension lines parallel to and beyond the rail can see the same
    # pattern further in. Require strokes to reach the outside edge.
    if line.axis == left:
        right = min(right, left + max(18, round((right - left) * 0.38)))
    else:
        left = max(left, right - max(18, round((right - left) * 0.38)))
    inset = max(1, round((right - left) * 0.04))
    patch = ink[line.start : line.end, left + inset : right - inset]
    if min(patch.shape) < 8:
        return False
    rows = np.flatnonzero((patch > 70).mean(axis=1) > 0.7)
    ticks = [round(r.mean()) for r in np.split(rows, np.where(np.diff(rows) > 1)[0] + 1) if len(r)]
    if len(ticks) < 14 or ticks[-1] - ticks[0] < 0.7 * line.length:
        return False
    spacing = np.diff(ticks)
    return np.mean(np.abs(spacing - np.median(spacing)) <= 1) > 0.7


def balconies(ink, panels, rails):
    """Match edge outlines to long facade walls. Each floor needs its own outline."""
    candidates = []
    for i, ((a, b, c, d), lines) in enumerate(panels):
        w, h = c - a, d - b
        for edge, sign in ((a, 1), (c, -1)):
            for v in rails:
                if not (
                    0.4 * h < v.length
                    and b - 0.02 * h <= v.start
                    and v.end <= d + 0.02 * h
                    and -0.21 * w < (v.axis - edge) * sign < 0.035 * w
                ):
                    continue
                walls = [
                    s
                    for s in lines
                    if s.vertical
                    and s.length > 0.55 * h
                    and 0.04 * w < (s.axis - v.axis) * sign < 0.32 * w
                    and min(s.end, v.end) - max(s.start, v.start) > 0.65 * v.length
                ]
                if not walls:
                    continue
                wall = min(walls, key=lambda s: abs(s.axis - v.axis)).axis
                candidates.append((i, sign, v, wall, _deck(ink, v, wall)))
    result = [{} for _ in panels]
    for i, sign, v, wall, deck in sorted(candidates, key=lambda x: x[-1], reverse=True):
        # Landscaped and decked balconies often stack. Match both ends and the
        # inner wall, never transfer an unsupported balcony onto a blank storey.
        if not deck and not any(
            j != i
            and good
            and side == sign
            and max(
                abs(v.axis - u.axis),
                abs(v.length - u.length),
                abs(wall - inner),
                abs(v.start - panels[i][0][1] - u.start + panels[j][0][1]),
            )
            < 0.035 * v.length
            for j, side, u, inner, good in candidates
        ):
            continue
        result[i].setdefault(sign, (v, wall))
    return result


def expanded(bounds, decks):
    a, b, c, d = bounds
    # A heavy slab can project a few pixels beyond the terrace.
    if 1 in decks and abs(decks[1][0].axis - a) < 0.01 * (c - a):
        a = decks[1][0].axis
    for line, _ in decks.values():
        a, b, c, d = min(a, line.axis), min(b, line.start), max(c, line.axis), max(d, line.end)
    return a, b, c, d


def _stairwell(ink, bounds, ppm):
    """A dense stair symbol must also exhibit repeated treads at plausible spacing."""
    x, y, r, d = bounds
    loc = ink[y:d, x:r]
    k = round(0.7 * ppm)
    if k < 7 or k > min(loc.shape) // 2:
        return
    mask = (cv2.blur(loc, (k, k)) > 86).astype("uint8")
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    _, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    for left_x, t, w, h, _ in stats[1:].tolist():
        if not (1.25 * ppm < w < 4 * ppm and 1.8 * ppm < h < 5 * ppm):
            continue
        inset = round(0.2 * ppm)
        p = loc[t : t + h, left_x + inset : left_x + w - inset].mean(axis=1)
        if p.std() < 10:
            continue
        for lag in range(round(0.22 * ppm), round(0.39 * ppm)):
            a, b = p[:-lag], p[lag:]
            if min(a.std(), b.std()) > 1 and np.corrcoef(a, b)[0, 1] > 0.65:
                return x + left_x, y + t, x + left_x + w, y + t + h


def _clean(ink, lines, ppm, left, right):
    """Cull furnishing marks and trim facade extensions at a balcony junction."""
    result = []
    for line in lines:
        s = replace(line)
        if s.vertical and not left <= s.axis <= right:
            continue
        field = ink.T if s.vertical else ink
        k = s.thickness // 2
        strip = field[max(0, s.axis - k) : s.axis + k + 1, s.start : s.end]
        profile = strip.mean(axis=0)
        continuity = (strip > 152).mean(axis=1)
        if (
            max(continuity) < 0.65
            or (s.thickness < 0.5 * ppm and np.mean(profile < 52) > 0.15)
            or (s.thickness < 0.2 * ppm and np.percentile(profile, 10) < 58)
        ):
            continue
        if not s.vertical:
            s.start, s.end = max(left, s.start), min(right, s.end)
        if s.length < 0.35 * ppm:
            continue
        if s.thickness > 0.5 * ppm and np.mean(profile < 52) > 0.15:
            s.axis += int(continuity.argmax()) - k
        s.thickness = min(s.thickness, max(2, round(0.31 * ppm)))
        result.append(s)
    for s in result:
        if s.vertical and s.axis in (left, right):
            joints = [
                h.axis
                for h in result
                if not h.vertical and h.start <= s.axis <= h.end and 0 <= s.end - h.axis < 1.5 * ppm
            ]
            if joints:
                s.end = max(joints)
    merged = []
    for s in sorted(result, key=lambda s: (s.vertical, s.axis, s.start)):
        twin = next(
            (
                old
                for old in merged
                if old.vertical == s.vertical
                and abs(old.axis - s.axis) < 0.15 * ppm
                and max(old.start, s.start) - min(old.end, s.end) <= 1.05 * ppm
            ),
            None,
        )
        if twin:
            twin.start, twin.end = min(s.start, twin.start), max(s.end, twin.end)
        elif not any(
            old.vertical == s.vertical
            and abs(old.axis - s.axis) < 0.5 * ppm
            and abs(s.start - old.start) + abs(s.end - old.end) < 0.15 * ppm
            and old.thickness >= s.thickness
            for old in merged
        ):
            merged.append(s)
    # Align offset strokes on the same wall before a flood fill. Even a
    # one-pixel channel can join the entire kitchen to the hall.
    for v in (s for s in merged if s.vertical):
        peers = [s for s in merged if s.vertical and abs(s.axis - v.axis) < 0.12 * ppm]
        v.axis = max(peers, key=lambda s: s.length).axis
    for h in (s for s in merged if not s.vertical):
        for attr in ("start", "end"):
            near = [
                v.axis
                for v in merged
                if v.vertical
                and abs(v.axis - getattr(h, attr)) < 0.25 * ppm
                and v.start - 0.2 * ppm <= h.axis <= v.end + 0.2 * ppm
            ]
            if near:
                setattr(h, attr, min(near, key=lambda x: abs(x - getattr(h, attr))))
    return merged


def _edge(ink, axis, start, end, ppm):
    k = round(0.32 * ppm)
    left = max(0, axis - k)
    strength = (ink[start:end, left : axis + k + 1] > 152).mean(axis=0)
    if not len(strength) or max(strength) < 0.75:
        return None
    return left + int(strength.argmax())


def _joints(ink, lines, ppm):
    # Recover missing thin returns joining the ends of horizontal partitions.
    horizontals = [s for s in lines if not s.vertical]
    for h in horizontals:
        for x in (h.start, h.end):
            if any(
                v.vertical
                and abs(v.axis - x) < 0.48 * ppm
                and v.start - 0.2 * ppm <= h.axis <= v.end + 0.2 * ppm
                for v in lines
            ):
                continue
            for g in sorted(horizontals, key=lambda g: abs(g.axis - h.axis)):
                top, bottom = sorted((h.axis, g.axis))
                if not (0.5 * ppm < bottom - top < 3 * ppm and g.start <= x <= g.end):
                    continue
                edge = _edge(ink, x, top, bottom, ppm)
                if edge is not None:
                    matching = [
                        v.axis for v in lines if v.vertical and abs(v.axis - edge) < 0.12 * ppm
                    ]
                    aligned = matching[0] if matching else edge
                    lines.append(Line(True, aligned, top, bottom, round(0.15 * ppm)))
                    if h.start == x:
                        h.start = aligned
                    elif h.end == x:
                        h.end = aligned
                    break


def _stairs(ink, lines, stair, ppm):
    left_x, t, r, b = stair
    base = [
        h.axis
        for h in lines
        if not h.vertical
        and b <= h.axis < b + 1.8 * ppm
        and h.start <= left_x + 0.3 * ppm
        and h.end >= r - 0.3 * ppm
    ]
    if not base:
        return
    end = min(base)
    sides = []
    for edge in (left_x, r):
        side = next(
            (
                s
                for s in lines
                if s.vertical and abs(s.axis - edge) < 0.35 * ppm and abs(s.end - end) < 0.2 * ppm
            ),
            None,
        )
        if not side:
            axis = _edge(ink, edge, t, b, ppm)
            if axis is None:
                return
            side = Line(True, axis, t, end, round(0.15 * ppm))
        sides.append(side)
    # A hatched side wall has two dark outlines. Follow their centre
    # instead of the dense band of stair symbols on the inside.
    for side, outer in zip(sides, (-1, 1)):
        radius = round(0.32 * ppm)
        origin = max(0, side.axis - radius)
        score = ink[t:b, origin : side.axis + radius + 1].mean(axis=0)
        pairs = [
            (score[i] + score[j] + outer * 12 * (i + j) / 2, origin + round((i + j) / 2))
            for i in range(len(score))
            for j in range(i + max(2, round(0.1 * ppm)), min(i + round(0.18 * ppm), len(score)))
            if min(score[i], score[j]) > 135 and score[i + 1 : j].min() < 120
        ]
        if pairs:
            old = side.axis
            side.axis = max(pairs)[1]
            side.thickness = round(0.15 * ppm)
            for h in lines:
                if not h.vertical and h.start == old:
                    h.start = side.axis
                if not h.vertical and h.end == old:
                    h.end = side.axis
    left, right = sides
    if right.axis - left.axis < ppm:
        return
    for side in sides:
        # A second stroke at the inside edge of the stair wall is its
        # lining, not another room a few centimetres wide.
        lines[:] = [
            v
            for v in lines
            if v is side
            or not (
                v.vertical
                and abs(v.axis - side.axis) < 0.2 * ppm
                and abs(v.start - side.start) < 0.25 * ppm
                and abs(v.end - end) < 0.2 * ppm
            )
        ]
        if side not in lines:
            lines.append(side)
        for h in lines:
            if (
                not h.vertical
                and abs(h.start - side.axis) < 0.18 * ppm
                and 0 <= side.start - h.axis < ppm
            ):
                side.start = h.axis
                h.start = side.axis
    # A long slab mark may cross the shaft. Stop at the last actual return.
    for h in list(lines):
        if not h.vertical and t < h.axis < end and left.axis < h.end <= right.axis + 0.2 * ppm:
            joins = [
                v.axis
                for v in lines
                if v.vertical
                and h.start < v.axis < left.axis
                and min(abs(v.start - h.axis), abs(v.end - h.axis)) < 0.2 * ppm
            ]
            if joins:
                joint = max(joins)
                # A stair landing can have a narrow return of its own.
                # Require a continuous line up to the shaft on this floor.
                inset = round(0.18 * ppm)
                strip = ink[max(0, h.axis - inset) : h.axis + inset + 1, joint : left.axis]
                if (
                    left.axis - joint > 0.6 * ppm
                    and len(strip)
                    and max((strip > 143).mean(axis=1)) > 0.85
                ):
                    lines.append(Line(False, h.axis, joint, left.axis, round(0.15 * ppm)))
                h.end = joint
    return left.axis, t, right.axis, end


def _partitions(lines, ppm):
    """Close circulation zones for tiling only. These lines never become walls."""
    virtual = []
    for s in lines:
        if not s.vertical:
            continue
        for point, sign in [(s.start, -1), (s.end, 1)]:
            cross = [
                h.axis
                for h in lines
                if not h.vertical
                and h.start <= s.axis <= h.end
                and -0.15 * ppm < sign * (h.axis - point) < 4.5 * ppm
            ]
            if cross and not any(
                h.axis == point and h.start <= s.axis <= h.end for h in lines if not h.vertical
            ):
                y = min(cross, key=lambda y: abs(y - point))
                if 0.2 * ppm < abs(y - point) < min(4 * ppm, s.length):
                    virtual.append(Line(True, s.axis, min(y, point), max(y, point), 1))
    for u in lines:
        if not u.vertical:
            continue
        for v in lines:
            if v.vertical and u.axis == v.axis and 3 * ppm < v.start - u.end < 4.5 * ppm:
                virtual.append(Line(True, v.axis, u.end, v.start, 1))
    return virtual


def detail(ink, bounds, lines, decks, ppm):
    """Return real strokes, room-only dividers, typed zones and railing indices."""
    a, b, c, d = bounds
    virtual, zones, rails = [], {}, []
    stair = _stairwell(ink, bounds, ppm)
    if ppm < 10 or (not decks and not stair):
        return lines, virtual, zones, rails
    left = decks[1][1] if 1 in decks else a
    right = decks[-1][1] if -1 in decks else c
    clean = _clean(ink, lines, ppm, left, right)
    if len(clean) < 4:
        return lines, virtual, zones, rails
    _joints(ink, clean, ppm)
    shaft = _stairs(ink, clean, stair, ppm) if stair else None
    if shaft:
        left_x, t, r, end = shaft
        virtual.append(Line(False, t, left_x, r, 1))
        zones[shaft] = ("Merdiven", "stairs")
        for h in clean:
            if not h.vertical and h.end == left_x and t < h.axis < end and h.length < 2 * ppm:
                zones[(h.start, h.axis, left_x, end)] = ("Merdiven sahanlığı", "hall")
    # A pair of projecting side walls in front of a continuous threshold.
    ends = [v for v in clean if v.vertical and abs(v.end - d) < 0.2 * ppm]
    for u, v in zip(ends, ends[1:]):
        if not ppm < v.axis - u.axis < 4 * ppm:
            continue
        if any(
            not h.vertical and abs(h.axis - d) < 0.2 * ppm and h.start <= u.axis and v.axis <= h.end
            for h in clean
        ):
            continue
        if shaft and any(left_x < side.axis < r and side.start < end for side in (u, v)):
            continue
        for h in clean:
            if (
                not h.vertical
                and h.start <= u.axis < v.axis <= h.end
                and max(u.start, v.start) <= h.axis + 0.35 * ppm
                and ppm < d - h.axis < 5 * ppm
            ):
                for side in (u, v):
                    if abs(side.start - h.axis) < 0.45 * ppm:
                        side.start = h.axis
                virtual.append(Line(False, d, u.axis, v.axis, 1))
                zones[(u.axis, h.axis, v.axis, d)] = ("Sahanlık", "terrace")
                break
    if shaft:
        virtual.extend(_partitions(clean, ppm))
        # Keep a return from a bedroom or study partition when its other
        # end lands on the same column as the stair enclosure.
        for h in list(clean):
            if not h.vertical and abs(h.end - r) < 0.25 * ppm and 0 < t - h.axis < 3 * ppm:
                bottom = next(
                    (s.start for s in clean if s.vertical and s.axis == r and h.axis < s.start < t),
                    None,
                )
                if bottom:
                    radius = max(1, round(0.12 * ppm))
                    edges = ink[h.axis : bottom, max(0, r - radius) : r + radius + 1]
                    # A downsampled double stroke need not occupy a fixed column.
                    paired = (
                        radius >= 2
                        and edges.shape[1] == 2 * radius + 1
                        and all(
                            np.mean(side.max(axis=1) > 100) >= 0.9
                            for side in (edges[:, : radius - 1], edges[:, radius + 2 :])
                        )
                    )
                    if paired or np.sum((edges > 135).mean(axis=0) > 0.85) >= 2:
                        duplicates = [
                            s
                            for s in clean
                            if s.vertical
                            and abs(s.axis - r) < 0.12 * ppm
                            and s.start == h.axis
                            and s.end == bottom
                        ]
                        for duplicate in duplicates:
                            clean.remove(duplicate)
                        h.end = r
                        next(
                            s for s in clean if s.vertical and s.axis == r and s.start == bottom
                        ).start = h.axis
                    else:
                        virtual.append(Line(True, r, h.axis, bottom, 1))
        # Extend the room boundary at the head of the stair to the corridor.
        left_x, t, r, end = shaft
        for h in clean:
            if h.vertical or abs(h.start - r) > 0.2 * ppm or not 0 < t - h.axis < 1.5 * ppm:
                continue
            edges = [
                v.axis
                for v in clean + virtual
                if v.vertical and v.start <= h.axis <= v.end and 0 < left_x - v.axis < 3 * ppm
            ]
            if edges and not any(
                v.vertical and v.axis == r and v.start < h.axis <= v.end for v in clean + virtual
            ):
                virtual.append(Line(False, h.axis, max(edges), r, 1))
    for sign, (rail, inner) in decks.items():
        x0, x1 = sorted((rail.axis, inner))
        y0, y1 = rail.start, rail.end
        zones[(x0, y0, x1, y1)] = ("Sol teras" if sign > 0 else "Sağ teras", "terrace")
        thickness = max(1, round(0.1 * ppm))
        rails.extend(range(len(clean), len(clean) + 3))
        clean.extend(
            [
                Line(True, rail.axis, y0, y1, thickness),
                Line(False, y0, x0, x1, thickness),
                Line(False, y1, x0, x1, thickness),
            ]
        )
        # The inner side of a recessed balcony can extend past the facade.
        virtual.append(Line(True, inner, y0, y1, 1))
    if any(s.length <= 0 for s in clean):
        return lines, [], {}, []
    return clean, virtual, zones, rails
