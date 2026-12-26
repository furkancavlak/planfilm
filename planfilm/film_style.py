"""The finished edited film, and the ready-made choices that come with it.

Every edited film (``--edit``) is finished: its own shot list, light, colour, titles and
music, whatever the facade, garden, furniture and number of storeys. ``"film": "sade"`` on
the plan asks for the plain film of before. ``"film": "tasev"`` marks a plan whose choices
came from the ready-made stone house; it renders like any other finished film. No other
output reads the key.

Pure standard library.
"""

import json
from pathlib import Path

from planfilm.building import footprint
from planfilm.furniture import arrange, packs, styling
from planfilm.landscape import yard
from planfilm.shared import orient

KEY = "film"
PLAIN = "sade"
CHOICES = {
    "tasev": (
        "Taş ev",
        "Hazır seçim: taş duvar, kiremit çatı, havuzlu bahçe ve sıcak renkli Akdeniz mobilyaları.",
    ),
    PLAIN: ("Sade film", "Eski görünüm: hazır ışık, renk, yazı ve müzik eklenmez."),
}
# What a ready-made choice sets on the plan. Existing room and furniture data is untouched.
PRESETS = {
    "tasev": {
        "look": {"floor": "oak", "walls": "white", "light": "day", "facade": "ege"},
        "opening": "staged",
        # Its models come with film_pack; without them the pieces are drawn by code.
        "pack": "akdeniz",
    },
}
# Gardens that are laid out for the house when the furniture set has garden pieces.
YARDS = ("avlu", "ege", "lavanta")
# Outside of a house whose owner chose none: a bare box would spoil the film.
FACADE = "modern"
# Furniture of a house whose owner chose neither a pack nor a furnishing style.
PACKS = {"modern": "iskandinav", "ege": "akdeniz", "bodrum": "akdeniz", "iskandinav": "endustriyel"}


def clean(value):
    """Return the film id, or None when the plan has none. ValueError when unknown."""
    if value is None:
        return None
    if not isinstance(value, str) or value not in CHOICES:
        raise ValueError("Film seçimi geçersiz. Seçenekler: " + ", ".join(CHOICES) + ".")
    return value


def enabled(plan):
    """True when the plan's edited film is the finished one."""
    return clean((plan or {}).get(KEY)) != PLAIN


def dress(plan):
    """The plan as its edited film is made: what the owner left open gets a value.

    A plain film and a plan that already says everything come back unchanged."""
    if not enabled(plan):
        return plan
    out = dict(plan)
    out.setdefault("opening", "staged")
    out["look"] = {"facade": FACADE, **(out.get("look") or {})}
    if "pack" not in out and "furnishing" not in out:
        out["pack"] = PACKS[out["look"]["facade"]]
    # An upper space that only lacks its name is part of the house, not a gap in it.
    floors = list(out.get("floors") or [])
    for i, level in enumerate(floors[1:], 1):
        spaces = footprint.unnamed(level)
        if spaces:
            floors[i] = {**level, "rooms": [*level["rooms"], *(
                {"name": "Adsız alan", "kind": "other", "rect": [round(v, 4) for v in rect]} for rect in spaces
            )]}
            out["floors"] = floors
    records = packs.full(out)
    if records:
        # The rooms, their walls and the garden are laid in the frame they are built in:
        # the front door towards the street, on whichever side the drawing has it.
        out = arrange.dress(orient.canonical(out)[0], records)
        garden = yard.lay(out, records) if out.get("environment", "avlu") in YARDS else None
        return {**out, "yard": garden} if garden else out
    # Seating groups get the rug and the armchair a finished room has.
    full = [styling.fill(level) for level in out.get("floors") or []]
    if any(a is not b for a, b in zip(full, out.get("floors") or [])):
        out["floors"] = full
    return out


def apply(plan, style="tasev"):
    """A copy of the plan with a ready-made choice. The plan itself is not changed."""
    clean(style)
    out = {**plan, KEY: style}
    preset = PRESETS.get(style)
    if preset is None:
        return out
    out["look"] = {**(plan.get("look") or {}), **preset["look"]}
    out["opening"] = preset["opening"]
    out.setdefault("pack", preset["pack"])
    # The garden has its pool unless the plan says otherwise.
    out["site"] = {"pool": True, **(plan.get("site") or {})}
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
