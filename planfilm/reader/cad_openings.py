"""Openings on continuous double-line CAD walls.

The wall tracer has already recovered every wall axis, with door and window
gaps closed.  Along each axis the two face strokes either continue (solid
wall), thin out into glazing lines between dark jambs (window) or stop with a
swing arc drawn beside the gap (door).  Only gaps with such evidence are
reported; the schema matches :func:`planfilm.apertures.detect_openings`.
"""

import math
from dataclasses import replace

import cv2
import numpy as np

from .structure import Line


def _ink(gray):
    gray = np.asarray(gray, dtype=np.uint8)
    if np.median(gray) < 128:
        gray = 255 - gray
    threshold, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    # On downsampled line drawings a light grey glazing band can fuse both jambs.
    return gray <= min(145, max(90, threshold))


def _geometry(wall, origin, ppm):
    x, y, end_x, end_y, thickness = wall
    vertical = abs(end_y - y) > abs(end_x - x)
    if vertical:
        x, y, end_x, end_y = y, x, end_y, end_x
        origin = origin[::-1]
    low, high = sorted((x, end_x))
    start = round(origin[0] + low * ppm)
    end = round(origin[0] + high * ppm) + 1
    axis = round(origin[1] + (y + end_y) * ppm / 2)
    half = max(2, round(thickness * ppm / 2))
    return vertical, start, end, axis, half, x > end_x


def _crossings(walls, index, ppm, origin):
    """Pixel spans along wall ``index`` covered by perpendicular walls or wall ends."""
    vertical, start, end, axis, half, _ = _geometry(walls[index], origin, ppm)
    spans = []
    for other_index, other in enumerate(walls):
        if other_index == index:
            continue
        o_vertical, o_start, o_end, o_axis, o_half, _ = _geometry(other, origin, ppm)
        if o_vertical == vertical:
            continue
        if o_start - half - 3 <= axis <= o_end + half + 3:
            spans.append((o_axis - start - o_half, o_axis - start + o_half))
    spans.append((-1, half))
    spans.append((end - start - half - 1, end - start))
    return spans


def _runs(mask, bridge, minimum):
    runs, begin, last = [], None, None
    for index, flag in enumerate(mask):
        if not flag:
            continue
        if begin is None or index - last > bridge + 1:
            if begin is not None:
                runs.append((begin, last + 1))
            begin = index
        last = index
    if begin is not None:
        runs.append((begin, last + 1))
    return [(a, b) for a, b in runs if b - a >= minimum]


def _arc_fraction(near, hinge_u, axis, radius, toward, side, face):
    """Share of a quarter circle (open leaf to closed tip) that lies on ink."""
    hits = total = 0
    for degrees in range(14, 80, 3):
        theta = math.radians(degrees)
        u = hinge_u + toward * radius * math.cos(theta)
        v = axis + side * (face + radius * math.sin(theta))
        row, col = round(v), round(u)
        if not (0 <= row < near.shape[0] and 0 <= col < near.shape[1]):
            return 0.0
        total += 1
        hits += bool(near[row, col])
    return hits / total if total else 0.0


def _leaf(near, hinge_u, axis, radius, side, face):
    """Share of the open leaf (perpendicular to the wall at the hinge) on ink."""
    start = axis + side * (face + int(radius * 0.25))
    end = axis + side * (face + int(radius * 0.85) - 1)
    low, high = sorted((start, end))
    if low < 0 or high >= near.shape[0]:
        return 0.0
    rows = near[low : high + 1, max(0, hinge_u - 2) : hinge_u + 3]
    return float(rows.any(axis=1).mean()) if rows.size else 0.0


def _swing(near, start, end, axis, face):
    """Best (score, hinge_at_start, side, double) swing: a perpendicular leaf AND an arc."""
    width = end - start
    best = None
    for side in (-1, 1):
        for factor in (0.85, 0.9, 0.95, 1.0, 1.05, 1.1, 1.15):
            for shift in range(-3, 4):
                for at_start in (True, False):
                    hinge = (start if at_start else end - 1) + shift
                    toward = 1 if at_start else -1
                    radius = width * factor
                    leaf = _leaf(near, hinge, axis, radius, side, face)
                    if leaf < 0.6:
                        continue
                    arc = _arc_fraction(near, hinge, axis, radius, toward, side, face)
                    if arc >= 0.6 and leaf >= 0.6 and (best is None or arc + leaf > best[0]):
                        best = (arc + leaf, at_start, side, False)
                radius = width * factor / 2
                pairs = [
                    (start + shift, 1),
                    (end - 1 - shift, -1),
                ]
                if best and best[0] >= 1.95:
                    return best
                scores = [_leaf(near, h, axis, radius, side, face) for h, _ in pairs]
                if min(scores) < 0.6:
                    continue
                scores.extend(_arc_fraction(near, h, axis, radius, t, side, face) for h, t in pairs)
                if min(scores) >= 0.6 and (best is None or 2 * min(scores) > best[0]):
                    best = (2 * min(scores), True, side, True)
    return best


def _spans(plane, start, end, axis, half, ppm):
    """Look for paired jambs, including frame marks just beyond either wall face."""
    pad = min(half + 1, max(3, round(0.12 * ppm)))
    top = max(0, axis - pad)
    band = plane[top : axis + pad + 1, start:end]
    if band.shape[0] < 4 or not 0 <= axis < plane.shape[0]:
        return
    center = min(pad, axis)
    # Two sides of the same jamb can be separated by a few light columns.
    jambs = _runs(band.mean(axis=0) >= 0.75, max(1, round(ppm * 0.08)), 1)
    if len(jambs) < 2:
        return
    profile = band.mean(axis=1)
    for (a, b), (c, d) in zip(jambs, jambs[1:]):
        low, high = (a + b) // 2, (c + d) // 2
        if not max(8, 0.40 * ppm) <= high - low <= 4.5 * ppm:
            continue
        trim = max(1, (c - b) // 8)
        interior = band[:, b + trim : c - trim]
        if interior.shape[1] < 4:
            continue
        rows = interior.mean(axis=1) >= 0.74
        # A full gap can occupy almost all of a short return wall.
        if np.max(np.abs(interior.mean(axis=1) - profile)) < 0.36 and rows.sum() >= 2:
            continue
        yield low, high, rows, rows[max(0, center - 1) : center + 2].any()


def _classify(halo, spans, start, axis, half, ppm, blocked):
    for low, high, rows, central in spans:
        if any(low < b and high > a for a, b in blocked):
            continue
        width = (high - low) / ppm
        # The adjacent dimension ovals can also have an arc and a straight
        # edge. Require clear space for the closed leaf between the faces.
        blank = max((b - a for a, b in _runs(~rows, 0, 1)), default=0)
        if 0.55 <= width <= 2.6 and blank >= max(3, round(len(rows) * 0.36)):
            swing = _swing(halo, start + low, start + high, axis, half)
            if swing and swing[0] >= (1.75 if central or rows.any() else 1.5):
                yield low, high, "door"
                continue
        if central and rows.sum() >= 2 and not rows.all() and blank < len(rows) * 0.5:
            yield low, high, "window"


def close_returns(gray, lines, ppm):
    """Recover an end-of-hall door where only the two jambs are left of a wall."""
    ink = _ink(gray)
    near = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    lines = [replace(line) for line in lines]
    result = list(lines)
    for wall in lines:
        plane, halo = (ink, near) if wall.vertical else (ink.T, near.T)
        for first in (True, False):
            tip = wall.start if first else wall.end
            # Only test unsupported ends, never introduce a wall across an open room.
            if any(
                other.vertical != wall.vertical
                and abs(other.axis - tip) < ppm * 0.18
                and other.start <= wall.axis <= other.end
                for other in result
            ):
                continue
            parallels = [
                other
                for other in lines
                if other.vertical == wall.vertical
                and 0.70 * ppm < abs(other.axis - wall.axis) < 1.55 * ppm
                and other.start <= tip <= other.end
            ]
            if not parallels:
                continue
            other = min(parallels, key=lambda line: abs(line.axis - wall.axis))
            start, end = sorted((wall.axis, other.axis))
            half = max(2, round(wall.thickness / 2))
            # A traced tip may be either face of a small return.
            for delta in (0, -half, half):
                pos = tip + delta
                if not (other.start < pos < other.end and 0 < pos < plane.shape[0] - 1):
                    continue
                spans = _spans(plane, start, end + 1, pos, half, ppm)
                hits = _classify(halo, spans, start, pos, half, ppm, [])
                if not any(k == "door" and b - a >= 0.55 * (end - start) for a, b, k in hits):
                    continue
                if first:
                    wall.start = pos
                else:
                    wall.end = pos
                result.append(Line(not wall.vertical, pos, start, end, wall.thickness))
                break
    return result


def doorways(gray, floor, gaps, found=()):
    """Doors at bridged wall interruptions where both wall faces really stop.

    ``gaps`` are (vertical, axis, start, end) source pixels recorded while the
    outline was closed. A gap only becomes a door when the wall band is blank
    for a door width between two drawn jambs; glazing lines, crossing walls
    or a drawn wall keep it closed. ``found`` openings are never duplicated.
    """
    walls = floor.get("walls") or []
    ppm = floor.get("px_per_m")
    if not walls or not ppm or not gaps or "source_box" not in floor:
        return []
    ink = _ink(gray)
    origin = tuple(floor["source_box"][:2])
    level = floor.get("height", 2.7)
    taken = [(o["wall"], o["offset"], o["width"]) for o in found]
    geometry = [_geometry(wall, origin, ppm) for wall in walls]
    result = []
    for vertical, axis, low, high in sorted(gaps, key=lambda g: (g[2] - g[3], g)):
        candidates = [
            (abs(g[3] - axis), index)
            for index, g in enumerate(geometry)
            if g[0] == vertical
            and abs(g[3] - axis) <= max(4, 0.3 * ppm)
            and g[1] - 3 <= low
            and high <= g[2] + 3
        ]
        if not candidates:
            continue
        index = min(candidates)[1]
        _, start, end, wall_axis, half, reverse = geometry[index]
        plane = ink.T if vertical else ink
        top, bottom = wall_axis - half - 1, wall_axis + half + 2
        first, last = max(start, round(low) - 3), min(end, round(high) + 4)
        if top < 0 or bottom > plane.shape[0] or first < 0 or last > plane.shape[1]:
            continue
        blank = ~plane[top:bottom, first:last].any(axis=0)
        # The blank run must sit between drawn jambs, not run off the wall.
        runs = [(a, b) for a, b in _runs(blank, 0, 1) if a > 0 and b < len(blank)]
        if not runs:
            continue
        a, b = max(runs, key=lambda r: r[1] - r[0])
        width = (b - a) / ppm
        if not 0.6 <= width <= 2.6:
            continue
        length = math.dist(walls[index][:2], walls[index][2:4])
        offset = (first + (a + b) / 2 - start) / ppm
        if reverse:
            offset = length - offset
        if any(w == index and abs(offset - o) < (width + size) / 2 for w, o, size in taken):
            continue
        taken.append((index, offset, width))
        result.append(
            {
                "wall": index,
                "kind": "door",
                "offset": round(offset, 6),
                "width": round(width, 6),
                "sill": 0.0,
                "height": round(min(2.18, level), 6),
            }
        )
        if len(result) >= 60:
            break
    return sorted(result, key=lambda item: (item["wall"], item["offset"]))


def bridge(gray, floor):
    """Join two walls in line across a blank doorway and put a door there."""
    ppm, (x0, y0) = floor["px_per_m"], floor["source_box"][:2]

    def pairs():
        for i, first in enumerate(floor["walls"]):
            for j, second in enumerate(floor["walls"]):
                for flat in (0, 1):
                    along = 1 - flat
                    if (
                        first[flat] == first[flat + 2]
                        and second[flat] == second[flat + 2]
                        and abs(first[flat] - second[flat]) < 0.05
                        and 0.6 <= second[along] - first[along + 2] <= 1.6
                    ):
                        yield i, j, flat

    skipped = set()
    while pair := next((p for p in pairs() if p not in skipped), None):
        i, j, flat = pair
        first, second = floor["walls"][i], floor["walls"][j]
        joined = [*first[:2], *second[2:4], max(first[4], second[4])]
        joined[flat + 2] = first[flat]
        trial = dict(floor, walls=[joined if k == i else w for k, w in enumerate(floor["walls"])])
        origin = (x0, y0)
        gap = (
            not flat,
            origin[flat] + first[flat] * ppm,
            origin[1 - flat] + first[3 - flat] * ppm,
            origin[1 - flat] + second[1 - flat] * ppm,
        )
        doors = [d for d in doorways(gray, trial, [gap]) if d["wall"] == i]
        if not doors:
            skipped.add(pair)
            continue
        shift = second[1 - flat] - first[1 - flat]
        for opening in floor["openings"]:
            if opening["wall"] == j:
                opening.update(wall=i, offset=round(opening["offset"] + shift, 6))
        floor["walls"][i] = joined
        floor["openings"].extend(doors)
        del floor["walls"][j]
        for opening in floor["openings"]:
            opening["wall"] -= opening["wall"] > j
        skipped.clear()
    floor["openings"].sort(key=lambda item: (item["wall"], item["offset"]))


def detect(gray, floor):
    """Return v1 openings (door swings and glazed windows) on CAD double-line walls."""
    walls = floor.get("walls") or []
    ppm = floor.get("px_per_m")
    if not walls or not ppm or "source_box" not in floor:
        return []
    ink = _ink(gray)
    near = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    origin = tuple(floor["source_box"][:2])
    rails = set(floor.get("parapets", []))
    level = floor.get("height", 2.7)
    found = []
    for index, wall in enumerate(walls):
        if index in rails:
            continue
        vertical, start, end, axis, half, reverse = _geometry(wall, origin, ppm)
        plane, halo = (ink.T, near.T) if vertical else (ink, near)
        if start < 0 or end > plane.shape[1] or end - start < 0.5 * ppm:
            continue
        spans = _spans(plane, start, end, axis, half, ppm)
        blocked = _crossings(walls, index, ppm, origin)
        for low, high, kind in _classify(halo, spans, start, axis, half, ppm, blocked):
            if len(found) >= 600:
                raise ValueError("Çok fazla açıklık bulundu. Bir katı kırpıp tekrar deneyin.")
            length = math.dist(wall[:2], wall[2:4])
            begin, finish = low / ppm, high / ppm
            offset = (begin + finish) / 2
            if reverse:
                offset = length - offset
            sill = min(0.86, level * 0.32) if kind == "window" else 0
            height = min(1.38 if kind == "window" else 2.18, level - sill)
            found.append(
                {
                    "wall": index,
                    "kind": kind,
                    "offset": round(offset, 6),
                    "width": round(finish - begin, 6),
                    "sill": round(sill, 6),
                    "height": round(height, 6),
                }
            )
    return sorted(found, key=lambda item: (item["wall"], item["offset"]))
