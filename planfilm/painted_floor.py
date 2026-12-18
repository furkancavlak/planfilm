"""Trace colour-filled floor plans from their dominant pastel interior.

``trace(rgb, width_m)`` segments the light chromatic floor colour that encloses
the most dark stroke ink, adds enclosed near-white rooms such as garages and
the structural walls around it, and rejects other-coloured decks, porches and
terraces. Everything is measured in metres via ``width_m``.
"""

import math

import cv2
import numpy as np

from .structure import Line


def _u8(mask):
    return mask.astype(np.uint8)


def _disk(size):
    size = max(3, int(round(size)) | 1)
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))


def _fill(mask):
    pad = np.pad(_u8(mask), 1)
    cv2.floodFill(pad, None, (0, 0), 1)
    return mask | (pad[1:-1, 1:-1] == 0)


def _bridge(mask, size):
    """Close gaps along rows and columns, such as doorways between wall ends."""
    size, mask = max(3, int(round(size))), _u8(mask)
    rows = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((1, size), np.uint8))
    cols = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((size, 1), np.uint8))
    return (rows | cols) > 0


def _keep(mask, share):
    count, labels, stats, _ = cv2.connectedComponentsWithStats(_u8(mask), connectivity=8)
    if count < 2:
        return np.zeros_like(mask, bool)
    areas = stats[1:, cv2.CC_STAT_AREA]
    return np.isin(labels, np.flatnonzero(areas >= areas.max() * share) + 1)


def _interior(light, hue, dark, width_m):
    """Pick the hue family whose filled extent encloses the most dark ink."""
    hist = np.bincount((hue[light] // 5).astype(int) % 72, minlength=72).astype(float)
    hist = hist + np.roll(hist, 1) + np.roll(hist, -1)
    best = None
    for _ in range(4):
        peak = int(hist.argmax())
        if hist[peak] < light.size * 0.01:
            break
        hist[[(peak + k) % 72 for k in range(-4, 5)]] = 0
        mask = light & (np.abs((hue - peak * 5 - 2.5 + 180) % 360 - 180) <= 17.5)
        mask = cv2.morphologyEx(_u8(mask), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)) > 0
        xs = np.nonzero(mask)[1]
        if xs.size < light.size * 0.01:
            continue
        ppm = max(4.0, (np.percentile(xs, 99.5) - np.percentile(xs, 0.5)) / width_m)
        closed = cv2.morphologyEx(_u8(mask), cv2.MORPH_CLOSE, _disk(0.5 * ppm)) > 0
        filled = _keep(_fill(closed), 0.1)
        score = int((dark & filled).sum())
        if best is None or score > best[0]:
            best = score, filled
    return best


def _thickness(mask, ppm):
    """Modal stroke width from distance-transform ridges, ignoring hairlines."""
    dist = cv2.distanceTransform(_u8(mask), cv2.DIST_L2, 3)
    ridge = (dist >= cv2.dilate(dist, np.ones((3, 3), np.uint8))) & (dist >= 1.5)
    widths = np.round(dist[ridge] * 2).astype(int) - 1
    if widths.size < 20:
        return max(3.0, 0.18 * ppm)
    return float(np.clip(np.bincount(widths).argmax(), max(2.0, 0.08 * ppm), 0.45 * ppm))


def _garages(thick, inner, white, ppm, t):
    """Near-white rooms enclosed by structural walls next to the interior."""
    near = cv2.dilate(_u8(inner), _disk(2 * t + 0.8 * ppm)) > 0
    barrier = _bridge(thick, 1.9 * ppm) | inner
    for reach, extent in ((1.9, 0.6), (3.5, 0.75), (7.5, 0.8)):
        # Close a garage opening along anchored jambs, without also closing
        # the interior of the garage between the long side walls.
        if reach > 2:
            for mask in (thick, thick.T):
                source = _u8(mask)
                ends = cv2.morphologyEx(
                    source, cv2.MORPH_OPEN, np.ones((1, int(0.63 * ppm) | 1), np.uint8)
                )
                closed = cv2.morphologyEx(
                    ends, cv2.MORPH_CLOSE, np.ones((1, int(reach * ppm) | 1), np.uint8)
                )
                barrier |= (closed if mask is thick else closed.T) > 0
        count, labels, stats, _ = cv2.connectedComponentsWithStats(_u8(~barrier), connectivity=4)
        edge = set(
            np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]])).tolist()
        )
        found = np.zeros_like(inner)
        for i in range(1, count):
            x, y, w, h, area = stats[i].tolist()
            if i in edge or area < 10 * ppm * ppm or min(w, h) < 2.5 * ppm or area < extent * w * h:
                continue
            region = labels[y : y + h, x : x + w] == i
            if (
                white[y : y + h, x : x + w][region].mean() < 0.7
                or not near[y : y + h, x : x + w][region].any()
            ):
                continue
            found[y : y + h, x : x + w] |= region
        if found.any():
            return found
    return np.zeros_like(inner)


def _runs(thick, near, t, ppm):
    """Straight axis-aligned wall runs of structural thickness."""
    out, span = [], max(8, int(round(0.5 * ppm)))
    for vertical, mask, inside in ((False, thick, near), (True, thick.T, near.T)):
        opened = cv2.morphologyEx(_u8(mask), cv2.MORPH_OPEN, np.ones((1, span), np.uint8))
        count, _, stats, centres = cv2.connectedComponentsWithStats(opened, connectivity=8)
        for (x, y, w, h, area), (_, cy) in zip(stats[1:].tolist(), centres[1:].tolist()):
            depth = area / w
            if w < max(0.6 * ppm, 3 * depth) or h > 3 * t + 2:
                continue
            if (
                not 0.4 * t <= depth <= max(2.2 * t, 0.1 * ppm)
                or not inside[int(round(cy)), x + w // 2]
            ):
                continue
            out.append(Line(vertical, int(round(cy)), x, x + w - 1, max(1, int(round(depth)))))
    return out


def _inclined(d):
    angle = math.degrees(math.atan2(d[1], d[0])) % 180
    return min(angle, 180 - angle) > 6 and abs(angle - 90) > 6


def _collapse(poly, ppm):
    """Fold contour edges too short for a wall into the corner of an inclined neighbour.

    Otherwise the short edge is dropped and leaves an open joint in the
    facade. Orthogonal outlines are untouched.
    """
    pts = [np.asarray(p, float) for p in poly]
    changed = True
    while changed and len(pts) > 3:
        changed = False
        n = len(pts)
        for k in range(n):
            p, q = pts[k], pts[(k + 1) % n]
            if math.hypot(*(q - p)) >= 0.5 * ppm:
                continue
            before, after = pts[k - 1], pts[(k + 2) % n]
            if not (
                (math.hypot(*(p - before)) >= 0.5 * ppm and _inclined(p - before))
                or (math.hypot(*(after - q)) >= 0.5 * ppm and _inclined(after - q))
            ):
                continue
            joint = _meet(before, p - before, q, after - q)
            if joint is None or math.hypot(*(joint - (p + q) / 2)) > 0.5 * ppm:
                joint = (p + q) / 2
            pts[k] = joint
            del pts[(k + 1) % n]
            changed = True
            break
    return np.array(pts)


def _meet(p, u, q, v):
    """Intersection of two lines given by point and direction, if not near parallel."""
    nu, nv = math.hypot(*u), math.hypot(*v)
    if nu < 1e-9 or nv < 1e-9:
        return None
    det = u[0] * v[1] - u[1] * v[0]
    if abs(det) < math.sin(math.radians(10)) * nu * nv:
        return None
    w = q - p
    return p + u * ((w[0] * v[1] - w[1] * v[0]) / det)


def _outline(plan, t, ppm):
    """Footprint edges moved onto the wall centreline; off-axis ones kept apart.

    Inclined edges are mitred onto the centreline of their neighbours, so a
    chain of slanted facades and its junctions with axis walls stay closed.
    """
    lines, slant, height, width = [], [], *plan.shape
    contours, _ = cv2.findContours(_u8(plan), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    thickness = max(1, int(round(t)))
    for contour in contours:
        poly = cv2.approxPolyDP(contour, max(1.5, 0.12 * ppm), True)[:, 0, :].astype(float)
        if len(poly) > 3:
            poly = _collapse(poly, ppm)
        edges = []
        for p, q in zip(poly, np.roll(poly, -1, 0)):
            d = q - p
            length = math.hypot(*d)
            if length < 1e-6:
                edges.append(None)
                continue
            normal = np.array([-d[1], d[0]]) / length
            probe = (p + q) / 2 + normal * max(2.0, t)
            px, py = int(np.clip(probe[0], 0, width - 1)), int(np.clip(probe[1], 0, height - 1))
            if not plan[py, px]:
                normal = -normal
            edges.append((p, q, p + normal * t / 2, q + normal * t / 2, d, length))

        def joint(first, second):
            # Shared end of two consecutive edges on the wall centreline.
            meet = _meet(first[2], first[4], second[2], second[4])
            if meet is not None and math.hypot(*(meet - second[0])) <= 2 * t + 0.2 * ppm:
                return meet
            return (first[3] + second[2]) / 2

        for k, edge in enumerate(edges):
            if edge is None or edge[5] < 0.5 * ppm:
                continue
            p, q, a, b, d, length = edge
            angle = math.degrees(math.atan2(d[1], d[0])) % 180
            if _inclined(d):
                before, after = edges[k - 1], edges[(k + 1) % len(edges)]
                if before is not None and before[5] >= 0.5 * ppm:
                    a = joint(before, edge)
                if after is not None and after[5] >= 0.5 * ppm:
                    b = joint(edge, after)
            if min(angle, 180 - angle) <= 6:
                lines.append(
                    Line(
                        False,
                        int(round((a[1] + b[1]) / 2)),
                        int(min(p[0], q[0])),
                        int(max(p[0], q[0])),
                        thickness,
                    )
                )
            elif abs(angle - 90) <= 6:
                lines.append(
                    Line(
                        True,
                        int(round((a[0] + b[0]) / 2)),
                        int(min(p[1], q[1])),
                        int(max(p[1], q[1])),
                        thickness,
                    )
                )
            else:
                slant.append([*(int(round(v)) for v in (*a, *b)), thickness])
    return lines, slant


def _merge(lines, tol, gap):
    lines, changed = sorted(lines, key=lambda line: -line.length), True
    while changed:
        changed, out = False, []
        for line in lines:
            for kept in out:
                if (
                    kept.vertical == line.vertical
                    and abs(kept.axis - line.axis) <= tol
                    and line.start <= kept.end + gap
                    and line.end >= kept.start - gap
                ):
                    kept.start, kept.end = min(kept.start, line.start), max(kept.end, line.end)
                    changed = True
                    break
            else:
                out.append(Line(line.vertical, line.axis, line.start, line.end, line.thickness))
        lines = out
    return lines


def _axes(values, low, high, gap):
    out = [low]
    for value in sorted(int(round(v)) for v in values):
        if out[-1] + gap <= value <= high - gap:
            out.append(value)
    return out + [high]


def _trim(pieces, lines, ppm):
    """Trim shallow strips of facade ink projecting across a recessed wall."""
    for line in lines:
        if line.length < 2 * ppm:
            continue

        def local(rect):
            _, a, b, c, d = rect
            return (c, d, a, b) if line.vertical else (a, b, c, d)

        mid = (line.start + line.end) / 2
        for side in (-1, 1):
            probe = line.axis + side * 0.42 * ppm
            if any(a <= mid < b and c <= probe < d for a, b, c, d in map(local, pieces)):
                continue
            trimmed = []
            for cell in pieces:
                a, b, c, d = local(cell)
                tip = d if side > 0 else c
                if (
                    min(b, line.end) <= max(a, line.start)
                    or not c <= line.axis <= d
                    or not 0 < (tip - line.axis) * side <= 0.32 * ppm
                ):
                    trimmed.append(cell)
                    continue
                for left, r, t, u in (
                    (a, line.start, c, d),
                    (line.end, b, c, d),
                    (
                        max(a, line.start),
                        min(b, line.end),
                        c if side > 0 else line.axis,
                        line.axis if side > 0 else d,
                    ),
                ):
                    if left < r and t < u:
                        trimmed.append(
                            [cell[0], *([t, u, left, r] if line.vertical else [left, r, t, u])]
                        )
            pieces = trimmed
    return pieces


def _retile(pieces):
    """Find the largest solid core of each room, retaining all edge strips."""
    result = []
    for label in sorted({p[0] for p in pieces}):
        parts = [p for p in pieces if p[0] == label]
        if len(parts) < 3:
            result.extend(parts)
            continue
        xs = sorted({x for p in parts for x in p[1:3]})
        ys = sorted({y for p in parts for y in p[3:5]})
        grid = np.zeros((len(ys) - 1, len(xs) - 1), bool)
        for _, a, b, c, d in parts:
            grid[ys.index(c) : ys.index(d), xs.index(a) : xs.index(b)] = True
        # Histogram of contiguous vertical spans, in source pixels.
        tops = np.zeros(grid.shape[1], int)
        best = (0, 0, 0, 0, 0)
        for j, row in enumerate(grid):
            tops[~row] = j + 1
            stack = []
            for i, top in enumerate([*tops, j + 1]):
                start = i
                while stack and stack[-1][1] < top:
                    start, k = stack.pop()
                    area = (ys[j + 1] - ys[k]) * (xs[i] - xs[start])
                    best = max(best, (area, start, i, int(k), j + 1))
                if not stack or stack[-1][1] != top:
                    stack.append((start, top))
        _, start, end, first, last = best
        grid[first:last, start:end] = False
        result.append([label, xs[start], xs[end], ys[first], ys[last]])
        active = {}
        for j, row in enumerate(grid):
            change = np.diff(row.astype(np.int8), prepend=0, append=0)
            for left, r in zip(np.flatnonzero(change == 1), np.flatnonzero(change == -1)):
                cell = active.get((left, r))
                if cell and cell[4] == ys[j]:
                    cell[4] = ys[j + 1]
                else:
                    active[left, r] = [label, xs[left], xs[r], ys[j], ys[j + 1]]
                    result.append(active[left, r])
    return result


def _pieces(plan, walls, lines, slant, bounds, ppm):
    """Tile the footprint with axis cells labelled by the free space they hold."""
    free = plan & ~walls
    count, labels, stats, _ = cv2.connectedComponentsWithStats(_u8(free), connectivity=4)
    small = np.flatnonzero(stats[:, cv2.CC_STAT_AREA] < ppm * ppm)
    free[np.isin(labels, small[small > 0])] = False
    if not free.any():
        return []
    _, labels = cv2.distanceTransformWithLabels(
        _u8(~free), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_CCOMP
    )
    x0, y0, x1, y1 = bounds
    xs = [line.axis for line in lines if line.vertical]
    ys = [line.axis for line in lines if not line.vertical]
    step = max(2.0, 0.6 * ppm)
    for ax, ay, bx, by, _ in slant:
        xs += np.linspace(ax, bx, max(1, int(abs(bx - ax) / step)) + 1).tolist()
        ys += np.linspace(ay, by, max(1, int(abs(by - ay) / step)) + 1).tolist()
    gap = max(2, int(round(0.12 * ppm)))
    xs, ys = _axes(xs, x0, x1, gap), _axes(ys, y0, y1, gap)
    total = cv2.integral(_u8(plan))
    pieces, last, ids = [], {}, {}
    for j in range(len(ys) - 1):
        ya, yb, row = ys[j], ys[j + 1], []
        for xa, xb in zip(xs, xs[1:]):
            cover = total[yb, xb] - total[ya, xb] - total[yb, xa] + total[ya, xa]
            if cover * 2 < (yb - ya) * (xb - xa):
                row.append(None)
                continue
            row.append(int(np.bincount(labels[ya:yb, xa:xb][plan[ya:yb, xa:xb]]).argmax()))
        i = 0
        while i < len(row):
            label, start = row[i], i
            while i < len(row) and row[i] == label:
                i += 1
            if label is None:
                continue
            key = label, xs[start], xs[i]
            previous = last.get(key)
            if previous and previous[4] == ya:
                previous[4] = yb
            else:
                last[key] = [ids.setdefault(label, len(ids)), xs[start], xs[i], ya, yb]
                pieces.append(last[key])
    return _retile(_trim(pieces, lines, ppm)) if slant and len(pieces) <= 300 else pieces


def trace(rgb, width_m):
    """Return ``(bounds, lines, pieces, oblique)`` in source pixels, or None.

    ``oblique`` is False for orthogonal footprints, otherwise a list of
    ``[x0, y0, x1, y1, thickness]`` angled boundary wall centrelines.
    """
    rgb = np.asarray(rgb)
    if rgb.ndim != 3 or rgb.shape[2] < 3 or min(rgb.shape[:2]) < 32 or not width_m or width_m <= 0:
        return None
    rgb = np.ascontiguousarray(rgb[..., :3], dtype=np.uint8)
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB).astype(np.float32)
    lum, a, b = lab[..., 0], lab[..., 1] - 128, lab[..., 2] - 128
    chroma, hue = np.hypot(a, b), np.degrees(np.arctan2(b, a)) % 360
    paper = float(np.percentile(lum, 95))
    dark, ink = lum < paper * 0.45, lum < paper * 0.72
    found = _interior((lum > paper * 0.6) & (chroma > 9), hue, dark, width_m)
    if found is None or found[1].sum() < 0.03 * lum.size:
        return None
    inner = found[1]
    xs = np.nonzero(inner.any(axis=0))[0]
    ppm = (xs[-1] - xs[0] + 1) / width_m
    if ppm < 4:
        return None
    supported = dark & (cv2.dilate(_u8(inner), _disk(0.6 * ppm)) > 0)
    if supported.sum() < 0.002 * lum.size:
        return None
    # Where the fill stops at a jamb, sample the full stroke for its width.
    # A narrow dilation may only see the inside half of a heavy partition.
    if found[0] < 0.002 * lum.size:
        supported = dark & (cv2.dilate(_u8(inner), _disk(ppm)) > 0)
    t = _thickness(supported, ppm)
    k = max(2, int(round(t * 0.5)))
    thick = cv2.morphologyEx(_u8(dark), cv2.MORPH_OPEN, np.ones((k, k), np.uint8)) > 0
    white = (lum > paper * 0.85) & (chroma < 8)
    house = inner | _garages(thick, inner, white, ppm, t)
    band = cv2.dilate(_u8(house), _disk(3 * t + 0.3 * ppm)) > 0
    rim = cv2.dilate(_u8(house), _disk(3 * t)) > 0
    plan = house | (_bridge(thick, 1.9 * ppm) & band) | (ink & rim)
    plan = _fill(cv2.morphologyEx(_u8(plan), cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8)) > 0)
    plan = _keep(cv2.morphologyEx(_u8(plan), cv2.MORPH_OPEN, _disk(0.3 * ppm)) > 0, 0.15)
    if not plan.any():
        return None
    cols, rows = np.nonzero(plan.any(axis=0))[0], np.nonzero(plan.any(axis=1))[0]
    bounds = int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1
    edges, slant = _outline(plan, t, ppm)
    near = cv2.dilate(_u8(plan), _disk(2 * t)) > 0
    lines = _merge(edges + _runs(thick & near, near, t, ppm), max(3.0, 2.2 * t), 1.2 * ppm)
    lines = [line for line in lines if line.length >= 0.6 * ppm]
    perimeter = sum(
        math.hypot(*np.subtract(line.coords()[2:], line.coords()[:2])) for line in edges
    )
    slanted = sum(math.hypot(s[2] - s[0], s[3] - s[1]) for s in slant)
    oblique = slant if slanted >= 0.08 * (perimeter + slanted) else False
    if len(lines) > 150 or len(slant) > 90:
        return None
    walls = _bridge(thick, 1.1 * ppm) & plan
    pieces = _pieces(plan, walls, lines, oblique or [], bounds, ppm)
    if len(pieces) < 2 or len(lines) < 4:
        return None
    return bounds, lines, pieces, oblique


def _pair(first, second, ppm):
    """One segment spanning two collinear fragments, or None."""
    if math.dist(first[:2], first[2:4]) < math.dist(second[:2], second[2:4]):
        first, second = second, first
    # Keep the longer fragment's line; its angle is the better estimate.
    ax, ay, bx, by, t = first
    cx, cy, dx, dy, _ = second
    n, m = math.dist((ax, ay), (bx, by)), math.dist((cx, cy), (dx, dy))
    if m < 1e-6:
        return None
    ux, uy = (bx - ax) / n, (by - ay) / n
    if abs(ux * (dy - cy) - uy * (dx - cx)) > math.sin(math.radians(4)) * m:
        return None
    if max(abs(ux * (y - ay) - uy * (x - ax)) for x, y in ((cx, cy), (dx, dy))) > max(
        t, 0.08 * ppm
    ):
        return None
    along = sorted(ux * (x - ax) + uy * (y - ay) for x, y in ((cx, cy), (dx, dy)))
    if along[0] > n + 0.35 * ppm or along[1] < -0.35 * ppm:
        return None
    low, high = min(0.0, along[0]), max(n, along[1])
    return [ax + ux * low, ay + uy * low, ax + ux * high, ay + uy * high, t]


def _join(kept, ppm):
    """Merge collinear partition fragments split by gaps too narrow to walk through."""
    segments = [[*map(float, edge[:4]), edge[4]] for edge in kept]
    merged = True
    while merged:
        merged = False
        for i in range(len(segments)):
            for j in range(i + 1, len(segments)):
                joined = _pair(segments[i], segments[j], ppm)
                if joined:
                    segments[i] = joined
                    del segments[j]
                    merged = True
                    break
            if merged:
                break
    return segments


def _reach(segment, walls, ppm):
    """Extend partition ends that stop just short of another wall."""
    ax, ay, bx, by, t = segment
    n = math.dist((ax, ay), (bx, by))
    if n < 1e-6:
        return segment
    ux, uy = (bx - ax) / n, (by - ay) / n
    ends = [[ax, ay], [bx, by]]
    for end, sign in ((ends[0], -1), (ends[1], 1)):
        best = None
        for cx, cy, dx, dy, width in walls:
            vx, vy = dx - cx, dy - cy
            det = (sign * ux) * vy - (sign * uy) * vx
            m = math.hypot(vx, vy)
            if m < 1e-6 or abs(det) < math.sin(math.radians(20)) * m:
                continue
            wx, wy = cx - end[0], cy - end[1]
            s = (wx * vy - wy * vx) / det
            r = (wx * sign * uy - wy * sign * ux) / det
            slack = width / 2 / m
            if not -slack <= r <= 1 + slack or not 0.5 < s <= 0.3 * ppm + width / 2:
                continue
            if best is None or s < best:
                best = s
        if best is not None:
            end[0] += sign * ux * best
            end[1] += sign * uy * best
    return [*ends[0], *ends[1], t]


def partitions(ink, exterior, ppm, pieces, walls=()):
    """Preserve thick interior strokes parallel to the oblique facade directions.

    Collinear fragments split by gaps narrower than a doorway are joined, and
    ends that stop just short of ``walls`` (lines or ``[x0, y0, x1, y1, t]``
    in source pixels), the exterior or another partition are extended to it.
    """
    thick = cv2.distanceTransform(_u8(ink > 150), cv2.DIST_L2, 5)
    runs = cv2.HoughLinesP(
        _u8(thick > max(1.3, 0.05 * ppm)),
        1,
        np.pi / 360,
        max(4, round(0.55 * ppm)),
        minLineLength=0.8 * ppm,
        maxLineGap=0.16 * ppm,
    )
    if runs is None:
        return []

    def angle(x, y, u, v, t=0):
        return math.degrees(math.atan2(v - y, u - x)) % 180

    def length(edge):
        return math.dist(edge[:2], edge[2:4])

    def near(point, edge):
        x, y = point
        a, b, c, d, _ = edge
        n = length(edge)
        projection = ((x - a) * (c - a) + (y - b) * (d - b)) / n
        return (
            -0.28 * ppm <= projection <= n + 0.28 * ppm
            and abs((x - a) * (d - b) - (y - b) * (c - a)) < 0.25 * ppm * n
        )

    axes = [angle(*e) for e in exterior if length(e) > 2 * ppm]
    kept = []
    t = max(2, round(0.12 * ppm))
    for edge in sorted(runs[:, 0].tolist(), key=length, reverse=True)[:350]:
        theta = angle(*edge)
        if not any(abs(theta - axis) < 4 for axis in axes):
            continue
        x, y, u, v = edge
        a, b = (x + u) / 2, (y + v) / 2
        if not any(
            left <= a <= right and top <= b <= bottom for _, left, right, top, bottom in pieces
        ):
            continue
        if any(
            near((a, b), other) and abs(theta - angle(*other)) < 10 for other in exterior + kept
        ):
            continue
        kept.append([*edge, t])
        if len(kept) >= 60:
            break
    joined = _join(kept, ppm)
    targets = [[*map(float, e[:5])] for e in exterior] + [
        [*map(float, w.coords()), float(w.thickness)]
        if hasattr(w, "coords")
        else [*map(float, w[:5])]
        for w in walls
    ]
    out = []
    for i, segment in enumerate(joined):
        others = targets + [s for j, s in enumerate(joined) if j != i]
        ax, ay, bx, by, _ = _reach(segment, others, ppm)
        out.append([int(round(v)) for v in (ax, ay, bx, by)] + [int(segment[4])])
    return out
