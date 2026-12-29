"""Choose the room sun by the patches it casts into the middle frame of a shot."""

import math

from planfilm.camera import cinematography
from planfilm.furniture import placement

from . import settings

# Samples along each axis. Each floor is measured once, each pane for every direction.
FLOOR_STEPS = 28
WINDOW_STEPS = 14


def _walls(level):
    """Wall axes with the gaps a ray can pass through, in metres along each wall."""
    gaps = [[] for _ in level["walls"]]
    for o in level["openings"]:
        window = o["kind"] == "window"
        sill = o.get("sill", 0.86 if window else 0)
        head = sill + o.get("height", 1.38 if window else 2.18)
        gaps[o["wall"]].append((o["offset"], o["width"] / 2, sill, head))
    walls = []
    for i, (x, y, u, v, _) in enumerate(level["walls"]):
        length = math.hypot(u - x, v - y)
        if length > 1e-6:
            walls.append((x, y, (u - x) / length, (v - y) / length, length, gaps[i]))
    return walls


def _hit(walls, origin, direction, limit):
    """First solid wall on a ray, or limit. Ignore the window the ray starts in."""
    x, y, z = origin
    dx, dy, dz = direction
    for a, b, ux, uy, length, gaps in walls:
        cross = dx * uy - dy * ux
        if abs(cross) < 1e-9:
            continue
        t = ((a - x) * uy - (b - y) * ux) / cross
        if not 1e-6 < t < limit:
            continue
        at = ((a - x) * dy - (b - y) * dx) / cross
        if not 0 <= at <= length:
            continue
        h = z + t * dz
        if gaps and any(abs(at - centre) < half and low < h < high for centre, half, low, high in gaps):
            continue
        limit = t
    return limit


def _boxes(level):
    """Furniture bounds, with local axes for pieces turned away from a quarter turn."""
    boxes = []
    for item in level.get("items", []):
        kind = item["kind"]
        tall = item.get("tall", cinematography.HEIGHT.get(kind, 0.7))
        if kind == "rug" or tall < 0.1 or (kind == "accent" and "on" in item):
            continue
        z = item.get("z", 0)
        # The plan rect already includes the quarter turn. Only the extra yaw remains.
        turn = item.get("rotation", 0)
        angle = math.radians(item.get("yaw", turn) - turn)
        local = None
        if angle:
            w, d = item["rect"][2:]
            local = (*placement.middle(item), math.cos(angle), math.sin(angle), w / 2, d / 2)
        boxes.append((*placement.box(placement.corners(item)), z, z + tall, local))
    return boxes


def _box_hit(boxes, origin, direction, limit):
    """Clip the ray to each box's three pairs of faces and keep the first entry."""
    x, y, z = origin
    dx, dy, dz = direction
    u, v, h = x + dx * limit, y + dy * limit, z + dz * limit
    for left, back, right, front, low, high, local in boxes:
        # Most pieces miss even the bounding rectangle of this short ray.
        if (
            x < left and u < left or x > right and u > right
            or y < back and v < back or y > front and v > front
            or z < low and h < low or z > high and h > high
        ):
            continue
        if local:
            cx, cy, c, s, w, d = local
            px, py = x - cx, y - cy
            axes = (
                (px * c + py * s, dx * c + dy * s, -w, w),
                (py * c - px * s, dy * c - dx * s, -d, d),
            )
        else:
            axes = ((x, dx, left, right), (y, dy, back, front))
        start, end = 0, limit
        for p, step, a, b in (*axes, (z, dz, low, high)):
            if abs(step) < 1e-9:
                if not a <= p <= b:
                    break
                continue
            if step < 0:
                a, b = b, a
            start = max(start, (a - p) / step)
            end = min(end, (b - p) / step)
            if start >= end:
                break
        else:
            limit = start
    return limit


def _view(walls, rects, eye, yaw, lens, pitch, shift, boxes=()):
    """Weight points in the shot, returning zero outside the room or picture."""
    turn, tilt = math.radians(yaw), math.radians(pitch)
    fx, fy = math.sin(turn), -math.cos(turn)
    c, s = math.cos(tilt), math.sin(tilt)
    half = cinematography.SENSOR / (2 * lens)
    # The camera can perch over a seat or stand inside its approximate box.
    blockers = [box for box in boxes if _box_hit([box], eye, (0, 0, -1), eye[2]) == eye[2]]

    def weight(x, y, z):
        dx, dy, dz = x - eye[0], y - eye[1], z - eye[2]
        ahead = dx * fx + dy * fy
        depth = ahead * c + dz * s
        side = abs(dy * fx - dx * fy)
        if depth <= 0 or side > depth * half:
            return 0
        # A level camera shifts the lens to keep vertical edges upright.
        up = dz * c - ahead * s - 2 * shift * depth * half
        if abs(up) > depth * half * 9 / 16:
            return 0
        if not any(a <= x <= a + w and b <= y <= b + d for a, b, w, d in rects):
            return 0
        if _hit(walls, eye, (dx, dy, dz), 1) < 1:
            return 0
        # A ray ending on a lit top or side may meet that face at exactly 1.
        if _box_hit(blockers, eye, (dx, dy, dz), 1) < 1 - 1e-6:
            return 0
        # A bright foreground can bleach nearby chairs. Prefer 2-6 m away
        # and give less credit to light at the very edge of the picture.
        d = math.hypot(dx, dy)
        reach = 0.1 if d < 1.5 else min(1, d / 2, 6 / d)
        # A chair or table close to the lens takes much more of the picture
        # than the same area in the middle of the room, about four metres away.
        if z:
            reach *= min(1, (d / 4) ** 2)
        edge = max(side, abs(up) * 16 / 9) / (depth * half)
        return reach * (1 - 0.5 * edge**2)

    return weight


def _floor(rects, weight):
    """Visible square metres, sampled separately in each arm of an L-shaped room."""
    area = 0
    for x, y, w, d in rects:
        dx, dy = w / FLOOR_STEPS, d / FLOOR_STEPS
        for i in range(FLOOR_STEPS):
            for j in range(FLOOR_STEPS):
                if weight(x + (i + 0.5) * dx, y + (j + 0.5) * dy, 0):
                    area += dx * dy
    return area


def _patch(window, walls, height, ray, boxes):
    """Land samples on the floor, furniture or low walls, weighted by floor area."""
    dx, dy, slope = ray
    nx, ny = window["inward"]
    facing = dx * nx + dy * ny
    if facing <= 1e-6:
        return
    # At a slant the sides and top of the wall reveal cut into the opening.
    run = window["thickness"] / facing
    width = window["width"] - run * abs(dx * ny - dy * nx)
    rise = window["head"] - window["sill"] - run * slope
    if width <= 0 or rise <= 0:
        return
    cx, cy = window["centre"]
    area = width * rise * facing / slope / WINDOW_STEPS**2
    for i in range(WINDOW_STEPS):
        offset = ((i + 0.5) / WINDOW_STEPS - 0.5) * width
        x, y = cx + ny * offset, cy - nx * offset
        for j in range(WINDOW_STEPS):
            z = window["sill"] + run * slope / 2 + (j + 0.5) * rise / WINDOW_STEPS
            # A neighbouring wing can shade the glass up to its roof line.
            reach = (height - z) / slope
            if _hit(walls, (x, y, z), (-dx, -dy, slope), reach) < reach:
                continue
            reach = z / slope
            wall = _hit(walls, (x, y, z), (dx, dy, -slope), reach)
            t = _box_hit(boxes, (x, y, z), (dx, dy, -slope), wall)
            h = z - slope * t if t < reach else 0
            # Stay on the lit side of the wall when testing the sight line.
            if t == wall and wall < reach:
                if h > 1.5:
                    continue
                t -= 0.001
            yield x + t * dx, y + t * dy, h, area


def _score(windows, walls, boxes, height, weight, floor, yaw, bearing, elevation):
    turn = math.radians(bearing)
    ray = -math.sin(turn), math.cos(turn), math.tan(math.radians(elevation))
    lit = good = raised = good_raised = 0
    for window in windows:
        for x, y, z, area in _patch(window, walls, height, ray, boxes):
            seen = weight(x, y, z)
            if not seen:
                continue
            if z:
                raised += area
                good_raised += area * seen
            else:
                lit += area
                good += area * seen
    # Aim for 4-15% of the visible floor. A single sample between chairs
    # should not earn full credit when almost no floor is in the shot.
    score = good / max(0.25, 0.04 * floor, lit)
    if lit:
        score *= min(1, 0.15 * max(floor, lit) / lit)
    # Walls and furniture may fill the frame even when the floor is hidden.
    # Give a square metre of light on them up to half credit.
    score += 0.5 * good_raised / max(1, raised)
    facing = math.cos(math.radians(bearing - yaw))
    return score * (1 - 0.15 * abs(facing - 0.25))


def room_light(level, room, eye, yaw, lens, elevation, *, pitch=0, shift=0):
    """Sun bearing and elevation in degrees, or None without an outside window.

    The eye is in plan metres above this storey's floor. Pitch is in degrees and
    shift is the vertical lens shift in sensor widths.
    """
    fallback = settings.room_sun(level, room, yaw)
    if fallback is None:
        return None
    target = level["rooms"][room]
    parts = [
        i for i, r in enumerate(level["rooms"])
        if r["name"] == target["name"] and r["kind"] == target["kind"]
    ]
    rects = [level["rooms"][i]["rect"] for i in parts]
    windows = [w for w in cinematography.windows(level, doors=True) if w["room"] in parts]
    walls = _walls(level)
    boxes = _boxes(level)
    weight = _view(walls, rects, eye, yaw, lens, pitch, shift, boxes)
    floor = _floor(rects, weight)
    best, direction = 0, (fallback, elevation)
    # Prefer the original elevation and bearing when scores tie.
    for angle in (elevation, elevation - 3, elevation + 3):
        if not 20 <= angle <= 34:
            continue
        for bearing in (fallback, *range(3, 360, 6)):
            score = _score(windows, walls, boxes, level["height"], weight, floor, yaw, bearing, angle)
            if score > best:
                best, direction = score, (bearing, angle)
    return direction
