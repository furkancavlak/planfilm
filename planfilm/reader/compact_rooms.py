"""Evidence-based split of merged compact rooms on unlabeled monochrome plans.

Small sale drawings often print room numbers instead of names, so OCR leaves every
traced area unnamed. If the bathroom door gap stays open, the bathroom, hall and
living space trace as one region. An open kitchenette has no walls at all.
``refine`` only uses marks that are drawn:

* bathroom: a rectangle closed by traced partitions on three sides, with one
  door-sized gap on the fourth side. It must hold sanitary glyphs (a tub, a WC
  bowl or a basin outline). Without a drawn door swing it needs a stronger set
  of glyphs. Hob circles inside it block the bathroom result.
* open kitchen: a counter front line parallel to a wall, with at least three
  similar burner circles between the line and the wall. The zone covers that
  counter run, bounded by crossing partitions, plus one working aisle.

The function only applies when every traced room is still unnamed. It only splits
the dominant unnamed region. Other rooms stay whole and unchanged, and no walls,
openings or furniture are added. If the evidence is missing or ambiguous, the
input comes back unchanged.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from math import hypot

import cv2
import numpy as np

_UNNAMED = re.compile(r"Oda \d+")
SOLID_M = 0.08  # thinner traced lines are glyphs, sills or hatching, not partitions
MIN_PPM = 40.0  # below this, fixture outlines are only a few pixels wide
MAX_FLOOR_M2 = 130.0  # studios and small flats, including a 65% larger variant
DOMINANT = 0.6  # the merged region must hold most of the floor
BATH_M2 = (1.8, 14.0)
BATH_SHARE = 0.3
DOOR_M = (0.55, 1.25)
GAP_M = 0.12  # shorter breaks are tracing noise, not doorways
MIN_PIECE = 0.03
AISLE_M = 1.0  # working aisle kept in front of a counter run
BATH = ("Banyo", "bath")
KITCHEN = ("Mutfak", "kitchen")

_ANGLES = np.radians(np.linspace(15, 75, 25))
_COS, _SIN = np.cos(_ANGLES), np.sin(_ANGLES)


@dataclass(frozen=True)
class _Blob:
    """An enclosed blank region in metres (centre, size) with its bounding-box fill."""

    x: float
    y: float
    w: float
    h: float
    fill: float

    @property
    def kind(self):
        short, long = sorted((self.w, self.h))
        aspect = long / max(short, 1e-6)
        if 0.45 <= short <= 0.95 and 1.1 <= long <= 1.95 and aspect >= 1.5 and self.fill >= 0.8:
            return "tub"
        if 0.07 <= short and long <= 0.3 and aspect <= 1.3 and 0.62 <= self.fill <= 0.9:
            return "burner"
        if 0.25 <= short <= 0.5 and 0.35 <= long <= 0.75 and 1.15 <= aspect <= 2.0:
            if 0.68 <= self.fill < 0.86:
                return "wc"
        if 0.25 <= short <= 0.65 and 0.3 <= long <= 0.95 and 0.72 <= self.fill <= 0.97:
            return "basin"
        return None


class _View:
    """Ink masks of the working-scale drawing with metre/pixel conversion."""

    def __init__(self, gray, ppm, x0, y0):
        image = np.asarray(gray)
        if image.dtype != np.uint8:
            image = np.clip(image, 0, 255).astype(np.uint8)
        if np.median(image) < 128:
            image = 255 - image
        paper = float(np.percentile(image, 90))
        self.ink = image < max(60.0, paper - 22.0)
        self.ppm, self.x0, self.y0 = float(ppm), float(x0), float(y0)
        tol = max(2, round(0.025 * self.ppm))
        pen = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * tol + 1, 2 * tol + 1))
        self.near = cv2.dilate(self.ink.astype(np.uint8), pen) > 0

    def plane(self, axis):
        """Ink indexed [across, along] for walls along x (axis 0) or y (axis 1)."""
        if axis == 0:
            return self.ink, self.x0, self.y0
        return self.ink.T, self.y0, self.x0

    def ring(self, hinge, u, n, radius):
        """Share of a quarter-arc (15-75 degrees from the wall) lying on ink."""
        xs = hinge[0] + radius * (_COS * u[0] + _SIN * n[0])
        ys = hinge[1] + radius * (_COS * u[1] + _SIN * n[1])
        px = np.rint(self.x0 + xs * self.ppm).astype(int)
        py = np.rint(self.y0 + ys * self.ppm).astype(int)
        height, width = self.near.shape
        if px.min() < 0 or py.min() < 0 or px.max() >= width or py.max() >= height:
            return None
        return float(self.near[py, px].mean())

    def blobs(self, box):
        """Enclosed blank regions inside a pixel box ``(x, y, w, h)``."""
        x, y, w, h = box
        height, width = self.ink.shape
        left, top = max(0, int(x) - 2), max(0, int(y) - 2)
        right, bottom = min(width, round(x + w) + 2), min(height, round(y + h) + 2)
        if right - left < 8 or bottom - top < 8:
            return []
        ink = self.ink[top:bottom, left:right].astype(np.uint8)
        # Bridge one-pixel antialiasing breaks in light fixture outlines.
        ink = cv2.dilate(ink, np.ones((2, 2), np.uint8))
        count, _, stats, _ = cv2.connectedComponentsWithStats(
            (ink == 0).astype(np.uint8), connectivity=4
        )
        rows, cols = ink.shape
        found = []
        for i in range(1, count):
            u, v, du, dv, area = (int(s) for s in stats[i])
            if u == 0 or v == 0 or u + du >= cols or v + dv >= rows or min(du, dv) < 5:
                continue
            if max(du, dv) > 2.2 * self.ppm:
                continue
            found.append(
                _Blob(
                    x=(left + u + du / 2 - self.x0) / self.ppm,
                    y=(top + v + dv / 2 - self.y0) / self.ppm,
                    w=du / self.ppm,
                    h=dv / self.ppm,
                    fill=area / float(du * dv),
                )
            )
        return found


def refine(gray, floor, rooms):
    """Return ``rooms`` with a bathroom and an open kitchen split off when drawn.

    ``gray`` is the working-scale drawing (dark ink on light paper). ``floor`` uses
    the same pixel scale: ``px_per_m`` and a pixel ``source_box``, with walls,
    openings and room rects in metres. The input list is never modified. On any
    failure or doubt, the original list is returned.
    """
    try:
        return _refine(gray, floor, rooms)
    except Exception:  # an optional refinement must never break tracing
        return rooms


def _refine(gray, floor, rooms):
    if not rooms or floor.get("approximate") or floor.get("oblique") or floor.get("parapets"):
        return rooms
    if any(
        room.get("kind") != "other" or not _UNNAMED.fullmatch(str(room.get("name", "")))
        for room in rooms
    ):
        return rooms
    ppm, box = float(floor.get("px_per_m") or 0), floor.get("source_box")
    if ppm < MIN_PPM or not box or len(box) != 4 or gray is None or np.ndim(gray) != 2:
        return rooms
    sizes = defaultdict(float)
    for room in rooms:
        sizes[room["name"]] += _area(room["rect"])
    total = sum(sizes.values())
    main = max(sizes, key=sizes.get)
    if not 0 < total <= MAX_FLOOR_M2 or sizes[main] < DOMINANT * total:
        return rooms
    vertical, horizontal = _solid(floor.get("walls", []))
    if not vertical or not horizontal:
        return rooms
    view = _View(gray, ppm, box[0], box[1])
    blobs = view.blobs(box)
    doors = _doors(floor)
    result = [dict(room, rect=[float(v) for v in room["rect"]]) for room in rooms]

    bath = _bathroom(view, blobs, vertical, horizontal, result, main, total, doors)
    if bath:
        result = _carve(result, main, bath, *BATH)
    kitchen = _kitchen(view, blobs, vertical, horizontal, result, main, doors)
    if kitchen:
        result = _carve(result, main, kitchen, *KITCHEN)
    if not bath and not kitchen:
        return rooms
    for room in result:
        room["rect"] = [round(float(v), 6) for v in room["rect"]]
    return result


# ---------------------------------------------------------------- geometry


def _area(rect):
    return max(0.0, float(rect[2])) * max(0.0, float(rect[3]))


def _overlap(a, b):
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return w * h if w > 0 and h > 0 else 0.0


def _contains(rect, x, y, margin=0.0):
    return (
        rect[0] - margin <= x <= rect[0] + rect[2] + margin
        and rect[1] - margin <= y <= rect[1] + rect[3] + margin
    )


def _subtract(rect, cut):
    x0, y0, x1, y1 = rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3]
    a, b = max(x0, cut[0]), max(y0, cut[1])
    c, d = min(x1, cut[0] + cut[2]), min(y1, cut[1] + cut[3])
    pieces = [(x0, y0, a, y1), (c, y0, x1, y1), (a, y0, c, b), (a, d, c, y1)]
    return [[u, v, r - u, t - v] for u, v, r, t in pieces if min(r - u, t - v) >= MIN_PIECE]


def _carve(rooms, main, cut, name, kind):
    """Split the ``main`` region's rects by ``cut``. The cut part gets the new role."""
    kept, added = [], []
    for room in rooms:
        if room["name"] != main or _overlap(room["rect"], cut) <= 0:
            kept.append(room)
            continue
        r = room["rect"]
        x0, y0 = max(r[0], cut[0]), max(r[1], cut[1])
        x1, y1 = min(r[0] + r[2], cut[0] + cut[2]), min(r[1] + r[3], cut[1] + cut[3])
        kept.extend(dict(room, rect=piece) for piece in _subtract(r, cut))
        if min(x1 - x0, y1 - y0) >= MIN_PIECE:
            added.append(dict(room, name=name, kind=kind, rect=[x0, y0, x1 - x0, y1 - y0]))
    return kept + added


def _solid(walls):
    """Axis-aligned partitions as ``(level, start, end, thickness)``."""
    vertical, horizontal = [], []
    for wall in walls:
        a, b, c, d, t = (float(v) for v in wall[:5])
        if t < SOLID_M:
            continue
        if abs(a - c) <= 0.02 and abs(b - d) > 0.02:
            vertical.append(((a + c) / 2, min(b, d), max(b, d), t))
        elif abs(b - d) <= 0.02 and abs(a - c) > 0.02:
            horizontal.append(((b + d) / 2, min(a, c), max(a, c), t))
    return vertical, horizontal


def _levels(values):
    out = []
    for value in sorted(values):
        if not out or value - out[-1] > 0.03:
            out.append(value)
    return out


def _side(lines, level, lo, hi):
    near = [(a, b, t) for c, a, b, t in lines if abs(c - level) <= max(0.05, t / 2) and b > lo and a < hi]
    if not near:
        return None
    return max(t for *_, t in near), near


def _gaps(spans, lo, hi):
    covered = sorted((max(lo, a), min(hi, b)) for a, b, _ in spans if min(hi, b) > max(lo, a))
    gaps, cursor = [], lo
    for a, b in covered:
        if a - cursor >= GAP_M:
            gaps.append((cursor, a))
        cursor = max(cursor, b)
    if hi - cursor >= GAP_M:
        gaps.append((cursor, hi))
    return gaps


def _doors(floor):
    """Centres of door and passage openings, in metres."""
    walls, out = floor.get("walls", []), []
    for opening in floor.get("openings", []):
        if opening.get("kind") not in ("door", "passage"):
            continue
        try:
            a, b, c, d = (float(v) for v in walls[opening["wall"]][:4])
            offset = float(opening["offset"])
        except (IndexError, KeyError, TypeError, ValueError):
            continue
        span = hypot(c - a, d - b)
        if span:
            out.append((a + (c - a) * offset / span, b + (d - b) * offset / span))
    return out


def _isolated(rect, rooms, main):
    """The cut lies on the merged region and keeps every other room whole."""
    on_main, inside = 0.0, 0.0
    groups = defaultdict(lambda: [0.0, 0.0])
    for room in rooms:
        common = _overlap(room["rect"], rect)
        if room["name"] == main:
            on_main += common
        else:
            groups[room["name"]][0] += common
            groups[room["name"]][1] += _area(room["rect"])
    for common, whole in groups.values():
        if common <= 0.05:
            continue
        if common < 0.9 * whole:
            return False
        inside += common
    area = _area(rect)
    return on_main >= 0.5 * area and on_main + inside >= 0.8 * area


# ---------------------------------------------------------------- bathroom


def _enclosures(vertical, horizontal, total):
    """Rectangles walled on three sides with a single door-sized gap on the fourth."""
    xs = _levels(v[0] for v in vertical)
    ys = _levels(h[0] for h in horizontal)
    for i, x0 in enumerate(xs):
        for x1 in xs[i + 1 :]:
            for j, y0 in enumerate(ys):
                for y1 in ys[j + 1 :]:
                    w, h = x1 - x0, y1 - y0
                    area = w * h
                    if min(w, h) < 1.1 or not BATH_M2[0] <= area <= BATH_M2[1]:
                        continue
                    if area > BATH_SHARE * total:
                        continue
                    sides = {
                        "top": _side(horizontal, y0, x0, x1),
                        "bottom": _side(horizontal, y1, x0, x1),
                        "left": _side(vertical, x0, y0, y1),
                        "right": _side(vertical, x1, y0, y1),
                    }
                    if any(s is None for s in sides.values()):
                        continue
                    half = {k: s[0] / 2 for k, s in sides.items()}
                    ranges = {
                        "top": (x0 + half["left"], x1 - half["right"]),
                        "bottom": (x0 + half["left"], x1 - half["right"]),
                        "left": (y0 + half["top"], y1 - half["bottom"]),
                        "right": (y0 + half["top"], y1 - half["bottom"]),
                    }
                    gaps = {k: _gaps(sides[k][1], *ranges[k]) for k in sides}
                    open_sides = [k for k, g in gaps.items() if g]
                    if len(open_sides) != 1 or len(gaps[open_sides[0]]) != 1:
                        continue
                    key = open_sides[0]
                    g0, g1 = gaps[key][0]
                    lo, hi = ranges[key]
                    if not DOOR_M[0] <= g1 - g0 <= DOOR_M[1] or (hi - lo) - (g1 - g0) < 0.3:
                        continue
                    level = {"top": y0, "bottom": y1, "left": x0, "right": x1}[key]
                    yield [x0, y0, w, h], key, level, (g0, g1), sides[key][0], half


def _swing(view, key, level, gap, thickness):
    """A drawn quarter-circle door swing across the gap, on either side."""
    g0, g1 = gap
    width = g1 - g0
    horizontal = key in ("top", "bottom")
    for end, sign in ((g0, 1.0), (g1, -1.0)):
        u = (sign, 0.0) if horizontal else (0.0, sign)
        for normal in (-1.0, 1.0):
            n = (0.0, normal) if horizontal else (normal, 0.0)
            for inset in (0.0, 0.03, 0.06, 0.09, 0.12):
                for shift in (-0.5, -0.25, 0.0, 0.25, 0.5):
                    along, across = end + sign * inset, level + shift * thickness
                    hinge = (along, across) if horizontal else (across, along)
                    for radius in np.arange(0.65 * width, 1.08 * width, 0.02):
                        hit = view.ring(hinge, u, n, radius)
                        if hit is None or hit < 0.6:
                            continue
                        inner = [view.ring(hinge, u, n, radius * k) for k in (0.55, 0.75)]
                        if all(v is not None and v <= hit - 0.3 for v in inner):
                            return True
    return False


def _bathroom(view, blobs, vertical, horizontal, rooms, main, total, doors):
    best = None
    for rect, key, level, gap, thickness, half in _enclosures(vertical, horizontal, total):
        area = _area(rect)
        main_area = sum(_area(r["rect"]) for r in rooms if r["name"] == main)
        if main_area - area < 1.5 * area or not _isolated(rect, rooms, main):
            continue
        if any(_contains(rect, x, y, 0.1) for x, y in doors):
            continue
        inner = [
            rect[0] + half["left"],
            rect[1] + half["top"],
            rect[2] - half["left"] - half["right"],
            rect[3] - half["top"] - half["bottom"],
        ]
        held = [
            b
            for b in blobs
            if _contains(inner, b.x - b.w / 2, b.y - b.h / 2)
            and _contains(inner, b.x + b.w / 2, b.y + b.h / 2)
        ]
        found = {b.kind for b in held}
        # A hob means a closed kitchen. A lone round loop may be a printed digit.
        if _hobs([b for b in held if b.kind == "burner"]) or not found & {"tub", "wc"}:
            continue
        score = 1.5 * ("tub" in found) + ("wc" in found) + ("basin" in found)
        if score < 2:
            continue
        if score < 2.5 and not _swing(view, key, level, gap, thickness):
            continue
        rank = (score, -area)
        if best is None or rank > best[0]:
            best = (rank, rect)
    return best[1] if best else None


# ---------------------------------------------------------------- kitchen


def _runs(mask, gap):
    idx = np.flatnonzero(mask)
    if not idx.size:
        return []
    breaks = np.flatnonzero(np.diff(idx) > gap + 1)
    starts = np.r_[idx[0], idx[breaks + 1]]
    ends = np.r_[idx[breaks], idx[-1]] + 1
    return list(zip(starts.tolist(), ends.tolist()))


def _hobs(burners):
    def paired(a, b):
        ra, rb = (a.w + a.h) / 4, (b.w + b.h) / 4
        if max(ra, rb) > 1.3 * min(ra, rb):
            return False
        return 1.8 * max(ra, rb) <= hypot(a.x - b.x, a.y - b.y) <= 0.55

    seen, clusters = set(), []
    for i in range(len(burners)):
        if i in seen:
            continue
        seen.add(i)
        stack, group = [i], []
        while stack:
            k = stack.pop()
            group.append(burners[k])
            for j, other in enumerate(burners):
                if j not in seen and paired(burners[k], other):
                    seen.add(j)
                    stack.append(j)
        xs = [b.x for b in group]
        ys = [b.y for b in group]
        # Two loops can be a printed 8; a hob needs at least three similar burners.
        if len(group) >= 3 and max(xs) - min(xs) <= 0.8 and max(ys) - min(ys) <= 0.8:
            clusters.append(group)
    return sorted(clusters, key=len, reverse=True)


def _inside_any(rects, x, y):
    return any(_contains(r, x, y) for r in rects)


def _span(rects, axis, along, probes, step=0.05):
    """Free run of the merged region along a wall, at every ``probes`` depth."""

    def point(a, c):
        return (a, c) if axis == 0 else (c, a)

    def free(a):
        return all(_inside_any(rects, *point(a, c)) for c in probes)

    if not free(along):
        return None
    lo = hi = along
    for _ in range(4000):
        if not free(lo - step):
            break
        lo -= step
    for _ in range(4000):
        if not free(hi + step):
            break
        hi += step
    # Snap to the exact traced room edge reached by the last step.
    edges = [v for r in rects for v in ((r[0], r[0] + r[2]) if axis == 0 else (r[1], r[1] + r[3]))]
    lo = min((e for e in edges if lo - step - 1e-9 <= e <= lo), default=lo)
    hi = max((e for e in edges if hi <= e <= hi + step + 1e-9), default=hi)
    return lo, hi


def _covered(rects, zone):
    area = _area(zone)
    return area > 0 and sum(_overlap(r, zone) for r in rects) >= 0.9 * area


def _counter(view, cluster, wall, axis, rects, cross):
    """Kitchen zone along ``wall`` when a counter front line covers the hob.

    ``cross`` holds the partitions perpendicular to ``wall``; any that cross the
    counter band end the run, even inside one traced region.
    """
    level, start_w, end_w, thickness = wall
    pick = (lambda b: (b.x, b.y, b.w, b.h)) if axis == 0 else (lambda b: (b.y, b.x, b.h, b.w))
    parts = [pick(b) for b in cluster]
    along = sum(p[0] for p in parts) / len(parts)
    across = sum(p[1] for p in parts) / len(parts)
    offset = across - level
    sign = 1.0 if offset > 0 else -1.0
    if not thickness / 2 + 0.1 <= abs(offset) <= thickness / 2 + 0.75:
        return None
    if not start_w - 0.1 <= along <= end_w + 0.1:
        return None
    # The counter wall must bound the merged region: blank in front, not behind.
    behind = level - sign * (thickness / 2 + 0.1)
    if _inside_any(rects, *((along, behind) if axis == 0 else (behind, along))):
        return None
    probes = [level + sign * (thickness / 2 + d) for d in (0.05, 0.45, 0.85, 0.85 + AISLE_M)]
    extent = _span(rects, axis, along, probes)
    if extent is None:
        return None
    a_lo, a_hi = extent
    band = sorted((level + sign * thickness / 2, level + sign * (thickness / 2 + 0.85)))
    for q, s, e, _ in cross:
        if e <= band[0] or s >= band[1]:
            continue
        if q <= along:
            a_lo = max(a_lo, q)
        else:
            a_hi = min(a_hi, q)
    if a_hi - a_lo < 1.2:
        return None
    far = max(abs(p[1] - level) + p[3] / 2 for p in parts)
    hob_lo = min(p[0] - p[2] / 2 for p in parts)
    hob_hi = max(p[0] + p[2] / 2 for p in parts)
    plane, o_along, o_across = view.plane(axis)
    ppm = view.ppm
    c0 = max(0, round(o_along + a_lo * ppm))
    c1 = min(plane.shape[1], round(o_along + a_hi * ppm))
    if c1 - c0 < 1.2 * ppm:
        return None
    gap = max(1, round(0.05 * ppm))
    off = round(0.07 * ppm) + 1
    best = None
    for depth in np.arange(max(far + 0.02, thickness / 2 + 0.4), thickness / 2 + 0.85, 1 / ppm):
        row = round(o_across + (level + sign * depth) * ppm)
        if row - off < 1 or row + off + 1 >= plane.shape[0]:
            continue
        line = plane[row - 1 : row + 2, c0:c1].any(axis=0)
        for s, e in _runs(line, gap):
            m0, m1 = (c0 + s - o_along) / ppm, (c0 + e - o_along) / ppm
            if m1 - m0 < 1.2 or m0 > hob_lo - 0.1 or m1 < hob_hi + 0.1:
                continue
            thin = max(plane[row + k, c0 + s : c0 + e].mean() for k in (-off, off))
            if thin > 0.35:
                continue
            if best is None or m1 - m0 > best[0] + 1e-6:
                best = (m1 - m0, depth, m0, m1)
    if best is None:
        return None
    _, depth, m0, m1 = best
    start = a_lo if m0 - a_lo <= 0.4 else max(a_lo, m0)
    end = a_hi if a_hi - m1 <= 0.4 else min(a_hi, m1)
    if end - start < 1.2:
        return None
    reach = depth + AISLE_M

    def rect(c0_, c1_):
        lo, hi = min(c0_, c1_), max(c0_, c1_)
        if axis == 0:
            return [start, lo, end - start, hi - lo]
        return [lo, start, hi - lo, end - start]

    # Living space must continue beyond the zone; never zone a whole narrow room.
    if not _covered(rects, rect(level + sign * reach, level + sign * (reach + 1.2))):
        return None
    return rect(level, level + sign * reach)


def _kitchen(view, blobs, vertical, horizontal, rooms, main, doors):
    rects = [r["rect"] for r in rooms if r["name"] == main]
    burners = [b for b in blobs if b.kind == "burner" and _inside_any(rects, b.x, b.y)]
    main_area = sum(_area(r) for r in rects)
    for cluster in _hobs(burners):
        zones = [
            _counter(view, cluster, wall, axis, rects, cross)
            for axis, walls, cross in ((0, horizontal, vertical), (1, vertical, horizontal))
            for wall in walls
        ]
        zones = list({tuple(round(v, 3) for v in z): z for z in zones if z}.values())
        if len(zones) != 1:
            continue  # no counter wall, or an ambiguous corner
        zone = zones[0]
        area = _area(zone)
        if sum(_overlap(r, zone) for r in rects) < 0.98 * area:
            continue
        if any(_overlap(r["rect"], zone) > 0.05 for r in rooms if r["name"] != main):
            continue
        if main_area - area < max(1.5 * area, 8.0):
            continue
        if any(_contains(zone, x, y, 0.2) for x, y in doors):
            continue
        return zone
    return None
