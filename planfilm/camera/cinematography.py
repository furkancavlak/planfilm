"""Automatic interior composition from plan geometry.

Pure standard library, so the application and Blender's embedded Python share
one implementation. Plan metres: x to the right, y down the drawing. A yaw of 0
looks towards -y and +90 towards +x, as in the walk.

The composer casts eye-level sight lines against walls, openings and furniture.
It never moves a walk camera: walks keep their validated path. Stills stand
with clearance from walls and furnishings, or look over the back of a low
seat where nothing comes within the lens's headroom. Explicitly authored
cameras are left to the caller to honour.
"""

import math
from typing import NamedTuple

SENSOR = 36.0  # Blender's default sensor width, fitted horizontally in wide frames.
REACH = 14.0
STEP = 2.0  # Degrees between sampled sight lines.
WALK_LENSES = (20, 22, 24)
STILL_LENSES = (19, 21, 24)
MAX_PAN = 2.2  # Average degrees per frame while turning into the final view.
SUBJECT_HEIGHT = 1.0

# Approximate built heights from blend_furniture.build.
HEIGHT = {
    "sofa": 0.85,
    "chair": 0.85,
    "bed": 1.0,
    "single": 1.0,
    "table": 0.76,
    "coffee": 0.42,
    "desk": 0.76,
    "counter": 0.95,
    "island": 0.95,
    "sink": 0.95,
    "cabinet": 2.1,
    "tv": 1.15,
    "plant": 1.4,
    "tub": 0.55,
    "shower": 2.0,
    "toilet": 0.8,
    "stairs": 2.5,
    "car": 1.4,
    "rug": 0.02,
}
# How strongly an item anchors a photograph of the room.
SUBJECT = {
    "sofa": 3.0,
    "bed": 3.0,
    "single": 2.4,
    "table": 2.6,
    "island": 2.4,
    "desk": 1.6,
    "chair": 1.4,
    "coffee": 1.2,
    "tub": 1.2,
    "counter": 1.0,
    "plant": 0.8,
    "stairs": 0.8,
    "rug": 0.7,
    "sink": 0.6,
    "cabinet": 0.5,
    "shower": 0.4,
    # A dark screen reads as a hole in the picture, not as the subject.
    "tv": 0.3,
    "toilet": 0.1,
}
# Pieces whose front matters: a seat facing the lens invites the viewer in.
SEATS = {"sofa", "chair", "single", "bed"}
# The piece a room photograph is built around, strongest first.
LEADS = {"sofa": 6, "bed": 5, "single": 4, "table": 3, "island": 3, "desk": 2, "chair": 1}
# Item rotation to the plan direction its front faces (x right, y down).
FRONTS = {0: (0.0, 1.0), 90: (-1.0, 0.0), 180: (0.0, -1.0), 270: (1.0, 0.0)}


def _front(item):
    turn = item.get("rotation", 0)
    if type(turn) not in (int, float) or not math.isfinite(turn):
        return None
    return FRONTS.get(round(turn) % 360) if abs(turn - round(turn)) < 1e-6 else None


class Hit(NamedTuple):
    distance: float  # To the first solid or glazed surface.
    surface: str  # "wall", "window" or "open".
    item: float  # Distance to the first furnishing in front of it, or inf.
    tall: bool


class Shot(NamedTuple):
    yaw: float
    pitch: float
    lens: float
    focus: float
    score: float


class Still(NamedTuple):
    eye: tuple
    target: tuple
    lens: float
    focus: float
    score: float


class _Item(NamedTuple):
    distance: float
    bearing: float
    visible: bool
    weight: float
    closest: float
    closest_bearing: float
    height: float
    kind: str = ""
    lo: float = 0.0  # Angular extent of the footprint around ``bearing``.
    hi: float = 0.0
    facing: float = 0.0  # 1 when its front faces the eye, -1 when its back does.
    lead: bool = False


def _bearing(dx, dy):
    return math.degrees(math.atan2(dx, -dy))


def _extent(x, y, box, bearing):
    """Bearings of a footprint's corners relative to ``bearing``, as (lo, hi)."""
    x0, y0, x1, y1 = box
    rel = [
        math.remainder(_bearing(cx - x, cy - y) - bearing, 360)
        for cx, cy in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))
    ]
    lo, hi = min(rel), max(rel)
    if hi - lo >= 179:  # The eye stands at or inside the footprint.
        return -180.0, 180.0
    return lo, hi


def _overlap(a, b, lo, hi):
    return max(0.0, min(b, hi) - max(a, lo))


def _reach(r):
    """Subjects read best between 2 and 5.5 m from an interior lens."""
    if r < 2.0:
        return 0.4 + 0.6 * (r - 1.0)
    if r <= 5.5:
        return 1.0
    return 1.0 - (r - 5.5) / 7


def _enter(x, y, dx, dy, box):
    """Distance along a ray to an axis-aligned footprint, 0 when inside it."""
    x0, y0, x1, y1 = box
    lo, hi = 0.0, math.inf
    for p, d, a, b in ((x, dx, x0, x1), (y, dy, y0, y1)):
        if abs(d) < 1e-12:
            if not a <= p <= b:
                return None
            continue
        t0, t1 = sorted(((a - p) / d, (b - p) / d))
        lo, hi = max(lo, t0), min(hi, t1)
        if lo > hi:
            return None
    return lo


class _Scene:
    """Walls, openings and furnishings sliced at one eye height."""

    def __init__(self, level, z):
        self.z = z
        self.walls = []
        rails = set(level.get("parapets", []))
        openings = {}
        for op in level.get("openings", []):
            openings.setdefault(op["wall"], []).append(op)
        for i, (x1, y1, x2, y2, t) in enumerate(level["walls"]):
            length = math.hypot(x2 - x1, y2 - y1)
            if length < 1e-6 or z >= (0.94 if i in rails else level["height"]):
                continue
            gaps = []
            for op in openings.get(i, []):
                window = op["kind"] == "window"
                sill = op.get("sill", 0.86 if window else 0)
                head = sill + op.get("height", 1.38 if window else 2.18)
                if sill < z < head:
                    half = op["width"] / 2
                    gaps.append(
                        (op["offset"] - half, op["offset"] + half, "window" if window else "open")
                    )
            self.walls.append((x1, y1, (x2 - x1) / length, (y2 - y1) / length, length, t / 2, gaps))
        for x1, y1, x2, y2 in level.get("leaves", []):
            length = math.hypot(x2 - x1, y2 - y1)
            self.walls.append((x1, y1, (x2 - x1) / length, (y2 - y1) / length, length, 0.02, []))
        self.items = []
        # Pieces laid by a whole furniture set know their height and which side is the front.
        self.measured = any("model" in item for item in level.get("items", []))
        self.units, self.covers = [], []
        # A stove stands as high as its pipe.
        pipes = {s["host"] for s in level.get("dressing", []) if s["type"] == "rod" and s["r"] > 0.03}
        for index, item in enumerate(level.get("items", [])):
            x, y, w, d = item["rect"]
            kind = item["kind"]
            self.items.append(
                (
                    kind,
                    (x, y, x + w, y + d),
                    level["height"] if index in pipes else item.get("tall", HEIGHT.get(kind, 0.8)),
                    SUBJECT.get(kind, 0.4),
                    _front(item),
                )
            )

    def cast(self, x, y, angle):
        return _cast(self.walls, self.items, x, y, angle)


def _cast(walls, items, x, y, angle):
    """First wall or glazing along a sight line, and the first furnishing before it."""
    dx, dy = math.sin(math.radians(angle)), -math.cos(math.radians(angle))
    hits = []
    for x1, y1, ux, uy, length, half, gaps in walls:
        denom = dx * uy - dy * ux
        if abs(denom) < 1e-9:
            continue
        wx, wy = x1 - x, y1 - y
        s = (wx * uy - wy * ux) / denom
        r = (wx * dy - wy * dx) / denom
        if s <= 0 or not -half <= r <= length + half:
            continue
        surface = next((kind for lo, hi, kind in gaps if lo <= r <= hi), "wall")
        hits.append((max(0.0, s - half / abs(denom)), surface))
    distance, surface = REACH, "open"
    for face, kind in sorted(hits):
        if kind != "open" and face < REACH:
            distance, surface = face, kind
            break
    item, tall = math.inf, False
    for _kind, box, height, _weight, _front_ in items:
        if height < 0.25:
            continue
        s = _enter(x, y, dx, dy, box)
        if s is not None and s < item and s < distance:
            item, tall = s, height >= 0.6
    return Hit(distance, surface, item, tall)


class _Sight:
    """A scene seen from one fixed eye.

    Sight lines only test the furnishings whose angular extent contains them,
    which yields exactly the hits of ``_Scene.cast`` at a fraction of the cost
    in richly furnished plans. ``skip`` leaves out the seat a perched lens
    looks over: it lies below the frame, not in front of it.
    """

    def __init__(self, scene, x, y, skip=None):
        self.measured, self.units, self.covers = scene.measured, scene.units, scene.covers
        self.z, self.walls = scene.z, scene.walls
        self.items = [item for index, item in enumerate(scene.items) if index != skip]
        self.eye = (x, y)
        self.spans = []
        for item in self.items:
            box, height = item[1], item[2]
            if height < 0.25:
                continue
            x0, y0, x1, y1 = box
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            if (x0 <= x <= x1 and y0 <= y <= y1) or math.hypot(cx - x, cy - y) < 1e-6:
                self.spans.append((item, None, None))
                continue
            centre = _bearing(cx - x, cy - y)
            lo, hi = _extent(x, y, box, centre)
            if hi - lo >= 179:
                self.spans.append((item, None, None))
            else:
                self.spans.append((item, centre + lo, hi - lo))

    def cast(self, x, y, angle):
        if (x, y) != self.eye:
            return _cast(self.walls, self.items, x, y, angle)
        near = [
            item
            for item, start, width in self.spans
            if start is None or (angle - start + 1e-6) % 360 <= width + 2e-6
        ]
        return _cast(self.walls, near, x, y, angle)


class _View:
    """Sight lines from one eye, sampled at fixed steps around a base yaw."""

    def __init__(self, scene, x, y, base, room=None, lead=None):
        """``room`` is an (x, y, w, d) rect whose own furnishings count fully;
        ``lead`` indexes the level item the photograph is built around."""
        self.scene, self.x, self.y, self.base = scene, x, y, base
        self.hits = {}
        self.items = []
        for index, (kind, box, height, weight, facing) in enumerate(scene.items):
            x0, y0, x1, y1 = box
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            r = math.hypot(cx - x, cy - y)
            px, py = min(max(x, x0), x1), min(max(y, y0), y1)
            closest = math.hypot(px - x, py - y)
            if r < 1e-6:
                continue
            bearing = _bearing(cx - x, cy - y)
            sight = scene.cast(x, y, bearing)
            front = _enter(x, y, (cx - x) / r, (cy - y) / r, box)
            visible = front is not None and front < sight.distance
            near = _bearing(px - x, py - y) if closest > 1e-6 else bearing
            # Cosine between the item's front and the direction to the eye.
            toward = ((x - cx) * facing[0] + (y - cy) * facing[1]) / r if facing else 0.0
            if kind in SEATS:
                weight *= 1 + 0.3 * toward
            if room is not None:
                u, v, w, d = room
                if not (u <= cx <= u + w and v <= cy <= v + d):
                    weight *= 0.5
            lo, hi = _extent(x, y, box, bearing)
            self.items.append(
                _Item(
                    r,
                    bearing,
                    visible,
                    weight,
                    closest,
                    near,
                    height,
                    kind,
                    lo,
                    hi,
                    toward,
                    index == lead,
                )
            )

    def hit(self, k):
        if k not in self.hits:
            self.hits[k] = self.scene.cast(self.x, self.y, self.base + k * STEP)
        return self.hits[k]

    def evaluate(self, k, lens):
        """Score the frame at yaw base + k * STEP. Higher is better."""
        half = math.degrees(math.atan(SENSOR / 2 / lens))
        n = int(half // STEP)
        hits = [self.hit(k + j) for j in range(-n, n + 1)]
        blank = depth = glass = 0.0
        for hit in hits:
            d = hit.distance
            if hit.surface == "wall":
                # A plain wall within ~2 m fills the column from floor to ceiling.
                share = min(1.0, max(0.0, (3.4 - d) / 2.2))
                if hit.item < d:
                    share *= 0.35 if hit.tall else 0.7
                far = d
            else:
                share = 0.5 if d < 0.8 else 0.0
                far = d + 2.5
                if hit.surface == "window" and 1.0 <= d <= 10:
                    glass += 1
            blank += share
            depth += min(1.0, math.log1p(far) / math.log1p(8.0))
        count = len(hits)
        blank, depth = blank / count, depth / count
        glass = min(1.0, glass / count / 0.3)
        yaw = self.base + k * STEP
        # Slope of the lowest sight line: half the 16:10 frame height below a level gaze tilted 6°.
        below = math.tan(math.atan(SENSOR * 10 / 32 / lens) + math.radians(6))
        total = moment = reach = clip = screen = lead = 0.0
        for item in self.items:
            rel = math.remainder(item.bearing - yaw, 360)
            if item.visible and abs(rel) <= 0.9 * half and 1.0 <= item.distance <= 9:
                value = item.weight * _reach(item.distance)
                total += value
                moment += value * rel / half
                reach += value * item.distance
            if item.height >= 0.3 and item.closest < 0.75:
                # Low pieces this close stay under the frame; taller ones smear across it.
                in_frame = item.height >= self.scene.z or item.closest * below > (
                    self.scene.z - item.height
                )
                if in_frame and abs(math.remainder(item.closest_bearing - yaw, 360)) < half + 8:
                    clip += 0.8
            if not item.visible:
                continue
            a, b = rel + item.lo, rel + item.hi
            if item.kind == "tv" and item.distance <= 7:
                # Share of the frame width taken by the screen.
                seen = _overlap(a, b, -half, half) / (2 * half)
                if seen > 0:
                    if item.facing < -0.2:
                        screen += 0.6 + 2.5 * seen  # Cabling and the back panel.
                    screen += 2.0 * max(0.0, seen - 0.2)  # A black slab dominating.
            if item.lead:
                inner = 0.94 * half
                inside = _overlap(a, b, -inner, inner) / (b - a) if b - a > 1e-6 else 0.0
                near = max(0.0, _reach(item.distance))
                if inside >= 0.97:
                    # Whole, and best with daylight from a window beside it.
                    lead = 0.9 * near + 0.4 * glass
                elif inside > 0:
                    lead = 0.9 * near * inside - 0.8 * (1 - inside)
        centre = hits[n]
        crowd = 0.0
        if centre.surface == "wall" and centre.distance < 2.0:
            if not (centre.item < centre.distance and centre.tall):
                crowd = (2.0 - centre.distance) * 0.6
        balance = 0.35 * max(0.0, abs(moment / total) - 0.25) if total else 0.0
        if total:
            focus = reach / total
        else:
            middle = hits[max(0, n - 1) : n + 2]
            focus = 0.7 * sum(h.distance for h in middle) / len(middle)
        score = (
            2.0 * (1 - blank)
            + depth
            + 0.8 * glass
            + 1.6 * min(1.0, total / 6)
            - min(clip, 1.6)
            - crowd
            - balance
            - min(screen, 2.4)
            + lead
        )
        metrics = dict(
            blank=blank,
            depth=depth,
            glazing=glass,
            subjects=min(1.0, total / 6),
            clipping=min(clip, 1.6),
            screen=min(screen, 2.4),
            lead=lead,
            score=score,
        )
        return score, max(1.2, min(12.0, focus)), metrics


def _pitch(z, focus):
    distance = max(2.2, min(6.0, focus))
    return max(-9.0, min(-2.5, -math.degrees(math.atan2(z - SUBJECT_HEIGHT, distance))))


def settle(frames):
    """Frames held on the composed view at the end of the final turn."""
    return max(1, min(10, frames // 4))


_MEMO = {}


def _fingerprint(level):
    return (
        level["height"],
        tuple(tuple(w) for w in level["walls"]),
        tuple(level.get("parapets", [])),
        tuple(tuple(sorted(o.items())) for o in level.get("openings", [])),
        tuple((i["kind"], tuple(i["rect"]), _front(i)) for i in level.get("items", [])),
    )


def final_shot(level, eye, previous_yaw, hint_yaw, frames):
    """Compose the last view of a walk from a fixed eye.

    ``eye`` is in plan metres with z above this level's floor. The turn from
    ``previous_yaw`` stays within an unhurried pan over the stop's own frames,
    or the originally planned turn if that was larger.
    """
    try:
        key = (_fingerprint(level), tuple(eye), previous_yaw, hint_yaw, frames)
        hash(key)
    except TypeError:
        return _final_shot(level, eye, previous_yaw, hint_yaw, frames)
    if key not in _MEMO:
        if len(_MEMO) > 256:
            _MEMO.clear()
        _MEMO[key] = _final_shot(level, eye, previous_yaw, hint_yaw, frames)
    return _MEMO[key]


def _final_shot(level, eye, previous_yaw, hint_yaw, frames):
    x, y, z = eye
    if not 0.3 <= z <= level["height"] - 0.3:
        return None
    view = _View(_Scene(level, z), x, y, previous_yaw)
    planned = abs(math.remainder(hint_yaw - previous_yaw, 360))
    budget = min(180.0, max(planned, MAX_PAN * (frames - settle(frames))))
    best, key = None, None
    for k in range(-int(budget // STEP), int(budget // STEP) + 1):
        for lens in WALK_LENSES:
            score, focus, _ = view.evaluate(k, lens)
            score -= 0.2 * abs(k * STEP) / 90 + 0.03 * abs(lens - 22)
            # Round so mirrored or turned copies of a plan choose the same frame.
            rank = (round(score, 3), -abs(k), -abs(lens - 22), k)
            if key is None or rank > key:
                best, key = (k, lens, focus, score), rank
    k, lens, focus, score = best
    return Shot(previous_yaw + k * STEP, _pitch(z, focus), lens, focus, score)


def assess(level, eye, yaw, lens=22, room=None):
    """Geometric frame metrics for critics: blank wall share, depth, glazing,
    subjects, screen (a television dominating or seen from behind) and, with a
    ``room``, how well its lead piece is held in frame."""
    x, y, z = eye
    rect = room["rect"] if room else None
    view = _View(_Scene(level, z), x, y, yaw, rect, lead_item(level, room) if room else None)
    return view.evaluate(0, lens)[2]


def lead_item(level, room):
    """Index of the piece a photograph of ``room`` is built around, or None."""
    x, y, w, d = room["rect"]
    best, key = None, None
    for index, item in enumerate(level.get("items", [])):
        kind = item["kind"]
        if kind not in LEADS:
            continue
        a, b, iw, id_ = item["rect"]
        if not (x <= a + iw / 2 <= x + w and y <= b + id_ / 2 <= y + d):
            continue
        rank = (LEADS[kind], round(iw * id_, 6), -index)
        if key is None or rank > key:
            best, key = index, rank
    return best


def bearing(eye, target):
    """Plan yaw from an eye to a target, 0 towards -y and +90 towards +x."""
    return _bearing(target[0] - eye[0], target[1] - eye[1])


OUTDOOR = {"terrace", "balcony"}


def _room_at(level, x, y):
    for index, room in enumerate(level.get("rooms", [])):
        u, v, w, d = room["rect"]
        if room["kind"] not in OUTDOOR and u <= x <= u + w and v <= y <= v + d:
            return index
    return None


def windows(level, doors=False):
    """Glazing that daylights an indoor room, from the plan's own openings.

    Each entry gives the plan centre on the wall axis, the unit normal pointing
    into the room, width, sill, head, wall thickness and room index. Windows
    whose indoor side is ambiguous (indoor or outdoor on both faces) are left
    out rather than guessed. ``doors`` adds the outside doors built with glass, after the windows.
    """
    found = []
    walls = level.get("walls", [])
    openings = level.get("openings", [])
    glazed = [op for op in openings if op.get("kind") == "window"]
    if doors:
        glazed += [openings[k] for k in level.get("glass", ())]
    for op in glazed:
        door = op.get("kind") == "door"
        if not 0 <= op.get("wall", -1) < len(walls):
            continue
        x1, y1, x2, y2, t = walls[op["wall"]]
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 1e-6:
            continue
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        cx, cy = x1 + ux * op["offset"], y1 + uy * op["offset"]
        sides = []
        for s in (1, -1):
            nx, ny = -uy * s, ux * s
            probe = t / 2 + 0.3
            room = _room_at(level, cx + nx * probe, cy + ny * probe)
            if room is not None:
                sides.append((nx, ny, room))
        if len(sides) != 1:
            continue
        nx, ny, room = sides[0]
        sill = op.get("sill", 0 if door else 0.86)
        head = min(level["height"] - 0.05, sill + op.get("height", 2.18 if door else 1.38))
        if head - sill < 0.2 or op["width"] < 0.2:
            continue
        found.append(
            dict(
                centre=(cx, cy),
                inward=(nx, ny),
                width=op["width"],
                sill=sill,
                head=head,
                thickness=t,
                room=room,
            )
        )
    return found


SUN_ELEVATION = 18.0  # Degrees. Low enough to reach deep across the floor.
SUN_RAKE = 35.0  # Degrees off the glazing normal, so patches fall diagonally.


def sun_ray(level, room=None):
    """Direction of travel of sunlight, in Blender space (x, -y, z), that
    enters through the plan's real glazing, favouring ``room``; or None.

    The sun stays outside the building: it only reaches the interior where
    the plan has windows, so no light is placed behind solid walls.
    """
    rooms = level.get("rooms", [])
    target = rooms.index(room) if room is not None and room in rooms else None
    sx = sy = total = 0.0
    strongest, peak = None, 0.0
    for w in windows(level):
        weight = w["width"] * (w["head"] - w["sill"]) * (3.0 if w["room"] == target else 1.0)
        nx, ny = w["inward"]
        sx, sy, total = sx + nx * weight, sy + ny * weight, total + weight
        if weight > peak + 1e-9:
            strongest, peak = (nx, ny), weight
    if strongest is None:
        return None
    if math.hypot(sx, sy) < 0.25 * total:
        sx, sy = strongest  # Opposed glazing: follow the largest window.
    size = math.hypot(sx, sy)
    dx, dy = sx / size, sy / size
    turn = math.radians(SUN_RAKE)
    dx, dy = dx * math.cos(turn) - dy * math.sin(turn), dx * math.sin(turn) + dy * math.cos(turn)
    flat, drop = math.cos(math.radians(SUN_ELEVATION)), math.sin(math.radians(SUN_ELEVATION))
    return (dx * flat, -dy * flat, -drop)


# Still photographs only. Walks never use any of the following.
TURN = round(360 / STEP)  # Sampled sight lines in a full turn.
MARGIN = 0.3  # Standing grid inset from the room rectangle.
EDGE = 0.25  # Every still eye stays this far inside the room rectangle.
EYES = 56  # Most standing positions sampled in one room.
PERCHES = 12  # Most positions sampled behind low seats.
REFINE = 6  # Positions searched at full resolution after the coarse pass.
SMALLEST = 1.1  # Metres; narrower rooms are left to the caller.
# Clearance (wall face, low furniture, tall furniture) in metres.
STAND = (0.35, 0.45, 0.45)
PERCHED = (0.25, 0.35, 0.45)
RELAXED = (0.25, 0.3, 0.35)
HEADROOM = 0.45  # A piece this far below the lens cannot touch it.
PERCH = {"sofa", "chair"}  # Low seats a still lens may look over from behind.
PERCH_ARC = 70.0  # Degrees either side of the seat's front a perched lens may turn.
PERCH_COST = 0.1
RELAXED_COST = 0.2
SCREEN = 2.2  # A wardrobe this close stands before the room like a screen.
# Functional groups: a second group in depth makes a room read as lived in.
GROUP = {
    "sofa": "lounge",
    "coffee": "lounge",
    "tv": "lounge",
    "table": "dining",
    "island": "kitchen",
    "counter": "kitchen",
    "bed": "sleep",
    "single": "sleep",
    "desk": "work",
}
ANCHORS = {"sofa", "table", "island", "bed", "single", "desk"}
LOUNGE = {"sofa", "chair", "coffee"}


class _Eye(NamedTuple):
    x: float
    y: float
    perch: object = None  # Index of the seat the lens looks over, or None when standing.
    front: object = None  # Yaw that seat faces; a perched lens stays near it.
    cost: float = 0.0
    clearance: tuple = STAND


class _StillView(_View):
    """A still eye: one full turn of cached sight lines and only the pieces that
    can change a frame's score (seen, or close enough to clip). Dropping the
    rest leaves every score exactly as ``_View`` computes it."""

    def __init__(self, sight, x, y, room, lead):
        super().__init__(sight, x, y, 0.0, room, lead)
        self.items = [item for item in self.items if item.visible or item.closest < 0.75]
        self.units = None

    def hit(self, k):
        return super().hit(k % TURN)


def off(x, y, x1, y1, x2, y2):
    """Distance from a point to a straight piece."""
    dx, dy = x2 - x1, y2 - y1
    u = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy or 1)))
    return math.hypot(x - x1 - u * dx, y - y1 - u * dy)


def _free(level, x, y, rect, z, clearance, skip=None):
    """Whether a lens at (x, y, z) keeps ``clearance`` from walls and furniture."""
    wall, low, tall = clearance
    rx, ry, w, d = rect
    if not (rx + EDGE <= x <= rx + w - EDGE and ry + EDGE <= y <= ry + d - EDGE):
        return False
    for x1, y1, x2, y2, t in level["walls"]:
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 1e-6:
            continue
        u = max(0.0, min(length, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / length))
        px, py = x1 + (x2 - x1) * u / length, y1 + (y2 - y1) * u / length
        if math.hypot(x - px, y - py) < t / 2 + wall:
            return False
    for x1, y1, x2, y2 in level.get("leaves", []):
        if off(x, y, x1, y1, x2, y2) < 0.35:
            return False
    for index, item in enumerate(level.get("items", [])):
        if index == skip or item["kind"] == "rug":
            continue
        a, b, iw, id_ = item["rect"]
        gap = math.hypot(max(a - x, 0.0, x - a - iw), max(b - y, 0.0, y - b - id_))
        need = low if HEIGHT.get(item["kind"], 0.8) <= z - HEADROOM else tall
        if gap < need:
            return False
    return True


def _grid(rect):
    """At most EYES evenly spaced points centred in the room, and their spacing."""
    x, y, w, d = rect
    sw, sd = max(0.0, w - 2 * MARGIN), max(0.0, d - 2 * MARGIN)
    spacing = max(0.35, math.sqrt(sw * sd / EYES))
    while True:
        columns, rows = int(sw / spacing + 1e-9) + 1, int(sd / spacing + 1e-9) + 1
        if columns * rows <= EYES:
            break
        spacing *= 1.08
    ox = x + MARGIN + (sw - (columns - 1) * spacing) / 2
    oy = y + MARGIN + (sd - (rows - 1) * spacing) / 2
    points = [(ox + i * spacing, oy + j * spacing) for j in range(rows) for i in range(columns)]
    return points, spacing


def _perches(level, rect, z, lead):
    """Eyes over the back of low seats with a known front, looking across them.

    The seat lies below the frame like a photographer's foreground; the room's
    lead piece is never used, so it stays in the picture.
    """
    found = []
    for index, item in enumerate(level.get("items", [])):
        kind = item["kind"]
        if kind not in PERCH or index == lead or HEIGHT[kind] > z - HEADROOM:
            continue
        front = _front(item)
        if front is None:
            continue
        a, b, w, d = item["rect"]
        fx, fy = front
        depth, span = (d, w) if fx == 0 else (w, d)
        back = depth / 2 - min(0.12, depth / 4)
        bx, by = a + w / 2 - fx * back, b + d / 2 - fy * back
        yaw = _bearing(fx, fy)
        for offset in (0.0,) if span < 1.4 else (0.0, -span / 4, span / 4):
            ex, ey = bx - fy * offset, by + fx * offset
            if _free(level, ex, ey, rect, z, PERCHED, index):
                found.append(_Eye(ex, ey, index, yaw, PERCH_COST, PERCHED))
                if len(found) >= PERCHES:
                    return found
    return found


def _eyes(level, rect, z, lead):
    points, spacing = _grid(rect)
    eyes = [_Eye(x, y) for x, y in points if _free(level, x, y, rect, z, STAND)]
    eyes += _perches(level, rect, z, lead)
    if not eyes:
        # A tightly furnished room: stand a little closer rather than give up.
        eyes = [
            _Eye(x, y, cost=RELAXED_COST, clearance=RELAXED)
            for x, y in points
            if _free(level, x, y, rect, z, RELAXED)
        ]
    return eyes, spacing


def _still_view(scene, eye, rect, lead):
    if lead is not None and eye.perch is not None and eye.perch < lead:
        lead -= 1  # The perched seat is left out of the sight lines.
    return _StillView(_Sight(scene, eye.x, eye.y, eye.perch), eye.x, eye.y, rect, lead)


def _turns(eye, step):
    turns = range(0, TURN, step)
    if eye.front is None:
        return list(turns)
    return [k for k in turns if abs(math.remainder(k * STEP - eye.front, 360)) <= PERCH_ARC]


def screened(view, k, lens):
    """Share of the frame width that wardrobe-high furniture close to the lens takes."""
    half = math.degrees(math.atan(SENSOR / 2 / lens))
    yaw = view.base + k * STEP
    share = 0.0
    for item in view.items:
        if item.visible and item.height > view.scene.z + 0.2 and item.closest < SCREEN:
            rel = math.remainder(item.bearing - yaw, 360)
            share += _overlap(rel + item.lo, rel + item.hi, -half, half) / (2 * half)
    return share


def blocked(level, eye, yaw, lens):
    """``screened`` of one camera position."""
    return screened(_View(_Scene(level, eye[2]), eye[0], eye[1], yaw), 0, lens)


def _cooking(scene, level, room):
    """Note where one cooks: a photograph of a kitchen shows its range and its sink."""
    if not scene.measured or room["kind"] != "kitchen":
        return
    x0, y0, w, d = room["rect"]
    for item in level["items"]:
        a, b, iw, id_ = item["rect"]
        if not (x0 <= a + iw / 2 <= x0 + w and y0 <= b + id_ / 2 <= y0 + d):
            continue
        box = (a, b, a + iw, b + id_)
        if item.get("unit") in ("range", "sink_unit"):
            scene.units.append((box, _front(item), 1.0 if item["unit"] == "range" else 0.5))
        elif item["kind"] == "table" or item.get("mount") == "ceiling":
            scene.covers.append(box)


def cooks(level, eye, yaw, lens, room):
    """How much of a kitchen's range and sink one camera position shows, 0 to 1."""
    scene = _Scene(level, eye[2])
    _cooking(scene, level, room)
    view = _StillView(_Sight(scene, eye[0], eye[1]), eye[0], eye[1], room["rect"], None)
    view.base = yaw
    whole = sum(u[2] for u in scene.units)
    return _worktop(view, 0, math.degrees(math.atan(SENSOR / 2 / lens))) / whole if whole else 0.0


def _worktop(view, k, half):
    """How well the range and the sink of a kitchen are seen: 0 hidden or out of frame, 1 whole.

    A table counts as cover when it stands between, a lamp when it hangs there at eye height."""
    if view.units is None:
        view.units = []
        for box, front, weight in view.scene.units:
            x0, y0, x1, y1 = box
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            r = math.hypot(cx - view.x, cy - view.y)
            if r < 0.6:
                continue
            bearing = _bearing(cx - view.x, cy - view.y)
            lo, hi = _extent(view.x, view.y, box, bearing)
            toward = ((view.x - cx) * front[0] + (view.y - cy) * front[1]) / r if front else 1.0
            cover = 0.0
            for other in view.scene.covers:
                a, b = (other[0] + other[2]) / 2, (other[1] + other[3]) / 2
                near = math.hypot(a - view.x, b - view.y)
                if near < 1e-6 or near > r - 0.3:
                    continue
                rel = math.remainder(_bearing(a - view.x, b - view.y) - bearing, 360)
                p, q = _extent(view.x, view.y, other, bearing + rel)
                cover = max(cover, _overlap(rel + p, rel + q, lo, hi) / max(hi - lo, 1e-6))
            view.units.append((bearing, lo, hi, weight * max(0.0, min(1.0, 2.0 * toward - 0.4)) * (1 - min(1.0, cover))))
    yaw = view.base + k * STEP
    score = 0.0
    for bearing, lo, hi, worth in view.units:
        rel = math.remainder(bearing - yaw, 360)
        score += worth * _overlap(rel + lo, rel + hi, -half, half) / max(hi - lo, 1e-6)
    return score


def _composition(view, k, lens, group, has_lead, blank):
    """Still-only adjustments: a second furnished group in depth, legible
    seating, and no blank centre, dominant screen or looming foreground."""
    half = math.degrees(math.atan(SENSOR / 2 / lens))
    inner = 0.94 * half
    m = max(1, int(half // STEP) // 2)  # The central half of the frame.
    middle = [view.hit(k + j) for j in range(-m, m + 1)]
    plain = sum(h.surface == "wall" and not h.item < h.distance for h in middle) / len(middle)
    # A wall that starts right beside the lens is a blurred stripe over the full height.
    n = int(half // STEP)
    close = sum(h.surface == "wall" and h.distance < 1.3 and not h.item < h.distance
                for h in (view.hit(k + j) for j in range(-n, n + 1))) / (2 * n + 1)
    yaw = k * STEP
    tv = crowd = second = face = 0.0
    legible, held = 0, not has_lead
    for item in view.items:
        if not item.visible or item.height < 0.25:
            continue
        rel = math.remainder(item.bearing - yaw, 360)
        a, b = rel + item.lo, rel + item.hi
        seen = _overlap(a, b, -half, half) / (2 * half)
        if seen <= 0:
            continue
        inside = _overlap(a, b, -inner, inner) / (b - a) if b - a > 1e-6 else 0.0
        if item.lead and inside >= 0.8:
            held = True
        if item.lead and item.kind in SEATS and view.scene.measured:
            # The cushions of a sofa and the headboard of a bed, not their backs.
            face = 1.5 * min(0.5, item.facing)
        if item.kind == "tv" and item.distance <= 7:
            back = 0.15 if item.facing < -0.2 else 0.0
            tv = max(tv, seen + back + (0.1 if item.distance < 2.2 else 0.0))
        if item.closest < 1.2:
            crowd = max(crowd, seen)
        if item.kind in LOUNGE and inside >= 0.7 and 1.2 <= item.distance <= 7:
            legible += 1
        if (
            item.kind in ANCHORS
            and GROUP.get(item.kind) != group
            and 2.5 <= item.distance <= 10
            and inside >= 0.6
        ):
            depth = min(1.0, (10 - item.distance) / 2)
            second = max(second, min(1.0, SUBJECT[item.kind] / 2.6) * depth)
    return (
        0.7 * second * (1.0 if held else 0.5)
        + (2.0 * _worktop(view, k, inner) if view.scene.units else 0.0)
        + face
        + 0.12 * min(3, legible)
        - 1.5 * max(0.0, blank - 0.25)
        - 0.9 * max(0.0, plain - 0.35)
        - 2.0 * max(0.0, tv - 0.12)
        - (3.0 * max(0.0, close - 0.06) if view.scene.measured else 0.0)
        - 1.2 * max(0.0, crowd - 0.45)
        - 4.0 * max(0.0, screened(view, k, lens) - 0.15)
    )


def _frame(view, eye, k, lens, group, has_lead):
    score, focus, metrics = view.evaluate(k, lens)
    score += _composition(view, k, lens, group, has_lead, metrics["blank"])
    # A whole furnished room is shown wide.
    zoom = 0.09 * (lens - 19) if view.scene.measured else 0.03 * abs(lens - 21)
    return score - zoom - eye.cost, focus


def main_room(level):
    rooms = [r for r in level.get("rooms", []) if r["kind"] not in ("terrace", "stairs")]
    if not rooms:
        return None
    return max(rooms, key=lambda r: (r["kind"] == "living", r["rect"][2] * r["rect"][3]))


def still(level, room=None):
    """Choose an eye, target and lens for an interior photograph, or None.

    Standing positions are sampled evenly over the free floor, keeping
    clearance from walls and furniture. A still may also look over the back
    of a low sofa or chair, which then lies below the frame as a natural
    foreground; nothing reaches within the lens's headroom and walks never
    use such positions. Every viewing direction is scored from the same
    sight lines. The room's lead piece (sofa, bed, table) is held whole in
    frame where the geometry allows, a second furnished group (a dining
    table beyond the seating) is welcomed in depth, a television never leads,
    dominates or shows its back, and furnishings outside the room count for
    less. The search is coarse first, then fine around the best positions,
    so its cost stays bounded in large or richly furnished plans.
    """
    room = room or main_room(level)
    if room is None:
        return None
    rect = room["rect"]
    z = min(1.42, level["height"] - 0.45)
    if z < 0.9 or min(rect[2], rect[3]) < SMALLEST:
        return None
    lead = lead_item(level, room)
    eyes, spacing = _eyes(level, rect, z, lead)
    if not eyes:
        return None
    has_lead = lead is not None
    group = GROUP.get(level["items"][lead]["kind"]) if has_lead else None
    scene = _Scene(level, z)
    _cooking(scene, level, room)
    views = {}
    best, key = None, None

    def consider(order, turns, lenses):
        nonlocal best, key
        eye, view = eyes[order], views[order]
        for k in turns:
            for lens in lenses:
                score, focus = _frame(view, eye, k, lens, group, has_lead)
                rank = (round(score, 3), -abs(lens - 21), -order, -(k % TURN))
                if key is None or rank > key:
                    best, key = (order, k % TURN, lens, focus, score), rank

    coarse = []
    for order, eye in enumerate(eyes):
        views[order] = view = _still_view(scene, eye, rect, lead)
        top = max(_frame(view, eye, k, 21, group, has_lead)[0] for k in _turns(eye, 4))
        coarse.append((round(top, 3), -order))
    for order in sorted(range(len(eyes)), key=coarse.__getitem__, reverse=True)[:REFINE]:
        consider(order, _turns(eyes[order], 2), STILL_LENSES)
    order, k = best[0], best[1]
    eye = eyes[order]
    if eye.perch is None:
        # Nudge the winning standing eye by half the grid spacing.
        h = spacing / 2
        for dx, dy in ((h, 0.0), (-h, 0.0), (0.0, h), (0.0, -h)):
            ex, ey = eye.x + dx, eye.y + dy
            if _free(level, ex, ey, rect, z, eye.clearance):
                eyes.append(eye._replace(x=ex, y=ey))
                views[len(eyes) - 1] = _still_view(scene, eyes[-1], rect, lead)
                consider(len(eyes) - 1, range(k - 2, k + 3), STILL_LENSES)
    # Settle on the finer yaw step beside the winner.
    order, k, lens = best[0], best[1], best[2]
    allowed = set(_turns(eyes[order], 1))
    consider(order, [t % TURN for t in (k - 1, k + 1) if t % TURN in allowed], (lens,))
    order, k, lens, focus, score = best
    ex, ey, yaw = eyes[order].x, eyes[order].y, k * STEP
    pitch = math.radians(_pitch(z, focus))
    reach = max(2.2, min(6.0, focus))
    target = (
        ex + reach * math.sin(math.radians(yaw)),
        ey - reach * math.cos(math.radians(yaw)),
        z + reach * math.tan(pitch),
    )
    return Still((ex, ey, z), target, lens, focus, score)
