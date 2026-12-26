"""The finished edited film, and the ready-made choices that come with it.

Every edited film (``--edit``) is finished: its own shot list, light, colour, titles and
music, whatever the facade, garden, furniture and number of storeys. ``"film": "sade"`` on
the plan asks for the plain film of before. ``"film": "tasev"`` marks a plan whose choices
came from the ready-made stone house; it renders like any other finished film. No other
output reads the key.

Pure standard library.
"""

import json
import statistics
from pathlib import Path

from planfilm.building import doors, footprint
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
        # A set that furnishes whole rooms, used when it and all its models are on this computer.
        "full": "tasev",
    },
}
# The garden's parts as the owner switches them; "pool" is site.pool, the others site.without.
GARDEN = {
    "pool": ("Havuz", ("pool", "float")),
    "rest": ("Dinlenme köşesi", ("loungers", "parasol", "swing")),
    "dining": ("Yemek köşesi", ("dining", "pergola", "oven")),
    "plants": ("Çiçek ve saksılar", ("pots", "flowers", "palms")),
    "lights": ("Bahçe ışıkları", ("lights",)),
    "pets": ("Köpek ve kedi", ("dog", "cat")),
    "decor": ("Süs eşyaları", ("bicycle", "barrow", "boots")),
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


def pack(style):
    """Furniture set of a ready-made choice on this computer."""
    preset = PRESETS[style]
    name = preset.get("full")
    try:
        if name in packs.available():
            slots = packs.load({"pack": name})["slots"].values()
            if len(packs.full({"pack": name}) or ()) == len({n for names in slots for n in names}) > 0:
                return name
    except (OSError, ValueError):
        pass  # a broken set of one's own never stops the ready-made film
    return preset["pack"]


def enabled(plan):
    """True when the plan's edited film is the finished one."""
    return clean((plan or {}).get(KEY)) != PLAIN


def complete(plan):
    """The plan with a value for every film choice its owner left open."""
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
    return out


def settled(plan):
    """The plan to check and to save: ``dress`` without the pieces of a set that lays whole
    rooms. Those exist only in the film; the saved plan keeps the owner's furniture."""
    out = complete(plan)
    return out if enabled(plan) and packs.full(out) else dress(plan)


def dress(plan):
    """The plan as its edited film is made: what the owner left open gets a value.

    A plain film and a plan that already says everything come back unchanged."""
    out = complete(plan)
    if not enabled(plan):
        return out
    records = packs.full(out)
    if records:
        # The rooms, their walls and the garden are laid in the frame they are built in:
        # the front door towards the street, on whichever side the drawing has it.
        out = arrange.dress(orient.canonical(out)[0], records)
        # Open door leaves are in the way of a camera like any wall.
        out["floors"] = [
            {**level, "leaves": leaves}
            for level, leaves in zip(out["floors"], doors.standing(out))
        ]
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
    if "pack" not in out:
        out["pack"] = pack(style)
    # The garden has its pool unless the plan says otherwise.
    out["site"] = {"pool": True, **(plan.get("site") or {})}
    return out


# ---------------------------------------------------------------------------
# Sizes of the edited film and how long one takes. Seconds per frame of a whole film with an
# RTX 4060 Ti, calculated from frames of every second shot of the sample house, plus the
# start, the grading and the joining. The slower of two furniture sets counts. Every film
# made on this computer replaces the number of its size (local/film-speed.json).

# Samples per pixel of the final film: adaptive sampling and denoising hide the rest, and
# the photographed sky costs more per sample than the plain one.
SAMPLES = 28
# {size: (width, samples)}. "draft" (540p) and "final" (1080p) are the older names; saved
# films, the command line and agents keep using them.
SIZES = {"360p": (640, 12), "720p": (1280, SAMPLES), "1080p": (1920, SAMPLES), "4k": (3840, SAMPLES)}
SPEED = {"draft": 1.9, "final": 5.4, "360p": 1.8, "720p": 3.2, "1080p": 5.4, "4k": 17.8}
SPEED_FILE = Path(__file__).resolve().parent.parent / "local" / "film-speed.json"
# Where a number comes from: a film of this size made here, a film of another size made
# here, or the card named above.
HERE, SCALED, CARD = "here", "scaled", "card"


def speeds(path=None):
    """{size: (seconds per frame, HERE, SCALED or CARD)}"""
    try:
        own = json.loads(Path(path or SPEED_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        own = {}
    own = own if isinstance(own, dict) else {}
    own = {q: v for q, v in own.items() if q in SPEED and type(v) in (int, float) and 0.05 < v < 600}
    # A slower or faster computer is so at every size.
    ratio = statistics.median(v / SPEED[q] for q, v in own.items()) if own else 1
    return {
        q: (own[q], HERE) if q in own else (round(usual * ratio, 3), SCALED if own else CARD)
        for q, usual in SPEED.items()
    }


def note_speed(quality, seconds, frames, path=None):
    """Remember how long a finished film took on this computer. Never fails a film."""
    path = Path(path or SPEED_FILE)
    if quality not in SPEED or frames < 48:
        return
    try:
        own = {k: v for k, (v, basis) in speeds(path).items() if basis == HERE}
        own[quality] = round(seconds / frames, 3)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(own) + "\n", encoding="utf-8")
    except OSError:
        pass


def estimate(frames, table):
    """{size: {minutes, basis, measured}} of a film; ``measured`` is a film of this size made here."""
    return {
        q: dict(minutes=max(1, round(frames * s / 60)), basis=basis, measured=basis == HERE)
        for q, (s, basis) in table.items()
    }
