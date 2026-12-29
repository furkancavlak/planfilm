"""Furniture packs: real models for the layout's item kinds, plus finishes for the rest.

Pure data and checks. Blender imports this file by path (like looks.py), so it must not
use package-relative imports or anything outside the standard library.

A plan opts in with a top-level ``"pack": "<id>"`` naming a file ``planfilm/furniture/packs/<id>.json``.
Without the key nothing here runs and every render is unchanged.

Every model is a record of its own, ``planfilm/furniture/models/<id>.json``::

    {"id": "Sofa_01", "name": "Sofa 01", "types": ["sofa"], "packs": ["klasik"],
     "file": "polyhaven/Sofa_01/Sofa_01_1k.gltf", "size_m": [1.57, 0.66, 0.80],
     "source": "polyhaven", "licence": "CC0-1.0", "page": "https://...", "preview": "https://...",
     "files": [{"path": "polyhaven/Sofa_01/...", "url": "https://...", "size": 1, "sha256": "..."}]}

A new sofa is a new record: it joins the slots in ``types`` of the packs in ``packs``, after
the names the pack itself lists. A user's own packs and models live in ``local/furniture``
(or ``PLANFILM_FURNITURE``) in the same two folders, with their files beside them, and
never leave the computer.

Pack file (format 1)::

    {
      "format": 1, "id": "klasik", "name": "Klasik takım",
      "code_style": "klasik",                 # blend_soft design for code-built pieces
      "palette": {"walnut": "4a2a1f", ...},   # sRGB hex for the shared code materials
      "finishes": {"linen": {"scan": "velvet", "tile_m": 0.3, "contrast": 0}},
                                              # "figure": hex of a second yarn
      "scans": {"velvet": {"color": "polyhaven/velour_velvet/..._diff_1k.jpg", ...}},
      "slots": {"sofa": ["Sofa_01", "sofa_03"], "armchair": ["ArmChair_01"]},
      "files": [...]                          # downloads of the scans, as in a model record
    }

Files are paths relative to the asset root (``PLANFILM_ASSETS`` or ``local/assets``)
and may be glTF/GLB from any library or generator. A model record may carry ``yaw_deg``
(a quarter turn so the front faces -Y), ``scale`` (unit fix), ``mount`` (floor, ceiling),
``decimate`` (triangle target), ``fabric`` (which palette colour its cloth takes, and the
cloth's and the other parts' colours in its picture; see upholstery.py), ``surface`` (what it is made of, see skin.py), ``glow`` (material
name parts that light up with the lamps) and ``light`` (its lamp output, 1 = the code-built pendant). A slot lists candidates in order; the
first that fits the item's rectangle is used, otherwise the code-built piece is.
"""

import json
import math
import os
from contextlib import contextmanager
from contextvars import ContextVar
from copy import copy, deepcopy
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
FOLDER = PACKAGE / "packs"
MODELS = PACKAGE / "models"
FORMAT = 1

# A model may be scaled uniformly within this range to fit its slot.
LOW, HIGH = 0.85, 1.15
# Smaller than this share of the slot along either axis reads as a mistake: use code.
FILL = 0.55
# The scaled footprint never exceeds the item's rectangle: the rectangle is what the
# layout's wall, door-swing and walkway checks protected.

# Slots a pack may fill, by the kind and context the layout gives an item.
SLOTS = (
    "sofa armchair dining_chair bar_stool desk_chair balcony_chair coffee_table "
    "dining_table kitchen_table balcony_table tv_unit nightstand dresser sideboard "
    "bookcase double_bed single_bed desk plant pendant island_pendant living_ceiling"
).split()
# Further kinds of a set that lays its own rooms (``"rooms": "full"``, see arrange.py).
TYPES = tuple(SLOTS) + tuple(
    "floor_lamp tree console pouf side_table tray cat piano vase bowl sink_unit range drawer_unit chest fridge "
    "wall_shelf hood stove coffee_machine table_lamp wardrobe bench child_bed toy_shelf rocking_horse teddy tent "
    "desk_chair guitar vanity toilet towel_ladder coat_rack umbrella_stand washer basket garden_dog garden_bicycle "
    "garden_float garden_oven garden_swing garden_lounger garden_boots garden_barrow garden_chair "
    "garden_lantern garden_pot garden_bottle".split()
)
MOUNTS = ("floor", "ceiling", "wall")
# Plan keys the pack may recolour; everything else keeps the renderer's colour.
COLOURS = set(
    "wall cap trim base black white earth soil leaf leaf2 leaf3 sage paper ocean sky "
    "oak walnut ash plank0 plank1 plank2 plank3 tile marble slate linen cotton drapery "
    "rust velvet seat sofa blanket rug stripe brass ceramic".split()
)
FINISHABLE = set("oak walnut ash marble linen cotton drapery rust velvet seat sofa blanket rug stripe".split())
OUTDOOR = ("terrace",)
# What a model may be made of; the values of each kind stand in skin.py.
SURFACES = ("wood bark paint leaf glaze enamel clay metal dark wicker shade fruit fabric cloth timber").split()
SCANNED = ("fabric", "cloth", "timber")
# Ranges run from 0 to 1, a number has its own highest value.
RANGES = ("hue", "sat", "val", "roughness", "tones")
AMOUNTS = {"relief": 4, "coat": 1, "through": 1, "inside": 1, "sheen": 1, "depth": 0.02, "crease": 0.02, "contrast": 4,
           "colourful": 2, "specular": 1, "nap": 0.9, "legs": 3}


def asset_root():
    if os.getenv("PLANFILM_ASSETS"):
        return Path(os.environ["PLANFILM_ASSETS"]).expanduser().resolve()
    return PACKAGE.parents[1] / "local" / "assets"


def own_folder():
    """Where the user's own packs and models are; it need not exist."""
    if os.getenv("PLANFILM_FURNITURE"):
        return Path(os.environ["PLANFILM_FURNITURE"]).expanduser().resolve()
    return PACKAGE.parents[1] / "local" / "furniture"


def _files(kind):
    """{id: path} of the ``packs`` or ``models``; a shipped file wins over an own one."""
    shipped = FOLDER if kind == "packs" else MODELS
    return {p.stem: p for folder in (own_folder() / kind, shipped) for p in sorted(folder.glob("*.json"))}


def shipped():
    """Pack ids that come with the program."""
    return sorted(p.stem for p in FOLDER.glob("*.json"))


def asset_path(name):
    """A model or texture file: next to the user's own records, else in the asset folder."""
    own = own_folder() / name
    return own if own.is_file() else asset_root() / name


def available():
    """Pack ids shipped with the program and the user's own."""
    return sorted(_files("packs"))


_MODEL_READS = ContextVar("model_reads", default=None)


@contextmanager
def model_reads():
    """Share checked records within one operation, even when its checks load several packs.

    Each Studio request gets its own lazy snapshot. Never keep it across requests:
    users can edit their own records or install a new model while Studio is running.
    """
    if _MODEL_READS.get() is not None:
        yield
        return
    token = _MODEL_READS.set({})
    try:
        yield
    finally:
        _MODEL_READS.reset(token)


def _records():
    shared = _MODEL_READS.get()
    if shared is None:
        return _read_models()
    key = MODELS, own_folder()
    if key not in shared:
        try:
            shared[key] = _read_models()
        except (ValueError, OSError) as error:
            # Studio tries each pack even if a local record is broken. Report the
            # failure consistently without keeping a traceback or scanning again.
            shared[key] = copy(error)
            raise
    if isinstance(shared[key], Exception):
        raise copy(shared[key])
    return shared[key]


def models():
    """{id: record} of every model, shipped and own. ValueError names a broken record."""
    records = _records()
    return deepcopy(records) if _MODEL_READS.get() is not None else records


def _read_models():
    out = {}
    for name, path in _files("models").items():
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            raise ValueError(f"Mobilya kaydı okunamadı: {name}") from error
        out[name] = check_model(record, name)
    return out


def check_model(record, name):
    """Raise ValueError unless ``record`` is a well-formed model record called ``name``."""

    def need(condition, message):
        if not condition:
            raise ValueError(f"Mobilya kaydı {name}: {message}")

    need(isinstance(record, dict) and record.get("id") == name, "id")
    need(isinstance(record.get("name"), str) and record["name"].strip(), "name")
    for key in ("types", "packs"):
        need(isinstance(record.get(key), list) and all(isinstance(v, str) for v in record[key]), key)
    need(record["types"] and all(t in TYPES for t in record["types"]), "types")
    for key in ("source", "licence"):
        need(isinstance(record.get(key), str) and record[key], key)
    files = record.get("files", [])
    need(isinstance(files, list), "files")
    for row in files:
        need(isinstance(row, dict) and _relative(row.get("path")), "files path")
        need(isinstance(row.get("url"), str) and row["url"].startswith("https://"), "files url")
        need(type(row.get("size")) is int and row["size"] > 0, "files size")
        need(isinstance(row.get("sha256"), str) and len(row["sha256"]) == 64, "files sha256")
    _check_asset(record, need, "")
    return record


def _check_asset(spec, need, label):
    """The part of a record the renderer reads."""
    need(isinstance(spec, dict) and _relative(spec.get("file")), label + " file")
    size = spec.get("size_m")
    need(isinstance(size, list) and len(size) == 3 and all(
        type(v) in (int, float) and 0.01 <= v <= 20 for v in size), label + " size_m")
    need(spec.get("yaw_deg", 0) in (0, 90, 180, 270, -90), label + " yaw_deg")
    need(type(spec.get("scale", 1)) in (int, float) and 0.001 <= spec.get("scale", 1) <= 1000, label + " scale")
    need(spec.get("mount", "floor") in MOUNTS, label + " mount")
    need(spec.get("decimate") is None or (type(spec["decimate"]) is int and spec["decimate"] >= 500), label + " decimate")
    cloth = spec.get("fabric")
    need(cloth is None or (isinstance(cloth, dict) and cloth.get("key") in COLOURS and all(
        isinstance(cloth.get(k), list) and cloth[k] and all(map(_hex, cloth[k])) for k in ("like", "unlike"))), label + " fabric")
    for key, low, high in (("tone", 0, 2), ("fire", -20, 20), ("counter", 0, 1.2)):
        value = spec.get(key)
        need(value is None or (isinstance(value, list) and len(value) == 3 and all(
            type(v) in (int, float) and low <= v <= high for v in value)), label + " " + key)
    seat = spec.get("seat")
    need(seat is None or (isinstance(seat, list) and len(seat) == 2 and all(
        type(v) in (int, float) and 0 <= v <= 1 for v in seat)), label + " seat")
    surface = spec.get("surface")
    need(surface is None or (isinstance(surface, list) and surface and all(map(_part, surface))), label + " surface")
    glow = spec.get("glow", [])
    need(isinstance(glow, list) and all(isinstance(g, str) and g for g in glow), label + " glow")
    need(type(spec.get("light", 0)) in (int, float) and 0 <= spec.get("light", 0) <= 20, label + " light")


def _number(value, low, high):
    return type(value) in (int, float) and low <= value <= high


def _part(row):
    """Whether one entry of a record's ``surface`` is well formed."""
    if isinstance(row, str):
        return row in SURFACES and row not in SCANNED
    if not isinstance(row, dict) or row.get("kind") not in SURFACES:
        return False
    if (row["kind"] in SCANNED) != ("scan" in row and "tile_m" in row):
        return False
    for key, value in row.items():
        if key in RANGES:
            top = 2 if key == "tones" else 1
            good = isinstance(value, list) and len(value) == 2 and all(_number(v, 0, top) for v in value)
        elif key == "grain":
            good = isinstance(value, list) and len(value) == 2 and _number(value[0], 1, 1000) and _number(value[1], 0, 0.02)
        elif key in AMOUNTS:
            good = _number(value, 0, AMOUNTS[key])
        elif key == "metal":
            good = isinstance(value, bool)
        elif key == "along":
            good = value in ("x", "y", "z", "longest")
        elif key == "tile_m":
            good = _number(value, 0.02, 10)
        else:
            good = key == "kind" or (key == "scan" and isinstance(value, str) and bool(value))
        if not good:
            return False
    return True


def _hex(value):
    return isinstance(value, str) and len(value) == 6 and all(c in "0123456789abcdefABCDEF" for c in value)


def _relative(value):
    if not isinstance(value, str) or not value or len(value) > 300:
        return False
    path = Path(value)
    return not path.is_absolute() and ".." not in path.parts and ":" not in value


def check(pack):
    """Raise ValueError unless ``pack`` is a well-formed pack. Files may be missing."""

    def need(condition, message):
        if not condition:
            raise ValueError("Pack " + str(pack.get("id") if isinstance(pack, dict) else "?") + ": " + message)

    need(isinstance(pack, dict) and pack.get("format") == FORMAT, "format 1 expected")
    need(isinstance(pack.get("id"), str) and pack["id"].isidentifier(), "id")
    need(isinstance(pack.get("code_style"), str), "code_style")
    palette = pack.get("palette", {})
    need(isinstance(palette, dict) and all(k in COLOURS and _hex(v) for k, v in palette.items()), "palette")
    scans = pack.get("scans", {})
    need(isinstance(scans, dict), "scans")
    for name, scan in scans.items():
        # A scan without a colour only gives a model's own cloth its threads (see skin.py).
        need(isinstance(scan, dict) and ("color" in scan or "height" in scan), "scan " + name)
        for role in ("color", "roughness", "height"):
            need(role not in scan or _relative(scan[role]), "scan " + name + " " + role)
    finishes = pack.get("finishes", {})
    need(isinstance(finishes, dict), "finishes")
    for key, spec in finishes.items():
        need(key in FINISHABLE and isinstance(spec, dict) and "color" in scans.get(spec.get("scan"), {}), "finish " + key)
        need(0.05 <= spec.get("tile_m", 1) <= 10, "finish " + key + " tile_m")
        need(0 <= spec.get("contrast", 0) <= 3, "finish " + key + " contrast")
        need("figure" not in spec or _hex(spec["figure"]), "finish " + key + " figure")
    assets = pack.get("assets", {})
    need(isinstance(assets, dict), "assets")
    for name, spec in assets.items():
        _check_asset(spec, need, "asset " + name)
        for row in spec.get("surface") or []:
            need(isinstance(row, str) or row.get("scan") in (None, *scans), "asset " + name + " surface scan")
    need(pack.get("rooms") in (None, "full"), "rooms")
    images = pack.get("images", {})
    need(isinstance(images, dict) and all(map(_relative, images.values())), "images")
    slots = pack.get("slots", {})
    need(isinstance(slots, dict), "slots")
    for slot, names in slots.items():
        need(slot in TYPES, "unknown slot " + str(slot))
        need(isinstance(names, list) and all(n in assets for n in names), "slot " + slot)
    return pack


def load(plan):
    """The plan's pack as a checked dict, or None when the plan does not opt in."""
    if not isinstance(plan, dict) or "pack" not in plan:
        return None
    name = plan["pack"]
    # The file is the one whose stem equals the plan's value; the plan's text never becomes
    # part of a path, so a name with separators, "..", NUL or a non-string fails here.
    files = _files("packs")
    if not isinstance(name, str) or name not in files:
        raise ValueError("Mobilya paketi bulunamadı: " + str(name))
    pack = json.loads(files[name].read_text(encoding="utf-8"))
    slots, assets = {k: list(v) for k, v in pack.get("slots", {}).items()}, dict(pack.get("assets", {}))
    known = _records()
    for key, record in known.items():
        for slot_name in record["types"] if name in record["packs"] else ():
            if key not in slots.setdefault(slot_name, []):
                slots[slot_name].append(key)
    # A caller may edit the returned pack. Copy only the records that pack uses.
    shared = _MODEL_READS.get() is not None
    for key in {k for names in slots.values() for k in names if k in known}:
        if key not in assets:
            assets[key] = deepcopy(known[key]) if shared else known[key]
    return check({**pack, "slots": slots, "assets": assets})


MISMATCH = "PlanFilm: sahne plana uymuyor:"  # the line the engine looks for in a failed render's log


def full(plan):
    """{id: record} of a pack that lays its own rooms, or None for every other plan.

    Only models that are on this computer; ``rank`` is their order in each kind."""
    pack = load(plan)
    if not pack or pack.get("rooms") != "full":
        return None
    out = {}
    for kind, names in pack["slots"].items():
        for place, name in enumerate(names):
            record = pack["assets"][name]
            if asset_path(record["file"]).is_file():
                row = out.setdefault(name, {**record, "id": name, "types": [], "rank": {}})
                row["types"].append(kind)
                row["rank"][kind] = place
    return out


def validate_choice(plan):
    """Plan-level check used by agents.validate."""
    if "pack" not in plan:
        return
    value = plan["pack"]
    if not isinstance(value, str) or value not in available():
        raise ValueError("Mobilya paketi geçersiz. Seçenekler: " + ", ".join(available()) + ".")
    load(plan)


def room_of(level, rect):
    """First room containing the rectangle's centre, as blender_scene.furnish decides."""
    x, y, w, d = rect
    cx, cy = x + w / 2, y + d / 2
    return next(
        (
            r["kind"]
            for r in level.get("rooms", [])
            for u, v, p, q in [r["rect"]]
            if u <= cx <= u + p and v <= cy <= v + q
        ),
        None,
    )


def _gap(a, b):
    """Clear distance between two rectangles (0 when they touch or overlap)."""
    dx = max(b[0] - (a[0] + a[2]), a[0] - (b[0] + b[2]), 0)
    dy = max(b[1] - (a[1] + a[3]), a[1] - (b[1] + b[3]), 0)
    return math.hypot(dx, dy)


def slot(level, index):
    """The pack slot of ``level["items"][index]``, or None when it always stays code-built.

    Mirrors the branches of blend_furniture.build so a model only replaces the piece
    the code would have built there.
    """
    item = level["items"][index]
    kind, rect = item["kind"], item["rect"]
    w, d = (rect[3], rect[2]) if item.get("rotation", 0) % 180 else (rect[2], rect[3])
    room = room_of(level, rect)
    outdoor = room in OUTDOOR

    def near(kinds, reach):
        return any(
            other["kind"] in kinds and _gap(rect, other["rect"]) <= reach
            for j, other in enumerate(level["items"])
            if j != index
        )

    if kind == "sofa":
        return "sofa"
    if kind == "chair":
        if outdoor:
            return "balcony_chair"
        if w > 0.74:
            return "armchair"
        if near(("island",), 0.35):
            return "bar_stool"
        if near(("desk",), 0.5):
            return "desk_chair"
        return "dining_chair"
    if kind == "coffee":
        return "coffee_table"
    if kind == "table":
        if outdoor:
            return "balcony_table"
        return "kitchen_table" if room == "kitchen" else "dining_table"
    if kind == "tv":
        return "tv_unit"
    if kind == "cabinet":
        if room == "bedroom" and max(w, d) < 0.78:
            return "nightstand"
        if room in ("living", "dining", "study", "hall", "play"):
            return "bookcase"
        return None  # wardrobes and kitchen tall units stay code-built
    if kind == "counter" and room not in ("kitchen", "other", None):
        return "dresser" if room == "bedroom" else "sideboard"
    if kind == "bed":
        return "double_bed"
    if kind == "single":
        return "single_bed"
    if kind == "desk":
        return "desk"
    if kind == "plant":
        return "plant"
    return None


def candidates(pack, name):
    """Asset names for a slot, with slot fallbacks (a desk chair may be a dining chair)."""
    slots = pack.get("slots", {})
    if name in slots:
        return list(slots[name])
    fallback = {"desk_chair": "dining_chair", "kitchen_table": "dining_table"}.get(name)
    return list(slots.get(fallback, [])) if fallback else []


# Believable overall heights (m) per slot; a model outside them after scaling is refused
# (a 0.74 m "coffee table" or a 1.2 m TV stand reads wrong next to the code pieces).
HEIGHTS = {
    "sofa": (0.6, 1.1), "armchair": (0.65, 1.2), "dining_chair": (0.75, 1.1),
    "bar_stool": (0.6, 1.15), "desk_chair": (0.75, 1.1), "balcony_chair": (0.7, 1.1),
    "coffee_table": (0.3, 0.55), "dining_table": (0.68, 0.82), "kitchen_table": (0.68, 0.82),
    "balcony_table": (0.6, 0.8), "tv_unit": (0.35, 0.8), "nightstand": (0.4, 0.75),
    "dresser": (0.6, 1.3), "sideboard": (0.6, 1.0), "bookcase": (1.0, 2.19),
    "double_bed": (0.4, 1.6), "single_bed": (0.4, 1.4), "desk": (0.7, 1.3), "plant": (0.4, 2.0),
}


def fit(size, w, d, low=LOW, high=HIGH, fill=FILL, height=None):
    """Uniform scale that puts a model of ``size`` (x, y, z) inside a w x d slot, or None.

    The model may not overrun the slot; it may be scaled by low..high; scaled, it must
    cover at least ``fill`` of the slot along both axes and, when ``height`` = (lo, hi)
    is given, stand between lo and hi metres tall.
    """
    mw, md = size[0], size[1]
    if mw <= 0 or md <= 0 or w <= 0 or d <= 0:
        return None
    s = min(w / mw, d / md, high)
    if height and len(size) > 2 and size[2] > 0:
        s = min(s, height[1] / size[2])
        if s * size[2] < height[0]:
            return None
    if s < low:
        return None
    if mw * s < fill * w or md * s < fill * d:
        return None
    return s


# Pieces with no front: a quarter turn is allowed when it fits the slot better.
TURNABLE = {"coffee_table", "dining_table", "kitchen_table", "balcony_table", "plant"}


def choose(pack, level, index, measured=None):
    """Decision for one item: dict(slot, asset, scale, turn, reason); asset None = code.

    ``measured`` maps asset name to the footprint measured in Blender; the pack's
    ``size_m`` is used otherwise. ``turn`` is True when the model is placed a quarter
    turn round (only for pieces without a front).
    """
    name = slot(level, index)
    out = dict(slot=name, asset=None, scale=None, turn=False)
    if name is None:
        return dict(out, reason="kind stays code-built")
    names = candidates(pack, name)
    if not names:
        return dict(out, reason="no model in pack")
    item = level["items"][index]
    rect = item["rect"]
    w, d = (rect[3], rect[2]) if item.get("rotation", 0) % 180 else (rect[2], rect[3])
    reasons = []
    for asset in names:
        size = (measured or {}).get(asset) or pack["assets"][asset]["size_m"]
        tall = HEIGHTS.get(name)
        if name == "bookcase":
            # No taller than the code cabinet the window and route checks assumed.
            tall = (tall[0], min(tall[1], level.get("height", 3.0) - 0.2))
        options = [(fit(size, w, d, height=tall), False)]
        if name in TURNABLE:
            options.append((fit(size, d, w, height=tall), True))
        options = [(s, turn) for s, turn in options if s is not None]
        if options:
            # Prefer the orientation that needs the least rescaling.
            s, turn = min(options, key=lambda o: abs(math.log(o[0])))
            return dict(out, asset=asset, scale=s, turn=turn, reason="fits")
        reasons.append(
            f"{asset} {size[0]:.2f}x{size[1]:.2f}x{size[2]:.2f} m does not fit {w:.2f}x{d:.2f} m"
            + (f", {tall[0]:.2f}-{tall[1]:.2f} m tall" if tall else "")
        )
    return dict(out, reason="; ".join(reasons))
