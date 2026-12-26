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

from planfilm.shared import orient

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


def bridge(gray, floor, ground=True):
    """Carry a wall on across blank doorways, to the next piece in line or to a crossing wall.

    Only gaps that ``blanks`` can fill with doors and passages are bridged.
    """
    walls, openings = floor["walls"], floor["openings"]
    ink, ppm = _ink(gray), floor["px_per_m"]

    def straight(wall):
        return next((k for k in (0, 1) if wall[k] == wall[k + 2]), None)

    def rests(at, line, flat):
        """Whether a crossing wall stands where a wall ends."""
        return any(
            straight(w) == 1 - flat
            and abs(w[1 - flat] - at) < 0.15
            and min(w[flat], w[flat + 2]) - 0.1 <= line <= max(w[flat], w[flat + 2]) + 0.1
            for w in walls
        )

    def taken(low, high, line, flat):
        """Whether another piece of the same wall already stands in a stretch."""
        return any(
            straight(w) == flat
            and abs(w[flat] - line) < 0.05
            and min(w[1 - flat], w[3 - flat]) < high - 0.05
            and max(w[1 - flat], w[3 - flat]) > low + 0.05
            for w in walls
        )

    def ends():
        """(gap, wall, next piece in line or None, where the wall would end)."""
        for i, wall in enumerate(walls):
            flat = straight(wall)
            if flat is None or i in floor.get("parapets", []):
                continue
            along = 1 - flat
            low, high = sorted((wall[along], wall[along + 2]))
            for j, other in enumerate(walls):
                if other is wall or straight(other) is None or j in floor.get("parapets", []):
                    continue
                if straight(other) == flat and abs(other[flat] - wall[flat]) < 0.05:
                    start, stop = sorted((other[along], other[along + 2]))
                    if 0.5 <= start - high <= 3.4:
                        yield start - high, i, j, stop
                elif straight(other) == along:
                    a, b = sorted((other[flat], other[flat + 2]))
                    if a - 0.1 <= wall[flat] <= b + 0.1:
                        end = other[along]
                        if 0.5 <= end - high <= 2.6 and not taken(high, end, wall[flat], flat):
                            yield end - high, i, None, end
                        if 0.5 <= low - end <= 2.6 and not taken(end, low, wall[flat], flat):
                            yield low - end, i, None, end

    skipped = set()
    while found := min(
        (e for e in ends() if (tuple(walls[e[1]]), e[3]) not in skipped),
        key=lambda e: e[0],
        default=None,
    ):
        _, i, j, stop = found
        wall = walls[i]
        along = 1 - straight(wall)
        low, high = sorted((wall[along], wall[along + 2]))
        joined = list(wall)
        joined[along], joined[along + 2] = min(low, stop), max(high, stop)
        gap = (high, stop) if stop > high else (stop, low)
        if j is not None:
            joined[4] = max(wall[4], walls[j][4])
            gap = high, min(walls[j][along], walls[j][along + 2])
        trial = dict(floor, walls=[*walls[:i], joined, *walls[i + 1 :]], openings=[])
        blanks(gray, trial, only=i, ground=ground and not entered(floor))
        found = [
            (joined[along] + o["offset"] - o["width"] / 2, o["width"])
            for o in trial["openings"]
            if gap[0] - 0.2 < joined[along] + o["offset"] < gap[1] + 0.2
        ]
        # The rest must be drawn: a stub of wall too short to have been traced. Without
        # a stub, two walls that end at the corners of a hall do not close it.
        a, b = (round((v - joined[along]) * ppm) for v in gap)
        blank = _blank(ink, joined, floor)[max(0, a) : b].sum() / ppm
        corners = [rests(end, wall[1 - along], 1 - along) for end in gap]
        bare = found and (
            (corners[0] and min(a for a, _ in found) - gap[0] < 0.2)
            or (corners[1] and gap[1] - max(a + w for a, w in found) < 0.2)
        )
        meets = j is None and not corners[0 if stop > high else 1]
        if not found or blank - sum(w for _, w in found) > 0.3 or (bare and not meets):
            skipped.add((tuple(wall), stop))
            continue
        _join(floor, i, j, joined, along)


def _join(floor, i, j, joined, along):
    """Put one wall in the place of wall ``i`` and, unless it is None, of wall ``j``."""
    walls, openings = floor["walls"], floor["openings"]
    for k, piece in ((i, walls[i]), (j, walls[j] if j is not None else None)):
        for opening in openings:
            if piece is None or opening["wall"] != k:
                continue
            sign = 1 if piece[along] <= piece[along + 2] else -1
            place = piece[along] + sign * opening["offset"]
            opening.update(wall=i, offset=round(place - joined[along], 6))
    walls[i] = joined
    if j is not None:
        del walls[j]
        for opening in openings:
            opening["wall"] -= opening["wall"] > j
        if floor.get("parapets"):
            floor["parapets"][:] = [k - (k > j) for k in floor["parapets"]]


def panes(gray, floor):
    """Windows where an outer wall was traced as two pieces with only glass lines between them.

    A pane is two or more thin lines that run from one piece to the next inside the
    thickness of the wall, with a room on one side of them and the open air or a terrace on
    the other. Where a door leaf or its arc is drawn beside them they are a threshold.
    """
    walls, ppm = floor["walls"], floor["px_per_m"]
    height = floor.get("height", 2.7)

    def gaps():
        for i, wall in enumerate(walls):
            for flat in (0, 1):
                along = 1 - flat
                if wall[flat] != wall[flat + 2] or wall[along] == wall[along + 2]:
                    continue
                end = max(wall[along], wall[along + 2])
                for j, other in enumerate(walls):
                    if j == i or other[flat] != other[flat + 2] or abs(other[flat] - wall[flat]) > 0.05:
                        continue
                    start = min(other[along], other[along + 2])
                    if 0.4 <= start - end <= 5 and not {i, j} & set(floor.get("parapets", [])):
                        yield start - end, i, j, flat, end, start

    skipped = set()
    while found := min((g for g in gaps() if (*g[3:], walls[g[1]][g[3]]) not in skipped), default=None):
        width, i, j, flat, end, start = found
        along = 1 - flat
        wall, other = walls[i], walls[j]
        joined = list(wall)
        joined[along], joined[along + 2] = min(wall[along], wall[along + 2]), max(other[along], other[along + 2])
        joined[4] = max(wall[4], other[4])
        middle, step = (end + start) / 2, 0.3 + joined[4] / 2
        sides = [
            orient._room(floor, *((middle, wall[flat] + s) if flat else (wall[flat] + s, middle)))
            for s in (-step, step)
        ]
        inside = [bool(room) and room.get("kind") != "terrace" for room in sides]
        if inside[0] == inside[1] or not _glazed(gray, joined, floor, end, start):
            skipped.add((flat, end, start, wall[flat]))
            continue
        _join(floor, i, j, joined, along)
        sill = min(0.86, height * 0.32)
        floor["openings"].append(
            {
                "wall": i - (i > j),
                "kind": "window",
                "offset": round(middle - joined[along], 6),
                "width": round(width, 6),
                "sill": round(sill, 6),
                "height": round(min(1.38, height - sill), 6),
            }
        )
        floor["openings"].sort(key=lambda item: (item["wall"], item["offset"]))


def _glazed(gray, wall, floor, end, start):
    """Whether separate thin lines run the whole way between two places on a wall."""
    ppm = floor["px_per_m"]
    vertical, first, _, axis, half, _ = _geometry(wall, floor["source_box"][:2], ppm)
    plane = gray.T if vertical else gray
    along = 1 if vertical else 0
    base = min(wall[along], wall[along + 2])
    a, b = (first + round((v - base) * ppm) for v in (end, start))
    trim = max(2, (b - a) // 12)
    band = plane[max(0, axis - half - 2) : axis + half + 3, max(0, a + trim) : b - trim]
    if band.shape[0] < 4 or band.shape[1] < 8:
        return False
    # A line is darker than the glass beside it nearly everywhere along the pane.
    level = np.median(band)
    dark = (band < level - 24).mean(axis=1) > 0.85
    lines = np.flatnonzero(np.diff(np.concatenate([[0], dark.astype(int)])) == 1)
    if len(lines) < 2 or dark.mean() >= 0.6:
        return False
    # Also in a soft picture a leaf and its arc are darker than the floor beside them.
    ink = plane < np.median(plane[plane > 127]) - 40
    near = cv2.dilate(ink.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)
    # A leaf may stand half open or be left out: then a good part of the arc is what shows.
    arcs = (
        _arc_fraction(near, at, axis, (b - a) * size, toward, side, half)
        for at, toward in ((a, 1), (b - 1, -1))
        for side in (-1, 1)
        for size in (0.9, 0.95, 1.0, 1.05)
    )
    return (
        max(arcs) < 0.45
        and not _swing(near, a, b, axis, half)
        and not _leaf_beside(ink, [a, b], b - a, axis, half, max(3, round(0.04 * ppm)))
    )


def blanks(gray, floor, only=None, ground=True):
    """Doors and passages where the drawing leaves a wall blank between two ends.

    A gap with a leaf beside it is a door. Without one it is a passage between
    two rooms. On the ground floor of a house with no door to the outside, one or
    two such gaps in the outer walls are its entrances.
    """
    ppm, height = floor["px_per_m"], floor.get("height", 2.7)
    ink = _ink(gray)
    rails = floor.get("parapets", [])
    outer = []
    for index, wall in enumerate(floor["walls"]):
        flat = abs(wall[3] - wall[1]) < 0.0001
        if index in rails or only not in (None, index):
            continue
        if not flat and abs(wall[2] - wall[0]) >= 0.0001:
            continue
        vertical, start, _, axis, half, reverse = _geometry(wall, floor["source_box"][:2], ppm)
        plane = ink.T if vertical else ink
        blank = _blank(ink, wall, floor)
        # The arc or the leaf of another door may cross the gap.
        for a, b in _runs(blank, max(2, round(0.04 * ppm)), 0.6 * ppm):
            if a == 0 or b == len(blank) or b - a > 2.6 * ppm:
                continue
            offset, width = (a + b) / 2 / ppm, (b - a) / ppm
            if reverse:
                offset = math.dist(wall[:2], wall[2:4]) - offset
            known = [
                o
                for o in floor["openings"]
                if o["wall"] == index and abs(o["offset"] - offset) < (o["width"] + width) / 2
            ]
            if known:
                # One leaf of a double door was found: the gap is as wide as both.
                if len(known) == 1 and known[0]["kind"] == "door" and width > 1.5 * known[0]["width"]:
                    known[0].update(offset=round(offset, 6), width=round(width, 6))
                continue
            x, y = orient.door_center(wall, offset)
            step = 0.3 + wall[4] / 2
            sides = [
                orient._room(floor, x + (0 if flat else s), y + (s if flat else 0))
                for s in (-step, step)
            ]
            if sides[0] is sides[1]:
                continue
            walls = _crossings(floor["walls"], index, ppm, floor["source_box"][:2])[:-2]
            jambs = [k for k in (a, b) if not any(u - 4 <= k <= v + 4 for u, v in walls)]
            leaf = _swing(plane, start + a, start + b, axis, half) or _leaf_beside(
                plane, [start + k for k in jambs], b - a, axis, half, max(3, round(0.04 * ppm))
            )
            opening = {
                "wall": index,
                "kind": "door" if leaf or not all(sides) else "passage",
                "offset": round(offset, 6),
                "width": round(width, 6),
                "sill": 0.0,
                "height": round(min(2.18, height), 6),
            }
            if all(sides) or leaf:
                floor["openings"].append(opening)
            else:
                outer.append(opening)
    if ground and len(outer) <= 2 and not entered(floor):
        floor["openings"].extend(outer)
    floor["openings"].sort(key=lambda item: (item["wall"], item["offset"]))


def _blank(ink, wall, floor):
    """For every pixel along a wall, whether nothing is drawn across its thickness."""
    vertical, start, end, axis, half, _ = _geometry(
        wall, floor["source_box"][:2], floor["px_per_m"]
    )
    plane = ink.T if vertical else ink
    # Both faces count: between the outlines a wall drawn hollow is blank as well.
    top, bottom = axis - half - 1, axis + half + 2
    if top < 0 or bottom > plane.shape[0] or start < 0 or end > plane.shape[1]:
        return np.zeros(end - start, dtype=bool)
    return ~plane[top:bottom, start:end].any(axis=0)


def entered(floor):
    """Whether a door leads outside."""
    return any(
        o["kind"] == "door" and orient.outward(floor, o) is not None for o in floor["openings"]
    )


def _leaf_beside(plane, jambs, width, axis, half, reach):
    """Whether a door leaf stands open at one of the given ends of a gap."""
    for size in (width, width // 2):
        for face, step in ((axis - half - 1, -1), (axis + half + 1, 1)):
            rows = face + step * np.arange(round(0.1 * size), round(0.85 * size))
            if rows.min() < 0 or rows.max() >= plane.shape[0]:
                continue
            for jamb in jambs:
                near = plane[rows, max(0, jamb - reach) : jamb + reach + 1]
                if near.size and near.any(axis=1).mean() > 0.9:
                    return True
    return False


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
