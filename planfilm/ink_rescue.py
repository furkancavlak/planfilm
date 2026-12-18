"""Second-chance wall masks for textured, colourful plans.

Marketing plans often fill floors with wood, tile or lawn textures. The
primary tracer then rejects interior walls because neither side contrasts with
bare paper. Dark wall fill survives a luminance threshold, so binary masks of
that fill (optionally opened at the estimated wall thickness) give the tracer
clean strokes again. A candidate is only accepted when its walls genuinely
enclose rooms, and a closed primary result is never replaced.
"""

import cv2
import numpy as np

from .structure import Line

# Grey levels below which a pixel counts as wall fill (gray < threshold).
THRESHOLDS = (70, 125, 185)
MAX_PIXELS = 3300 * 3300
MAX_EVALUATIONS = 8
MAX_ROOMS = 150


def _thickness(mask, unit):
    """Most common perpendicular run length of the mask, weighted by ink."""
    lo = max(3, round(unit * 0.003))
    hi = max(lo + 2, round(unit * 0.04))
    counts = np.zeros(hi + 1)
    for field in (mask, mask.T):
        padded = np.pad(field.astype(np.int8), ((0, 0), (1, 1)))
        changes = np.diff(padded, axis=1)
        lengths = np.flatnonzero(changes == -1) - np.flatnonzero(changes == 1)
        lengths = lengths[(lengths >= lo) & (lengths <= hi)]
        counts += np.bincount(lengths, minlength=hi + 1)[: hi + 1]
    weighted = np.convolve(counts * np.arange(hi + 1), np.ones(3), "same")
    return int(np.argmax(weighted)) if weighted.max() > 0 else None


def _masks(ink):
    """Yield distinct dark-fill masks, cleanest first, as 0/255 ink images."""
    unit = min(ink.shape)
    previous = []
    for threshold in THRESHOLDS:
        mask = ink > 255 - threshold
        if not 0.003 <= mask.mean() <= 0.4:
            continue
        variants = []
        thickness = _thickness(mask, unit)
        if thickness:
            size = max(3, round(thickness * 0.6))
            opened = cv2.morphologyEx(
                mask.astype(np.uint8), cv2.MORPH_OPEN, np.ones((size, size), np.uint8)
            ).astype(bool)
            if opened.mean() >= 0.002:
                variants.append(opened)
        variants.append(mask)
        for variant in variants:
            # Neighbouring thresholds often agree on crisp drawings.
            if any(np.count_nonzero(variant ^ old) < 0.01 * variant.sum() for old in previous):
                continue
            previous.append(variant)
            yield variant.astype(np.uint8) * 255


def _on_border(bounds, line, gap):
    x0, y0, x1, y1 = bounds
    edges = (x0, x1) if line.vertical else (y0, y1)
    return min(abs(line.axis - edge) for edge in edges) <= max(gap, line.thickness)


def framed(bounds, lines, gap):
    """A sheet border: lines on the bounding box that never join the drawing inside."""
    from . import vision

    border = [line for line in lines if _on_border(bounds, line, gap)]
    inner = [line for line in lines if not _on_border(bounds, line, gap)]
    return (
        len(border) >= 2
        and bool(inner)
        and not any(vision._joins(b, i, gap) for b in border for i in inner)
    )


def _without_frames(ink, panels):
    """Erase border strokes of framed panels so the inner group can be traced."""
    gap = max(3, round(min(ink.shape) * 0.016))
    cleaned, changed = ink.copy(), False
    for bounds, lines in panels:
        if not framed(bounds, lines, gap):
            continue
        for line in lines:
            if _on_border(bounds, line, gap):
                a, b, c, d = line.coords()
                h = line.thickness // 2 + 3
                cv2.rectangle(cleaned, (a - h, b - h), (c + h, d + h), 0, -1)
                changed = True
    return cleaned if changed else None


def bridges(ink, lines, ppm):
    """Virtual room boundaries across clean, opening-sized gaps in a straight wall.

    Two collinear runs of similar thickness, both anchored to perpendicular
    walls, with an empty corridor between them of 0.6-2.6 m and nothing
    crossing it. The result is meant for room detection and opening hints only,
    never as drawn walls.
    """
    from . import vision

    if ppm <= 0 or len(lines) > 450:
        return []
    mask = ink >= 128
    out = []
    for a in lines:
        t = max(2, a.thickness)
        tol = max(2, t // 2)
        collinear = [
            o
            for o in lines
            if o is not a and o.vertical == a.vertical and abs(o.axis - a.axis) <= tol
        ]
        if any(o.start <= a.end < o.end for o in collinear):
            continue
        after = [o for o in collinear if o.start > a.end]
        if not after:
            continue
        b = min(after, key=lambda o: o.start)
        t = max(t, b.thickness)
        if max(a.thickness, b.thickness) > 1.6 * max(1, min(a.thickness, b.thickness)):
            continue
        if not 0.6 * ppm <= b.start - a.end <= 2.6 * ppm:
            continue
        if min(a.length, b.length) < 0.25 * ppm:
            continue
        half, inset = max(1, t // 2), max(2, t // 2)
        s, e = a.end + inset, b.start - inset

        def band(lo, hi):
            lo, hi = max(0, lo), max(0, hi)
            low, high = max(0, a.axis - half), a.axis + half + 1
            return mask[low:high, lo:hi] if not a.vertical else mask[lo:hi, low:high]

        corridor = band(s, e)
        if corridor.size == 0 or corridor.mean() > 0.2:
            continue
        # Both flanks must be solid right up to the gap.
        reach = max(3, 2 * t)
        left, right = band(a.end - reach, a.end - 1), band(b.start + 1, b.start + reach)
        if not left.size or not right.size or min(left.mean(), right.mean()) < 0.6:
            continue
        across = [o for o in lines if o.vertical != a.vertical]
        if any(s < o.axis < e and o.start - t <= a.axis <= o.end + t for o in across):
            continue
        anchor = round(max(t, 0.15 * ppm))
        if not all(any(vision._joins(w, o, anchor) for o in across) for w in (a, b)):
            continue
        out.append(Line(a.vertical, a.axis, a.end, b.start, min(a.thickness, b.thickness)))
        if len(out) >= 60:
            break
    return out


def _score(sheet, ink):
    """Rank closed enclosure: closed floors, enclosed share, then room count."""
    from . import vision

    panels, _, ppm = sheet
    gap = max(3, round(min(ink.shape) * 0.016))
    total = enclosed = rooms = closed = 0
    for bounds, lines in panels:
        if framed(bounds, lines, gap):
            return None
        x0, y0, x1, y1 = bounds
        total += (x1 - x0) * (y1 - y0)
        if len(lines) < 4:
            continue
        pieces, approximate = vision._rooms(lines + bridges(ink, lines, ppm), bounds)
        if approximate:
            continue
        closed += 1
        enclosed += sum((b - a) * (d - c) for _, a, b, c, d in pieces)
        rooms += len({piece[0] for piece in pieces})
    if not closed or not total or rooms > MAX_ROOMS:
        return None
    return closed / len(panels), round(enclosed / total, 1), min(rooms, 40)


def _trace(ink, width_m):
    from . import vision

    try:
        return vision._sheet(ink, width_m)
    except ValueError:
        return None


def rescue(ink, width_m):
    """Retrace a failed textured plan from dark-fill masks.

    Returns ``(candidate_ink, panels, decks, ppm)`` or ``None`` when the
    primary trace already encloses every floor or no mask does better.
    """
    from . import vision

    if not isinstance(ink, np.ndarray) or ink.ndim != 2 or ink.dtype != np.uint8:
        return None
    if ink.size > MAX_PIXELS or min(ink.shape) < 64:
        return None
    if type(width_m) not in (int, float) or not 1 <= width_m <= 100:
        return None

    primary = _trace(ink, width_m)
    baseline = None
    if primary:
        gap = max(3, round(min(ink.shape) * 0.016))
        if all(
            not framed(bounds, lines, gap) and not vision._rooms(lines, bounds)[1]
            for bounds, lines in primary[0]
        ):
            return None
        baseline = _score(primary, ink)

    queue, best, best_key, evaluations = [], None, baseline, 0
    if primary:
        descended = _without_frames(ink, primary[0])
        if descended is not None:
            queue.append(descended)
    masks = _masks(ink)
    while evaluations < MAX_EVALUATIONS:
        candidate = queue.pop(0) if queue else next(masks, None)
        if candidate is None:
            break
        evaluations += 1
        sheet = _trace(candidate, width_m)
        if not sheet:
            continue
        key = _score(sheet, candidate)
        if key is None:
            descended = _without_frames(candidate, sheet[0])
            if descended is not None:
                queue.append(descended)
            continue
        if best_key is None or key > best_key:
            best, best_key = (candidate, *sheet), key
    return best
