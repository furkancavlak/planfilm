"""Sample the 25-second camera move in plan metres (+Y towards the street)."""

import math
from typing import NamedTuple

if __package__:
    from . import opening_camera, orient, site_layout, staging
    from . import showcase as timing
else:  # Blender imports the scripts directly.
    import opening_camera
    import orient
    import showcase as timing
    import site_layout
    import staging


class Shot(NamedTuple):
    eye: tuple[float, float, float]
    pitch: float
    yaw: float
    lens: float
    focus: float
    aperture: float


def _ease(frame, first, last):
    u = min(1.0, max(0.0, (frame - first) / (last - first)))
    return u * u * (3 - 2 * u)


def _mix(a, b, weight):
    return a + (b - a) * weight


def _point(a, b, weight):
    return tuple(_mix(x, y, weight) for x, y in zip(a, b))


def _angles(eye, target):
    dx, dy, dz = (b - a for a, b in zip(eye, target))
    return math.atan2(math.hypot(dx, dy), -dz), math.atan2(-dx, -dy)


def _orbit(frame, site, height, entry):
    left, rear, right, front = site
    span = site_layout.camera_span(site)
    cx, cy = (left + right) / 2, (rear + front) / 2
    build = _ease(frame, timing.PLAN_END, timing.FLOORS_END)
    roof = _ease(frame, timing.FLOORS_END, timing.ROOF_END)
    garden = _ease(frame, timing.ROOF_END, timing.GARDEN_END)
    # Keep the crane inside the opening between the side and street trees.
    pitch = math.radians(52 * build + 6 * roof + 27 * garden)
    yaw = math.radians(-29 * build * (1 - garden))
    lens = 36 - 6 * _ease(frame, timing.PLAN_END, timing.ROOF_END)
    x = _mix(cx - 0.38 * (1 - build), entry[0], garden)
    y = cy - 0.48 * (1 - build)
    z = height * 0.44 * build
    intro = _ease(frame, 1, timing.PLAN_END)
    distance = span * (1.11 + 0.035 * (1 - intro) - 0.09 * build)
    radius = distance * math.sin(pitch)
    eye = x + radius * math.sin(yaw), y + radius * math.cos(yaw), z + distance * math.cos(pitch)
    return Shot(eye, pitch, yaw, lens, distance, 8 - 1.7 * garden)


def _along(path, lengths, distance):
    """Move on the validated segments, including the exact corner vertices."""
    for (a, b), length in zip(zip(path, path[1:]), lengths):
        if distance <= length:
            return _point(a, b, distance / length)
        distance -= length
    return path[-1]


def camera_path(plan, entry, height):
    """Yield frame 1 through 600, with no extrapolation past the last waypoint.

    The crane is designed for a front (+Y) entrance. For a side or top entrance
    the move is sampled in the turned copy and every shot is turned back, so the
    camera approaches the facade that actually holds the door.
    """
    turned, frame = orient.canonical(plan)
    if frame is None:
        yield from _front_path(plan, entry, height)
        return
    back = frame.inverse()
    entry = (*frame.point(entry), *entry[2:])
    turn = math.radians(frame.turn)
    for shot in _front_path(turned, entry, height):
        yield shot._replace(eye=(*back.point(shot.eye), shot.eye[2]), yaw=shot.yaw + turn)


def _front_path(plan, entry, height):
    levels = plan["floors"]
    site = site_layout.bounds(levels)
    tour = plan["tour"]
    path = []
    for point in tour["path"]:
        if not path or point != path[-1]:
            path.append(point)
    lengths = [math.dist(a, b) for a, b in zip(path, path[1:])]
    target = tour.get("target", levels[0].get("camera", {}).get("target"))
    if target is None:
        target = ((site[0] + site[2]) / 2, (site[1] + site[3]) / 2, 1.18)
    start = timing.APPROACH_END + 1
    duration = timing.SETTLE_END - start
    dolly = min(0.10, lengths[-1])
    travel = sum(lengths) - dolly
    # The arrival tangent matches the initial derivative of the cubic ease-out.
    velocity = 3 * travel / duration
    tangent = tuple((b - a) / lengths[0] * velocity for a, b in zip(path[0], path[1]))
    if staging.enabled(plan):
        # The staged opening follows the building; it ends on the same pose.
        def orbit(frame):
            return _orbit(frame, site, height, entry)

        for shot in opening_camera.shots(plan, entry, height, orbit, Shot):
            yield shot
    else:
        for frame in range(1, timing.GARDEN_END + 1):
            shot = _orbit(frame, site, height, entry)
            yield shot

    # Descend to the entry axis before the porch. A cubic Hermite segment
    # joins the stationary crane to the first leg without steering through it.
    for frame in range(timing.GARDEN_END + 1, start):
        u = (frame - timing.GARDEN_END) / (start - timing.GARDEN_END)
        weight = _ease(frame, timing.GARDEN_END, start)
        eye = _point(shot.eye, path[0], weight)
        eye = tuple(x - v * (start - frame) * u * u for x, v in zip(eye, tangent))
        yield Shot(
            eye,
            _mix(shot.pitch, math.radians(88), weight),
            0.0,
            _mix(shot.lens, 23, weight),
            _mix(shot.focus, 3.6, weight),
            shot.aperture,
        )

    yaw = 0.0
    for frame in range(start, timing.FRAMES + 1):
        u = min(1, (frame - start) / duration)
        creep = _ease(frame, timing.SETTLE_END, timing.HOLD_START - 1)
        distance = travel * (1 - (1 - u) ** 3) + dolly * creep
        eye = tuple(path[-1]) if creep == 1 else _along(path, lengths, distance)
        turn = _ease(frame, start, timing.ENTRY_END + 16)
        pitch, aim = _angles(eye, target)
        # Unwrap the yaw before interpolation so a rearward target cannot
        # cause a complete revolution as the camera passes its centre line.
        yaw += math.remainder(aim - yaw, math.tau)
        yield Shot(
            eye,
            _mix(math.radians(88), pitch, turn),
            yaw * turn,
            23,
            _mix(3.6, max(0.6, math.dist(eye, target)), turn),
            _mix(shot.aperture, 5.6, turn),
        )
