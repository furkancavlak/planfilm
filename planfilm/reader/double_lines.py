"""Trace thin CAD walls drawn as pairs of parallel hairlines.

Many exported plans draw every wall as two thin strokes a wall thickness
apart instead of a solid poché band. Single strokes (dimensions, dashed
ceiling lines, furniture, decks, stairs) rarely come in long parallel pairs
at wall spacing, so pairing them provides a useful second cue.
"""

import cv2
import numpy as np

from . import cad_outline
from .structure import Line


def _strokes(binary, vertical, min_len):
    """Long thin straight strokes as (axis, start, end, thickness)."""
    mask = binary.T if vertical else binary
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (min_len, 1))
    runs = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(runs, connectivity=8)
    found = []
    for k in range(1, count):
        x, y, w, h, area = stats[k]
        if w < min_len:
            continue
        # A thick blob (solid fill, text block) is not a hairline.
        if area / w > max(4.5, 0.004 * max(binary.shape)):
            continue
        found.append((y + h / 2.0, int(x), int(x + w), max(1, round(area / w))))
    return found


def _pairs(strokes, low, high, min_len):
    """Overlapping parallel strokes at wall spacing become wall segments."""
    strokes = sorted(strokes)
    walls = []
    for i, (a, s0, e0, t0) in enumerate(strokes):
        for b, s1, e1, t1 in strokes[i + 1 :]:
            gap = b - a
            if gap > high:
                break
            if gap < low:
                continue
            s, e = max(s0, s1), min(e0, e1)
            if e - s >= min_len:
                walls.append([(a + b) / 2.0, s, e, gap + (t0 + t1) / 2.0])
    return walls


def _merge(walls, tol, bridge, gaps=None):
    """Join collinear pieces and bridge opening-sized gaps along one axis.

    Bridged interruptions are appended to ``gaps`` as (axis, start, end).
    """
    walls = sorted(walls)
    groups = []
    for w in walls:
        if groups and w[0] - groups[-1][0][0] <= tol:
            groups[-1].append(w)
        else:
            groups.append([w])
    merged = []
    for group in groups:
        weight = sum(e - s for _, s, e, _ in group)
        axis = sum(a * (e - s) for a, s, e, _ in group) / weight
        thick = max(t for *_, t in group)
        spans = sorted((s, e) for _, s, e, _ in group)
        cur = list(spans[0])
        for s, e in spans[1:]:
            if s - cur[1] <= bridge:
                if gaps is not None and s > cur[1]:
                    gaps.append((axis, cur[1], s))
                cur[1] = max(cur[1], e)
            else:
                merged.append([axis, cur[0], cur[1], thick])
                cur = [s, e]
        merged.append([axis, cur[0], cur[1], thick])
    return merged


def _dedupe(walls, tol):
    """Drop a wall shadowed by a longer parallel one (triple outer lines)."""
    walls = sorted(walls, key=lambda w: w[1] - w[2])
    kept = []
    for w in walls:
        shadowed = False
        for k in kept:
            if abs(k[0] - w[0]) <= tol:
                overlap = min(k[2], w[2]) - max(k[1], w[1])
                if overlap >= 0.6 * (w[2] - w[1]):
                    shadowed = True
                    break
        if not shadowed:
            kept.append(w)
    return kept


def _frame(hor, ver, short):
    """Smallest rectangle of long paired walls that encloses paired partitions.

    Sheet borders and title blocks are also drawn as long double lines, but
    their sides overrun a building envelope and they enclose it, so the
    tightest closed rectangle with interior walls is the building.
    """
    long_h = [w for w in hor if w[2] - w[1] >= short * 0.2]
    long_v = [w for w in ver if w[2] - w[1] >= short * 0.2]
    best = None
    # Dense hatching and gridded title blocks do not make good candidates.
    # Bound the four-way frame search even on adversarially dense sheets.
    if max(len(long_h), len(long_v)) > 32:
        return None
    for top in long_h:
        for bottom in long_h:
            height = bottom[0] - top[0]
            if height < short * 0.15:
                continue
            for left in long_v:
                for right in long_v:
                    width = right[0] - left[0]
                    if width < short * 0.25 or (best is not None and width * height >= best[0]):
                        continue
                    tol = 0.03 * max(width, height)
                    ok = True
                    for w, lo, hi in (
                        (top, left[0], right[0]),
                        (bottom, left[0], right[0]),
                        (left, top[0], bottom[0]),
                        (right, top[0], bottom[0]),
                    ):
                        if w[1] < lo - tol or w[2] > hi + tol or w[2] - w[1] < 0.6 * (hi - lo):
                            ok = False
                            break
                    if not ok:
                        continue
                    inner = sum(
                        w[2] - w[1]
                        for walls, lo, hi in ((hor, top[0], bottom[0]), (ver, left[0], right[0]))
                        for w in walls
                        if lo + tol < w[0] < hi - tol
                    )
                    if inner < 0.4 * (width + height):
                        continue
                    area = width * height
                    if best is None or area < best[0]:
                        best = (area, (left, top, right, bottom))
    return best and best[1]


def _refine(binary, coord, start, end, ppm):
    """Choose the two best-supported faces instead of averaging in nearby furniture."""
    reach = max(6, round(0.21 * ppm))
    left = max(0, round(coord) - reach)
    strip = binary[left : round(coord) + reach + 1, round(start) : round(end)]
    if not strip.size:
        return None
    rows = np.flatnonzero(strip.mean(axis=1) >= 0.41)
    groups = np.split(rows, np.flatnonzero(np.diff(rows) > 1) + 1)
    strokes = [g for g in groups if 0 < len(g) <= max(4, 0.08 * ppm)]
    best = None
    for i, a in enumerate(strokes):
        for b in strokes[i + 1 :]:
            gap = float(b.mean() - a.mean())
            if not max(2, 0.06 * ppm) <= gap <= max(4, 0.27 * ppm):
                continue
            center = left + float(a.mean() + b.mean()) * 0.5
            paired = (strip[a].max(axis=0) & strip[b].max(axis=0)).mean()
            score = paired - 0.12 * abs(center - coord) / reach
            if best is None or score > best[0]:
                best = (score, center, gap)
    if best and best[0] > 0.36:
        return best[1:]
    return None


def trace(ink, width_m):
    """Return ((left, top, right, bottom), [Line]) for a double-line plan or None."""
    found = _trace(ink, width_m, rescue=False)
    return found and found[:2]


def trace_outline(ink, width_m):
    """Like :func:`trace`, also reading interrupted and stepped envelopes.

    Returns (bounds, lines, gaps) or None. ``bounds`` is the bounding box of
    the envelope, so the scale matches :func:`trace`. ``gaps`` lists bridged
    wall interruptions as (vertical, axis, start, end) source pixels; they
    are opening candidates, not openings.
    """
    return _trace(ink, width_m, rescue=True)


def _trace(ink, width_m, rescue):
    if not isinstance(ink, np.ndarray) or ink.ndim != 2 or ink.dtype != np.uint8:
        return None
    try:
        width_m = float(width_m)
    except (TypeError, ValueError):
        return None
    if not (2.0 <= width_m <= 200.0):
        return None
    h, w = ink.shape
    short = min(h, w)
    if short < 120:
        return None
    binary = (ink > 110).astype(np.uint8)
    # Solid poché walls belong to the legacy tracer.
    if binary.mean() > 0.25:
        return None
    min_len = max(12, round(short * 0.02))
    hs = _strokes(binary, False, min_len)
    vs = _strokes(binary, True, min_len)
    if min(len(hs), len(vs)) < 4 or max(len(hs), len(vs)) > 850:
        return None
    if np.median([t for *_, t in hs + vs]) > max(4, 0.003 * max(binary.shape)):
        return None

    # First pass: loose spacing to locate the building outline and scale.
    loose = max(4, round(short * 0.03))
    tol = 2.5
    ph = _dedupe(_merge(_pairs(hs, 2.5, loose, min_len), tol, min_len), loose)
    pv = _dedupe(_merge(_pairs(vs, 2.5, loose, min_len), tol, min_len), loose)
    frame = _frame(ph, pv, short)
    shape, gaps = None, []
    if frame is not None:
        left, top, right, bottom = (wall[0] for wall in frame)
    elif not rescue:
        return None
    else:
        # A facade interrupted by an entrance, then a stepped outline.
        chained = cad_outline.chain_frame(ph, pv, short, max(binary.shape))
        if chained is not None:
            (left, top, right, bottom), gaps = chained
        else:
            shape = cad_outline.footprint(ph, pv, short, width_m)
            if shape is None:
                return None
            left, top, right, bottom = shape.bounds
            gaps = list(shape.gaps)
    ppm = (right - left) / width_m
    if ppm < 8:
        return None

    # Second pass: metric wall spacing with a minimum pixel separation.
    low, high = max(2.5, ppm * 0.065), max(4.0, ppm * 0.24)
    piece = max(8, round(ppm * 0.35))
    # Re-read strokes at a metric length so crops and resized sheets agree.
    stroke = max(8, round(ppm * 0.3))
    hs = _strokes(binary, False, stroke)
    vs = _strokes(binary, True, stroke)
    bridge = ppm * 1.0
    if max(len(hs), len(vs)) > 1000:
        return None
    x0, x1 = left, right
    y0, y1 = top, bottom
    margin = max(3, ppm * 0.25)

    def collect(strokes, lo_a, hi_a, lo_s, hi_s):
        walls = _pairs(strokes, low, high, piece)
        walls = [
            v
            for v in walls
            if lo_a - margin <= v[0] <= hi_a + margin
            and v[2] > lo_s - margin
            and v[1] < hi_s + margin
        ]
        for v in walls:
            v[1], v[2] = max(v[1], lo_s), min(v[2], hi_s)
        return [v for v in walls if v[2] - v[1] >= piece]

    hw = collect(hs, y0, y1, x0, x1)
    vw = collect(vs, x0, x1, y0, y1)
    hw = _dedupe(_merge(hw, tol, 0), max(high, margin))
    vw = _dedupe(_merge(vw, tol, 0), max(high, margin))

    def side(walls, guess, spans=None):
        """Refine an envelope axis from the metric pairs that support it."""
        near = [
            v
            for v in walls
            if abs(v[0] - guess) <= margin
            and (spans is None or any(min(v[2], e) - max(v[1], s) > 0 for s, e in spans))
        ]
        if not near:
            return guess
        weight = sum(v[2] - v[1] for v in near)
        return sum(v[0] * (v[2] - v[1]) for v in near) / weight

    if shape is None:
        x0, x1, y0, y1 = side(vw, x0), side(vw, x1), side(hw, y0), side(hw, y1)
        envelope = [
            (False, y0, x0, x1),
            (False, y1, x0, x1),
            (True, x0, y0, y1),
            (True, x1, y0, y1),
        ]
    else:
        # Refine each stepped envelope axis only from pairs along its own edges.
        maps = {}
        for vertical, walls in ((True, vw), (False, hw)):
            edges = [e for e in shape.edges if e[0] == vertical]
            maps[vertical] = {
                a: side(walls, a, [(s, e) for _, b, s, e in edges if b == a])
                for a in {e[1] for e in edges}
            }
        shape = shape.remap(maps[True], maps[False])
        envelope = shape.edges
        x0, y0, x1, y1 = shape.bounds

    def finish(walls, lo, hi, vertical):
        if shape is None:
            inner = [v for v in walls if lo + margin < v[0] < hi - margin]
        else:
            inner = []
            for v in walls:
                if any(
                    b == vertical
                    and abs(v[0] - a) <= margin
                    and min(v[2], e) - max(v[1], s) > 0.5 * (v[2] - v[1])
                    for b, a, s, e in envelope
                ):
                    continue
                # Porches, steps and dimensions in a recess are not partitions.
                parts = shape.clip(vertical, v[0], v[1], v[2], margin)
                inner += [[v[0], s, e, v[3]] for s, e in parts]
        bridged = []
        merged = _merge(inner, tol, bridge, bridged)
        gaps.extend((vertical, *g) for g in bridged)
        return [v for v in merged if v[2] - v[1] >= piece]

    hin = finish(hw, y0, y1, False)
    vin = finish(vw, x0, x1, True)
    if max(len(hin), len(vin)) > 180:
        return None
    hall = [[a, s, e, 0, True] for v, a, s, e in envelope if not v]
    vall = [[a, s, e, 0, True] for v, a, s, e in envelope if v]
    count = {False: len(hall), True: len(vall)}
    hall += [v + [False] for v in hin]
    vall += [v + [False] for v in vin]

    # Interior walls must meet a crossing wall at both ends. Doorway-sized
    # gaps at an end are filled so rooms close; free-floating pairs (beds,
    # tables, sofas, counters) and dangling stubs are dropped.
    door = ppm * 1.25
    near = max(margin, ppm * 0.2)
    overhang = ppm * 0.7

    def reach(wall, end, others):
        tip = wall[1] if end == 0 else wall[2]
        best = side = None
        for o in others:
            if not (o[1] - near <= wall[0] <= o[2] + near):
                # The wall a partition ends on may have its doorway right there.
                beside = max(o[1] - wall[0], wall[0] - o[2])
                if beside <= door and abs(tip - o[0]) <= near:
                    side = o[0]
                continue
            d = (tip - o[0]) if end == 0 else (o[0] - tip)
            if -overhang <= d <= door and (best is None or abs(d) < abs(best - tip)):
                best = o[0]
        if side is not None and (best is None or abs(best - tip) > near):
            return side
        return best

    # Trimming a wall to the crossing one does not make it a short stub.
    drawn = {id(v): v[2] - v[1] for v in (*hall, *vall)}
    for _ in range(8):
        changed = False
        for walls, others in ((hall, vall), (vall, hall)):
            for v in list(walls):
                if v[4]:
                    continue
                a, b = reach(v, 0, others), reach(v, 1, others)
                # A long partition may stop short beside a doorway.
                if max(drawn[id(v)], v[2] - v[1]) >= ppm * 2.0:
                    a = v[1] if a is None and b is not None else a
                    b = v[2] if b is None and a is not None else b
                if a is None or b is None or b - a < ppm * 1.0:
                    walls.remove(v)
                    changed = True
                elif (a, b) != (v[1], v[2]):
                    # Filled ends are doorway candidates for the opening reader.
                    vertical = walls is vall
                    if a < v[1]:
                        gaps.append((vertical, v[0], a, v[1]))
                    if b > v[2]:
                        gaps.append((vertical, v[0], v[2], b))
                    v[1], v[2] = a, b
                    changed = True
        if not changed:
            break
    nh, nv = count[False], count[True]
    hall = [w[:4] for w in hall[:nh]] + _merge([w[:4] for w in hall[nh:]], tol, 0)
    vall = [w[:4] for w in vall[:nv]] + _merge([w[:4] for w in vall[nv:]], tol, 0)
    lines, shifted = [], [{}, {}]
    for vertical, walls in ((False, hall), (True, vall)):
        for i, (axis, s, e, _) in enumerate(walls):
            pair = _refine(binary.T if vertical else binary, axis, s, e, ppm)
            if not pair:
                # Every envelope edge must be a drawn wall pair.
                if i < count[vertical]:
                    return None
                continue
            center, gap = pair
            new = round(center)
            shifted[vertical].setdefault(round(axis), []).append((s, e, new))
            lines.append(Line(vertical, new, round(s), round(e), max(1, round(gap))))
    for line in lines:
        mapping = shifted[not line.vertical]

        def snapped(tip):
            return next(
                (v for s, e, v in mapping.get(tip, ()) if s - near <= line.axis <= e + near), tip
            )

        line.start = snapped(line.start)
        line.end = snapped(line.end)
    bounds = tuple(shifted[i % 2 == 0][round(v)][0][2] for i, v in enumerate((x0, y0, x1, y1)))
    if not 6 <= len(lines) <= 150 or any(line.length < 2 for line in lines):
        return None
    lines = sorted(lines, key=lambda line: (line.vertical, line.axis, line.start))
    return bounds, lines, [g for g in gaps if g[3] - g[2] >= 2]
