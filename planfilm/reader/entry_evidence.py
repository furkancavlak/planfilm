"""Recover strong exterior entrances on traced walls from local raster evidence.

detect(ink, floor, rgb=None) inspects wall gaps or thickness dips on exterior
walls (confirmed by orient.outward) and keeps only gaps with door evidence: a
quarter-circle swing (solid or dashed, single or double leaf), a perpendicular
leaf, a filled entrance triangle beside the gap, or an angled leaf by a tinted
landing. A gap on its own never produces a door. All lengths scale with
px_per_m, so the same thresholds apply at any working resolution.
"""

import math

import cv2
import numpy as np

from planfilm.shared import orient

ARC = 0.38  # ring hit fraction above the neighbouring rings
ARC_WITH_LEAF = (0.25, 0.6)
DOUBLE = 0.30
ANGLED_LEAF = 0.80
LOW_COVER = 0.5  # wall band ink fraction inside an opening
THETA = np.linspace(0.12, math.pi / 2 - 0.12, 24)
ALONG = np.linspace(0.15, 0.92, 12)
ACUTE = np.radians(np.arange(25, 80, 10))


def _odd(n):
    return max(3, int(round(n)) | 1)


def _runs(mask):
    edges = np.diff(mask.astype(np.int8), prepend=0, append=0)
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)))


def _hits(field, u, v):
    u, v = np.rint(u).astype(int), np.rint(v).astype(int)
    ok = (u >= 0) & (v >= 0) & (u < field.shape[1]) & (v < field.shape[0])
    out = np.zeros(u.shape, np.float32)
    out[ok] = field[v[ok], u[ok]]
    return out.mean(axis=-1)


def _arc(field, hinge, d, pivot, s, radii):
    def ring(k):
        return _hits(
            field, hinge + d * k * radii * np.cos(THETA), pivot + s * k * radii * np.sin(THETA)
        )

    return ring(1.0) - np.maximum(ring(0.72), ring(1.28))


def _line(field, hinge, d, pivot, s, length, phi):
    t = ALONG * length
    return _hits(field, hinge + d * t * math.cos(phi), pivot + s * t * math.sin(phi))


def _thin(ink, ppm):
    """Thin strokes (arcs, leaves) survive a top-hat; tints and thick walls do not."""
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (_odd(0.12 * ppm),) * 2)
    hat = cv2.morphologyEx(ink, cv2.MORPH_TOPHAT, kernel)
    return cv2.dilate((hat > 36).astype(np.uint8), np.ones((3, 3), np.uint8))


def _triangles(ink, ppm):
    """Centres of small filled triangles, e.g. entrance markers."""
    otsu, _ = cv2.threshold(ink, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    dark = (ink > max(150, otsu)).astype(np.uint8)
    contours, _ = cv2.findContours(dark, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    lo, hi = max(4, 0.08 * ppm), 0.5 * ppm
    found = []
    for c in contours:
        x, y, w, h = cv2.boundingRect(c)
        area = cv2.contourArea(c)
        if not (lo <= max(w, h) <= hi and min(w, h) >= 0.4 * max(w, h) and area > 6):
            continue
        hull = cv2.contourArea(cv2.convexHull(c))
        if not 0.35 <= area / (w * h) <= 0.7 or hull <= 0 or area / hull < 0.85:
            continue
        if len(cv2.approxPolyDP(c, 0.07 * cv2.arcLength(c, True), True)) == 3:
            m = cv2.moments(c)
            found.append((m["m10"] / m["m00"], m["m01"] / m["m00"]))
    return np.array(found, float).reshape(-1, 2)


def _exterior(floor, index):
    length = math.dist(floor["walls"][index][:2], floor["walls"][index][2:4])
    probe = {"wall": index, "kind": "door"}
    return any(
        orient.outward(floor, {**probe, "offset": float(o)}) is not None
        for o in np.arange(0.3, length - 0.29, 0.25)
    )


def _cues(field, start, axis, half, g0, g1, ppm):
    """Best single swing, double swing and angled leaf hypotheses for one gap."""
    w = g1 - g0
    step = max(1.0, 0.02 * ppm)
    jitter = np.arange(-0.1 * ppm, 0.1 * ppm + 1e-6, step)
    radii = np.arange(max(0.55 * ppm, 0.75 * w), min(1.25 * ppm, 1.2 * w) + 1e-6, step)[:, None]
    pair = np.arange(max(0.3 * ppm, 0.42 * w), min(0.95 * ppm, 0.58 * w) + 1e-6, step)[:, None]
    leaves = np.arange(0.55 * ppm, min(1.1 * ppm, 1.2 * w) + 1e-6, step)[:, None]
    best = {"arc": (0.0, 0.0, g0, g1), "double": (0.0, g0, g1), "acute": (0.0, g0, g1)}
    for s in (-1, 1):
        for pivot in (axis + s * half, axis):
            for j in jitter:
                for edge, d in ((g0, 1), (g1, -1)):
                    hinge = start + edge + j
                    if len(radii):
                        a = _arc(field, hinge, d, pivot, s, radii)
                        k = int(np.argmax(a))
                        r = float(radii[k, 0])
                        leaf = float(_line(field, hinge, d, pivot, s, r, math.pi / 2))
                        if a[k] + 0.4 * leaf > best["arc"][0] + 0.4 * best["arc"][1]:
                            span = sorted((edge + j, edge + j + d * r))
                            best["arc"] = (float(a[k]), leaf, *span)
                    if len(leaves) and pivot != axis:
                        for phi in ACUTE:
                            hit = _line(field, hinge, d, pivot, s, leaves, phi)
                            k = int(np.argmax(hit))
                            if hit[k] > best["acute"][0]:
                                span = sorted((edge + j, edge + j + d * float(leaves[k, 0])))
                                best["acute"] = (float(hit[k]), *span)
                if len(pair):
                    left = start + g0 + j
                    both = np.minimum(
                        _arc(field, left, 1, pivot, s, pair),
                        _arc(field, left + 2 * pair, -1, pivot, s, pair),
                    )
                    k = int(np.argmax(both))
                    if both[k] > best["double"][0]:
                        best["double"] = (float(both[k]), g0 + j, g0 + j + 2 * float(pair[k, 0]))
    return best


def _tint(colour, start, axis, half, g0, g1, s, ppm):
    """True when the outside landing is chromatic and differs from the inside."""
    if colour is None:
        return False
    stats = []
    for side in (s, -s):
        a, b = sorted((axis + side * (half + 0.15 * ppm), axis + side * (half + 0.7 * ppm)))
        box = colour[max(0, int(a)) : max(0, int(b)) + 1, max(0, start + int(g0)) : start + int(g1)]
        if box.size == 0:
            return False
        pixels = box.reshape(-1, 3)
        stats.append((pixels.mean(axis=0), float((pixels.max(1) - pixels.min(1)).mean())))
    (out_mean, out_chroma), (in_mean, in_chroma) = stats
    return out_chroma >= max(25, in_chroma + 10) and np.linalg.norm(out_mean - in_mean) >= 30


def _wall(floor, index, frame, ppm, tris):
    ink, field, colour, vertical = frame
    x, y, ex, ey, thickness = floor["walls"][index]
    origin = floor["source_box"][:2]
    if vertical:
        x, y, ex, ey, origin = y, x, ey, ex, origin[::-1]
    low, high = sorted((x, ex))
    start = max(0, int(math.floor(origin[0] + low * ppm)))
    end = min(ink.shape[1], int(math.ceil(origin[0] + high * ppm)) + 1)
    axis = origin[1] + (y + ey) * ppm / 2
    row = int(round(axis))
    if end - start < 0.6 * ppm or not 0 <= row < ink.shape[0]:
        return []
    half = max(1.0, thickness * ppm / 2)
    b = max(1, int(round(0.6 * half)))
    band = ink[max(0, row - b) : row + b + 1, start:end].astype(np.float32)
    if half <= 2 and row > 1 and row + 2 < ink.shape[0]:
        # On thin walls one extra sill pixel can erase a double door.
        # Sample the adjacent centreline only if both jambs retain ink.
        for delta in (-1, 1):
            alt = ink[row - b + delta : row + b + 1 + delta, start:end]
            if np.mean(alt > 130) > 0.30 and np.mean(alt > 130) + 0.10 < np.mean(band > 130):
                band = alt
    near, far = half + 0.12 * ppm, half + 0.5 * ppm
    rows = [r for r in range(int(axis - far), int(axis + far) + 1) if abs(r - axis) >= near]
    rows = [r for r in rows if 0 <= r < ink.shape[0]]
    if not rows:
        return []
    level, ground = np.percentile(band, 87), np.percentile(ink[rows, start:end], 40)
    if level - ground < 35:
        return []
    cover = (band > (level + ground) / 2).mean(axis=0)
    n = len(cover)

    def mean(a, c):
        a, c = int(np.clip(a, 0, n)), int(np.clip(c, 0, n))
        return (total[c] - total[a]) / (c - a) if c > a else 0.0

    # A triangular entry marker often points at a thinner, still dark sill.
    # Require a local dip bracketed by solid jambs directly above that marker.
    uv = tris[:, ::-1] if vertical else tris
    for u, v in uv:
        if not half < abs(v - axis) <= half + 0.65 * ppm:
            continue
        mid = round(u - start)
        if not 0.4 * ppm < mid < n - 0.4 * ppm:
            continue
        profile = band.mean(axis=0)
        radius = max(2, round(0.16 * ppm))
        side = max(2, round(0.5 * ppm))
        if mid <= radius or mid + radius >= n:
            continue
        top = min(
            profile[max(0, mid - side - radius) : mid - radius].max(),
            profile[mid + radius : min(n, mid + side + radius)].max(),
        )
        dip = np.median(profile[mid - radius : mid + radius])
        if top - dip >= 20:
            for lo, hi in _runs(profile < (top + dip) / 2):
                if lo < mid < hi and 0.50 * ppm <= hi - lo <= 1.55 * ppm:
                    cover[lo:hi] = 0
    total = np.concatenate([[0.0], np.cumsum(cover)])
    gap = max(1, round(0.06 * ppm))
    low_mask = cv2.morphologyEx(
        (cover < LOW_COVER).astype(np.uint8)[None],
        cv2.MORPH_CLOSE,
        np.ones((1, 2 * gap + 1), np.uint8),
        borderType=cv2.BORDER_CONSTANT,
        borderValue=0,
    )[0]
    length = math.dist(floor["walls"][index][:2], floor["walls"][index][2:4])
    found = []
    gaps = _runs(low_mask)
    for i, (g0, g1) in enumerate(gaps):
        if not 0.5 * ppm <= g1 - g0 <= 2.6 * ppm:
            continue
        jamb, inner = 0.15 * ppm, mean(g0, g1)
        contrast = max(mean(g0 - jamb, g0), mean(g1, g1 + jamb)) - inner
        if contrast < 0.3 or inner > LOW_COVER:
            continue
        centre = (start + (g0 + g1) / 2 - origin[0]) / ppm - low
        probe = {"wall": index, "kind": "door", "width": (g1 - g0) / ppm}
        probe["offset"] = length - centre if x > ex else centre
        quarter = orient.outward(floor, probe)
        if quarter is None:
            continue
        s_out = orient.NORMALS[quarter][0 if vertical else 1]
        tri = bool(len(uv)) and bool(
            np.any(
                (uv[:, 0] >= start + g0 - 0.25 * ppm)
                & (uv[:, 0] <= start + g1 + 0.25 * ppm)
                & (np.abs(uv[:, 1] - axis) >= 0.5 * half)
                & (np.abs(uv[:, 1] - axis) <= half + ppm)
            )
        )
        tint = _tint(colour, start, axis, half, g0, g1, s_out, ppm)
        cue = _cues(field, start, axis, half, g0, g1, ppm)
        arc, leaf, alo, ahi = cue["arc"]
        options = []
        if (
            arc >= ARC
            or (arc >= ARC_WITH_LEAF[0] and leaf >= ARC_WITH_LEAF[1])
            or (arc >= 0.2 and (tri or tint))
        ):
            options.append((arc + 0.4 * leaf, alo, ahi))
        dbl, dlo, dhi = cue["double"]
        if dbl >= DOUBLE or (dbl >= 0.2 and (tri or tint)):
            options.append((dbl + 0.3, dlo, dhi))
        acute, clo, chi = cue["acute"]
        if acute >= ANGLED_LEAF and (tri or tint):
            options.append((0.5 * acute, clo, chi))
        if tri and g1 - g0 <= 1.65 * ppm:
            options.append((0.6, g0, g1))
        # Glazed sidelights flank the main leaf at a coloured stoop. The
        # midpoint is that of the jambs, not one of the glazing edges.
        if tint and 0.72 * ppm <= g1 - g0 <= 2.25 * ppm and (acute >= 0.58 or dbl >= 0.35):
            width = min(g1 - g0, (g1 - g0) if dbl >= 0.35 else 1.05 * ppm)
            mid = (g0 + g1) / 2
            options.append((1.8, mid - width / 2, mid + width / 2))
        # A recessed three-bay glazed entrance can have a faint swing
        # between two similarly sized panes separated by substantial piers.
        if len(gaps) == 3 and i == 1 and 0.72 * ppm <= g1 - g0 <= 1.35 * ppm:
            l0, l1 = gaps[i - 1]
            r0, r1 = gaps[i + 1]
            if (
                min(g0 - l1, r0 - g1) > 0.1 * ppm
                and max(g0 - l1, r0 - g1) < 0.5 * ppm
                and 0.55 * ppm < min(l1 - l0, r1 - r0)
                and max(l1 - l0, r1 - r0) < 1.3 * ppm
                and abs((l1 - l0) - (r1 - r0)) < 0.2 * ppm
                and arc >= 0.2
                and acute >= 0.5
            ):
                options.append((2.4, g0, g1))
        if not options:
            continue
        score, lo, hi = max(options)
        lo, hi = max(0.0, lo), min(float(n), hi)
        centre = (start + (lo + hi) / 2 - origin[0]) / ppm - low
        door = {
            "wall": index,
            "kind": "door",
            "offset": round(float(length - centre if x > ex else centre), 6),
            "width": round(float((hi - lo) / ppm), 6),
            "sill": 0.0,
            "height": round(min(2.18, floor.get("height", 2.8)), 6),
        }
        if door["width"] < 0.5 or orient.outward(floor, door) is None:
            continue
        score += 0.8 * tri + 0.4 * tint + 0.2 * contrast
        # A door in a facade recess has stronger entry evidence than a
        # secondary opening on the outermost edge.
        x0, y0, w, h = floor["source_box"]
        edge = (y0 + h, x0 + w, y0, x0)[quarter]
        if abs(axis - edge) > 0.4 * ppm:
            score += 1.2
        found.append((score, vertical, axis, start + lo, start + hi, door))
    return found


def detect(ink, floor, *, rgb=None):
    """Return v1 door dicts for strongly evidenced exterior entrances, strongest first."""
    ppm = float(floor.get("px_per_m") or 0)
    if ppm <= 0 or not floor.get("walls") or "source_box" not in floor:
        return []
    ink = np.ascontiguousarray(np.asarray(ink), dtype=np.uint8)
    if ink.ndim != 2:
        return []
    colour = None
    if rgb is not None:
        rgb = np.asarray(rgb)
        if rgb.ndim == 3 and rgb.shape[2] >= 3:
            rgb = np.ascontiguousarray(rgb[..., :3])
            if rgb.shape[:2] != ink.shape:
                rgb = cv2.resize(rgb, (ink.shape[1], ink.shape[0]), interpolation=cv2.INTER_AREA)
            colour = rgb.astype(np.float32)
    field, tris = _thin(ink, ppm), _triangles(ink, ppm)
    frames = {
        False: (ink, field, colour, False),
        True: (ink.T, field.T, None if colour is None else colour.transpose(1, 0, 2), True),
    }
    rails = set(floor.get("parapets", []))
    found = []
    for index, (x, y, ex, ey, _) in enumerate(floor["walls"]):
        if index in rails or not _exterior(floor, index):
            continue
        found += _wall(floor, index, frames[abs(ey - y) > abs(ex - x)], ppm, tris)
    found.sort(key=lambda item: -item[0])
    kept = []
    for item in found:
        _, vertical, axis, lo, hi, _ = item
        if any(
            k[1] == vertical and abs(k[2] - axis) <= 0.3 * ppm and min(k[4], hi) > max(k[3], lo)
            for k in kept
        ):
            continue
        kept.append(item)
    return [item[5] for item in kept]
