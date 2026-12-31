"""The outside windows in the rhythm of another house (``look.windows``).

Standard library only. ``look.windows`` holds, for the ground floor and for the storeys above it,
the distance between the middles of two windows and the usual width, height and sill, in metres.
``laid`` returns the plan as its film is made: the front gets a regular row, every other wall
keeps the places of its windows and takes their size. The owner's plan is not changed.

A window never crosses an inside wall, a door or tall furniture, and a room keeps at least one
where it had one. Small high windows and those of a bathroom stay as they were drawn. A house
with inclined walls keeps its windows.
"""

import math

from . import facades, villa

SIDE = 0.18  # m of wall between a window and the inside wall beside it
DOOR = 0.3  # between a window and a door
GAP = 0.12  # least wall between two windows
SMALL = 0.55  # a window narrower than this is none
LOW_SILL = 0.6  # below this the floor before the window has to be free
KEPT = ("bath", "closet")  # their windows stay as drawn
HIGH_SILL = 1.05  # over a worktop; a window drawn higher than this was meant so
TALL = ("cabinet", "stairs", "shower", "tv")  # what may not stand before a new window


def of(plan):
    """``(ground, upper)`` of ``look.windows``, or None."""
    given = ((plan or {}).get("look") or {}).get("windows")
    if not given:
        return None
    ground, upper = given.get("ground"), given.get("upper")
    return ground or upper, upper or ground


def laid(plan, relaid=False):
    """The plan with its outside windows in the rhythm of ``look.windows``.

    ``relaid``: the furniture is laid afterwards, so what stands in the plan is in no one's way."""
    both = of(plan)
    if not both or not plan.get("floors"):
        return plan
    floors, entry = [], (plan.get("tour") or {}).get("entry")
    for i, level in enumerate(plan["floors"]):
        low = 0.6 if len(plan["floors"]) == 1 else 0.35  # the roof of a veranda ends at the wall
        openings, places = _level(level, both[1 if i else 0], low, relaid)
        floors.append({**level, "openings": openings})
        if i == 0 and entry is not None:
            entry = places.get(entry, entry)
    out = {**plan, "floors": floors}
    if plan.get("tour"):
        out["tour"] = {**plan["tour"], **({} if entry is None else {"entry": entry})}
    return out


def bars(panes, wide, high):
    """The bars that divide the glass: ``[(middle, foot, width, height)]`` from its lower left corner."""
    sashes = max(1, math.ceil(wide / 1.16))  # upright posts stand between them already
    sash = wide / sashes
    across = {"halves": 1, "cross": 2}.get(panes) or min(5, max(2, round(sash / 0.3)))
    rows = {"halves": 2, "cross": 2}.get(panes) or min(7, max(2, 2 * round(high / 0.76)))
    out = [((s + k / across) * sash, 0.03, 0.022, high - 0.06) for s in range(sashes) for k in range(1, across)]
    # The rail in the middle is the meeting of two sashes and thicker.
    return out + [(wide / 2, high * k / rows - w / 2, wide - 0.04, w)
                  for k in range(1, rows) for w in (0.045 if 2 * k == rows else 0.022,)]


def _level(level, size, low, relaid):
    """``(openings, {old number: new number})`` of one storey."""
    old = level.get("openings", [])
    same = {k: k for k in range(len(old))}
    rings = villa._rings(level)
    if not rings:
        return old, same
    walls = villa.faces(level, rings, villa._solid(rings))
    gone, made = set(), []
    for face in walls:
        rooms = _rooms(level, face)
        mine = [h for h in face.holes if h[4] == "window" and _styled(rooms, h)]
        rest = [h for h in face.holes if h not in mine]
        front = face.along == "x" and face.out > 0
        spots = (_row if front else _own)(level, face, rooms, mine, rest, size, relaid)
        rows = [_opening(level, face, a, b, _heights(level, face, _room_at(rooms, (a + b) / 2), a, b, size, low, relaid))
                for a, b in spots]
        if rows and None not in rows:
            made += rows
            gone |= {h[5] for h in mine}
    if not made:
        return old, same
    kept = [k for k in range(len(old)) if k not in gone]
    return [old[k] for k in kept] + made, {k: n for n, k in enumerate(kept)}


def _rooms(level, face):
    """``[(start, end, kind)]`` of the covered rooms right behind a wall."""
    out = []
    for r in facades.covered(level):
        x, y, w, d = r["rect"]
        a, b, near, far = (x, x + w, y, y + d) if face.along == "x" else (y, y + d, x, x + w)
        if near - 0.3 < face.at - face.out * 0.35 < far + 0.05 and b > face.start and a < face.end:
            out.append((max(a, face.start), min(b, face.end), r["kind"]))
    return sorted(out)


def _room_at(rooms, u):
    return next((r for r in rooms if r[0] <= u <= r[1]), None)


def _styled(rooms, hole):
    room = _room_at(rooms, (hole[0] + hole[1]) / 2)
    return room is not None and room[2] not in KEPT and hole[2] <= HIGH_SILL and hole[3] - hole[2] > 0.7


def _row(level, face, rooms, mine, rest, size, relaid):
    """Windows at even distances along the front, each moved as little as the rooms ask for."""
    length, wide, every = face.end - face.start, size["width"], size["every"]
    count = max(1, round(length / every))
    close = min(GAP, max(0.02, every - wide))  # windows of a band stand side by side
    taken = [(h[0] - (DOOR if h[4] != "window" else GAP), h[1] + (DOOR if h[4] != "window" else GAP)) for h in rest]
    out = []
    for k in range(count):
        ideal = face.start + length * (k + 0.5) / count
        free = _free(level, face, rooms, taken + [(a - close, b + close) for a, b in out], mine, relaid)
        best = _nearest(free, ideal, wide, length / count / 2)
        if best:
            out.append(best)
    for a, b, _ in rooms:  # no room loses its last window
        had = [h for h in mine if a <= (h[0] + h[1]) / 2 <= b]
        if had and not any(a <= (p + q) / 2 <= b for p, q in out):
            first = max(had, key=lambda h: h[1] - h[0])
            half = min(first[1] - first[0], wide) / 2
            middle = (first[0] + first[1]) / 2
            out.append((middle - half, middle + half))
    return sorted(out)


def _free(level, face, rooms, taken, mine, relaid):
    """Stretches of the wall where a window may stand."""
    out = []
    for a, b, kind in rooms:
        if kind in KEPT:
            continue
        if kind == "stairs" and not any(a <= (h[0] + h[1]) / 2 <= b for h in mine):
            continue  # steps run along the wall
        cuts = list(taken)
        if not relaid:
            cuts += [(p, q) for p, q in _items(level, face, TALL)
                     if not any(h[0] - 0.05 <= p and q <= h[1] + 0.05 for h in mine)]
        x, end = a + SIDE, b - SIDE
        for p, q in sorted(cuts):
            if p > x:
                out.append((x, min(p, end)))
            x = max(x, q)
        out.append((x, end))
    return [(p, q) for p, q in out if q - p >= SMALL]


def _nearest(free, ideal, wide, reach):
    """The place for one window closest to ``ideal``; narrower only where the wall is too short."""
    best = None
    for a, b in free:
        w = min(wide, b - a)
        if w < min(wide, max(SMALL, 0.62 * wide if wide < 2 else 1.2)):
            continue
        middle = min(max(ideal, a + w / 2), b - w / 2)
        off = abs(middle - ideal)
        if off <= reach and (best is None or off + (wide - w) < best[0]):
            best = off + (wide - w), (middle - w / 2, middle + w / 2)
    return best[1] if best else None


def _own(level, face, rooms, mine, rest, size, relaid):
    """The windows of a side or rear wall, wide ones as a group of the usual width."""
    out, wide = [], size["width"]
    for a, b, *_ in mine:
        length = b - a
        gap = max(GAP, min(0.6 * wide, 0.7))
        count = max(1, int((length + gap) / (wide + gap) + 1e-6))
        w = min(wide, length)
        out += [(m - w / 2, m + w / 2) for m in (a + length * (k + 0.5) / count for k in range(count))]
    return out


def _items(level, face, kinds=None):
    """Where furniture stands against the wall, along it. Without ``kinds``: all but flat and light pieces."""
    out = []
    for item in level.get("items", []):
        x, y, w, d = item["rect"]
        a, b, near, far = (x, x + w, y, y + d) if face.along == "x" else (y, y + d, x, x + w)
        line = sorted((face.at - face.out * 0.6, face.at))
        if near < line[1] and far > line[0] and (item["kind"] in kinds if kinds else item["kind"] not in facades.LOW):
            out.append((a, b))
    return out


def _heights(level, face, room, a, b, size, low, relaid):
    """``(sill, height)``; the heads of a storey stay in one line."""
    head = min(size["sill"] + size["height"], level["height"] - low)
    sill = min(size["sill"], head - 0.4)
    if room and room[2] in ("kitchen", "stairs"):
        sill = max(sill, min(HIGH_SILL, head - 0.5))
    elif sill < LOW_SILL and not relaid and any(p < b - 0.05 and q > a + 0.05 for p, q in _items(level, face)):
        sill = min(0.86, head - 0.5)
    return round(max(0.0, sill), 3), round(head - max(0.0, sill), 3)


def _opening(level, face, a, b, heights):
    """The window as an opening of the outside wall it stands in, or None."""
    middle, rails = (a + b) / 2, level.get("parapets", [])
    for index, wall in enumerate(level["walls"]):
        x1, y1, x2, y2, t = wall[:5]
        along = "x" if abs(y1 - y2) < 1e-6 else "y"
        if index in rails or along != face.along or math.hypot(x2 - x1, y2 - y1) < 1e-6:
            continue
        line, start, end = (y1, x1, x2) if along == "x" else (x1, y1, y2)
        if abs(face.at - line) < t / 2 + 0.12 and min(start, end) - 0.01 <= a and b <= max(start, end) + 0.01:
            return dict(wall=index, offset=round(abs(middle - start), 4), width=round(b - a, 4), kind="window",
                        sill=heights[0], height=heights[1])
    return None
