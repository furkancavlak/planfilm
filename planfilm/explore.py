"""Plan a sequence of short tracking shots, in metres in the drawing's coordinate system."""

import math
from typing import NamedTuple

if __package__:
    from . import explore_site, showcase, showcase_camera, site_layout, tour
else:
    import explore_site
    import showcase
    import showcase_camera
    import site_layout
    import tour


class Shot(NamedTuple):
    name: str
    label: str
    frames: int
    start: tuple
    stop: tuple
    target: tuple
    lens: float
    exposure: float
    sun: float
    finish: tuple | None = None
    poses: tuple = ()
    location: tuple[int, int] | None = None

    def sample(self, u):
        if self.poses:
            return self.poses[round(u * (len(self.poses) - 1))]
        t = 0.56 * u + 0.44 * u * u * (3 - 2 * u)
        return tour._point(self.start, self.stop, t), tour._point(
            self.target, self.finish or self.target, t
        )


def _clear(level, a, b):
    # The paths are independent. Never interpolate from one room to the next.
    for x, y, u, v, t in level["walls"]:
        length = math.hypot(u - x, v - y)
        c, s = (u - x) / length, (v - y) / length
        local = [((i - x) * c + (j - y) * s, (j - y) * c - (i - x) * s) for i, j, _ in (a, b)]
        d = t / 2 + 0.13
        if tour._clip_interval(*local, (-d, -d), (length + d, d)) is not None:
            return False
    for item in level.get("items", []):
        if item["kind"] not in {"plant", "cabinet", "shower", "tv"}:
            continue
        x, y, w, h = item["rect"]
        if (
            tour._clip_interval(a, b, (x - 0.12, y - 0.12), (x + w + 0.12, y + h + 0.12))
            is not None
        ):
            return False
    return True


# Start / end / aim, relative to the room footprint. Heights are above its floor.
_MOVES = {
    "terrace": ((0.25, 0.84, 1.39), (0.49, 0.74, 1.34), (0.59, 0.33, 1.06), 23, 0.62),
    "balcony": ((0.84, 0.74, 1.46), (0.87, 0.59, 1.4), (0.23, 0.49, 0.78), 21, 0.43),
    "living": ((0.89, 0.45, 1.38), (0.69, 0.44, 1.29), (0.43, 0.80, 1.03), 20, 1.1),
    "dining": ((0.85, 0.66, 1.34), (0.66, 0.59, 1.28), (0.52, 0.28, 1.04), 26, 1.08),
    "kitchen": ((0.26, 0.90, 1.46), (0.43, 0.89, 1.41), (0.61, 0.37, 1.14), 20, 1.16),
    "play": ((0.13, 0.11, 1.41), (0.30, 0.22, 1.32), (0.55, 0.77, 1.04), 20, 1.05),
    "bedroom": ((0.91, 0.46, 1.46), (0.75, 0.43, 1.39), (0.44, 0.82, 1.07), 22, 1.06),
    "twin": ((0.91, 0.88, 1.46), (0.83, 0.71, 1.38), (0.46, 0.34, 0.94), 19, 1.36),
    "study": ((0.86, 0.90, 1.45), (0.61, 0.84, 1.37), (0.48, 0.23, 1.14), 21, 1.35),
    "bath": ((0.84, 0.86, 1.46), (0.61, 0.85, 1.39), (0.30, 0.23, 0.90), 23, 1.52),
    "closet": ((0.10, 0.26, 1.48), (0.29, 0.28, 1.41), (0.81, 0.74, 1.22), 21, 1.78),
}


def _glide(level, room, floor, z, mode, label):
    x, y, w, d = room["rect"]
    a, b, t, lens, exposure = _MOVES[mode]

    orientation = 0
    if mode == "bedroom":
        bed = next((it for it in _items(level, room) if it["kind"] == "bed"), None)
        if bed:
            rotation = bed.get("rotation", 0)
            if rotation in (90, 270):
                a, b, t = (0.23, 0.89, 1.47), (0.24, 0.72, 1.38), (0.73, 0.47, 0.98)
                orientation = int(rotation == 270)
            elif rotation == 0:
                orientation = 2

    def point(p, mirror):
        i, j, h = p
        h = min(h, level["height"] - 0.38)
        return x + (1 - i if mirror & 1 else i) * w, y + (1 - j if mirror & 2 else j) * d, z + h

    for offset in (0, 1, 2, 3):
        mirror = orientation ^ offset
        start, stop, aim = [point(p, mirror) for p in (a, b, t)]
        if (
            not _clear(level, start, stop)
            or min(math.dist(start, aim), math.dist(stop, aim)) < 1.35
        ):
            continue
        end = tour._point(aim, tuple(k + j - i for k, i, j in zip(aim, start, stop)), 0.25)
        outside = mode in ("terrace", "balcony")
        return Shot(
            f"{mode}-{floor}",
            label,
            48 if mode in ("bath", "closet") else 60,
            start,
            stop,
            aim,
            lens,
            exposure,
            4.3 if outside else 0,
            end,
            location=(floor, level["rooms"].index(room)),
        )


def _items(level, room):
    x, y, w, d = room["rect"]
    for item in level["items"]:
        i, j, u, v = item["rect"]
        if x <= i + u / 2 <= x + w and y <= j + v / 2 <= y + d:
            yield item


def _rooms(level, floor, z, top):
    order = (
        (
            "bedroom",
            "closet",
            "bath",
            "twin",
            "study",
            "play",
            "living",
            "dining",
            "kitchen",
            "terrace",
            "stairs",
        )
        if floor
        else (
            "terrace",
            "living",
            "dining",
            "kitchen",
            "play",
            "bedroom",
            "twin",
            "closet",
            "bath",
            "study",
            "stairs",
        )
    )
    # A single L-shaped space may have multiple cells in the floor plan.
    groups = {}
    for room in level["rooms"]:
        kind = room["kind"]
        _, _, w, d = room["rect"]
        if kind not in order or min(w, d) < 2.1 or w * d < 6:
            continue
        key = kind, room["name"]
        previous = groups.get(key)
        if not previous or math.prod(previous["rect"][2:]) < w * d:
            groups[key] = room

    def mode_for(room):
        if room["kind"] == "bedroom" and any(i["kind"] == "single" for i in _items(level, room)):
            return "twin"
        return room["kind"]

    for room in sorted(groups.values(), key=lambda r: order.index(mode_for(r))):
        x, y, w, d = room["rect"]
        kinds = {i["kind"] for i in _items(level, room)}
        mode = mode_for(room)
        label = room["name"] if not floor else f"{floor}. kat · {room['name']}"
        if mode == "stairs":
            if (
                not floor
                and not top
                and level["height"] >= 2.6
                and "stairs" in kinds
                and _clear(level, (x + 0.69 * w, y - 0.42, 1.4), (x + 0.72 * w, y + 0.36 * d, 2.18))
            ):
                yield Shot(
                    f"stairs-{floor}",
                    "Merdiven",
                    60,
                    (x + 0.69 * w, y - 0.42, z + 1.4),
                    (x + 0.72 * w, y + 0.36 * d, z + 2.18),
                    (x + 0.66 * w, y + 0.77 * d, z + 1.78),
                    20,
                    1.48,
                    0,
                    (x + 0.58 * w, y + 0.92 * d, z + 2.49),
                    location=(floor, level["rooms"].index(room)),
                )
            continue
        if mode == "bath" and "tub" not in kinds:
            continue
        if mode == "terrace" and floor:
            mode = "balcony"
        yield _glide(level, room, floor, z, mode, label)
        if mode == "living" and "table" in kinds:
            yield _glide(level, room, floor, z, "dining", "Yemek alanı")


def _arrival(plan, entry, height):
    # Replay the reviewed entrance path in the fully furnished house.
    poses = []
    for i, p in enumerate(showcase_camera.camera_path(plan, entry, height), 1):
        if showcase.APPROACH_END < i <= showcase.SETTLE_END:
            x, y, z = p.eye
            r = p.focus * math.sin(p.pitch)
            aim = (
                x - r * math.sin(p.yaw),
                y - r * math.cos(p.yaw),
                z - p.focus * math.cos(p.pitch),
            )
            poses.append((p.eye, aim))
    return Shot(
        "entrance",
        "Giriş ve hol",
        len(poses),
        poses[0][0],
        poses[-1][0],
        poses[0][1],
        23,
        1.02,
        0,
        poses[-1][1],
        tuple(poses),
    )


def _select(floors, limit):
    """Share a bounded render budget fairly, then visit the floors in order."""
    counts = [0] * len(floors)
    for k in range(max(map(len, floors))):
        for i, rooms in enumerate(floors):
            if k < len(rooms) and limit:
                counts[i] += 1
                limit -= 1
    return [s for rooms, n in zip(floors, counts) for s in rooms[:n]]


def shots(plan):
    entry = tour.validate_tour(plan)
    levels = plan["floors"]
    site = site_layout.bounds(levels)
    height = sum(f["height"] for f in levels)

    def aerial(name, label, a, b):
        start, aim, lens = site_layout.garden_camera(site, height, a)
        stop, end, _ = site_layout.garden_camera(site, height, b)
        return Shot(name, label, 72, start, stop, aim, lens, 0.255, 7.35, end)

    route = [aerial("facade", "Ön cephe ve bahçe", 0.02, 0.43)]
    pool = explore_site.pool_bounds(levels, entry, explore_site.wants_pool(plan))
    if pool:
        x, y, u, v = pool
        route.append(
            Shot(
                "pool",
                "Yansıma havuzu",
                72,
                (u - 0.42, v - 0.16, 0.31),
                (u - 1.62, v + 0.16, 0.52),
                (x + 0.37 * (u - x), y + 0.95, -0.18),
                25,
                0.34,
                7.35,
                (x + 0.40 * (u - x), y - 0.15, 0.53),
            )
        )
    left, rear, right, front = site
    if any(
        r["kind"] == "terrace" and r["rect"][2] > 3 and r["rect"][0] < left + 0.5
        for r in levels[0]["rooms"]
    ):
        route.append(
            Shot(
                "side",
                "Teras cephesi",
                60,
                (left - 2.95, front + 1.1, 2.13),
                (left - 2.56, front - 1.9, 2.22),
                (left + 3.2, front - 6.65, height * 0.40),
                21,
                0.27,
                7.35,
            )
        )
    z = 0
    floors = []
    for i, level in enumerate(levels):
        rooms = [s for s in _rooms(level, i, z, i == len(levels) - 1) if s]
        floors.append(rooms)
        z += level["height"]
    # Keep at least one available view per floor, plus arrival and all exterior shots.
    rooms = _select(floors, 24 - len(route) - 4)
    at = next((k for k, s in enumerate(rooms) if not s.name.startswith("terrace-")), len(rooms))
    rooms.insert(at, _arrival(plan, entry, height))
    route.extend(rooms)
    route.append(
        Shot(
            "rear",
            "Arka cephe",
            60,
            (left + 0.28 * (right - left), rear - 5.5, 3.50),
            (left + 0.46 * (right - left), rear - 5.9, 3.07),
            (left + 0.64 * (right - left), rear + 1, height * 0.46),
            19,
            0.36,
            7.35,
        )
    )
    # Short frontage can put a side dolly right into the tree canopy.
    setback = min(3.25, max(1.55, (front - rear) * 0.64 - 3.24))
    route.append(
        Shot(
            "east",
            "Yan bahçe",
            60,
            (right + setback, front - 1.84, 2.47),
            (right + (setback - 0.15), front + 1.65, 2.87),
            (right - 3.2, front - 6.65, height * 0.42),
            20,
            0.46,
            7.35,
        )
    )
    route.append(aerial("garden", "Bahçeden genel görünüm", 0.99, 0.56))
    return route


def events(plan):
    start = 1
    out = []
    for i, s in enumerate(shots(plan), 1):
        out.append(
            {
                "name": f"{s.name}-{i}",
                "object": "shot",
                "label": s.label,
                "start": start,
                "end": start + s.frames - 1,
            }
        )
        if s.location is not None:
            out[-1]["floor"], out[-1]["room"] = s.location
        start += s.frames
    return out
