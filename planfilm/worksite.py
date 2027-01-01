"""Find room for the staged building site in the turned plan (+y towards the street)."""

import math
from itertools import islice
from typing import NamedTuple

from planfilm.building import facades, flight, site_pieces, staging
from planfilm.camera import edit, film_shots, showcase_camera
from planfilm.landscape import environments, explore_site, plot, site_layout, yard


class Place(NamedTuple):
    kind: str
    x: float
    y: float
    angle: float
    width: float
    depth: float
    height: float

    @property
    def rect(self):
        # Reserve the full envelope, including the ends of a turned plank.
        c, s = abs(math.cos(self.angle)), abs(math.sin(self.angle))
        w, d = c * self.width + s * self.depth, s * self.width + c * self.depth
        return self.x - w / 2, self.y - d / 2, w, d


def stands(plan):
    """The existing pallet positions and bounds, both in scene axes."""
    left, rear, right, front = site_layout.bounds(plan["floors"])
    box = left, -front, right, -rear
    ring = plot.corners(plan)

    def allowed(x, y):
        spare = flight.SPARE
        return not ring or plot.holds(ring, plot.box(x - spare, -y - spare, 2 * spare, 2 * spare), plot.THICK)

    return flight.stands(box, allowed), box


def eyes(plan, entry, cuts):
    """The actual build eyes, including cuts that run at a different speed."""
    start, end = site_pieces.windows(staging.timeline(len(plan["floors"])))["whole"]
    if cuts is None:
        height = sum(f["height"] for f in plan["floors"])
        path = showcase_camera.camera_path(plan, entry, height)
        return [p.eye for p in islice(path, start - 1, end - 1)]
    return [edit.pose(s, i).eye for s in cuts if s.subject == "build"
            for i in range(s.frames) if start <= edit.scene_time(s, i) < end]


def _taken(plan, entry, pallets, garden):
    for x, y, turn in pallets:
        # Panels overhang the pallet on both sides.
        yield Place("", x, -y, -turn, 1.56, 1.24, 0).rect
    if garden:
        yield from yard.taken(garden)
        for x, y, *_ in (*garden["palms"], *yard.accents(garden)):
            yield x - 0.6, y - 0.6, 1.2, 1.2
    elif entry:
        levels = plan["floors"]
        court = explore_site.forecourt(levels, entry)
        w = court.step_width + 0.6
        yield court.path_x - w / 2, court.step_start, w, math.inf
        water = explore_site.pool_bounds(levels, entry, explore_site.wants_pool(plan), explore_site.ahead(plan))
        if water:
            x, y, u, v = water
            yield x, y, u - x, v - y


def _apart(rect, other, gap):
    x, y, w, d = rect
    u, v, a, b = other
    return x + w + gap <= u or u + a + gap <= x or y + d + gap <= v or v + b + gap <= y


def _wall(wall):
    x, y, u, v, t = wall[:5]
    return min(x, u) - t / 2, min(y, v) - t / 2, abs(x - u) + t, abs(y - v) + t


def _options(levels, kind):
    """Follow real walls, including slanted runs. Never anchor the tower to a partition."""
    w, d, h = site_pieces.size(kind, len(levels))
    ground = levels[0]
    walls = [wall[:5] for i, wall in enumerate(ground["walls"]) if i not in ground.get("parapets", [])]
    # Prefer the ends in view from the front, then work round to the rear.
    walls.sort(key=lambda a: (-max(a[1], a[3]), -math.dist(a[:2], a[2:4])))
    cells = [r["rect"] for r in facades.covered(ground)]
    for gap in (0.88, 1.42, 2.08, 2.85):
        for x, y, u, v, t in walls:
            length = math.hypot(u - x, v - y)
            if length < (max(w, 3.2) if kind == "scaffold" else 0.5):
                continue
            dx, dy = (u - x) / length, (v - y) / length
            reach = (length - w) / 2 if kind == "scaffold" else length / 2
            steps = min(40, math.ceil(reach / 0.45))
            for k in sorted(range(-steps, steps + 1), key=lambda k: (-dy * k, abs(k))):
                at = length / 2 + reach * k / max(1, steps)
                for side in (-1, 1):
                    if kind == "scaffold":
                        probe = side * (t / 2 + 0.2)
                        px, py = x + dx * at - dy * probe, y + dy * at + dx * probe
                        if any(a < px < a + wide and b < py < b + deep for a, b, wide, deep in cells):
                            continue
                    away = side * (gap + (t + d) / 2)
                    yield Place(kind, x + dx * at - dy * away, y + dy * at + dx * away,
                                math.atan2(dy, dx), w, d, h)


def layout(plan, entry, pallets, views, trees=(), garden=None):
    """One of each where it fits. Trees are (x, y, radius) of the garden and woods."""
    if not staging.enabled(plan):
        return []
    levels, ring = plan["floors"], plot.corners(plan)
    house = [r["rect"] for level in levels for r in level["rooms"]]
    house.extend(_wall(w) for level in levels for w in level["walls"])
    taken = list(_taken(plan, entry, pallets, garden))
    # Below the high crowns keep clear of the trunks, and of the whole low brush.
    woods = environments.woodland(plan.get("environment", "avlu"), plot.woods(plan))
    trees = list(trees)
    trees.extend((x, y, 0.4 + w * (0.04 if h > 6 else 0.27)) for x, y, h, w, *_ in woods)
    left, rear, right, front = site_layout.bounds(levels)
    # As for woodland trees, test rays across the house. The lowest rays also protect the roof.
    points = [(left + (right - left) * i / 6, rear + (front - rear) * j / 3, 0.4)
              for i in range(7) for j in range(4)]
    spec = facades.character(plan.get("look"))
    kinds = ["scaffold", "timber", "sand"]
    if spec and spec["roof"] != "flat" and spec.get("roof_pieces") in ("tiles", "slates"):
        if any(r.ok and r.kind != "flat" for _, r in facades.plan_roofs(levels[-1], spec)):
            kinds.insert(2, "tiles")
    found = []
    for kind in kinds:
        for p in _options(levels, kind):
            rect = p.rect
            if any(not _apart(rect, r, 0.8) for r in house) or any(not _apart(rect, r, 0.16) for r in taken):
                continue
            if ring and not plot.holds(ring, plot.box(*rect), plot.THICK + plot.ROOM):
                continue
            radius = math.hypot(p.width, p.depth) / 2
            a, b, w, d = rect
            if any(math.hypot(max(a - x, 0, x - a - w), max(b - y, 0, y - b - d)) < r for x, y, r in trees):
                continue
            if any(film_shots.blocks(eye, points, p.x, p.y, p.height, radius) for eye in views):
                continue
            found.append(p)
            taken.append(rect)
            break
    return found
