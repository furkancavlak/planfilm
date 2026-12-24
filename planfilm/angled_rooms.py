"""Usable room zones around printed labels on floors tiled with stepped fragments.

Oblique facades are approximated by many thin axis-aligned fragments. A printed
room title then lands in a fragment far too small for furniture, even though the
drawn room is large. ``refit`` looks for an axis-aligned rectangle that

* contains (or touches) a confident printed label of a furnishable room,
* lies entirely inside fragments that are still unread or already carry that
  label, and never touches other labeled rooms (entries, garage, baths ...),
* holds no wall ink from the source image or traced walls, and keeps clear of
  exterior entrances,

and retiles only the fragments it overlaps. The union of all fragments is kept
exactly; remaining pieces keep their own names. Ordinary orthogonal plans are
returned unchanged: the floor must show stepped tiling and slanted wall ink.
"""

import math
import re
from collections import Counter

import cv2
import numpy as np

from planfilm.shared import orient

# (minimum, preferred) usable short x long sides in metres. They follow the
# compact and standard furniture groups in autolayout plus their wall inset.
NEEDS = {
    "bedroom": ((1.65, 2.76), (2.9, 3.9)),
    "kitchen": ((1.65, 2.22), (2.3, 3.2)),
    "living": ((2.02, 2.4), (3.0, 4.0)),
    "dining": ((2.0, 2.44), (2.6, 3.0)),
    "study": ((1.53, 1.93), (2.65, 2.93)),
    "play": ((2.46, 2.75), (2.46, 2.75)),
}
# A zone grows at most this far beyond the preferred size; neighbours keep the rest.
_SLACK = 1.2
_SCORE = 102  # exact or near-exact, confident title
_OTHER_SCORE = 90  # any other title strong enough to keep out of a new zone
_LIMIT = 300
_INK = 120
_EPS = 0.002  # no new piece thinner than this (validation needs >= 0.001)
_UNREAD = re.compile(r"Oda \d+")


def _unread(room):
    return room["kind"] == "other" and bool(_UNREAD.fullmatch(room["name"]))


def stepped(rooms):
    """At least two unread rooms were split into four or more fragments."""
    counts = Counter(room["name"] for room in rooms if _unread(room))
    return sum(1 for n in counts.values() if n >= 4) >= 2


def _line(length, angle):
    size = max(3, int(length) | 1)
    c = size // 2
    dx = round(c * math.cos(math.radians(angle)))
    dy = round(c * math.sin(math.radians(angle)))
    kernel = np.zeros((size, size), np.uint8)
    cv2.line(kernel, (c - dx, c - dy), (c + dx, c + dy), 1, 1)
    return kernel


def wall_mask(image, ppm):
    """Return ``(walls, slanted)`` uint8 masks of long thick strokes in a light image.

    Text, fixtures and thin drawing lines are dropped: a wall must keep a solid
    stroke along a straight run of about half a metre. Collinear gaps up to
    about a metre (doors, thin window glazing) are bridged.
    """
    ink = np.where(image < _INK, 255, 0).astype(np.uint8)
    k = int(np.clip(round(0.07 * ppm), 2, 6))
    thick = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    run = max(9, round(0.55 * ppm))
    bridge = max(run, round(1.1 * ppm))
    walls = np.zeros_like(thick)
    straight = np.zeros_like(thick)
    slanted = np.zeros_like(thick)
    for angle in range(0, 180, 15):
        part = cv2.morphologyEx(thick, cv2.MORPH_OPEN, _line(run, angle))
        part = cv2.morphologyEx(part, cv2.MORPH_CLOSE, _line(bridge, angle))
        walls |= part
        if angle in (0, 90):
            straight |= part
        elif angle % 90 >= 30 and angle % 90 <= 60:
            slanted |= part
    slanted &= cv2.bitwise_not(cv2.dilate(straight, np.ones((2 * k + 1, 2 * k + 1), np.uint8)))
    return walls, slanted


def angled(walls, slanted, ppm):
    """Slanted wall ink is a real share of all wall ink, at least ~1.5 m of it."""
    s = int(np.count_nonzero(slanted))
    return s >= 3 * ppm and s >= 0.08 * max(1, int(np.count_nonzero(walls)))


def _raster(shape, rects, origin, ppm):
    mask = np.zeros(shape, bool)
    ox, oy = origin
    height, width = shape
    for a, b, w, h in rects:
        c0 = int(np.clip(math.ceil(ox + a * ppm - 0.5), 0, width))
        c1 = int(np.clip(math.ceil(ox + (a + w) * ppm - 0.5), 0, width))
        r0 = int(np.clip(math.ceil(oy + b * ppm - 0.5), 0, height))
        r1 = int(np.clip(math.ceil(oy + (b + h) * ppm - 0.5), 0, height))
        mask[r0:r1, c0:c1] = True
    return mask


def _rank(w, h, kind):
    (ms, ml), (ps, pl) = NEEDS[kind]
    short, long = min(w, h), max(w, h)
    if short >= ps and long >= pl:
        return 2
    return 1 if short >= ms and long >= ml else 0


def largest_rect(free, seed, ppm, kind):
    """Best free pixel rectangle ``(x0, y0, x1, y1)`` containing ``seed`` and its rank."""
    height, width = free.shape
    px, py = seed
    if not (0 <= px < width and 0 <= py < height) or not free[py, px]:
        return None
    (ms, ml), (ps, pl) = NEEDS[kind]
    cap_s, cap_l = ps + _SLACK, pl + _SLACK
    col = free[:, px]
    above = np.flatnonzero(~col[:py])
    ya = int(above[-1]) + 1 if above.size else 0
    below = np.flatnonzero(~col[py:])
    yb = py + int(below[0]) if below.size else height
    rows = free[ya:yb]
    blocked = ~rows[:, : px + 1][:, ::-1]
    left = np.where(blocked.any(1), px - blocked.argmax(1) + 1, 0)
    blocked = ~rows[:, px:]
    right = np.where(blocked.any(1), px + blocked.argmax(1), width)
    k = py - ya
    low = np.maximum.accumulate(left[k:])
    high = np.minimum.accumulate(right[k:])
    steps = np.arange(1, len(low) + 1)
    lu, ru = left[k], right[k]
    best = None
    for top in range(k, -1, -1):
        lu, ru = max(lu, left[top]), min(ru, right[top])
        a = np.maximum(lu, low)
        b = np.minimum(ru, high)
        w = (b - a) / ppm
        h = (steps + (k - top)) / ppm
        short, long = np.minimum(w, h), np.maximum(w, h)
        rank = np.where(
            (short >= ps) & (long >= pl), 2, np.where((short >= ms) & (long >= ml), 1, 0)
        )
        score = np.where(
            rank > 0, rank * 1000 + np.minimum(short, cap_s) * np.minimum(long, cap_l), 0
        )
        j = int(np.argmax(score))
        if score[j] > 0 and (best is None or score[j] > best[0]):
            rect = (int(a[j]), ya + top, int(b[j]), ya + k + j + 1)
            best = (float(score[j]), int(rank[j]), rect)
    if best is None:
        return None
    x0, y0, x1, y1 = best[2]
    # Keep only a usable zone around the label; neighbours keep the rest.
    w, h = x1 - x0, y1 - y0
    long_px, short_px = cap_l * ppm, cap_s * ppm
    wmax, hmax = (long_px, short_px) if w >= h else (short_px, long_px)
    nw, nh = min(w, int(wmax)), min(h, int(hmax))
    nx = int(np.clip(px - nw // 2, x0, x1 - nw))
    ny = int(np.clip(py - nh // 2, y0, y1 - nh))
    return best[1], (nx, ny, nx + nw, ny + nh)


def _clip(rect, other):
    x0, y0, x1, y1 = rect
    a, b, w, h = other
    return max(x0, a), max(y0, b), min(x1, a + w), min(y1, b + h)


def _overlap_area(rect, other):
    x0, y0, x1, y1 = _clip(rect, other)
    return max(0.0, x1 - x0) * max(0.0, y1 - y0)


def covered(rect, rects):
    """True when the corner rectangle ``rect`` lies inside the union of ``rects``."""
    x0, y0, x1, y1 = rect
    near = [r for r in rects if _overlap_area(rect, r) > 0]
    xs = sorted({x0, x1, *(v for a, _, w, _ in near for v in (a, a + w) if x0 < v < x1)})
    ys = sorted({y0, y1, *(v for _, b, _, h in near for v in (b, b + h) if y0 < v < y1)})
    for u, v in zip(xs, xs[1:]):
        for s, t in zip(ys, ys[1:]):
            cx, cy = (u + v) / 2, (s + t) / 2
            if not any(
                a - 1e-9 <= cx <= a + w + 1e-9 and b - 1e-9 <= cy <= b + h + 1e-9
                for a, b, w, h in near
            ):
                return False
    return True


def subtract(rect, cut):
    """Pieces of ``rect`` ([x, y, w, h]) outside the corner rectangle ``cut``."""
    a, b, w, h = rect
    x0, y0, x1, y1 = _clip(cut, rect)
    if x1 <= x0 or y1 <= y0:
        return [list(rect)]
    pieces = (
        (a, b, a + w, y0),
        (a, y1, a + w, b + h),
        (a, y0, x0, y1),
        (x1, y0, a + w, y1),
    )
    return [
        [round(u, 6), round(v, 6), round(r - u, 6), round(t - v, 6)]
        for u, v, r, t in pieces
        if round(r - u, 6) > 0 and round(t - v, 6) > 0
    ]


def _snap(rect, rects, near):
    """Align edges with fragment edges within ``near`` and avoid sub-millimetre slivers."""
    xs = sorted({v for a, _, w, _ in rects for v in (a, a + w)})
    ys = sorted({v for _, b, _, h in rects for v in (b, b + h)})
    out = list(rect)
    for i, coords in ((0, xs), (1, ys), (2, xs), (3, ys)):
        v = out[i]
        c = min(coords, key=lambda c: abs(c - v), default=None)
        if c is not None and abs(c - v) <= near:
            v = c
        for _ in range(3):
            for c in coords:
                d = c - v if i < 2 else v - c  # positive: c lies inward
                if 0 < d < _EPS:
                    v = c
                elif 0 < -d < _EPS:
                    v = c + _EPS if i < 2 else c - _EPS
        out[i] = round(v, 6)
    return out


def carve(rooms, zone, available, name, kind):
    """Replace overlapped available fragments by ``zone`` plus their remaining pieces."""
    result, placed = [], False
    x0, y0, x1, y1 = zone
    for i, room in enumerate(rooms):
        if i in available and _overlap_area(zone, room["rect"]) > 1e-9:
            if not placed:
                rect = [x0, y0, round(x1 - x0, 6), round(y1 - y0, 6)]
                result.append({"name": name, "kind": kind, "rect": rect})
                placed = True
            result.extend(dict(room, rect=piece) for piece in subtract(room["rect"], zone))
        else:
            result.append(room)
    return result


def anchors(labels, ppm):
    """Confident, unambiguous furnishable titles, best first, one per printed title."""
    labels = list(labels)
    kept = []
    for label in sorted(labels, key=lambda t: -t.score):
        if label.kind not in NEEDS or label.score < _SCORE:
            continue
        here = (label.x, label.y)
        if any(t.kind == label.kind and math.dist((t.x, t.y), here) <= 1.0 * ppm for t in kept):
            continue
        if any(
            t.kind != label.kind
            and t.score >= label.score - 9
            and math.dist((t.x, t.y), here) <= 1.2 * ppm
            for t in labels
        ):
            continue
        kept.append(label)
    return kept


def _entry_blocks(shape, floor, rooms, origin, ppm):
    """Keep the lobby just inside each exterior entrance out of new zones."""
    blocked = np.zeros(shape, bool)
    level = dict(walls=floor.get("walls", []), rooms=rooms, parapets=floor.get("parapets", []))
    ox, oy = origin
    for opening in floor.get("openings", []):
        try:
            if orient.outward(level, opening) is None:
                continue
            x, y = orient.door_center(level["walls"][opening["wall"]], opening["offset"])
        except (KeyError, TypeError, IndexError, ValueError, ZeroDivisionError):
            continue
        reach = max(1.0, opening.get("width", 0.9) / 2 + 0.3) * ppm
        c0, c1 = int(max(0, ox + x * ppm - reach)), int(max(0, ox + x * ppm + reach))
        r0, r1 = int(max(0, oy + y * ppm - reach)), int(max(0, oy + y * ppm + reach))
        blocked[r0:r1, c0:c1] = True
    return blocked


def _traced_walls(walls, floor, origin, ppm):
    ox, oy = origin
    for wall in floor.get("walls", []):
        try:
            a, b, c, d, t = (float(v) for v in wall[:5])
        except (TypeError, ValueError):
            continue
        p = (round(ox + a * ppm), round(oy + b * ppm))
        q = (round(ox + c * ppm), round(oy + d * ppm))
        cv2.line(walls, p, q, 255, max(1, round(t * ppm)))
    return walls


def refit(rooms, floor, image, left, top, labels):
    """Return rooms with usable zones around confident titles on stepped oblique floors.

    ``rooms`` are not mutated. ``labels`` carry kind, name, score and sheet pixel
    x, y; ``image`` is the light-background floor crop starting at sheet pixel
    ``(left, top)``.
    """
    box, ppm = floor.get("source_box"), floor.get("px_per_m")
    if not box or not ppm or len(rooms) >= _LIMIT or not stepped(floor.get("rooms", ())):
        return rooms
    labels = list(labels)
    titles = anchors(labels, ppm)
    if not titles:
        return rooms
    walls, slanted = wall_mask(image, ppm)
    if not angled(walls, slanted, ppm):
        return rooms
    origin = (box[0] - left, box[1] - top)
    walls = _traced_walls(walls, floor, origin, ppm)
    margin = max(1, round(0.05 * ppm))
    open_floor = ~cv2.dilate(walls, np.ones((2 * margin + 1,) * 2, np.uint8)).astype(bool)
    open_floor &= ~_entry_blocks(image.shape, floor, rooms, origin, ppm)
    strong = [t for t in labels if t.score >= _OTHER_SCORE]
    result = [dict(room, rect=list(room["rect"])) for room in rooms]
    for label in titles:
        result = _refit_one(result, label, titles, strong, open_floor, box, origin, ppm)
    return result


def _refit_one(rooms, label, titles, strong, open_floor, box, origin, ppm):
    kind, name = label.kind, label.name
    sx, sy = (label.x - box[0]) / ppm, (label.y - box[1]) / ppm

    def own(room):
        return _unread(room) or (room["kind"], room["name"]) == (kind, name)

    for room in rooms:
        a, b, w, h = room["rect"]
        if a < sx < a + w and b < sy < b + h and not own(room):
            return rooms  # the title sits in a room already read as something else
    old = 0
    for room in rooms:
        a, b, w, h = room["rect"]
        if (room["kind"], room["name"]) == (kind, name) and math.hypot(
            max(a - sx, 0, sx - a - w), max(b - sy, 0, sy - b - h)
        ) <= 0.6:
            old = max(old, _rank(w, h, kind))
    if old == 2:
        return rooms
    available = {i for i, room in enumerate(rooms) if own(room)}
    mine = [rooms[i]["rect"] for i in sorted(available)]
    others = [room["rect"] for i, room in enumerate(rooms) if i not in available]
    free = _raster(open_floor.shape, mine, origin, ppm)
    free &= ~_raster(open_floor.shape, others, origin, ppm)
    free &= open_floor
    ox, oy = origin
    cx, cy = ox + sx * ppm, oy + sy * ppm
    step = 0.5 * ppm
    best = None
    for dx, dy in ((0, 0), (step, 0), (-step, 0), (0, step), (0, -step)):
        found = largest_rect(free, (int(cx + dx), int(cy + dy)), ppm, kind)
        if found and (best is None or (found[0], _area(found[1])) > (best[0], _area(best[1]))):
            best = found
    if best is None or best[0] <= old:
        return rooms
    x0, y0, x1, y1 = best[1]
    zone = None
    for shrink in (0, 1, 2):
        corners = [
            (x0 + shrink - ox) / ppm,
            (y0 + shrink - oy) / ppm,
            (x1 - shrink - ox) / ppm,
            (y1 - shrink - oy) / ppm,
        ]
        candidate = _snap(corners, mine, 0.75 / ppm)
        u, v, r, t = candidate
        if (
            r > u
            and t > v
            and _rank(r - u, t - v, kind) > old
            and covered(candidate, mine)
            and not any(_overlap_area(candidate, rect) > 1e-9 for rect in others)
        ):
            zone = candidate
            break
    if zone is None:
        return rooms
    u, v, r, t = zone
    for other in strong:
        ax, ay = (other.x - box[0]) / ppm, (other.y - box[1]) / ppm
        if other.kind != kind and u < ax < r and v < ay < t:
            return rooms  # another printed room shares this space
    title = name
    twins = [
        t
        for t in titles
        if t is not label
        and (t.kind, t.name) == (kind, name)
        and math.dist((t.x, t.y), (label.x, label.y)) >= 2.5 * ppm
    ]
    if twins:
        # Two printed rooms with one title stay two rooms for furnishing.
        used = {room["name"] for room in rooms}
        n = 2
        while f"{name} {n}" in used:
            n += 1
        if any(room["name"] == name for room in rooms):
            title = f"{name} {n}"
    retiled = carve(rooms, zone, available, title, kind)
    if len(retiled) > _LIMIT:
        return rooms
    return retiled


def _area(rect):
    x0, y0, x1, y1 = rect
    return max(0, x1 - x0) * max(0, y1 - y0)
