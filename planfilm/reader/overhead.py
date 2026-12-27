"""Set an upper storey over the walls that carry it.

Storeys are first placed over each other as they stand on paper. A page often centres each
drawing by itself, so the upper one can lie a metre beside the house below. Its two outer
walls on an axis then meet no wall below, while a short push brings both over one.
"""

REACH = 1.8  # m, the longest push
MEET = 0.3  # m, how far two walls over each other may lie apart
SHARE = 0.45  # of the upper storey's side must stand over the wall below


def _span(floor, axis):
    values = [v for wall in floor["walls"] for v in (wall[axis], wall[axis + 2])]
    return min(values), max(values)


def _carriers(floor, axis, span):
    """Where long walls below cross ``axis``, counting only what lies under the upper storey."""
    walls = []
    for wall in floor["walls"]:
        if abs(wall[axis] - wall[axis + 2]) > 0.05:
            continue
        ends = sorted((wall[1 - axis], wall[3 - axis]))
        length = min(ends[1], span[1]) - max(ends[0], span[0])
        if length > 0:
            walls.append((wall[axis], length))
    need = SHARE * (span[1] - span[0])
    return [at for at, _ in walls if sum(n for v, n in walls if abs(v - at) < 0.2) >= need]


def _push(below, above, axis):
    low, high = _span(above, axis)
    at = _carriers(below, axis, _span(above, 1 - axis))
    if not at:
        return 0.0

    def gaps(by):
        return [min((v - side - by for v in at), key=abs) for side in (low, high)]

    if max(map(abs, gaps(0.0))) <= MEET:
        return 0.0
    found = []
    for by in {v - side for v in at for side in (low, high)}:
        rest = gaps(by)
        if max(map(abs, rest)) <= MEET:
            found.append(by + sum(rest) / 2)
    found = [by for by in found if abs(by) <= REACH]
    return min(found, key=abs) if found else 0.0


def _move(floor, dx, dy):
    for wall in floor["walls"]:
        wall[:4] = [round(v + d, 6) for v, d in zip(wall[:4], (dx, dy, dx, dy))]
    for thing in floor["rooms"] + floor.get("items", []):
        x, y, *_ = thing["rect"]
        thing["rect"][:2] = round(x + dx, 6), round(y + dy, 6)
    if "source_box" in floor:
        # The plan's zero moves the other way on the drawing.
        x, y, w, h = floor["source_box"]
        dx, dy = dx * floor["px_per_m"], dy * floor["px_per_m"]
        floor["source_box"] = [round(v, 3) for v in (x - dx, y - dy, w + dx, h + dy)]


def settle(floors):
    """Push every upper storey over the walls below it, where that is a short way."""
    moved = False
    for below, above in zip(floors, floors[1:]):
        if below["walls"] and above["walls"]:
            by = _push(below, above, 0), _push(below, above, 1)
            if any(by):
                _move(above, *by)
                moved = True
    if moved:
        # The plan starts at zero, whichever storey reaches out furthest.
        zero = [min(_span(f, axis)[0] for f in floors if f["walls"]) for axis in (0, 1)]
        for floor in floors:
            _move(floor, -zero[0], -zero[1])
    return floors
