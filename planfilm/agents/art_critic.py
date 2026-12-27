"""Offline visual critic for traced plans and Blender draft frames.

``assess`` projects every floor of a plan onto its source drawing (``source_box``
and ``px_per_m``) and reviews architecture and furnishing separately so that
alternatives can be ranked. ``review_frames`` inspects rendered draft images.

Architecture findings never depend on furniture, so alternatives of one plan
share an architecture score; furnishing is graded on measurable design factors
(clear door zones, seats facing a focus, sofa table/rug, TV and bed against a
wall, complete table sets, a dining place per kitchen/living cluster, balance and
over-density) rather than item counts.

Both functions are pure, never raise on malformed input, bound their memory
use and return JSON-native dictionaries with Turkish, actionable messages:
``{"score": int, "issues": [str], "review": bool, "metrics": dict}``.
Every finding is a heuristic for human review, not a certainty.
"""

from __future__ import annotations

import base64
import binascii
import io
import math
import re
import struct

import cv2
import numpy as np
from PIL import Image, ImageOps

from planfilm.shared.image import PIXELS

__all__ = ["assess", "review_frames"]

CELL = 0.1  # metres per analysis cell
MAX_GRID = 1600  # cells per side
MAX_BYTES = 48_000_000
SOURCE_SIDE = 2000
FRAME_PIXELS = 16_000_000
FRAME_SIDE = 256
MAX_FRAMES = 24
MAX_SRC = 32_000_000

_DATA = re.compile(r"data:image/(?:png|jpe?g);base64,", re.IGNORECASE)
_NUMBERED = re.compile(r"(?:oda|room|alan|space)\s*\d+")

# key: (area, cap, severe). Order is the reporting priority.
_RULES = {
    "empty": ("arch", 40, True),
    "projection": ("arch", 25, True),
    "approximate": ("arch", 15, True),
    "missing_wall": ("arch", 24, True),
    "unmodeled": ("arch", 18, True),
    "bedroom": ("arch", 24, True),
    "merged": ("arch", 12, True),
    "disjoint": ("arch", 20, True),
    "no_entry": ("arch", 10, True),
    "unreachable": ("arch", 15, True),
    "envelope": ("arch", 15, True),
    "detached": ("arch", 12, True),
    "oblique": ("arch", 6, True),
    "furniture_wall": ("arch", 12, False),
    "unsupported_wall": ("arch", 12, False),
    "partition": ("arch", 12, False),
    "narrow": ("arch", 12, False),
    "sliver": ("arch", 12, False),
    "fragments": ("arch", 9, False),
    "unknown_room": ("arch", 12, False),
    "semantics": ("arch", 9, False),
    "no_living": ("arch", 6, False),
    "no_kitchen": ("arch", 4, False),
    "overlap": ("arch", 9, False),
    "stray_wall": ("arch", 8, False),
    "garage": ("arch", 8, False),
    "source": ("arch", 6, False),
    "unfurnished": ("furn", 40, False),
    "outside": ("furn", 15, True),
    "collision": ("furn", 16, True),
    "blocked": ("furn", 15, True),
    "missing_core": ("furn", 30, False),
    "door_zone": ("furn", 12, False),
    "seating": ("furn", 12, False),
    "dining_set": ("furn", 16, False),
    "placement": ("furn", 10, False),
    "focal": ("furn", 10, False),
    "in_wall": ("furn", 12, False),
    "split": ("furn", 12, False),
    "unreachable_item": ("furn", 10, False),
    "cramped": ("furn", 10, False),
    "overfill": ("furn", 10, False),
    "unfilled": ("furn", 15, False),
    "balance": ("furn", 8, False),
    "garage_items": ("furn", 8, False),
}
# Minimum part area (m²) for a same-named social room to count as an independent unit.
_UNIT_AREA = {"kitchen": 3.5, "dining": 5.0, "living": 9.0}

_HABITABLE = {"living", "dining", "kitchen", "bedroom", "study", "play"}
_NAME_KINDS = (
    (("banyo", "bath", "wc", "tuvalet", "duş"), "bath"),
    (("yatak", "bedroom", "suite", "süit"), "bedroom"),
    (("mutfak", "kitchen"), "kitchen"),
    (("yemek", "dining"), "dining"),
    (("salon", "oturma", "living", "great room"), "living"),
    (("çalışma", "study", "ofis", "office"), "study"),
)
_GARAGE = ("garaj", "garage", "otopark", "carport")
_STORAGE = (
    "depo",
    "kiler",
    "storage",
    "utility",
    "çamaşır",
    "laundry",
    "closet",
    "dolap",
    "giyinme",
    "vestiyer",
    "teknik",
    "kazan",
    "pantry",
    "teras",
    "balkon",
    "veranda",
    "deck",
    "porch",
    "avlu",
    "merdiven",
    "stair",
)
_ENSUITE = ("ebeveyn", "master", "owner", "suite", "süit")
_STACKABLE = {
    ("tv", "cabinet"),
    ("tv", "counter"),
    ("tv", "desk"),
    ("tv", "table"),
    ("plant", "counter"),
    ("plant", "cabinet"),
    ("plant", "table"),
    ("plant", "desk"),
    ("sink", "counter"),
    ("sink", "island"),
}
_TUCKED = {"table", "desk", "island", "counter"}
_ITEM_TR = {
    "sofa": "Kanepe",
    "chair": "Koltuk/sandalye",
    "table": "Masa",
    "coffee": "Sehpa",
    "bed": "Yatak",
    "single": "Tek kişilik yatak",
    "desk": "Çalışma masası",
    "cabinet": "Dolap",
    "counter": "Tezgâh",
    "island": "Ada tezgâh",
    "sink": "Lavabo",
    "toilet": "Klozet",
    "shower": "Duş",
    "tub": "Küvet",
    "plant": "Bitki",
    "rug": "Halı",
    "stairs": "Merdiven",
    "car": "Araç",
    "tv": "TV ünitesi",
}
_SHOT_TR = {
    "plan": "plan girişi",
    "overview": "genel görünüm",
    "exterior": "dış çekim",
    "interior": "iç mekân",
    "blank": "boş kare",
}


# --------------------------------------------------------------------------- helpers


def _finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def _vec(values, size, limit=1000.0):
    return (
        isinstance(values, (list, tuple))
        and len(values) == size
        and all(_finite(v) and abs(v) <= limit for v in values)
    )


def _fmt(value, digits=1):
    return f"{value:.{digits}f}".replace(".", ",")


def _pct(value):
    return f"%{int(round(100 * max(0.0, min(1.0, value))))}"


def _disk(radius_cells):
    size = 2 * max(0, int(radius_cells)) + 1
    return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))


def _json(value):
    """Convert numpy scalars and tuples recursively into JSON-native values."""
    if isinstance(value, dict):
        return {str(k): _json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json(v) for v in value]
    if isinstance(value, (bool, np.bool_)):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        value = float(value)
        return round(value, 4) if math.isfinite(value) else None
    if value is None or isinstance(value, str):
        return value
    return str(value)


def _decode(raw, max_side, max_pixels):
    """Return ``(rgb uint8 array, scale)`` for a bounded PNG/JPEG, else ``None``."""
    if isinstance(raw, memoryview):
        raw = raw.tobytes()
    if not isinstance(raw, (bytes, bytearray)) or not 24 <= len(raw) <= MAX_BYTES:
        return None
    try:
        with Image.open(io.BytesIO(bytes(raw)), formats=("PNG", "JPEG")) as source:
            width, height = source.size
            if width < 8 or height < 8 or width * height > max_pixels:
                return None
            orientation = source.getexif().get(0x0112, 1)
            oriented = height if orientation in (5, 6, 7, 8) else width
            if source.format == "JPEG":
                source.draft("RGB", (max_side, max_side))
            image = ImageOps.exif_transpose(source)
            if "A" in image.getbands() or "transparency" in image.info:
                rgba = image.convert("RGBA")
                image = Image.new("RGB", rgba.size, "white")
                image.paste(rgba, mask=rgba.getchannel("A"))
            else:
                image = image.convert("RGB")
            factor = min(1.0, max_side / max(image.size))
            if factor < 1:
                image = image.resize(
                    (max(1, round(image.width * factor)), max(1, round(image.height * factor))),
                    Image.Resampling.BILINEAR,
                    reducing_gap=2.0,
                )
            rgb = np.array(image, dtype=np.uint8)
    except (
        OSError,
        SyntaxError,
        ValueError,
        TypeError,
        struct.error,
        EOFError,
        MemoryError,
        Image.DecompressionBombError,
    ):
        return None
    if rgb.ndim != 3 or rgb.shape[2] != 3 or min(rgb.shape[:2]) < 4:
        return None
    return rgb, rgb.shape[1] / max(1, oriented)


class _Ledger:
    """Capped penalties per finding type, split into architecture and furnishing."""

    def __init__(self):
        self.spent = {}
        self.notes = {}

    def add(self, key, penalty, message):
        cap = _RULES[key][1]
        self.spent[key] = min(cap, self.spent.get(key, 0.0) + max(0.0, float(penalty)))
        notes = self.notes.setdefault(key, [])
        if message not in notes:
            notes.append(message)

    def score(self, area):
        return int(
            round(max(0.0, 100.0 - sum(v for k, v in self.spent.items() if _RULES[k][0] == area)))
        )

    def severe(self):
        return any(v > 0 and _RULES[k][2] for k, v in self.spent.items())

    def issues(self, per_key=3, limit=40):
        out = []
        for key in _RULES:
            notes = self.notes.get(key, [])
            shown = notes[:per_key]
            if len(notes) > per_key:
                shown[-1] = shown[-1] + f" (+{len(notes) - per_key} benzer bulgu)"
            out.extend(shown)
        return out[:limit]


# --------------------------------------------------------------------------- plan model


class _Grid:
    """Metric raster whose cell centres decide coverage of plan rectangles."""

    def __init__(self, x0, y0, x1, y1):
        span = max(x1 - x0, y1 - y0, CELL)
        self.c = max(CELL, span / MAX_GRID)
        self.x0, self.y0 = x0, y0
        self.w = max(1, int(math.ceil((x1 - x0) / self.c)))
        self.h = max(1, int(math.ceil((y1 - y0) / self.c)))

    def _span(self, lo, hi, origin, size):
        a = int(math.ceil((lo - origin) / self.c - 0.5))
        b = int(math.ceil((hi - origin) / self.c - 0.5))
        return max(0, a), min(size, b)

    def rect(self, rect):
        x, y, w, h = rect
        c0, c1 = self._span(x, x + w, self.x0, self.w)
        r0, r1 = self._span(y, y + h, self.y0, self.h)
        return r0, r1, c0, c1

    def cell(self, x, y):
        j = int(math.floor((x - self.x0) / self.c))
        i = int(math.floor((y - self.y0) / self.c))
        return (i, j) if 0 <= i < self.h and 0 <= j < self.w else None

    def centre(self, i, j):
        return self.x0 + (j + 0.5) * self.c, self.y0 + (i + 0.5) * self.c

    def point(self, x, y):
        """Sub-cell drawing coordinates scaled for ``cv2`` shift=4."""
        return (
            int(round(((x - self.x0) / self.c - 0.5) * 16)),
            int(round(((y - self.y0) / self.c - 0.5) * 16)),
        )


def _parts(floor):
    def listed(key, limit):
        value = floor.get(key)
        return value[:limit] if isinstance(value, list) else []

    walls = []
    for wall in listed("walls", 600):
        ok = _vec(wall, 5) and 0 < wall[4] <= 5 and math.dist(wall[:2], wall[2:4]) >= 0.01
        walls.append([float(v) for v in wall] if ok else None)
    rooms, items, openings = [], [], []
    for room in listed("rooms", 400):
        if isinstance(room, dict) and _vec(room.get("rect"), 4) and min(room["rect"][2:]) > 0:
            name = room.get("name")
            name = name.strip() if isinstance(name, str) and name.strip() else "Oda"
            kind = room.get("kind") if isinstance(room.get("kind"), str) else "other"
            rooms.append(
                {"name": name[:60], "kind": kind, "rect": [float(v) for v in room["rect"]]}
            )
    for item in listed("items", 500):
        if isinstance(item, dict) and _vec(item.get("rect"), 4) and min(item["rect"][2:]) > 0:
            kind = item.get("kind") if isinstance(item.get("kind"), str) else "other"
            items.append({"kind": kind, "rect": [float(v) for v in item["rect"]]})
    for index, opening in enumerate(listed("openings", 800)):
        if not isinstance(opening, dict) or opening.get("kind") not in (
            "door",
            "window",
            "passage",
        ):
            continue
        ix = opening.get("wall")
        if type(ix) is not int or not 0 <= ix < len(walls) or walls[ix] is None:
            continue
        width, offset = opening.get("width"), opening.get("offset")
        if _finite(width) and width > 0 and _finite(offset):
            openings.append(
                (
                    index,
                    {
                        "kind": opening["kind"],
                        "wall": ix,
                        "width": float(width),
                        "offset": float(offset),
                    },
                )
            )
    return walls, rooms, items, openings


def _bounds(wall_list, rooms, items, floor):
    xs, ys = [], []
    for _, w in wall_list:
        xs += [w[0], w[2]]
        ys += [w[1], w[3]]
    # Items are deliberately excluded so the raster (and thus every architecture
    # finding) is identical for the bare plan and all furnishing alternatives.
    for entry in rooms:
        x, y, w, h = entry["rect"]
        xs += [x, x + w]
        ys += [y, y + h]
    box, ppm = floor.get("source_box"), floor.get("px_per_m")
    if _vec(box, 4, 1e6) and _finite(ppm) and ppm > 0 and box[2] > 0 and box[3] > 0:
        xs += [0.0, min(500.0, box[2] / ppm)]
        ys += [0.0, min(500.0, box[3] / ppm)]
    pad = 1.5
    return min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad


def _implied(name):
    text = name.casefold()
    return {kind for words, kind in _NAME_KINDS if any(w in text for w in words)}


def _is_garage(region):
    return any(w in region["key"][0] for w in _GARAGE)


def _regions(grid, rooms):
    rm = np.full((grid.h, grid.w), -1, np.int32)
    cover = np.zeros((grid.h, grid.w), np.uint16)
    keyed = {}
    for room in rooms:
        keyed.setdefault((room["name"].casefold(), room["kind"]), []).append(room)
    regions, groups = [], {}
    for key, members in keyed.items():
        mask = np.zeros((grid.h, grid.w), np.uint8)
        for room in members:
            r0, r1, c0, c1 = grid.rect(room["rect"])
            if r1 > r0 and c1 > c0:
                mask[r0:r1, c0:c1] = 1
        cover += mask
        count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=4)
        ids = []
        for lab in range(1, count):
            x, y, w, h, cells = (int(v) for v in stats[lab])
            comp = labels[y : y + h, x : x + w] == lab
            rid = len(regions)
            rm[y : y + h, x : x + w][comp] = rid
            dt = cv2.distanceTransform(np.pad(comp.astype(np.uint8), 1), cv2.DIST_L2, 5)
            regions.append(
                {
                    "id": rid,
                    "name": members[0]["name"],
                    "kind": key[1],
                    "key": key,
                    "area": cells * grid.c**2,
                    "bbox": (y, y + h, x, x + w),
                    "fill": cells / float(w * h),
                    "width": max(grid.c, (2 * float(dt.max()) - 1) * grid.c),
                }
            )
            ids.append(rid)
        groups[key] = ids
    overlap = float((cover >= 2).sum()) * grid.c**2
    return rm, regions, groups, overlap


def _region_at(rm, grid, x, y):
    cell = grid.cell(x, y)
    return -1 if cell is None else int(rm[cell])


def _nearby_region(rm, grid, x, y, radius):
    i = int(math.floor((y - grid.y0) / grid.c))
    j = int(math.floor((x - grid.x0) / grid.c))
    if 0 <= i < grid.h and 0 <= j < grid.w and rm[i, j] >= 0:
        return int(rm[i, j])
    r = int(math.ceil(radius / grid.c))
    if i + r < 0 or j + r < 0 or i - r >= grid.h or j - r >= grid.w:
        return -1
    window = rm[max(0, i - r) : i + r + 1, max(0, j - r) : j + r + 1]
    values = window[window >= 0]
    return int(np.bincount(values).argmax()) if values.size else -1


def _wall_mask(grid, wall_list):
    mask = np.zeros((grid.h, grid.w), np.uint8)
    for _, w in wall_list:
        thickness = max(1, int(round(w[4] / grid.c)))
        cv2.line(mask, grid.point(w[0], w[1]), grid.point(w[2], w[3]), 1, thickness, cv2.LINE_8, 4)
    return mask


def _pairs(rm, near):
    """Shared boundary length (cells) per region pair: all, and without a wall."""
    total, open_ = {}, {}
    shifts = (
        (rm[:-1, :], rm[1:, :], near[:-1, :], near[1:, :]),
        (rm[:, :-1], rm[:, 1:], near[:, :-1], near[:, 1:]),
    )
    for a, b, na, nb in shifts:
        sel = (a != b) & (a >= 0) & (b >= 0)
        if not sel.any():
            continue
        av, bv = a[sel].astype(np.int64), b[sel].astype(np.int64)
        codes = np.minimum(av, bv) * 1_000_000 + np.maximum(av, bv)
        covered = (na[sel] > 0) | (nb[sel] > 0)
        for target, chosen in ((total, codes), (open_, codes[~covered])):
            values, counts = np.unique(chosen, return_counts=True)
            for code, n in zip(values.tolist(), counts.tolist()):
                pair = (code // 1_000_000, code % 1_000_000)
                target[pair] = target.get(pair, 0) + n
    return total, open_


def _seg_dist(px, py, arr):
    ax, ay, bx, by = arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]
    dx, dy = bx - ax, by - ay
    l2 = np.maximum(dx * dx + dy * dy, 1e-12)
    t = np.clip(((px - ax) * dx + (py - ay) * dy) / l2, 0.0, 1.0)
    return np.hypot(ax + t * dx - px, ay + t * dy - py)


def _wall_sides(w, grid, rm):
    x1, y1, x2, y2, t = w
    length = math.hypot(x2 - x1, y2 - y1)
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    nx, ny = -uy, ux
    near_l, near_r, far = set(), set(), set()
    for f in (0.25, 0.5, 0.75):
        px, py = x1 + ux * length * f, y1 + uy * length * f
        for d in (t / 2 + 0.2, t / 2 + 0.5):
            a = _region_at(rm, grid, px + nx * d, py + ny * d)
            b = _region_at(rm, grid, px - nx * d, py - ny * d)
            if d < t / 2 + 0.3:
                if a >= 0:
                    near_l.add(a)
                if b >= 0:
                    near_r.add(b)
            far |= {v for v in (a, b) if v >= 0}
    return near_l, near_r, far


def _doors(grid, rm, walls, openings):
    doors = []
    for index, o in openings:
        x1, y1, x2, y2, t = walls[o["wall"]]
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        nx, ny = -uy, ux
        offset = min(max(o["offset"], 0.0), length)
        cx, cy = x1 + ux * offset, y1 + uy * offset
        sides = []
        for sign in (1, -1):
            rid = -1
            for d in (t / 2 + 0.25, t / 2 + 0.5, t / 2 + 0.8):
                rid = _region_at(rm, grid, cx + sign * nx * d, cy + sign * ny * d)
                if rid >= 0:
                    break
            d = t / 2 + 0.45
            sides.append((rid, (cx + sign * nx * d, cy + sign * ny * d)))
        doors.append(
            {
                "index": index,
                "kind": o["kind"],
                "width": o["width"],
                "wall": o["wall"],
                "sides": sides,
            }
        )
    return doors


# --------------------------------------------------------------------------- plan checks


def _separate_units(grid, rm, parts, wall_mask, kind):
    """True when same-named social parts are complete rooms split by walls or distance.

    Each part must be a usable room of similar size; any pair closer than 0.6 m
    must be separated mainly by modelled wall, not by an open gap or a sliver.
    """
    minimum = _UNIT_AREA.get(kind)
    if minimum is None or len(parts) > 4:
        return False
    areas = [p["area"] for p in parts]
    if min(areas) < minimum or min(areas) < 0.35 * max(areas):
        return False
    if any(p["width"] < 1.4 for p in parts):
        return False
    reach = int(math.ceil(0.6 / grid.c))
    pad = reach + 2
    r0 = max(0, min(p["bbox"][0] for p in parts) - pad)
    r1 = min(grid.h, max(p["bbox"][1] for p in parts) + pad)
    c0 = max(0, min(p["bbox"][2] for p in parts) - pad)
    c1 = min(grid.w, max(p["bbox"][3] for p in parts) + pad)
    sub = rm[r0:r1, c0:c1]
    walls = cv2.dilate(wall_mask[r0:r1, c0:c1], np.ones((3, 3), np.uint8)) > 0
    masks = [sub == p["id"] for p in parts]
    grown = [cv2.dilate(mk.astype(np.uint8), _disk(reach)) > 0 for mk in masks]
    for a in range(len(parts)):
        for b in range(a + 1, len(parts)):
            between = grown[a] & grown[b] & ~masks[a] & ~masks[b]
            if between.any() and float(walls[between].mean()) < 0.5:
                return False
            if not between.any() and (grown[a] & masks[b]).any():
                return False
    return True


def _room_checks(
    label,
    grid,
    rm,
    regions,
    groups,
    rooms,
    overlap,
    total_pairs,
    open_pairs,
    ledger,
    m,
    wall_mask=None,
):
    if wall_mask is None:
        wall_mask = np.zeros(rm.shape, np.uint8)
    slivers = sum(
        1 for r in rooms if min(r["rect"][2:]) < 0.45 and r["kind"] not in ("closet", "stairs")
    )
    ratio = slivers / max(1, len(rooms))
    m["sliver_rects"] = slivers
    if slivers >= 6 and ratio >= 0.3:
        ledger.add(
            "sliver",
            4 + 10 * ratio,
            f"{label} · Odalar {slivers} ince şerit parçadan oluşuyor ({_pct(ratio)}); eğik veya "
            "düzensiz sınırları sadeleştirip her odayı tek parça çizin.",
        )
    if overlap >= 0.5:
        ledger.add(
            "overlap",
            3,
            f"{label} · Farklı odalar yaklaşık {_fmt(overlap)} m² üst üste biniyor; "
            "oda sınırlarını düzeltin.",
        )

    disjoint = units = 0
    for key, ids in groups.items():
        parts = [regions[i] for i in ids if regions[i]["area"] >= 0.04]
        if len(parts) < 2:
            continue
        name, kind = parts[0]["name"], key[1]
        largest = max(p["area"] for p in parts)
        numbered = _NUMBERED.fullmatch(key[0])
        if not numbered and _separate_units(grid, rm, parts, wall_mask, kind):
            # e.g. a mirrored duplex: two complete kitchens behind a party wall.
            units += 1
            continue
        if numbered or kind in ("living", "kitchen", "dining"):
            disjoint += 1
            ledger.add(
                "disjoint",
                5,
                f"{label} · {name} birbirinden kopuk {len(parts)} parçadan oluşuyor; parçaları "
                "birleştirin veya ayrı odalar olarak adlandırın.",
            )
        elif kind in ("bedroom", "bath", "study", "play"):
            small = [p for p in parts if p["area"] < max(1.5, 0.15 * largest)]
            if small:
                ledger.add(
                    "fragments",
                    3,
                    f"{label} · {name} için {len(small)} küçük kopuk parça var "
                    f"({_fmt(sum(p['area'] for p in small))} m²); bunları komşu odaya katın.",
                )
    m["disjoint_groups"] = disjoint
    m["separate_units"] = units

    reported = set()
    for key, ids in groups.items():
        name = regions[ids[0]]["name"] if ids else key[0]
        implied = _implied(key[0])
        strong = implied & {"bedroom", "bath", "kitchen", "living", "dining"}
        social = {"living", "dining", "kitchen"}
        if strong and key[1] not in implied and not (key[1] in social and strong <= social):
            ledger.add(
                "semantics",
                3,
                f"{label} · {name} adı ile oda türü ({key[1]}) uyuşmuyor; türü düzeltin.",
            )
        if any(w in key[0] for w in _GARAGE) and key[1] in _HABITABLE:
            ledger.add(
                "semantics",
                3,
                f"{label} · {name} yaşam alanı olarak işaretlenmiş; garajı 'other' türüne alın.",
            )

    for r in regions:
        kind, name, area = r["kind"], r["name"], r["area"]
        if area >= 0.8 and r["width"] < 0.8 and kind not in ("hall", "closet", "stairs", "terrace"):
            ledger.add(
                "narrow",
                4,
                f"{label} · {name} yalnızca {_fmt(r['width'], 2)} m genişliğinde "
                f"({_fmt(area)} m²); kullanılabilir bir oda değil. Komşu odayla birleştirin "
                "veya tezgâh/dolap alanı olarak düzenleyin.",
            )
        text = r["key"][0]
        if (
            kind == "other"
            and not _implied(text)
            and not any(w in text for w in _GARAGE + _STORAGE)
            and area >= 7.0
            and r["width"] >= 1.8
            and r["key"] not in reported
        ):
            reported.add(r["key"])
            ledger.add(
                "unknown_room",
                4,
                f"{label} · {name} ({_fmt(area)} m²) türü belirsiz; çizimdeki adına göre yatak "
                "odası, çalışma odası veya depo olarak işaretleyin.",
            )
        if kind == "bedroom" and area > 28 and r["fill"] < 0.65:
            ledger.add(
                "merged",
                6,
                f"{label} · {name} ({_fmt(area)} m²) büyük ve düzensiz; birden fazla yatak odası "
                "birleşmiş olabilir. Ara duvarları ve kapıları ekleyin.",
            )

    bedroom_ids = [r["id"] for r in regions if r["kind"] == "bedroom" and r["area"] >= 3.0]
    bed_mask = np.isin(rm, bedroom_ids) if bedroom_ids else None
    pad = int(math.ceil(1.0 / grid.c))
    seen = set()
    for r in regions:
        if r["kind"] != "bath" or r["area"] < 1.0 or r["key"] in seen:
            continue
        if not any(w in r["key"][0] for w in _ENSUITE):
            continue
        seen.add(r["key"])
        r0, r1, c0, c1 = r["bbox"]
        r0, c0 = max(0, r0 - pad), max(0, c0 - pad)
        r1, c1 = min(grid.h, r1 + pad), min(grid.w, c1 + pad)
        comp = (rm[r0:r1, c0:c1] == r["id"]).astype(np.uint8)
        grown = cv2.dilate(comp, _disk(pad)) > 0
        if bed_mask is None or not (grown & bed_mask[r0:r1, c0:c1]).any():
            ledger.add(
                "bedroom",
                8,
                f"{label} · {r['name']} bitişiğinde yatak odası yok; ebeveyn yatak odası eksik "
                "veya başka türde işaretlenmiş olabilir. Çizimle karşılaştırıp yatak odasını ekleyin.",
            )

    kinds = {r["id"]: r for r in regions}
    partitions, widest = 0, 0.0
    for (a, b), cells in open_pairs.items():
        ra, rb = kinds[a], kinds[b]
        length = cells * grid.c
        if length < 1.0 or ra["key"] == rb["key"]:
            continue
        if not ({ra["kind"], rb["kind"]} & {"bedroom", "bath"}):
            continue
        if "closet" in (ra["kind"], rb["kind"]) or ra["area"] < 1.0 or rb["area"] < 1.0:
            continue
        partitions += 1
        widest = max(widest, length)
        ledger.add(
            "partition",
            4,
            f"{label} · {ra['name']} ile {rb['name']} arasında {_fmt(length)} m duvarsız sınır "
            "var; ara duvarı ve kapıyı ekleyin.",
        )
    m["open_private_edges"] = partitions
    m["open_private_m"] = widest


def _wall_checks(label, grid, rm, regions, wall_list, ledger, m):
    m.update(detached_walls=0, dangling_walls=0, stray_walls=0)
    if not wall_list:
        return
    arr = np.array([w for _, w in wall_list], dtype=np.float64)
    median = float(np.median(arr[:, 4]))
    free = []
    for k, (_, w) in enumerate(wall_list):
        ends = 0
        tol = np.maximum(0.12, (w[4] + arr[:, 4]) / 2 + 0.06)
        for px, py in ((w[0], w[1]), (w[2], w[3])):
            d = _seg_dist(px, py, arr)
            d[k] = np.inf
            ends += int(not (d <= tol).any())
        free.append(ends)
    names = {r["id"]: r["name"] for r in regions}
    outside = 0
    for k, (i, w) in enumerate(wall_list):
        length = math.dist(w[:2], w[2:4])
        near_l, near_r, far = _wall_sides(w, grid, rm)
        inside = near_l == near_r and len(near_l) == 1
        where = names[next(iter(near_l))] if inside else None
        if free[k] == 2 and length >= 0.3:
            m["detached_walls"] += 1
            place = f", {where} içinde" if where else ""
            ledger.add(
                "detached",
                4,
                f"{label} · Duvar {i + 1} ({_fmt(length)} m{place}) hiçbir duvara bağlı değil; "
                "silin veya komşu duvara bağlayın.",
            )
        elif free[k] == 1:
            m["dangling_walls"] += 1
        if free[k] and inside and w[4] >= max(0.18, 2.2 * median):
            ledger.add(
                "furniture_wall",
                6,
                f"{label} · Duvar {i + 1} ({where} içinde) diğer duvarlardan çok kalın ve boşta "
                "bitiyor; mobilya veya tezgâh çizgisi olabilir, silin.",
            )
        elif not free[k] and inside and length >= 1.5:
            m["stray_walls"] += 1
            ledger.add(
                "stray_wall",
                3,
                f"{label} · Duvar {i + 1} {where} alanını bölüyor ama oda tek parça; odayı ikiye "
                "ayırın veya duvarı kaldırın.",
            )
        if not far and length >= 0.8:
            outside += 1
    if outside:
        m["stray_walls"] += outside
        ledger.add(
            "stray_wall",
            2 * outside,
            f"{label} · {outside} duvar hiçbir odaya komşu değil; eksik odayı ekleyin veya "
            "fazla duvarı silin.",
        )


def _envelope(label, grid, rm, regions, wall_mask, ledger, m):
    if not regions:
        return
    terrace = np.array([r["kind"] == "terrace" for r in regions] + [True])
    union = ((rm >= 0) & ~terrace[np.where(rm >= 0, rm, len(regions))]).astype(np.uint8)
    boundary = (union > 0) & (cv2.erode(union, np.ones((3, 3), np.uint8)) == 0)
    total = int(boundary.sum())
    if not total:
        return
    near = cv2.dilate(wall_mask, _disk(int(math.ceil(0.35 / grid.c)))) > 0
    coverage = float((boundary & near).sum()) / total
    m["envelope_coverage"] = coverage
    if coverage < 0.85:
        ledger.add(
            "envelope",
            min(15.0, 50 * (0.9 - coverage)),
            f"{label} · Oda sınırlarının {_pct(1 - coverage)} kadarında duvar yok; eksik dış "
            "duvarları ve zemindeki boşlukları tamamlayın.",
        )


def _walk_entry(grid, rm, door, tour):
    """Region where the authored entrance walk arrives, if it is near the entry door.

    The tour's arrival point (last ``path`` point, else the first ``walk`` eye) is
    positive evidence only when it lies within 2.5 m of the entry door and inside,
    or within 0.5 m of, a modelled room.
    """
    points = []
    path = tour.get("path")
    if isinstance(path, list) and path and isinstance(path[-1], (list, tuple)):
        points.append(path[-1])
    walk = tour.get("walk")
    if isinstance(walk, list) and walk and isinstance(walk[0], dict):
        points.append(walk[0].get("eye"))
    (_, p), (_, q) = door["sides"]
    cx, cy = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
    for point in points:
        if not isinstance(point, (list, tuple)) or len(point) < 2:
            continue
        if not _vec(list(point[:2]), 2):
            continue
        x, y = float(point[0]), float(point[1])
        if math.hypot(x - cx, y - cy) > 2.5:
            continue
        rid = _nearby_region(rm, grid, x, y, 0.5)
        if rid >= 0:
            return rid
    return -1


def _reach(label, index, grid, rm, regions, doors, open_pairs, items, tour, ledger, m):
    m["unreachable_rooms"] = 0
    if not regions:
        return
    adj = {r["id"]: set() for r in regions}
    for (a, b), cells in open_pairs.items():
        if cells * grid.c >= 0.6:
            adj[a].add(b)
            adj[b].add(a)
    outside, entry_ids = set(), set()
    entry = tour.get("entry") if index == 0 and isinstance(tour, dict) else None
    entry_door = None
    for door in doors:
        if door["kind"] == "window":
            continue
        (a, _), (b, _) = door["sides"]
        if a >= 0 and b >= 0 and a != b:
            adj[a].add(b)
            adj[b].add(a)
        elif (a >= 0) != (b >= 0):
            outside.add(max(a, b))
        if type(entry) is int and door["index"] == entry:
            entry_door = door
            entry_ids |= {v for v in (a, b) if v >= 0}
    if index == 0:
        m["entry_evidence"] = "door" if entry_ids else None
        if not entry_ids and entry_door is not None:
            rid = _walk_entry(grid, rm, entry_door, tour)
            if rid >= 0:
                entry_ids.add(rid)
                m["entry_evidence"] = "walk"
        if not entry_ids and outside:
            m["entry_evidence"] = "outside"
        seeds = entry_ids or outside
        if not seeds:
            if any(r["kind"] in _HABITABLE for r in regions):
                ledger.add(
                    "no_entry",
                    10,
                    f"{label} · Dışarıya açılan kapı bulunamadı; giriş kapısını dış duvara ekleyin.",
                )
            return
    else:
        seeds = {r["id"] for r in regions if r["kind"] == "stairs"}
        for item in items:
            if item["kind"] == "stairs":
                x, y, w, h = item["rect"]
                rid = _region_at(rm, grid, x + w / 2, y + h / 2)
                if rid >= 0:
                    seeds.add(rid)
        if not seeds:
            return
    seen, stack = set(seeds), list(seeds)
    while stack:
        for nxt in adj[stack.pop()]:
            if nxt not in seen:
                seen.add(nxt)
                stack.append(nxt)
    for r in regions:
        if (
            r["id"] in seen
            or r["id"] in outside
            or r["area"] < 1.5
            or r["kind"] in ("closet", "terrace")
            or _is_garage(r)
        ):
            continue
        m["unreachable_rooms"] += 1
        ledger.add(
            "unreachable",
            5,
            f"{label} · {r['name']} ({_fmt(r['area'])} m²) girişten ulaşılamıyor; kapı veya "
            "geçiş ekleyin.",
        )


def _garage(label, regions, doors, ledger):
    garages = [r for r in regions if _is_garage(r) and r["area"] >= 6]
    if not garages:
        return
    ids = {r["id"] for r in garages}
    wide = any(
        door["kind"] != "window"
        and door["width"] >= 2.1
        and any(rid in ids for rid, _ in door["sides"])
        for door in doors
    )
    if not wide:
        ledger.add(
            "garage",
            4,
            f"{label} · {garages[0]['name']} için en az 2,1 m genişliğinde araç kapısı yok; "
            "garaj kapısını ekleyin.",
        )


def _furniture(label, grid, rm, regions, items, wall_mask, doors, ledger, m):
    m.update(
        items_outside=0,
        items_in_walls=0,
        collisions=0,
        blocked_doors=0,
        split_rooms=0,
        unfilled_rooms=0,
    )
    if not items or not regions:
        return
    c = grid.c
    solid = np.zeros_like(wall_mask)
    every = np.zeros_like(wall_mask)
    placed = []
    by_region = {}
    for k, item in enumerate(items):
        x, y, w, h = item["rect"]
        r0, r1, c0, c1 = grid.rect(item["rect"])
        if r1 <= r0 or c1 <= c0:
            cell = grid.cell(x + w / 2, y + h / 2)
            if cell is None:
                r0 = r1 = c0 = c1 = 0
            else:
                r0, c0 = cell
                r1, c1 = r0 + 1, c0 + 1
        sub = rm[r0:r1, c0:c1]
        inside = sub >= 0
        frac = float(inside.mean()) if sub.size else 0.0
        rid = int(np.bincount(sub[inside]).argmax()) if inside.any() else -1
        placed.append((item, (r0, r1, c0, c1), rid))
        by_region.setdefault(rid, []).append(k)
        if sub.size:
            every[r0:r1, c0:c1] = 1
            if item["kind"] != "rug":
                solid[r0:r1, c0:c1] = 1
        name = _ITEM_TR.get(item["kind"], item["kind"])
        if frac < 0.6 and item["kind"] != "car":
            m["items_outside"] += 1
            ledger.add(
                "outside",
                5,
                f"{label} · {name} oda sınırlarının dışında kalıyor; eşyayı bir odanın içine taşıyın.",
            )
        if item["kind"] != "stairs":
            e = min(0.06, w / 4, h / 4)
            s0, s1, t0, t1 = grid.rect([x + e, y + e, w - 2 * e, h - 2 * e])
            cells = max(0, s1 - s0) * max(0, t1 - t0)
            hits = int(wall_mask[s0:s1, t0:t1].sum()) if cells else 0
            limit = 0.25 if item["kind"] == "rug" else 0.12
            if cells and hits >= max(2, limit * cells):
                m["items_in_walls"] += 1
                where = f" ({regions[rid]['name']})" if rid >= 0 else ""
                ledger.add(
                    "in_wall",
                    4,
                    f"{label} · {name}{where} duvarın içine taşıyor; eşyayı duvardan uzaklaştırın.",
                )

    for a in range(len(items)):
        ka, ra = items[a]["kind"], items[a]["rect"]
        if ka == "rug":
            continue
        for b in range(a + 1, len(items)):
            kb, rb = items[b]["kind"], items[b]["rect"]
            if kb == "rug" or (ka, kb) in _STACKABLE or (kb, ka) in _STACKABLE:
                continue
            ox = min(ra[0] + ra[2], rb[0] + rb[2]) - max(ra[0], rb[0])
            oy = min(ra[1] + ra[3], rb[1] + rb[3]) - max(ra[1], rb[1])
            if ox <= 0 or oy <= 0:
                continue
            overlap = ox * oy
            small = min(ra[2] * ra[3], rb[2] * rb[3])
            if overlap < 0.03 or overlap < 0.1 * small:
                continue
            if "chair" in (ka, kb) and ({ka, kb} & _TUCKED):
                chair = ra if ka == "chair" else rb
                if overlap <= 0.45 * chair[2] * chair[3]:
                    continue
            m["collisions"] += 1
            ledger.add(
                "collision",
                4,
                f"{label} · {_ITEM_TR.get(ka, ka)} ile {_ITEM_TR.get(kb, kb).lower()} üst üste "
                f"biniyor ({_fmt(overlap, 2)} m²); birini kaydırın.",
            )

    approaches = {}
    for door in doors:
        if door["kind"] == "window":
            continue
        for rid, point in door["sides"]:
            if rid >= 0:
                approaches.setdefault(rid, []).append(point)

    pad = 2
    for r in regions:
        ks = [k for k in by_region.get(r["id"], []) if items[k]["kind"] != "rug"]
        # A stair fills its own room; where it stands was checked when it was laid.
        if not ks or (r["kind"] == "stairs" and all(items[k]["kind"] == "stairs" for k in ks)):
            continue
        r0, r1, c0, c1 = r["bbox"]
        r0, c0 = max(0, r0 - pad), max(0, c0 - pad)
        r1, c1 = min(grid.h, r1 + pad), min(grid.w, c1 + pad)
        region = rm[r0:r1, c0:c1] == r["id"]
        free = region & (solid[r0:r1, c0:c1] == 0) & (wall_mask[r0:r1, c0:c1] == 0)
        dt = cv2.distanceTransform(free.astype(np.uint8), cv2.DIST_L2, 5) * c
        need = 0.25 if r["kind"] in ("bath", "closet", "hall") else 0.28
        clear = (dt >= need).astype(np.uint8)
        _, labels = cv2.connectedComponents(clear, connectivity=8)
        name = r["name"]
        reach = set()
        reach_r = int(math.ceil(0.4 / c))
        near_r = int(math.ceil(1.0 / c))
        for x, y in approaches.get(r["id"], []):
            i = int(math.floor((y - grid.y0) / c)) - r0
            j = int(math.floor((x - grid.x0) / c)) - c0
            if not (0 <= i < region.shape[0] and 0 <= j < region.shape[1]):
                continue
            window = labels[
                max(0, i - reach_r) : i + reach_r + 1, max(0, j - reach_r) : j + reach_r + 1
            ]
            found = window[window > 0]
            if found.size:
                reach.add(int(np.bincount(found).argmax()))
                continue
            crowd = solid[r0:r1, c0:c1][
                max(0, i - near_r) : i + near_r + 1, max(0, j - near_r) : j + near_r + 1
            ]
            if crowd.any():
                m["blocked_doors"] += 1
                ledger.add(
                    "blocked",
                    5,
                    f"{label} · {name} kapısının önü eşyayla kapalı; kapı önünde en az 60 cm "
                    "geçiş bırakın.",
                )
        if len(reach) >= 2:
            m["split_rooms"] += 1
            ledger.add(
                "split",
                5,
                f"{label} · {name} içindeki eşyalar kapılar arasındaki geçişi kesiyor; 60 cm "
                "genişliğinde bir yol açın.",
            )
        if not reach and clear.any():
            sizes = np.bincount(labels[labels > 0])
            reach = {int(sizes.argmax())} if sizes.size else set()
        reachable = np.isin(labels, list(reach)) if reach else np.zeros_like(region)
        area = max(1, int(region.sum()))
        if r["area"] >= 6 and clear.sum() / area < 0.12:
            ledger.add(
                "cramped",
                5,
                f"{label} · {name} çok sıkışık; kullanılabilir boş alan {_pct(clear.sum() / area)}. "
                "Eşya sayısını veya boyutunu azaltın.",
            )
        ring = int(math.ceil(0.55 / c))
        for k in ks:
            item, (s0, s1, t0, t1), _ = placed[k]
            if item["kind"] in ("plant", "tv", "stairs", "car") or s1 <= s0 or t1 <= t0:
                continue
            mask = np.zeros(region.shape, np.uint8)
            mask[max(0, s0 - r0) : max(0, s1 - r0), max(0, t0 - c0) : max(0, t1 - c0)] = 1
            if not mask.any():
                continue
            grown = cv2.dilate(mask, _disk(ring)) > 0
            if not (grown & reachable).any():
                ledger.add(
                    "unreachable_item",
                    3,
                    f"{label} · {name} içindeki {_ITEM_TR.get(item['kind'], item['kind']).lower()} "
                    "kullanılamıyor; etrafında geçiş yok.",
                )
        if r["kind"] in ("living", "bedroom", "dining", "study", "play") and r["area"] >= 14:
            open_floor = region & (every[r0:r1, c0:c1] == 0) & (wall_mask[r0:r1, c0:c1] == 0)
            radius = (
                float(cv2.distanceTransform(open_floor.astype(np.uint8), cv2.DIST_L2, 5).max()) * c
            )
            footprint = sum(items[k]["rect"][2] * items[k]["rect"][3] for k in ks) / r["area"]
            if radius >= 1.4 and footprint < 0.2:
                m["unfilled_rooms"] += 1
                # Graded: a larger empty disc and a lower fill cost more.
                ledger.add(
                    "unfilled",
                    min(8.0, 2.0 + 3.0 * (radius - 1.4) + 15.0 * (0.2 - footprint)),
                    f"{label} · {name} içinde yaklaşık {_fmt(2 * radius)} m çapında boş alan var "
                    f"(eşya doluluğu {_pct(footprint)}); yemek grubu, okuma köşesi veya depolama ekleyin.",
                )


def _coverage(label, regions, items, rm, grid, ledger, m):
    kinds = {}
    for item in items:
        x, y, w, h = item["rect"]
        r0, r1, c0, c1 = grid.rect(item["rect"])
        sub = rm[r0:r1, c0:c1]
        values = sub[sub >= 0] if sub.size else np.empty(0, np.int32)
        if values.size:
            rid = int(np.bincount(values).argmax())
        else:
            rid = _region_at(rm, grid, x + w / 2, y + h / 2)
        kinds.setdefault(rid, []).append(item["kind"])
    needs = {
        "living": (8.0, {"sofa"}, 6, "oturma grubu yok; kanepe ve koltuk ekleyin."),
        "bedroom": (5.0, {"bed", "single"}, 6, "yatak içermiyor; yatak ekleyin."),
        "kitchen": (3.0, {"counter", "island", "sink"}, 4, "tezgâh veya eviye içermiyor."),
        "bath": (1.5, {"toilet", "shower", "tub", "sink"}, 3, "vitrifiye içermiyor."),
        "dining": (6.0, {"table"}, 3, "yemek masası içermiyor."),
    }
    stats = {k: [0, 0] for k in needs}
    for r in regions:
        rule = needs.get(r["kind"])
        if not rule or r["area"] < rule[0]:
            continue
        stats[r["kind"]][0] += 1
        present = kinds.get(r["id"], [])
        ok = bool(rule[1] & set(present))
        if r["kind"] == "living" and not ok:
            ok = present.count("chair") >= 2
        if ok:
            stats[r["kind"]][1] += 1
        else:
            ledger.add(
                "missing_core",
                rule[2],
                f"{label} · {r['name']} ({_fmt(r['area'])} m²) {rule[3]}",
            )
    for r in regions:
        if not _is_garage(r):
            continue
        odd = sorted(
            {
                k
                for k in kinds.get(r["id"], [])
                if k not in ("car", "cabinet", "counter", "plant", "stairs")
            }
        )
        if odd:
            ledger.add(
                "garage_items",
                4,
                f"{label} · {r['name']} içinde yaşam mobilyası var "
                f"({', '.join(_ITEM_TR.get(k, k).lower() for k in odd)}); garaja taşımayın.",
            )
    m["seating_coverage"] = stats["living"][1] / stats["living"][0] if stats["living"][0] else None
    m["bed_coverage"] = stats["bedroom"][1] / stats["bedroom"][0] if stats["bedroom"][0] else None


# --------------------------------------------------------------------------- arrangement quality


def _gap(a, b):
    """Clear distance between two axis-aligned rectangles (0 when touching)."""
    dx = max(0.0, max(a[0], b[0]) - min(a[0] + a[2], b[0] + b[2]))
    dy = max(0.0, max(a[1], b[1]) - min(a[1] + a[3], b[1] + b[3]))
    return math.hypot(dx, dy)


def _mid(rect):
    return rect[0] + rect[2] / 2, rect[1] + rect[3] / 2


def _near_wall(grid, wall_mask, rect, pad):
    x, y, w, h = rect
    r0, r1, c0, c1 = grid.rect([x - pad, y - pad, w + 2 * pad, h + 2 * pad])
    return r1 > r0 and c1 > c0 and bool(wall_mask[r0:r1, c0:c1].any())


def _sofa_seats(rect):
    return max(1, min(4, int(round(max(rect[2], rect[3]) / 0.7))))


def _faces(grid, wall_mask, rect, focus, reach):
    """Whether a seat's open long side looks towards ``focus`` within ``reach`` metres."""
    x, y, w, h = rect
    cx, cy = _mid(rect)
    fx, fy = focus
    if math.hypot(fx - cx, fy - cy) > reach:
        return False
    if abs(w - h) < 0.15:  # square armchair: orientation is free
        return True
    if w > h:
        across, lateral, half = fy - cy, abs(fx - cx), w / 2
        back_neg = _near_wall(grid, wall_mask, [x + 0.1 * w, y - 0.3, 0.8 * w, 0.3], 0)
        back_pos = _near_wall(grid, wall_mask, [x + 0.1 * w, y + h, 0.8 * w, 0.3], 0)
    else:
        across, lateral, half = fx - cx, abs(fy - cy), h / 2
        back_neg = _near_wall(grid, wall_mask, [x - 0.3, y + 0.1 * h, 0.3, 0.8 * h], 0)
        back_pos = _near_wall(grid, wall_mask, [x + w, y + 0.1 * h, 0.3, 0.8 * h], 0)
    if abs(across) < 0.25 or lateral > half + abs(across):
        return False
    if across < 0 and back_neg and not back_pos:
        return False
    if across > 0 and back_pos and not back_neg:
        return False
    return True


def _owners(grid, rm, items):
    out = []
    for item in items:
        x, y, w, h = item["rect"]
        r0, r1, c0, c1 = grid.rect(item["rect"])
        sub = rm[r0:r1, c0:c1]
        values = sub[sub >= 0] if sub.size else np.empty(0, np.int32)
        if values.size:
            out.append(int(np.bincount(values).argmax()))
        else:
            out.append(_region_at(rm, grid, x + w / 2, y + h / 2))
    return out


def _arrangement(label, index, grid, rm, regions, items, wall_mask, doors, open_pairs, ledger, m):
    """Graded interior-design quality: measurable factors, never raw item counts.

    Door zones, seats facing a focus, sofa-side table or rug, TV and bed against a
    wall, complete table sets, a dining place per kitchen/living cluster, balance
    and over-density. Every penalty names the room and a concrete fix.
    """
    q = dict(
        seats_needed=0,
        seats_facing=0,
        turned_sofas=0,
        floating_items=0,
        door_obstructions=0,
        incomplete_tables=0,
        dining_missing=0,
        unbalanced_rooms=0,
        overfilled_rooms=0,
    )
    m["arrangement"] = q
    if not items or not regions:
        return
    kinds = [it["kind"] for it in items]
    rects = [it["rect"] for it in items]
    owner = _owners(grid, rm, items)
    by = {}
    for k, rid in enumerate(owner):
        by.setdefault(rid, []).append(k)

    def tr(k):
        return _ITEM_TR.get(kinds[k], kinds[k]).lower()

    def stacked(k, partners):
        return [
            j
            for j in range(len(items))
            if j != k
            and kinds[j] in partners
            and _gap(rects[j], rects[k]) == 0.0
            and min(rects[j][0] + rects[j][2], rects[k][0] + rects[k][2])
            > max(rects[j][0], rects[k][0])
            and min(rects[j][1] + rects[j][3], rects[k][1] + rects[k][3])
            > max(rects[j][1], rects[k][1])
        ]

    # Door zones: about 80 cm in front of every door must stay clear.
    arr = np.array(rects, dtype=np.float64)
    movable = np.array([kd not in ("rug", "car", "stairs") for kd in kinds])
    flagged = set()
    for door in doors:
        if door["kind"] == "window":
            continue
        (_, p), (_, p2) = door["sides"]
        span = math.dist(p, p2)
        if span <= 0:
            continue
        nx, ny = (p[0] - p2[0]) / span, (p[1] - p2[1]) / span
        cx, cy = (p[0] + p2[0]) / 2, (p[1] + p2[1]) / 2
        face = max(0.0, span / 2 - 0.45)  # half wall thickness
        lat = max(0.1, door["width"] / 2 - 0.05)
        for sign, (rid, _) in zip((1, -1), door["sides"]):
            if rid < 0 or regions[rid]["kind"] in ("bath", "closet") or _is_garage(regions[rid]):
                continue
            corners = [
                (cx + sign * nx * d - ny * s, cy + sign * ny * d + nx * s)
                for d in (face + 0.02, face + 0.8)
                for s in (-lat, lat)
            ]
            zx0, zx1 = min(v[0] for v in corners), max(v[0] for v in corners)
            zy0, zy1 = min(v[1] for v in corners), max(v[1] for v in corners)
            ox = np.minimum(arr[:, 0] + arr[:, 2], zx1) - np.maximum(arr[:, 0], zx0)
            oy = np.minimum(arr[:, 1] + arr[:, 3], zy1) - np.maximum(arr[:, 1], zy0)
            for k in np.nonzero((ox > 0.05) & (oy > 0.05) & movable)[0].tolist():
                if (door["index"], k) in flagged:
                    continue
                flagged.add((door["index"], k))
                q["door_obstructions"] += 1
                ledger.add(
                    "door_zone",
                    3,
                    f"{label} · {regions[rid]['name']} kapısının önünde {tr(k)} duruyor; kapı "
                    "önünde en az 80 cm boşluk bırakın.",
                )

    # TV and beds belong against a wall, not floating in the room.
    for k, kind in enumerate(kinds):
        rid = owner[k]
        if rid < 0 or kind not in ("tv", "bed", "single"):
            continue
        name = regions[rid]["name"]
        if kind == "tv":
            group = [rects[k]] + [
                rects[j] for j in stacked(k, ("cabinet", "counter", "table", "desk"))
            ]
            if not any(_near_wall(grid, wall_mask, r, 0.3) for r in group):
                q["floating_items"] += 1
                ledger.add(
                    "placement",
                    5,
                    f"{label} · {name} içindeki TV ünitesi odanın ortasında duruyor; TV'yi "
                    "oturma grubunun karşısındaki duvara yaslayın.",
                )
        elif not _near_wall(grid, wall_mask, rects[k], 0.25):
            q["floating_items"] += 1
            ledger.add(
                "placement",
                3,
                f"{label} · {name} içindeki {tr(k)} hiçbir duvara yaslanmamış; yatak başını "
                "duvara dayayın.",
            )

    supports = [k for k, kd in enumerate(kinds) if kd in ("table", "desk", "island", "counter")]
    chairs = [k for k, kd in enumerate(kinds) if kd == "chair"]
    tv_tables = {j for k, kd in enumerate(kinds) if kd == "tv" for j in stacked(k, ("table",))}
    dining_tables = [
        k
        for k in supports
        if kinds[k] == "table" and k not in tv_tables and min(rects[k][2:]) >= 0.6
    ]
    set_chairs = {c for c in chairs for s in supports if _gap(rects[c], rects[s]) <= 0.45}

    # Living rooms: enough seats facing one focus, a sofa table or rug, TV opposite.
    for r in regions:
        if r["kind"] != "living" or r["area"] < 8:
            continue
        ks = by.get(r["id"], [])
        sofas = [k for k in ks if kinds[k] == "sofa"]
        loose = [k for k in ks if kinds[k] == "chair" and k not in set_chairs]
        if not sofas and len(loose) < 2:
            continue  # reported as missing_core
        seats = sofas + loose
        anchors = [
            k
            for k in ks
            if kinds[k] in ("coffee", "rug") and min(_gap(rects[k], rects[s]) for s in seats) <= 1.2
        ]
        tvs = [k for k in ks if kinds[k] == "tv"]
        coffee = [k for k in anchors if kinds[k] == "coffee"] or anchors
        if coffee:
            focus = _mid(rects[max(coffee, key=lambda k: rects[k][2] * rects[k][3])])
        elif tvs:
            focus = _mid(rects[tvs[0]])
        elif len(seats) >= 2:
            pts = [_mid(rects[k]) for k in seats]
            focus = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        else:
            focus = None
        facing = turned = 0
        for k in sofas:
            if focus is None or _faces(grid, wall_mask, rects[k], focus, 4.5):
                facing += _sofa_seats(rects[k])
            else:
                turned += 1
        for k in loose:
            if focus is None or math.dist(_mid(rects[k]), focus) <= 3.2:
                facing += 1
        need = 2 if r["area"] < 12 else max(3, min(6, int(round(r["area"] / 7))))
        q["seats_needed"] += need
        q["seats_facing"] += min(facing, need)
        q["turned_sofas"] += turned
        name = r["name"]
        if turned:
            ledger.add(
                "seating",
                2 * turned,
                f"{label} · {name} içindeki {turned} kanepe oturma grubunun odağına dönük değil; "
                "kanepeyi sehpaya ve TV'ye bakacak şekilde çevirin.",
            )
        if facing < need:
            ledger.add(
                "seating",
                3 * (need - facing),
                f"{label} · {name} ({_fmt(r['area'])} m²) için odağa dönük yalnız {facing} kişilik "
                f"oturma var; en az {need} kişilik karşılıklı oturma grubu kurun.",
            )
        if r["area"] >= 12 and sofas and not anchors:
            ledger.add(
                "focal",
                3,
                f"{label} · {name} oturma grubunun önünde sehpa veya halı yok; kanepenin önüne "
                "sehpa ve halı ekleyin.",
            )
        if (
            tvs
            and sofas
            and not any(
                _faces(grid, wall_mask, rects[s], _mid(rects[t]), 6.0) for s in sofas for t in tvs
            )
        ):
            ledger.add(
                "focal",
                3,
                f"{label} · {name} içindeki TV ünitesi kanepeyle karşılıklı değil; TV'yi "
                "kanepenin baktığı duvara alın.",
            )

    # Table sets: every dining table needs its chairs.
    private = ("bedroom", "study", "bath", "closet")
    for k in dining_tables:
        rid = owner[k]
        if rid < 0 or regions[rid]["kind"] in private or _is_garage(regions[rid]):
            continue
        w, h = rects[k][2:]
        need = max(2, min(8, int(2 * (w + h) / 1.3)))
        have = sum(1 for c in chairs if _gap(rects[c], rects[k]) <= 0.45)
        if have < need:
            q["incomplete_tables"] += 1
            ledger.add(
                "dining_set",
                min(6, 2 * (need - have)),
                f"{label} · {regions[rid]['name']} içindeki masada {have} sandalye var; {need} "
                "kişilik yemek takımını tamamlayın.",
            )

    # A dining place for every connected kitchen/living cluster.
    social = {"living", "dining", "kitchen", "hall", "other"}
    parent = {
        r["id"]: r["id"]
        for r in regions
        if r["kind"] in social and not _is_garage(r) and not any(w in r["key"][0] for w in _STORAGE)
    }

    def root(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    links = [pair for pair, cells in open_pairs.items() if cells * grid.c >= 0.6]
    links += [(d["sides"][0][0], d["sides"][1][0]) for d in doors if d["kind"] != "window"]
    for a, b in links:
        if a in parent and b in parent and a != b:
            parent[root(a)] = root(b)
    clusters = {}
    for rid in parent:
        clusters.setdefault(root(rid), []).append(regions[rid])
    for members in clusters.values():
        kitchen = [r for r in members if r["kind"] == "kitchen" and r["area"] >= 3.5]
        living = [r for r in members if r["kind"] == "living" and r["area"] >= 20]
        if not (kitchen or (living and index == 0)):
            continue
        if any(r["kind"] == "dining" for r in members):
            continue  # an empty dining room is reported as missing_core
        ids = {r["id"] for r in members}
        tables = [k for k in dining_tables if owner[k] in ids]
        bars = [
            k
            for k in supports
            if kinds[k] in ("island", "counter")
            and owner[k] in ids
            and sum(1 for c in chairs if _gap(rects[c], rects[k]) <= 0.45) >= 3
        ]
        if tables or (bars and not any(r["area"] >= 28 for r in living)):
            continue
        q["dining_missing"] += 1
        anchor = max(living, key=lambda r: r["area"]) if living else kitchen[0]
        ledger.add(
            "dining_set",
            8,
            f"{label} · {anchor['name']} çevresinde yemek masası yok; mutfağa yakın, masa ve "
            "sandalyelerden oluşan bir yemek grubu ekleyin.",
        )

    # Balance and density for the main rooms.
    for r in regions:
        if r["kind"] not in ("living", "dining", "bedroom", "study") or r["area"] < 6:
            continue
        ks = [k for k in by.get(r["id"], []) if kinds[k] != "rug"]
        if not ks:
            continue
        name = r["name"]
        footprint = sum(rects[k][2] * rects[k][3] for k in ks) / r["area"]
        if footprint > 0.5:
            q["overfilled_rooms"] += 1
            ledger.add(
                "overfill",
                min(6.0, 2.0 + 25.0 * (footprint - 0.5)),
                f"{label} · {name} eşyayla dolu (doluluk {_pct(footprint)}); daha az ama ölçeğe "
                "uygun mobilya kullanın.",
            )
        if r["area"] < 14 or r["fill"] < 0.75 or len(ks) < 2:
            continue
        r0, r1, c0, c1 = r["bbox"]
        ys, xs = np.nonzero(rm[r0:r1, c0:c1] == r["id"])
        if not xs.size:
            continue
        cx, cy = grid.centre(r0 + float(ys.mean()), c0 + float(xs.mean()))
        hw, hh = max(0.5, (c1 - c0) * grid.c / 2), max(0.5, (r1 - r0) * grid.c / 2)
        weights = [rects[k][2] * rects[k][3] for k in ks]
        ix = sum(wt * _mid(rects[k])[0] for wt, k in zip(weights, ks)) / sum(weights)
        iy = sum(wt * _mid(rects[k])[1] for wt, k in zip(weights, ks)) / sum(weights)
        off = max(abs(ix - cx) / hw, abs(iy - cy) / hh)
        if off > 0.55:
            q["unbalanced_rooms"] += 1
            ledger.add(
                "balance",
                min(6.0, 2.0 + 12.0 * (off - 0.55)),
                f"{label} · {name} içindeki eşyalar odanın bir yanında toplanmış; boş yarıya "
                "okuma köşesi, depolama veya yemek grubu yerleştirerek dengeleyin.",
            )


# --------------------------------------------------------------------------- source evidence


def _axis(wall, spans, ppx, ox, oy, shape):
    x1, y1, x2, y2, _ = wall
    length = math.hypot(x2 - x1, y2 - y1)
    n = int(min(400, max(4, length * ppx / 1.5)))
    ts = (np.arange(n) + 0.5) / n * length
    keep = np.ones(n, bool)
    for a, b in spans:
        keep &= ~((ts >= a - 0.05) & (ts <= b + 0.05))
    ts = ts[keep]
    if ts.size < 4:
        return None
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    xs = np.rint(ox + (x1 + ux * ts) * ppx).astype(np.int64)
    ys = np.rint(oy + (y1 + uy * ts) * ppx).astype(np.int64)
    ok = (xs >= 0) & (xs < shape[1]) & (ys >= 0) & (ys < shape[0])
    return np.clip(xs, 0, shape[1] - 1), np.clip(ys, 0, shape[0] - 1), ok, length


def _px_line(img, p, q, thickness):
    a = (int(round(p[0] * 16)), int(round(p[1] * 16)))
    b = (int(round(q[0] * 16)), int(round(q[1] * 16)))
    cv2.line(img, a, b, 1, max(1, min(2000, int(round(thickness)))), cv2.LINE_8, 4)


def _evidence(label, image, floor, wall_list, openings, grid, rm, regions, ledger, m):
    rgb_full, scale = image
    box, ppm = floor.get("source_box"), floor.get("px_per_m")
    if not (_vec(box, 4, 1e6) and box[2] > 0 and box[3] > 0 and _finite(ppm) and ppm > 0):
        return
    ppx = ppm * scale
    if ppx < 3:
        m["source"] = "low_resolution"
        return
    height, width = rgb_full.shape[:2]
    x0 = max(0, int(math.floor(box[0] * scale - ppx)))
    y0 = max(0, int(math.floor(box[1] * scale - ppx)))
    x1 = min(width, int(math.ceil((box[0] + box[2]) * scale + ppx)))
    y1 = min(height, int(math.ceil((box[1] + box[3]) * scale + ppx)))
    if x1 - x0 < 16 or y1 - y0 < 16:
        ledger.add(
            "projection",
            25,
            f"{label} · Kaynak kutusu görselin dışında; kat kırpma alanını yeniden seçin.",
        )
        return
    rgb = np.ascontiguousarray(rgb_full[y0:y1, x0:x1])
    ox, oy = box[0] * scale - x0, box[1] * scale - y0
    m["source"] = "checked"

    def to_px(x, y):
        return ox + x * ppx, oy + y * ppx

    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    if float(np.median(gray)) < 110:
        gray = 255 - gray
    sat, val = hsv[..., 1], hsv[..., 2]
    tmed = float(np.median([w[4] for _, w in wall_list])) if wall_list else 0.12
    tpx = max(1.0, tmed * ppx)
    spans = {}
    for _, o in openings:
        spans.setdefault(o["wall"], []).append(
            (o["offset"] - o["width"] / 2, o["offset"] + o["width"] / 2)
        )
    samples = []
    for i, w in wall_list:
        s = _axis(w, spans.get(i, ()), ppx, ox, oy, gray.shape)
        if s is not None:
            samples.append((i, w, s))
    kmin = max(3, int(round(tpx)) | 1)
    lows = cv2.erode(gray, np.ones((kmin, kmin), np.uint8))
    tones = [lows[ys[ok], xs[ok]] for _, _, (xs, ys, ok, _) in samples if ok.any()]
    tones = np.concatenate(tones) if tones else np.empty(0)
    tone = float(np.percentile(tones, 25)) if tones.size else 60.0
    thr = min(170.0, max(70.0, tone + 55.0))
    dark = gray <= thr
    neutral = (sat < 70) | (val < 50)
    wallish = (dark & neutral).astype(np.uint8)
    colored = (dark & ~neutral).astype(np.uint8)
    k = max(2, int(math.ceil(0.6 * tpx)))
    heavy = cv2.morphologyEx(wallish, cv2.MORPH_OPEN, np.ones((k, k), np.uint8))
    dist_w = cv2.distanceTransform((wallish == 0).astype(np.uint8), cv2.DIST_L2, 5)
    dist_c = cv2.distanceTransform((colored == 0).astype(np.uint8), cv2.DIST_L2, 5)
    dist_h = cv2.distanceTransform((heavy == 0).astype(np.uint8), cv2.DIST_L2, 5)

    names = {r["id"]: r["name"] for r in regions}
    total = sup = hsup = 0.0
    weak, painted = [], []
    for i, w, (xs, ys, ok, length) in samples:
        tol = w[4] * ppx / 2 + max(1.5, 0.08 * ppx)
        hit = ok & (dist_w[ys, xs] <= tol)
        hhit = ok & (dist_h[ys, xs] <= tol)
        chit = ok & (dist_c[ys, xs] <= tol) & ~hit
        s, hs, cs = float(hit.mean()), float(hhit.mean()), float(chit.mean())
        total += length
        sup += s * length
        hsup += hs * length
        if length >= 0.6 and cs >= 0.45 and s < 0.6:
            painted.append((i, length))
        elif length >= 0.6 and s < 0.35:
            weak.append((i, length, s))
    if total <= 0:
        return
    aligned, heavy_aligned = sup / total, hsup / total
    m["source_alignment"] = aligned
    m["heavy_alignment"] = heavy_aligned
    if aligned < 0.35 and total >= 2:
        ledger.add(
            "projection",
            25,
            f"{label} · Model duvarları çizimle örtüşmüyor (uyum {_pct(aligned)}); ölçeği, kırpma "
            "alanını ve kat seçimini kontrol edin.",
        )
        return
    for i, length in painted:
        ledger.add(
            "furniture_wall",
            6,
            f"{label} · Duvar {i + 1} ({_fmt(length)} m) çizimde renkli bir eşyanın üzerinde; "
            "mobilya çizgisi olabilir, silin.",
        )
    for i, length, s in weak:
        ledger.add(
            "unsupported_wall",
            3,
            f"{label} · Duvar {i + 1} ({_fmt(length)} m) çizimde karşılığı zayıf ({_pct(s)}); "
            "konumunu düzeltin veya silin.",
        )
    m["weak_walls"] = [i + 1 for i, _, _ in weak]
    m["painted_walls"] = [i + 1 for i, _ in painted]
    line_art = heavy_aligned < 0.3
    m["line_art"] = line_art

    band = np.zeros(gray.shape, np.uint8)
    join = np.zeros(gray.shape, np.uint8)
    tol2 = max(3.0, 0.22 * ppx)
    for _, w in wall_list:
        p, q = to_px(w[0], w[1]), to_px(w[2], w[3])
        _px_line(band, p, q, w[4] * ppx + 2 * tol2)
        _px_line(join, p, q, w[4] * ppx + 0.9 * ppx)
    inside = np.zeros(gray.shape, np.uint8)
    a, b = to_px(-0.3, -0.3), to_px(box[2] / ppm + 0.3, box[3] / ppm + 0.3)
    cv2.rectangle(inside, (int(a[0]), int(a[1])), (int(b[0]), int(b[1])), 1, -1)
    heavy_in = (heavy > 0) & (inside > 0)
    m["wall_recall"] = float((heavy_in & (band > 0)).sum()) / max(1, int(heavy_in.sum()))

    missing = []
    if not line_art:
        # Suggested furniture must not mask or split source strokes: the finding
        # has to be identical for the bare plan and every furnishing alternative.
        cand = (heavy_in & (band == 0)).astype(np.uint8)
        count, labels, stats, _ = cv2.connectedComponentsWithStats(cand, connectivity=8)
        min_len = max(10.0, 1.0 * ppx)
        for lab in range(1, min(count, 4000)):
            x, y, bw, bh, area = (int(v) for v in stats[lab])
            if area < max(8, 0.3 * min_len * k) or max(bw, bh) < 0.7 * min_len:
                continue
            ys_, xs_ = np.nonzero(labels[y : y + bh, x : x + bw] == lab)
            pts = np.column_stack((xs_ + x, ys_ + y)).astype(np.float32)
            if len(pts) > 4000:
                pts = pts[:: len(pts) // 4000 + 1]
            rect = cv2.minAreaRect(np.ascontiguousarray(pts))
            length = max(rect[1])
            thickness = area / max(length, 1.0)
            if (
                length < min_len
                or length / max(thickness, 1.0) < 5
                or thickness > max(2.5 * tpx, tpx + 4)
                or thickness < max(1.5, 0.45 * tpx)
            ):
                continue
            corners = cv2.boxPoints(rect)
            e01 = float(np.linalg.norm(corners[0] - corners[1]))
            e12 = float(np.linalg.norm(corners[1] - corners[2]))
            pairs = ((0, 1), (2, 3)) if e01 < e12 else ((1, 2), (3, 0))
            ends = [(corners[p] + corners[q]) / 2 for p, q in pairs]
            joined = any(
                0 <= int(ey) < join.shape[0]
                and 0 <= int(ex) < join.shape[1]
                and join[int(ey), int(ex)]
                for ex, ey in ends
            )
            if not joined and length < 2.5 * ppx:
                continue
            cx, cy = rect[0]
            mx, my = (cx - ox) / ppx, (cy - oy) / ppx
            rid = _nearby_region(rm, grid, mx, my, 0.5)
            if rid < 0:
                continue
            centre = _region_at(rm, grid, mx, my)
            missing.append((length / ppx, names[rid], centre == rid))
    missing.sort(reverse=True)
    m["missing_wall_m"] = sum(v for v, _, _ in missing)
    for length, name, within in missing:
        where = f"{name} içinde" if within else f"{name} yakınında"
        ledger.add(
            "missing_wall",
            3 + 2.5 * length,
            f"{label} · Çizimde {where} yaklaşık {_fmt(length)} m uzunluğunda kalın bir duvar "
            "var ama modelde yok; duvarı ekleyin veya odayı bölün.",
        )

    source = wallish if line_art else heavy
    a = grid.c * ppx
    bx = ox + (grid.x0 + 0.5 * grid.c) * ppx
    by = oy + (grid.y0 + 0.5 * grid.c) * ppx
    kd = int(max(1, math.ceil(a)))
    src = cv2.dilate(source, np.ones((kd, kd), np.uint8)) if kd > 1 else source
    sampled = cv2.warpAffine(
        src,
        np.float32([[a, 0, bx], [0, a, by]]),
        (grid.w, grid.h),
        flags=cv2.INTER_NEAREST | cv2.WARP_INVERSE_MAP,
        borderMode=cv2.BORDER_CONSTANT,
        borderValue=0,
    )
    d = int(round(1.1 / grid.c)) | 1
    closed = cv2.morphologyEx(sampled, cv2.MORPH_CLOSE, _disk(d // 2))
    free = (closed == 0).astype(np.uint8)
    _, labels = cv2.connectedComponents(free, connectivity=4)
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    enclosed = (free > 0) & ~np.isin(labels, border)
    union = cv2.dilate((rm >= 0).astype(np.uint8), _disk(2))
    gap = (enclosed & (union == 0)).astype(np.uint8)
    count, labels, stats, cents = cv2.connectedComponentsWithStats(gap, connectivity=4)
    unmodeled = 0.0
    for lab in range(1, count):
        x, y, bw, bh, cells = (int(v) for v in stats[lab])
        area = cells * grid.c**2
        if area < 1.5:
            continue
        comp = (labels[y : y + bh, x : x + bw] == lab).astype(np.uint8)
        dt = cv2.distanceTransform(np.pad(comp, 1), cv2.DIST_L2, 5)
        if (2 * float(dt.max()) - 1) * grid.c < 0.8:
            continue
        unmodeled += area
        mx, my = grid.centre(cents[lab][1], cents[lab][0])
        rid = _nearby_region(rm, grid, mx, my, 1.5)
        where = f"{names[rid]} yanında" if rid >= 0 else "plan kenarında"
        ledger.add(
            "unmodeled",
            min(10.0, 2 + 1.2 * area),
            f"{label} · Çizimde {where} yaklaşık {_fmt(area)} m² kapalı bir alan modelde oda "
            "değil; zemini ve odayı ekleyin (teras veya avlu ise yok sayın).",
        )
    m["unmodeled_m2"] = unmodeled


# --------------------------------------------------------------------------- assess


def _label(floor, index):
    name = floor.get("name")
    return name.strip()[:60] if isinstance(name, str) and name.strip() else f"{index + 1}. kat"


def _assess_floor(index, floor, image, tour, ledger):
    label = _label(floor, index)
    walls, rooms, items, openings = _parts(floor)
    wall_list = [(i, w) for i, w in enumerate(walls) if w is not None]
    m = {
        "name": label,
        "approximate": floor.get("approximate") is True,
        "oblique": floor.get("oblique") is True,
        "walls": len(wall_list),
        "rooms": len(rooms),
        "items": len(items),
        "openings": len(openings),
        "source": "none",
    }
    if m["approximate"]:
        ledger.add(
            "approximate",
            15,
            f"{label} · Kat sınırı yaklaşık okundu; eksik zemin ve duvarları çizimle "
            "karşılaştırıp düzeltin.",
        )
    if m["oblique"]:
        ledger.add(
            "oblique",
            6,
            f"{label} · Eğik duvarlar küçük dikdörtgenlerle yaklaşık modellendi; eğik kenarlardaki "
            "boşlukları ve kapıları kontrol edin.",
        )
    if not rooms and not wall_list:
        ledger.add("empty", 40, f"{label} · Katta duvar veya oda yok.")
        return m, []
    grid = _Grid(*_bounds(wall_list, rooms, items, floor))
    rm, regions, groups, overlap = _regions(grid, rooms)
    wall_mask = _wall_mask(grid, wall_list)
    total_pairs, open_pairs = _pairs(rm, cv2.dilate(wall_mask, np.ones((3, 3), np.uint8)))
    _room_checks(
        label,
        grid,
        rm,
        regions,
        groups,
        rooms,
        overlap,
        total_pairs,
        open_pairs,
        ledger,
        m,
        wall_mask,
    )
    _wall_checks(label, grid, rm, regions, wall_list, ledger, m)
    doors = _doors(grid, rm, walls, openings)
    _envelope(label, grid, rm, regions, wall_mask, ledger, m)
    _reach(label, index, grid, rm, regions, doors, open_pairs, items, tour, ledger, m)
    _garage(label, regions, doors, ledger)
    if items:
        _furniture(label, grid, rm, regions, items, wall_mask, doors, ledger, m)
        _coverage(label, regions, items, rm, grid, ledger, m)
        _arrangement(
            label, index, grid, rm, regions, items, wall_mask, doors, open_pairs, ledger, m
        )
    if image is not None and "source_box" in floor:
        _evidence(label, image, floor, wall_list, openings, grid, rm, regions, ledger, m)
    m["regions"] = len(regions)
    m["area_m2"] = sum(r["area"] for r in regions)
    m["bedrooms"] = sum(1 for r in regions if r["kind"] == "bedroom" and r["area"] >= 5)
    return m, regions


def assess(raw: bytes | None, plan: dict) -> dict:
    """Score a plan against its source drawing; architecture and furnishing separately."""
    ledger = _Ledger()
    floors = plan.get("floors") if isinstance(plan, dict) else None
    if not isinstance(floors, list) or not floors:
        return {
            "score": 0,
            "issues": ["Planda değerlendirilecek kat yok; önce çizimi okutun."],
            "review": True,
            "metrics": {"architecture_score": 0, "furnishing_score": 0, "floors": []},
        }
    image = None
    has_source = any(isinstance(f, dict) and "source_box" in f for f in floors)
    if raw is not None:
        image = _decode(raw, SOURCE_SIDE, PIXELS)
        if image is None:
            ledger.add(
                "source",
                6,
                "Kaynak çizim okunamadı; duvarlar çizimle karşılaştırılamadı. Geçerli bir PNG veya "
                "JPEG yükleyin.",
            )
    tour = plan.get("tour") if isinstance(plan.get("tour"), dict) else {}
    furnished = any(
        isinstance(f, dict) and isinstance(f.get("items"), list) and f["items"] for f in floors
    )
    floor_metrics, regions = [], []
    for index, floor in enumerate(floors[:12]):
        if not isinstance(floor, dict):
            continue
        m, found = _assess_floor(index, floor, image, tour, ledger)
        floor_metrics.append(m)
        regions.extend(found)

    area = sum(r["area"] for r in regions)
    bedrooms = sum(1 for r in regions if r["kind"] == "bedroom" and r["area"] >= 5)
    living = sum(1 for r in regions if r["kind"] == "living" and r["area"] >= 6)
    kitchens = sum(1 for r in regions if r["kind"] == "kitchen" and r["area"] >= 2)
    if area > 35 and not bedrooms:
        ledger.add(
            "bedroom",
            10,
            "Planda yatak odası bulunamadı; çizimdeki yatak odalarını işaretleyin.",
        )
    if area > 30 and not living:
        ledger.add("no_living", 6, "Planda salon veya oturma alanı tanımlı değil.")
    if area > 30 and not kitchens:
        ledger.add(
            "no_kitchen",
            4,
            "Planda mutfak tanımlı değil; mutfak salona açıksa tezgâh alanını Mutfak olarak "
            "işaretleyin.",
        )
    if not furnished and any(r["kind"] in _HABITABLE and r["area"] >= 5 for r in regions):
        ledger.add(
            "unfurnished",
            40,
            "Planda mobilya yok; mimari onaylandıktan sonra yerleşim önerisini uygulayın.",
        )
    if raw is None and has_source:
        floor_note = "Kaynak çizim verilmedi; duvarlar yalnız plan verisiyle denetlendi."
    else:
        floor_note = None

    arch = ledger.score("arch")
    furn = ledger.score("furn")
    score = int(round(0.7 * arch + 0.3 * furn))
    oblique = any(m.get("oblique") or m.get("approximate") for m in floor_metrics)
    review = score < 75 or ledger.severe() or oblique
    metrics = {
        "architecture_score": arch,
        "furnishing_score": furn,
        "source_checked": any(m.get("source") == "checked" for m in floor_metrics),
        "bedrooms": bedrooms,
        "living_rooms": living,
        "kitchens": kitchens,
        "area_m2": area,
        "furnished": furnished,
        "penalties": {k: v for k, v in ledger.spent.items() if v > 0},
        "floors": floor_metrics,
    }
    arrangement = {}
    for fm in floor_metrics:
        for key, value in fm.get("arrangement", {}).items():
            arrangement[key] = arrangement.get(key, 0) + value
    if arrangement:
        metrics["arrangement"] = arrangement
    if floor_note:
        metrics["note"] = floor_note
    return _json({"score": score, "issues": ledger.issues(), "review": review, "metrics": metrics})


# --------------------------------------------------------------------------- frames


def _frame_image(entry):
    if not isinstance(entry, dict):
        return None
    src = entry.get("src")
    if not isinstance(src, str) or len(src) > MAX_SRC:
        return None
    match = _DATA.match(src)
    if not match:
        return None
    try:
        raw = base64.b64decode(src[match.end() :], validate=True)
    except (binascii.Error, ValueError):
        return None
    decoded = _decode(raw, FRAME_SIDE, FRAME_PIXELS)
    return decoded[0] if decoded else None


# Darker than this a surface has no texture left, and a daylight frame with more of it than
# this share reads as underexposed, whatever its average is: a bright sky or window lifts
# the mean of a frame whose garden or sofa is a black hole. Dark woods around a well lit
# house are fine, so the middle of the frame, where the subject stands, has to be dark too.
# Only solid patches count (a thirtieth of the height across): the gaps between leaves and
# the folds of a dark green sofa are no black hole.
# Checked on 516 test frames of films: it finds the front doors in their own shadow and
# passes the well lit gardens and rooms.
CRUSHED, CRUSHED_SHARE, CRUSHED_MIDDLE = 0.094, 0.15, 0.07
# Lights that are meant to be dark: there the user's choice stands.
DARK_LIGHTS = ("dusk", "night")


def _light(shot, mean, contrast, clipped, out, crushed=0.0):
    dark, bright, flat = {
        "interior": (0.2, 0.85, 0.3),
        "exterior": (0.15, 0.9, 0.25),
    }.get(shot, (0.2, 0.92, 0.15))
    if mean < dark:
        out.append(
            (
                25 if mean < 0.1 else 15,
                f"görüntü karanlık (ortalama parlaklık {_pct(mean)}); iç ışıkları veya "
                "pozlamayı artırın.",
                mean < 0.1,
            )
        )
    elif crushed >= CRUSHED_SHARE:
        out.append(
            (
                35,
                f"görüntünün {_pct(crushed)} kadarı dokusu seçilmeyen siyah; bu bölgenin ışığını "
                "artırın veya kamerayı değiştirin.",
                True,
            )
        )
    elif mean > bright:
        out.append((12, "görüntü aşırı parlak; pozlamayı düşürün.", False))
    if clipped > 0.2 and shot in ("interior", "exterior"):
        out.append(
            (
                8,
                f"görüntünün {_pct(clipped)} kadarı patlamış beyaz; pencere veya lamba "
                "gücünü azaltın.",
                False,
            )
        )
    if contrast < flat:
        out.append((6, "kontrast düşük; ışık yönünü ve gölgeleri belirginleştirin.", False))


def _analyze_frame(rgb, furnished, dark_light=False, known=None):
    """``known`` is "interior" or "exterior" when the film says where its camera stands."""
    h, w = rgb.shape[:2]
    rgbf = rgb.astype(np.float32) / 255
    gray8 = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    gray = gray8.astype(np.float32) / 255
    hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
    hue = hsv[..., 0]
    sat = hsv[..., 1].astype(np.float32) / 255
    val = hsv[..., 2].astype(np.float32) / 255
    blur = cv2.GaussianBlur(gray, (3, 3), 0)
    mag = cv2.magnitude(
        cv2.Sobel(blur, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3)
    )
    flat = cv2.morphologyEx(
        (mag < 0.06).astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)
    )
    edges = cv2.Canny(gray8, 40, 110) > 0
    mean = float(gray.mean())
    lo, hi = (float(v) for v in np.percentile(gray, (2, 98)))
    edge_density = float(edges.mean())
    metrics = {
        "brightness": mean,
        "contrast": hi - lo,
        "edges": edge_density,
        "flat": float(flat.mean()),
    }
    thumb = cv2.resize(gray, (32, 18), interpolation=cv2.INTER_AREA)
    out = []
    if mean < 0.04:
        out.append(
            (70, "kare neredeyse siyah; ışıkları, pozlamayı ve kamera konumunu kontrol edin.", True)
        )
        return "blank", out, metrics, thumb
    if float(gray.std()) < 0.025 or edge_density < 0.0015:
        out.append(
            (
                70,
                "kare boş veya tek renk; kamera bir duvarın ya da nesnenin içinde olabilir. "
                "Kamerayı odanın içine taşıyın.",
                True,
            )
        )
        return "blank", out, metrics, thumb

    ring = max(2, int(round(0.03 * min(h, w))))
    sides = (rgbf[:ring], rgbf[-ring:], rgbf[:, :ring], rgbf[:, -ring:])
    med = np.median(np.concatenate([s.reshape(-1, 3) for s in sides]), axis=0)
    near = np.abs(rgbf - med).max(axis=2) < 0.08
    side_fracs = [
        float(near[:ring].mean()),
        float(near[-ring:].mean()),
        float(near[:, :ring].mean()),
        float(near[:, -ring:].mean()),
    ]
    _, labels = cv2.connectedComponents(near.astype(np.uint8), connectivity=4)
    border = np.unique(np.concatenate([labels[0], labels[-1], labels[:, 0], labels[:, -1]]))
    bg = np.isin(labels, border[border > 0]) & near
    green = float(((hue >= 30) & (hue <= 90) & (sat > 0.22) & (val > 0.12)).mean())
    top = max(1, h // 4)
    bluish = rgbf[:top, :, 2] >= rgbf[:top, :, 0] - 0.02
    sky = float(((gray[:top] > 0.55) & (flat[:top] > 0) & (sat[:top] < 0.4) & bluish).mean())
    metrics.update(green=green, sky=sky, background=float(bg.mean()))

    if min(side_fracs) >= 0.6 and sum(side_fracs) / 4 >= 0.8 and bg.mean() >= 0.2:
        # Paper enclosed by plan lines is not part of the drawn object.
        ink = ~near
        solid = cv2.morphologyEx(ink.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        shot = "plan" if solid.sum() / max(1, int(ink.sum())) < 0.45 else "overview"
    elif green >= 0.22 or (sky >= 0.3 and green >= 0.06):
        shot = "exterior"
    else:
        shot = "interior"
    if known in ("interior", "exterior"):
        shot = known
    clipped = float((gray > 0.97).mean())
    patch = np.ones((max(3, h // 30),) * 2, np.uint8)
    black = cv2.morphologyEx((gray < CRUSHED).astype(np.uint8), cv2.MORPH_OPEN, patch)
    crushed = float(black.mean())
    metrics["crushed"] = crushed
    metrics["crushed_middle"] = float(black[h // 4 : h - h // 4, w // 4 : w - w // 4].mean())
    if dark_light or metrics["crushed_middle"] < CRUSHED_MIDDLE:
        crushed = 0.0

    if shot in ("plan", "overview"):
        obj = ~bg
        coverage = float(obj.mean())
        edge_ring = np.ones((h, w), bool)
        edge_ring[ring:-ring, ring:-ring] = False
        touching = float(obj[edge_ring].mean())
        metrics.update(coverage=coverage, cropped=touching)
        if shot == "plan" and edge_density < 0.01:
            out.append(
                (25, "plan çizgileri seçilemiyor; çizgi kalınlığını ve kontrastı artırın.", True)
            )
        if coverage < (0.05 if shot == "plan" else 0.08):
            out.append((15, "model kadrajda çok küçük; kamerayı yaklaştırın.", False))
        if touching >= 0.12:
            out.append((12, "model kadraja sığmıyor; kamerayı uzaklaştırın.", False))
        if shot == "overview":
            cand = obj & (sat < 0.12) & (flat > 0) & (val >= 0.45) & (val <= 0.93)
            cand = cv2.morphologyEx(
                cand.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8)
            )
            count, lab, st, _ = cv2.connectedComponentsWithStats(cand, connectivity=4)
            holes = 0
            for k in range(1, count):
                x, y, bw, bh, area = (int(v) for v in st[k])
                if area < 0.004 * h * w or x == 0 or y == 0 or x + bw == w or y + bh == h:
                    continue
                comp = (lab == k).astype(np.uint8)
                # Sample just beyond the patch's own soft edge.
                outer = cv2.dilate(comp, np.ones((11, 11), np.uint8)) > 0
                inner = cv2.dilate(comp, np.ones((5, 5), np.uint8)) > 0
                around = outer & ~inner
                if around.any() and float((sat[around] >= 0.2).mean()) >= 0.6:
                    holes += area
            hole_frac = holes / max(1, int(obj.sum()))
            metrics["floor_holes"] = hole_frac
            if hole_frac >= 0.01:
                out.append(
                    (
                        15,
                        f"modelin zemininde gri boşluklar görünüyor ({_pct(hole_frac)}); "
                        "eksik zemin veya oda alanlarını tamamlayın.",
                        True,
                    )
                )
            if obj.any() and float(gray[obj].mean()) < 0.2:
                out.append((12, "model karanlık görünüyor; ışığı artırın.", False))
        # Paper or blueprint tones are a style choice, not an exposure fault.
        return shot, out, metrics, thumb

    count, labels, stats, cents = cv2.connectedComponentsWithStats(flat, connectivity=4)
    ceiling = np.zeros((h, w), bool)
    blocked, dark_block = 0.0, False
    for k in range(1, count):
        x, y, bw, bh, area = (int(v) for v in stats[k])
        share = area / float(h * w)
        if share < 0.03:
            continue
        cy = cents[k][1] / h
        comp = labels == k
        if shot == "exterior":
            if y == 0 and cy < 0.4:
                continue
            if share >= 0.45:
                blocked = max(blocked, share)
            continue
        if cy < 0.35 and (y + bh) / h <= 0.6:
            ceiling |= comp
            continue
        if cy > 0.65 and y / h >= 0.4:
            continue
        if share >= 0.2 and bh / h >= 0.75:
            blocked = max(blocked, float((comp.mean(axis=0) >= 0.7).mean()))
        touches = x == 0 or y == 0 or x + bw == w or y + bh == h
        if share >= 0.15 and touches and float(gray[comp].mean()) < 0.15:
            dark_block = True
    metrics["blocked"] = blocked
    if shot == "exterior":
        if blocked:
            out.append((30, "kamera bir yüzeye çok yakın; dış çekimde evi kadraja alın.", True))
        _light(shot, mean, hi - lo, clipped, out, crushed)
        return shot, out, metrics, thumb

    if blocked >= 0.3:
        out.append(
            (
                30,
                f"kameraya çok yakın bir duvar veya yüzey kadrajın {_pct(blocked)} "
                "kadarını kapatıyor; kamerayı geri çekin veya odanın içine çevirin.",
                True,
            )
        )
    if dark_block:
        out.append((20, "koyu bir nesne ön planı kapatıyor; kamerayı veya eşyayı kaydırın.", True))
    rest = ~ceiling
    blank = float(((flat > 0) & rest).sum()) / max(1, int(rest.sum()))
    floor_blank = float(flat[2 * h // 3 :].mean())
    metrics.update(blank_surface=blank, empty_floor=floor_blank)
    hint = (
        "kamerayı mobilyalı bölgeye çevirin veya halı, bitki ve aksesuar ekleyin."
        if furnished
        else "önce mobilya yerleşimini uygulayın."
    )
    if blank >= 0.6:
        out.append((12, f"görüntünün {_pct(blank)} kadarı boş duvar veya zemin; {hint}", False))
    elif floor_blank >= 0.7:
        out.append((8, "alt bölümde boş zemin baskın; ön plana halı veya mobilya alın.", False))
    total = float(edges.sum())
    if edge_density < 0.02:
        out.append((8, f"kadrajda az detay var; {hint}", False))
    elif total > 0 and blocked < 0.3:
        thirds = [float(edges[:, a * w // 3 : (a + 1) * w // 3].sum()) / total for a in range(3)]
        metrics["detail_thirds"] = thirds
        if thirds[1] < 0.12:
            out.append(
                (
                    6,
                    "kadrajın ortası boş; oturma grubu veya pencere gibi bir odak noktasını "
                    "merkeze alın.",
                    False,
                )
            )
        elif max(thirds[0], thirds[2]) > 0.7:
            side = "sol" if thirds[0] > thirds[2] else "sağ"
            out.append(
                (
                    6,
                    f"detayların {_pct(max(thirds[0], thirds[2]))} kadarı kadrajın {side} "
                    "tarafında; kamerayı odanın merkezine doğru çevirin.",
                    False,
                )
            )
    _light(shot, mean, hi - lo, clipped, out, crushed)
    return shot, out, metrics, thumb


def review_frames(images: list[dict], plan: dict) -> dict:
    """Review rendered draft frames for blank, blocked, repeated or poorly lit shots."""
    furnished = isinstance(plan, dict) and any(
        isinstance(f, dict) and isinstance(f.get("items"), list) and f["items"]
        for f in (plan.get("floors") if isinstance(plan.get("floors"), list) else [])
    )
    look = plan.get("look") if isinstance(plan, dict) else None
    dark_light = isinstance(look, dict) and look.get("light") in DARK_LIGHTS
    frames, skipped = [], 0
    for index, entry in enumerate(images if isinstance(images, list) else []):
        if len(frames) >= MAX_FRAMES:
            skipped += 1
            continue
        rgb = _frame_image(entry)
        if rgb is None:
            skipped += 1
            continue
        frame = entry.get("frame")
        frames.append((index, frame if type(frame) is int else None, rgb, entry.get("shot")))

    issues, results, severe = [], [], False
    if skipped:
        issues.append(f"{skipped} görsel okunamadı veya desteklenmeyen kaynak; yok sayıldı.")
    if not frames:
        issues.insert(0, "Değerlendirilecek taslak kare yok; önce Blender taslağını oluşturun.")
        return _json(
            {
                "score": 0,
                "issues": issues,
                "review": True,
                "metrics": {"frames": [], "skipped": skipped, "repeated": 0, "shots": {}},
            }
        )

    thumbs = []
    for index, frame, rgb, known in frames:
        shot, found, metrics, thumb = _analyze_frame(rgb, furnished, dark_light, known)
        tag = f"Kare {frame}" if frame is not None else f"Görsel {index + 1}"
        score = max(0, 100 - sum(p for p, _, _ in found))
        severe |= any(s for _, _, s in found)
        for _, message, _ in sorted(found, key=lambda f: -f[0]):
            issues.append(f"{tag} ({_SHOT_TR[shot]}): {message}")
        results.append(dict(metrics, frame=frame, shot=shot, score=score, tag=tag))
        thumbs.append(thumb)

    repeated = 0
    for b in range(1, len(results)):
        for a in range(b):
            if results[a]["shot"] == "blank" or results[b]["shot"] == "blank":
                continue
            if float(np.abs(thumbs[a] - thumbs[b]).mean()) < 0.02:
                repeated += 1
                issues.append(
                    f"{results[a]['tag']} ile {results[b]['tag']} neredeyse aynı; kamera hareket "
                    "etmiyor veya takılmış olabilir. Kamera yolunu veya kare seçimini değiştirin."
                )
                break
    score = int(round(sum(r["score"] for r in results) / len(results))) - 10 * repeated
    score = max(0, min(100, score))
    shots = {}
    for r in results:
        shots[r["shot"]] = shots.get(r["shot"], 0) + 1
        r.pop("tag")
    review = severe or score < 70 or repeated > 0
    return _json(
        {
            "score": score,
            "issues": issues[:40],
            "review": review,
            "metrics": {
                "frames": results,
                "skipped": skipped,
                "repeated": repeated,
                "shots": shots,
            },
        }
    )
