"""Film styles: one switch that dresses the edited film like a finished promotional film.

A plan opts in with the top-level key ``"film": "tasev"``. Only the edited film
(``--edit``) reads it; every other output, and every plan without the key, renders as
before. The style is made for one-storey houses with straight walls and a pitched tile
roof (``suitable`` tells whether a plan fits). Everything it adds is derived from the
plan: no coordinate, room or window of a particular house is written here.

Pure standard library. Blender imports this file by path.
"""

import json
import math
from pathlib import Path

KEY = "film"
CHOICES = {
    "tasev": (
        "Taş ev filmi",
        "Taş duvarlı, kiremit çatılı bahçeli ev. Yandan vuran sıcak güneş, "
        "aydınlık odalar ve dikey çizgileri düz bir kamera.",
    ),
}
# What choosing the style sets on the plan. Existing room and furniture data is untouched.
PRESETS = {
    "tasev": {
        "look": {"floor": "oak", "walls": "white", "light": "day", "facade": "ege"},
        "opening": "staged",
        # Its models come with film_pack; without them the pieces are drawn by code.
        "pack": "akdeniz",
    },
}


def clean(value):
    """Return the style id, or None when the plan has no style. ValueError when unknown."""
    if value is None:
        return None
    if not isinstance(value, str) or value not in CHOICES:
        raise ValueError("Film tarzı geçersiz. Seçenekler: " + ", ".join(CHOICES) + ".")
    return value


def enabled(plan):
    return clean((plan or {}).get(KEY)) is not None


def suitable(plan):
    """Why the style does not fit this plan (Turkish), or None when it does."""
    floors = plan.get("floors") or []
    if len(floors) != 1:
        return "Taş ev filmi tek katlı evler için hazırlandı."
    walls = floors[0].get("walls") or []
    if len(walls) < 4:
        return "Taş ev filmi için evin duvarları gerekli."
    if any(abs(u - x) > 0.02 and abs(v - y) > 0.02 for x, y, u, v, _ in walls):
        return "Taş ev filmi eğik duvarlı evlerde henüz çalışmıyor."
    return None


def apply(plan, style="tasev"):
    """A copy of the plan with the style and its look. The plan itself is not changed."""
    clean(style)
    out = dict(plan)
    preset = PRESETS[style]
    out["look"] = {**(plan.get("look") or {}), **preset["look"]}
    out["opening"] = preset["opening"]
    out.setdefault("pack", preset["pack"])
    # The garden has its pool unless the plan says otherwise.
    out["site"] = {"pool": True, **(plan.get("site") or {})}
    out[KEY] = style
    return out


# ---------------------------------------------------------------------------
# How long a film takes. Seconds per frame measured with an RTX 4060 Ti; every film made on
# this computer replaces them with its own (local/film-speed.json).

SPEED = {"draft": 1.9, "final": 7.0}
SPEED_FILE = Path(__file__).resolve().parent.parent / "local" / "film-speed.json"


def speeds(path=None):
    """{quality: (seconds per frame, measured on this computer)}"""
    try:
        own = json.loads(Path(path or SPEED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        own = {}
    out = {}
    for quality, usual in SPEED.items():
        value = own.get(quality) if isinstance(own, dict) else None
        good = type(value) in (int, float) and 0.05 < value < 600
        out[quality] = (value, True) if good else (usual, False)
    return out


def note_speed(quality, seconds, frames, path=None):
    """Remember how long a finished film took on this computer. Never fails a film."""
    path = Path(path or SPEED_FILE)
    if quality not in SPEED or frames < 48:
        return
    try:
        own = {k: v for k, (v, mine) in speeds(path).items() if mine}
        own[quality] = round(seconds / frames, 3)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(own) + "\n", encoding="utf-8")
    except OSError:
        pass


def estimate(frames, table):
    """{quality: {minutes, measured}} of a film."""
    return {q: dict(minutes=max(1, round(frames * s / 60)), measured=mine) for q, (s, mine) in table.items()}


# ---------------------------------------------------------------------------
# Light. Bearings are plan bearings: 0 up the sheet (-y, the back), 90 right, 180 the
# front (+y). The canonical plan always has its entrance on the front.

# Sun over the front lawn: bearing, elevation, strength, colour, sky strength, exposure.
OUTSIDE = dict(bearing=225, elevation=19, power=8.0, color=(1.0, 0.70, 0.42), sky=0.9, exposure=0.95)
INSIDE = dict(elevation=28, power=9.0, color=(1.0, 0.86, 0.68), sky=1.3, exposure=1.35)
SKY_BEARING = 232
# Samples per pixel of the final film: adaptive sampling and denoising hide the rest, and
# the photographed sky costs more per sample than the plain one.
SAMPLES = 28
# Built-in room lamps against their usual strength: the sun does the work.
LAMPS = 0.6
# The bright end of a room (this quantile of its pixels) is brought to this level.
METER = dict(quantile=0.85, target=0.80, gain=4.0, step=1.5, low=-1.5, high=2.5)
# Steeper views keep their tilt; shifting the lens that far would stretch the picture.
UPRIGHT = 14.0


def box(level):
    """(left, back, right, front) of the walls' centre lines."""
    walls = level["walls"]
    xs = [v for w in walls for v in (w[0], w[2])]
    ys = [v for w in walls for v in (w[1], w[3])]
    return min(xs), min(ys), max(xs), max(ys)


def outer_windows(level, rects):
    """(width, bearing) of the outside windows of a room given by its rectangles."""
    left, back, right, front = box(level)
    interior = [r["rect"] for r in level["rooms"] if r["kind"] not in ("terrace", "balcony")]

    def indoors(x, y):
        return any(a <= x <= a + w and b <= y <= b + d for a, b, w, d in interior)

    out = []
    for o in level["openings"]:
        if o["kind"] != "window":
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


def meter(values, exposure):
    """Next exposure (stops) of a room from the brightness of a small test picture."""
    ordered = sorted(values)
    level = ordered[min(len(ordered) - 1, int(len(ordered) * METER["quantile"]))]
    step = max(-METER["step"], min(METER["step"], (METER["target"] - level) * METER["gain"]))
    return max(METER["low"], min(METER["high"], exposure + step)), level
