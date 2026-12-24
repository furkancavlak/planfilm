"""Place a complete furniture group in an empty room without editing its plan."""

import math
from copy import deepcopy
from itertools import product

from planfilm.camera import tour, walk

from .adviser import _at, _overlap
from .contract import require, validate, vector

# Each template reserves a footprint including space for circulation. Items
# use (kind, x, y, width, depth, rotation) in metres within that footprint.
_LAYOUTS = {
    "salon": (
        "TV salonu",
        "Kanepe, orta sehpa, halı, TV ünitesi ve bitki.",
        (2.78, 2.86),
        (
            ("sofa", 0.14, 0.13, 1.80, 0.84, 0),
            ("rug", 0.42, 0.85, 1.52, 1.32, 0),
            ("coffee", 0.67, 1.32, 0.90, 0.49, 0),
            ("tv", 0.51, 2.41, 1.20, 0.31, 180),
            ("plant", 2.14, 2.13, 0.42, 0.42, 0),
        ),
    ),
    "sohbet-salonu": (
        "Sohbet salonu",
        "Kanepe, berjer, orta sehpa, halı ve bitki.",
        (2.8, 3.45),
        (
            ("sofa", 0.20, 0.15, 1.95, 0.83, 0),
            ("rug", 0.36, 0.80, 1.55, 1.45, 0),
            ("coffee", 0.65, 1.34, 0.79, 0.51, 0),
            ("chair", 1.77, 2.03, 0.78, 0.81, 180),
            ("plant", 0.18, 2.36, 0.40, 0.43, 0),
        ),
    ),
    "yemek-odasi": (
        "Yemek odası",
        "Dört kişilik yemek masası, dört sandalye ve bitki.",
        (2.70, 3.30),
        (
            ("table", 0.61, 1.15, 1.45, 0.82, 0),
            ("chair", 0.77, 0.51, 0.46, 0.49, 0),
            ("chair", 1.51, 0.51, 0.46, 0.49, 0),
            ("chair", 0.77, 2.11, 0.46, 0.49, 180),
            ("chair", 1.51, 2.11, 0.46, 0.49, 180),
            ("plant", 2.06, 0.27, 0.43, 0.45, 0),
        ),
    ),
    "yatak-odasi": (
        "Yatak odası",
        "Çift kişilik yatak, iki komodin, gardırop ve halı.",
        (2.78, 3.77),
        (
            ("bed", 0.56, 0.14, 1.62, 2.03, 0),
            ("coffee", 0.14, 0.16, 0.38, 0.39, 0),
            ("coffee", 2.22, 0.16, 0.38, 0.39, 0),
            ("cabinet", 2.16, 2.50, 0.57, 1.14, 90),
            ("rug", 0.35, 0.85, 2.04, 1.74, 0),
        ),
    ),
    "genc-odasi": (
        "Genç odası",
        "Tek kişilik yatak, çalışma masası, sandalye, dolap ve halı.",
        (2.73, 3.35),
        (
            ("single", 0.14, 0.14, 0.96, 1.98, 0),
            ("desk", 1.54, 0.17, 1.02, 0.55, 0),
            ("chair", 1.82, 0.86, 0.49, 0.55, 180),
            ("cabinet", 1.95, 2.38, 0.58, 0.84, 90),
            ("rug", 0.60, 1.72, 1.08, 1.26, 0),
        ),
    ),
    "calisma-odasi": (
        "Çalışma odası",
        "Çalışma masası, sandalye, dolap, okuma koltuğu ve bitki.",
        (2.55, 2.83),
        (
            ("desk", 0.20, 0.16, 1.32, 0.61, 0),
            ("chair", 0.61, 0.94, 0.56, 0.56, 180),
            ("cabinet", 1.90, 0.15, 0.48, 1.01, 90),
            ("chair", 1.48, 1.89, 0.78, 0.72, 180),
            ("plant", 0.20, 2.05, 0.45, 0.45, 0),
        ),
    ),
    "mutfak": (
        "Tek duvar mutfağı",
        "Ocaklı tezgâh, evye, kiler dolabı, küçük masa ve sandalye.",
        (2.52, 3.17),
        (
            ("counter", 0.14, 0.16, 1.07, 0.62, 0),
            ("sink", 1.23, 0.16, 0.68, 0.62, 0),
            ("cabinet", 1.93, 0.16, 0.43, 0.62, 0),
            ("table", 0.32, 2.10, 0.85, 0.68, 0),
            ("chair", 1.28, 2.18, 0.48, 0.49, 90),
        ),
    ),
    "banyo": (
        "Banyo",
        "Duş, lavabolu dolap ve klozet.",
        (2.16, 2.52),
        (
            ("shower", 0.15, 0.15, 0.88, 0.88, 0),
            ("sink", 1.23, 0.15, 0.72, 0.53, 0),
            ("toilet", 0.17, 1.52, 0.68, 0.63, 270),
        ),
    ),
    "antre": (
        "Antre",
        "Portmanto, dresuar ve yolluk.",
        (1.69, 2.62),
        (
            ("cabinet", 0.14, 0.15, 0.42, 1.03, 270),
            ("counter", 0.14, 1.24, 0.43, 0.89, 270),
            ("rug", 0.70, 0.35, 0.74, 1.65, 0),
        ),
    ),
    "teras": (
        "Teras",
        "Küçük masa, iki sandalye ve iki saksı.",
        (2.42, 2.72),
        (
            ("table", 0.76, 0.93, 0.86, 0.72, 0),
            ("chair", 0.91, 0.32, 0.51, 0.51, 0),
            ("chair", 0.91, 1.75, 0.51, 0.51, 180),
            ("plant", 0.16, 1.95, 0.44, 0.45, 0),
            ("plant", 1.84, 1.95, 0.42, 0.45, 0),
        ),
    ),
}

ROOM_GROUPS = {
    key: {"name": name, "description": description}
    for key, (name, description, _, _) in _LAYOUTS.items()
}


def _wall_footprints(walls):
    for x, y, end_x, end_y, thickness in walls:
        edge = thickness / 2 + 0.03
        yield (
            min(x, end_x) - edge,
            min(y, end_y) - edge,
            abs(end_x - x) + edge * 2,
            abs(end_y - y) + edge * 2,
        )


def _door_clearances(level, along_margin=0.12):
    for opening in level["openings"]:
        kind = opening["kind"]
        if kind == "window":
            continue
        x, y, end_x, end_y, thickness = level["walls"][opening["wall"]]
        offset, width = opening["offset"], opening["width"]
        along = width / 2 + along_margin
        # Swing direction is not stored. Reserve approach space on both sides.
        # A door wider than 1.3 m is a pair of leaves (or a slider): each leaf
        # sweeps only half the opening, so do not reserve the full width.
        leaf = width / 2 if width >= 1.3 else width
        across = (max(0.85, leaf) if kind == "door" else 0.8) + thickness / 2
        if abs(end_x - x) > abs(end_y - y):
            center = x + math.copysign(offset, end_x - x)
            yield center - along, y - across, 2 * along, 2 * across
        else:
            center = y + math.copysign(offset, end_y - y)
            yield x - across, center - along, 2 * across, 2 * along


def _orient(items, width, depth, turns, mirror):
    for kind, x, y, w, d, angle in items:
        if mirror:
            x, angle = width - x - w, -angle
        positions = (
            (x, y, w, d),
            (depth - y - d, x, d, w),
            (width - x - w, depth - y - d, w, d),
            (y, width - x - w, d, w),
        )
        yield kind, *positions[turns], (angle + turns * 90) % 360


def _placements(room_rect, size, template):
    x, y, width, depth = room_rect
    w, d = size
    inset = 0.05
    positions = (0.5, 0, 1, 0.25, 0.75)
    for mirror, turns in product((False, True), range(4)):
        span_x, span_y = (d, w) if turns % 2 else (w, d)
        slack_x, slack_y = width - span_x - 2 * inset, depth - span_y - 2 * inset
        if min(slack_x, slack_y) < -1e-9:
            continue
        oriented = tuple(_orient(template, w, d, turns, mirror))
        for a, b in product(positions, repeat=2):
            left, top = x + inset + a * slack_x, y + inset + b * slack_y
            yield [
                {
                    "kind": kind,
                    "rotation": angle,
                    "rect": [round(left + u, 6), round(top + v, 6), item_width, item_depth],
                }
                for kind, u, v, item_width, item_depth, angle in oriented
            ]


def _route_bounds(rect, height):
    x, y, w, d = rect
    # Leave clearance for the camera body and furniture parts outside the footprint.
    margin = 0.16
    return (x - margin, y - margin, 0), (x + w + margin, y + d + margin, height)


def _route_segments(plan, floor, room_rect, has_walk):
    data = plan.get("tour")
    if not isinstance(data, dict):
        return []
    points = data.get("path")
    if has_walk:
        tour.validate_tour(plan)
        points = points + [
            pose.eye for frame, pose in enumerate(walk.poses(plan), 1) if frame > walk.JOIN
        ]
    elif (
        floor != 0
        or not isinstance(points, list)
        or not 4 <= len(points) <= 24
        or not all(vector(p, 3, -5000, 5000) for p in points)
    ):
        return []
    base = sum(level["height"] for level in plan["floors"][:floor])
    height = plan["floors"][floor]["height"]
    points = [(x, y, z - base) for x, y, z in points]
    bounds = _route_bounds(room_rect, height)
    return [
        (a, b) for a, b in zip(points, points[1:]) if tour._clip_interval(a, b, *bounds) is not None
    ]


def _blocks_route(items, segments, height):
    for item in items:
        if item["kind"] == "rug":
            continue
        bounds = _route_bounds(item["rect"], height)
        if any(tour._clip_interval(a, b, *bounds) is not None for a, b in segments):
            return True
    return False


def furnish_room(plan, floor, room, group):
    """Return a new plan with one complete group added to an empty room."""
    validate(plan)
    require(isinstance(group, str) and group in _LAYOUTS, "Mobilya grubu bulunamadı.")
    level = _at(plan["floors"], floor, "Kat")
    selected = _at(level["rooms"], room, "Oda")
    room_rect = selected["rect"]
    require(
        not any(_overlap(room_rect, item["rect"]) for item in level["items"]),
        "Bu odada eşya var. Mobilya grubu eklemek için boş bir oda seçin.",
    )
    _, _, size, template = _LAYOUTS[group]
    walls = [rect for rect in _wall_footprints(level["walls"]) if _overlap(room_rect, rect)]
    doors = [rect for rect in _door_clearances(level) if _overlap(room_rect, rect)]
    data = plan.get("tour")
    has_walk = isinstance(data, dict) and "walk" in data
    segments = _route_segments(plan, floor, room_rect, has_walk)
    placement_fits = False
    route_conflict = False
    for items in _placements(room_rect, size, template):
        placement_fits = True
        if any(
            any(_overlap(item["rect"], wall) for wall in walls)
            or (item["kind"] != "rug" and any(_overlap(item["rect"], door) for door in doors))
            for item in items
        ):
            continue
        if _blocks_route(items, segments, level["height"]):
            route_conflict = True
            continue
        result = deepcopy(plan)
        result["floors"][floor]["items"].extend(items)
        validate(result)
        if has_walk:
            walk.validate_walk(result)
        return result
    require(placement_fits, "Oda bu mobilya grubu için küçük. Daha geniş bir oda seçin.")
    require(not route_conflict, "Mobilya grubu mevcut kamera rotasını kapatıyor.")
    raise ValueError(
        "Bu grup için duvarları ve kapı geçişlerini açık bırakan bir yerleşim bulunamadı."
    )
