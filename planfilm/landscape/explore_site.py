"""Shared ground-floor geometry for the forecourt meshes and exploration camera."""

from typing import NamedTuple

from . import plot, site_layout


EDGE, DEPTH = 0.86, 3.22  # m from the house to the pool, and across it
CLEAR = 0.5  # between the pool and the columns before a front


class Pool(NamedTuple):
    right: float
    center_y: float
    width: float
    depth: float


class Forecourt(NamedTuple):
    bounds: tuple[float, float, float, float]
    step_start: float
    step_width: float
    path_x: float
    path_width: float
    pool: Pool | None


def wants_pool(plan):
    """True only when the plan opts in with site.pool; plans carry no pool by default.

    The plan reader never finds a drawn pool, so the user is asked instead. A pool that
    does not fit on the plan's plot is left out."""
    site = plan.get("site") if isinstance(plan, dict) else None
    if not isinstance(site, dict) or site.get("pool") is not True:
        return False
    ring = plot.corners(plan)
    if not ring:
        return True
    from . import yard

    entry = yard.entrance(plan)
    water = pool_bounds(plan["floors"], (*entry, 0), True, ahead(plan)) if entry else None
    if water is None:
        return False
    x, y, u, v = water
    return plot.holds(ring, plot.box(x, y, u - x, v - y), plot.THICK + plot.ROOM)


def ahead(plan):
    """How much further from the house the pool lies, clear of the columns or posts of a villa's front."""
    from ..building import villa

    house = villa.house(plan) if plan and plan.get("floors") else None
    if not house or not house.run:
        return 0.0
    face, _, _, depth = house.run[:4]
    front = site_layout.bounds(plan["floors"][:1])[3]
    return max(0.0, face.at + depth + CLEAR - (front + EDGE))


def forecourt(levels, entry, pool=False, ahead=0.0):
    """Align the walk with the entrance terrace, or the door if there is no landing.

    The reflecting pool beside the walk is laid out only when ``pool`` is true, ``ahead``
    metres further out than usual."""
    if not levels or entry is None or not levels[0]["rooms"]:
        return None
    bounds = site_layout.bounds(levels[:1])
    left, _, _, front = bounds
    entrance_x, entrance_y, door_width, _ = entry
    for room in levels[0]["rooms"]:
        x, y, w, d = room["rect"]
        if room["kind"] == "terrace" and abs(y - entrance_y) < 0.2 and x <= entrance_x <= x + w:
            step_start, path_x, step_width = y + d, x + w / 2, w
            break
    else:
        step_start, path_x, step_width = front, entrance_x, max(1.65, door_width + 0.28)
    path_width = step_width + 0.18
    width = min(path_x - left - 3.45, 6.65)
    basin = None
    if pool and width > 2.5:
        basin = Pool(path_x - path_width / 2 - 0.61, front + EDGE + DEPTH / 2 + ahead, width, DEPTH)
    return Forecourt(bounds, step_start, step_width, path_x, path_width, basin)


def pool_bounds(levels, entry, pool=False, ahead=0.0):
    """Return (x1, y1, x2, y2) in plan metres, including the stone coping, or None."""
    site = forecourt(levels, entry, pool, ahead)
    if site is None or site.pool is None:
        return None
    right, y, width, depth = site.pool
    return right - width, y - depth / 2, right, y + depth / 2
