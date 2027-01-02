"""Light of the film: sun, sky, room lamps and exposure, all in one place.

Pure standard library; ``blend_film`` sets it up in Blender.
"""

import math

# Bearings are plan bearings: 0 up the sheet (-y, the back), 90 right, 180 the front (+y).
# The canonical plan always has its entrance on the front.
#
# Common light of every film. ``elevation``, ``power`` and ``color`` are the sun's, ``sky``
# the strength of the photographed sky, ``tint`` and ``depth`` its colour and saturation,
# ``exposure`` the camera's and ``lamps`` the room lamps against their usual strength.
# The sun stands to the left of the front: the front is raked, the left side is full.
OUTSIDE = dict(
    bearing=247, elevation=22, power=8.0, color=(1.0, 0.74, 0.47),
    sky=1.0, tint=(1.0, 1.0, 1.0), depth=1.2, exposure=0.95, lamps=0.6,
)
INSIDE = dict(
    elevation=27, power=2.6, color=(1.0, 0.90, 0.76),
    sky=1.3, tint=(1.0, 1.0, 1.0), depth=1.0, exposure=1.35, lamps=1.6,
)
# What each garden changes, outside and inside. A garden that is not here has the common light.
GARDENS = {
    # Open summer air by the sea: a higher, whiter sun and a deep blue sky.
    "ege": dict(elevation=30, color=(1.0, 0.83, 0.60), tint=(0.88, 1.0, 1.16), depth=1.7),
    # A clear July day over the rows.
    "lavanta": dict(elevation=33, color=(1.0, 0.85, 0.63), tint=(0.86, 1.0, 1.20), depth=1.9),
    # Thin mist: soft sun, pale sky.
    "japon": dict(elevation=25, power=5.4, color=(1.0, 0.83, 0.64), sky=1.3, depth=0.75),
    # Cold clear mountain air.
    "alpin": dict(elevation=27, color=(1.0, 0.88, 0.74), tint=(0.82, 0.96, 1.20), depth=1.7),
    # Hard desert sun, little light from the sky, warm dust on the horizon.
    "vaha": dict(
        elevation=36, power=10.5, color=(1.0, 0.68, 0.36), sky=0.7, tint=(1.10, 1.0, 0.86), depth=1.6
    ),
    # Low gold.
    "sonbahar": dict(elevation=14, power=9.0, color=(1.0, 0.60, 0.29), tint=(1.28, 0.98, 0.68), depth=1.3),
    "kir": dict(elevation=29, color=(1.0, 0.82, 0.57), tint=(0.92, 1.0, 1.10), depth=1.5),
    "modern": dict(elevation=25, color=(1.0, 0.82, 0.62), depth=1.05),
    # Under the trees: less sun, greener light.
    "koru": dict(elevation=30, power=6.0, color=(1.0, 0.82, 0.56), sky=1.25, tint=(0.96, 1.02, 0.95)),
}
# What the chosen time of day (look.light) changes; it wins over the garden. ``target`` is
# the brightness a room is brought to, for the times that must stay dark.
TIMES = {
    "day": {},
    "morning": dict(elevation=13, color=(1.0, 0.84, 0.66), tint=(0.92, 0.99, 1.10), depth=1.1),
    "golden": dict(elevation=9, color=(1.0, 0.56, 0.26), tint=(1.28, 0.95, 0.70), depth=1.3),
    "dusk": dict(
        power=0.0, sky=0.95, tint=(1.12, 0.90, 0.90), depth=1.2, exposure=2.6, lamps=1.1, target=0.64,
    ),
    "night": dict(
        elevation=35, power=0.16, color=(0.55, 0.70, 1.0), sky=0.05, tint=(0.40, 0.60, 1.20),
        depth=1.4, exposure=2.4, lamps=1.2, target=0.50,
    ),
}
# Bearing of the brightest cloud.
SKY_BEARING = 232
# The bright end of a room (this quantile of its pixels) is brought to ``target``. Only the
# brightest ``1 - peak`` of a picture may pass ``limit``: above it a white wall or a pale sofa
# loses its texture. Outside (``out_``) a whole facade can be white, so it stays lower.
METER = dict(
    quantile=0.85, target=0.80, peak=0.975, limit=0.84, out_peak=0.93, out_limit=0.79,
    gain=4.0, step=1.5, low=-1.5, high=2.5,
)
# Above this lift over the day exposure, deep shade gets noisy. Add window light instead.
DAY_STOPS = 2.8
# Keep the median within two stops of the bright end, even across a wide sun patch.
ROOM_RANGE = 4.0
# A garden behind glass fills the bright end by itself, and the room stays dark.
# Window light lifts the room's middle to this share of the bright end.
ROOM_FILL = 1 / 2.0
# Scene-linear greys for the PNG meter targets, from Blender 4.5's AgX High Contrast
# neutral ramp (sRGB display). The final PNG checks the coloured highlights too.
LINEAR_TARGET = {0.50: 0.204, 0.64: 0.337, 0.80: 0.722}

# An outside setup with less than this share of its walls in the sun counts as shaded. A
# side wall in shadow has the garden beside it in shadow too: a dark third of the picture.
SHADED = 0.55


def scene_light(plan, inside):
    """The light of a plan's film: the common light, its garden's, then its time of day."""
    time = (plan.get("look") or {}).get("light") or "day"
    out = dict(INSIDE if inside else OUTSIDE)
    out.update(GARDENS.get(plan.get("environment", "avlu"), {}))
    out.update(TIMES[time])
    if inside:
        # The stronger facade sun clips nearby furniture at the room exposure.
        out["power"] = min(out["power"], INSIDE["power"])
        # A low sun would only reach the far wall; rooms keep it above the furniture.
        out["elevation"] = max(20, min(34, out["elevation"]))
    return out


def indoors(depth):
    """How far the eye has got used to the house, 0 to 1; ``depth`` is metres behind the front door."""
    u = max(0.0, min(1.0, (depth + 1.3) / 2.0))
    return u * u * (3 - 2 * u)


def box(level):
    """(left, back, right, front) of the walls' centre lines."""
    walls = level["walls"]
    xs = [v for w in walls for v in (w[0], w[2])]
    ys = [v for w in walls for v in (w[1], w[3])]
    return min(xs), min(ys), max(xs), max(ys)


CURTAINED = ("living", "bedroom", "dining", "study", "play")
# Windows with less wall than this between them, in metres, share one pair of curtains.
ROW_GAP = 0.6


def curtain_rows(level, wall):
    """Where the curtains of a wall hang: (middle, width) along it for each row of windows.

    Windows that stand close together in one room are one row. The keys are the indexes, in
    ``level["openings"]``, of the first window of each row."""
    x, y, u, v, thickness = level["walls"][wall]
    length = math.hypot(u - x, v - y)
    rows, last = {}, None
    if length < 1e-6:
        return rows
    along, across = ((u - x) / length, (v - y) / length), thickness / 2 + 0.25
    openings = [(o["offset"], i) for i, o in enumerate(level.get("openings", []))
                if o["wall"] == wall and o["kind"] == "window"]
    for offset, i in sorted(openings):
        room = None
        for side in (-across, across):
            px = x + along[0] * offset + along[1] * side
            py = y + along[1] * offset - along[0] * side
            room = room or next(
                ((r["kind"], r["name"]) for r in level["rooms"] for a, b, w, d in [r["rect"]]
                 if r["kind"] in CURTAINED and a <= px <= a + w and b <= py <= b + d), None)
        low, high = (offset + s * level["openings"][i]["width"] / 2 for s in (-1, 1))
        if room is None:
            last = None
            continue
        if last and last[1] == room and low - last[3] <= ROW_GAP:
            last = last[0], room, last[2], high
        else:
            last = i, room, low, high
        rows[last[0]] = round((last[2] + last[3]) / 2, 6), round(last[3] - last[2], 6)
    return rows


def outer_windows(level, rects):
    """(width, bearing) of the outside windows and glazed doors of a room given by its rectangles."""
    left, back, right, front = box(level)
    interior = [r["rect"] for r in level["rooms"] if r["kind"] not in ("terrace", "balcony")]

    def indoors(x, y):
        return any(a <= x <= a + w and b <= y <= b + d for a, b, w, d in interior)

    out = []
    for k, o in enumerate(level["openings"]):
        if o["kind"] != "window" and k not in level.get("glass", ()):
            continue
        x, y, u, v, thickness = level["walls"][o["wall"]]
        length = math.hypot(u - x, v - y)
        if length < 1e-6:
            continue
        px, py = x + (u - x) * o["offset"] / length, y + (v - y) * o["offset"] / length
        nx, ny = (v - y) / length, -(u - x) / length
        reach = thickness / 2 + 0.25
        for sign in (1, -1):
            inside = (px - nx * sign * reach, py - ny * sign * reach)
            outside = (px + nx * sign * reach, py + ny * sign * reach)
            if indoors(*outside) or not indoors(*inside):
                continue
            if any(a - 0.1 <= inside[0] <= a + w + 0.1 and b - 0.1 <= inside[1] <= b + d + 0.1
                   for a, b, w, d in rects):
                out.append((o["width"], math.degrees(math.atan2(nx * sign, -ny * sign)) % 360))
    return out


def room_sun(level, room, yaw):
    """Bearing the sun shines from in a room setup, or None when it has no outside window.

    The sun comes through a wide window that the camera sees at an angle, and slants to
    the side away from the lens so its patches lie across the floor in view. ``yaw`` is
    the heading of the camera (0 towards the back, 90 to the right).
    """
    name, kind = level["rooms"][room]["name"], level["rooms"][room]["kind"]
    rects = [r["rect"] for r in level["rooms"] if r["name"] == name and r["kind"] == kind]
    best = None
    for width, bearing in outer_windows(level, rects):
        facing = math.cos(math.radians(bearing - yaw))
        score = width * (1.2 - abs(facing - 0.25))
        if best is None or score > best[0]:
            slant = -28 if math.cos(math.radians(bearing + 28 - yaw)) > facing else 28
            best = (score, (bearing + slant) % 360)
    return None if best is None else best[1]


def _between(walls, a, b):
    """Whether a wall stands on the straight line between two plan points."""

    def side(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    for x, y, u, v, *_ in walls:
        c, d = (x, y), (u, v)
        if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
            return True
    return False


def sunlit(level, eye, yaw, lens, bearing, elevation):
    """Share of the ground storey's outer walls in the picture that the sun reaches.

    ``eye`` is a plan point outside, ``yaw`` the heading of the camera. 1 when no wall is
    in the picture."""
    walls = level["walls"]
    rooms = [r["rect"] for r in level["rooms"] if r["kind"] not in ("terrace", "balcony")]
    turn, half = math.radians(bearing), math.atan(18 / lens)
    sun = math.sin(turn), -math.cos(turn)
    # A wall shades the middle of another one up to this distance.
    reach = level["height"] / 2 / math.tan(math.radians(elevation))
    seen = lit = 0
    for x, y, u, v, thickness in walls:
        length = math.hypot(u - x, v - y)
        for k in range(int(length / 0.5)):
            t = (k + 0.5) * 0.5 / length
            px, py = x + (u - x) * t, y + (v - y) * t
            for sign in (1, -1):
                nx, ny = sign * (v - y) / length, -sign * (u - x) / length
                out = thickness / 2 + 0.1
                point = px + nx * out, py + ny * out
                dx, dy = eye[0] - point[0], eye[1] - point[1]
                aside = math.atan2(-dx, dy) - math.radians(yaw)
                if nx * dx + ny * dy <= 0 or abs(math.remainder(aside, 2 * math.pi)) > half:
                    continue
                if any(a <= point[0] <= a + w and b <= point[1] <= b + d for a, b, w, d in rooms):
                    continue
                if _between(walls, point, eye):
                    continue
                seen += 1
                far = point[0] + sun[0] * reach, point[1] + sun[1] * reach
                lit += nx * sun[0] + ny * sun[1] > 0.1 and not _between(walls, point, far)
    return lit / seen if seen else 1.0


def sun_side(level, eye, yaw, lens, light, side):
    """The side of the front the sun stands on in an outside setup: 1 left, -1 right.

    That is the film's own ``side``, unless the walls in the picture lie in their own
    shadow there and the sun from the other side reaches them."""

    def share(way):
        bearing = light["bearing"] if way > 0 else 360 - light["bearing"]
        return sunlit(level, eye, yaw, lens, bearing, light["elevation"])

    own = share(side)
    return -side if own < SHADED and share(-side) > own + 0.25 else side


def _quantile(ordered, fraction):
    return ordered[min(len(ordered) - 1, int(len(ordered) * fraction))]


def _panel_share(base, panels, floor, fraction):
    # Pixels change rank as the panels come up. The brightest reach the floor
    # first, so the required shares rank in reverse order of brightness.
    shares = []
    for value, fill in zip(base, panels, strict=True):
        if value >= floor:
            shares.append(0.0)
        elif fill > 0:
            shares.append((floor - value) / fill)
        else:
            shares.append(math.inf)
    shares.sort(reverse=True)
    return _quantile(shares, fraction)


def room_balance(base, panels, light):
    """Window share and stops over the preset, from two aligned linear luminance lists.

    For fixed lighting (windowless rooms and evening presets), pass the lit picture
    and None. A share of one keeps those lamps at their preset strengths.
    """
    target = LINEAR_TARGET[light.get("target", METER["target"])] / light["exposure"]
    high = METER["high"] if "target" in light else DAY_STOPS

    ordered = sorted(base)
    bright = _quantile(ordered, METER["quantile"])
    brightness = min(bright, ROOM_RANGE * _quantile(ordered, 0.5))
    needed = target / 2 ** high
    if panels is not None and brightness < needed:
        bright_share = _panel_share(base, panels, needed, METER["quantile"])
        middle_share = _panel_share(base, panels, needed * ROOM_FILL, 0.5)
        return min(1.0, max(bright_share, middle_share)), high

    stops = math.log2(target / brightness) if brightness > 0 else high
    stops = max(METER["low"], min(high, stops))
    if panels is None:
        return 1.0, stops
    return min(1.0, _panel_share(base, panels, ROOM_FILL * target / 2 ** stops, 0.5)), stops


def meter(values, exposure, target=METER["target"]):
    """Next exposure (stops) from the brightness of a small test picture.

    With ``target`` None only the burnt share is corrected, never the brightness."""
    ordered = sorted(values)

    peak, limit = ("out_peak", "out_limit") if target is None else ("peak", "limit")
    over = (METER[limit] - _quantile(ordered, METER[peak])) * METER["gain"]
    aim = 0.0 if target is None else (target - _quantile(ordered, METER["quantile"])) * METER["gain"]
    step = min(over, aim)
    step = max(-METER["step"], min(METER["step"], step))
    return max(METER["low"], min(METER["high"], exposure + step))
