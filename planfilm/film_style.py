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

from planfilm.building import doors, facades, footprint, windows
from planfilm.furniture import arrange, packs, styling
from planfilm.landscape import yard
from planfilm.materials import looks
from planfilm.shared import orient

KEY = "film"
PLAIN = "sade"
CHOICES = {
    "tasev": (
        "Taş ev",
        "Hazır seçim: taş duvar, kiremit çatı, havuzlu bahçe ve sıcak renkli Akdeniz mobilyaları.",
    ),
    "villa": (
        "Lüks villa",
        "Hazır seçim: geniş saçaklar, taş ve ahşap cephe, büyük camlar, havuzlu bahçe ve sıcak iç mekân.",
    ),
    "tasvilla": (
        "Taş villa",
        "Hazır seçim: kireç beyazı duvarlar, kaba taş giriş, kemerli gölgelik, havuz ve açık renk iç mekân.",
    ),
    "japon": (
        "Japon esintili villa",
        "Hazır seçim: derin saçaklı koyu çatı, ahşap çıtalar, koyu taş, havuz ve sakin tonlu iç mekân.",
    ),
    "ciftlik": (
        "Modern çiftlik evi",
        "Hazır seçim: beyaz ahşap duvarlar, siyah metal çatı, direkli veranda ve sıcak iç mekân.",
    ),
    "beton": (
        "Beton villa",
        "Hazır seçim: brüt beton, geniş saçaklar, koyu taş, sıcak ahşap, havuz ve ceviz zemin.",
    ),
    "konak": (
        "Klasik konak",
        "Hazır seçim: kesme taş cephe, sütunlu giriş, arduvaz çatı, havuz ve aydınlık iç mekân.",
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
    "villa": {
        "look": {"floor": "oak", "walls": "white", "light": "day", "facade": "villa"},
        "opening": "staged",
        "pack": "iskandinav",
        "full": "tasev",
    },
}
# The other ready-made houses: (floor, walls inside, furniture without the whole set).
PRESETS.update({
    name: {"look": {"floor": floor, "walls": walls, "light": "day", "facade": name},
           "opening": "staged", "pack": pack, "full": "tasev"}
    for name, (floor, walls, pack) in {
        "tasvilla": ("oak", "white", "akdeniz"), "japon": ("ash", "warm", "iskandinav"),
        "ciftlik": ("oak", "white", "iskandinav"), "beton": ("walnut", "greige", "iskandinav"),
        "konak": ("oak", "warm", "akdeniz"),
    }.items()
})
# facade: the ready-made film that brings its house.
HOUSES = {preset["look"]["facade"]: name for name, preset in PRESETS.items()}
# The ready-made choice of a plan that names none.
USUAL = "tasev"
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
PACKS = {"modern": "iskandinav", "ege": "akdeniz", "bodrum": "akdeniz", "iskandinav": "endustriyel",
         "villa": "iskandinav", **{name: PRESETS[name]["pack"] for name in PRESETS if name in facades.CHARACTERS}}


def clean(value):
    """Return the film id, or None when the plan has none. ValueError when unknown."""
    if value is None:
        return None
    if not isinstance(value, str) or value not in CHOICES:
        raise ValueError("Film seçimi geçersiz. Seçenekler: " + ", ".join(CHOICES) + ".")
    return value


@packs.model_reads()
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


def nightfall(plan):
    """Whether the last view of the program's own shot list goes from day to evening."""
    time = ((plan or {}).get("look") or {}).get("light") or "day"
    return enabled(plan) and not plan.get("edit") and time in ("day", "golden")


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


@packs.model_reads()
def settled(plan):
    """The plan to check and to save: ``dress`` without the pieces of a set that lays whole
    rooms. Those exist only in the film; the saved plan keeps the owner's furniture."""
    out = complete(plan)
    return out if not enabled(plan) or packs.full(out) else _grouped(out)


@packs.model_reads()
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
        out = facades.glaze(arrange.dress(windows.laid(orient.canonical(out)[0], relaid=True), records))
        # Open door leaves are in the way of a camera like any wall, and daylight comes in
        # through a door built with glass.
        out["floors"] = [
            {**level, "leaves": leaves, "glass": glass}
            for level, leaves, glass in zip(out["floors"], doors.standing(out), doors.glass(out))
        ]
        garden = yard.lay(out, records) if out.get("environment", "avlu") in YARDS else None
        return {**out, "yard": garden} if garden else out
    return facades.glaze(windows.laid(_grouped(out)))


def _grouped(out):
    # Seating groups get the rug and the armchair a finished room has.
    full = [styling.fill(level) for level in out.get("floors") or []]
    if any(a is not b for a, b in zip(full, out.get("floors") or [])):
        out["floors"] = full
    return out


def ready(plan):
    """The ready-made choice a plan carries, or None."""
    style = (plan or {}).get(KEY)
    return style if isinstance(style, str) and style in PRESETS else None


def apply(plan, style=USUAL):
    """A copy of the plan with a ready-made choice. The plan itself is not changed."""
    clean(style)
    out = {**plan, KEY: style}
    preset = PRESETS.get(style)
    if preset is None:
        return out
    out["look"] = looks.merge(plan.get("look") or {}, preset["look"])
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

# Base samples per pixel, before the camera enters a room.
SAMPLES = 28
# {size: (width, samples)}. "draft" (540p) and "final" (1080p) are the older names; saved
# films, the command line and agents keep using them.
SIZES = {"360p": (640, 12), "720p": (1280, SAMPLES), "1080p": (1920, SAMPLES), "4k": (3840, SAMPLES)}
FILM_SIZES = {**SIZES, "draft": (960, 12), "final": SIZES["1080p"]}
# Four times the pixels of 1080p make the grain finer at the same viewing size.
ROOM_SAMPLES = {
    SIZES["360p"]: 16, FILM_SIZES["draft"]: 16, SIZES["720p"]: 128, SIZES["1080p"]: 128, SIZES["4k"]: 64,
}
SPEED = {"draft": 1.9, "final": 5.4, "360p": 1.8, "720p": 3.2, "1080p": 5.4, "4k": 17.8}
SPEED_FILE = Path(__file__).resolve().parent.parent / "local" / "film-speed.json"
# Where a number comes from: a film of this size made here, a film of another size made
# here, or the card named above.
HERE, SCALED, CARD = "here", "scaled", "card"


def in_room(setup):
    return setup.room is not None and not setup.outside


def base_sampling(samples):
    return samples, 0.042 if samples <= 16 else 0.024, min(samples, 8)


def sampling(setup, width, samples):
    """Cycles maximum, noise threshold and minimum for a finished film setup.

    The opening's animated sample floor is applied separately on the build clock.
    Keep explicit preview and study budgets outside the film presets.
    """
    if (in_room(setup) or setup.subject == "entry") and (width, samples) in ROOM_SAMPLES:
        samples = ROOM_SAMPLES[width, samples]
        if samples > SAMPLES:
            return samples, 0.012, 16
    return base_sampling(samples)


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


def _room_extra(quality):
    """Extra cost of one room frame in units of a normal frame."""
    size = FILM_SIZES[quality]
    # On a 4060, 28 to 128 samples took 1.9 to 4.2 s. Only the part after the
    # fixed 1.4 s scales with samples. Use each size's own share of that work.
    cost = SPEED[quality]
    variable = (cost - 1.4) / cost
    increase = (4.2 - 1.9) / (1.9 - 1.4)
    return variable * increase * (ROOM_SAMPLES[size] / size[1] - 1) / (128 / 28 - 1)


def room_frames(cuts):
    return sum(s.frames for s in cuts if in_room(s))


def note_speed(quality, seconds, frames, path=None, *, rooms=0):
    """Remember how long a finished film took on this computer. Never fails a film."""
    path = Path(path or SPEED_FILE)
    if quality not in SPEED or frames < 48:
        return
    try:
        own = {k: v for k, (v, basis) in speeds(path).items() if basis == HERE}
        # Store the old base rate so the next film pays for its own room frames only.
        own[quality] = round(seconds / (frames + rooms * _room_extra(quality)), 3)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(own) + "\n", encoding="utf-8")
    except OSError:
        pass


def estimate(frames, table, rooms=0):
    """{size: {minutes, basis, measured}} of a film; ``measured`` is a film of this size made here."""
    result = {}
    for q, (seconds, basis) in table.items():
        work = frames + rooms * _room_extra(q)
        result[q] = dict(minutes=max(1, round(work * seconds / 60)), basis=basis, measured=basis == HERE)
    return result
