"""The edited film ("Kurgu filmi"): calm camera setups rendered one by one and cut together.

Instead of one continuous camera, the film is a list of setups of a few seconds each.
Every setup has one gentle move (push in, pull back, sideways slide, slight pan, small
rise or static), its own lens and exposure, and a title naming what it shows. Joins are
plain cuts.

The first setups play the construction: the coloured plan settles onto the plot, then
the house is built while the camera cuts between positions. The build has one clock
that runs on through the cuts (each build setup takes the next slice of build time, so
no stage restarts). The rest of the film looks at the finished house and its rooms.

Everything here is in plan metres of the *canonical* plan (``orient.canonical``: the
entrance on the front facade, +Y towards the street), z from the ground-floor datum. A
yaw of 0 looks towards -y and +90 towards +x, as in the walk. Pure standard library:
Blender imports this file by path.

An optional plan key ``edit`` gives the setup list explicitly (see ``SPEC`` and
docs/contract.txt); without it the list is derived from the plan.
"""

import json
import math
from typing import NamedTuple

from planfilm import film_style
from planfilm.building import showcase, staging
from planfilm.furniture import decor
from planfilm.landscape import around, plot, site_layout
from planfilm.shared import orient

from . import cinematography, opening_camera, tour

FPS = 24
KEY = "edit"
# Hard calm-motion limits per frame: (metres, degrees of view direction).
LIMITS = {False: (0.05, 0.4), True: (0.12, 0.6)}  # keyed by "outside"
MOVES = {
    "push": "Yaklaşma",
    "pull": "Geri çekilme",
    "slide": "Yana kayma",
    "pan": "Yavaş dönüş",
    "rise": "Yükselme",
    "static": "Sabit",
}
SUBJECTS = ("plan", "build", "exterior", "room", "detail")
# The scene time of the build: the coloured plan settles until PLAN_SETTLE, the house is
# complete (garden grown) at GARDEN_END. Finished setups each get their own window of
# static scene time far after the build, so exposure and light can be keyed per setup.
PLAN_SETTLE = 62
BUILD_END = showcase.GARDEN_END + 1  # exclusive
FINISHED = 1001
WINDOW = 300
# Build clock rate limits (scene frames per film frame).
RATE = (0.25, 1.6)
# Lowest and highest scene-time slice an explicit build run may span.
SECONDS = (2, 10)  # explicit setup length in seconds
DEFAULT_SECONDS = (3, 6)  # every generated setup stays within this
TOTAL = 240  # seconds, explicit lists
COUNT = (2, 30)
INTERIOR_EXPOSURE = {
    "living": 1.1,
    "dining": 1.08,
    "kitchen": 1.16,
    "bedroom": 1.06,
    "study": 1.35,
    "play": 1.05,
    "bath": 1.52,
    "hall": 1.2,
}
EXTERIOR_EXPOSURE = 0.255
EXTERIOR_SUN = 7.35
EYE_LEVEL = 1.42
ROOM_KINDS = ("living", "dining", "kitchen", "bedroom", "study", "play", "bath")


class Setup(NamedTuple):
    number: int
    title: str
    subject: str  # plan, build, exterior, entry (made by film_shots only), room, detail
    move: str
    frames: int
    eye0: tuple
    eye1: tuple
    target0: tuple
    target1: tuple
    lens: float
    exposure: float
    sun: float
    scene0: float  # scene time of the first frame
    scene1: float  # scene time one frame past the last (exclusive)
    outside: bool
    fstop: float = 6.3
    yaw: float | None = None  # heading kept while looking straight down
    floor: int | None = None
    room: int | None = None

    @property
    def name(self):
        return f"edit-{self.number}"


class Pose(NamedTuple):
    eye: tuple
    yaw: float
    pitch: float
    lens: float
    focus: float


def _lerp(a, b, u):
    return tuple(x + (y - x) * u for x, y in zip(a, b))


def ease(u):
    """Smootherstep: zero speed and acceleration at both ends."""
    u = max(0.0, min(1.0, u))
    return u * u * u * (u * (6 * u - 15) + 10)


def _angles(eye, target, fallback=0.0):
    dx, dy, dz = (b - a for a, b in zip(eye, target))
    flat = math.hypot(dx, dy)
    yaw = math.degrees(math.atan2(dx, -dy)) if flat > 1e-4 else fallback
    return yaw, math.degrees(math.atan2(dz, flat))


def pose(setup, i):
    """Camera of local frame ``i`` (0-based) of a setup."""
    u = ease(i / max(1, setup.frames - 1))
    eye = _lerp(setup.eye0, setup.eye1, u)
    target = _lerp(setup.target0, setup.target1, u)
    yaw, pitch = _angles(eye, target, setup.yaw if setup.yaw is not None else 0.0)
    return Pose(eye, yaw, pitch, setup.lens, max(0.3, math.dist(eye, target)))


def scene_time(setup, i):
    """Scene (build animation) time of local frame ``i``."""
    return setup.scene0 + (setup.scene1 - setup.scene0) * i / setup.frames


def _direction(p):
    yaw, pitch = math.radians(p.yaw), math.radians(p.pitch)
    return (
        math.sin(yaw) * math.cos(pitch),
        -math.cos(yaw) * math.cos(pitch),
        math.sin(pitch),
    )


def roughness(setup):
    """Peak eye speed (m/frame) and peak turn of the view direction (degrees/frame)."""
    speed = turn = 0.0
    last = pose(setup, 0)
    for i in range(1, setup.frames):
        now = pose(setup, i)
        speed = max(speed, math.dist(now.eye, last.eye))
        a, b = _direction(last), _direction(now)
        dot = max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b))))
        turn = max(turn, math.degrees(math.acos(dot)))
        last = now
    return speed, turn


# ---------------------------------------------------------------------------
# Geometry checks


def _level_of(plan, z):
    base = 0.0
    for index, level in enumerate(plan["floors"]):
        if z < base + level["height"] or index == len(plan["floors"]) - 1:
            return index, base
        base += level["height"]
    return len(plan["floors"]) - 1, base


def _room_rects(level, room):
    name = room["name"]
    return [r["rect"] for r in level["rooms"] if r["name"] == name and r["kind"] == room["kind"]]


def _inside_room(rects, x, y, inset=0.2):
    return any(u + inset <= x <= u + w - inset and v + inset <= y <= v + d - inset for u, v, w, d in rects)


def _interior_free(level, rects, eye, wall=0.3, tall=0.3):
    """The lens stands in its room, clear of walls and of pieces that reach its height."""
    x, y, z = eye
    if not 0.4 <= z <= level["height"] - 0.3:
        return False
    if not _inside_room(rects, x, y):
        return False
    for x1, y1, x2, y2, t in level["walls"]:
        length = math.hypot(x2 - x1, y2 - y1)
        if length < 1e-6:
            continue
        u = max(0.0, min(length, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / length))
        px, py = x1 + (x2 - x1) * u / length, y1 + (y2 - y1) * u / length
        if math.hypot(x - px, y - py) < t / 2 + wall:
            return False
    if any(cinematography.off(x, y, *leaf) < 0.25 for leaf in level.get("leaves", [])):
        return False
    for item in level.get("items", []):
        if item["kind"] == "rug":
            continue
        height = cinematography.HEIGHT.get(item["kind"], 0.8)
        if height <= z - cinematography.HEADROOM:
            continue  # the lens passes above it
        a, b, w, d = item["rect"]
        if math.hypot(max(a - x, 0.0, x - a - w), max(b - y, 0.0, y - b - d)) < tall:
            return False
    return True


def door_open(setup, i):
    """How far the front door is open in local frame ``i`` of an entry view, 0 to 1."""
    u = i / max(1, setup.frames - 1)
    return ease((u - 0.06) / 0.4)


def enters(plan, s):
    """Whether the lens of an entry view goes through the open front door, clear of the frame, the
    leaf, walls and furniture, into the room behind it."""
    level, (x, line, width, _) = plan["floors"][0], tour.validate_tour(plan)
    rects = _room_rects(level, level["rooms"][s.room])
    leaf = [x + width / 2 - 0.05, line, x + width / 2 - 0.05, line - width + 0.05]
    for i in range(s.frames):
        a, b, z = pose(s, i).eye
        if b < line + 0.9 and abs(a - x) > width / 2 - 0.3 and b > line - 0.4:
            return False
        if b > line + 0.35:
            continue
        # Before the lens is in the doorway the leaf stands at the wall.
        if door_open(s, i) < 0.97 or cinematography.off(a, b, *leaf) < 0.25:
            return False
        if b < line - 0.45 and not _interior_free(level, rects, (a, b, z), 0.3, 0.3):
            return False
    return True


def _crosses_wall(level, a, b, margin=0.12):
    """True when the straight eye path a-b cuts through a solid wall of the level."""
    for index, (x0, y0, x1, y1, thickness) in enumerate(level["walls"]):
        length = math.hypot(x1 - x0, y1 - y0)
        if length < 1e-6:
            continue
        u, v = (x1 - x0) / length, (y1 - y0) / length
        local = [((x - x0) * u + (y - y0) * v, (y - y0) * u - (x - x0) * v) for x, y, _ in (a, b)]
        depth = thickness / 2 + margin
        if tour._clip_interval(*local, (-depth, -depth), (length + depth, depth)) is not None:
            return True
    return False


WALL_AWAY = 3.5  # m a camera at eye height keeps from the outside of the plot's wall


class Site:
    """The finished house and its trees, for exterior and build setups."""

    def __init__(self, plan):
        self.plan = plan
        self.levels = plan["floors"]
        self.height = sum(level["height"] for level in self.levels)
        self.entry = tour.validate_tour(plan)
        self.house = opening_camera.House(plan, self.entry, self.height)
        self.site = site_layout.bounds(self.levels)
        self.ground = plot.ground(plan)
        self.film = film_style.enabled(plan)
        self.trees = plot.woods(plan if self.film else plot.level(plan))
        self.crest = plot.crest(plan) if self.film else plot.height(plan)
        self.sloping = self.film and bool(plot.heights(plan))
        self.rise = plot.rising(plan if self.film else plot.level(plan))
        self.hidden = around.hides(self.rise)

    def above_ground(self, eye):
        """On a slope no camera stands in the higher land beyond the wall."""
        return not self.sloping or eye[2] > plot.GROUND + self.rise(eye[0], eye[1]) + 0.9

    def trees_clear(self, eye):
        if self.film:
            return True  # film_shots leaves out the trees that stand in the way
        x, y, z = eye
        for tx, ty, h, w, *_ in self.trees:
            if h < z - 0.5:
                continue  # an understory shrub below the lens
            if math.hypot(x - tx, y - ty) < 0.32 * w + 0.9:
                return False
        return True

    def wall_clear(self, eye):
        """A low camera stands inside the wall of the plot; outside it would see only stone."""
        ring, high = plot.corners(self.plan), self.crest
        if not ring or not high or eye[2] > plot.GROUND + high + 0.3:
            return True
        return plot.room(ring, eye[0], eye[1]) > plot.THICK + 0.25

    def over_wall(self, eye):
        """From outside, the coping stays low in the picture: the camera is far or high enough."""
        ring, high = plot.corners(self.plan), self.crest
        if not ring or not high:
            return True
        return plot.room(ring, eye[0], eye[1]) > -0.2 or eye[2] > plot.GROUND + high + 1.5 or (
            plot.room(ring, eye[0], eye[1]) < -WALL_AWAY)

    def clear(self, frame, eye):
        return (self.house.clear(frame, eye) and self.trees_clear(eye)
                and self.wall_clear(eye) and self.over_wall(eye) and self.above_ground(eye)
                and not self.hidden(eye))


# ---------------------------------------------------------------------------
# Checks


def problems(plan, cuts, site=None):
    """Turkish problems with a resolved setup list (empty when it is sound)."""
    out = []
    site = site or Site(plan)
    previous = None
    for s in cuts:
        where = f"{s.number}. çekim ({s.title})"
        speed, turn = roughness(s)
        limit_speed, limit_turn = LIMITS[s.outside]
        if speed > limit_speed + 1e-9:
            out.append(f"{where} kamerası çok hızlı: kare başına {speed:.3f} m (en çok {limit_speed}).")
        if turn > limit_turn + 1e-9:
            out.append(f"{where} kamerası çok hızlı dönüyor: kare başına {turn:.2f}° (en çok {limit_turn}).")
        if s.subject in ("room", "detail"):
            level = plan["floors"][s.floor]
            base = sum(f["height"] for f in plan["floors"][: s.floor])
            rects = (
                _room_rects(level, level["rooms"][s.room])
                if s.subject == "room"
                else [r["rect"] for r in level["rooms"] if r["kind"] not in ("terrace", "balcony")]
            )
            for i in range(0, s.frames, 4):
                x, y, z = pose(s, i).eye
                if not _interior_free(level, rects, (x, y, z - base), 0.25, 0.25):
                    out.append(f"{where} bir duvara veya eşyaya çok yaklaşıyor.")
                    break
            if _crosses_wall(level, s.eye0, s.eye1, 0.05):
                out.append(f"{where} bir duvarın içinden geçiyor.")
            end = pose(s, s.frames - 1)
            x, y, z = end.eye
            try:
                blank = cinematography.assess(
                    level, (x, y, z - base), end.yaw, end.lens, level["rooms"][s.room]
                )["blank"]
            except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError):
                blank = 0.0
            if blank > 0.55:
                out.append(f"{where} boş bir duvara bakarak bitiyor.")
        elif s.subject == "entry":
            if not enters(plan, s):
                out.append(f"{where} kapıdan geçemiyor.")
        elif s.subject != "plan":
            for i in range(0, s.frames, 3):
                eye = pose(s, i).eye
                frame = math.floor(scene_time(s, i)) if s.subject == "build" else 10**6
                if not site.house.clear(frame, eye):
                    out.append(f"{where} binanın içinden geçiyor.")
                    break
                if not site.trees_clear(eye):
                    out.append(f"{where} bir ağacın içinden geçiyor.")
                    break
                if not site.wall_clear(eye):
                    out.append(f"{where} bahçe duvarının arkasında kalıyor.")
                    break
                if site.hidden(eye):
                    out.append(f"{where} bir komşu evin içinden geçiyor.")
                    break
        if previous is not None and _same_framing(previous, s):
            out.append(f"{previous.number}. ve {s.number}. çekimin kadrajı neredeyse aynı.")
        if previous is not None and _crossed(previous, s):
            out.append(f"{previous.number}. ve {s.number}. çekim aynı odada bakış yönünü ters çeviriyor.")
        previous = s
    return out


def _same_framing(a, b):
    """Two consecutive setups that would read as a jump cut."""
    pa, pb = pose(a, a.frames - 1), pose(b, 0)
    if a.subject == "plan" or b.subject == "plan":
        return False
    turn = abs(math.remainder(pa.yaw - pb.yaw, 360)) + abs(pa.pitch - pb.pitch)
    return math.dist(pa.eye, pb.eye) < 1.0 and turn < 20 and abs(a.lens - b.lens) < 6


def _crossed(a, b):
    """Consecutive setups of one room whose views turn more than 100 degrees."""
    if a.room is None or (a.floor, a.room) != (b.floor, b.room):
        return False
    pa, pb = pose(a, a.frames - 1), pose(b, 0)
    return abs(math.remainder(pa.yaw - pb.yaw, 360)) > 100


# ---------------------------------------------------------------------------
# Moves


def _moved(eye, target, move, amount, sign=1):
    """Start and end (eye, target) of one gentle move from a composed frame."""
    dx, dy = target[0] - eye[0], target[1] - eye[1]
    flat = math.hypot(dx, dy) or 1.0
    fx, fy = dx / flat, dy / flat
    rx, ry = -fy, fx  # to the right of the view on the plan (y down)
    if move == "push":
        return eye, _shift(eye, fx * amount, fy * amount), target, target
    if move == "pull":
        return eye, _shift(eye, -fx * amount, -fy * amount), target, target
    if move == "slide":
        d = (rx * amount * sign, ry * amount * sign)
        return eye, _shift(eye, *d), target, _shift(target, *d)
    if move == "rise":
        return eye, _shift(eye, 0, 0, amount), target, _shift(target, 0, 0, amount * 0.4)
    if move == "pan":
        angle = math.radians(amount * sign)
        c, s = math.cos(angle), math.sin(angle)
        # Positive angle turns right (clockwise on the plan, y down).
        tx, ty = dx * c - dy * s, dx * s + dy * c
        return eye, eye, target, (eye[0] + tx, eye[1] + ty, target[2])
    return eye, eye, target, target


def _shift(p, dx, dy, dz=0.0):
    return (p[0] + dx, p[1] + dy, p[2] + dz)


# Interior and exterior amounts: metres, or degrees for a pan.
AMOUNTS = {
    False: {"push": 0.9, "pull": 0.7, "slide": 0.8, "rise": 0.3, "pan": 9.0, "static": 0},
    True: {"push": 2.4, "pull": 2.4, "slide": 2.8, "rise": 1.2, "pan": 8.0, "static": 0},
}


def _build(number, title, subject, move, frames, start, lens, *, outside, exposure, sun,
           scene, fstop=6.3, yaw=None, floor=None, room=None):
    eye0, eye1, target0, target1 = start
    return Setup(number, title, subject, move, frames, tuple(eye0), tuple(eye1),
                 tuple(target0), tuple(target1), float(lens), exposure, sun,
                 float(scene[0]), float(scene[1]), outside, fstop, yaw, floor, room)


# ---------------------------------------------------------------------------
# The generated list


def _plan_setup(site, number, frames, scene):
    left, rear, right, front = site.site
    span = site_layout.camera_span(site.site)
    cx, cy = (left + right) / 2, (rear + front) / 2
    # Classic frame 1 of the orbit, taken from closer with the opening's 16 mm lens.
    distance = span * (1.11 + 0.035) * opening_camera.TOP_LENS / 36
    eye = (cx - 0.38, cy - 0.48, distance)
    target = (cx - 0.38, cy - 0.48, 0.0)
    rise = distance * 0.22
    start = (eye, _shift(eye, 0, 0, rise), target, target)
    return _build(number, "Kat planı", "plan", "rise", frames, start, opening_camera.TOP_LENS,
                  outside=True, exposure=0.85, sun=EXTERIOR_SUN, scene=scene, fstop=8.0, yaw=0.0)


def _corner(site, side):
    """(corner point, outward diagonal) of a front corner: side -1 left, +1 right."""
    house = site.house
    x = house.right if side > 0 else house.left
    return (x, house.front), (side / math.sqrt(2), 1 / math.sqrt(2))


def _first_clear(site, candidates, frames_of):
    """First candidate setup whose every sampled eye is clear; ``frames_of`` gives the
    scene frame to test each local frame against."""
    for s in candidates:
        ok = True
        for i in range(0, s.frames, 3):
            eye = pose(s, i).eye
            if not site.clear(frames_of(s, i), eye):
                ok = False
                break
        if ok and LIMITS[True][0] >= roughness(s)[0] and LIMITS[True][1] >= roughness(s)[1]:
            return s
    return None


def _build_setups(plan, site, number, slices, staged, sunward=1):
    """Four build setups: brickwork wide, plaster close, roof from above, garden wide.

    The sun stands to the left of the front, or to its right when ``sunward`` is -1."""
    house = site.house
    h = site.height
    cx, cy = house.cx, house.cy
    span = max(house.span, 8.0)
    titles = (
        ("Duvarlar yükseliyor", "Sıva ve boya", "Çatı kapanıyor", "Bahçe")
        if staged
        else ("Duvarlar yükseliyor", "Pencereler ve döşeme", "Çatı kapanıyor", "Bahçe")
    )
    out = []

    def at(s, i):
        return math.floor(scene_time(s, i))

    def make(k, title, move, start, lens):
        frames, scene = slices[k]
        return _build(number + k, title, "build", move, frames, start, lens, outside=True,
                      exposure=EXTERIOR_EXPOSURE, sun=EXTERIOR_SUN, scene=scene)

    # 1. Brickwork, wide, from a high front corner, sliding slowly.
    options = []
    for side in (1, -1):
        for radius, z in ((0.95 * span + 2, h + 2.6), (0.8 * span + 1.5, h + 2.2), (0.7 * span + 1, h + 3.4)):
            (px, py), (dx, dy) = _corner(site, side)
            eye = (px + dx * radius, py + dy * radius, z)
            target = (cx + side * 0.1 * span, cy + 0.1 * span, 0.6)
            slide = -side * AMOUNTS[True]["slide"]
            options.append(make(0, titles[0], "slide", _moved(eye, target, "slide", slide), 24))
    out.append(_first_clear(site, options, at))
    # 2. Close on plaster: a slow push towards a front window, the wall round it in frame.
    options = []
    # None in front: a side the evening sun reaches, or the bare front. In the shade the
    # wall is black.
    front = [
        dict(centre=f["mid"], n=f["n"], width=f["length"], sill=0.86, head=2.24)
        for f in house.facades
    ]
    windows = next(filter(None, (
        sorted(
            (w for w in spots if w["n"][1] > 0.5 or side and _sunny(w["n"], sunward)),
            key=lambda w: (-w["width"], abs(w["centre"][0] - cx)),
        )
        for spots, side in (
            (house.windows, False), (house._windows(0.5), False), (house.windows, True), (front, False),
        )
    )), [])
    for w in windows[:4]:
        (wx, wy), (nx, ny) = w["centre"], w["n"]
        z = (w["sill"] + w["head"]) / 2
        for back, skew in ((5.2, 1.8), (5.2, -1.8), (4.6, 1.2), (4.6, -1.2), (5.8, 0.0)):
            eye = (wx + nx * back + ny * skew, wy + ny * back - nx * skew, z + 0.3)
            target = (wx - nx * 0.8, wy - ny * 0.8, z - 0.2)
            options.append(make(1, titles[1], "push", _moved(eye, target, "push", 1.2), 26))
    if not windows:
        (px, py), (dx, dy) = _corner(site, 1)
        eye = (px + dx * 6, py + dy * 6, 1.8)
        options.append(make(1, titles[1], "push", _moved(eye, (cx, cy, 1.2), "push", 1.2), 24))
    out.append(_first_clear(site, options, at))
    # 3. The roof closing, seen from high above the front, rising slowly.
    options = []
    for side in (-1, 1):
        for back, z in ((0.55 * span + 3, h + 6.5), (0.45 * span + 2, h + 5.0), (0.7 * span + 3, h + 8)):
            eye = (cx + side * 0.3 * span, house.front + back, z)
            target = (cx, cy, 0.8)
            options.append(make(2, titles[2], "rise", _moved(eye, target, "rise", 1.0), 22))
    out.append(_first_clear(site, options, at))
    # 4. The garden growing, wide from the front lawn, pulling back.
    options = []
    for u in (0.55, 0.45, 0.65, 0.35):
        eye, target, lens = site_layout.garden_camera(site.site, h, u)
        dx, dy = target[0] - eye[0], target[1] - eye[1]
        flat = math.hypot(dx, dy)
        pull = AMOUNTS[True]["pull"]
        near = (eye[0] + dx / flat * pull, eye[1] + dy / flat * pull, eye[2] - 0.2)
        options.append(make(3, titles[3], "pull", (near, eye, target, target), round(lens, 1)))
    out.append(_first_clear(site, options, at))
    return [s for s in out if s is not None]


def _before_door(s, door, posts):
    """How far posts stand into the picture of a door, 0 when none does; over the whole move."""
    worst = 0.0
    for eye in (s.eye0, s.eye1):
        aim, reach = math.atan2(door[1] - eye[1], door[0] - eye[0]), math.dist(eye[:2], door)
        for post in posts:
            if math.dist(eye[:2], post) < reach:
                turn = math.remainder(math.atan2(post[1] - eye[1], post[0] - eye[0]) - aim, 2 * math.pi)
                worst = max(worst, 0.42 - abs(turn))
    return round(worst, 2)


SUN = 247  # bearing of the film's sun, as in lighting/settings.py


def _sunny(normal, side=1):
    """Whether the film's sun shines on a wall that faces this way; -1 has it on the other side."""
    a = math.radians(SUN)
    return side * normal[0] * math.sin(a) - normal[1] * math.cos(a) > 0.25


def _exterior(site, number, frames, title, variant, scene):
    """A finished exterior: ``street`` pushes up the front walk, ``corner`` pulls back
    off a front corner."""
    house = site.house
    h = site.height
    cx, cy = house.cx, house.cy
    span = max(house.span, 8.0)
    options = []
    if variant == "street":
        x, y, _, _ = site.entry
        for side in (-1, 1):
            for back, skew in ((7.5, 2.6), (6.5, 1.6), (9.0, 3.4)):
                eye = (x + side * skew, y + back, 1.65)
                target = (x + side * 0.4, y, 1.45)
                options.append(
                    _build(number, title, "exterior", "push", frames,
                           _moved(eye, target, "push", AMOUNTS[True]["push"]), 26,
                           outside=True, exposure=EXTERIOR_EXPOSURE, sun=EXTERIOR_SUN, scene=scene)
                )
        # A pergola beside the walk may not stand between the lens and the door.
        posts = ((site.plan.get("yard") or {}).get("pergola") or {}).get("posts", ())
        options.sort(key=lambda s: _before_door(s, (x, y), posts))
        ring, push = plot.corners(site.plan), AMOUNTS[True]["push"]
        out = plot.way_out(ring, x, y) if ring else None
        if out is not None and not (site.sloping and plot.shut(site.plan)):
            # The wall is near: from the street, through the open gate.
            for more in (0.3, 1.2, 2.4):
                over = plot.GROUND + site.crest + 0.4  # a tall wall lifts the camera
                eye, target = (x, out + WALL_AWAY + push + more, max(1.65, over)), (x, y, 1.3)
                options.append(
                    _build(number, title, "exterior", "push", frames, _moved(eye, target, "push", push), 28,
                           outside=True, exposure=EXTERIOR_EXPOSURE, sun=EXTERIOR_SUN, scene=scene)
                )
    else:
        for side in (-1, 1):
            for radius, z in ((0.8 * span + 3, 2.6), (0.65 * span + 2.5, 2.2), (span + 4, 3.4)):
                (px, py), (dx, dy) = _corner(site, side)
                eye = (px + dx * radius, py + dy * radius, z)
                target = (cx, cy + 0.15 * span, h * 0.45)
                options.append(
                    _build(number, title, "exterior", "pull", frames,
                           _moved(eye, target, "pull", AMOUNTS[True]["pull"] * 1.1), 22,
                           outside=True, exposure=EXTERIOR_EXPOSURE, sun=EXTERIOR_SUN, scene=scene)
                )
    return _first_clear(site, options, lambda s, i: 10**6)


def _rooms(plan, budget):
    """(floor, room index) of the main rooms, one per name, in visiting order."""
    found = {}
    for f, level in enumerate(plan["floors"]):
        for r, room in enumerate(level["rooms"]):
            kind = room["kind"]
            _, _, w, d = room["rect"]
            if kind not in ROOM_KINDS or min(w, d) < 1.8 or w * d < 5:
                continue
            key = (f, room["name"], kind)
            if key not in found or w * d > found[key][2]:
                found[key] = (f, r, w * d)
    rows = sorted(found.items(), key=lambda kv: (kv[0][0], ROOM_KINDS.index(kv[0][2]), -kv[1][2]))
    rows = [(f, r) for _, (f, r, _) in rows]
    if len(rows) <= budget:
        return rows
    # Keep the floors' first rooms (living, kitchen) and the larger others.
    ranked = sorted(rows, key=lambda fr: (ROOM_KINDS.index(plan["floors"][fr[0]]["rooms"][fr[1]]["kind"]) > 2,
                                          -math.prod(plan["floors"][fr[0]]["rooms"][fr[1]]["rect"][2:])))
    keep = set(ranked[:budget])
    return [fr for fr in rows if fr in keep]


def _room_setup(plan, number, frames, floor, index, scene, avoid):
    level = plan["floors"][floor]
    room = level["rooms"][index]
    base = sum(f["height"] for f in plan["floors"][:floor])
    try:
        still = cinematography.still(level, room)
    except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError):
        still = None
    if still is None:
        return None
    eye, target, lens = still.eye, still.target, still.lens
    rects = _room_rects(level, room)
    # The setup is titled with the room, so it must look into the room, not out of
    # its door (a small bathroom's best frame can be the hall beyond it). An open
    # kitchen looking at the sofas is turned to its own lead piece (the island).
    if not _looks_in(rects, target):
        lead = cinematography.lead_item(level, room)
        if lead is None:
            return None
        a, b, w, d = level["items"][lead]["rect"]
        reach = math.dist(eye[:2], (a + w / 2, b + d / 2))
        if reach < 1.6:
            return None
        target = (a + w / 2, b + d / 2, eye[2] - math.tan(math.radians(9)) * reach)
    moves = ("push", "slide", "pan", "pull", "rise")
    if any("model" in i for i in level.get("items", [])):
        moves = ("slide", "pull", "pan", "push", "rise")  # nothing grows out of the picture
    order = [m for m in moves if m != avoid] + [avoid]
    exposure = INTERIOR_EXPOSURE.get(room["kind"], 1.1)
    # Generous moves of any kind first, then smaller ones, then a still frame.
    for scale in (1.0, 0.6, 0.35, 0.0):
        for move in order if scale else ["static"]:
            if move is None:
                continue
            for sign in (1, -1):
                if move in ("push", "pull", "rise", "static") and sign < 0:
                    continue
                amount = AMOUNTS[False][move] * scale
                start = _moved(eye, target, move, amount, sign)
                lifted = tuple(_shift(p, 0, 0, base) for p in start)
                s = _build(number, room["name"], "room", move, frames, lifted, round(lens, 1),
                           outside=False, exposure=exposure, sun=0.0, scene=scene,
                           floor=floor, room=index)
                if _room_ok(plan, s, level, rects, base):
                    return s
    return None


def _looks_in(rects, target, grow=0.5):
    return any(
        u - grow <= target[0] <= u + w + grow and v - grow <= target[1] <= v + d + grow
        for u, v, w, d in rects
    )


def _room_ok(plan, s, level, rects, base):
    speed, turn = roughness(s)
    if speed > LIMITS[False][0] or turn > LIMITS[False][1]:
        return False
    for i in range(0, s.frames, 4):
        x, y, z = pose(s, i).eye
        if not _interior_free(level, rects, (x, y, z - base)):
            return False
    if _crosses_wall(level, s.eye0, s.eye1, 0.05):
        return False
    first, end = pose(s, 0), pose(s, s.frames - 1)
    room = level["rooms"][s.room]
    try:
        a = cinematography.assess(level, _shift(first.eye, 0, 0, -base), first.yaw, s.lens, room)
        b = cinematography.assess(level, _shift(end.eye, 0, 0, -base), end.yaw, s.lens, room)
    except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError):
        return False
    before, after = (
        cinematography.blocked(level, _shift(p.eye, 0, 0, -base), p.yaw, s.lens) for p in (first, end)
    )
    if after > max(0.3, before):
        return False
    # A push may crop the lead piece a little; it must stay mostly in frame.
    return b["blank"] <= max(0.45, a["blank"] + 0.08) and (
        b["lead"] >= a["lead"] - 0.35 or b["lead"] >= 0.2
    )


def _detail(plan, number, frames, scene, used):
    """A close detail: the kitchen island, else a living-room window looking out."""
    for floor, level in enumerate(plan["floors"]):
        base = sum(f["height"] for f in plan["floors"][:floor])
        for index, room in enumerate(level["rooms"]):
            if room["kind"] != "kitchen" and not (room["kind"] == "living" and floor == 0):
                continue
            rects = _room_rects(level, room)
            # A close look may stand in the open space beside the room (an open kitchen
            # seen from the living area); walls are still checked on every frame.
            space = [r["rect"] for r in level["rooms"] if r["kind"] not in ("terrace", "balcony")]
            for item in level.get("items", []):
                if item["kind"] not in ("island", "table"):
                    continue
                a, b, w, d = item["rect"]
                cx, cy = a + w / 2, b + d / 2
                if not any(u <= cx <= u + rw and v <= cy <= v + rd for u, v, rw, rd in rects):
                    continue
                fx, fy = cinematography.FRONTS.get(item.get("rotation", 0), (0.0, 1.0))
                depth = d if fx == 0 else w
                for side in (1, -1):
                    for reach, skew in ((2.0, 0.7), (2.3, 1.0), (1.8, 0.4), (1.5, 0.3)):
                        sx, sy = fx * side, fy * side
                        rx, ry = -sy, sx
                        eye = (cx + sx * (depth / 2 + reach) + rx * skew,
                               cy + sy * (depth / 2 + reach) + ry * skew, base + 1.25)
                        target = (cx - rx * 0.2 - sx * 0.6, cy - ry * 0.2 - sy * 0.6, base + 1.0)
                        start = _moved(eye, target, "slide", 0.45, -1)
                        title = "Mutfak adası" if item["kind"] == "island" else "Yemek masası"
                        s = _build(number, title, "detail", "slide", frames, start, 30,
                                   outside=False, exposure=INTERIOR_EXPOSURE.get(room["kind"], 1.1),
                                   sun=0.0, scene=scene, fstop=4.0, floor=floor, room=index)
                        if _room_ok(plan, s, level, space, base):
                            return s
    # A window of the main room, looking out to the garden.
    level = plan["floors"][0]
    room = cinematography.main_room(level)
    if room is None:
        return None
    index = level["rooms"].index(room)
    rects = _room_rects(level, room)
    for w in sorted(cinematography.windows(level), key=lambda w: -w["width"]):
        if w["room"] is None or level["rooms"][w["room"]]["name"] != room["name"]:
            continue
        (wx, wy), (nx, ny) = w["centre"], w["inward"]
        for back in (2.4, 2.0, 2.8):
            eye = (wx + nx * back, wy + ny * back, 1.4)
            target = (wx - nx * 4, wy - ny * 4, 1.25)
            s = _build(number, "Pencereden bahçe", "detail", "push", frames,
                       _moved(eye, target, "push", 0.5), 30, outside=False, exposure=1.0,
                       sun=0.0, scene=scene, fstop=5.6, floor=0, room=index)
            if _room_ok(plan, s, level, rects, 0.0):
                return s
    return None


def _windows(count):
    return [(FINISHED + k * WINDOW, FINISHED + k * WINDOW) for k in range(count)]


def generated(plan, *, interiors=None):
    """The default setup list of a canonical plan (10-12 setups, about 45 seconds)."""
    if film_style.enabled(plan):
        from . import film_shots

        return film_shots.generated(plan, interiors=interiors)
    site = Site(plan)
    staged = staging.enabled(plan)
    number = 1
    cuts = []
    # Build clock: the plan settles over the first slice, then four build setups share
    # the rest up to the finished garden.
    # The plaster climbs over frames 125-151 and the roof closes over 145-186.
    lengths = [72, 96, 72, 72, 96]
    edges = [1, PLAN_SETTLE, 122, 146, 190, BUILD_END]
    slices = [(n, (a, b)) for n, a, b in zip(lengths, edges, edges[1:])]
    cuts.append(_plan_setup(site, number, *slices[0]))
    number += 1
    builds = _build_setups(plan, site, number, slices[1:], staged)
    if len(builds) < 4:
        # Without a clear position for every beat, the found ones share the build clock.
        builds = _reslice(builds, PLAN_SETTLE, BUILD_END)
    cuts.extend(builds)
    number = cuts[-1].number + 1
    finished = []
    k = 0

    def window(frames):
        nonlocal k
        start = FINISHED + k * WINDOW
        k += 1
        return (start, start + frames)

    street = _exterior(site, number, 96, "Ön cephe", "street", window(96))
    if street:
        finished.append(street)
    rooms = _rooms(plan, 5)
    avoid = None
    placed = []
    for floor, index in rooms:
        s = _room_setup(plan, 0, 96, floor, index, window(96), avoid)
        if s is not None:
            placed.append(s)
            avoid = s.move
    # The rooms share what is left of about 45 seconds, 3 to 6 seconds each.
    fixed = sum(c.frames for c in cuts) + 96 + 72 + 120
    if placed:
        share = (45 * FPS - fixed) / len(placed)
        frames = int(max(72, min(144, round(share / 12) * 12)))
        placed = [s._replace(frames=frames) for s in placed]
    detail = _detail(plan, 0, 72, window(72), placed)
    if detail is not None:
        # After its own room when the cut keeps the viewing side, else one room later.
        at = next((i + 1 for i, s in enumerate(placed) if (s.floor, s.room) == (detail.floor, detail.room)
                   and not _crossed(s, detail)), None)
        if at is None:
            at = next((i + 2 for i, s in enumerate(placed) if (s.floor, s.room) == (detail.floor, detail.room)), len(placed))
        placed.insert(min(at, len(placed)), detail)
    finished.extend(placed)
    close = _exterior(site, number, 120, "Bahçeden genel görünüm", "corner", window(120))
    if close:
        finished.append(close)
    cuts.extend(finished)
    return [s._replace(number=i) for i, s in enumerate(_fit(cuts), 1)]


def _reslice(builds, start, end):
    total = sum(s.frames for s in builds)
    out, t = [], float(start)
    for s in builds:
        u = t + (end - start) * s.frames / total
        out.append(s._replace(scene0=t, scene1=u))
        t = u
    return out


def _fit(cuts):
    """Keep the finished windows in order after any removal."""
    out = []
    k = 0
    for s in cuts:
        if s.subject in ("plan", "build"):
            out.append(s)
            continue
        start = FINISHED + k * WINDOW
        k += 1
        out.append(s._replace(scene0=float(start), scene1=float(start + s.frames)))
    return out


# ---------------------------------------------------------------------------
# The explicit list (plan key "edit")


def _number(x, lo, hi):
    return type(x) in (int, float) and math.isfinite(x) and lo <= x <= hi


def _point(value):
    return isinstance(value, list) and len(value) == 3 and all(_number(v, -5000, 5000) for v in value)


def check_key(plan):
    """Structural validation of ``plan["edit"]`` (no geometry). Raises ValueError."""
    value = plan.get(KEY)
    if not isinstance(value, dict) or not isinstance(value.get("setups"), list):
        raise ValueError("Kurgu listesi {\"setups\": [...]} biçiminde olmalı.")
    rows = value["setups"]
    if not COUNT[0] <= len(rows) <= COUNT[1]:
        raise ValueError(f"Kurgu filminde {COUNT[0]}–{COUNT[1]} çekim olmalı.")
    total = 0.0
    seen_finished = False
    floors = plan.get("floors") if isinstance(plan.get("floors"), list) else []
    for i, row in enumerate(rows, 1):
        where = f"Kurgu çekimi {i}"
        if not isinstance(row, dict):
            raise ValueError(f"{where} bir nesne olmalı.")
        subject = row.get("subject")
        if subject not in SUBJECTS:
            raise ValueError(f"{where}: subject plan, build, exterior, room veya detail olmalı.")
        seconds = row.get("seconds")
        if not _number(seconds, *SECONDS):
            raise ValueError(f"{where}: süre {SECONDS[0]}–{SECONDS[1]} saniye olmalı.")
        total += seconds
        if subject == "plan" and i != 1:
            raise ValueError(f"{where}: plan çekimi yalnız ilk sırada olabilir.")
        if subject in ("plan", "build"):
            if seen_finished:
                raise ValueError(f"{where}: inşaat çekimleri bitmiş ev çekimlerinden önce gelmeli.")
        else:
            seen_finished = True
        title = row.get("title")
        if title is not None and (
            not isinstance(title, str) or not title.strip() or len(title) > 80 or not title.isprintable()
        ):
            raise ValueError(f"{where}: başlık 1–80 yazdırılabilir karakter olmalı.")
        move = row.get("move", "static")
        if move not in MOVES:
            raise ValueError(f"{where}: hareket push, pull, slide, pan, rise veya static olmalı.")
        if "amount" in row and not _number(row["amount"], -30, 30):
            raise ValueError(f"{where}: miktar −30 ile 30 arasında olmalı.")
        if "lens" in row and not _number(row["lens"], 14, 60):
            raise ValueError(f"{where}: objektif 14–60 mm olmalı.")
        needs_eye = subject in ("build", "exterior", "detail")
        for field in ("eye", "target"):
            if field in row and not _point(row[field]):
                raise ValueError(f"{where}: {field} metre cinsinden [x, y, z] olmalı.")
            if needs_eye and field not in row:
                raise ValueError(f"{where}: {field} gerekli.")
        if ("eye" in row) != ("target" in row):
            raise ValueError(f"{where}: eye ve target birlikte verilmeli.")
        if "eye" in row and math.dist(row["eye"], row["target"]) < 0.3:
            raise ValueError(f"{where}: eye ve target en az 0,3 m ayrı olmalı.")
        if subject in ("room", "detail"):
            f, r = row.get("floor"), row.get("room")
            if (
                type(f) is not int
                or type(r) is not int
                or not 0 <= f < len(floors)
                or not isinstance(floors[f], dict)
                or not 0 <= r < len(floors[f].get("rooms", []))
            ):
                raise ValueError(f"{where}: kat ve oda numarası geçersiz.")
        elif "floor" in row or "room" in row:
            raise ValueError(f"{where}: kat ve oda yalnız room ve detail çekiminde verilir.")
    if total > TOTAL:
        raise ValueError(f"Kurgu filmi {TOTAL} saniyeyi aşamaz.")


def _explicit(plan, original, frame):
    """Resolve ``original[KEY]`` against the canonical ``plan`` (``frame`` turns it)."""
    rows = original[KEY]["setups"]
    site = Site(plan)
    build_rows = [r for r in rows if r["subject"] in ("plan", "build")]
    cuts = []
    k = 0

    def turn(p):
        if frame is None:
            return tuple(p)
        x, y = frame.point(p[:2])
        return (x, y, p[2])

    for i, row in enumerate(rows, 1):
        frames = max(2, round(row["seconds"] * FPS))
        subject = row["subject"]
        move = row.get("move", "static")
        outside = subject in ("plan", "build", "exterior")
        default_amount = AMOUNTS[outside].get(move, 0)
        amount = row.get("amount", default_amount)
        sign = 1 if amount >= 0 else -1
        amount = abs(amount)
        lens = row.get("lens", 24)
        floor, room = row.get("floor"), row.get("room")
        if subject == "plan":
            s = _plan_setup(site, i, frames, (1, 1))
            if "eye" in row:
                eye, target = turn(row["eye"]), turn(row["target"])
                s = s._replace(**_fields(_moved(eye, target, move, amount, sign)),
                               lens=float(lens), move=move)
            elif "move" in row:
                if "amount" not in row and move in ("rise", "pull", "push"):
                    amount = s.eye0[2] * 0.2
                # Straight down, a push or pull is a change of height.
                vertical = {"push": ("rise", -1), "pull": ("rise", 1)}.get(move, (move, 1))
                start = _moved(s.eye0, s.target0, vertical[0], amount, sign * vertical[1])
                if move == "pan":
                    start = (s.eye0, s.eye0, s.target0, s.target0)
                s = s._replace(**_fields(start), move=move)
        elif subject == "room" and "eye" not in row:
            level = plan["floors"][floor]
            base = sum(f["height"] for f in plan["floors"][:floor])
            still = cinematography.still(level, level["rooms"][room])
            if still is None:
                raise ValueError(f"Kurgu çekimi {i}: bu oda için kadraj bulunamadı; eye ve target verin.")
            start = tuple(_shift(p, 0, 0, base) for p in _moved(still.eye, still.target, move, amount, sign))
            s = _build(i, level["rooms"][room]["name"], "room", move, frames, start,
                       row.get("lens", round(still.lens, 1)), outside=False,
                       exposure=INTERIOR_EXPOSURE.get(level["rooms"][room]["kind"], 1.1), sun=0.0,
                       scene=(0, 0), floor=floor, room=room)
        else:
            eye, target = turn(row["eye"]), turn(row["target"])
            if subject in ("room", "detail"):
                exposure = INTERIOR_EXPOSURE.get(plan["floors"][floor]["rooms"][room]["kind"], 1.1)
                sun = 0.0
            else:
                exposure, sun = EXTERIOR_EXPOSURE, EXTERIOR_SUN
            s = _build(i, "", subject, move, frames, _moved(eye, target, move, amount, sign), lens,
                       outside=outside, exposure=exposure, sun=sun, scene=(0, 0),
                       floor=floor, room=room)
        title = row.get("title") or _default_title(plan, s)
        cuts.append(s._replace(title=title.strip(), number=i))
    # The build clock: the plan setup settles the paper, the build setups share the rest.
    plan_rows = [s for s in cuts if s.subject == "plan"]
    builds = [s for s in cuts if s.subject == "build"]
    if build_rows:
        t = 1.0
        if plan_rows:
            cuts[0] = plan_rows[0]._replace(scene0=1.0, scene1=float(PLAN_SETTLE))
            t = float(PLAN_SETTLE)
        if builds:
            total = sum(s.frames for s in builds)
            span = BUILD_END - t
            for s in builds:
                u = t + span * s.frames / total
                cuts[s.number - 1] = s._replace(scene0=t, scene1=u)
                t = u
    for s in cuts:
        if s.subject in ("plan", "build"):
            rate = (s.scene1 - s.scene0) / s.frames
            if not RATE[0] <= rate <= RATE[1]:
                raise ValueError(
                    "Kurgu: inşaat çekimlerinin toplam süresi inşaatın hızına uymuyor "
                    f"({s.number}. çekimde hız {rate:.2f}; {RATE[0]}–{RATE[1]} olmalı)."
                )
        else:
            cuts[s.number - 1] = s._replace(scene0=float(FINISHED + k * WINDOW),
                                            scene1=float(FINISHED + k * WINDOW + s.frames))
            k += 1
    return cuts


def _fields(start):
    eye0, eye1, target0, target1 = start
    return dict(eye0=tuple(eye0), eye1=tuple(eye1), target0=tuple(target0), target1=tuple(target1))


def _default_title(plan, s):
    if s.subject in ("room", "detail"):
        name = plan["floors"][s.floor]["rooms"][s.room]["name"]
        return name if s.subject == "room" else f"{name} · detay"
    return {"plan": "Kat planı", "build": "İnşaat", "exterior": "Dış cephe"}[s.subject]


# ---------------------------------------------------------------------------
# Public entry points

_MEMO = {}


def _with_lamps(plan):
    """The plan as the camera meets it: a finished film's floor lamps stand in the way like
    a tall plant does. They come after the real pieces, so no index moves."""
    if not film_style.enabled(plan):
        return plan
    floors = []
    for level in plan["floors"]:
        lamps = [p for p in decor.standing(level) if p["kind"] == "lamp"] if level.get("items") else []
        extra = [{"kind": "plant", "rect": p["rect"], "rotation": 0} for p in lamps]
        floors.append({**level, "items": [*level["items"], *extra]} if extra else level)
    return {**plan, "floors": floors}


def setups(plan, *, interiors=None):
    """The resolved setup list of a plan, in canonical plan metres.

    The plan given is the uploaded one (or an already canonical copy); it is never
    modified. Raises ValueError for a plan without a valid tour or a bad ``edit`` key.
    """
    key = json.dumps(plan, sort_keys=True, ensure_ascii=False, allow_nan=False)
    if key in _MEMO:
        return list(_MEMO[key])
    turned, frame = orient.canonical(plan)
    tour.validate_tour(turned)
    if KEY in plan:
        check_key(plan)
        cuts = _explicit(turned, plan, frame)
    else:
        cuts = generated(_with_lamps(turned), interiors=interiors)
    if len(_MEMO) > 16:
        _MEMO.clear()
    _MEMO[key] = tuple(cuts)
    return list(cuts)


def validate_edit(plan):
    """Raise ValueError with the first problem of the plan's setup list."""
    cuts = setups(plan)
    if len(cuts) < COUNT[0]:
        raise ValueError("Kurgu filmi için yeterli çekim bulunamadı.")
    turned, _ = orient.canonical(plan)
    found = problems(turned, cuts)
    if found:
        raise ValueError(found[0])
    return cuts


def starts(cuts):
    """One-based film frame where each setup starts."""
    out, frame = [], 1
    for s in cuts:
        out.append(frame)
        frame += s.frames
    return out


def locate(cuts, frame):
    """(setup, local frame) of a one-based film frame."""
    for s, start in zip(cuts, starts(cuts)):
        if start <= frame < start + s.frames:
            return s, frame - start
    raise ValueError("Kare filmin dışında.")


def events(plan):
    """One shot per setup, titled with its room or subject; they partition the film."""
    rows = []
    cuts = setups(plan)
    for s, start in zip(cuts, starts(cuts)):
        row = dict(name=s.name, object="shot", label=s.title, start=start,
                   end=start + s.frames - 1, move=s.move)
        if s.subject == "room" or (s.subject == "detail" and s.room is not None):
            row["floor"], row["room"] = s.floor, s.room
        rows.append(row)
    return rows


def frames(plan):
    return sum(s.frames for s in setups(plan))


def middles(cuts):
    """One-based film frame in the middle of every setup."""
    return [start + s.frames // 2 for s, start in zip(cuts, starts(cuts))]


def to_json(cuts):
    return [dict(s._asdict()) for s in cuts]


def from_json(rows):
    out = []
    for row in rows:
        row = dict(row)
        for field in ("eye0", "eye1", "target0", "target1"):
            row[field] = tuple(row[field])
        out.append(Setup(**row))
    return out


def summary(cuts):
    """Turkish one-liners: number, title, move and seconds."""
    return [
        f"{s.number}. {s.title} · {MOVES[s.move]} · {s.frames / FPS:.1f} sn"
        for s in cuts
    ]
