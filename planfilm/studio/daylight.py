"""Optional concept windows on unglazed exterior bays, separate from raster evidence."""

from copy import deepcopy

from planfilm.agents.contract import validate

_DAYLIT = {"living", "dining", "bedroom", "play", "study", "kitchen"}


def _exterior_bays(level, wall_index):
    """Split at room edges, jambs and returning walls, preserving solid corners."""
    x, y, u, v, thickness = level["walls"][wall_index]
    vertical = abs(v - y) > abs(u - x)
    axis, origin, finish = (x, y, v) if vertical else (y, x, u)
    low, high = sorted((origin, finish))
    cuts = {low, high}

    def coords(rect):
        a, b, w, d = rect
        return (a, a + w, b, b + d) if vertical else (b, b + d, a, a + w)

    for room in level["rooms"]:
        near, far, a, b = coords(room["rect"])
        if near - 0.02 <= axis <= far + 0.02:
            cuts.update(value for value in (a, b) if low < value < high)
    for a, b, c, d, _ in level["walls"]:
        if (abs(c - a) < abs(d - b)) == vertical:
            continue
        near, far, at = (a, c, b) if vertical else (b, d, a)
        if low < at < high and min(near, far) - 0.03 <= axis <= max(near, far) + 0.03:
            cuts.add(at)
    edges = sorted(cuts)
    for a, b in zip(edges, edges[1:]):
        if b - a < 2.65:
            continue
        middle = (a + b) / 2
        adjacent = []
        for room in level["rooms"]:
            near, far, start, end = coords(room["rect"])
            if start < middle < end and near - 0.02 <= axis <= far + 0.02:
                adjacent.append((room["kind"], near, far))
        if len(adjacent) != 1 or adjacent[0][0] not in _DAYLIT:
            continue
        kind, near, far = adjacent[0]
        if min(abs(near - axis), abs(far - axis)) > 0.02:
            continue
        offset = abs(middle - origin)
        if any(
            o["wall"] == wall_index and abs(offset - o["offset"]) < (b - a + o["width"]) / 2 + 0.1
            for o in level["openings"]
        ):
            continue
        # Keep tall cupboards, screens, and bed heads against solid wall.
        obstacles = []
        for item in level["items"]:
            if item["kind"] not in ("cabinet", "tv", "bed", "single", "shower", "stairs"):
                continue
            left, right, start, end = coords(item["rect"])
            if (
                left - thickness / 2 - 0.32 < axis < right + thickness / 2 + 0.32
                and start < b
                and end > a
            ):
                obstacles.append((start - 0.18, end + 0.18))
        free = []
        cursor = a + 0.30
        for start, end in sorted(obstacles) + [(b - 0.30, b)]:
            if start > cursor:
                free.append((cursor, start))
            cursor = max(cursor, end)
        if not free:
            continue
        left, right = max(free, key=lambda pair: pair[1] - pair[0])
        width = min(3.55, (b - a) * 0.65, right - left)
        if width >= 1.3:
            offset = abs((left + right) / 2 - origin)
            sill = 1.06 if kind == "kitchen" else 0.74
            yield dict(
                wall=wall_index,
                kind="window",
                offset=round(offset, 6),
                width=round(width, 6),
                sill=sill,
                height=round(min(2.38, level["height"] - 0.18) - sill, 6),
                origin="concept",
            )


def suggest_windows(plan):
    """Return append-only additions. Never change indices referenced by a tour."""
    result = []
    for floor in plan["floors"]:
        windows = []
        if floor["height"] >= 2.4:
            for index in range(len(floor["walls"])):
                if index not in floor.get("parapets", []):
                    windows.extend(_exterior_bays(floor, index))
        result.append(windows[: max(0, 600 - len(floor["openings"]))])
    return result


def with_windows(plan, windows):
    result = deepcopy(plan)
    for floor, additions in zip(result["floors"], windows, strict=True):
        floor["openings"].extend(additions)
    validate(result)
    return result
