"""Interior designer agent: complete, reviewable furniture alternatives for a traced plan.

The agent only proposes. Walls, openings, room cells, room names and kinds and
the floor count are taken unchanged from the baseline proposal of
``autolayout.suggest_layout``. Each alternative waits for a separate critic and
the user before anything is saved or rendered.
"""

import math
import re
from collections import defaultdict
from copy import deepcopy
from itertools import combinations

from planfilm.camera import tour, walk

from . import autolayout, rooms
from .adviser import _overlap
from .contract import approximate, approximate_warning, validate

__all__ = ["proposals"]

# Direction an item's front faces for each rotation, in plan coordinates.
_FACING = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}
# Rotation after swapping the x and y axes of a local layout.
_TRANSPOSE = {0: 270, 90: 180, 180: 90, 270: 0}

_DESIGNED = {"living": 0, "dining": 1, "bedroom": 2, "hall": 3}
_SHORTLIST = 10
_BONUS = 0.5
_RES = 0.1
_BODY = 0.25
_WALL_BODY = 0.1
# Half of the narrowest walkway the critic accepts (it measures 28 cm to the nearest solid).
_PASS = 0.28

_ALTERNATIVES = (
    {
        "id": "sohbet",
        "title": "Sohbet ve TV düzeni",
        "summary": (
            "Kanepe TV'ye bakar, iki berjer orta sehpanın iki yanında karşılıklı sohbet "
            "grubu kurar. Yer varsa yemek alanı oturma grubunun arkasında ayrılır."
        ),
        "prefer": frozenset({"pair", "wall", "behind", "plain", "side-wardrobe", "runner"}),
    },
    {
        "id": "acik",
        "title": "Açık L oturma düzeni",
        "summary": (
            "Berjerler tek yanda toplanır ve oturma grubu dolaşıma açılır. Yer varsa yemek "
            "alanı yanda, kanepe arkasında konsol, yatak odasında okuma köşesi yer alır."
        ),
        "prefer": frozenset({"side", "beside", "console", "sideboard", "foot-wardrobe", "reading"}),
    },
)

# Seating tiers: sofa, coffee table, lounge chair, TV unit (width, depth) in metres,
# chair to table gap and the sofa-front to TV-front viewing distance.
_SEATING = (
    {
        "sofa": (2.2, 0.92),
        "coffee": (1.1, 0.6),
        "chair": (0.8, 0.8),
        "tv": (1.8, 0.42),
        "gap": 0.45,
        "view": (2.4, 3.4),
    },
    {
        "sofa": (1.95, 0.88),
        "coffee": (0.95, 0.55),
        "chair": (0.78, 0.78),
        "tv": (1.5, 0.4),
        "gap": 0.4,
        "view": (2.2, 3.2),
    },
    {
        "sofa": (1.8, 0.85),
        "coffee": (0.9, 0.5),
        "chair": None,
        "tv": (1.3, 0.38),
        "gap": 0.4,
        "view": (1.9, 3.0),
    },
)
# Table length, width and chairs per long side.
_TABLES = ((1.8, 0.9, 3), (1.6, 0.9, 2), (1.4, 0.85, 2), (1.2, 0.8, 2))
# Free depth in front of an item, kept clear of other solid furniture.
_CLEAR = {"bed": 0.6, "single": 0.6, "tv": 0.6, "desk": 0.5, "counter": 0.5, "sofa": 0.3}
_BARE = {"living": (1.5, 5.0), "dining": (1.3, 3.0), "bedroom": (1.3, 3.0), "hall": (1.2, 1.0)}
_FILL = {"living": 0.3, "dining": 0.38, "bedroom": 0.4, "hall": 0.2}
_PLANTS = {"living": 2, "dining": 1, "bedroom": 1, "hall": 1}
_AUTO_NAME = re.compile(r"Oda \d+")


# ---------------------------------------------------------------- geometry


def _center(rect):
    return rect[0] + rect[2] / 2, rect[1] + rect[3] / 2


def _gap(a, b):
    dx = max(a[0] - b[0] - b[2], b[0] - a[0] - a[2], 0)
    dy = max(a[1] - b[1] - b[3], b[1] - a[1] - a[3], 0)
    return math.hypot(dx, dy)


def _shared(a, b):
    """Overlap area of two rectangles."""
    ox = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    oy = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(ox, 0.0) * max(oy, 0.0)


def _contains(rect, point):
    x, y, w, d = rect
    return x <= point[0] <= x + w and y <= point[1] <= y + d


def _within(rect, outer, tolerance=1e-3):
    x, y, w, d = rect
    a, b, c, e = outer
    return (
        x >= a - tolerance
        and y >= b - tolerance
        and x + w <= a + c + tolerance
        and y + d <= b + e + tolerance
    )


def _front(rect, rotation, depth):
    x, y, w, d = rect
    fx, fy = _FACING[rotation]
    if fy > 0:
        return x, y + d, w, depth
    if fy < 0:
        return x, y - depth, w, depth
    if fx > 0:
        return x + w, y, depth, d
    return x - depth, y, depth, d


def _aim(item, other):
    """Cosine between an item's facing and the direction to another item."""
    fx, fy = _FACING[item.get("rotation", 0)]
    (ax, ay), (bx, by) = _center(item["rect"]), _center(other["rect"])
    dx, dy = bx - ax, by - ay
    length = math.hypot(dx, dy)
    return 1.0 if length < 1e-6 else (fx * dx + fy * dy) / length


def _lounge(item):
    return item["kind"] == "chair" and max(item["rect"][2:]) > 0.74


def _axis_aligned(wall):
    return min(abs(wall[2] - wall[0]), abs(wall[3] - wall[1])) < 0.0001


def _slanted(level, rect):
    """A slanted wall touches or crosses this cell: the boundary needs review."""
    x, y, w, d = rect
    for x1, y1, x2, y2, thickness in level["walls"]:
        if _axis_aligned((x1, y1, x2, y2)):
            continue
        g = thickness / 2 + 0.05
        lower, upper = (x - g, y - g), (x + w + g, y + d + g)
        if tour._clip_interval((x1, y1), (x2, y2), lower, upper) is not None:
            return True
    return False


def _landings(level):
    """Keep both ends of every stair flight free on this storey."""
    result = []
    for item in level["items"]:
        if item["kind"] != "stairs":
            continue
        x, y, w, d = item["rect"]
        turn = item.get("rotation", 0)
        for rotation in (turn, (turn + 180) % 360):
            result.append(_front((x, y, w, d), rotation, 1.0))
    return result


def _key(items):
    return tuple(
        sorted((item["kind"], tuple(item["rect"]), item.get("rotation", 0)) for item in items)
    )


# ---------------------------------------------------------- local layouts


def _dining_sets(zx, zy, zw, zd):
    """The two largest tables with chairs fitting a zone, centred or slid to either end."""
    along = zw >= zd
    length, span = (zw, zd) if along else (zd, zw)
    sizes = 0
    for tl, tw, per_side in _TABLES:
        if length < tl + 0.6 or span < tw + 1.9:
            continue
        ends = length >= tl + 1.7
        margin = 0.85 if ends else 0.3
        ty = (span - tw) / 2
        slides = {round((length - tl) / 2, 4), round(margin, 4), round(length - tl - margin, 4)}
        for tx in sorted(slides):
            if tx < margin - 1e-6 or tx + tl > length - margin + 1e-6:
                continue
            local = [("table", tx, ty, tl, tw, 0)]
            for i in range(per_side):
                x = tx + (i + 0.5) * tl / per_side - 0.23
                local.append(("chair", x, ty - 0.55, 0.46, 0.5, 0))
                local.append(("chair", x, ty + tw + 0.05, 0.46, 0.5, 180))
            if ends:
                y = ty + tw / 2 - 0.23
                local.append(("chair", tx - 0.55, y, 0.5, 0.46, 270))
                local.append(("chair", tx + tl + 0.05, y, 0.5, 0.46, 90))
            if along:
                yield [(k, zx + x, zy + y, w, d, r) for k, x, y, w, d, r in local]
            else:
                yield [(k, zx + y, zy + x, d, w, _TRANSPOSE[r]) for k, x, y, w, d, r in local]
        sizes += 1
        if sizes == 2:
            return


def _seating(tier, style, cx, sy, depth):
    """Sofa at ``sy`` facing a TV unit against the wall at ``depth``."""
    sw, sd = tier["sofa"]
    cw, cd = tier["coffee"]
    tw, td = tier["tv"]
    coffee_y = sy + sd + 0.42
    middle = coffee_y + cd / 2
    items = [("sofa", cx - sw / 2, sy, sw, sd, 0), ("coffee", cx - cw / 2, coffee_y, cw, cd, 0)]
    left, right, bottom = cx - sw / 2 - 0.1, cx + sw / 2 + 0.1, coffee_y + cd
    if style == "pair":
        aw, ad = tier["chair"]
        lx, rx = cx - cw / 2 - tier["gap"] - aw, cx + cw / 2 + tier["gap"]
        items.append(("chair", lx, middle - ad / 2, aw, ad, 270))
        items.append(("chair", rx, middle - ad / 2, aw, ad, 90))
        left, right, bottom = lx + 0.3, rx + aw - 0.3, max(bottom, middle + ad / 2)
    elif style == "side":
        aw, ad = tier["chair"]
        lx = cx - sw / 2 - 0.12 - aw
        items.append(("chair", lx, middle - ad - 0.05, aw, ad, 270))
        items.append(("chair", lx, middle + 0.05, aw, ad, 270))
        left, bottom = lx + 0.3, max(bottom, middle + 0.05 + ad)
    tv_y = depth - td
    low, high = tier["view"]
    if not low <= tv_y - sy - sd <= high + 0.9 or bottom > tv_y - 0.55:
        return None
    rug_top = sy + sd - 0.25
    rug_bottom = min(max(coffee_y + cd + 0.45, bottom - 0.2), tv_y - 0.35)
    items.append(("tv", cx - tw / 2, tv_y, tw, td, 180))
    items.append(("rug", left, rug_top, right - left, rug_bottom - rug_top, 0))
    return items


def _seating_rows(tier, cx, width, depth, behind):
    sw, sd = tier["sofa"]
    td = tier["tv"][1]
    low, high = tier["view"]
    reach = depth - td - sd
    if low <= reach <= high + 0.9:
        yield ("wall",), 0.0, []
    if reach <= high:
        return
    sy = reach - (low + high) / 2
    if sy >= 0.9:
        yield ("float",), sy, []
    # A console behind a floating sofa needs a walkway round one end of the sofa.
    if sy >= 1.4 and max(cx - sw / 2, width - cx - sw / 2) >= 0.75:
        size = min(sw - 0.2, 1.6)
        yield ("float", "console"), sy, [("counter", cx - size / 2, sy - 0.45, size, 0.4, 180)]
    sy = reach - low
    if behind and sy >= 3.6:
        for dining in _dining_sets(0.0, 0.0, width, sy - 0.9):
            yield ("float", "behind"), sy, dining


def _living_layouts(width, depth, dining_ok):
    for tier in _SEATING:
        for style in ("pair", "side") if tier["chair"] else ("plain",):
            sd, td = tier["sofa"][1], tier["tv"][1]
            probe = _seating(tier, style, 0.0, 0.0, sd + td + sum(tier["view"]) / 2)
            left = -min(item[1] for item in probe)
            span = left + max(item[1] + item[3] for item in probe)
            if span > width + 1e-9:
                continue
            # Centred, against one end, or a quarter in; mirrored frames cover the rest.
            slack = width - span
            centres = sorted({round(left + slack * f, 4) for f in (0.5, 0, 0.25)})
            places = [((), cx, None) for cx in centres]
            if dining_ok and slack - 0.9 >= 2.6:
                places.append((("beside",), left, (span + 0.9, 0.0, slack - 0.9, depth)))
            for xtags, cx, zone in places:
                for dining in _dining_sets(*zone) if zone else ([],):
                    for ytags, sy, extra in _seating_rows(
                        tier, cx, width, depth, dining_ok and not zone
                    ):
                        seating = _seating(tier, style, cx, sy, depth)
                        if seating:
                            yield frozenset((style, *xtags, *ytags)), seating + extra + dining


def _wardrobes(width, depth):
    yield "no-wardrobe", ()
    for size in (2.0, 1.6, 1.2):
        if size <= depth - 0.1:
            yield "side-wardrobe", (("cabinet", width - 0.6, depth - size, 0.6, size, 90),)
            yield "side-wardrobe", (("cabinet", width - 0.6, 0.0, 0.6, size, 90),)
        if size <= width:
            yield "foot-wardrobe", (("cabinet", width - size, depth - 0.6, size, 0.6, 180),)
            yield "foot-wardrobe", (("cabinet", (width - size) / 2, depth - 0.6, size, 0.6, 180),)


def _desks(width, depth):
    yield ()
    yield (
        ("desk", width - 1.1, depth - 0.55, 1.1, 0.55, 180),
        ("chair", width - 0.79, depth - 1.07, 0.48, 0.5, 0),
    )
    yield (
        ("desk", width - 0.55, depth - 1.2, 0.55, 1.1, 90),
        ("chair", width - 1.07, depth - 0.89, 0.5, 0.48, 270),
    )


def _bed_rug(bx, bw, bd, width, depth, wardrobe):
    x0, x1 = max(0.03, bx - 0.5), min(width - 0.03, bx + bw + 0.5)
    y0, y1 = 0.75, min(bd + 0.55, depth - 0.05)
    for _, wx, wy, ww, wd, _ in wardrobe:
        if wx < x1 and wx + ww > x0 and wy < y1 and wy + wd > y0:
            if wd > ww:
                x1 = min(x1, wx - 0.05)
            else:
                y1 = min(y1, wy - 0.05)
    if x1 - x0 < bw + 0.2 or y1 - y0 < 1.0:
        return []
    return [("rug", x0, y0, x1 - x0, y1 - y0, 0)]


def _bedroom_layouts(width, depth, youth):
    beds = [("single", 0.95, 2.0)] if youth else []
    if not youth:
        if width >= 3.7 and depth >= 4.0:
            beds.append(("bed", 1.8, 2.1))
        beds += [("bed", 1.6, 2.05), ("bed", 1.4, 2.0)]
    for kind, bw, bd in beds:
        if depth - bd < 0.65 or width - bw < 0.6:
            continue
        spots = {round((width - bw) / 2, 4)}
        if kind == "single":
            spots.add(0.0)
        elif width - bw - 1.86 >= 0.51:
            spots.add(round(width - bw - 1.86, 4))
        for bx in sorted(spots):
            left, right = bx, width - bx - bw
            if max(left, right) < 0.6 or (kind == "bed" and min(left, right) < 0.45):
                continue
            stands = []
            if left >= 0.51:
                stands.append(("cabinet", bx - 0.51, 0.0, 0.45, 0.4, 0))
            if right >= 0.51:
                stands.append(("cabinet", bx + bw + 0.06, 0.0, 0.45, 0.4, 0))
            if not stands:
                continue
            bed = [(kind, bx, 0.0, bw, bd, 0)]
            for tag, wardrobe in _wardrobes(width, depth):
                for desk in _desks(width, depth) if youth else ((),):
                    rug = _bed_rug(bx, bw, bd, width, depth, wardrobe)
                    tags = frozenset((tag, "desk") if desk else (tag,))
                    yield tags, bed + stands + list(wardrobe) + list(desk) + rug


def _runner(width, top, depth):
    free = depth - top
    across = min(1.0, free - 0.5)
    length = min(width - 0.6, 7.0)
    if across < 0.55 or length < 1.0:
        return []
    return [("rug", (width - length) / 2, top + (free - across) / 2, length, across, 0)]


def _hall_layouts(width, depth):
    if width < depth or width < 1.8 or depth < 0.9:
        return
    runner = _runner(width, 0.0, depth)
    if runner:
        yield frozenset({"runner"}), runner
    if depth >= 1.45:
        size = round(min(1.2, width * 0.35), 3)
        runner = _runner(width, 0.41, depth)
        for fraction in (0.5, 0.0, 1.0, 0.25, 0.75):
            console = ("counter", fraction * (width - size), 0.0, size, 0.36, 0)
            yield frozenset({"console"}), [console] + runner


def _dining_layouts(width, depth):
    for table in _dining_sets(0.0, 0.0, width, depth):
        yield frozenset({"plain"}), table
    size = round(min(1.6, width * 0.45), 3)
    if size >= 0.9:
        sideboard = ("counter", (width - size) / 2, 0.0, size, 0.45, 0)
        for table in _dining_sets(0.0, 1.0, width, depth - 1.0):
            yield frozenset({"sideboard"}), [sideboard] + table


def _realize(local, interior, turns, mirror):
    ix, iy, iw, idp = interior
    width, depth = (iw, idp) if turns % 2 == 0 else (idp, iw)
    result = []
    for kind, x, y, w, d, angle in rooms._orient(local, width, depth, turns, mirror):
        result.append(
            {
                "kind": kind,
                "rotation": angle % 360,
                "rect": [round(ix + x, 4), round(iy + y, 4), round(w, 4), round(d, 4)],
            }
        )
    return result


def _coherent(items, interior):
    """Inside the cell, no solid collisions and a clear approach in front of each piece."""
    if not all(_within(item["rect"], interior) for item in items):
        return False
    solid = [item for item in items if item["kind"] != "rug"]
    if any(_overlap(a["rect"], b["rect"]) for a, b in combinations(solid, 2)):
        return False
    for item in solid:
        kind = item["kind"]
        depth = _CLEAR.get(kind, 0.7 if kind == "cabinet" and max(item["rect"][2:]) >= 0.78 else 0)
        if not depth:
            continue
        strip = _front(item["rect"], item.get("rotation", 0), depth)
        if not _within(strip, interior):
            return False
        allowed = ("chair",) if kind == "desk" else ()
        if any(
            other is not item and other["kind"] not in allowed and _overlap(strip, other["rect"])
            for other in solid
        ):
            return False
    return True


# -------------------------------------------------------------- circulation


class _Flow:
    """Coarse occupancy grid around one cell that keeps its entries connected."""

    def __init__(self, level, index):
        rect = level["rooms"][index]["rect"]
        x, y, w, d = rect
        self.x0, self.y0 = x - 1.0, y - 1.0
        self.nx = max(1, math.ceil((w + 2.0) / _RES))
        self.ny = max(1, math.ceil((d + 2.0) / _RES))
        base = bytearray(b"\x01") * (self.nx * self.ny)
        for room in level["rooms"]:
            self._fill(base, room["rect"], 0, 0)
        for door in rooms._door_clearances(level):
            self._fill(base, door, 0, 0)
        for wall in level["walls"]:
            self._wall(base, wall)
        for opening in level["openings"]:
            self._aperture(base, level, opening)
        self.base = base
        # The room alone: its own edge is a boundary, whatever lies beyond an open edge.
        edge = _PASS
        cell = bytearray(b"\x01") * (self.nx * self.ny)
        if w > 2 * edge + _RES and d > 2 * edge + _RES:
            self._fill(cell, (x + edge, y + edge, w - 2 * edge, d - 2 * edge), 0, 0)
            for wall in level["walls"]:
                self._wall(cell, wall)
        self.cell = cell
        self.portals = self._portals(level, index, rect)
        i0, i1, j0, j1 = self._range(rect, 0)
        self.inside = [j * self.nx + i for j in range(j0, j1 + 1) for i in range(i0, i1 + 1)]
        self.before = self._labels(self._occupy(level["items"]))

    def _range(self, rect, grow):
        x, y, w, d = rect
        i0 = max(0, math.ceil((x - grow - self.x0) / _RES - 0.5))
        i1 = min(self.nx - 1, math.floor((x + w + grow - self.x0) / _RES - 0.5))
        j0 = max(0, math.ceil((y - grow - self.y0) / _RES - 0.5))
        j1 = min(self.ny - 1, math.floor((y + d + grow - self.y0) / _RES - 0.5))
        return i0, i1, j0, j1

    def _fill(self, cells, rect, value, grow):
        i0, i1, j0, j1 = self._range(rect, grow)
        if i0 > i1 or j0 > j1:
            return
        row = bytes([value]) * (i1 - i0 + 1)
        for j in range(j0, j1 + 1):
            start = j * self.nx + i0
            cells[start : start + i1 - i0 + 1] = row

    def _wall(self, cells, wall):
        x1, y1, x2, y2, thickness = wall
        half = thickness / 2
        if _axis_aligned(wall):
            rect = (
                min(x1, x2) - half,
                min(y1, y2) - half,
                abs(x2 - x1) + thickness,
                abs(y2 - y1) + thickness,
            )
            self._fill(cells, rect, 1, _WALL_BODY)
            return
        reach = half + _WALL_BODY
        box = (min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1))
        i0, i1, j0, j1 = self._range(box, reach)
        dx, dy = x2 - x1, y2 - y1
        length = dx * dx + dy * dy
        for j in range(j0, j1 + 1):
            py = self.y0 + (j + 0.5) * _RES
            for i in range(i0, i1 + 1):
                px = self.x0 + (i + 0.5) * _RES
                t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / length))
                if math.hypot(px - x1 - t * dx, py - y1 - t * dy) <= reach:
                    cells[j * self.nx + i] = 1

    def _aperture(self, cells, level, opening):
        if opening["kind"] == "window" or not _axis_aligned(level["walls"][opening["wall"]]):
            return
        half = opening["width"] / 2 - 0.08
        if half <= 0.05:
            return
        cx, cy, horizontal, depth = autolayout._opening_center(level, opening)
        across = depth + _WALL_BODY + 0.06
        if horizontal:
            rect = (cx - half, cy - across, 2 * half, 2 * across)
        else:
            rect = (cx - across, cy - half, 2 * across, 2 * half)
        self._fill(cells, rect, 0, 0)

    def _cells(self, points):
        result = []
        for px, py in points:
            i = math.floor((px - self.x0) / _RES)
            j = math.floor((py - self.y0) / _RES)
            if 0 <= i < self.nx and 0 <= j < self.ny:
                result.append(j * self.nx + i)
        return result

    def _portals(self, level, index, rect):
        grown = (rect[0] - 0.6, rect[1] - 0.6, rect[2] + 1.2, rect[3] + 1.2)
        portals = []
        for opening in level["openings"]:
            if opening["kind"] == "window" or not _axis_aligned(level["walls"][opening["wall"]]):
                continue
            cx, cy, horizontal, depth = autolayout._opening_center(level, opening)
            if not _contains(grown, (cx, cy)):
                continue
            reach = depth + 0.35
            if horizontal:
                points = ((cx, cy - reach), (cx, cy + reach))
            else:
                points = ((cx - reach, cy), (cx + reach, cy))
            portals.append(self._cells(points))
        for j, other in enumerate(level["rooms"]):
            if j == index:
                continue
            for axis, edge, low, high, forward in autolayout._shared_edge(rect, other["rect"]):
                if autolayout._partitioned(level, axis, edge, low, high):
                    continue
                out = edge + (0.3 if forward else -0.3)
                count = max(1, int((high - low - 0.4) / 0.3) + 1)
                points = []
                for k in range(count):
                    along = min(high - 0.2, low + 0.2 + k * 0.3)
                    points.append((out, along) if axis == 0 else (along, out))
                portals.append(self._cells(points))
        return [portal for portal in portals if portal]

    def _occupy(self, items):
        cells = bytearray(self.base)
        for item in items:
            if item["kind"] != "rug":
                self._fill(cells, item["rect"], 1, _BODY)
        return cells

    def _labels(self, cells):
        nx, size = self.nx, len(cells)
        label = [0] * size
        current = 0
        for start in range(size):
            if cells[start] or label[start]:
                continue
            current += 1
            label[start] = current
            stack = [start]
            while stack:
                i = stack.pop()
                column = i % nx
                for j in (
                    i - nx,
                    i + nx,
                    i - 1 if column else -1,
                    i + 1 if column + 1 < nx else -1,
                ):
                    if 0 <= j < size and not cells[j] and not label[j]:
                        label[j] = current
                        stack.append(j)
        return label

    def contained(self, existing, items):
        """Every new piece keeps open floor within reach inside the room's own boundary.

        The art critic judges each room on its own, so a pocket that is only
        connected through a neighbouring open room still counts as unusable.
        """
        cells = bytearray(self.cell)
        for item in list(existing) + list(items):
            if item["kind"] != "rug":
                self._fill(cells, item["rect"], 1, _PASS)
        label = self._labels(cells)
        sizes = defaultdict(int)
        for i in self.inside:
            if label[i]:
                sizes[label[i]] += 1
        if not sizes:
            return True
        main = max(sizes, key=sizes.get)
        for item in items:
            if item["kind"] in ("plant", "tv", "stairs", "car", "rug"):
                continue
            i0, i1, j0, j1 = self._range(item["rect"], 0.55)
            if not any(
                label[j * self.nx + i] == main
                for j in range(j0, j1 + 1)
                for i in range(i0, i1 + 1)
            ):
                return False
        return True

    def ok(self, existing, items):
        if not self.contained(existing, items):
            return False
        if not self.portals:
            return True
        before = self.before
        after = self._labels(self._occupy(list(existing) + list(items)))
        old = [{before[i] for i in portal} - {0} for portal in self.portals]
        new = [{after[i] for i in portal} - {0} for portal in self.portals]
        for k, (a, b) in enumerate(zip(old, new)):
            if a and not b:
                return False
            for c, e in zip(old[k + 1 :], new[k + 1 :]):
                if a & c and not b & e:
                    return False
        reached_before = set().union(*old)
        reached_after = set().union(*new)
        free = lost = 0
        for i in self.inside:
            if before[i] in reached_before:
                free += 1
                if after[i] and after[i] not in reached_after:
                    lost += 1
        return lost <= max(60, 0.08 * free)


# ------------------------------------------------------------------- rooms


class _Room:
    """One floor cell as seen by the designer, with its fixed obstacles."""

    def __init__(self, ctx, level, floor, index, kind):
        cell = level["rooms"][index]
        self.level, self.floor, self.index, self.kind = level, floor, index, kind
        self.name = cell["name"]
        self.rect = tuple(cell["rect"])
        x, y, w, d = self.rect
        inset = 0.05
        walls = []
        for wall, foot in zip(level["walls"], rooms._wall_footprints(level["walls"])):
            if _axis_aligned(wall) and _overlap(foot, self.rect):
                inset = max(inset, wall[4] / 2 + 0.05)
                walls.append(foot)
        self.interior = (x + inset, y + inset, w - 2 * inset, d - 2 * inset)
        doors = [door for door in rooms._door_clearances(level) if _overlap(door, self.rect)]
        doors += [landing for landing in _landings(level) if _overlap(landing, self.rect)]
        windows = autolayout._obstacles(level, self.rect)[2]
        self.obstacles = walls, doors, windows
        # A cell edge is not a wall where two rooms join openly: only drawn walls count.
        self.slanted = _slanted(level, self.rect)
        self.doors = doors
        self.glass = [glass for glass, _ in windows]
        self.protected = ctx.protected(floor, self.rect) + autolayout._open_approaches(level, cell)
        words = autolayout._words(self.name)
        self.youth = kind == "bedroom" and any(w in ("cocuk", "genc", "tek") for w in words)
        self.dining_ok = kind == "living" and ctx.dining.get(floor, False)
        self.nearby = [item["rect"] for item in level["items"] if _overlap(item["rect"], self.rect)]
        self._samples = None
        self._flow = None

    def fits(self, items, existing=()):
        view = dict(self.level, items=self.level["items"] + list(existing))
        return autolayout._fits_items(view, items, self.obstacles, self.protected)

    def backed(self, items):
        """Whether every TV unit stands within 30 cm of a drawn wall (as the critic measures)."""
        if self.slanted:
            return True
        walls = self.obstacles[0]
        for item in items:
            if item["kind"] != "tv":
                continue
            x, y, w, d = item["rect"]
            probe = (x - 0.3, y - 0.3, w + 0.6, d + 0.6)
            # A wall corner grazing the probe is not a wall behind the unit.
            if not any(_shared(probe, wall) >= 0.1 for wall in walls):
                return False
        return True

    def flows(self, items):
        if self._flow is None:
            self._flow = _Flow(self.level, self.index)
        return self._flow.ok(self.level["items"], items)

    def bare(self, items, radius):
        """Share of the open floor farther than ``radius`` from any furnishing."""
        if self._samples is None:
            x, y, w, d = self.interior
            step = max(0.3, math.sqrt(max(w * d, 0.01) / 220))
            nx, ny = max(1, round(w / step)), max(1, round(d / step))
            self._samples = [
                point
                for a in range(nx)
                for b in range(ny)
                for point in [(x + (a + 0.5) * w / nx, y + (b + 0.5) * d / ny)]
                if not any(_contains(door, point) for door in self.doors)
            ]
        if not self._samples:
            return 0.0
        rects = [item["rect"] for item in items] + self.nearby
        limit = radius * radius
        far = 0
        for px, py in self._samples:
            for rx, ry, rw, rd in rects:
                dx = max(rx - px, 0, px - rx - rw)
                dy = max(ry - py, 0, py - ry - rd)
                if dx * dx + dy * dy <= limit:
                    break
            else:
                far += 1
        return far / len(self._samples)


def _table_score(groups, per_chair):
    for table in groups["table"]:
        chairs = [
            chair
            for chair in groups["chair"]
            if not _lounge(chair) and _gap(chair["rect"], table["rect"]) <= 0.3
        ]
        if len(chairs) >= 4:
            return 2.0 + per_chair * min(len(chairs), 8)
    return 0.0


def _living_score(room, groups):
    sofa = next(iter(groups["sofa"]), None)
    tv = next(iter(groups["tv"]), None)
    coffee = next(iter(groups["coffee"]), None)
    value = 3.0 * bool(sofa) + 2.0 * bool(tv)
    if sofa and tv:
        if _aim(sofa, tv) > 0.9 and _aim(tv, sofa) > 0.9:
            value += 2.0
        if 1.9 <= _gap(sofa["rect"], tv["rect"]) <= 4.3:
            value += 1.0
    if sofa and coffee and _gap(sofa["rect"], coffee["rect"]) <= 0.6:
        value += 1.0
    hub = coffee or sofa
    for chair in [chair for chair in groups["chair"] if _lounge(chair)][:2]:
        value += 0.8 + (0.4 if hub and _aim(chair, hub) > 0.6 else 0.0)
    if coffee and any(_overlap(rug["rect"], coffee["rect"]) for rug in groups["rug"]):
        value += 0.8
    value += 0.4 * min(2, len(groups["plant"])) + 0.3 * min(1, len(groups["counter"]))
    if room.dining_ok:
        value += _table_score(groups, 0.1)
    return value


def _bedroom_score(room, groups):
    kitchen = len(groups["counter"]) + len(groups["sink"]) + len(groups["island"])
    beds = groups["bed"] + groups["single"]
    if not beds:
        return -2.0 * kitchen
    bed = beds[0]
    value = 3.0
    back = (bed.get("rotation", 0) + 180) % 360
    if not _within(_front(bed["rect"], back, 0.12), room.interior, 0):
        value += 0.8
    behind = _front(bed["rect"], back, 0.45)
    if any(_overlap(behind, glass) for glass in room.glass):
        value -= 1.0
    stands = [
        item
        for item in groups["cabinet"] + groups["coffee"]
        if max(item["rect"][2:]) < 0.78 and _gap(item["rect"], bed["rect"]) <= 0.2
    ]
    value += 0.5 * min(2, len(stands))
    if any(max(item["rect"][2:]) >= 0.78 for item in groups["cabinet"]):
        value += 1.0
    if any(_overlap(rug["rect"], bed["rect"]) for rug in groups["rug"]):
        value += 0.6
    value += 0.3 * bool(groups["plant"]) + 0.4 * any(_lounge(c) for c in groups["chair"])
    if room.youth and groups["desk"]:
        value += 0.3
    return value - 2.0 * kitchen


def _hall_score(room, groups):
    value = 1.0 * bool(groups["rug"]) + 0.5 * min(1, len(groups["counter"]))
    return value + 0.3 * bool(groups["plant"]) - len(groups["sink"]) - len(groups["island"])


def _dining_score(room, groups):
    value = _table_score(groups, 0.25)
    return value + 0.5 * min(1, len(groups["counter"])) + 0.3 * bool(groups["plant"])


_SCORES = {
    "living": _living_score,
    "bedroom": _bedroom_score,
    "hall": _hall_score,
    "dining": _dining_score,
}


def _score(room, items):
    groups = defaultdict(list)
    for item in items:
        groups[item["kind"]].append(item)
    value = _SCORES[room.kind](room, groups)
    radius, weight = _BARE[room.kind]
    value -= weight * room.bare(items, radius)
    x, y, w, d = room.interior
    solid = sum(item["rect"][2] * item["rect"][3] for item in items if item["kind"] != "rug")
    value -= 10.0 * max(0.0, solid / max(w * d, 0.01) - _FILL[room.kind])
    for item in groups["plant"] + groups["counter"]:
        middle = _center(item["rect"])
        if any(_contains(glass, middle) for glass in room.glass):
            value -= 0.4
        elif item["kind"] == "plant" and any(
            _gap(item["rect"], glass) <= 0.5 for glass in room.glass
        ):
            value += 0.15
    return value


def _layouts(room):
    if room.kind == "living":
        return lambda width, depth: _living_layouts(width, depth, room.dining_ok)
    if room.kind == "bedroom":
        return lambda width, depth: _bedroom_layouts(width, depth, room.youth)
    if room.kind == "hall":
        return _hall_layouts
    return _dining_layouts


def _plant_spots(room, items):
    x, y, w, d = room.interior
    size = 0.45
    spots = [
        (x + 0.02, y + 0.02),
        (x + w - size - 0.02, y + 0.02),
        (x + 0.02, y + d - size - 0.02),
        (x + w - size - 0.02, y + d - size - 0.02),
    ]
    for item in items:
        if item["kind"] != "tv":
            continue
        tx, ty, tw, td = item["rect"]
        rotation = item.get("rotation", 0)
        if rotation == 180:
            spots += [(tx - 0.55, ty + td - size), (tx + tw + 0.1, ty + td - size)]
        elif rotation == 0:
            spots += [(tx - 0.55, ty), (tx + tw + 0.1, ty)]
        elif rotation == 90:
            spots += [(tx + tw - size, ty - 0.55), (tx + tw - size, ty + td + 0.1)]
        else:
            spots += [(tx, ty - 0.55), (tx, ty + td + 0.1)]
    return [
        {"kind": "plant", "rotation": 0, "rect": [round(px, 4), round(py, 4), size, size]}
        for px, py in spots
    ]


def _reading_spots(room):
    x, y, w, d = room.interior
    cx, cy = x + w / 2, y + d / 2
    result = []
    for px, py in (
        (x + 0.03, y + 0.03),
        (x + w - 0.81, y + 0.03),
        (x + 0.03, y + d - 0.83),
        (x + w - 0.81, y + d - 0.83),
    ):
        dx, dy = cx - (px + 0.39), cy - (py + 0.4)
        if abs(dx) >= abs(dy):
            rotation = 270 if dx > 0 else 90
        else:
            rotation = 0 if dy > 0 else 180
        result.append(
            {"kind": "chair", "rotation": rotation, "rect": [round(px, 4), round(py, 4), 0.78, 0.8]}
        )
    return result


def _add_best(room, items, candidates):
    current = _score(room, items)
    ranked = []
    for candidate in candidates:
        trial = items + [candidate]
        if not _coherent(trial, room.interior) or not room.fits([candidate], items):
            continue
        ranked.append((-_score(room, trial), _key([candidate]), trial))
    ranked.sort(key=lambda entry: entry[:2])
    for negative, _, trial in ranked[:4]:
        if -negative <= current + 0.02:
            break
        if room.flows(trial):
            return trial
    return items


def _accents(room, items, prefer):
    x, y, w, d = room.interior
    if room.kind == "bedroom" and "reading" in prefer and w * d >= 11:
        items = _add_best(room, items, _reading_spots(room))
    if room.kind == "hall" and min(w, d) < 1.3:
        return items
    for _ in range(_PLANTS[room.kind]):
        items = _add_best(room, items, _plant_spots(room, items))
    return items


def _design(room, prefer, avoid):
    """Best coherent, unobstructed layout for one cell, or None."""
    x, y, w, d = room.interior
    if min(w, d) <= 0.6:
        return None
    layouts = _layouts(room)
    seen, scored = set(), []
    for turns in range(4):
        width, depth = (w, d) if turns % 2 == 0 else (d, w)
        for mirror in (False, True):
            for tags, local in layouts(width, depth):
                items = _realize(local, room.interior, turns, mirror)
                key = _key(items)
                if key in seen:
                    continue
                seen.add(key)
                if not _coherent(items, room.interior) or not room.fits(items):
                    continue
                if not room.backed(items):
                    continue
                value = _score(room, items) + _BONUS * len(tags & prefer)
                if key == avoid:
                    value -= 1.5
                scored.append((-value, key, items))
    scored.sort(key=lambda entry: entry[:2])
    for _, key, items in scored[:_SHORTLIST]:
        if room.flows(items):
            return _accents(room, items, prefer), key
    return None


# -------------------------------------------------------------- the agent


def _describe(kind, name, items):
    groups = defaultdict(list)
    for item in items:
        groups[item["kind"]].append(item)
    parts = []
    lounges = [chair for chair in groups["chair"] if _lounge(chair)]
    seats = [chair for chair in groups["chair"] if not _lounge(chair)]
    if kind == "living":
        sofa, tv = next(iter(groups["sofa"]), None), next(iter(groups["tv"]), None)
        if sofa and tv and _aim(sofa, tv) > 0.9:
            parts.append("kanepe TV'ye dönük")
        elif sofa:
            parts.append("kanepe")
        if lounges:
            parts.append(f"{len(lounges)} berjer")
        if groups["coffee"]:
            parts.append("orta sehpa")
        if groups["rug"]:
            parts.append("halı")
        if groups["table"]:
            parts.append(f"{len(seats)} sandalyeli yemek masası")
        if groups["counter"]:
            parts.append("konsol")
    elif kind == "bedroom":
        if groups["bed"]:
            parts.append("çift kişilik yatak")
        if groups["single"]:
            parts.append("tek kişilik yatak")
        stands = [c for c in groups["cabinet"] if max(c["rect"][2:]) < 0.78]
        if stands:
            parts.append(f"{len(stands)} komodin")
        if len(stands) < len(groups["cabinet"]):
            parts.append("gardırop")
        if groups["desk"]:
            parts.append("çalışma masası")
        if lounges:
            parts.append("okuma koltuğu")
        if groups["rug"]:
            parts.append("halı")
    elif kind == "hall":
        if groups["rug"]:
            parts.append("yolluk")
        if groups["counter"]:
            parts.append("konsol")
    else:
        if groups["table"]:
            parts.append(f"{len(seats)} sandalyeli yemek masası")
        if groups["counter"]:
            parts.append("büfe")
    if groups["plant"]:
        parts.append(f"{len(groups['plant'])} bitki")
    return f"{name}: " + (", ".join(parts) if parts else "eşya yok") + "."


def _same_architecture(bare, baseline):
    """The baseline may only add items, a tour and inferred kinds for unnamed cells."""
    if len(bare["floors"]) != len(baseline["floors"]):
        return False
    for a, b in zip(bare["floors"], baseline["floors"]):
        for key in ("name", "height", "walls", "openings", "parapets", "oblique", "approximate"):
            if a.get(key) != b.get(key):
                return False
        if len(a["rooms"]) != len(b["rooms"]) or b["items"][: len(a["items"])] != a["items"]:
            return False
        for ra, rb in zip(a["rooms"], b["rooms"]):
            if ra["rect"] != rb["rect"]:
                return False
            if ra["kind"] != "other" and ra["kind"] != rb["kind"]:
                return False
            if ra["name"] != rb["name"] and not _AUTO_NAME.fullmatch(ra["name"]):
                return False
    return True


class _Context:
    """Everything shared by both alternatives: protections, groups and review notes."""

    def __init__(self, bare, baseline):
        self.bare, self.baseline = bare, baseline
        data = bare.get("tour")
        self.authored = "tour" in bare
        self.authored_walk = isinstance(data, dict) and "walk" in data
        base = baseline.get("tour")
        self.approach = []
        if not self.authored and isinstance(base, dict) and isinstance(base.get("path"), list):
            path = [tuple(point) for point in base["path"]]
            self.approach = list(zip(path, path[1:]))
        self.walk_points = self._walk_points(base)
        self.review = []
        self.groups, self.kept, self.dining = {}, {}, {}
        self._protected = {}
        for floor, level in enumerate(baseline["floors"]):
            self._prepare(floor, level, bare["floors"][floor])

    def _walk_points(self, base):
        if not isinstance(base, dict) or not isinstance(base.get("path"), list):
            return []
        points = [tuple(point) for point in base["path"]]
        if "walk" in base:
            try:
                points += [
                    tuple(pose.eye)
                    for frame, pose in enumerate(walk.poses(self.baseline), 1)
                    if frame > walk.JOIN
                ]
            except ValueError:
                pass
        return points

    def _prepare(self, floor, level, source):
        if approximate(level):
            self.review.append(approximate_warning(level))
            return
        kinds = {room["kind"] for room in level["rooms"]}
        self.dining[floor] = "kitchen" in kinds and "dining" not in kinds
        manual = source["items"]
        first_new = len(manual)
        removed, groups = set(), []
        for group in autolayout._room_groups(level):
            cells = [level["rooms"][i] for i in group]
            kind, name = cells[0]["kind"], cells[0]["name"]
            if kind == "other" and not any(
                _overlap(cell["rect"], item["rect"]) for cell in cells for item in level["items"]
            ):
                self.review.append(
                    f"{level['name']} · {name}: odanın işlevi belirsiz, boş bırakıldı. "
                    "Oda türünü seçin."
                )
            if kind not in _DESIGNED or any(cell.get("layout_hint") for cell in cells):
                continue
            if any(_overlap(cell["rect"], item["rect"]) for cell in cells for item in manual):
                self.review.append(
                    f"{level['name']} · {name}: elle eklenmiş eşyalar korundu, "
                    "bu odaya öneri yapılmadı."
                )
                continue
            if any(_slanted(level, cell["rect"]) for cell in cells):
                self.review.append(
                    f"{level['name']} · {name}: eğik duvar sınırı nedeniyle otomatik tasarım "
                    "yapılmadı. Odayı kontrol edip elle düzenleyin."
                )
                continue
            owned = []
            for i, item in enumerate(level["items"]):
                if i < first_new or i in removed or item["kind"] == "stairs":
                    continue
                middle = _center(item["rect"])
                if any(_contains(cell["rect"], middle) for cell in cells):
                    owned.append(i)
            removed.update(owned)
            counts = [
                sum(_contains(cell["rect"], _center(level["items"][i]["rect"])) for i in owned)
                for cell in cells
            ]
            home = group[counts.index(max(counts))] if owned else group[0]
            area = sum(math.prod(cell["rect"][2:]) for cell in cells)
            groups.append(
                {
                    "key": (floor, group[0]),
                    "floor": floor,
                    "kind": kind,
                    "name": name,
                    "cells": list(group),
                    "home": home,
                    "area": area,
                    "baseline": [deepcopy(level["items"][i]) for i in owned],
                }
            )
        if groups:
            groups.sort(key=lambda g: (_DESIGNED[g["kind"]], -g["area"], g["key"]))
            self.groups[floor] = groups
            self.kept[floor] = [
                deepcopy(item) for i, item in enumerate(level["items"]) if i not in removed
            ]

    def protected(self, floor, rect):
        key = floor, tuple(rect)
        if key not in self._protected:
            if self.authored:
                segments = rooms._route_segments(self.bare, floor, list(rect), self.authored_walk)
            else:
                segments = list(self.approach) if floor == 0 else []
            self._protected[key] = segments
        return list(self._protected[key])

    def crosses_walk(self, group):
        if group["floor"] != 0:
            return False
        level = self.baseline["floors"][0]
        for i in group["cells"]:
            x, y, w, d = level["rooms"][i]["rect"]
            lower, upper = (x - 0.3, y - 0.3), (x + w + 0.3, y + d + 0.3)
            for a, b in zip(self.walk_points, self.walk_points[1:]):
                if tour._clip_interval(a[:2], b[:2], lower, upper) is not None:
                    return True
        return False


class _Choice:
    def __init__(self, group, items, designed, score, baseline_score):
        self.group = group
        self.items = items
        self.designed = designed
        self.score = score
        self.baseline_score = baseline_score
        self.note = None

    def revert(self, note):
        self.items = deepcopy(self.group["baseline"])
        self.designed = False
        self.note = note

    def report(self):
        group = self.group
        return {
            "floor": group["floor"],
            "room": group["cells"][0],
            "name": group["name"],
            "kind": group["kind"],
            "source": "agent" if self.designed else "baseline",
            "items": len(self.items),
            "score": None if self.score is None else round(self.score, 3),
            "baselineScore": (
                None if self.baseline_score is None else round(self.baseline_score, 3)
            ),
            "note": _describe(group["kind"], group["name"], self.items),
        }


def _secondary_dining(ctx, level, group, room, items, prefer):
    """An open-plan living room split over cells may take its dining zone next door."""
    if not room.dining_ok or any(item["kind"] == "table" for item in items):
        return []
    view = dict(level, items=level["items"] + items)
    for index in group["cells"]:
        rect = level["rooms"][index]["rect"]
        if index == room.index or min(rect[2:]) < 2.6:
            continue
        found = _design(_Room(ctx, view, group["floor"], index, "dining"), prefer, None)
        if found and any(item["kind"] == "table" for item in found[0]):
            return found[0]
    return []


def _choose(ctx, level, group, alternative, chosen):
    floor, kind = group["floor"], group["kind"]
    base_items = group["baseline"]
    base_score = None
    if base_items:
        base_score = _score(_Room(ctx, level, floor, group["home"], kind), base_items)
    for index in group["cells"]:
        room = _Room(ctx, level, floor, index, kind)
        found = _design(room, alternative["prefer"], chosen.get(group["key"]))
        if not found:
            continue
        items, key = found
        chosen.setdefault(group["key"], key)
        score = _score(room, items)
        if base_score is not None and score + 1e-9 < base_score:
            break
        items = items + _secondary_dining(ctx, level, group, room, items, alternative["prefer"])
        return _Choice(group, items, True, score, base_score)
    choice = _Choice(group, deepcopy(base_items), False, base_score, base_score)
    choice.note = (
        f"{ctx.baseline['floors'][floor]['name']} · {group['name']}: daha iyi bir yerleşim "
        "bulunamadı, temel öneri korundu."
    )
    return choice


def _separate(plan, choices):
    """Designed furniture never collides with anything kept or designed elsewhere."""
    for floor in {choice.group["floor"] for choice in choices}:
        designed = [
            (id(choice), item)
            for choice in choices
            if choice.designed and choice.group["floor"] == floor
            for item in choice.items
            if item["kind"] != "rug"
        ]
        owners = {id(item): id(choice) for choice in choices for item in choice.items}
        for owner, item in designed:
            for other in plan["floors"][floor]["items"]:
                if other["kind"] == "rug" or owners.get(id(other)) == owner:
                    continue
                if other is not item and _overlap(item["rect"], other["rect"]):
                    return False
    return True


def _visited(plan):
    rooms_ = plan["floors"][0]["rooms"]
    steps = plan.get("tour", {}).get("walk", [])
    return {
        rooms_[step["room"]]["kind"]
        for step in steps
        if isinstance(step, dict)
        and type(step.get("room")) is int
        and 0 <= step["room"] < len(rooms_)
    } & autolayout._MAIN_WALK_ROOMS


def _tour_valid(plan, needs_walk):
    if not isinstance(plan.get("tour"), dict):
        return False
    try:
        tour.validate_tour(plan)
        if needs_walk:
            walk.validate_walk(plan)
    except ValueError:
        return False
    return True


def _attach_tour(ctx, plan):
    """Keep the authored tour, or re-plan the walk through the baseline's entrance."""
    if ctx.authored:
        plan["tour"] = deepcopy(ctx.bare["tour"])
        return plan if _tour_valid(plan, ctx.authored_walk) else None
    base = ctx.baseline.get("tour")
    if not isinstance(base, dict):
        plan.pop("tour", None)
        return plan
    needs_walk = "walk" in base
    draft = deepcopy(plan)
    draft.pop("tour", None)
    try:
        suggested = autolayout._suggest_walk(draft)
    except ValueError:
        suggested = draft
    if (
        isinstance(suggested.get("tour"), dict)
        and suggested["tour"].get("entry") == base.get("entry")
        and (not needs_walk or "walk" in suggested["tour"])
        and _visited(suggested) >= _visited(ctx.baseline)
        and _tour_valid(suggested, needs_walk)
    ):
        return suggested
    plan["tour"] = deepcopy(base)
    return plan if _tour_valid(plan, needs_walk) else None


def _rebuild(ctx, plan, choices):
    for floor in ctx.groups:
        items = deepcopy(ctx.kept[floor])
        for choice in choices:
            if choice.group["floor"] == floor:
                items.extend(choice.items)
        plan["floors"][floor]["items"] = items


def _settle(ctx, plan, choices):
    for revert in (False, True):
        if revert:
            crossed = [c for c in choices if c.designed and ctx.crosses_walk(c.group)]
            if not crossed:
                return None
            for choice in crossed:
                name = ctx.baseline["floors"][choice.group["floor"]]["name"]
                choice.revert(
                    f"{name} · {choice.group['name']}: kamera yürüyüşünü korumak için "
                    "temel yerleşime dönüldü."
                )
            _rebuild(ctx, plan, choices)
        try:
            validate(plan)
        except ValueError:
            return None
        if not _separate(plan, choices):
            continue
        result = _attach_tour(ctx, plan)
        if result is not None:
            return result
    return None


def _furnish(ctx, alternative, chosen):
    plan = deepcopy(ctx.baseline)
    choices = []
    for floor, groups in ctx.groups.items():
        level = plan["floors"][floor]
        level["items"] = deepcopy(ctx.kept[floor])
        for group in groups:
            choice = _choose(ctx, level, group, alternative, chosen)
            level["items"].extend(choice.items)
            choices.append(choice)
    if not any(choice.designed for choice in choices):
        return None
    result = _settle(ctx, plan, choices)
    if result is None or not any(choice.designed for choice in choices):
        return None
    validate(result)
    for a, b in zip(result["floors"], ctx.baseline["floors"]):
        if any(a.get(key) != b.get(key) for key in ("walls", "openings", "rooms", "name")):
            return None
    if len(result["floors"]) != len(ctx.baseline["floors"]):
        return None
    tour_data = result.get("tour")
    has_tour = isinstance(tour_data, dict)
    return {
        "id": alternative["id"],
        "title": alternative["title"],
        "summary": alternative["summary"],
        "plan": result,
        "rooms": [choice.report() for choice in choices],
        "review": list(ctx.review) + [choice.note for choice in choices if choice.note],
        "checks": {
            "validate": True,
            "circulation": True,
            "tour": True if has_tour else None,
            "walk": True if has_tour and "walk" in tour_data else None,
        },
        "status": "pending",
        "approvals": {"critic": None, "user": None},
    }


def _all_items(plan):
    return [floor["items"] for floor in plan["floors"]]


def proposals(bare, baseline):
    """Return up to two complete, independently furnished alternatives for review.

    ``bare`` is the traced plan and ``baseline`` is ``autolayout.suggest_layout(bare)``.
    Neither is modified. Each entry holds a validated ``plan`` copy with the same
    walls, openings, rooms and floors as the baseline, per-room ``rooms`` reports,
    Turkish ``review`` notes and ``status: "pending"``. A director must obtain the
    critic's and the user's approval before saving or rendering it. An empty list
    means no alternative improved on the baseline safely.
    """
    validate(bare)
    validate(baseline)
    if not _same_architecture(bare, baseline):
        return []
    if "tour" in bare:
        if baseline.get("tour") != bare["tour"]:
            return []
        if not _tour_valid(bare, isinstance(bare["tour"], dict) and "walk" in bare["tour"]):
            return []
    ctx = _Context(bare, baseline)
    if not ctx.groups:
        return []
    results, chosen = [], {}
    for alternative in _ALTERNATIVES:
        proposal = _furnish(ctx, alternative, chosen)
        if proposal is None:
            continue
        items = _all_items(proposal["plan"])
        if items == _all_items(baseline) or any(
            items == _all_items(other["plan"]) for other in results
        ):
            continue
        results.append(proposal)
    return results
