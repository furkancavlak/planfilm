"""One-based storyboard for the optional 25-second villa shot, independent of Blender."""

import math

FPS = 24
PLAN_END = 48
FLOORS_END = 144
ROOF_END = 192
GARDEN_END = 288
APPROACH_END = 384
ENTRY_END = 432
SETTLE_END = 480
HOLD_START = 529
FRAMES = 25 * FPS
DOOR_OPEN = APPROACH_END - 1
DOOR_TRAVEL = 38

PHASES = (
    ("plan", 1, PLAN_END),
    ("structure", PLAN_END + 1, FLOORS_END),
    ("roof", FLOORS_END + 1, ROOF_END),
    ("garden", ROOF_END + 1, GARDEN_END),
    ("approach", GARDEN_END + 1, APPROACH_END),
    ("entrance", APPROACH_END + 1, ENTRY_END),
    ("placement", ENTRY_END + 1, SETTLE_END),
    ("living", SETTLE_END + 1, FRAMES),
)


def floor_end(index, count):
    return PLAN_END + round((index + 1) * (FLOORS_END - PLAN_END) / count)


def walls_end(index, count):
    """Last frame the walls of storey ``index`` rise; its windows are fitted after."""
    start, end = floor_end(index - 1, count) + 1, floor_end(index, count)
    return end - min(12, (end - start) // 3)


def _swept(rect, dx=0, dy=0):
    x, y, w, h = rect
    return x + min(dx, 0), y + min(dy, 0), x + w + max(dx, 0), y + h + max(dy, 0)


def _overlaps(a, b, gap):
    return a[0] < b[2] + gap and a[2] > b[0] - gap and a[1] < b[3] + gap and a[3] > b[1] - gap


def placements(plan):
    """Return start, end, and initial offset in plan metres for each movable group.

    Reserve complete sweeps, including those of previously scheduled groups. Immovable
    items, a wall or the camera path can veto a move. The actual item never changes size.
    """
    ground = plan["floors"][0]
    items = ground["items"]
    path = plan["tour"]["path"]
    obstacles = [
        (min(x, u) - w / 2, min(y, v) - w / 2, max(x, u) + w / 2, max(y, v) + w / 2)
        for x, y, u, v, w in ground["walls"]
    ]
    for (x, y, _), (u, v, _) in zip(path, path[1:]):
        obstacles.append((min(x, u) - 0.1, min(y, v) - 0.1, max(x, u) + 0.1, max(y, v) + 0.1))
    reserved = {i: _swept(o["rect"]) for i, o in enumerate(items) if o["kind"] != "rug"}
    candidates = []
    delays = {"sofa": 0, "chair": 10, "coffee": 17, "plant": 24}
    for i, obj in enumerate(items):
        kind = obj["kind"]
        if kind not in delays:
            continue
        x, y, w, d = obj["rect"]
        cx, cy = x + w / 2, y + d / 2
        if not any(
            room["kind"] == "living" and a <= cx <= a + rw and b <= cy <= b + rd
            for room in ground["rooms"]
            for a, b, rw, rd in [room["rect"]]
        ):
            continue
        candidates.append((delays[kind], -math.dist((cx, cy), path[-1][:2]), i))
    scheduled = {}
    counts = {}
    for delay, _, index in sorted(candidates):
        item = items[index]
        n = counts.get(delay, 0)
        counts[delay] = n + 1
        start = ENTRY_END + 1 + delay + min(6, n * 5)
        end = min(SETTLE_END, start + (21 if delay == 0 else 17))
        facing = item.get("rotation", 0) // 90
        directions = [(0, -1), (1, 0), (0, 1), (-1, 0)]
        for distance in (0.12, 0.085, 0.06):
            for shift in (0, 2, 1, 3):
                u, v = directions[int(facing + shift) % 4]
                dx, dy = u * distance, v * distance
                box = _swept(item["rect"], dx, dy)
                if any(_overlaps(box, other, 0.025) for other in obstacles):
                    continue
                if any(_overlaps(box, other, 0.012) for j, other in reserved.items() if j != index):
                    continue
                reserved[index] = box
                scheduled[index] = (start, end, dx, dy)
                break
            if index in scheduled:
                break
    return scheduled


def events(plan):
    """Frame-accurate editorial cues. No audio, source paths or plan coordinates."""
    rows = []

    def cue(name, first, last, subject):
        rows.append(dict(name=name, start=first, end=last, object=subject))

    for name, first, last in PHASES:
        cue(name, first, last, "shot")
    levels = plan["floors"]
    for i in range(len(levels)):
        cue("level", floor_end(i - 1, len(levels)) + 1, floor_end(i, len(levels)), f"floor:{i}")
    ground = levels[0]
    index = plan["tour"]["entry"]
    entry = ground["openings"][index]
    if entry["kind"] == "door" and entry["width"] >= 0.32 and entry.get("height", 2.18) >= 1.72:
        cue("open", DOOR_OPEN - DOOR_TRAVEL, DOOR_OPEN, f"opening:{index}")
    for i, (first, last, _, _) in placements(plan).items():
        cue(ground["items"][i]["kind"], first, last, f"item:{i}")
    cue("hold", HOLD_START, FRAMES, "camera")
    return sorted(rows, key=lambda row: row["start"])
