"""Film styles: one switch that dresses the edited film like a finished promotional film.

A plan opts in with the top-level key ``"film": "tasev"``. Only the edited film
(``--edit``) reads it; every other output, and every plan without the key, renders as
before. The style is made for one-storey houses with straight walls and a pitched tile
roof (``suitable`` tells whether a plan fits). Everything it adds is derived from the
plan: no coordinate, room or window of a particular house is written here.

Pure standard library.
"""

import json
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


# Samples per pixel of the final film: adaptive sampling and denoising hide the rest, and
# the photographed sky costs more per sample than the plain one.
SAMPLES = 28
# Steeper views keep their tilt; shifting the lens that far would stretch the picture.
UPRIGHT = 14.0
