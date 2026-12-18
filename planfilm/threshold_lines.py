"""Cut traced threshold hairlines out of floor-level doorways.

Plans often draw a thin sill or threshold stroke just inside a door or a
passage. The tracer can read that stroke as a hairline wall running parallel
to the opening, which then closes the doorway for walks and route checks.

``clean_thresholds`` removes only the part of such a hairline that lies across
a floor-level opening, and only when both the geometry and the drawing agree:

* the opening is a door or passage with a floor-level sill,
* the line is parallel to the host wall, far thinner than it, carries no
  openings itself and sits closer to the doorway than any walkable clearance,
* the image shows a thin stroke where the line was traced, an empty doorway
  in the host wall and no other solid ink between the two.

Portions of the line outside the doorway are kept. Wall indices referenced by
openings are preserved; a shortened line keeps its index, extra fragments are
appended and a fully covered line is removed with openings remapped.
"""

from __future__ import annotations

import math
import numbers

import numpy as np

WALKABLE = frozenset({"door", "passage"})
INK_LEVEL = 192  # gray values below this count as drawn ink
MAX_SILL_M = 0.05  # openings above this are windows, not walkable
MAX_HAIRLINE_M = 0.04  # thicker traced lines are treated as real walls
RELATIVE_THICKNESS = 0.3  # hairline must be this much thinner than the host
MIN_CLEARANCE_M = 0.02  # line must stand clear of the host wall face
MAX_CLEARANCE_M = 0.4  # narrower than any usable walk clearance
MIN_COVER = 0.6  # share of the opening width the line has to cross
MIN_PIECE_M = 0.1  # shorter remainders carry no structure
AXIS_TOLERANCE_M = 0.02  # allowed cross-axis drift of a near-parallel line
STROKE_PRESENCE = 0.7  # share of samples that must show the stroke
MAX_DOORWAY_INK = 0.35  # host band across a real opening is mostly empty
MAX_BETWEEN_INK = 0.25  # no fill or hatching between line and doorway


def _axis(wall):
    """Return (orientation, low, high, cross) for an axis-aligned wall."""
    try:
        x1, y1, x2, y2 = (float(v) for v in wall[:4])
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
        return None
    dx, dy = abs(x2 - x1), abs(y2 - y1)
    if dx > AXIS_TOLERANCE_M and dy <= AXIS_TOLERANCE_M:
        return "h", min(x1, x2), max(x1, x2), (y1 + y2) / 2
    if dy > AXIS_TOLERANCE_M and dx <= AXIS_TOLERANCE_M:
        return "v", min(y1, y2), max(y1, y2), (x1 + x2) / 2
    return None


def _thickness(wall):
    try:
        value = float(wall[4])
    except (TypeError, ValueError, IndexError):
        return None
    return value if math.isfinite(value) and value > 0 else None


def _span(wall, opening):
    """Return the opening's extent along its host wall's axis."""
    x1, y1, x2, y2 = (float(v) for v in wall[:4])
    length = math.hypot(x2 - x1, y2 - y1)
    try:
        centre, width = float(opening["offset"]), float(opening["width"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (math.isfinite(centre) and math.isfinite(width)) or width <= 0 or length <= 0:
        return None
    if centre < -width / 2 or centre > length + width / 2:
        return None
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    if abs(ux) >= abs(uy):
        a, b = x1 + ux * (centre - width / 2), x1 + ux * (centre + width / 2)
    else:
        a, b = y1 + uy * (centre - width / 2), y1 + uy * (centre + width / 2)
    return min(a, b), max(a, b)


def _walkable(opening):
    if not isinstance(opening, dict) or opening.get("kind") not in WALKABLE:
        return False
    try:
        sill = float(opening.get("sill", 0) or 0)
    except (TypeError, ValueError):
        return False
    return math.isfinite(sill) and sill <= MAX_SILL_M


class _Image:
    """Ink mask sampled in plan metres."""

    def __init__(self, gray, ppm, origin):
        self.ink = np.asarray(gray) < INK_LEVEL
        self.ppm = ppm
        self.origin = origin

    def band(self, orient, lo, hi, c0, c1):
        """Return an ink band with axis 0 across and axis 1 along the line."""
        ox, oy = self.origin
        along, cross = (ox, oy) if orient == "h" else (oy, ox)
        a0 = int(math.floor(along + lo * self.ppm))
        a1 = int(math.ceil(along + hi * self.ppm))
        k0 = int(math.floor(cross + min(c0, c1) * self.ppm))
        k1 = int(math.ceil(cross + max(c0, c1) * self.ppm))
        rows, cols = self.ink.shape[:2]
        limit_along, limit_cross = (cols, rows) if orient == "h" else (rows, cols)
        if a0 < 0 or k0 < 0 or a1 > limit_along or k1 > limit_cross:
            return None
        if a1 - a0 < 3 or k1 <= k0:
            return None
        if orient == "h":
            return self.ink[k0:k1, a0:a1]
        return self.ink[a0:a1, k0:k1].T


def _evidenced(image, host, host_th, line, line_th, lo, hi):
    """Check the drawing for a thin stroke across an empty doorway."""
    orient, _, _, host_cross = host
    line_cross = line[3]
    ppm = image.ppm
    side = 1.0 if line_cross > host_cross else -1.0
    gap_px = abs(line_cross - host_cross) * ppm
    host_half_px = host_th * ppm / 2
    margin = 0.1 * (hi - lo)
    inner_lo, inner_hi = lo + margin, hi - margin

    # Sample around the traced line without reaching the host wall.
    radius_px = min(
        max(4.0, 0.3 * host_th * ppm, line_th * ppm + 2), max(2.0, (gap_px - host_half_px) / 2)
    )
    radius = radius_px / ppm
    stroke = image.band(orient, inner_lo, inner_hi, line_cross - radius, line_cross + radius)
    if stroke is None:
        return False
    counts = stroke.sum(axis=0)
    present = counts > 0
    if present.mean() < STROKE_PRESENCE:
        return False
    drawn = float(np.median(counts[present]))
    if drawn > max(3.0, RELATIVE_THICKNESS * host_th * ppm, line_th * ppm + 2):
        return False

    doorway = image.band(
        orient, inner_lo, inner_hi, host_cross - host_th / 2, host_cross + host_th / 2
    )
    if doorway is None or doorway.mean() > MAX_DOORWAY_INK:
        return False

    near = host_cross + side * (host_th / 2 + MIN_CLEARANCE_M)
    far = line_cross - side * radius
    if (far - near) * side * ppm >= 2:
        between = image.band(orient, inner_lo, inner_hi, near, far)
        if between is None or between.mean() > MAX_BETWEEN_INK:
            return False
    return True


def _merge(intervals):
    merged = []
    for lo, hi in sorted(intervals):
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged


def _piece(wall, orient, lo, hi):
    """Return the part of ``wall`` between two axis positions, same direction."""
    x1, y1, x2, y2 = (float(v) for v in wall[:4])
    start, end = (x1, x2) if orient == "h" else (y1, y2)
    points = []
    for value in (lo, hi) if start <= end else (hi, lo):
        t = (value - start) / (end - start)
        points += [round(x1 + t * (x2 - x1), 6), round(y1 + t * (y2 - y1), 6)]
    return points + list(wall[4:])


def clean_thresholds(floor: dict, gray) -> int:
    """Cut hairline walls across floor-level doorways. Return the cut count.

    ``floor`` uses metre walls with ``px_per_m`` and ``source_box`` in the
    pixel space of ``gray``. ``floor['walls']`` and ``floor['openings']`` are
    reassigned only when a cut is made.
    """
    walls, openings = floor.get("walls"), floor.get("openings")
    if not isinstance(walls, list) or not isinstance(openings, list) or not openings:
        return 0
    try:
        ppm = float(floor["px_per_m"])
        origin = (float(floor["source_box"][0]), float(floor["source_box"][1]))
    except (KeyError, TypeError, ValueError, IndexError):
        return 0
    if gray is None or not math.isfinite(ppm) or ppm <= 0 or not all(map(math.isfinite, origin)):
        return 0
    if np.ndim(gray) != 2:
        return 0
    image = _Image(gray, ppm, origin)

    hosts = []
    for opening in openings:
        wall = opening.get("wall") if isinstance(opening, dict) else None
        if (
            not isinstance(wall, numbers.Integral)
            or isinstance(wall, bool)
            or not 0 <= wall < len(walls)
        ):
            return 0  # unresolvable reference: leave the plan as traced
        hosts.append(int(wall))

    axes = [_axis(wall) for wall in walls]
    cuts = {}
    for opening, index in zip(openings, hosts):
        host, host_th = axes[index], _thickness(walls[index])
        if not _walkable(opening) or host is None or host_th is None:
            continue
        span = _span(walls[index], opening)
        if span is None:
            continue
        for other, line in enumerate(axes):
            if other in hosts or line is None or line[0] != host[0]:
                continue
            line_th = _thickness(walls[other])
            if (
                line_th is None
                or line_th > MAX_HAIRLINE_M
                or line_th > RELATIVE_THICKNESS * host_th
            ):
                continue
            clearance = abs(line[3] - host[3]) - host_th / 2 - line_th / 2
            if not MIN_CLEARANCE_M < clearance <= MAX_CLEARANCE_M:
                continue
            lo, hi = max(span[0], line[1]), min(span[1], line[2])
            if hi - lo < MIN_COVER * (span[1] - span[0]):
                continue
            if _evidenced(image, host, host_th, line, line_th, lo, hi):
                cuts.setdefault(other, []).append((lo, hi))
    if not cuts:
        return 0

    updated, extra, removed = list(walls), [], set()
    for index, intervals in cuts.items():
        orient, low, high, _ = axes[index]
        keep, cursor = [], low
        for lo, hi in _merge(intervals):
            if lo - cursor >= MIN_PIECE_M:
                keep.append((cursor, lo))
            cursor = max(cursor, hi)
        if high - cursor >= MIN_PIECE_M:
            keep.append((cursor, high))
        pieces = [_piece(walls[index], orient, lo, hi) for lo, hi in keep]
        if pieces:
            updated[index] = pieces[0]
            extra.extend(pieces[1:])
        else:
            removed.add(index)
    floor["walls"] = [wall for index, wall in enumerate(updated) if index not in removed] + extra
    if removed:
        floor["openings"] = [
            dict(opening, wall=host - sum(1 for index in removed if index < host))
            for opening, host in zip(openings, hosts)
        ]
    else:
        floor["openings"] = list(openings)
    return len(cuts)
