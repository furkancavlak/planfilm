"""Shared ground-floor geometry for the forecourt meshes and exploration camera."""

from typing import NamedTuple

if __package__:
    from . import site_layout
else:
    import site_layout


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


def forecourt(levels, entry):
    """Align the walk with the entrance terrace, or the door if there is no landing."""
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
    pool = None
    if width > 2.5:
        pool = Pool(path_x - path_width / 2 - 0.61, front + 2.47, width, 3.22)
    return Forecourt(bounds, step_start, step_width, path_x, path_width, pool)


def pool_bounds(levels, entry):
    """Return (x1, y1, x2, y2) in plan metres, including the stone coping, or None."""
    site = forecourt(levels, entry)
    if site is None or site.pool is None:
        return None
    right, y, width, depth = site.pool
    return right - width, y - depth / 2, right, y + depth / 2
