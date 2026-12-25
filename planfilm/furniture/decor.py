"""Wall dressing derived from a floor's furniture and walls: pure data, no Blender.

The plan keeps only real furniture. What hangs on a wall is worked out from it when the
scene is built, so every pack and every layout gets it, and it can never take floor space
or touch a walkway: wall cabinets and a hood over a kitchen run, a picture over a sofa or
a bed head, a picture and a shelf on free stretches of wall in living and dining rooms.

Blender imports this file by path (like packs.py and looks.py), so it must use only the
standard library. Coordinates are plan metres (+y down). Each result is a dict::

    kind   "upper" | "hood" | "splash" | "art" | "shelf" | "ledge" | "lamp" | "side"
    host   index of the item the piece belongs to (animations move them together)
    rect   [x, y, w, d] plan bounding box of the piece against the wall face
    rotation  as for items: 0 faces down, 90 left, 180 up, 270 right (the room side)
    z, h   bottom and height above the floor, metres
"""

from . import styling

FACING = {0: (0, 1), 90: (-1, 0), 180: (0, -1), 270: (1, 0)}
# What stands against a wall and reaches above picture height, per kind.
_TALL = {"cabinet", "stairs", "plant", "tv", "shower", "toilet"}
_UPPER_DEPTH = 0.33
_UPPER_BOTTOM = 1.45
_UPPER_HEIGHT = 0.72
_ART_DEPTH = 0.035
_SHELF_DEPTH = 0.22
_BETWEEN = 0.13  # two pictures of a pair
_ROOMS = {"living", "dining", "bedroom", "hall", "kitchen", "study"}


def _walls(level):
    """Axis-aligned wall faces: dict(axis, coord, normal, low, high, wall)."""
    faces = []
    for index, (x1, y1, x2, y2, t) in enumerate(level["walls"]):
        if abs(y2 - y1) < 1e-4 and abs(x2 - x1) >= 0.3:
            low, high = sorted((x1, x2))
            for normal in (-1, 1):
                faces.append(
                    dict(axis=0, coord=y1 + normal * t / 2, normal=normal, low=low, high=high, wall=index)
                )
        elif abs(x2 - x1) < 1e-4 and abs(y2 - y1) >= 0.3:
            low, high = sorted((y1, y2))
            for normal in (-1, 1):
                faces.append(
                    dict(axis=1, coord=x1 + normal * t / 2, normal=normal, low=low, high=high, wall=index)
                )
    return faces


def _room_at(level, x, y):
    for room in level["rooms"]:
        u, v, w, d = room["rect"]
        if u <= x <= u + w and v <= y <= v + d:
            return room
    return None


def _openings(level, face):
    """(low, high, kind, sill, top) of every opening on the face's wall along the face."""
    x1, y1, x2, y2, _ = level["walls"][face["wall"]]
    result = []
    for o in level["openings"]:
        if o["wall"] != face["wall"]:
            continue
        if face["axis"] == 0:
            centre = x1 + (o["offset"] if x2 >= x1 else -o["offset"])
        else:
            centre = y1 + (o["offset"] if y2 >= y1 else -o["offset"])
        sill = o.get("sill", 0.0)
        result.append(
            (
                centre - o["width"] / 2,
                centre + o["width"] / 2,
                o["kind"],
                sill,
                sill + o.get("height", 2.1),
            )
        )
    return result


def _along(rect, axis):
    """Extent of a rect along a face (axis 0: x, axis 1: y)."""
    return (rect[0], rect[0] + rect[2]) if axis == 0 else (rect[1], rect[1] + rect[3])


def _across(rect, axis):
    return (rect[1], rect[1] + rect[3]) if axis == 0 else (rect[0], rect[0] + rect[2])


def _gap_to_face(rect, face):
    """Distance from the room-side face to the nearest edge of ``rect`` (negative: inside)."""
    low, high = _across(rect, face["axis"])
    if face["normal"] > 0:
        return low - face["coord"]
    return face["coord"] - high


def _backed_by(item, face):
    """The item stands with its back to this face and its front towards the room."""
    turn = item.get("rotation", 0) % 360
    front = FACING.get(turn)
    if front is None:
        return False
    direction = front[1] if face["axis"] == 0 else front[0]
    if direction != face["normal"]:
        return False
    a0, a1 = _along(item["rect"], face["axis"])
    if min(a1, face["high"]) - max(a0, face["low"]) < 0.5 * (a1 - a0):
        return False
    return -0.05 <= _gap_to_face(item["rect"], face) <= 0.2


def _free(level, face, items, lo, hi, window_margin, upper=False):
    """Stretches of the face between lo and hi with no opening and no tall furniture."""
    blocked = []
    for low, high, kind, sill, top in _openings(level, face):
        if kind == "window" and upper and not (sill < 2.1 and top > _UPPER_BOTTOM):
            continue
        blocked.append((low - (window_margin if kind == "window" else 0.12), high + (window_margin if kind == "window" else 0.12)))
    for item in items:
        if item["kind"] not in _TALL:
            continue
        gap = _gap_to_face(item["rect"], face)
        if gap > 0.45 or gap < -item["rect"][2 + (1 - face["axis"])]:
            continue
        a0, a1 = _along(item["rect"], face["axis"])
        blocked.append((a0 - 0.1, a1 + 0.1))
    spans, cursor = [], lo
    for a, b in sorted(blocked):
        if a > cursor:
            spans.append((cursor, min(a, hi)))
        cursor = max(cursor, b)
    if cursor < hi:
        spans.append((cursor, hi))
    return [(a, b) for a, b in spans if b - a > 0.05]


def _piece(face, centre, width, depth):
    """Plan rect and rotation of a piece of ``width`` against a face, room side forward."""
    half = width / 2
    if face["axis"] == 0:
        y = face["coord"] if face["normal"] > 0 else face["coord"] - depth
        rect = [round(centre - half, 4), round(y, 4), round(width, 4), round(depth, 4)]
        rotation = 0 if face["normal"] > 0 else 180
    else:
        x = face["coord"] if face["normal"] > 0 else face["coord"] - depth
        rect = [round(x, 4), round(centre - half, 4), round(depth, 4), round(width, 4)]
        rotation = 270 if face["normal"] > 0 else 90
    return rect, rotation


def _room_of_face(level, face, centre):
    """The room on the face's room side at ``centre`` along it, or None."""
    step = 0.2 * face["normal"]
    if face["axis"] == 0:
        return _room_at(level, centre, face["coord"] + step)
    return _room_at(level, face["coord"] + step, centre)


def kitchen(level):
    """Wall cabinets over base units and a hood over the hob, where a wall is behind them."""
    result = []
    height = level["height"]
    top = min(_UPPER_BOTTOM + _UPPER_HEIGHT, height - 0.12)
    if top - _UPPER_BOTTOM < 0.5:
        return result
    faces = _walls(level)
    for index, item in enumerate(level["items"]):
        if item["kind"] not in ("counter", "sink"):
            continue
        centre = (item["rect"][0] + item["rect"][2] / 2, item["rect"][1] + item["rect"][3] / 2)
        room = _room_at(level, *centre)
        if room is None or room["kind"] != "kitchen":
            continue
        for face in faces:
            if not _backed_by(item, face):
                continue
            a0, a1 = _along(item["rect"], face["axis"])
            width = a1 - a0
            clear = _free(level, face, [], a0, a1, 0.05, upper=True)
            if len(clear) != 1 or clear[0][1] - clear[0][0] < width - 1e-3:
                break
            # Tiles from the worktop to the cabinets, as wide as the unit below.
            rect, rotation = _piece(face, (a0 + a1) / 2, width, 0.012)
            result.append(
                dict(kind="splash", host=index, rect=rect, rotation=rotation, z=0.9, h=round(_UPPER_BOTTOM - 0.9 + 0.05, 3))
            )
            hob = item["kind"] == "counter" and width > 0.93
            if hob:
                # The hob is drawn 0.44 m from the item's left end (as seen from the front).
                a = (a0 + 0.14, a0 + 0.74) if _hob_low(item) else (a1 - 0.74, a1 - 0.14)
                rect, rotation = _piece(face, (a[0] + a[1]) / 2, 0.6, 0.46)
                result.append(dict(kind="hood", host=index, rect=rect, rotation=rotation, z=1.5, h=height - 0.1 - 1.5))
            else:
                rect, rotation = _piece(face, (a0 + a1) / 2, width - 0.02, _UPPER_DEPTH)
                result.append(
                    dict(kind="upper", host=index, rect=rect, rotation=rotation, z=_UPPER_BOTTOM, h=top - _UPPER_BOTTOM)
                )
            break
    return result


def _hob_low(item):
    """The hob is drawn at the item's local -x end. That end is the low end of the plan
    axis for rotations 0 and 90 and the high end for 180 and 270."""
    return item.get("rotation", 0) % 360 in (0, 90)


def _art_size(span):
    width = max(0.5, min(1.3, 0.7 * span))
    return width, width * 0.72


def _pair(span):
    """Width of each of two upright pictures side by side; 0 where one picture is enough."""
    width = min(0.74, (0.66 * span - _BETWEEN) / 2)
    return width if width >= 0.44 else 0


def _worked(items, face, lo, hi):
    """Units stand along this stretch: it belongs to tiles and cabinets, not to pictures."""
    for item in items:
        if item["kind"] not in ("counter", "sink", "cabinet"):
            continue
        a0, a1 = _along(item["rect"], face["axis"])
        if a0 < hi and lo < a1 and -0.05 <= _gap_to_face(item["rect"], face) <= 0.7:
            return True
    return False


def rooms(level):
    """Pictures and a shelf for living and dining rooms, and a picture over a bed head."""
    result = []
    height = level["height"]
    items = level["items"]
    faces = _walls(level)
    per_room = {}
    candidates = []
    for face in faces:
        # Only faces that border a room of interest, split where the room changes.
        for lo, hi in _free(level, face, items, face["low"], face["high"], 0.3):
            if hi - lo < 0.8:
                continue
            mid = (lo + hi) / 2
            room = _room_of_face(level, face, mid)
            if room is None or room["kind"] not in _ROOMS:
                continue
            # The stretch must lie wholly inside that room's cell.
            r = room["rect"]
            a0, a1 = (r[0], r[0] + r[2]) if face["axis"] == 0 else (r[1], r[1] + r[3])
            lo, hi = max(lo, a0 + 0.1), min(hi, a1 - 0.1)
            if hi - lo < 0.8:
                continue
            host = next(
                (
                    i
                    for i, it in enumerate(items)
                    if it["kind"] in ("sofa", "bed", "single", "counter", "table", "desk")
                    and _backed_by(it, face)
                    and it["kind"] in {"living": ("sofa", "counter"), "dining": ("counter",), "bedroom": ("bed", "single")}.get(room["kind"], ())
                ),
                None,
            )
            if room["kind"] == "kitchen" and (hi - lo < 1.6 or _worked(items, face, lo, hi)):
                continue
            candidates.append((room, face, lo, hi, host))
    # Behind a sofa or a bed first, then the longest free stretch.
    candidates.sort(key=lambda c: (c[4] is None, -(c[3] - c[2])))
    used_faces = set()
    for room, face, lo, hi, host in candidates:
        key = id(room)
        kind = room["kind"]
        count = per_room.setdefault(key, {"art": 0, "shelf": 0})
        if (face["wall"], face["normal"]) in used_faces:
            continue
        limit = {"living": 2, "dining": 1, "bedroom": 1, "hall": 1, "kitchen": 1, "study": 1}[kind]
        if kind == "hall" and hi - lo < 1.4:
            continue
        if kind == "bedroom" and host is None:
            continue
        if kind == "dining" and host is not None:
            continue
        span = hi - lo
        if count["art"] < limit:
            centre = (lo + hi) / 2
            bottom = 1.1
            if host is not None:
                a0, a1 = _along(items[host]["rect"], face["axis"])
                centre = min(max((a0 + a1) / 2, lo + 0.3), hi - 0.3)
                span = min(span, a1 - a0)
                top_of_host = {"sofa": 0.9, "bed": 1.05, "single": 1.0}.get(items[host]["kind"], 0.95)
                bottom = top_of_host + 0.3
            pair = _pair(span) if kind != "hall" else 0
            if pair and bottom + pair * 1.32 > height - 0.35:
                pair = 0
            width, h = (pair, pair * 1.32) if pair else _art_size(span)
            if bottom + h > height - 0.35:
                continue
            if host is None:
                bottom = max(1.05 if pair else 1.15, min(1.5 - h / 2, height - 0.45 - h))
            step = (pair + _BETWEEN) / 2
            for shift in (-step, step) if pair else (0,):
                rect, rotation = _piece(face, centre + shift, width, _ART_DEPTH)
                result.append(
                    dict(kind="art", host=host if host is not None else _host_for(items, rect), rect=rect,
                         rotation=rotation, z=round(bottom, 3), h=round(h, 3), seed=len(result))
                )
            count["art"] += 1
            used_faces.add((face["wall"], face["normal"]))
        elif kind == "living" and count["shelf"] < 1 and span >= 1.3:
            width = min(1.4, span - 0.3)
            rect, rotation = _piece(face, (lo + hi) / 2, width, _SHELF_DEPTH)
            result.append(
                dict(kind="shelf", host=_host_for(items, rect), rect=rect, rotation=rotation, z=1.45, h=0.5, seed=len(result))
            )
            count["shelf"] += 1
            used_faces.add((face["wall"], face["normal"]))
    result.extend(_ledges(level, faces))
    return [r for r in result if r["host"] is not None]


def _ledges(level, faces):
    """A picture ledge above each TV unit that stands against a wall: the wall around a
    screen is the barest part of a living room."""
    result = []
    for index, item in enumerate(level["items"]):
        if item["kind"] != "tv" or level["height"] < 2.5:
            continue
        for face in faces:
            if not _backed_by(item, face):
                continue
            a0, a1 = _along(item["rect"], face["axis"])
            width = min(1.7, max(1.1, a1 - a0 + 0.3))
            centre = (a0 + a1) / 2
            clear = _free(level, face, [], centre - width / 2, centre + width / 2, 0.15)
            if len(clear) == 1 and clear[0][1] - clear[0][0] >= width - 1e-3:
                rect, rotation = _piece(face, centre, width, 0.12)
                result.append(dict(kind="ledge", host=index, rect=rect, rotation=rotation, z=1.6, h=0.4, seed=index))
            break
    return result


def _host_for(items, rect):
    """The nearest piece of furniture: wall dressing arrives with it."""
    cx, cy = rect[0] + rect[2] / 2, rect[1] + rect[3] / 2
    best = None
    for i, item in enumerate(items):
        if item["kind"] == "rug":
            continue
        x, y, w, d = item["rect"]
        distance = abs(cx - (x + w / 2)) + abs(cy - (y + d / 2))
        if best is None or distance < best[0]:
            best = distance, i
    return best[1] if best else None


def standing(level):
    """A floor lamp and a small table at the two ends of a living room sofa, where free."""
    result = []
    items = level["items"]
    taken = [i["rect"] for i in items if i["kind"] != "rug"]
    walls = [
        [min(x1, x2) - t / 2, min(y1, y2) - t / 2, abs(x2 - x1) + t, abs(y2 - y1) + t]
        for x1, y1, x2, y2, t in level["walls"]
    ]
    doors = list(styling.doors(level))
    for index, sofa in enumerate(items):
        if sofa["kind"] != "sofa":
            continue
        front = FACING.get(sofa.get("rotation", 0) % 360)
        room = _room_at(level, sofa["rect"][0] + sofa["rect"][2] / 2, sofa["rect"][1] + sofa["rect"][3] / 2)
        if front is None or room is None or room["kind"] != "living":
            continue
        axis = 0 if front[1] else 1
        low, high = _along(sofa["rect"], axis)
        back = _across(sofa["rect"], axis)
        wanted = [("lamp", 0.44), ("side", 0.42)]
        for end in (1, -1):
            for kind, size in list(wanted):
                along = high + 0.07 if end > 0 else low - 0.07 - size
                # Level with the back of the sofa, away from the walk past its front.
                across = back[0] + 0.02 if front[axis ^ 1] > 0 else back[1] - 0.02 - size
                rect = [along, across, size, size] if axis == 0 else [across, along, size, size]
                if not styling.inside(rect, room["rect"], 0.05):
                    continue
                if any(styling.overlap(rect, r, 0.03) for r in taken + walls + doors):
                    continue
                rect = [round(v, 4) for v in rect]
                taken.append(rect)
                result.append(
                    dict(kind=kind, host=index, rect=rect, rotation=sofa.get("rotation", 0), z=0.0,
                         h=1.58 if kind == "lamp" else 0.52, seed=index)
                )
                wanted.remove((kind, size))
                break
    return result


def dress(level, film=False):
    """Everything to hang on this floor's walls, kitchen first; in a finished film also
    what stands beside a sofa."""
    if not level.get("items"):
        return []
    return kitchen(level) + rooms(level) + (standing(level) if film else [])
