"""Suggest furnishings and an optional ground-floor walk in a copy of a plan."""

import math
import unicodedata
from collections import defaultdict
from copy import deepcopy
from heapq import heappop, heappush
from itertools import combinations, permutations, product

from planfilm.camera import tour, walk

from . import oblique_layout, rooms, route, stairs
from .adviser import _overlap
from .contract import STAIR_ROOM, approximate, takes_two_flights, validate, vector

_GROUPS = {
    "living": "salon",
    "dining": "yemek-odasi",
    "kitchen": "mutfak",
    "bedroom": "yatak-odasi",
    "bath": "banyo",
    "hall": "antre",
    "terrace": "teras",
    "study": "calisma-odasi",
}

# Each arrangement leaves a clear strip alongside its main furniture zone.
# The everyday room groups remain the fallback when an opening cuts into it.
_LARGE = {
    "living": (
        (4.70, 3.86),
        ("sofa", 0.92, 0.24, 2.22, 0.86, 0),
        ("rug", 0.92, 1.04, 2.25, 1.61, 0),
        ("coffee", 1.49, 1.55, 1.12, 0.52, 0),
        ("chair", 0.15, 1.38, 0.75, 0.79, 270),
        ("chair", 3.34, 1.43, 0.79, 0.78, 90),
        ("tv", 1.31, 2.89, 1.53, 0.35, 180),
        ("counter", 0.16, 2.74, 0.42, 0.91, 270),
        ("plant", 3.86, 2.84, 0.44, 0.44, 0),
    ),
    "kitchen": (
        (4.45, 4.13),
        ("counter", 0.16, 0.18, 1.38, 0.62, 0),
        ("sink", 1.58, 0.18, 0.86, 0.62, 0),
        ("counter", 2.48, 0.18, 0.72, 0.62, 0),
        ("cabinet", 3.24, 0.18, 0.69, 0.64, 0),
        ("island", 1.17, 1.88, 1.88, 0.81, 180),
        ("chair", 1.43, 2.96, 0.49, 0.52, 180),
        ("chair", 2.31, 2.96, 0.49, 0.52, 180),
        ("plant", 3.76, 3.39, 0.44, 0.44, 0),
    ),
    "bedroom": (
        (4.45, 4.28),
        ("bed", 0.85, 0.24, 1.71, 2.10, 0),
        ("cabinet", 0.24, 0.26, 0.43, 0.45, 0),
        ("cabinet", 2.74, 0.26, 0.43, 0.45, 0),
        ("rug", 0.57, 0.88, 2.50, 1.97, 0),
        ("cabinet", 3.64, 0.29, 0.60, 1.68, 90),
        ("chair", 0.29, 3.08, 0.81, 0.77, 180),
        ("desk", 2.73, 3.57, 1.22, 0.55, 180),
        ("chair", 3.07, 2.86, 0.50, 0.49, 0),
        ("plant", 0.20, 2.53, 0.42, 0.42, 0),
    ),
    "bath": (
        (3.46, 3.34),
        ("shower", 0.17, 0.18, 0.85, 0.90, 0),
        ("tub", 1.46, 0.20, 1.66, 0.75, 0),
        ("toilet", 0.19, 1.85, 0.67, 0.61, 270),
        ("sink", 2.33, 1.86, 0.86, 0.57, 180),
        ("plant", 2.86, 2.76, 0.39, 0.39, 0),
    ),
    "terrace": (
        (4.63, 4.04),
        ("table", 0.31, 1.16, 1.42, 0.75, 0),
        ("chair", 0.44, 0.45, 0.46, 0.49, 0),
        ("chair", 1.14, 0.45, 0.46, 0.49, 0),
        ("chair", 0.44, 2.12, 0.46, 0.49, 180),
        ("chair", 1.14, 2.12, 0.46, 0.49, 180),
        ("chair", 3.00, 0.36, 0.81, 0.78, 0),
        ("coffee", 3.11, 1.46, 0.65, 0.51, 0),
        ("chair", 3.00, 2.27, 0.81, 0.80, 180),
        ("plant", 0.20, 3.25, 0.56, 0.56, 0),
        ("plant", 3.88, 3.32, 0.55, 0.52, 0),
    ),
    "study": (
        (4.17, 3.69),
        ("desk", 0.34, 0.23, 1.53, 0.64, 0),
        ("chair", 0.83, 1.01, 0.53, 0.51, 180),
        ("cabinet", 3.40, 0.21, 0.55, 1.42, 90),
        ("rug", 1.67, 2.00, 1.78, 1.47, 0),
        ("chair", 2.65, 2.41, 0.80, 0.76, 90),
        ("coffee", 1.79, 2.49, 0.49, 0.52, 0),
        ("plant", 0.25, 2.91, 0.48, 0.48, 0),
    ),
    "play": (
        (3.51, 3.48),
        ("sofa", 0.25, 0.21, 1.47, 0.78, 0),
        ("rug", 0.40, 1.06, 1.46, 1.45, 0),
        ("coffee", 0.67, 1.38, 0.89, 0.59, 0),
        ("desk", 2.31, 0.32, 0.99, 0.53, 0),
        ("chair", 2.56, 1.02, 0.48, 0.53, 180),
        ("cabinet", 0.18, 2.39, 0.46, 0.88, 270),
        ("plant", 2.91, 2.77, 0.43, 0.43, 0),
    ),
    "closet": (
        (2.68, 2.29),
        ("cabinet", 0.19, 0.15, 0.54, 1.67, 270),
        ("cabinet", 1.04, 0.16, 1.43, 0.49, 0),
        ("chair", 1.91, 1.44, 0.63, 0.58, 180),
    ),
}

# Deep, narrow cells get their own arrangement with an aisle alongside.
_LONG = {
    # A dining end and a seating end with an open path alongside both.
    "living": (
        (4.45, 6.83),
        ("table", 0.93, 0.95, 1.84, 0.89, 0),
        ("chair", 1.14, 0.28, 0.5, 0.5, 0),
        ("chair", 2.05, 0.28, 0.5, 0.5, 0),
        ("chair", 1.14, 2.04, 0.5, 0.5, 180),
        ("chair", 2.05, 2.04, 0.5, 0.5, 180),
        ("chair", 0.27, 1.14, 0.5, 0.5, 270),
        ("chair", 2.95, 1.14, 0.5, 0.5, 90),
        ("chair", 0.47, 3.43, 0.77, 0.77, 0),
        ("chair", 1.82, 3.43, 0.77, 0.77, 0),
        ("rug", 0.40, 4.15, 2.39, 2.27, 0),
        ("sofa", 0.24, 4.56, 0.82, 1.97, 270),
        ("coffee", 1.47, 4.90, 0.55, 1.09, 0),
        ("tv", 2.86, 4.76, 0.38, 1.46, 90),
        ("plant", 3.22, 6.23, 0.40, 0.40, 0),
    ),
    "kitchen": (
        (5.11, 2.89),
        ("counter", 0.16, 0.15, 1.44, 0.61, 0),
        ("sink", 1.64, 0.15, 0.87, 0.61, 0),
        ("counter", 2.55, 0.15, 0.76, 0.61, 0),
        ("cabinet", 3.35, 0.15, 0.70, 0.62, 0),
        ("island", 1.48, 1.66, 1.68, 0.64, 180),
        ("chair", 3.39, 1.73, 0.47, 0.48, 90),
        ("plant", 4.31, 0.27, 0.42, 0.42, 0),
    ),
    "terrace": (
        (3.52, 4.85),
        ("table", 0.79, 0.90, 1.49, 0.73, 0),
        ("chair", 0.94, 0.23, 0.47, 0.50, 0),
        ("chair", 1.65, 0.23, 0.47, 0.50, 0),
        ("chair", 0.94, 1.81, 0.47, 0.50, 180),
        ("chair", 1.65, 1.81, 0.47, 0.50, 180),
        ("chair", 0.27, 3.16, 0.80, 0.78, 270),
        ("coffee", 1.31, 3.25, 0.74, 0.57, 0),
        ("chair", 2.31, 3.16, 0.80, 0.78, 90),
        ("plant", 0.28, 4.13, 0.51, 0.48, 0),
    ),
}

# One row of fixtures along a single wall for cells too shallow for the compact group
# (a bath about 2.3 m by 1.4 m): shower, toilet and basin side by side.
_NARROW = {
    "bath": (
        (2.2, 0.8),
        ("shower", 0.09, 0.05, 0.73, 0.7, 0),
        ("toilet", 0.88, 0.05, 0.60, 0.58, 0),
        ("sink", 1.54, 0.05, 0.53, 0.46, 0),
    ),
}

# Furniture with room to approach it for cells too small for a full group.
_COMPACT = {
    "living": (
        (1.92, 2.30),
        ("sofa", 0.12, 0.14, 1.65, 0.75, 0),
        ("coffee", 0.52, 1.32, 0.75, 0.42, 0),
    ),
    "dining": (
        (1.90, 2.34),
        ("table", 0.42, 0.74, 1.05, 0.68, 0),
        ("chair", 0.70, 0.16, 0.47, 0.45, 0),
        ("chair", 0.70, 1.58, 0.47, 0.45, 180),
    ),
    "kitchen": (
        (2.12, 1.55),
        ("counter", 0.13, 0.15, 1.07, 0.60, 0),
        ("sink", 1.23, 0.15, 0.74, 0.60, 0),
    ),
    "bedroom": (
        (1.54, 2.65),
        ("single", 0.14, 0.15, 0.93, 1.93, 0),
        ("coffee", 1.10, 0.15, 0.30, 0.36, 0),
    ),
    "bath": (
        (1.64, 2.09),
        ("shower", 0.15, 0.14, 0.73, 0.76, 0),
        ("sink", 0.99, 0.15, 0.53, 0.48, 0),
        ("toilet", 0.15, 1.35, 0.60, 0.61, 270),
    ),
    "terrace": (
        (1.43, 2.08),
        ("table", 0.32, 0.65, 0.78, 0.66, 0),
        ("chair", 0.47, 1.42, 0.49, 0.48, 180),
    ),
    "hall": ((0.96, 2.08), ("rug", 0.16, 0.16, 0.61, 1.65, 0)),
    "study": (
        (1.43, 1.83),
        ("desk", 0.12, 0.13, 1.15, 0.53, 0),
        ("chair", 0.46, 0.86, 0.52, 0.50, 180),
    ),
    "play": (
        (2.36, 2.65),
        ("chair", 0.17, 0.20, 0.78, 0.76, 0),
        ("rug", 0.39, 0.87, 1.50, 1.40, 0),
        ("coffee", 0.72, 1.16, 0.85, 0.56, 0),
        ("cabinet", 1.76, 0.14, 0.45, 0.83, 90),
    ),
    "closet": ((1.43, 1.91), ("cabinet", 0.15, 0.15, 0.53, 1.58, 270)),
}

# A shallow living cell: sofa and coffee table facing a TV unit across the long side.
_COMPACT_TV = (
    (3.30, 1.95),
    ("sofa", 0.12, 0.15, 0.75, 1.65, 270),
    ("coffee", 1.10, 0.60, 0.42, 0.75, 270),
    ("tv", 2.88, 0.38, 0.38, 1.20, 90),
)
# Templates that are used only when they are wall-backed, never as a fallback.
_STRICT = {_COMPACT_TV[0]}

_STAIR_LAYOUT = (
    (2.14, 3.42),
    (
        ("stairs", 0.13, 0.13, 0.92, 3.16, 0),
        ("stairs", 1.09, 0.13, 0.92, 3.16, 180),
    ),
)
_NARROW_STAIR_LAYOUT = (
    (1.97, 3.42),
    (
        ("stairs", 0.12, 0.13, 0.85, 3.16, 0),
        ("stairs", 1.00, 0.13, 0.85, 3.16, 180),
    ),
)

_ROOM_WORDS = {
    "bath": ("banyo", "wc", "tuvalet", "bathroom", "bath", "lavabo", "dus"),
    "stairs": ("merdiven", "stair", "stairs", "stairwell"),
    "closet": ("giyinme", "gardrop", "depo", "kiler", "closet", "storage"),
    "terrace": ("teras", "balkon", "veranda", "terrace", "balcony", "patio"),
    "hall": ("antre", "hol", "koridor", "giris", "hall", "hallway", "entry"),
    "study": ("calisma", "ofis", "kutuphane", "study", "office"),
    "play": ("oyun", "playroom"),
    "bedroom": ("yatak", "ebeveyn", "cocuk", "genc", "bedroom"),
    "living": ("salon", "oturma", "living", "lounge"),
    "kitchen": ("mutfak", "kitchen"),
    "dining": ("yemek", "dining"),
}


def _words(name):
    plain = unicodedata.normalize("NFKD", name.casefold().replace("ı", "i"))
    return "".join(char for char in plain if not unicodedata.combining(char)).split()


def _shared_edge(a, b):
    """Yield overlapping spans on the touching sides of two floor cells."""
    for axis in range(2):
        cross = 1 - axis
        low = max(a[cross], b[cross])
        high = min(a[cross] + a[cross + 2], b[cross] + b[cross + 2])
        if high - low <= 0.35:
            continue
        for left, right in ((a, b), (b, a)):
            end = left[axis] + left[axis + 2]
            if abs(end - right[axis]) <= 0.03:
                yield axis, (end + right[axis]) / 2, low, high, left is a


def _room_groups(level):
    """Keep separately tiled cells of the same named room together."""
    cells = level["rooms"]
    names = defaultdict(list)
    for i, cell in enumerate(cells):
        names[cell["kind"], cell["name"]].append(i)
    for same_name in names.values():
        remaining = set(same_name)
        while remaining:
            group = [min(remaining)]
            remaining.remove(group[0])
            for i in group:
                adjacent = [
                    j
                    for j in sorted(remaining)
                    if any(
                        not _partitioned(level, axis, edge, low, high)
                        for axis, edge, low, high, _ in _shared_edge(
                            cells[i]["rect"], cells[j]["rect"]
                        )
                    )
                ]
                group.extend(adjacent)
                remaining.difference_update(adjacent)
            yield sorted(group, key=lambda i: -math.prod(cells[i]["rect"][2:]))


def _partitioned(level, axis, edge, low, high):
    """Repeated labels across a separating wall describe different rooms."""
    for wall in level.get("walls", ()):
        if max(abs(wall[i] - edge) for i in (axis, axis + 2)) > 0.03:
            continue
        begin, end = sorted((wall[1 - axis], wall[3 - axis]))
        if min(end, high) - max(begin, low) >= 0.6 * (high - low):
            return True
    return False


def _infer(level, floor, groups):
    """Guess roles of unnamed cells from general architectural evidence only.

    Explicitly named rooms keep their role. Unknown cells are judged by their
    largest wall-free regular area, daylight and access; when the evidence is
    weak a cell stays unclassified so that it is reviewed instead of furnished.
    """
    cells = level["rooms"]
    known = {cell["kind"] for cell in cells}
    door_rooms = set()
    # Per cell: (neighbour cell or None for outside, open passage?, width).
    links = defaultdict(list)
    accesses = [
        opening
        for opening in level["openings"]
        if opening["kind"] != "window" and opening["wall"] not in level.get("parapets", [])
    ]
    for opening, (first, second) in zip(accesses, _opening_sides(level)):
        a = route._room(level, *first)
        b = route._room(level, *second)
        if a != b:
            door_rooms.update((a, b))
            open_passage = opening["kind"] != "door"
            for here, there in ((a, b), (b, a)):
                if here is not None:
                    links[here].append((there, open_passage, opening.get("width", 0)))
    # Daylight per cell from windows a person can see out of. Narrow or high
    # strip windows are typical of bathrooms, stores and service rooms.
    light = defaultdict(float)
    windows = 0
    for opening in level["openings"]:
        if opening["kind"] != "window" or opening["wall"] in level.get("parapets", []):
            continue
        windows += 1
        if opening.get("width", 0) < 0.7 or opening.get("sill", 0.86) >= 1.4:
            continue
        cx, cy, horizontal, half_depth = _opening_center(level, opening)
        distance = half_depth + 0.17
        dx, dy = (0, distance) if horizontal else (distance, 0)
        for x, y in ((cx - dx, cy - dy), (cx + dx, cy + dy)):
            i = route._room(level, x, y)
            if i is not None:
                light[i] += opening["width"]
    # Without any traced glazing, daylight cannot discriminate between rooms.
    glazed_floor = windows >= 2

    def area_of(i):
        return math.prod(cells[i]["rect"][2:])

    def usable(i):
        """Largest piece of a cell left between interior walls crossing most of it."""
        rect = cells[i]["rect"]
        cuts = ([rect[0], rect[0] + rect[2]], [rect[1], rect[1] + rect[3]])
        for wall in level.get("walls", ()):
            for axis in range(2):
                if abs(wall[axis] - wall[axis + 2]) > 0.03:
                    continue
                at = wall[axis]
                if not rect[axis] + 0.3 < at < rect[axis] + rect[axis + 2] - 0.3:
                    continue
                cross = 1 - axis
                begin, end = sorted((wall[cross], wall[cross + 2]))
                span = min(end, rect[cross] + rect[cross + 2]) - max(begin, rect[cross])
                if span >= 0.5 * rect[cross + 2]:
                    cuts[axis].append(at)
        xs, ys = sorted(cuts[0]), sorted(cuts[1])
        return max((b - a) * (d - c) for a, b in zip(xs, xs[1:]) for c, d in zip(ys, ys[1:]))

    def body(group):
        """The main cell and substantial parts, without thin circulation fragments."""
        main = area_of(group[0])
        return [
            i
            for i in group
            if i == group[0] or (min(cells[i]["rect"][2:]) >= 1.8 and area_of(i) >= 0.4 * main)
        ]

    def public(group):
        """Circulation: several open passages, or a threshold that is also open inward."""
        members = set(group)
        reached, open_to = set(), set()
        for i in body(group):
            for there, open_passage, _ in links[i]:
                if there in members:
                    continue
                reached.add(there)
                if open_passage:
                    open_to.add(there)
            for j, other in enumerate(cells):
                if j in members:
                    continue
                for axis, edge, low, high, _ in _shared_edge(cells[i]["rect"], other["rect"]):
                    if not _partitioned(level, axis, edge, low, high):
                        reached.add(j)
                        open_to.add(j)
        inward = open_to - {None}
        return (
            len(open_to) >= 2
            or (len(reached) >= 3 and bool(open_to))
            or (None in reached and bool(inward))
        )

    def wide(group):
        """What a room is joined to by a doorless opening of 1.2 m or more."""
        return [
            there
            for i in group
            for there, open_passage, width in links[i]
            if open_passage and width >= 1.2
        ]

    def living_score(group):
        members = set(group)
        room = sum(usable(i) for i in group if min(cells[i]["rect"][2:]) >= 2.35)
        if not room:
            return None
        daylight = min(4.0, sum(light[i] for i in group))
        wide_access = any(there not in members for there in wide(group))
        terrace = any(
            there is not None and cells[there]["kind"] == "terrace"
            for i in group
            for there, _, _ in links[i]
        ) or any(
            other["kind"] == "terrace" and any(_shared_edge(cells[i]["rect"], other["rect"]))
            for i in group
            for other in cells
        )
        return room + 1.5 * daylight + 2.0 * wide_access + 3.0 * terrace

    candidates = []
    for group in groups:
        cell = cells[group[0]]
        if cell["kind"] != "other" or any(
            _overlap(cells[i]["rect"], item["rect"]) for i in group for item in level["items"]
        ):
            continue
        words = _words(cell["name"])
        # "Diğer alan" is the user's own answer in the Studio: none of the roles known here.
        if {"garaj", "garage", "diger"}.intersection(words):
            continue
        kind = next(
            (kind for kind, keys in _ROOM_WORDS.items() if any(key in words for key in keys)),
            None,
        )
        area = sum(math.prod(cells[i]["rect"][2:]) for i in group)
        width = min(cell["rect"][2:])
        if kind is None:
            if (
                width < 1.55
                and area >= 2.4
                and any(
                    any(_shared_edge(cells[i]["rect"], other["rect"]))
                    for i in group
                    for other in cells
                    if other["rect"] != cells[i]["rect"]
                )
            ):
                kind = "hall"
            else:
                candidates.append((group, area, width))
        if kind:
            known.add(kind)
            for i in group:
                cells[i]["kind"] = kind
                if (
                    kind == "hall"
                    and cells[i]["name"].startswith("Oda ")
                    and cells[i]["name"][4:].isdigit()
                ):
                    cells[i]["name"] = "Geçiş alanı"

    def assign(kind, eligible, *, largest=True, needs_door=False):
        match = [
            candidate
            for candidate in candidates
            if eligible(*candidate[1:])
            and (not needs_door or door_rooms.intersection(candidate[0]))
        ]
        if kind in known or not match:
            return
        group, area, width = (max if largest else min)(match, key=lambda candidate: candidate[1])
        candidates.remove((group, area, width))
        for i in group:
            cells[i]["kind"] = kind

    if floor == 0 and "living" not in known:
        # The lounge is the widest regular, daylit and openly reached area. Thin
        # corridor fragments and parts cut off by interior walls do not count.
        scored = [
            (score, candidate[1], -n, candidate)
            for n, candidate in enumerate(candidates)
            if candidate[1] >= 12 and candidate[2] >= 2.35
            for score in (living_score(candidate[0]),)
            if score is not None
        ]
        if scored:
            *_, best = max(scored)
            candidates.remove(best)
            known.add("living")
            for i in best[0]:
                cells[i]["kind"] = "living"
    if floor == 0:
        if len(groups) >= 3:
            assign(
                "kitchen",
                lambda area, width: 7 <= area <= 18 and width >= 2,
                largest=False,
                needs_door=True,
            )
    if len(groups) >= 3:
        assign(
            "bath",
            lambda area, width: 2.8 <= area <= 6.5 and width >= 1.5,
            largest=False,
            needs_door=True,
        )
    for group, area, width in candidates:
        # Missing lettering on a technical sheet is not bedroom evidence.
        # Leave those cells available for explicit review instead of placing a bed.
        if level.get("px_per_m") and any(r["kind"] in ("stairs", "terrace") for r in cells):
            continue
        if not (area >= 7.5 and width >= 1.8 and door_rooms.intersection(group)):
            continue
        # A habitable room needs a real window. When the drawing shows glazing,
        # a windowless or strip-window cell is a bath, store or passage.
        if glazed_floor and not any(light[i] for i in body(group)):
            continue
        # Entrances and halls open to several rooms offer no privacy for a bed.
        if public(group):
            continue
        # A daylit room behind a wide opening of the lounge or dining room, such as a sun
        # porch, belongs to them: nobody sleeps in sight of the table.
        shared = any(
            there is not None and cells[there]["kind"] in ("living", "dining")
            for there in wide(group)
        )
        for i in group:
            cells[i]["kind"] = "living" if shared else "bedroom"


def _templates(kind, name, hint=None):
    group = _GROUPS.get(kind)
    if kind == "bedroom" and any(word in ("cocuk", "genc", "tek") for word in _words(name)):
        group = "genc-odasi"
    if kind == "living" and hint == "dining_table":
        size, *items = _LONG[kind]
        yield size, items
    if kind == "bedroom" and hint == "paired_beds":
        yield (
            (3.93, 4.12),
            (
                ("single", 0.28, 0.18, 0.95, 2.00, 0),
                ("single", 2.27, 0.18, 0.95, 2.00, 0),
                ("rug", 1.00, 1.30, 1.44, 1.60, 0),
                ("desk", 0.94, 3.38, 1.04, 0.55, 180),
                ("desk", 2.00, 3.38, 1.04, 0.55, 180),
                ("chair", 1.22, 2.69, 0.48, 0.49, 0),
                ("chair", 2.28, 2.69, 0.48, 0.49, 0),
                ("cabinet", 1.44, 0.19, 0.57, 0.50, 0),
            ),
        )
        # Keep an aisle between the beds and 0.81 m beyond their feet,
        # including when the template is rotated across a narrow room.
        yield (
            (2.94, 2.94),
            (
                ("single", 0.12, 0.14, 0.91, 1.99, 0),
                ("single", 1.91, 0.14, 0.91, 1.99, 0),
                ("rug", 1.09, 0.69, 0.76, 1.55, 0),
            ),
        )
    if kind in _LARGE and group != "genc-odasi":
        size, *items = _LARGE[kind]
        yield size, items
    if kind in _LONG and kind != "living":
        size, *items = _LONG[kind]
        yield size, items
    if group:
        yield rooms._LAYOUTS[group][2:]
    if kind == "living":
        # A cell too shallow for the salon group still gets a TV, but only where the
        # unit backs onto a drawn wall (see _STRICT).
        size, *items = _COMPACT_TV
        yield size, items
    if kind in _COMPACT:
        size, *items = _COMPACT[kind]
        yield size, items


def _obstacles(level, rect, *, stairs=False):
    walls = [wall for wall in rooms._wall_footprints(level["walls"]) if _overlap(rect, wall)]
    doors = (
        [] if stairs else [door for door in rooms._door_clearances(level) if _overlap(rect, door)]
    )
    windows = []
    if not stairs:
        for opening in level["openings"]:
            if opening["kind"] != "window":
                continue
            x, y, horizontal, half_depth = _opening_center(level, opening)
            along, across = opening["width"] / 2, half_depth + 0.38
            w, d = (along, across) if horizontal else (across, along)
            glass = x - w, y - d, 2 * w, 2 * d
            if _overlap(rect, glass):
                windows.append((glass, opening.get("sill", 0.86)))
    return walls, doors, windows


def _blocks_glass(level, item, windows):
    if not windows:
        return False
    kind = item["kind"]
    if kind == "cabinet":
        x, y, w, d = item["rect"]
        room = route._room(level, x + w / 2, y + d / 2, boundary=True)
        bedside = (
            room is not None and level["rooms"][room]["kind"] == "bedroom" and max(w, d) < 0.78
        )
        top = 0.94 if bedside else min(2.19, level["height"] - 0.2)
    elif kind == "tv":
        top = 1.18
    else:
        return False
    return any(top > sill + 0.08 and _overlap(item["rect"], glass) for glass, sill in windows)


def _fits_items(level, items, obstacles, protected):
    walls, doors, windows = obstacles
    return (
        len(level["items"]) + len(items) <= 400
        and not any(
            not vector(item["rect"], 4)
            or any(_overlap(item["rect"], wall) for wall in walls)
            or (item["kind"] != "rug" and any(_overlap(item["rect"], door) for door in doors))
            or _blocks_glass(level, item, windows)
            or any(_overlap(item["rect"], existing["rect"]) for existing in level["items"])
            for item in items
        )
        and not rooms._blocks_route(items, protected, level["height"])
    )


def _open_approaches(level, room):
    """Keep a passable approach where a hall joins an open room without a door."""
    if room["kind"] != "hall":
        return []
    rect = room["rect"]
    z = min(1.4, level["height"] - 0.25)
    result = []
    for other in level["rooms"]:
        if other is room or other["kind"] in ("stairs", "terrace"):
            continue
        for axis, edge, low, high, forward in _shared_edge(rect, other["rect"]):
            if high - low < 0.72:
                continue
            depth = min(1.05, rect[axis + 2] * 0.58)
            for frac in (0.5, 0.25, 0.75):
                along = low + frac * (high - low)
                sign = 1 if forward else -1
                a, b = (edge - sign * depth, along), (edge + sign * 0.25, along)
                if axis == 1:
                    a, b = a[::-1], b[::-1]
                if _can_walk(level, a, b, z):
                    result.append(((*a, z), (*b, z)))
                    break
    return result


def _place(level, room, templates, protected):
    rect = room["rect"]
    obstacles = _obstacles(level, rect)
    protected = protected + _open_approaches(level, room)
    kitchen = room["kind"] == "kitchen"
    living = room["kind"] == "living"
    bedroom = room["kind"] == "bedroom"
    soft = None
    for size, template in templates:
        fallback, best = None, None
        if kitchen and size == _COMPACT["kitchen"][0]:
            # A small kitchen is one continuous run on a drawn wall, fridge and all,
            # before the two-piece fallback is considered.
            run = _kitchen_run(level, room, protected)
            if run:
                return run
        for items in rooms._placements(rect, size, template):
            if _fits_items(level, items, obstacles, protected):
                if living or bedroom:
                    # Keep the first fit only when no position backs the TV (or the bed
                    # heads) onto a drawn wall, as the layout rules ask.
                    if _wall_backed(obstacles[0], items, living) and (
                        (living and size not in _STRICT)
                        or _usable(level, rect, obstacles[0], items)
                    ):
                        return items
                    if size not in _STRICT:
                        fallback = fallback or items
                    continue
                if not kitchen:
                    return items
                # A kitchen run belongs against a drawn wall, not along the
                # open edge to a dining or living room, and as close to it as
                # fits. Keep the first fit only when no orientation of this
                # template backs onto a wall.
                gap = _backed(level, items)
                if gap is not None and (best is None or gap < best[0] - 1e-6):
                    best = gap, items
        if bedroom and fallback and not best:
            # Poorly placed here: a smaller template may still be placed properly.
            soft = soft or fallback
            continue
        if best or fallback:
            return best[1] if best else fallback
    if soft:
        return soft
    if room["kind"] in _NARROW:
        # Too shallow for the usual approach zone in front of the door: a single row of
        # fixtures may use the outer part of it, with 50 cm kept clear at the door itself.
        walls, doors, windows = obstacles
        obstacles = walls, [_near_door(door) for door in doors], windows
        size, *template = _NARROW[room["kind"]]
        best = None
        for items in rooms._placements(rect, size, template):
            if _fits_items(level, items, obstacles, protected):
                # Keep the row against a wall so the floor in front stays one open band.
                gap = min(_rect_gap(item["rect"], wall) for item in items for wall in walls)
                if best is None or gap < best[0] - 1e-6:
                    best = gap, items
        if best:
            return best[1]
    return []


def _rect_gap(a, b):
    dx = max(a[0] - b[0] - b[2], b[0] - a[0] - a[2], 0)
    dy = max(a[1] - b[1] - b[3], b[1] - a[1] - a[3], 0)
    return max(dx, dy)


def _near_door(zone, depth=0.5):
    """The half of a door's approach zone that touches the door."""
    x, y, w, d = zone
    if d >= w:
        return x, y + d / 2 - depth, w, 2 * depth
    return x + w / 2 - depth, y, 2 * depth, d


def _overlap_area(a, b):
    return max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(
        0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    )


def _usable(level, room_rect, walls, items):
    """Every new piece has open floor within 55 cm that joins the room's main walkway.

    Mirrors how a room is judged on its own: a walkway needs 28 cm to the nearest solid
    on each side, and a piece that only touches a sealed-off pocket cannot be used.
    """
    step, keep, near = 0.1, 0.28, 0.55
    x0, y0, w, d = room_rect
    nx, ny = max(1, int(w / step)), max(1, int(d / step))
    solid = [i["rect"] for i in list(level["items"]) + list(items) if i["kind"] != "rug"]
    solid = [r for r in solid if _overlap(r, room_rect)]
    blockers = [(r, keep) for r in solid] + [(wall, keep) for wall in walls]
    free = [[False] * nx for _ in range(ny)]
    for j in range(ny):
        py = y0 + (j + 0.5) * d / ny
        for i in range(nx):
            px = x0 + (i + 0.5) * w / nx
            free[j][i] = (
                x0 + 0.23 <= px <= x0 + w - 0.23
                and y0 + 0.23 <= py <= y0 + d - 0.23
                and not any(
                    r[0] - g < px < r[0] + r[2] + g and r[1] - g < py < r[1] + r[3] + g
                    for r, g in blockers
                )
            )
    label = [[0] * nx for _ in range(ny)]
    sizes, count = {}, 0
    for j in range(ny):
        for i in range(nx):
            if not free[j][i] or label[j][i]:
                continue
            count += 1
            label[j][i], stack, size = count, [(j, i)], 0
            while stack:
                cj, ci = stack.pop()
                size += 1
                for nj, ni in ((cj + 1, ci), (cj - 1, ci), (cj, ci + 1), (cj, ci - 1)):
                    if 0 <= nj < ny and 0 <= ni < nx and free[nj][ni] and not label[nj][ni]:
                        label[nj][ni] = count
                        stack.append((nj, ni))
            sizes[count] = size
    if not sizes:
        return False
    main = max(sizes, key=sizes.get)
    for item in items:
        if item["kind"] in ("rug", "plant", "tv", "stairs"):
            continue
        x, y, iw, idp = item["rect"]
        if not any(
            label[j][i] == main
            and x - near <= x0 + (i + 0.5) * w / nx <= x + iw + near
            and y - near <= y0 + (j + 0.5) * d / ny <= y + idp + near
            for j in range(ny)
            for i in range(nx)
        ):
            return False
    return True


def _wall_backed(walls, items, living):
    """Every TV unit (living) or bed head (bedroom) has a drawn wall right behind it."""
    for item in items:
        x, y, w, d = item["rect"]
        if living and item["kind"] == "tv":
            probe = (x - 0.3, y - 0.3, w + 0.6, d + 0.6)
            if not any(_overlap_area(probe, wall) >= 0.1 for wall in walls):
                return False
        elif not living and item["kind"] in ("bed", "single"):
            # Rotation 0 faces down, so the head is the top edge; 90 faces left, etc.
            strip = {
                0: (x, y - 0.18, w, 0.18),
                90: (x + w, y, 0.18, d),
                180: (x, y + d, w, 0.18),
                270: (x - 0.18, y, 0.18, d),
            }.get(item.get("rotation", 0) % 360)
            # Half of the head's length must lie within 18 cm of a wall (3 cm of it inside).
            if strip and not any(
                _overlap_area(strip, wall) >= 0.5 * 0.03 * max(strip[2], strip[3]) for wall in walls
            ):
                return False
    return True


_RUN = ("counter", "sink", "cabinet")


def _backed(level, items):
    """Widest gap behind the run when every counter, sink and cabinet has a wall
    behind most of its back, else None."""
    walls = list(rooms._wall_footprints(level["walls"]))
    reach = 0.3
    widest = 0.0
    for item in items:
        if item["kind"] not in _RUN:
            continue
        x, y, w, d = item["rect"]
        turn = item.get("rotation", 0) % 360
        # Rotation 0 faces down, so its back is the top edge; 90 faces left, etc.
        probe = {
            0: (x, y - reach, w, reach),
            90: (x + w, y, reach, d),
            180: (x, y + d, w, reach),
            270: (x - reach, y, reach, d),
        }.get(turn)
        if probe is None:
            return None
        axis = 0 if turn in (0, 180) else 1
        length = probe[axis + 2]
        behind = [wall for wall in walls if _overlap(probe, wall)]
        covered = max(
            (
                min(probe[axis] + length, wall[axis] + wall[axis + 2]) - max(probe[axis], wall[axis])
                for wall in behind
            ),
            default=0,
        )
        if covered < 0.5 * length:
            return None
        depth = 1 - axis
        if turn in (0, 270):
            # Back on the low side: distance from the wall's far face to the item.
            gap = min(item["rect"][depth] - (wall[depth] + wall[depth + 2]) for wall in behind)
        else:
            gap = min(wall[depth] - (item["rect"][depth] + item["rect"][depth + 2]) for wall in behind)
        widest = max(widest, gap)
    return widest


# Pieces of a kitchen run: (kind, narrowest, widest) along the wall. A counter wider than
# 0.93 m is drawn with a hob. The tall cabinet is the fridge-freezer column.
_RUN_DEPTH = 0.60
_RUN_PIECES = {
    "fridge": ("cabinet", 0.66, 0.76),
    "hob": ("counter", 0.96, 1.25),
    "work": ("counter", 0.45, 0.90),
    "sink": ("sink", 0.78, 1.10),
}
# Orders along the wall, longest first: hob and sink with a worktop between them.
_RUN_ORDERS = (
    ("fridge", "work", "hob", "work", "sink", "work"),
    ("fridge", "hob", "work", "sink", "work"),
    ("fridge", "hob", "work", "sink"),
    ("hob", "work", "sink", "work"),
    ("fridge", "hob", "sink"),
    ("hob", "work", "sink"),
    ("hob", "sink"),
)
_RUN_LONGEST = 4.5


def _run_sides(level, rect, walls):
    """Free stretches of drawn wall along a cell's four edges.

    Yields (rotation, face, low, high): the room-side face of the wall, the stretch along
    it and the rotation of a piece that stands against it (rotation 0 faces down, so its
    back is the top edge; 90 faces left, and so on).
    """
    x, y, w, d = rect
    reach = 0.12
    for rotation, axis, edge in ((0, 1, y), (180, 1, y + d), (270, 0, x), (90, 0, x + w)):
        cross = 1 - axis
        low, high = rect[cross] + 0.03, rect[cross] + rect[cross + 2] - 0.03
        spans = []
        for wall in walls:
            if wall[axis + 2] > 0.5 or not wall[axis] - reach <= edge <= wall[axis] + wall[axis + 2] + reach:
                continue
            spans.append((max(low, wall[cross]), min(high, wall[cross] + wall[cross + 2])))
        spans = sorted(span for span in spans if span[1] - span[0] > 0.3)
        merged = []
        for a, b in spans:
            if merged and a <= merged[-1][1] + 0.12:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        if not merged:
            continue
        face_walls = [
            wall
            for wall in walls
            if wall[axis + 2] <= 0.5 and wall[axis] - reach <= edge <= wall[axis] + wall[axis + 2] + reach
        ]
        # The face is where the wall's thickness ends inside the room.
        if rotation in (0, 270):
            face = max(wall[axis] + wall[axis + 2] for wall in face_walls)
        else:
            face = min(wall[axis] for wall in face_walls)
        for a, b in merged:
            # Start and stop at the walls that close the stretch, not inside their thickness.
            for wall in walls:
                if wall[cross + 2] <= 0.5 and wall[axis] - 0.7 < edge < wall[axis] + wall[axis + 2] + 0.7:
                    end = wall[cross] + wall[cross + 2]
                    if a - 0.3 < end <= a + 0.3:
                        a = max(a, end)
                    if b - 0.3 <= wall[cross] < b + 0.3:
                        b = min(b, wall[cross])
            if b - a > 0.3:
                yield rotation, face, a, b


def _run_widths(order, length):
    """Widths filling ``length`` m exactly: worktops first, then the sink, then the hob."""
    widths = [_RUN_PIECES[name][1] for name in order]
    spare = length - sum(widths)
    if spare < -1e-9:
        return None
    for names in (("work",), ("sink",), ("hob",), ("fridge",)):
        for i, name in enumerate(order):
            if name in names and spare > 1e-9:
                add = min(spare, _RUN_PIECES[name][2] - widths[i])
                widths[i] += add
                spare -= add
    return widths if spare < 0.2 else None


def _run_items(order, widths, rotation, face, start):
    items, along = [], start
    face += 0.004 if rotation in (0, 270) else -0.004
    for name, width in zip(order, widths):
        kind = _RUN_PIECES[name][0]
        if rotation in (0, 180):
            rect = [along, face if rotation == 0 else face - _RUN_DEPTH, width, _RUN_DEPTH]
        else:
            rect = [face if rotation == 270 else face - _RUN_DEPTH, along, _RUN_DEPTH, width]
        items.append({"kind": kind, "rotation": rotation, "rect": [round(v, 6) for v in rect]})
        along += width
    return items


def _relaxed(level, rect):
    """Door zones as the run sees them: the opening itself stays clear, and a jamb may be
    touched by 12 cm of trim, so a run can end at a door on the next wall."""
    return [door for door in rooms._door_clearances(level, -0.12) if _overlap(rect, door)]


def _kitchen_run(level, room, protected):
    """One continuous run of base units, hob, sink and fridge against a drawn wall.

    The run keeps to the free stretches of wall (no door zone, no window behind the
    fridge), is as long as the wall and the room allow, and never stands on its own in
    the open floor. Returns the new items, or an empty list when no wall can take it.
    """
    rect = room["rect"]
    walls, doors, windows = _obstacles(level, rect)
    # Units stand on the drawn wall face itself, not 3 cm off it as loose furniture does.
    walls = [(x + 0.03, y + 0.03, w - 0.06, d - 0.06) for x, y, w, d in walls]
    for obstacles in (
        (walls, doors, windows),
        (walls, _relaxed(level, rect), windows),
    ):
        best = None
        for rotation, face, low, high in _run_sides(level, rect, walls):
            span = high - low
            cap = min(span, _RUN_LONGEST)
            for rank, order in enumerate(_RUN_ORDERS):
                minimum = sum(_RUN_PIECES[name][1] for name in order)
                length = cap
                while length >= minimum - 1e-9:
                    widths = _run_widths(order, length)
                    if widths:
                        total = sum(widths)
                        for start in sorted({low, high - total}):
                            items = _run_items(order, widths, rotation, face, start)
                            if not _fits_items(level, items, obstacles, protected):
                                continue
                            corner = min(start - low, high - start - total)
                            score = (
                                len(order),
                                round(total, 1),
                                -round(corner, 2),
                                -rank,
                            )
                            if best is None or score > best[0]:
                                best = score, items
                    length -= 0.1
        if best:
            return best[1]
    return []


def _open_to_dining(level, group):
    """The kitchen shares an unwalled edge with a dining room: it needs no table of its own."""
    cells = [level["rooms"][i]["rect"] for i in group]
    for other in level["rooms"]:
        if other["kind"] != "dining":
            continue
        for rect in cells:
            for axis, edge, low, high, _ in _shared_edge(rect, other["rect"]):
                if high - low >= 1.0 and not _partitioned(level, axis, edge, low, high):
                    return True
    return False


def _without_dinette(templates):
    """Drop a kitchen's own table and chairs; island stools stay with their island."""
    for size, items in templates:
        if any(item[0] == "table" for item in items):
            items = [item for item in items if item[0] not in ("table", "chair")]
        yield size, items


def _objects_clear(level, a, b, margin):
    for item in level["items"]:
        if item["kind"] == "rug":
            continue
        x, y, w, d = item["rect"]
        lower = x - margin, y - margin
        upper = x + w + margin, y + d + margin
        if tour._clip_interval(a, b, lower, upper) is not None:
            return False
    return True


def _can_walk(level, a, b, z):
    if not _objects_clear(level, a, b, 0.16):
        return False
    try:
        tour._check_walls(level, [(*a, z), (*b, z)], margin=0.12)
    except ValueError:
        return False
    return True


def _opening_center(level, opening):
    x, y, u, v, thickness = level["walls"][opening["wall"]]
    scale = opening["offset"] / math.hypot(u - x, v - y)
    return x + (u - x) * scale, y + (v - y) * scale, abs(u - x) > abs(v - y), thickness / 2


def _opening_sides(level):
    for opening in level["openings"]:
        if opening["kind"] == "window" or opening["wall"] in level.get("parapets", []):
            continue
        cx, cy, horizontal, half_depth = _opening_center(level, opening)
        distance = half_depth + 0.17
        dx, dy = (0, distance) if horizontal else (distance, 0)
        a, b = (cx - dx, cy - dy), (cx + dx, cy + dy)
        yield a, b


def _portals(level):
    """Connect cells through marked openings and open portions of shared edges."""
    for a, b in _opening_sides(level):
        yield route._room(level, *a), a, route._room(level, *b), b
    for (i, a), (j, b) in combinations(enumerate(level["rooms"]), 2):
        for axis, edge, low, high, forward in _shared_edge(a["rect"], b["rect"]):
            shift = 0.07 if forward else -0.07
            for fraction in (0.5, 0.25, 0.75):
                along = low + fraction * (high - low)
                p, q = (edge - shift, along), (edge + shift, along)
                yield (i, p, j, q) if axis == 0 else (i, p[::-1], j, q[::-1])


_WALK_ROOM_LABELS = {
    "living": "Salon",
    "dining": "Yemek odası",
    "kitchen": "Mutfak",
    "study": "Çalışma odası",
    "play": "Oyun odası",
    "bedroom": "Yatak odası",
    "bath": "Banyo",
    "closet": "Giyinme odası",
    "hall": "Hol",
    "terrace": "Teras",
}
_MAIN_WALK_ROOMS = {"living", "dining", "kitchen", "study", "play"}


def _destinations(level, start):
    """Suggest short routes to multiple focal rooms through connected, clear floor cells."""
    start = tuple(start)
    z = start[2]
    rooms_by_point = defaultdict(set)
    points_by_room = defaultdict(set)
    neighbors = defaultdict(set)

    def add(room, point):
        points_by_room[room].add(point)
        rooms_by_point[point].add(room)

    start = start[:2]
    # The stairs are no way through, except where they stand in the entrance hall itself.
    first = route._room(level, *start)
    entered = next((group for group in _room_groups(level) if first in group), ())
    add(first, start)
    views = {}
    for i, room in enumerate(level["rooms"]):
        if room["kind"] == "stairs":
            continue
        x, y, w, d = room["rect"]
        for u, v in product((0.5, 0.22, 0.78), repeat=2):
            point = (x + u * w, y + v * d)
            if _can_walk(level, point, point, z):
                add(i, point)
                views[point] = (i, math.hypot(u - 0.5, v - 0.5))
        if min(w, d) >= 3.4 and math.prod((w, d)) >= 15:
            # A sofa or an island can occupy the centre while a continuous
            # route remains open against the walls.
            xs, ys = (0.42, w / 2, w - 0.42), (0.42, d / 2, d - 0.42)
            for u, v in product(xs, ys):
                point = (x + u, y + v)
                if point not in views and _can_walk(level, point, point, z):
                    add(i, point)
    for i, a, j, b in _portals(level):
        if (
            i is not None
            and j is not None
            and i != j
            and all(level["rooms"][n]["kind"] != "stairs" or n in entered for n in (i, j))
            and _can_walk(level, a, b, z)
        ):
            add(i, a)
            add(j, b)
            neighbors[a].add(b)
            neighbors[b].add(a)

    edges = {}
    searches = {}

    def links(a):
        if a not in edges:
            nearby = set().union(*(points_by_room[room] for room in rooms_by_point[a]))
            edges[a] = [
                (b, math.dist(a, b) + 0.14)
                for b in sorted((nearby | neighbors[a]) - {a})
                if b in neighbors[a] or _can_walk(level, a, b, z)
            ]
        return edges[a]

    def shortest(origin):
        if origin in searches:
            return searches[origin]
        distances = {origin: 0}
        previous = {}
        queue = [(0, origin)]
        while queue:
            distance, a = heappop(queue)
            if distance != distances[a]:
                continue
            for b, weight in links(a):
                length = distance + weight
                if length < distances.get(b, math.inf):
                    distances[b] = length
                    previous[b] = a
                    heappush(queue, (length, b))
        searches[origin] = distances, previous
        return distances, previous

    def leg(a, b):
        distances, previous = shortest(a)
        if b not in distances:
            return []
        stops = []
        while b != a:
            stops.append(b)
            b = previous[b]
        return stops[::-1]

    distances, _ = shortest(start)

    def score(point):
        i, center_distance = views[point]
        room = level["rooms"][i]
        priority = {
            "living": 0,
            "dining": 1,
            "kitchen": 1,
            "study": 1,
            "play": 1,
            "bedroom": 2,
            "hall": 4,
            "terrace": 5,
        }
        narrow_cell = min(room["rect"][2:]) < 1.85
        return (
            priority.get(room["kind"], 3),
            narrow_cell,
            -min(distances[point], 14),
            center_distance,
        )

    reachable = [point for point in views if 0.72 <= distances.get(point, math.inf) <= 65]
    focal_points = defaultdict(list)
    for point in reachable:
        room, center = views[point]
        kind = level["rooms"][room]["kind"]
        if kind in _MAIN_WALK_ROOMS:
            narrow = min(level["rooms"][room]["rect"][2:]) < 1.85
            focal_points[kind].append((narrow, center, -min(distances[point], 14), point))
    choices = [
        [value[-1] for value in sorted(options)[:2]] for _, options in sorted(focal_points.items())
    ]

    def full_path(targets):
        path = [start]
        for point in targets:
            steps = leg(path[-1], point)
            if not steps:
                return []
            path.extend(steps)
        return path

    def route_cost(path):
        a, b = path[:-1], path[1:]
        length = sum(math.dist(u, v) for u, v in zip(a, b))
        bearings = [route._yaw(u, v) for u, v in zip(a, b)]
        turn = sum(abs(math.remainder(y - x, 360)) for x, y in zip(bearings, bearings[1:]))
        return length, length + turn / 135 + 0.16 * len(path)

    several = []
    for size in (2, 3):
        for groups in combinations(choices, size):
            for points in product(*groups):
                for order in permutations(points):
                    path = full_path(order)
                    if not path or len(path) > 27:
                        continue
                    length, cost = route_cost(path)
                    if length > 44:
                        continue
                    kinds = {level["rooms"][views[point][0]]["kind"] for point in order}
                    several.append((-size, "living" not in kinds, cost, path))
    tried = set()
    for _, _, _, path in sorted(several):
        key = tuple(path)
        if key not in tried:
            yield [list(point) for point in path[1:]]
            tried.add(key)
        if len(tried) == 10:
            break
    for point in sorted(reachable, key=lambda point: (*score(point), point))[:12]:
        stops = leg(start, point)
        if len(stops) <= 26:
            yield [list(stop) for stop in stops]


def _entrances(plan):
    level = plan["floors"][0]
    entrances = []
    for i, opening in enumerate(level["openings"]):
        try:
            intro = route._entrance(level, i)
            tour.validate_tour(dict(plan, tour=intro))
        except ValueError:
            continue
        path = intro["path"]
        if not all(_objects_clear(level, a[:2], b[:2], 0.16) for a, b in zip(path, path[1:])):
            continue
        inside = route._room(level, *intro["path"][-1][:2])
        if inside is None:
            continue
        # A stairwell is often the entrance hall as well; any other room goes before it.
        rank = {"hall": 0, "stairs": 2}.get(level["rooms"][inside]["kind"], 1)
        front = path[0][1] > path[-1][1]
        entrances.append((not front, rank, -opening["width"], i, path))
    return [(entry, path) for _, _, _, entry, path in sorted(entrances)[:4]]


def _entry_terraces(level):
    """Find exterior floor cells serving directly as an entrance landing."""
    terraces = set()
    for i, opening in enumerate(level["openings"]):
        if opening["kind"] not in ("door", "passage"):
            continue
        try:
            path = route._entrance(level, i)["path"]
        except ValueError:
            continue
        # The second waypoint is just outside, independent of the entry facade.
        outside = route._room(level, *path[1][:2])
        if outside is not None and level["rooms"][outside]["kind"] == "terrace":
            terraces.add(outside)
    return terraces


def _suggest_walk(plan):
    level = plan["floors"][0]
    best = None
    best_score = None
    for entry, path in _entrances(plan):
        # Preserve valid front tours. Side doors can still rescue a blocked approach.
        if best is not None and path[0][1] <= path[-1][1] and best_score[0] is False:
            break
        for stops in _destinations(level, path[-1]):
            try:
                candidate = route.build_route(plan, entry, stops)
            except ValueError:
                continue
            eyes = [
                pose.eye[:2] for i, pose in enumerate(walk.poses(candidate), 1) if i >= walk.JOIN
            ]
            if not all(_objects_clear(level, a, b, 0.06) for a, b in zip(eyes, eyes[1:])):
                continue
            steps = candidate["tour"]["walk"]
            kinds = {level["rooms"][step["room"]]["kind"] for step in steps if "room" in step}
            score = (
                path[0][1] <= path[-1][1],
                -len(kinds & _MAIN_WALK_ROOMS),
                "living" not in kinds,
                sum(s["frames"] for s in steps),
            )
            if best_score is None or score < best_score:
                best, best_score = candidate, score
            break
    if best is None:
        return plan
    named = set()
    for step in best["tour"]["walk"]:
        if "room" not in step:
            continue
        room = level["rooms"][step["room"]]
        words = _words(step["label"])
        if len(words) == 2 and words[0] == "oda" and words[1].isdigit():
            step["label"] = _WALK_ROOM_LABELS.get(room["kind"], step["label"])
        key = room["kind"], step["label"].casefold()
        if key in named:
            for field in ("floor", "room", "label"):
                del step[field]
        named.add(key)
    return best


def _confirmed(name, declared, kinds):
    """The source typed or named the room; area-based guesses do not count."""
    words = _words(name)
    return declared in kinds or any(key in words for kind in kinds for key in _ROOM_WORDS[kind])


def _region_seeds(level, members, owner):
    """Points just inside the given cells where a walkable connection leaves them."""
    z = min(1.4, level["height"] - 0.25)
    seeds = []
    for i, a, j, b in _portals(level):
        for mine, point, other, far in ((i, a, j, b), (j, b, i, a)):
            if mine in members and other not in members and _can_walk(level, point, far, z):
                seeds.append((owner.get(other, -1), point))
    return seeds


def _side_dining(plan, floor, level, group, owner, approach, existing_walk):
    """A dining group beside the seating of a large living room with inclined walls."""
    rects = [level["rooms"][i]["rect"] for i in group]
    if (
        any(room["kind"] == "dining" for room in level["rooms"])
        or min(rects[0][2:]) < 3.5
        or sum(math.prod(rect[2:]) for rect in rects) < 24
        or not oblique_layout.slanted(level, rects)
    ):
        return []
    x0, y0 = min(r[0] for r in rects), min(r[1] for r in rects)
    x1, y1 = max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects)
    protected = rooms._route_segments(plan, floor, [x0, y0, x1 - x0, y1 - y0], existing_walk)
    if floor == 0:
        protected.extend(approach)
    kitchens = [room["rect"] for room in level["rooms"] if room["kind"] == "kitchen"]
    seeds = _region_seeds(level, set(group), owner)
    return oblique_layout.side_dining(level, rects, protected, seeds, kitchens)


def _without(plan, items):
    ids = {id(item) for item in items}
    floors = [
        dict(level, items=[item for item in level["items"] if id(item) not in ids])
        for level in plan["floors"]
    ]
    return dict(plan, floors=floors)


def _stair_access(level, item):
    x, y, w, d = item["rect"]
    turn = item["rotation"]
    dx, dy = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}[turn]
    center = x + w / 2, y + d / 2
    half_run = (w if dx else d) / 2
    front = center[0] + dx * half_run, center[1] + dy * half_run
    for reach in (0.4, 0.6, 0.8):
        point = front[0] + dx * reach, front[1] + dy * reach
        room = route._room(level, *point)
        if room is not None and level["rooms"][room]["kind"] not in ("terrace", "stairs"):
            return _can_walk(level, front, point, min(1.4, level["height"] - 0.3))
    return False


def _add_stairs(plan, source, existing_walk, approach):
    floors = plan["floors"]
    for floor, (lower, upper) in enumerate(zip(floors, floors[1:])):
        # Each pair spans one storey. An uncertain outline on either
        # side cannot locate a shaft, so only that pair is skipped.
        if approximate(lower) or approximate(upper):
            continue
        shafts = [
            [
                room["rect"]
                for room in level["rooms"]
                if room["kind"] == "stairs"
                and not any(_overlap(room["rect"], item["rect"]) for item in level["items"])
            ]
            for level in (lower, upper)
        ]
        for a, b in product(*shafts):
            x, y = max(a[0], b[0]), max(a[1], b[1])
            w, d = min(a[0] + a[2], b[0] + b[2]) - x, min(a[1] + a[3], b[1] + b[3]) - y
            if min(w, d) < STAIR_ROOM[0] or max(w, d) < STAIR_ROOM[1]:
                continue
            rect = x, y, w, d
            obstacles = [_obstacles(level, rect, stairs=True) for level in (lower, upper)]
            protected = [
                rooms._route_segments(source, f, rect, existing_walk) for f in (floor, floor + 1)
            ]
            if floor == 0:
                protected[0].extend(approach)
            layouts = (_STAIR_LAYOUT, _NARROW_STAIR_LAYOUT)
            options = (
                flights for layout in layouts for flights in rooms._placements(rect, *layout)
            )
            for flights in options:
                if any(
                    not _fits_items(level, flights, walls, path)
                    for level, walls, path in zip((lower, upper), obstacles, protected)
                ):
                    continue
                if not all(_stair_access(level, flights[0]) for level in (lower, upper)):
                    continue
                lower["items"].extend(flights)
                upper["items"].extend(deepcopy(flights))
                break


def _add_straight_stairs(plan, approach):
    """One narrow flight where a stair is drawn and the two flights have no room."""
    floors = plan["floors"]
    for floor, (lower, upper) in enumerate(zip(floors, floors[1:])):
        if approximate(lower) or approximate(upper) or takes_two_flights(lower, upper):
            continue
        if any(item["kind"] == "stairs" for item in lower["items"] + upper["items"]):
            continue
        ways = [
            (min(a[0], b[0]) - 0.3, min(a[1], b[1]) - 0.3,
             abs(a[0] - b[0]) + 0.6, abs(a[1] - b[1]) + 0.6)
            for a, b in (approach if floor == 0 else ())
        ]
        stairs.lay(lower, upper, ways)


def suggest_layout(plan):
    """Return a reviewable plan copy with new items for empty rooms and, if possible, a tour."""
    validate(plan)
    result = deepcopy(plan)
    existing_walk = isinstance(plan.get("tour"), dict) and "walk" in plan["tour"]
    if existing_walk:
        try:
            tour.validate_tour(plan)
            walk.validate_walk(plan)
        except ValueError:
            return result
    # Floors with uncertain outlines keep their rooms and items as
    # given: no inferred kinds, furniture, stairs or ground-floor walk.
    uncertain = {i for i, level in enumerate(result["floors"]) if approximate(level)}
    entries = _entrances(result) if "tour" not in plan and 0 not in uncertain else []
    if entries:
        # Reserve approach space for the primary facade only. A second door to
        # the garden should not displace furniture from an established layout.
        entries = [(i, path) for i, path in entries if path[0][1] > path[-1][1]] or entries
        # A narrow space immediately behind the best exterior threshold is
        # more likely to be an entrance hall than a bedroom when OCR fails.
        level = result["floors"][0]
        inside = route._room(level, *entries[0][1][-1][:2])
        cell = level["rooms"][inside]
        short, long = sorted(cell["rect"][2:])
        if (
            cell["kind"] == "other"
            and cell["name"].startswith("Oda ")
            and 1.3 <= short <= 2.25
            and long >= 1.75 * short
            and not any(_overlap(cell["rect"], item["rect"]) for item in level["items"])
        ):
            cell.update(kind="hall", name="Antre")
    approach = [(a, b) for _, path in entries for a, b in zip(path, path[1:])]
    # Furniture placed against true inclined walls, and the dining part of it.
    extras, dining = [], []
    given = {}
    for floor, level in enumerate(result["floors"]):
        if floor in uncertain:
            continue
        given[floor] = [cell["kind"] for cell in level["rooms"]]
        _infer(level, floor, list(_room_groups(level)))
    if "tour" not in plan:
        _add_straight_stairs(result, approach)
    for floor, level in enumerate(result["floors"]):
        if floor in uncertain:
            continue
        declared = given[floor] + ["stairs"] * (len(level["rooms"]) - len(given[floor]))
        groups = list(_room_groups(level))
        oblique = level.get("oblique") is True
        owner = {i: n for n, group in enumerate(groups) for i in group}
        entry_terraces = _entry_terraces(level) if floor == 0 else set()
        for group in groups:
            cells = [level["rooms"][i] for i in group]
            if entry_terraces.intersection(group) or any(
                cell["kind"] == "terrace"
                and any(
                    word in ("giris", "girisi", "revak", "sundurma", "entry", "porch")
                    for word in _words(cell["name"])
                )
                for cell in cells
            ):
                continue
            if any(
                _overlap(cell["rect"], item["rect"]) for cell in cells for item in level["items"]
            ):
                continue
            dinette = not (cells[0]["kind"] == "kitchen" and _open_to_dining(level, group))
            for i, cell in zip(group, cells):
                protected = rooms._route_segments(plan, floor, cell["rect"], existing_walk)
                if floor == 0:
                    protected.extend(approach)
                templates = _templates(cell["kind"], cell["name"], cell.get("layout_hint"))
                added = _place(
                    level,
                    cell,
                    templates if dinette else _without_dinette(templates),
                    protected,
                )
                if (
                    not added
                    and oblique
                    and cell["kind"] == "bedroom"
                    and not cell.get("layout_hint")
                    and _confirmed(cell["name"], declared[i], ("bedroom",))
                    and oblique_layout.slanted(level, [cell["rect"]])
                ):
                    # Boxes around inclined walls hide free floor: test true walls.
                    added = oblique_layout.furnish_bedroom(
                        level,
                        cell["rect"],
                        protected,
                        _region_seeds(level, {i}, owner),
                        single=any(w in ("cocuk", "genc", "tek") for w in _words(cell["name"])),
                    )
                    extras.extend(added)
                if added:
                    level["items"].extend(added)
                    if (
                        oblique
                        and cell["kind"] == "living"
                        and _confirmed(cell["name"], declared[i], ("living", "dining"))
                    ):
                        table = _side_dining(
                            plan, floor, level, group, owner, approach, existing_walk
                        )
                        level["items"].extend(table)
                        extras.extend(table)
                        dining.extend(table)
                    break
    _add_stairs(result, plan, existing_walk, approach)
    try:
        validate(result)
    except ValueError:
        # An already near-limit source may not have space for further objects.
        return deepcopy(plan)
    if "tour" in plan or 0 in uncertain:
        return result
    walked = _suggest_walk(result)
    if "tour" in walked or not extras or not entries:
        return walked
    # Added furniture must not cost the film its walk: drop the dining group
    # first, then everything placed against inclined walls.
    for drop in (dining, extras):
        if drop:
            candidate = _suggest_walk(_without(result, drop))
            if "tour" in candidate:
                return candidate
    return walked
