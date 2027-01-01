"""Camera list of the finished film: the house fills the frame and nothing stands before it.

``edit.py`` calls ``generated`` unless the plan asks for the plain film, whose list it makes
itself. Outside cameras are solved from the house's own box: a bearing, an elevation and
how much of the frame the house takes; the distance follows. The closing view also keeps the
planting that gives the garden its name (``signature``) in the picture. Trees of the surrounding
woods that would cover the house in one of these shots are left out of the film
(``blockers``). Pure standard library; plan metres, y towards the street.
"""

import json
import math

from planfilm import film_style
from planfilm.building import opened, staging
from planfilm.landscape import environments, explore_site, plot, site_layout
from planfilm.landscape import yard as yards

from . import cinematography, edit, tour

LAWN = -0.43
ASPECT = 9 / 16
# Frames of the plan, the front, the closing, a detail and the stair.
PLAN, FRONT, CLOSING, DETAIL, STAIR = 96, 96, 144, 72, 72
EVENING = 192  # the closing in which the sun goes down (lighting/nightfall.py)
# Frames of the building beats. The first one of a staged build is close to the first courses.
BEATS, CLASSIC = (72, 72, 72, 96, 96), (0, 96, 72, 84, 96)
ROOMS = 5
GARDEN_SHOT = 96  # each near view of a planned garden
ENTRY, EYE = 84, 1.5  # frames of the way in, and the height of the lens
# Metres of front garden the closing view shows, and the half frame it may fill.
GARDEN, WHOLE = 6.0, 0.94
EDGE = 0.86  # radians from the aim at which a post is out of the 20 mm picture, with the slide
NEAR_BLOOM = 1.6  # metres a climbing plant in the picture keeps from the lens
TOTAL = 52  # seconds the rooms are stretched towards
# The tree by the house may hide this share of the walls at most, in any view of it.
COVER = 0.05
# What a close look is worth taking of, best first.
CLOSE = {"table": "Yemek masası", "coffee": "Sehpa", "desk": "Çalışma masası", "island": "Mutfak adası", "bed": "Yatak"}
KITCHEN = ("island", "counter", "stove", "sink", "fridge", "cabinet")


def _heading(eye, target):
    return math.atan2(target[0] - eye[0], -(target[1] - eye[1]))


def box(site):
    """Corners of the house with its eaves and roof."""
    h = site.house
    left, rear, right, front = h.left - 0.4, h.rear - 0.4, h.right + 0.4, h.front + 0.4
    top = site.height + 0.24 * min(right - left, front - rear)
    return [(x, y, z) for x in (left, right) for y in (rear, front) for z in (0.0, top)]


def signature(plan, site):
    """(points, side): the front planting and pool a view of this garden has to show.

    ``side`` is the front corner to look from: 1 when they lie left of the house's middle,
    seen from the street, and -1 to the right. No points when the garden has neither."""
    laid = plan.get("yard")
    if laid:
        # The pool, or the paved places, on the ground a planned garden uses.
        areas = [laid["pool"]] if laid["pool"] else [p["rect"] for p in laid["paving"]]
        near = [(u, y + d, LAWN) for x, y, w, d in areas for u in (x, x + w)]
        return near, 1 if sum(p[0] for p in near) / len(near) < site.house.cx else -1
    yard = explore_site.forecourt(plan["floors"], site.entry, explore_site.wants_pool(plan), explore_site.ahead(plan))
    if yard is None:
        return [], 1
    key = plan.get("environment")
    near = [(x, y, 0.5) for x, y in environments.borders(key, yard) if y < yard.bounds[3] + GARDEN]
    middle = yard.path_x
    if yard.pool:
        right, y, width, depth = yard.pool
        # The beds line the walk; without them the pool is what there is to see.
        middle = middle if near else right - width / 2
        near += [(x, y + depth / 2, 0.0) for x in (right - width, right)]
    return near, 1 if middle < site.house.cx else -1


def spread(eye, target, lens, points):
    """(left, right, down, up) of the points in half-frame units, or None behind the lens."""
    yaw = _heading(eye, target)
    flat = math.hypot(target[0] - eye[0], target[1] - eye[1])
    pitch = math.atan2(target[2] - eye[2], flat)
    fx, fy = math.sin(yaw), -math.cos(yaw)
    rx, ry = math.cos(yaw), math.sin(yaw)
    us, vs = [], []
    for x, y, z in points:
        dx, dy, dz = x - eye[0], y - eye[1], z - eye[2]
        ahead = dx * fx + dy * fy
        depth = ahead * math.cos(pitch) + dz * math.sin(pitch)
        if depth < 0.5:
            return None
        us.append((dx * rx + dy * ry) / depth * lens / 18)
        vs.append((dz * math.cos(pitch) - ahead * math.sin(pitch)) / depth * lens / 18 / ASPECT)
    return min(us), max(us), min(vs), max(vs)


def framed(site, bearing, elevation, lens, fill, drop=0.0, near=()):
    """Eye and target from which the house takes ``fill`` of the frame.

    ``bearing`` is where the camera stands, seen from the house: 180 is the street,
    180 to 270 the front left. Both are in degrees. ``drop`` lowers the house in the
    frame, in half frames, to leave sky for a title. ``near`` are points before the house
    that must stay in the picture; it then stands on them and ``drop`` is not used.
    """
    points, near = box(site), list(near)
    a, e = math.radians(bearing), math.radians(elevation)
    away = (math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e))
    side = (math.cos(a), math.sin(a))
    cx, cy = site.house.cx, site.house.cy
    target = [cx, cy, max(p[2] for p in points) * 0.45]
    eye = None
    # The near garden moves faster in the frame than the aim, so its steps are short.
    for _ in range(24 if near else 4):
        low, high = 1.0, 160.0
        for _ in range(40):
            middle = (low + high) / 2
            eye = tuple(t + d * middle for t, d in zip(target, away))
            s = spread(eye, target, lens, points)
            n = spread(eye, target, lens, points + near) if near else s
            if s is None or n is None or max(s[1] - s[0], s[3] - s[2]) > 2 * fill:
                low = middle
            elif near and max(n[1] - n[0], n[3] - n[2]) > 2 * WHOLE:
                low = middle
            else:
                high = middle
        eye = tuple(t + d * high for t, d in zip(target, away))
        s = spread(eye, target, lens, points + near)
        # Centre the house: move the aim sideways by the middle of what is seen.
        shift = (s[0] + s[1]) / 2 * 18 / lens * high * (0.4 if near else 1)
        target[0] -= side[0] * shift
        target[1] -= side[1] * shift
        middle = (s[2] + WHOLE) * 0.4 if near else (s[2] + s[3]) / 2 + drop
        target[2] += middle * ASPECT * 18 / lens * high
    eye = tuple(t + d * high for t, d in zip(target, away))
    ground = LAWN + site.rise(eye[0], eye[1])
    return (eye[0], eye[1], max(eye[2], ground + 1.5)), tuple(target)


def open_ground(site, eye, target):
    """True when no hill rises into the line from the lens to the foot of the house."""
    for i in range(1, 20):
        u = i / 20
        x, y = eye[0] + (target[0] - eye[0]) * u, eye[1] + (target[1] - eye[1]) * u
        z = eye[2] + (0.3 - eye[2]) * u
        if z < LAWN + site.rise(x, y) + 0.15:
            return False
    return True


def _outside(site, number, title, subject, frames, scene, options, move, amount, drop=0.0, near=()):
    """First option (bearing, elevation, lens, fill) with a clear, calm camera."""
    for bearing, elevation, lens, fill in options:
        eye, target = framed(site, bearing, elevation, lens, fill, drop, near)
        if not open_ground(site, eye, target) or site.hidden(eye, target):
            continue
        # A sideways or rising move has the composed frame in its middle.
        start = edit._moved(eye, target, move, amount)
        if move in ("slide", "rise"):
            half = [(b - a) / 2 for a, b in zip(start[0], start[1])]
            start = [edit._shift(p, *(-v for v in half)) for p in start]
        s = edit._build(
            number, title, subject, move, frames, start, lens,
            outside=True, exposure=edit.EXTERIOR_EXPOSURE, sun=edit.EXTERIOR_SUN, scene=scene,
        )
        at = (lambda s, i: math.floor(edit.scene_time(s, i))) if subject == "build" else (lambda s, i: 10**6)
        if edit._first_clear(site, [s], at):
            return s
    return None


def _courses(site, number, frames, scene, first):
    """Close on a front corner while the bricks come in; the lens climbs with the wall, or None.

    ``first`` is 1 when the film looks at the left corner, as in ``signature``."""
    cx, cy = site.house.cx, site.house.cy
    for side in (-first, first):
        (px, py), (dx, dy) = edit._corner(site, side)
        for reach, turn in ((3.6, 0.0), (3.6, 0.22), (3.6, -0.22), (4.6, 0.0), (5.4, 0.0)):
            c, s = math.cos(turn), math.sin(turn)
            ux, uy = dx * c - dy * s, dx * s + dy * c
            start = [(px + ux * r, py + uy * r, z) for r, z in ((reach, 0.55), (reach - 0.7, 1.75))]
            inward = (px + (cx - px) * 0.35, py + (cy - py) * 0.35)
            shot = edit._build(
                number, "İlk tuğlalar", "build", "rise", frames, (*start, (*inward, 0.75), (*inward, 1.15)), 20,
                outside=True, exposure=edit.EXTERIOR_EXPOSURE, sun=edit.EXTERIOR_SUN, scene=scene,
            )
            if edit._first_clear(site, [shot], lambda s, i: math.floor(edit.scene_time(s, i))):
                return shot
    return None


def _around(elevations, lens, fill, turn, first=1):
    """One front corner, then the other, each from a few heights. 1 is the sunny left."""
    return [
        (180 + side * angle, elevation, lens, fill)
        for angle in (turn, turn - 8, turn + 8)
        for side in (first, -first)
        for elevation in elevations
    ]


def poor(plan, shot):
    """Whether bare wall or a wardrobe takes a good part of an inside shot."""
    level = plan["floors"][shot.floor]
    base = sum(f["height"] for f in plan["floors"][:shot.floor])
    pose = edit.pose(shot, shot.frames // 2)
    eye = edit._shift(pose.eye, 0, 0, -base)
    room = level["rooms"][shot.room]
    blank = cinematography.assess(level, eye, pose.yaw, shot.lens, room)["blank"]
    # The wall behind a range and a sink in full view carries tiles, a hood and shelves,
    # and the tall piece beside them is the fridge.
    most, tall = (0.3, 0.25) if cinematography.cooks(level, eye, pose.yaw, shot.lens, room) > 0.65 else (0.1, 0.12)
    return blank > most or cinematography.blocked(level, eye, pose.yaw, shot.lens) > tall


def kitchen(plan, frames, scene, avoid=(), only=None):
    """A shot of the kitchen run from anywhere in the open space around it, or None.

    A run that no place shows without much bare wall is left out of the film."""
    for floor, level in enumerate(plan["floors"]):
        base = sum(f["height"] for f in plan["floors"][:floor])
        space = [r["rect"] for r in level["rooms"] if r["kind"] not in ("terrace", "balcony")]
        for index, room in enumerate(level["rooms"]):
            if room["kind"] != "kitchen" or (floor, index) in avoid or only not in (None, (floor, index)):
                continue
            x, y, w, d = room["rect"]
            run = [
                i for i in level.get("items", [])
                if i["kind"] in KITCHEN
                and x <= i["rect"][0] + i["rect"][2] / 2 <= x + w
                and y <= i["rect"][1] + i["rect"][3] / 2 <= y + d
            ]
            if not run:
                continue
            left = min(i["rect"][0] for i in run)
            right = max(i["rect"][0] + i["rect"][2] for i in run)
            back = min(i["rect"][1] for i in run)
            front = max(i["rect"][1] + i["rect"][3] for i in run)
            aim = ((left + right) / 2, (back + front) / 2)
            faces = [cinematography.FRONTS.get(i.get("rotation", 0), (0.0, 1.0)) for i in run]
            nx, ny = max(set(faces), key=faces.count)
            best = None
            for step in range(2, 12):
                reach = 1.4 + step * 0.25
                for angle in range(-60, 61, 10):
                    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
                    dx, dy = nx * c - ny * s, nx * s + ny * c
                    eye = (aim[0] + dx * reach, aim[1] + dy * reach, base + 1.4)
                    target = (aim[0], aim[1], base + 1.05)
                    if edit._crosses_wall(level, eye, (aim[0] + nx * 0.6, aim[1] + ny * 0.6, 0), 0.05):
                        continue
                    half = math.degrees(math.atan2(max(right - left, front - back) / 2 + 0.3, reach))
                    # The run fills most of the picture and is seen a little from the side.
                    score = abs(half - 30) / 10 + abs(abs(angle) - 30) / 30
                    if best is not None and score >= best[0]:
                        continue
                    for sign in (1, -1):
                        shot = edit._build(
                            0, room["name"], "detail", "slide", frames,
                            edit._moved(eye, target, "slide", 0.4, sign), 21, outside=False,
                            exposure=edit.INTERIOR_EXPOSURE["kitchen"], sun=0.0, scene=scene,
                            fstop=5.6, floor=floor, room=index,
                        )
                        if all(
                            edit._interior_free(level, space, edit._shift(edit.pose(shot, i).eye, 0, 0, -base))
                            for i in range(0, frames, 4)
                        ) and not edit._crosses_wall(level, shot.eye0, shot.eye1, 0.05) and not poor(plan, shot):
                            best = (score, shot)
                            break
            if best:
                return best[1]
    return None


def _open_between(level, a, b):
    """True when no wall stands between two plan points; a door or a passage lets through."""
    for index, (x0, y0, x1, y1, thickness) in enumerate(level["walls"]):
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 1e-6:
            continue
        u, v = (x1 - x0) / length, (y1 - y0) / length
        (s0, t0), (s1, t1) = (((x - x0) * u + (y - y0) * v, (y - y0) * u - (x - x0) * v) for x, y in (a, b))
        if t0 * t1 > 0:
            continue
        at = s0 if abs(t1 - t0) < 1e-9 else s0 - t0 * (s1 - s0) / (t1 - t0)
        if not -thickness / 2 <= at <= length + thickness / 2:
            continue
        if not any(
            o["wall"] == index and o["kind"] != "window" and abs(at - o["offset"]) < o["width"] / 2 - 0.08
            for o in level.get("openings", [])
        ):
            return False
    return True


def stair(plan, frames, scene):
    """A short look up the stair from beside its foot, or None when the house has none."""
    for floor, level in enumerate(plan["floors"][:-1]):
        base = sum(f["height"] for f in plan["floors"][:floor])
        best = None
        for item in level.get("items", []):
            if item["kind"] != "stairs" or item.get("climb", (0, 1))[0] > 0:
                continue
            x, y, w, d = item["rect"]
            # A flight climbs from its front to its back.
            nx, ny = cinematography.FRONTS.get(item.get("rotation", 0), (0.0, 1.0))
            run, wide = (w, d) if nx else (d, w)
            foot = x + w / 2 + nx * run / 2, y + d / 2 + ny * run / 2
            steps = [
                (foot[0] - nx * s - ny * side, foot[1] - ny * s + nx * side)
                for s in (0.1, 0.8, 1.5, 2.2) if s < run
                for side in (-0.35 * wide, 0.35 * wide)
            ]
            # From in front of the foot; beside it only where there is no room in front.
            for angle in sorted(range(-90, 91, 10), key=abs):
                if best and abs(angle) > 50:
                    break
                c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
                dx, dy = nx * c - ny * s, nx * s + ny * c
                for reach in (1.5, 1.75, 2.0, 2.25, 2.5, 2.75, 3.0):
                    eye = foot[0] + dx * reach, foot[1] + dy * reach
                    index = cinematography._room_at(level, *eye)
                    if index is None or level["rooms"][index]["kind"] in ("stairs", "terrace", "balcony", "bath"):
                        continue
                    seen = sum(_open_between(level, eye, p) for p in steps) / len(steps)
                    if seen < 0.6:
                        continue
                    target = foot[0] - nx * min(1.5, run / 2), foot[1] - ny * min(1.5, run / 2)
                    shot = edit._build(
                        0, "Merdiven", "room", "push", frames,
                        edit._moved((*eye, base + 1.5), (*target, base + 1.25), "push", 0.3), 20,
                        outside=False, exposure=1.1, sun=0.0, scene=scene, floor=floor, room=index,
                    )
                    local = [edit._shift(edit.pose(shot, i).eye, 0, 0, -base) for i in range(0, frames, 4)]
                    rects = edit._room_rects(level, level["rooms"][index])
                    if edit._crosses_wall(level, shot.eye0, shot.eye1, 0.05) or not all(
                        edit._interior_free(level, rects, p) for p in local
                    ):
                        continue
                    end = edit.pose(shot, frames - 1)
                    blank = cinematography.assess(level, local[-1], end.yaw, shot.lens, level["rooms"][index])["blank"]
                    if blank > 0.5:
                        continue
                    score = 3 * (1 - seen) + abs(abs(angle) - 30) / 30 + abs(reach - 2.25) + blank
                    if best is None or score < best[0]:
                        best = score, shot
        if best:
            return best[1]
    return None


def _drawn_up(item, subject):
    """Whether this is a chair of the table or desk itself."""
    (x, y, w, d), (a, b, c, e) = item["rect"], subject["rect"]
    return item["kind"] == "chair" and subject["kind"] in ("table", "desk") and max(a - x - w, x - a - c, b - y - d, y - b - e) < 0.6


def _seats(level, subject, eye, yaw, behind, lens=30):
    """Share of the picture's width that seats and beds take: seen from behind, or from the front.

    The chairs drawn up to the subject belong to it and do not count."""
    half = math.atan(18 / lens)
    a, b, c, e = subject["rect"]
    reach = math.dist(eye[:2], (a + c / 2, b + e / 2))
    taken = []
    for item in level.get("items", []):
        if item is subject or item["kind"] not in ("sofa", "chair", "bed", "single") or item.get("mount") == "ceiling":
            continue
        x, y, w, d = item["rect"]
        if _drawn_up(item, subject):
            continue
        front = cinematography._front(item)
        away = (eye[0] - x - w / 2, eye[1] - y - d / 2)
        if front is None or (front[0] * away[0] + front[1] * away[1] <= 0) != behind or math.hypot(*away) > reach + 1.5:
            continue
        turns = [math.remainder(math.atan2(px - eye[0], -(py - eye[1])) - math.radians(yaw), 2 * math.pi)
                 for px in (x, x + w) for py in (y, y + d)]
        if max(turns) - min(turns) < math.pi:
            taken.append((max(-half, min(turns)), min(half, max(turns))))
    share, end = 0.0, -half
    for a, b in sorted(taken):
        share += max(0.0, b - max(a, end))
        end = max(end, b)
    return share / (2 * half)


def _hidden(level, subject, eye):
    """Whether a piece higher than the subject stands between it and the lens."""
    a, b, c, e = subject["rect"]
    for item in level.get("items", []):
        if item is subject or item["kind"] == "rug" or item.get("mount") == "ceiling":
            continue
        if (item.get("tall") or cinematography.HEIGHT.get(item["kind"], 0.8)) < 0.75:
            continue
        x, y, w, d = item["rect"]
        if _drawn_up(item, subject) or (a < x + w / 2 < a + c and b < y + d / 2 < b + e):  # or it stands on the subject
            continue
        for u, v in ((a + c * i, b + e * k) for i in (0.2, 0.5, 0.8) for k in (0.2, 0.5, 0.8)):
            if tour._clip_interval(eye[:2], (u, v), (x, y), (x + w, y + d)) is not None:
                return True
    return False


def close_up(plan, frames, scene, rooms):
    """A near look at a table, a desk or a bed, from another side than its room's shot."""
    best = None
    for floor, level in enumerate(plan["floors"]):
        base = sum(f["height"] for f in plan["floors"][:floor])
        space = [r["rect"] for r in level["rooms"] if r["kind"] not in ("terrace", "balcony")]
        for item in level.get("items", []):
            if item["kind"] not in CLOSE:
                continue
            x, y, w, d = item["rect"]
            aim = (x + w / 2, y + d / 2)
            index = cinematography._room_at(level, *aim)
            if index is None or (item["kind"] == "coffee" and level["rooms"][index]["kind"] == "bedroom"):
                continue  # what stands at a bed is a bench
            taken = [s for s in rooms if (s.floor, s.room) == (floor, index)]
            for angle in range(0, 360, 15):
                a = math.radians(angle)
                out = (math.sin(a), -math.cos(a))
                yaw = (angle + 180) % 360
                if any(abs(math.remainder(yaw - edit.pose(s, 0).yaw, 360)) < 40 for s in taken):
                    continue
                edge = abs(out[0]) * w / 2 + abs(out[1]) * d / 2
                for reach in (0.9, 1.2, 1.5, 1.9):
                    eye = tuple(c + o * (edge + reach) for c, o in zip(aim, out)) + (base + 1.3,)
                    if edit._crosses_wall(level, eye, (*aim, 0), 0.05):
                        continue
                    shot = edit._build(
                        0, CLOSE[item["kind"]], "detail", "slide", frames,
                        edit._moved(eye, (*aim, base + 0.55), "slide", 0.4), 30, outside=False,
                        exposure=1.0, sun=0.0, scene=scene, fstop=4.0, floor=floor, room=index,
                    )
                    local = [edit._shift(edit.pose(shot, i).eye, 0, 0, -base) for i in range(0, frames, 4)]
                    if edit._crosses_wall(level, shot.eye0, shot.eye1, 0.05) or not all(
                        edit._interior_free(level, space, p) for p in local
                    ):
                        continue
                    seen = cinematography.assess(level, local[len(local) // 2], yaw, 30, level["rooms"][index])
                    small = 1.0 if max(w, d) < 0.7 else 0.0  # a side table is no subject of its own
                    if any(_hidden(level, item, p) for p in (local[0], local[-1])):
                        continue
                    ends = [(edit._shift(edit.pose(shot, i).eye, 0, 0, -base), edit.pose(shot, i).yaw) for i in (0, frames - 1)]
                    backs, fronts = max(_seats(level, item, *e, True) for e in ends), min(_seats(level, item, *e, False) for e in ends)
                    score = (list(CLOSE).index(item["kind"]) * 0.15 + floor * 0.1 + seen["blank"] + small + 2 * backs - 0.3 * fronts, angle, reach)
                    if best is None or score < best[0]:
                        best = score, shot
    return best and best[1]


def chosen_rooms(plan):
    """The rooms of the film. Two alike on two floors are shown once: the day rooms
    downstairs, the others upstairs."""
    found, out = edit._rooms(plan, 99), []

    def look(floor, index):
        level = plan["floors"][floor]
        x, y, w, d = level["rooms"][index]["rect"]
        inside = [
            (i["kind"], round(i["rect"][0] - x), round(i["rect"][1] - y))
            for i in level.get("items", [])
            if x <= i["rect"][0] + i["rect"][2] / 2 <= x + w and y <= i["rect"][1] + i["rect"][3] / 2 <= y + d
        ]
        return level["rooms"][index]["kind"], round(w), round(d), tuple(sorted(inside))

    for floor, index in found:
        same = [r for r in found if look(*r) == look(floor, index)]
        day = plan["floors"][floor]["rooms"][index]["kind"] in ("living", "dining", "kitchen")
        if (floor, index) == (same[0] if day else same[-1]):
            out.append((floor, index))
    if len(out) <= ROOMS:
        return out
    keep = set(edit._rooms(plan, ROOMS)) & set(out)
    keep |= set([r for r in out if r not in keep][: ROOMS - len(keep)])
    return [r for r in out if r in keep]


def covered(eye, tree, walls):
    """Share of the wall points a tree ``(x, y, height, shape)`` hides from the lens."""
    x, y, height, shape = tree
    radius, low = (height * v for v in environments.CROWNS[shape])
    hidden = 0
    for px, py, pz in walls:
        dx, dy = px - eye[0], py - eye[1]
        u = ((x - eye[0]) * dx + (y - eye[1]) * dy) / (dx * dx + dy * dy)
        if 0 < u < 1 and math.hypot(eye[0] + dx * u - x, eye[1] + dy * u - y) < radius:
            z = eye[2] + (pz - eye[2]) * u - LAWN
            hidden += low < z < height
    return hidden / len(walls)


def tree_share(plan, cuts, shot):
    """Share of the front that the garden's front tree hides in the middle of ``shot``."""
    site = edit.Site(plan)
    house, garden = site.house, environments.GARDENS[plan.get("environment") or "avlu"]
    shape = garden.trees[0]
    height = 4.6 * (1.12 if shape != "broadleaf" else min(1, garden.height))
    front = [
        (house.left + (house.right - house.left) * i / 16, house.front, 0.4 + (site.height - 0.8) * k / 4)
        for i in range(17) for k in range(5)
    ]
    eye = edit.pose(shot, shot.frames // 2).eye
    return covered(eye, (*tree_place(plan, cuts), height, shape), front)


class _TreePlace(tuple):
    """Keep the grove's (x, y) pair and pass the same camera decision to the yard."""

    def __new__(cls, place, hidden):
        result = super().__new__(cls, place)
        result.hidden = hidden
        return result


def tree_place(plan, cuts, usual=None):
    """(x, y) of the garden's front tree: beside the house, never before its front.

    ``usual`` is where it stands when no camera minds; the nearest free place to it wins."""
    site = edit.Site(plan)
    house, garden = site.house, environments.GARDENS[plan.get("environment") or "avlu"]
    yard = explore_site.forecourt(plan["floors"], site.entry, explore_site.wants_pool(plan), explore_site.ahead(plan))
    shape = garden.trees[0]
    height = 4.6 * (1.12 if shape != "broadleaf" else min(1, garden.height))
    usual = usual or (house.right + 1.9, house.front + 2.3)
    views = [
        edit.pose(s, i).eye for s in cuts if s.subject == "exterior" or s.title == "Bahçe"
        for i in (0, s.frames // 2, s.frames - 1)
    ]
    heights = [0.4 + (site.height - 0.8) * k / 4 for k in range(5)]
    front = [(house.left + (house.right - house.left) * i / 16, house.front, z) for i in range(17) for z in heights]
    side = {
        x: [(x, house.rear + (house.front - house.rear) * i / 8, z) for i in range(9) for z in heights]
        for x in (house.left, house.right)
    }
    places = sorted(
        ((x, house.rear + step * 0.8) for away in (1.9, 2.7, 3.5, 4.5, 6.0, 8.0)
         for x in (house.right + away, house.left - away)
         for step in range(int((house.front - house.rear + 6) / 0.8))),
        key=lambda p: math.dist(p, usual),
    )
    box = (house.left, house.rear, house.right, house.front)
    laid = plan.get("yard")
    used = [*yards.taken(laid), *laid["beds"], *([x - 1, y - 1, 2, 2] for x, y, _ in laid["palms"])] if laid else []
    trees = list(yards.accents(laid)) if laid else []
    hidden = blockers(trees, _wall_points(site), cuts, every_frame=True) if trees else set()
    reach = environments.CROWNS[shape][0] * height

    def overlaps(place):
        return {i for i, (x, y, _, w) in enumerate(trees) if math.dist(place, (x, y)) < reach + w / 2}

    best = None
    ring = plot.corners(plan)
    for place in [usual, *places]:
        if ring and plot.room(ring, *place) < plot.THICK + 0.3:
            continue
        if trees and overlaps(place) - hidden:
            continue
        if math.dist(environments.outside(place, box, reach), place) > 0.05:
            continue  # its branches would come through the wall
        if yard and abs(place[0] - yard.path_x) < yard.path_width / 2 + 2.4 and place[1] > house.front:
            continue
        if any(x - 1.4 < place[0] < x + w + 1.4 and y - 1.4 < place[1] < y + d + 1.4 for x, y, w, d in used):
            continue
        if yard and yard.pool and place[1] > house.front:
            if yard.pool.right - yard.pool.width - 1.5 < place[0] < yard.pool.right + 1.5:
                continue
        worst = 0.0
        for eye in views:
            walls = front + (side[house.left] if eye[0] < house.left else side[house.right] if eye[0] > house.right else [])
            near = math.dist(eye[:2], place) < reach + 1.2
            worst = max(worst, 1.0 if near else covered(eye, (*place, height, shape), walls))
        if best is None or worst < best[0] - 1e-9:
            best = worst, place
        if worst <= COVER:
            break
    place = best[1] if best else usual
    return _TreePlace(place, hidden | overlaps(place)) if trees else place


def garden(plan, scene, *, site=None):
    """Near views of a planned garden: over the water to the loungers, and the set table."""
    laid, out = plan.get("yard"), []
    if not laid:
        return out
    site = site or edit.Site(plan)

    def middle(kind):
        found = [i["rect"] for i in laid["items"] if i["kind"] == kind]
        return [sum(r[k] + r[k + 2] / 2 for r in found) / len(found) for k in (0, 1)] if found else None

    def shot(title, eye, target, lens, way=0.5):
        start = edit._moved(eye, target, "slide", way)
        half = [(b - a) / 2 for a, b in zip(start[0], start[1])]
        start = [edit._shift(p, *(-v for v in half)) for p in start]
        return edit._build(0, title, "exterior", "slide", GARDEN_SHOT, start, lens, outside=True,
                           exposure=edit.EXTERIOR_EXPOSURE, sun=edit.EXTERIOR_SUN, scene=scene, fstop=8.0)

    rest, table, options = middle("garden_lounger"), middle("garden_table"), []
    if laid["pool"]:
        x, y, w, d = laid["pool"]
        aim = rest or (x + w / 2, y - 1.5)
        lean = 0.12 * w if x + w / 2 < laid["path"][0] else -0.12 * w
        options.append([("Havuz başı", (aim[0] + lean * k, y + d + back, high), (aim[0] + 0.02 * w, aim[1], 0.35), 22)
                        for k, back, high in ((1, 0.2, 0.75), (2, 0.6, 1.0), (-1, 0.2, 0.9))])
    if table:
        paved = [p["rect"] for p in laid["paving"] if p["name"] == "dining"]
        w = min(5.5, max(r[0] + r[2] for r in paved) - min(r[0] for r in paved))
        centre, inner = table[0], 1 if table[0] > laid["path"][0] else -1
        aim = (centre + inner * 0.25, table[1] - 0.6, 0.3)
        eyes = [(centre - inner * w * k / 100, table[1] + back, 1.25 + (back - 2.75) * 0.28)
                for back in (2.75, 3.1, 3.5, 4.0, 4.5) for k in (28, 20, 36, 10, 44, 0, -10, -20, -30, -40)]
        posts = laid["pergola"]["posts"] if laid["pergola"] else []
        # From the middle between two posts neither stands in the picture.
        front = sorted(p[0] for p in posts if p[1] > table[1])
        views = [(eye, aim) for eye in eyes]
        views += [((x, table[1] + back, 1.25 + (back - 2.75) * 0.28), (x + (aim[0] - x) * turn, *aim[1:]))
                  for a, b in zip(front, front[1:]) if b - a > 1.5
                  for back in (2.75, 2.5, 2.3, 3.1) for turn in (1.0, 0.7, 0.4)
                  for x in ((a + b) / 2, (a + b) / 2 - 0.3, (a + b) / 2 + 0.3)]

        blooms = [(*(a + (b - a) * k / 4 for a, b in zip(p, q)), thick) for path, thick, _ in laid["vines"]
                  for p, q in zip(path, path[1:]) for k in range(5)]

        def aside(eye, point, aim):
            return abs(math.remainder(_heading(eye, point) - _heading(eye, aim), 2 * math.pi))

        def screened(view):
            """How far posts stand into the middle of the picture and flowers hang before the lens; near places first."""
            eye, aim = view
            close = max((NEAR_BLOOM + thick - math.dist(eye, (x, y, z)) for x, y, z, thick in blooms
                         if aside(eye, (x, y), aim) < 0.85 and abs(z - eye[2]) < 0.6 * math.dist(eye[:2], (x, y)) + thick), default=0)
            reach = math.dist(eye[:2], table)
            stand = sum(
                # Before the table a post cuts the picture wherever it stands; behind it, only in the middle.
                2 + (EDGE - turn) * 12 if near and turn < EDGE else max(0.0, 0.55 - turn) * 4
                for post in posts for near in [math.dist(eye[:2], post) < reach] for turn in [aside(eye, post, aim)]
            )
            return round(stand + max(0, close) * 12 + eye[1] - table[1] + abs(aim[0] - centre), 2)

        options.append([("Bahçe sofrası", *view, 20, 0.36) for view in sorted(views, key=screened)])
    for choices in options:
        # A lens that stands in a pot or a lounger looks for another place.
        for choice in choices:
            s = shot(*choice)
            eyes = [edit.pose(s, i).eye for i in (0, s.frames // 2, s.frames - 1)]
            if any(kind == "camera" for kind, _ in yards.faults(plan, laid, [e[:2] for e in eyes])):
                continue
            if edit._first_clear(site, [s], lambda s, i: 10**6):
                out.append(s)
                break
    return out


def entry(plan, scene, *, site=None):
    """Up to the front door while it opens, and in. None where something stands in the way."""
    site, level = site or edit.Site(plan), plan["floors"][0]
    (x, line, width, _), laid = site.entry, plan.get("yard")
    index = plan["tour"]["entry"]
    room = next((i for i, r in enumerate(level["rooms"]) if r["kind"] != "terrace"
                 and r["rect"][0] < x < r["rect"][0] + r["rect"][2] and abs(r["rect"][1] + r["rect"][3] - line) < 0.3), None)
    if room is None or level["openings"][index]["kind"] != "door" or width < 0.8:
        return None
    x -= 0.04  # a little away from the open leaf
    best = None
    for near in (1.7, 1.4, 1.1, 0.85):
        eye = (x, line - near, EYE)
        for turn in (0, -12, 12, -24, 24):
            a = math.radians(turn)
            look = (eye[0] + 3.2 * math.sin(a), eye[1] - 3.2 * math.cos(a), EYE - 0.22)
            for far in (2.5, 2.1):
                s = edit._build(0, "Ön kapıdan içeri", "entry", "push", ENTRY,
                                ((x, line + far, EYE), eye, (x, line - near - 3.2, EYE - 0.12), look), 22, outside=True,
                                exposure=edit.EXTERIOR_EXPOSURE, sun=edit.EXTERIOR_SUN, scene=scene, floor=0, room=room)
                speed, sweep = edit.roughness(s)
                if speed > edit.LIMITS[True][0] or sweep > edit.LIMITS[True][1] or not edit.enters(plan, s):
                    continue
                eyes = [edit.pose(s, i).eye[:2] for i in range(0, s.frames, 8)]
                if laid and any(kind == "camera" for kind, _ in yards.faults(plan, laid, eyes)):
                    continue
                if not site.trees_clear(s.eye0) or not site.wall_clear(s.eye0):
                    continue
                blank = cinematography.assess(level, eye, turn, 22, level["rooms"][room])["blank"]
                if blank > 0.55:
                    continue
                score = blank + 0.004 * abs(turn) - 0.1 * near
                if best is None or score < best[0]:
                    best = score, s
                break
    return best and best[1]


def side_of(plan, cuts):
    """1 when the film's last view stands left of the house, -1 when it stands right."""
    return -1 if cuts and cuts[-1].outside and cuts[-1].eye0[0] > edit.Site(plan).house.cx else 1


def _slot(frames):
    return (edit.FINISHED, edit.FINISHED + frames)


def _interiors(floors):
    # Only the furnished floors enter the search. Timing depends on the exterior shots later.
    plan = {"floors": floors}
    avoid, rooms = None, []
    for floor, index in chosen_rooms(plan):
        s = edit._room_setup(plan, 0, 96, floor, index, _slot(96), avoid)
        if s is not None and floors[floor]["rooms"][index]["kind"] == "kitchen" and poor(plan, s):
            # Seen from the open space beside it, or not at all.
            s = kitchen(plan, 96, _slot(96), only=(floor, index))
        if s is not None:
            rooms.append(s)
            avoid = s.move
    seen = {(s.floor, s.room) for s in rooms}
    detail = kitchen(plan, DETAIL, _slot(DETAIL), seen) or close_up(plan, DETAIL, _slot(DETAIL), rooms)
    return tuple(rooms), detail, stair(plan, STAIR, _slot(STAIR))


def generated(plan, *, interiors=None):
    """The film's list: plan, building beats, front, rooms, kitchen, closing."""
    site = edit.Site(plan)
    # The whole film looks at the corner from which the garden shows best.
    near, side = signature(plan, site)
    staged = staging.enabled(plan)
    edges = [1, *staging.VIEWS, edit.BUILD_END]
    slices = [(n, (a, b)) for n, a, b in zip((PLAN, *(BEATS if staged else CLASSIC)), edges, edges[1:])]
    cuts = [edit._plan_setup(site, 1, *slices[0])]
    close = _courses(site, 2, *slices[1], side) if staged else None
    if close is None:  # the wide view has the time of both
        slices[2] = (slices[1][0] + slices[2][0], (slices[1][1][0], slices[2][1][1]))
    four = slices[2:]
    old = {s.title: s for s in edit._build_setups(plan, site, 2, four, staged, side)}
    slide, pull = edit.AMOUNTS[True]["slide"], edit.AMOUNTS[True]["pull"]
    # The pieces of a staged build want a nearer look.
    wall, roof, share = ((13, 18), (27, 33), (0.86, 0.88)) if staged else ((15, 20), (30, 36), (0.80, 0.80))
    beats = [
        _outside(site, 3, "Duvarlar yükseliyor", "build", *four[0],
                 _around(wall, 26, share[0], 36, side), "slide", slide * (0.8 if close else 1.0)),
        old.get("Sıva ve boya"),
        _outside(site, 5, "Çatı kapanıyor", "build", *four[2],
                 _around(roof, 26, share[1], 24, side), "rise", 1.0),
        _outside(site, 6, "Bahçe", "build", *four[3],
                 _around((9, 13), 26, 0.80, 14, side), "pull", pull),
    ]
    if None in beats:
        names = ("Duvarlar yükseliyor", "Sıva ve boya", "Çatı kapanıyor", "Bahçe")
        beats = [b or old.get(n) for b, n in zip(beats, names)]
        beats = [b for b in beats if b is not None]
        if len(beats) < 4:
            beats = edit._reslice(([close] if close else []) + beats, edit.PLAN_SETTLE, edit.BUILD_END)
            close = None
    cuts += ([close] if close else []) + beats
    finished = [edit._exterior(site, 0, FRONT, "Ön cephe", "street", _slot(FRONT))]
    finished += garden(plan, _slot(GARDEN_SHOT), site=site)
    long = opened.frames(len(plan["floors"]))
    if long:
        finished.append(_outside(site, 0, "Evin içi yukarıdan", "opened", long, _slot(long),
                                 _around((50, 44, 56), 28, 1.04, 24, side), "slide", slide * 1.4))
    floors = plan["floors"]
    key = json.dumps(floors, sort_keys=True, allow_nan=False) if interiors is not None else None
    if interiors is not None and key in interiors:
        rooms, detail, climb = interiors[key]
    else:
        rooms, detail, climb = _interiors(floors)
        if interiors is not None and len(interiors) < 10:
            interiors[key] = rooms, detail, climb
    rooms = list(rooms)
    way = entry(plan, _slot(ENTRY), site=site)
    if way and not (rooms and edit._crossed(way, rooms[0])):
        finished.append(way)  # else the next view would look back at the door
    closing = EVENING if film_style.nightfall(plan) else CLOSING
    fixed = sum(c.frames for c in cuts) + sum(s.frames for s in finished if s) + CLOSING + (DETAIL if detail else 0) + (STAIR if climb else 0)
    if rooms:
        frames = int(max(84, min(132, round((TOTAL * edit.FPS - fixed) / len(rooms) / 12) * 12)))
        rooms = [s._replace(frames=frames) for s in rooms]
    if detail is not None:
        # After the day rooms of its own storey, so the film climbs the stairs once.
        day = ("living", "dining", "kitchen")
        here = [i for i, s in enumerate(rooms) if s.floor == detail.floor]
        last = [i for i in here if plan["floors"][detail.floor]["rooms"][rooms[i].room]["kind"] in day] or here
        at = last[-1] + 1 if last else 0
        if at and edit._crossed(rooms[at - 1], detail) and at in here:
            at += 1
        rooms.insert(at, detail)
    if climb is not None:
        # Between the storeys it joins.
        rooms.insert(sum(s.floor <= climb.floor for s in rooms), climb)
    finished += rooms
    ending = near and _outside(
        site, 0, "Bahçeden genel görünüm", "exterior", closing, _slot(closing),
        _around((10, 13, 16), 28, 0.72, 34, side), "pull", pull, near=near,
    )
    finished.append(
        ending or
        _outside(site, 0, "Bahçeden genel görünüm", "exterior", closing, _slot(closing),
                 _around((5, 8, 11), 28, 0.72, 34, side), "pull", pull, 0.24)
        or edit._exterior(site, 0, closing, "Bahçeden genel görünüm", "corner", _slot(closing))
    )
    cuts += [s for s in finished if s is not None]
    return [s._replace(number=i) for i, s in enumerate(edit._fit(cuts), 1)]


def blocks(eye, points, x, y, height, radius):
    """Does an upright object hold the lens or stand across a sight line to the house?"""
    ex, ey, ez = eye
    if math.hypot(x - ex, y - ey) < radius + 1.2:
        return True
    for px, py, pz in points:
        dx, dy = px - ex, py - ey
        length = dx * dx + dy * dy
        if not length:
            continue
        u = ((x - ex) * dx + (y - ey) * dy) / length
        if 0 < u < 1 and math.hypot(ex + dx * u - x, ey + dy * u - y) <= radius:
            if ez + (pz - ez) * u < height + 0.3:
                return True
    return False


def blockers(trees, points, cuts, *, every_frame=False):
    """Indexes of surrounding trees that cover the house, or hold the lens, in a shot."""
    out = set()
    for s in cuts:
        if not s.outside or s.subject == "plan":
            continue
        # A slide can pass through a near crown between the three woodland samples.
        for i in range(s.frames) if every_frame else (0, s.frames // 2, s.frames - 1):
            eye = edit.pose(s, i).eye
            for k, (tx, ty, h, w, *_) in enumerate(trees):
                if k not in out and blocks(eye, points, tx, ty, h, 0.5 * w):
                    out.add(k)
    return out


def _wall_points(site):
    house = site.house
    xs = [house.left + (house.right - house.left) * i / 6 for i in range(7)]
    ys = [house.rear + (house.front - house.rear) * i / 3 for i in range(4)]
    return [(x, y, z) for x in xs for y in ys for z in (0.4, site.height + 0.8)]


def hidden_trees(plan, cuts):
    """(x, y) of the woodland trees the film leaves out."""
    if not film_style.enabled(plan):
        return []
    site = edit.Site(plan)
    out = blockers(site.trees, _wall_points(site), cuts)
    # Nor does one grow through the crown of a tree of the garden.
    for x, y, _, wide in yards.accents(plan["yard"]) if plan.get("yard") else ():
        out |= {k for k, (u, v, _, w, *_) in enumerate(site.trees) if math.dist((x, y), (u, v)) < 0.4 * (wide + w)}
    return [site.trees[k][:2] for k in sorted(out)]
