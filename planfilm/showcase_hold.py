"""Final hold of the showcase: stand inside the living room and look at its seating.

The tour path is the entrance walk of the plan. It ends 0.55 m inside the door and the
tour target lies 3 m straight ahead, so for the showcase's closing "living" shot the
camera stood in the hall (or a corridor) facing whatever wall was there. This module
keeps that path for the doorway and, only when it does not already end in a living room
with open view ahead, extends it with a wall-clear walk to an eye chosen by
``cinematography.still`` for the living room, and returns the target it looks at.

Pure standard library. Blender imports this file by path.
"""

import heapq
import math

if __package__:
    from . import cinematography, tour
else:  # Blender imports the scripts directly.
    import cinematography
    import tour

STEP = 0.4  # Grid spacing of the walking graph, metres.
LINK = 1.25  # Longest straight link between graph points.
SIDE = 0.15  # Clearance kept from wall faces on every link.
SOLID = 0.3  # Clearance kept from tall furniture.
CLOSE = 1.6  # A wall nearer than this straight ahead spoils the frame.
TALL = {"plant", "cabinet", "shower", "tv"}


def _inside(room, x, y):
    u, v, w, d = room["rect"]
    return u <= x <= u + w and v <= y <= v + d


def _wall_ahead(level, eye, target):
    """True when a wall (doors honoured) stands within CLOSE of the eye along its aim."""
    dx, dy = target[0] - eye[0], target[1] - eye[1]
    size = math.hypot(dx, dy)
    if size < 1e-6:
        return False
    reach = min(CLOSE, size)
    ahead = (eye[0] + dx / size * reach, eye[1] + dy / size * reach, eye[2])
    try:
        tour._check_walls(level, [tuple(eye), ahead])
    except ValueError:
        return True
    return False


def _free(level, a, b):
    """The straight walk a -> b, in plan metres, clears walls, doors and tall pieces."""
    try:
        tour._check_walls(level, [(*a, 1.5), (*b, 1.5)], margin=SIDE)
    except ValueError:
        return False
    for item in level.get("items", []):
        if item["kind"] not in TALL:
            continue
        x, y, w, d = item["rect"]
        lower, upper = (x - SOLID, y - SOLID), (x + w + SOLID, y + d + SOLID)
        if tour._clip_interval(a, b, lower, upper) is not None:
            return False
    return True


def _points(level, start, goal):
    """Grid points over the indoor rooms plus both sides of every door or passage."""
    rooms = [r for r in level["rooms"] if r["kind"] not in cinematography.OUTDOOR]
    points = {tuple(start), tuple(goal)}
    for room in rooms:
        u, v, w, d = room["rect"]
        for i in range(int(w / STEP) + 1):
            for j in range(int(d / STEP) + 1):
                points.add((round(u + 0.2 + i * STEP, 3), round(v + 0.2 + j * STEP, 3)))
    for opening in level["openings"]:
        if opening["kind"] == "window":
            continue
        x0, y0, x1, y1, thickness = level["walls"][opening["wall"]]
        length = math.hypot(x1 - x0, y1 - y0)
        ux, uy = (x1 - x0) / length, (y1 - y0) / length
        cx, cy = x0 + ux * opening["offset"], y0 + uy * opening["offset"]
        for side in (-1, 0, 1):
            gap = side * (thickness / 2 + 0.35)
            points.add((round(cx - uy * gap, 3), round(cy + ux * gap, 3)))
    return [p for p in points if any(_inside(r, *p) for r in rooms) or p in (tuple(start), tuple(goal))]


def walk(level, start, goal):
    """Shortest wall-clear polyline from ``start`` to ``goal`` (plan x, y), or None."""
    start, goal = tuple(start[:2]), tuple(goal[:2])
    points = _points(level, start, goal)
    near = {p: [q for q in points if q != p and math.dist(p, q) <= LINK] for p in points}
    seen = {}

    def free(a, b):
        key = (a, b) if a < b else (b, a)
        if key not in seen:
            seen[key] = _free(level, a, b)
        return seen[key]

    best, previous, queue = {start: 0.0}, {}, [(0.0, start)]
    while queue:
        cost, here = heapq.heappop(queue)
        if here == goal:
            break
        if cost > best[here]:
            continue
        for there in near[here]:
            total = cost + math.dist(here, there)
            if total < best.get(there, math.inf) and free(here, there):
                best[there], previous[there] = total, here
                heapq.heappush(queue, (total, there))
    if goal not in best:
        return None
    route = [goal]
    while route[-1] != start:
        route.append(previous[route[-1]])
    route.reverse()
    # String-pull: from each anchor jump to the farthest point still in direct reach.
    out, i = [route[0]], 0
    while i < len(route) - 1:
        j = len(route) - 1
        while j > i + 1 and not free(route[i], route[j]):
            j -= 1
        out.append(route[j])
        i = j
    return out


def living_hold(plan, path, target):
    """``(path, target, lens)`` for the closing shot; the tour's own when it is fine.

    The tour is kept when it already ends inside a living room with no wall within
    CLOSE straight ahead, when the plan has no living room, or when no wall-clear
    walk to a composed living-room view exists.
    """
    level = plan["floors"][0]
    living = [r for r in level["rooms"] if r["kind"] == "living"]
    keep = (path, target, None)
    if not living:
        return keep
    end = path[-1]
    if any(_inside(r, end[0], end[1]) for r in living) and not _wall_ahead(level, end, target):
        return keep
    best = None
    for room in sorted(living, key=lambda r: -r["rect"][2] * r["rect"][3])[:3]:
        view = cinematography.still(level, room)
        if view is not None and (best is None or view.score > best.score):
            best = view
    if best is None:
        return keep
    route = walk(level, end, best.eye)
    if route is None:
        return keep
    more = [[*p, end[2]] for p in route[1:-1]] + [list(best.eye)]
    new = [list(p) for p in path] + more
    try:
        tour._check_walls(level, new)
    except ValueError:
        return keep
    return new, list(best.target), best.lens
