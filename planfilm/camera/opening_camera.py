"""Choreographed camera for the staged opening, in plan metres (+Y towards the street).

The classic opening flies one fixed crane over every house. With the staged opening
the camera instead follows what is being built on this particular house, in two or
three long, calm beats: it leaves the coloured plan and comes down beside a real
facade, an outside corner or the entrance while the courses rise; it travels slowly
along the wall, round the corner or up the path and pushes towards a window or the
doorway to watch plaster and paint inside; it rises up and back off a front corner
as the roof closes; and it settles at rest exactly on the classic camera pose of
frame GARDEN_END, so the rest of the film is untouched.

A sequence is a few key poses (frame, eye, target, lens). Each value runs on one
clamped cubic spline through all keys, so velocity and acceleration are continuous
and the camera starts and ends at rest. The spline is replayed on a clock that holds
the eye under MAX_SPEED. A sequence is used only if every quarter frame clears the
walls, slabs and roof standing at that moment and every frame meets the calm limits.

Pure standard library. Blender imports this file by path.
"""

import hashlib
import json
import math
import random

from planfilm.building import showcase as timing, staging, villa

SEQUENCES = {
    "facade": "Cephe boyunca alçaktan kayar, bir pencereye yaklaşır, çatı kapanırken yükselir.",
    "entrance": "Yoldan girişe yürür, kapı aralığından içeri bakar, çatı kapanırken yükselir.",
    "corner": "Bir dış köşenin çevresinde yavaşça döner, çatı kapanırken yükselir.",
    "overhead": "Önden yüksekten odalara bakarak süzülür (yedek), çatı kapanırken yükselir.",
}
START = 30  # the camera starts to leave the coloured plan, from rest
TOP_LENS = 16  # the plan shot is taken closer with a wider lens: the same flat frame
# Calm-motion limits every sequence must meet on this house, or it is not used.
MAX_SPEED = 0.30  # metres per frame, the classic crane's own peak
MAX_TURN = 2.5  # degrees of heading per frame
MAX_TILT = 2.0  # degrees of pitch per frame
MAX_ZOOM = 0.25  # millimetres of focal length per frame
MARGIN = 0.45  # metres kept from any standing wall face
ROOF_RISE = 3.6  # head room for a pitched roof above the top storey


# ---------------------------------------------------------------------------
# Plan reading


def plan_seed(plan):
    """A stable number from the building itself, so one plan always gives one film."""
    shape = [
        [f.get("walls"), [r.get("rect") for r in f.get("rooms", [])], f.get("height")]
        for f in plan["floors"]
    ]
    digest = hashlib.sha256(json.dumps(shape, sort_keys=True).encode()).hexdigest()
    return int(digest[:12], 16)


def choice(plan):
    """(sequence name, seed) for this plan: the plan's own request or the plan-derived one."""
    settings = staging.settings(plan)
    seed = settings["seed"] if settings["seed"] is not None else plan_seed(plan)
    name = settings["camera"]
    if name == "auto":
        # The overhead drift is only a fallback; auto picks among the strong outside
        # views. The entrance walk holds on a bare doorway while the walls are still
        # plaster, so it is used only when asked for by name.
        name = STRONG[seed % len(STRONG)]
    return name, seed


def _inside(rects, x, y, grow=0.0):
    return any(
        u - grow <= x <= u + w + grow and v - grow <= y <= v + d + grow for u, v, w, d in rects
    )


class House:
    """Walls, rooms, openings and the solid footprint of a front-entry plan."""

    def __init__(self, plan, entry, height):
        self.levels = plan["floors"]
        self.ground = self.levels[0]
        self.entry = entry
        self.height = height
        self.wall_height = self.ground["height"]
        rooms = [r["rect"] for level in self.levels for r in level["rooms"]]
        self.left = min(x for x, _, _, _ in rooms)
        self.rear = min(y for _, y, _, _ in rooms)
        self.right = max(x + w for x, _, w, _ in rooms)
        self.front = max(y + d for _, y, _, d in rooms)
        self.cx, self.cy = (self.left + self.right) / 2, (self.rear + self.front) / 2
        self.span = max(self.right - self.left, self.front - self.rear)
        self.cells = rooms
        self.enclosed = [
            [r["rect"] for r in level["rooms"] if r["kind"] != "terrace"] for level in self.levels
        ]
        self.walls = []  # (x0, y0, x1, y1, half thickness, level index)
        for i, level in enumerate(self.levels):
            for x0, y0, x1, y1, t in level["walls"]:
                self.walls.append((x0, y0, x1, y1, t / 2, i))
        self.timeline = staging.timeline(len(self.levels))
        self.bases = []
        base = 0.0
        for level in self.levels:
            self.bases.append(base)
            base += level["height"]
        parts = villa.house(plan)
        self.parts = parts.volumes() if parts else []  # eaves, frame and canopy of a villa
        self.facades = self._facades()
        self.windows = self._windows()

    # -- solids ---------------------------------------------------------------

    def footprint(self, x, y, grow=MARGIN):
        """True over any room or within ``grow`` of any wall, of any storey."""
        if _inside(self.cells, x, y, grow):
            return True
        for x0, y0, x1, y1, half, _ in self.walls:
            dx, dy = x1 - x0, y1 - y0
            length2 = dx * dx + dy * dy or 1e-9
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / length2))
            if math.hypot(x - x0 - t * dx, y - y0 - t * dy) < half + grow:
                return True
        return False

    def roof_edge(self, frame):
        a, b = self.timeline["roof"]
        u = staging.ease(frame, a, b)
        return self.rear - 1.5 + (self.front - self.rear + 3.0) * u

    def ceiling(self, frame, y):
        """Lowest clear height above the footprint at a frame (roof, slabs, walls)."""
        top = 0.0
        for i, level in enumerate(self.timeline["levels"]):
            if frame >= level["start"] - 2:
                top = self.bases[i] + self.levels[i]["height"]
        if frame >= self.timeline["roof"][0] - 2 and y <= self.roof_edge(frame) + 1.5:
            top = self.height + ROOF_RISE
        return top + 0.6

    def solid(self, i, x, y, grow=MARGIN):
        """True over storey ``i``'s enclosed rooms or within ``grow`` of its walls.

        Terraces are open air; their parapets and the storey above are walls and
        slabs of their own.
        """
        if _inside(self.enclosed[i], x, y, grow):
            return True
        for x0, y0, x1, y1, half, level in self.walls:
            if level != i:
                continue
            dx, dy = x1 - x0, y1 - y0
            length2 = dx * dx + dy * dy or 1e-9
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / length2))
            if math.hypot(x - x0 - t * dx, y - y0 - t * dy) < half + grow:
                return True
        return False

    def clear(self, frame, eye):
        """False when the camera would be inside anything standing at that frame."""
        x, y, z = eye
        if z < 0.35:
            return False
        if any(a - MARGIN < x < d + MARGIN and b - MARGIN < y < e + MARGIN and c - MARGIN < z < f + MARGIN
               for a, b, c, d, e, f in self.parts):
            return False
        for i, level in enumerate(self.timeline["levels"]):
            if frame < level["start"] - 2:
                continue
            base = self.bases[i]
            top = base + self.levels[i]["height"]
            if base - 0.6 <= z <= top + 0.6 and self.solid(i, x, y):
                return False
        roofed = frame >= self.timeline["roof"][0] - 2 and y <= self.roof_edge(frame) + 1.5
        if roofed and z <= self.height + ROOF_RISE + 0.6 and _inside(self.cells, x, y, MARGIN):
            return False
        return True

    # -- elements --------------------------------------------------------------

    def _outside(self, x, y):
        return not _inside(self.enclosed[0], x, y, 0.05)

    def _facades(self):
        """Ground walls with open air on one side: (mid, outward normal, tangent, length, wall)."""
        out = []
        for index, (x0, y0, x1, y1, t) in enumerate(self.ground["walls"]):
            length = math.hypot(x1 - x0, y1 - y0)
            if length < 1.8 or min(abs(x1 - x0), abs(y1 - y0)) > 0.01:
                continue
            ux, uy = (x1 - x0) / length, (y1 - y0) / length
            nx, ny = -uy, ux
            probe = t / 2 + 0.6
            votes = 0
            for s in (0.2, 0.5, 0.8):
                px, py = x0 + ux * length * s, y0 + uy * length * s
                a = self._outside(px + nx * probe, py + ny * probe)
                b = self._outside(px - nx * probe, py - ny * probe)
                votes += 1 if a and not b else -1 if b and not a else 0
            if votes == 0:
                continue
            if votes < 0:
                nx, ny = -nx, -ny
            mid = ((x0 + x1) / 2, (y0 + y1) / 2)
            out.append({"mid": mid, "n": (nx, ny), "u": (ux, uy), "length": length, "index": index, "t": t})
        return out

    def _windows(self, least=0.8):
        """The openings of the outside walls but the doors, from ``least`` metres wide."""
        out = []
        for face in self.facades:
            x0, y0, x1, y1, t = self.ground["walls"][face["index"]]
            for o in self.ground["openings"]:
                if o["wall"] != face["index"] or o["kind"] == "door" or o["width"] < least:
                    continue
                ux, uy = (x1 - x0), (y1 - y0)
                length = math.hypot(ux, uy)
                cx = x0 + ux / length * o["offset"]
                cy = y0 + uy / length * o["offset"]
                sill = o.get("sill", 0.86 if o["kind"] == "window" else 0)
                head = sill + o.get("height", 1.38 if o["kind"] == "window" else 2.18)
                out.append({"centre": (cx, cy), "n": face["n"], "t": t, "width": o["width"], "sill": sill, "head": min(head, self.wall_height - 0.2), "face": face})
        return out

    def rooms(self):
        named = {}
        for r in self.ground["rooms"]:
            if r["kind"] in ("terrace", "stairs", "closet"):
                continue
            x, y, w, d = r["rect"]
            if w * d >= named.get(r["name"], (0, None))[0]:
                named[r["name"]] = (w * d, r["rect"])
        return sorted((rect for _, rect in named.values()), key=lambda r: -r[2] * r[3])


# ---------------------------------------------------------------------------
# Poses


def _angles(eye, target):
    dx, dy, dz = (b - a for a, b in zip(eye, target))
    return math.atan2(math.hypot(dx, dy), -dz), math.atan2(-dx, -dy)


def _target(shot):
    """Point at the focus distance along a classic Shot's view direction."""
    h = math.sin(shot.pitch)
    d = (-math.sin(shot.yaw) * h, -math.cos(shot.yaw) * h, -math.cos(shot.pitch))
    return tuple(e + v * shot.focus for e, v in zip(shot.eye, d))


def _spline(xs, ys):
    """Clamped cubic spline: C2 through every key, at rest at both ends.

    Returns the second derivatives at the knots (the usual tridiagonal solve).
    """
    n = len(xs)
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    # Rows of the system M[i-1] h[i-1] + 2 M[i] (h[i-1] + h[i]) + M[i+1] h[i] = r[i],
    # with zero end slopes.
    a, b, c, r = [0.0] * n, [0.0] * n, [0.0] * n, [0.0] * n
    b[0], c[0], r[0] = 2 * h[0], h[0], 6 * ((ys[1] - ys[0]) / h[0])
    for i in range(1, n - 1):
        a[i], b[i], c[i] = h[i - 1], 2 * (h[i - 1] + h[i]), h[i]
        r[i] = 6 * ((ys[i + 1] - ys[i]) / h[i] - (ys[i] - ys[i - 1]) / h[i - 1])
    a[-1], b[-1], r[-1] = h[-1], 2 * h[-1], -6 * ((ys[-1] - ys[-2]) / h[-1])
    for i in range(1, n):
        m = a[i] / b[i - 1]
        b[i] -= m * c[i - 1]
        r[i] -= m * r[i - 1]
    out = [0.0] * n
    out[-1] = r[-1] / b[-1]
    for i in range(n - 2, -1, -1):
        out[i] = (r[i] - c[i] * out[i + 1]) / b[i]
    return out


class Retimed:
    """A track replayed on its own clock, slowed only where it would be too fast.

    The authored keys set the order and rough timing of the beats; this clock
    stretches the fast stretches to the speed limit and gives the time back from the
    slow ones, so the camera keeps a calm, steady pace and the film keeps its length.
    """

    STEP = 0.25

    def __init__(self, track, start, end, limit):
        self.track = track
        n = round((end - start) / self.STEP)
        taus = [start + i * self.STEP for i in range(n + 1)]
        values = [track(t) for t in taus]
        turns = [_orient(v) for v in values]
        need = [0.0]  # frames of film per authored frame, at the limits
        for a, b, p, q in zip(values, values[1:], turns, turns[1:]):
            need.append(
                max(
                    math.dist(a[:3], b[:3]) / limit,
                    math.degrees(abs(q[0] - p[0])) / (MAX_TILT * 0.8),
                    math.degrees(abs(math.remainder(q[1] - p[1], math.tau))) / (MAX_TURN * 0.8),
                    abs(b[6] - a[6]) / (MAX_ZOOM * 0.8),
                )
                / self.STEP
            )
        total = end - start

        def rate(alpha):
            raw = [max(v, alpha) for v in need]
            half = round(12 / self.STEP)  # smooth the clock over about 24 frames
            sums = [0.0]
            for v in raw:
                sums.append(sums[-1] + v)
            return [
                (sums[min(len(raw), i + half + 1)] - sums[max(0, i - half)])
                / (min(len(raw), i + half + 1) - max(0, i - half))
                for i in range(len(raw))
            ]

        lo, hi = 0.0, 4.0
        for _ in range(40):
            alpha = (lo + hi) / 2
            if sum(rate(alpha)[1:]) * self.STEP > total:
                hi = alpha
            else:
                lo = alpha
        dt = rate(lo)
        clock = [start]
        for v in dt[1:]:
            clock.append(clock[-1] + v * self.STEP)
        scale = total / (clock[-1] - start)
        self.clock = [start + (c - start) * scale for c in clock]
        self.taus = taus
        # Ease the clock itself in and out, so the camera leaves the plan and lands
        # on the hand-over pose with no speed and no acceleration.
        span = end - start
        edge = min(24.0, span / 4)

        def bell(t):
            a = staging.ease(t - start, 0, edge)
            b = staging.ease(end - t, 0, edge)
            return a * b

        ease = [start]
        for t in taus[1:]:
            ease.append(ease[-1] + bell(t - self.STEP / 2) * self.STEP)
        k = span / (ease[-1] - start)
        self.ease = [start + (e - start) * k for e in ease]

    def __call__(self, frame):
        frame = self._lookup(self.ease, self.taus, frame)
        c = self.clock
        if frame <= c[0]:
            return self.track(self.taus[0])
        if frame >= c[-1]:
            return self.track(self.taus[-1])
        lo, hi = 0, len(c) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if c[mid] <= frame:
                lo = mid
            else:
                hi = mid
        u = (frame - c[lo]) / (c[hi] - c[lo])
        return self.track(self.taus[lo] + u * (self.taus[hi] - self.taus[lo]))

    @staticmethod
    def _lookup(xs, eased, frame):
        """Interpolate ``xs`` at ``frame`` on the grid ``eased`` (both ascending)."""
        if frame <= eased[0]:
            return xs[0]
        if frame >= eased[-1]:
            return xs[-1]
        lo, hi = 0, len(eased) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if eased[mid] <= frame:
                lo = mid
            else:
                hi = mid
        u = (frame - eased[lo]) / (eased[hi] - eased[lo])
        return xs[lo] + u * (xs[hi] - xs[lo])


class Track:
    """Keys of (frame, values...) joined per value by one clamped C2 cubic spline.

    Velocity and acceleration are continuous through every key, so the camera never
    stops and restarts between beats; it starts and ends at rest.
    """

    def __init__(self, keys):
        keys = sorted(keys, key=lambda k: k[0])
        self.frames = [k[0] for k in keys]
        self.values = [k[1] for k in keys]
        self.moments = [
            _spline(self.frames, [v[i] for v in self.values]) for i in range(len(self.values[0]))
        ]

    def __call__(self, frame):
        f = self.frames
        if frame <= f[0]:
            return self.values[0]
        if frame >= f[-1]:
            return self.values[-1]
        i = max(j for j in range(len(f) - 1) if f[j] <= frame)
        h = f[i + 1] - f[i]
        u, w = (f[i + 1] - frame) / h, (frame - f[i]) / h
        return tuple(
            m[i] * u**3 * h * h / 6
            + m[i + 1] * w**3 * h * h / 6
            + (a - m[i] * h * h / 6) * u
            + (b - m[i + 1] * h * h / 6) * w
            for m, a, b in zip(self.moments, self.values[i], self.values[i + 1])
        )


# ---------------------------------------------------------------------------
# Beats. A key is (frame, (ex, ey, ez, tx, ty, tz, lens)). Each sequence holds two
# or three beats long enough to read; the spline carries the camera between them.


def _key(frame, eye, target, lens):
    return (frame, (*eye, *target, lens))


def _front_faces(house):
    """Facades the camera can work along, most frontal and longest first."""
    return sorted(house.facades, key=lambda f: (-(f["n"][1] > 0.5), -f["length"]))


def _window_near(house, face, rng):
    windows = [w for w in house.windows if w["face"] is face]
    if not windows:
        return None
    best = max(w["width"] for w in windows)
    return rng.choice([w for w in windows if w["width"] >= best * 0.7])


def _front_room(house):
    rooms = [r for r in house.rooms() if r[2] * r[3] >= 6] or house.rooms()
    return max(rooms, key=lambda r: r[1] + r[3]) if rooms else None


def _adjacent(house, face, end):
    """The facade round the corner at one end of ``face`` (its normal points that way)."""
    (mx, my), (ux, uy) = face["mid"], face["u"]
    half = face["length"] / 2
    cx, cy = mx + ux * half * end, my + uy * half * end
    want = (ux * end, uy * end)
    sides = [f for f in house.facades if f["n"][0] * want[0] + f["n"][1] * want[1] > 0.9]
    if not sides:
        return None
    return min(sides, key=lambda f: math.dist(f["mid"], (cx, cy)) - 0.3 * f["length"])


def convex(house, face, end):
    """True when the end of a facade is an outside corner with open air round it."""
    (mx, my), (nx, ny), (ux, uy) = face["mid"], face["n"], face["u"]
    half = face["length"] / 2 + face["t"] / 2
    cx, cy = mx + ux * half * end, my + uy * half * end
    probes = [(1.2, 0), (1.2, 1.2), (0, 1.2), (2.5, 2.5)]
    return all(
        not house.solid(0, cx + ux * end * a + nx * b, cy + uy * end * a + ny * b, 0.2)
        for a, b in probes
    )


def recessed(house):
    """True when the entrance sits in a niche or under an upper storey: a dark push-in."""
    x, y, _, _ = house.entry
    return any(
        house.solid(i, x + dx, y + 1.4, 0.1)
        for i in range(len(house.levels))
        for dx in (-1.3, 0.0, 1.3)
    )


def _crane(house, frame, side):
    """Up and back off a front corner as the roof closes: roof edge-on, walls in frame."""
    # On the way to the hand-over pose, off to one side, above the eaves.
    half = (house.right - house.left) / 2
    hx, hy, _ = house.handover
    eye = (
        hx + side * (0.5 * half + 1.0),
        house.front + 0.6 * max(4.0, hy - house.front),
        house.height + 3.0,
    )
    aim = (house.cx + side * half * 0.25, house.cy + 0.25 * (house.front - house.rear), house.height * 0.55)
    return _key(frame, eye, aim, 22)


def _has_window(house, face):
    return any(w["face"] is face for w in house.windows)


def seq_facade(house, rng, face_pick):
    """A low travelling look along a facade, then a slow push to one of its windows."""
    # Facades that face the street first (the view turns least on the way down),
    # then the sides; never the back, which would swing the camera round the house.
    faces = [f for f in _front_faces(house) if f["n"][1] > 0.5 and _has_window(house, f)]
    faces = faces or [f for f in _front_faces(house) if f["n"][1] > -0.5 and _has_window(house, f)]
    if not faces:
        return []
    face = faces[face_pick % len(faces)]
    (mx, my), (nx, ny), (ux, uy) = face["mid"], face["n"], face["u"]
    windows = [w for w in house.windows if w["face"] is face]
    if not windows:
        return []
    window = max(windows, key=lambda w: (w["width"], -abs(w["centre"][0] - mx)))
    (wx, wy) = window["centre"]
    # Start at the end of the facade away from the window and travel towards it.
    along = (wx - mx) * ux + (wy - my) * uy
    end = -1 if along > 0 else 1
    half = face["length"] / 2
    z = (window["sill"] + window["head"]) / 2
    room = (wx - nx * 3.0, wy - ny * 3.0, 1.0)
    keys = [
        _key(108, (mx + ux * end * (half + 1.0) + nx * 6.0, my + uy * end * (half + 1.0) + ny * 6.0, 1.7),
             (mx - ux * end * 0.15 * half, my - uy * end * 0.15 * half, 1.2), 20),
        _key(150, (wx + ux * end * 1.6 + nx * 4.2, wy + uy * end * 1.6 + ny * 4.2, z + 0.1),
             (wx, wy, z - 0.1), 21),
        _key(170, (wx + nx * 2.6, wy + ny * 2.6, z), room, 21),
    ]
    side = nx if abs(nx) > 0.5 else (1 if wx >= house.cx else -1)
    keys.append(_crane(house, 224, 1 if side > 0 else -1))
    return keys


def seq_corner(house, rng, face_pick):
    """A slow arc round an outside corner while the courses rise and the plaster climbs."""
    faces = [f for f in _front_faces(house) if f["n"][1] > 0.5] or _front_faces(house)
    face = faces[face_pick % len(faces)]
    ends = [e for e in (-1, 1) if convex(house, face, e)]
    if not ends:
        return []
    end = rng.choice(ends)
    (mx, my), (nx, ny), (ux, uy) = face["mid"], face["n"], face["u"]
    half = face["length"] / 2
    cx, cy = mx + ux * half * end, my + uy * half * end
    keys = []
    for frame, angle, radius, z in ((108, 0.12, 6.6, 1.9), (140, 0.55, 6.0, 1.9), (172, 1.0, 6.2, 2.4)):
        dx = nx * math.cos(angle) + ux * end * math.sin(angle)
        dy = ny * math.cos(angle) + uy * end * math.sin(angle)
        aim = (cx - ux * end * 1.6 - nx * 1.2, cy - uy * end * 1.6 - ny * 1.2, 1.3)
        keys.append(_key(frame, (cx + dx * radius, cy + dy * radius, z), aim, 20))
    side = 1 if (ux * end) > 0 else -1
    keys.append(_crane(house, 226, side))
    return keys


def seq_entrance(house, rng, face_pick):
    """Up the path to the entrance and a long look through the doorway, held short of it."""
    if recessed(house):
        return []
    x, y, w, h = house.entry
    deep = (x, y - 4.5, 1.1)
    side = rng.choice((-1, 1))
    keys = [
        _key(108, (x + side * 1.2, y + 7.5, 1.75), (x, y, 1.25), 21),
        _key(140, (x + side * 0.3, y + 3.4, 1.6), deep, 20),
        _key(160, (x, y + 3.0, 1.6), deep, 20),
        _crane(house, 226, side),
    ]
    return keys


def seq_overhead(house, rng, face_pick):
    """A high oblique drift above the front, looking down into the rooms as floors go in."""
    rooms = house.rooms()
    room = _front_room(house)
    if not rooms or room is None:
        return []
    top = house.height + 3.0 + 1.0 * (len(house.levels) - 1)
    x, y, w, d = rooms[0]
    u, v, p, q = room
    side = rng.choice((-1, 1))
    keys = [
        _key(110, (house.cx - side * 0.25 * house.span, house.front + 4.5, top), (x + w / 2, y + d / 2, 0.3), 20),
        _key(168, (house.cx + side * 0.15 * house.span, house.front + 4.0, top + 0.3), (u + p / 2, v + q / 2, 0.3), 20),
    ]
    keys.append(_crane(house, 226, side))
    return keys


BUILDERS = {
    "facade": seq_facade,
    "entrance": seq_entrance,
    "corner": seq_corner,
    "overhead": seq_overhead,
}
STRONG = ("corner", "facade")


# ---------------------------------------------------------------------------


def _plan_shot(orbit, frame):
    """The classic plan shot, from closer with a wider lens: the same flat frame."""
    shot = orbit(frame)
    k = TOP_LENS / shot.lens
    eye = (shot.eye[0], shot.eye[1], shot.eye[2] * k)
    return shot._replace(eye=eye, lens=TOP_LENS, focus=shot.focus * k)


def _keys(house, name, seed, orbit):
    rng = random.Random(seed)
    face_pick = rng.randrange(1 << 16)
    end = orbit(timing.GARDEN_END)
    house.handover = end.eye
    keys = BUILDERS[name](house, rng, face_pick)
    if not keys:
        return None
    start = _plan_shot(orbit, START)
    keys.insert(0, _key(START, start.eye, _target(start), start.lens))
    keys.append(_key(timing.GARDEN_END, end.eye, _target(end), end.lens))
    # Each key carries its heading, unwound along the move, so a near-vertical
    # view turns smoothly instead of snapping to whatever its tiny offset says.
    yaw = start.yaw
    out = []
    for frame, values in keys:
        eye, aim = values[:3], values[3:6]
        if frame > START and math.hypot(aim[0] - eye[0], aim[1] - eye[1]) > 0.05:
            yaw += math.remainder(_angles(eye, aim)[1] - yaw, math.tau)
        out.append((frame, (*values, yaw)))
    return out


def _orient(values):
    """Pitch and yaw for one track value: aim at the target, but keep the keyed
    heading while the view is near vertical, so a top view rotates smoothly."""
    eye, aim, keyed = values[:3], values[3:6], values[7]
    pitch, heading = _angles(eye, aim)
    w = staging.ease(pitch, math.radians(10), math.radians(75))
    return pitch, keyed + math.remainder(heading - keyed, math.tau) * w


def _sample(track, frame):
    ex, ey, ez, tx, ty, tz, lens, yaw = track(frame)
    return (ex, ey, ez), (tx, ty, tz), lens, yaw


def pose(track, orbit, frame):
    """(eye, pitch, yaw, lens, focus) of the choreographed camera at a frame.

    The heading aims at the target, but while the view is near vertical it follows
    the keyed heading instead, so a top view rotates smoothly. A camera that has
    circled the house may end a whole turn away from the classic yaw: the same
    orientation, so the hand-over frame still matches.
    """
    values = track(frame)
    eye, aim, lens = values[:3], values[3:6], values[6]
    pitch, yaw = _orient(values)
    return eye, pitch, yaw, lens, max(0.6, math.dist(eye, aim))


def collision(house, track, orbit):
    """First (frame, eye) where the camera would be inside a standing wall, or None."""
    for frame in range(START, timing.GARDEN_END + 1):
        for sub in (0.0, 0.25, 0.5, 0.75):
            eye = _sample(track, frame + sub)[0]
            if not house.clear(math.floor(frame + sub), eye):
                return frame + sub, eye
    return None


def roughness(track, orbit):
    """Peak eye speed (m/frame), yaw and pitch rate (degrees/frame) and lens rate."""
    speed = turn = tilt = zoom = 0.0
    last = pose(track, orbit, START)
    for frame in range(START + 1, timing.GARDEN_END + 1):
        now = pose(track, orbit, frame)
        speed = max(speed, math.dist(now[0], last[0]))
        tilt = max(tilt, math.degrees(abs(now[1] - last[1])))
        turn = max(turn, math.degrees(abs(math.remainder(now[2] - last[2], math.tau))))
        zoom = max(zoom, abs(now[3] - last[3]))
        last = now
    return speed, turn, tilt, zoom


def calm(track, orbit):
    speed, turn, tilt, zoom = roughness(track, orbit)
    return speed <= MAX_SPEED and turn <= MAX_TURN and tilt <= MAX_TILT and zoom <= MAX_ZOOM


def _build(house, name, seed, orbit):
    keys = _keys(house, name, seed, orbit)
    if keys is None:
        return None
    track = Retimed(Track(keys), START, timing.GARDEN_END, MAX_SPEED * 0.8)
    if collision(house, track, orbit) or not calm(track, orbit):
        return None
    return track


def plan_track(plan, entry, height, orbit):
    """(name, track) for a front-entry plan, or (None, None) to keep the classic camera.

    The requested or plan-derived sequence is tried first with a few variations;
    then the strong sequences, and the overhead drift last.
    """
    house = House(plan, entry, height)
    if not house.facades:
        return None, None
    name, seed = choice(plan)
    # auto falls back among the outside views; an explicit entrance keeps its turn.
    order = [name] + [n for n in (*STRONG, "overhead") if n != name]
    for candidate in order:
        for attempt in range(6):
            track = _build(house, candidate, seed + attempt * 7919, orbit)
            if track is not None:
                return candidate, track
    return None, None


def shots(plan, entry, height, orbit, Shot):
    """Yield the opening for frames 1..GARDEN_END; frame GARDEN_END is the classic pose."""
    name, track = plan_track(plan, entry, height, orbit)
    for frame in range(1, timing.GARDEN_END + 1):
        if track is None or frame == timing.GARDEN_END:
            yield orbit(frame)
        elif frame <= START:
            yield _plan_shot(orbit, frame)
        else:
            yield Shot(*pose(track, orbit, frame), orbit(frame).aperture)
