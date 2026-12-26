"""Translate ground-floor clicks in plan metres into a validated, continuous tour."""

import math
from copy import deepcopy

from planfilm.camera import explore, walk
from planfilm.camera.tour import _point
from planfilm.shared import orient

from .contract import number, require, validate, vector
from planfilm.engine import tour_options

DOOR_WIDTH = 0.95
FPS = 24


def _add_doors(level, doors):
    openings = level["openings"]
    require(isinstance(doors, list), "Yeni kapıları liste olarak gönderin.")
    require(len(openings) + len(doors) <= 600, "Bir katta en fazla 600 açıklık olabilir.")
    for i, door in enumerate(doors, 1):
        prefix = f"{i}. yeni kapı · "
        require(isinstance(door, dict), prefix + "Duvar ve konum gerekli.")
        wall, offset = door.get("wall"), door.get("offset")
        require(
            type(wall) is int and 0 <= wall < len(level["walls"]),
            prefix + "Duvar bulunamadı.",
        )
        require(wall not in level.get("parapets", []), prefix + "Korkuluğa kapı eklenemez.")
        axis = level["walls"][wall]
        require(
            orient.horizontal(axis) or abs(axis[2] - axis[0]) < 0.0001,
            prefix + "Eğik duvarda açıklık desteklenmiyor.",
        )
        length = math.dist(axis[:2], axis[2:4])
        require(
            number(offset, 0, 150) and DOOR_WIDTH / 2 <= offset <= length - DOOR_WIDTH / 2,
            prefix + "95 cm genişliğindeki kapıyı duvarın uçlarından uzaklaştırın.",
        )
        openings.append(dict(kind="door", wall=wall, offset=offset, width=DOOR_WIDTH))


def _room(level, x, y, *, boundary=False):
    for i, room in enumerate(level["rooms"]):
        a, b, w, d = room["rect"]
        if a < x < a + w and b < y < b + d:
            return i
        if boundary and a <= x <= a + w and b <= y <= b + d:
            return i
    return None


def _entrance(level, entry):
    openings = level["openings"]
    require(
        type(entry) is int and 0 <= entry < len(openings),
        "Zemin kattaki giriş kapısını seçin.",
    )
    op = openings[entry]
    wall = level["walls"][op["wall"]]
    require(
        op["kind"] in ("door", "passage") and op["wall"] not in level.get("parapets", []),
        "Giriş için bir dış duvardaki kapıyı veya geçidi seçin.",
    )
    quarter = orient.outward(level, op)
    require(
        quarter is not None,
        "Girişin bir yanı oda, diğer yanı bahçe olmalı. Alt cephede ya da sağ, sol "
        "veya üst cephede bir dış kapı seçin.",
    )
    # Walk along the outward normal of the chosen facade. The bottom facade
    # keeps the original arithmetic, so earlier routes are reproduced exactly.
    nx, ny = orient.NORMALS[quarter]
    x, y = orient.door_center(wall, op["offset"])
    half = wall[4] / 2

    def at(side, distance, z):
        a, b = side * nx, side * ny
        return [x + a * half + a * distance, y + b * half + b * distance, z]

    height = min(1.5, level["height"] - 0.3)
    arrival = at(-1, 0.55, height)
    path = [at(1, 2.6, height), at(1, 0.16, height), at(-1, 0.16, height), arrival]
    target = [arrival[0] - 3 * nx, arrival[1] - 3 * ny, height - 0.25]
    return dict(entry=entry, path=path, target=target)


def _yaw(a, b):
    return math.degrees(math.atan2(b[0] - a[0], a[1] - b[1]))


def _final_target(level, room, eye, yaw):
    """Prefer a visible furnishing, then a window on this room's perimeter."""
    x, y, w, d = room["rect"]
    candidates = []

    def consider(target, *, window=False):
        distance = math.dist(eye, target)
        if not 1.35 <= distance <= 8:
            return
        # Stop the sight line just inside the glass for the wall clearance check.
        end = _point(eye, target, 1 - 0.45 / distance) if window else target
        if explore._clear(level, eye, end):
            candidates.append((window, abs(distance - 3), target))

    for item in explore._items(level, room):
        if item["kind"] in {"sofa", "bed", "single", "table", "island", "desk", "tub", "counter"}:
            a, b, u, v = item["rect"]
            consider((a + u / 2, b + v / 2, 0.88))
    for op in level["openings"]:
        if op["kind"] != "window" or op["width"] < 0.6:
            continue
        a, b, u, v, _ = level["walls"][op["wall"]]
        t = op["offset"] / math.hypot(u - a, v - b)
        px, py = a + t * (u - a), b + t * (v - b)
        on_side = min(abs(px - x), abs(px - x - w)) < 0.001 and y < py < y + d
        on_end = min(abs(py - y), abs(py - y - d)) < 0.001 and x < px < x + w
        if on_side or on_end:
            consider((px, py, op.get("sill", 0.86) + op.get("height", 1.38) / 2), window=True)
    if candidates:
        return min(candidates)[2]
    corners = [(x + i * w, y + j * d, 1.15) for i in (0.1, 0.9) for j in (0.1, 0.9)]

    def score(corner):
        turn = abs(math.remainder(_yaw(eye, corner) - yaw, 360))
        return math.dist(eye, corner) - turn / 300

    return max(corners, key=score)


def _direct(level, tour, points):
    start = tour["path"][-1]
    route = tour["walk"] = []
    ends = []
    elapsed = 0

    def add(i, frames, eye, yaw, pitch=-5, **meta):
        nonlocal elapsed
        elapsed += frames
        require(elapsed <= 5760, f"{i}. durak · Yürüyüş dört dakikayı aşıyor. Rotayı kısaltın.")
        require(len(route) < 200, f"{i}. durak · Rota çok uzun. Birkaç ara noktayı kaldırın.")
        route.append(dict(frames=frames, eye=eye, yaw=yaw, pitch=pitch, **meta))

    # A short turn after arrival makes each pin seek to the actual clicked
    # position. Repeating that position also prevents splines cutting corners.
    last_room = None
    # The camera arrives facing inwards, which is -Y only on the bottom facade.
    inward = _yaw(*tour["path"][-2:])
    yaw = _yaw(start, points[0]) if start[:2] != points[0] else inward
    turn = abs(math.remainder(yaw - inward, 360))
    add(1, max(12, math.ceil(turn / 1.5)), start.copy(), yaw, label="Kapıdan içeri")
    previous = start
    for i, point in enumerate(points, 1):
        eye = [*point, start[2]]
        distance = math.dist(previous, eye)
        require(i == 1 or distance > 0, f"{i}. durak · Önceki duraktan farklı bir yer seçin.")
        # Split long straight segments at the engine's 480-frame step limit.
        frames = max(8, round(distance * FPS / 0.8))
        parts = math.ceil(frames / 480)
        for j in range(1, parts + 1):
            pos = eye if j == parts else [a + (b - a) * j / parts for a, b in zip(previous, eye)]
            add(i, frames * j // parts - frames * (j - 1) // parts, pos, yaw)

        room_id = _room(level, *point)
        meta = {}
        if room_id is not None and room_id != last_room:
            room = level["rooms"][room_id]
            label = "".join(c if c.isprintable() else " " for c in room["name"]).strip()
            meta = dict(label=label[:150] or f"Oda {room_id + 1}", floor=0, room=room_id)
            last_room = room_id
        aim = yaw
        if i < len(points):
            aim = _yaw(eye, points[i])
        elif room_id is not None:
            target = _final_target(level, level["rooms"][room_id], eye, yaw)
            aim = _yaw(eye, target)
            pitch = math.degrees(math.atan2(target[2] - eye[2], math.dist(point, target[:2])))
            meta.update(
                pitch=max(-22, min(12, pitch)), focus=max(0.3, min(300, math.dist(eye, target)))
            )
        turn = abs(math.remainder(aim - yaw, 360))
        hold = 36 if i == len(points) else 12 if meta else 4
        add(i, max(hold, math.ceil(turn / 1.5)), eye, aim, **meta)
        ends.append(len(route))
        previous, yaw = eye, aim
    return ends


def _blocked_stop(plan, ends):
    """Locate the first blocked leg without parsing translated error messages.

    Each leg ends with a stationary turn. Removing later legs therefore leaves
    every earlier position unchanged, including the sway applied by walk.poses.
    """
    tour = plan["tour"]
    lo, hi = 0, len(ends) - 1
    while lo < hi:
        middle = (lo + hi) // 2
        prefix = dict(tour, walk=tour["walk"][: ends[middle]])
        try:
            walk.validate_walk(dict(plan, tour=prefix))
        except ValueError:
            hi = middle
        else:
            lo = middle + 1
    return lo + 1


def build_route(plan, entry, points, doors=None):
    """Return a new plan. Opening indices include new doors in click order."""
    validate(plan)
    require(isinstance(points, list) and 1 <= len(points) <= 99, "1–99 durak seçin.")
    result = deepcopy(plan)
    level = result["floors"][0]
    if doors is not None:
        _add_doors(level, doors)
        validate(result)
    tour = result["tour"] = _entrance(level, entry)
    for i, point in enumerate(points, 1):
        require(vector(point, 2, -300, 300), f"{i}. durak · Metre cinsinden [x, y] gerekli.")
        require(
            _room(level, *point, boundary=True) is not None,
            f"{i}. durak · Zemin katın içinde bir nokta seçin.",
        )
    ends = _direct(level, tour, points)
    try:
        tour_options(result, presentation=True, walk=True)
    except ValueError as error:
        # Report shared plan and entrance errors before attributing a collision to a click.
        tour_options(result, presentation=True)
        stop = _blocked_stop(result, ends)
        raise ValueError(f"{stop}. durak · {error}") from error
    return result
