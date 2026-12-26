"""What a finished film adds to a furnished floor: a full rug and a second seat.

Pure data, no Blender. Only the plan the film is made from is dressed; the owner's plan
keeps its pieces as they are. Every sofa group gets a rug that reaches under it, and one
armchair where a person still walks by. Items keep their index: a new piece comes last.
"""

from . import packs

SEAT = 0.78
# Free floor (metres) a new seat leaves to walls, doors and furniture outside its group.
WALK = 0.6
_TOWARDS = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}


def _box(rect):
    return rect[0], rect[1], rect[0] + rect[2], rect[1] + rect[3]


def overlap(a, b, gap=0.0):
    (a0, a1, a2, a3), (b0, b1, b2, b3) = _box(a), _box(b)
    return a0 < b2 + gap and b0 < a2 + gap and a1 < b3 + gap and b1 < a3 + gap


def inside(rect, room, gap):
    (a0, a1, a2, a3), (r0, r1, r2, r3) = _box(rect), _box(room)
    return a0 >= r0 + gap - 1e-6 and a1 >= r1 + gap - 1e-6 and a2 <= r2 - gap + 1e-6 and a3 <= r3 - gap + 1e-6


def _span(low0, high0, low1, high1, axis):
    """A rect from its extent along the sofa and across it."""
    if axis == 0:
        return [round(v, 4) for v in (low0, low1, high0 - low0, high1 - low1)]
    return [round(v, 4) for v in (low1, low0, high1 - low1, high0 - low0)]


def doors(level):
    """The floor in front of every door, on both sides."""
    for o in level.get("openings", []):
        if o["kind"] == "window":
            continue
        x1, y1, x2, y2, _ = level["walls"][o["wall"]]
        length = max(abs(x2 - x1), abs(y2 - y1)) or 1
        x = x1 + (x2 - x1) * o["offset"] / length
        y = y1 + (y2 - y1) * o["offset"] / length
        half = o["width"] / 2 + 0.1
        yield [x - half, y - half, 2 * half, 2 * half]


def _group(level, sofa):
    """(room rect, axis along the sofa, its sign of front, coffee table) or None."""
    room = next((r for r in level["rooms"] if _centred(sofa["rect"], r["rect"])), None)
    front = _TOWARDS.get(sofa.get("rotation", 0) % 360)
    if room is None or room["kind"] != "living" or front is None:
        return None
    axis = 0 if front[1] else 1
    sign = front[1] or front[0]
    x, y, w, d = sofa["rect"]
    ahead = 1.7
    zone = {
        (0, 1): [x, y + d, w, ahead], (0, -1): [x, y - ahead, w, ahead],
        (1, 0): [x + w, y, ahead, d], (-1, 0): [x - ahead, y, ahead, d],
    }[front]
    table = next((i for i in level["items"] if i["kind"] == "coffee" and overlap(i["rect"], zone)), None)
    return (room["rect"], axis, sign, table) if table else None


def _centred(rect, room):
    x, y = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
    return room[0] <= x <= room[0] + room[2] and room[1] <= y <= room[1] + room[3]


def _ends(rect, axis):
    """(low, high) along ``axis``."""
    return rect[axis], rect[axis] + rect[axis + 2]


def _armchair(level, sofa, group):
    """A free place beside the coffee table, turned to it, or None."""
    room, axis, sign, table = group
    t0, t1 = _ends(table["rect"], axis)
    c0, c1 = _ends(table["rect"], 1 - axis)
    middle = (c0 + c1) / 2
    blocked = [i["rect"] for i in level["items"] if i["kind"] != "rug"]
    walls = [
        [min(x1, x2) - t / 2, min(y1, y2) - t / 2, abs(x2 - x1) + t, abs(y2 - y1) + t]
        for x1, y1, x2, y2, t in level["walls"]
    ]
    for gap in (0.42, 0.55, 0.34):
        for side in (1, -1):
            low = t1 + gap if side > 0 else t0 - gap - SEAT
            rect = _span(low, low + SEAT, middle - SEAT / 2, middle + SEAT / 2, axis)
            if not inside(rect, room, 0.3) or any(overlap(rect, b, 0.12) for b in blocked):
                continue
            if any(overlap(rect, w, 0.3) for w in walls) or any(overlap(rect, d, WALK / 2) for d in doors(level)):
                continue
            facing = (-side, 0) if axis == 0 else (0, -side)
            turn = next(k for k, v in _TOWARDS.items() if v == facing)
            return {"kind": "chair", "rect": rect, "rotation": turn}
    return None


def _rug(level, sofa, group, seats):
    """The largest calm rug from the sofa's front legs to past the coffee table."""
    room, axis, sign, table = group
    s0, s1 = _ends(sofa["rect"], axis)
    b0, b1 = _ends(sofa["rect"], 1 - axis)
    t0, t1 = _ends(table["rect"], 1 - axis)
    others = [i["rect"] for i in level["items"] if i["kind"] not in ("rug", "sofa", "coffee", "chair")]
    for more in (0.55, 0.4, 0.25, 0.12, 0.0):
        low, high = s0 - more, s1 + more
        for seat in seats:
            e0, e1 = _ends(seat["rect"], axis)
            low, high = min(low, e0 + SEAT * 0.45), max(high, e1 - SEAT * 0.45)
        for beyond in (0.6, 0.45, 0.3, 0.15):
            near = b1 - 0.35 * (b1 - b0) if sign > 0 else t0 - beyond
            far = t1 + beyond if sign > 0 else b0 + 0.35 * (b1 - b0)
            rect = _span(low, high, near, far, axis)
            if inside(rect, room, 0.15) and not any(overlap(rect, o, 0.03) for o in others):
                return rect
    return None


def fill(level):
    """The floor with its seating groups completed; the same floor when nothing is open."""
    items = list(level.get("items") or [])
    if not items or not level.get("walls"):
        return level
    changed = False
    for sofa in [i for i in items if i["kind"] == "sofa"]:
        now = {**level, "items": items}
        group = _group(now, sofa)
        if group is None:
            continue
        room = group[0]
        seats = [
            i for k, i in enumerate(items)
            if i["kind"] == "chair" and _centred(i["rect"], room) and packs.slot(now, k) == "armchair"
        ]
        if not seats and sum(i["kind"] == "sofa" and _centred(i["rect"], room) for i in items) == 1:
            seat = _armchair(now, sofa, group)
            if seat:
                items.append(seat)
                seats, changed = [seat], True
        zone = _rug(now, sofa, group, seats)
        if zone is None:
            continue
        rug = next((k for k, i in enumerate(items) if i["kind"] == "rug" and overlap(i["rect"], group[3]["rect"])), None)
        old = items[rug]["rect"] if rug is not None else None
        if old and old[2] * old[3] >= zone[2] * zone[3] * 0.9:
            continue
        piece = {"kind": "rug", "rect": zone, "rotation": 0}
        if rug is None:
            items.append(piece)
        else:
            items[rug] = {**items[rug], "rect": zone}
        changed = True
    return {**level, "items": items} if changed else level
