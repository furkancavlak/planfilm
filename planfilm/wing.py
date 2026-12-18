"""Close an open wing only where its missing outer side is actually drawn.

Solid tracing drops short wall stubs: a facade wall interrupted by a wide
window leaves two stubs that are each too short to count as connected
linework. The two side walls of that wing then dangle outside every room and
the whole storey is marked approximate.

This module proposes the missing side between two parallel side walls ("legs")
that share a perpendicular root wall and stop at the same coordinate. A
proposal requires raster evidence at the drawing's own scale:

* a wall closure needs solid wall ink at both inner corners, and every other
  part of the side must carry thin glazing strokes or be a door-sized gap;
* an open deck (one leg is a hairline railing edge) needs a continuous thin
  edge stroke and almost no solid wall ink. It becomes a separate terrace
  zone bounded by a room-only divider, never a wall.

Nothing is proposed without that evidence, so unsupported shapes keep their
review flag. All measurements are relative to pixels per metre, so the same
drawing behaves alike at full and reduced resolution.
"""

from dataclasses import dataclass

import cv2
import numpy as np

from .structure import Line


@dataclass
class Closure:
    line: Line
    wall: bool
    legs: tuple
    root: Line
    zone: tuple  # x0, y0, x1, y1 in working pixels


def uncovered(line, pieces, ppm):
    """Length of ``line`` outside every room piece (same rule as the outline check)."""
    pad = max(line.thickness, 0.20 * ppm)
    spans = []
    for _, left, right, top, bottom in pieces:
        if line.vertical:
            left, right, top, bottom = top, bottom, left, right
        if top - pad <= line.axis <= bottom + pad:
            spans.append((left - pad, right + pad))
    covered, cursor = 0, line.start
    for a, b in sorted(spans):
        start, end = max(cursor, a), min(b, line.end)
        if end > start:
            covered += end - start
            cursor = end
    return line.length - covered


def _inside(pieces, vertical, axis, pos, pad):
    x, y = (axis, pos) if vertical else (pos, axis)
    return any(
        left - pad <= x <= right + pad and top - pad <= y <= bottom + pad
        for _, left, right, top, bottom in pieces
    )


def _runs(mask):
    """Return (value, start, end) for each run of a boolean vector."""
    if not len(mask):
        return []
    edges = np.flatnonzero(np.diff(mask.astype(np.int8))) + 1
    bounds = [0, *edges.tolist(), len(mask)]
    return [(bool(mask[a]), a, b) for a, b in zip(bounds, bounds[1:])]


def _ridges(band, lo, hi, gap, rise):
    """Columns with a thin stroke darker than the paper on both sides, rows lo..hi."""
    rows = band.shape[0]
    found = np.zeros(band.shape[1], bool)
    for r in range(max(gap, lo), min(rows - gap, hi + 1)):
        above = band[r - gap : r].min(axis=0)
        below = band[r + 1 : r + gap + 1].min(axis=0)
        found |= band[r] - np.maximum(above, below) >= rise
    return found


def _evidence(field, u, v, end, outward, ppm):
    """Classify the missing side between legs ``u`` and ``v`` ending at ``end``.

    ``field`` is oriented so legs run along rows. ``outward`` is +1 when the
    open side lies at the legs' ends and -1 at their starts. Returns
    ``("wall" | "deck", axis, thickness)`` or ``None``.
    """
    rows, cols = field.shape
    reach, beyond = round(0.5 * ppm), max(2, round(0.2 * ppm))
    lo, hi = (end - reach, end + beyond) if outward > 0 else (end - beyond, end + reach)
    lo, hi = max(0, lo), min(rows, hi + 1)
    a = u.axis + (u.thickness + 1) // 2 + 1
    b = v.axis - (v.thickness + 1) // 2
    if b - a < ppm or hi - lo < 4:
        return None
    band = field[lo:hi, a:b].astype(np.float32)
    span = b - a
    heavy = sorted(t for t in (u.thickness, v.thickness) if t >= max(3, 0.1 * ppm))
    thick = heavy[0] if heavy else max(2, round(0.15 * ppm))
    thick = int(max(2, min(thick, round(0.4 * ppm))))
    k = max(1, round(0.6 * thick)) | 1
    smooth = cv2.blur(band, (1, k))
    base = np.percentile(band, 10, axis=0)
    stub = max(2, round(0.2 * ppm))
    lead = max(1, round(0.1 * ppm))
    gap = max(2, thick // 2 + 2)
    rise = 25.0

    # Locate the side by the darker of its two corners (a stub must exist on
    # both); a deck edge has no stubs and is located by its thin stroke.
    corners = np.minimum(smooth[:, :stub].mean(axis=1), smooth[:, -stub:].mean(axis=1))
    row = int(corners.argmax())
    plateau = corners >= corners[row] - 2
    top = bottom = row
    while top > 0 and plateau[top - 1]:
        top -= 1
    while bottom + 1 < len(plateau) and plateau[bottom + 1]:
        bottom += 1
    row = (top + bottom) // 2
    solid = (smooth[row] >= 100) & (smooth[row] - base >= 50)
    window = max(1, thick // 2 + 2)
    ridge = _ridges(band, row - window, row + window, gap, rise) & ~solid
    runs = _runs(solid)
    left = next((r for r in runs if r[0]), None)
    right = next((r for r in reversed(runs) if r[0]), None)
    if (
        left
        and left[1] <= lead
        and left[2] - left[1] >= stub
        and right[2] >= span - lead
        and right[2] - right[1] >= stub
        and solid.sum() >= 0.2 * span
    ):
        # Every break between wall ink is glazing, or a doorway no wider than
        # a door leaf. Pixel-sized breaks are resampling noise.
        empty = ~solid & ~ridge
        blank = 0
        for value, start, stop in _runs(empty):
            size = stop - start
            if not value or size <= max(2, 0.04 * ppm):
                continue
            if size > 1.15 * ppm:
                return None
            blank += size
        if blank > 0.35 * span:
            return None
        return "wall", lo + row, thick

    # Deck edge: one thin continuous stroke, no wall ink along the side.
    if solid.mean() > 0.1:
        return None
    best = None
    for r in range(gap, band.shape[0] - gap):
        above = band[r - gap : r].min(axis=0)
        below = band[r + 1 : r + gap + 1].min(axis=0)
        cover = np.mean(band[r] - np.maximum(above, below) >= rise)
        if best is None or cover > best[0]:
            best = cover, r
    if best and best[0] >= 0.9:
        return "deck", lo + best[1], 1
    return None


def _root(lines, vertical, u, v, end, outward, ppm):
    """A perpendicular wall joining both legs at least a metre from the open side."""
    tol = 0.3 * ppm
    for p in lines:
        if p.vertical == vertical or p.start > u.axis + tol or p.end < v.axis - tol:
            continue
        if outward * (end - p.axis) < ppm:
            continue
        if all(leg.start - tol <= p.axis <= leg.end + tol for leg in (u, v)):
            return p
    return None


def candidates(ink, lines, pieces, ppm):
    """Propose closures for open U-shaped wings. Geometry is never changed here."""
    found = []
    if ppm < 10 or not pieces:
        return found
    heavy = max(3, 0.1 * ppm)
    for vertical in (True, False):
        field = ink if vertical else ink.T
        for outward in (1, -1):
            legs = []
            for s in lines:
                if s.vertical != vertical or s.length < ppm:
                    continue
                if uncovered(s, pieces, ppm) < 0.8 * ppm:
                    continue
                tip = s.end if outward > 0 else s.start
                probe = tip - outward * round(0.3 * ppm)
                if _inside(pieces, vertical, s.axis, probe, 0):
                    continue
                legs.append((s, tip))
            legs.sort(key=lambda item: item[0].axis)
            for (u, eu), (v, ev) in zip(legs, legs[1:]):
                if abs(eu - ev) > 0.3 * ppm or not 1.2 * ppm <= v.axis - u.axis <= 8 * ppm:
                    continue
                end = max(eu, ev) if outward > 0 else min(eu, ev)
                # A partition reaching the open side makes it two rooms; leave it.
                if any(
                    s.vertical == vertical
                    and u.axis < s.axis < v.axis
                    and min(abs(s.end - end), abs(s.start - end)) < 0.5 * ppm
                    for s in lines
                ):
                    continue
                # Already closed (even partly) by traced linework.
                if any(
                    s.vertical != vertical
                    and abs(s.axis - end) <= 0.5 * ppm
                    and min(s.end, v.axis) - max(s.start, u.axis) > 0.3 * (v.axis - u.axis)
                    for s in lines
                ):
                    continue
                root = _root(lines, vertical, u, v, end, outward, ppm)
                if root is None:
                    continue
                result = _evidence(field, u, v, end, outward, ppm)
                if result is None:
                    continue
                kind, axis, thick = result
                hairline = min(u.thickness, v.thickness) < heavy
                if kind == "wall" and hairline:
                    continue
                if kind == "deck" and not hairline:
                    continue
                line = Line(not vertical, int(axis), u.axis, v.axis, int(thick))
                near, far = sorted((root.axis, int(axis)))
                zone = (u.axis, near, v.axis, far) if vertical else (near, u.axis, far, v.axis)
                found.append(Closure(line, kind == "wall", (u, v), root, zone))
    return found


def _area(pieces):
    return sum((b - a) * (d - c) for _, a, b, c, d in pieces)


def accepts(closure, before, after, ppm):
    """The closure must enclose its own wing and nothing beyond it."""
    u, v = closure.legs
    x0, y0, x1, y1 = closure.zone
    wing = (x1 - x0) * (y1 - y0)
    grown = _area(after) - _area(before)
    if not 0.6 * wing <= grown <= 1.25 * wing:
        return False
    if any(uncovered(leg, after, ppm) > 0.35 * ppm for leg in (u, v)):
        return False
    return uncovered(closure.line, after, ppm) <= 0.1 * closure.line.length


# --- Sanitary fixture cue -------------------------------------------------


def _bowls(crop, ppm):
    """Elliptic outlines of toilet-bowl size with a light interior."""
    binary = (crop > 90).astype(np.uint8)
    contours, hierarchy = cv2.findContours(binary, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_NONE)
    if hierarchy is None:
        return []
    bowls = []
    for contour, (_, _, _, parent) in zip(contours, hierarchy[0]):
        # Holes (inner outlines) only: the bowl is drawn as a closed stroke.
        if parent < 0 or len(contour) < 12:
            continue
        (cx, cy), (w, h), _ = cv2.fitEllipse(contour)
        major, minor = max(w, h) / ppm, min(w, h) / ppm
        if not (0.28 <= major <= 0.62 and 0.18 <= minor <= 0.45 and 1.15 <= major / minor <= 2.1):
            continue
        # Rounded rectangles (sinks, trays) fill more than their ellipse.
        ellipse = np.pi * w * h / 4
        if ellipse <= 0 or not 0.85 <= cv2.contourArea(contour) / ellipse <= 1.08:
            continue
        m = cv2.moments(contour)
        theta = 0.5 * np.arctan2(2 * m["mu11"], m["mu20"] - m["mu02"])
        bowls.append((cx, cy, major * ppm, abs(np.cos(theta)), abs(np.sin(theta))))
    return bowls


def toilet_rooms(gray, floor):
    """Indices of small unnamed rooms holding a drawn toilet bowl against a wall.

    ``floor`` uses working pixels (``px_per_m`` and ``source_box``). Only
    rooms still named ``Oda N`` with kind ``other`` and at most 9 m² qualify;
    the bowl must point away from a wall it nearly touches.
    """
    ppm = floor.get("px_per_m") or 0
    if ppm < 25:
        return []
    ink = 255 - np.asarray(gray)
    x, y = floor["source_box"][:2]
    found = []
    for index, room in enumerate(floor["rooms"]):
        a, b, w, h = room["rect"]
        name = room.get("name", "")
        if room.get("kind") != "other" or not name.startswith("Oda ") or not 1.5 <= w * h <= 9:
            continue
        if min(w, h) < 0.8:
            continue
        inset = round(0.08 * ppm)
        left, top = round(x + a * ppm) + inset, round(y + b * ppm) + inset
        right, bottom = round(x + (a + w) * ppm) - inset, round(y + (b + h) * ppm) - inset
        crop = ink[max(0, top) : max(0, bottom), max(0, left) : max(0, right)]
        if min(crop.shape) < 0.6 * ppm:
            continue
        for cx, cy, major, cos, sin in _bowls(crop, ppm):
            reach = 0.75 * ppm
            walls = [
                (cx, cos >= 0.9),  # left wall, axis horizontal
                (crop.shape[1] - cx, cos >= 0.9),  # right wall
                (cy, sin >= 0.9),  # top wall, axis vertical
                (crop.shape[0] - cy, sin >= 0.9),  # bottom wall
            ]
            if any(distance - major / 2 < reach and facing for distance, facing in walls):
                found.append(index)
                break
    return found
