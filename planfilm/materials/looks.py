"""Scene look shared by the director, the plan validator and the Blender builders.

Pure data and one checker. Blender imports this file by path, so it must not use
package-relative imports or anything outside the standard library.

A plan may carry an optional top-level ``look`` object::

    "look": {"floor": "walnut", "walls": "warm", "light": "golden", "facade": "ege"}

Every key is optional. A missing key, or a missing ``look``, keeps the renderer's
original appearance unchanged.

``parts`` changes single parts of the facade, for example
``{"roof": "gable", "wall": "stone", "wall_colour": "d8c9a8"}``. It needs a facade: what it
leaves out stays as that facade has it.
"""

import re

# id: (Turkish label, four plank tones as sRGB hex)
FLOORS = {
    "oak": ("Açık meşe", ("c49970", "cfa57b", "d5b08c", "c9a681")),
    "walnut": ("Ceviz", ("6b4630", "73492f", "7c5237", "65412c")),
    "ash": ("Dişbudak", ("d9c4a3", "e0cdae", "e4d3b8", "dcc8a8")),
    "smoked": ("Füme meşe", ("6e6257", "75685c", "685c52", "7b6d60")),
}

# id: (Turkish label, wall paint as sRGB hex)
WALLS = {
    "white": ("Kırık beyaz", "f3eee5"),
    "warm": ("Sıcak krem", "efe4d2"),
    "greige": ("Grej", "d9d2c5"),
    "sage": ("Adaçayı", "c9d1c0"),
    "clay": ("Kil", "d8bfa9"),
    "stone": ("Taş grisi", "c8c6c1"),
}

# id: (Turkish label, what the viewer should see)
LIGHTS = {
    "morning": ("Sabah", "Alçak, serin ve yumuşak güneş. Uzun, açık gölgeler."),
    "day": ("Gün ışığı", "Yüksek, nötr ve parlak güneş. Aydınlık, net oda."),
    "golden": ("Altın saat", "Alçak, sıcak turuncu güneş. Zeminde uzun ışık lekeleri."),
    "dusk": ("Alacakaranlık", "Güneş batmış, mavi gökyüzü. İç lambalar yanıyor."),
    "night": ("Gece", "Karanlık gökyüzü. Odayı sıcak iç lambalar aydınlatıyor."),
}

# id: (Turkish label, what the viewer should see). The exterior character of the house:
# roof, outside wall finish, windows, door and details. Interiors keep look.walls.
FACADES = {
    "modern": (
        "Modern",
        "Düz çatı, korkuluk duvarı ve metal harpuşta. Beyaz sıva, tek ahşap vurgu duvarı, "
        "ince koyu doğramalar, sade kapı ve saçak.",
    ),
    "ege": (
        "Ege taş ev",
        "Derin saçaklı alçak kiremit kırma çatı. Kaba taş duvarlar, açık taş pencere "
        "çerçeveleri, ahşap panjurlar ve ahşap kapı.",
    ),
    "bodrum": (
        "Bodrum",
        "Kireç badanalı kalın duvarlar ve derin, yumuşak pencere çerçeveleri. Yuvarlatılmış "
        "korkuluklu düz teras çatı, mavi panjur ve kapı, beyaz pergola.",
    ),
    "iskandinav": (
        "İskandinav",
        "Koyu kenet metal beşik çatı, koyu dikey ahşap kaplama, beton subasman, açık "
        "ahşap doğramalar ve kapı üstünde küçük saçak.",
    ),
    "villa": (
        "Lüks villa",
        "Geniş, ince düz saçaklar; altı ahşap, içinde gizli ışık. Üst katın camlarını saran "
        "derin beyaz çerçeve, girişte traverten duvar, koyu saçak ve ahşap kapı.",
    ),
    "tasvilla": (
        "Taş villa",
        "Kireç beyazı kalın duvarlar, girişte kaba taş, önünde kemerli gölgelik. Düz teras çatı, "
        "meşe doğramalar ve yere kadar inen camlar.",
    ),
    "japon": (
        "Japon esintili villa",
        "Derin saçaklı, az eğimli koyu arduvaz çatı; altı ahşap. Kum rengi sıva, koyu taş giriş, "
        "dikey ahşap çıtalar ve yere kadar inen camlar.",
    ),
    "ciftlik": (
        "Modern çiftlik evi",
        "Dik, koyu metal beşik çatı ve çıtalı beyaz ahşap duvarlar. Ön cephe boyunca ahşap "
        "direkli veranda, siyah doğramalar ve taş baca.",
    ),
    "beton": (
        "Beton villa",
        "Tahta kalıp izli brüt beton, geniş ince saçaklar ve üst katı saran beton çerçeve. "
        "Koyu taş giriş, sıcak ahşap çıtalar ve büyük camlar.",
    ),
    "konak": (
        "Klasik konak",
        "Kesme taş cephe, silmeler ve köşe taşları. Sütunlu giriş, arduvaz kırma çatı, beyaz "
        "uzun pencereler ve lacivert kapı.",
    ),
}

# part: {id: Turkish label}. What each one builds stands in ``planfilm/building/parts.py``.
WALL_FINISHES = {
    "plaster": "Düz sıva", "whitewash": "Kireç badana", "stone": "Kaba taş", "limestone": "Kesme taş",
    "brick": "Tuğla", "timber": "Dikey ahşap", "boards": "Çıtalı boyalı ahşap", "concrete": "Brüt beton",
}
PARTS = {
    "roof": {"flat": "Düz çatı", "eaves": "Geniş saçaklı düz çatı", "hip": "Kırma çatı", "gable": "Beşik çatı"},
    "slope": {"low": "Az eğimli", "medium": "Orta eğimli", "steep": "Dik"},
    "overhang": {"short": "Kısa saçak", "deep": "Derin saçak"},
    "cover": {"clay": "Kiremit", "slate": "Arduvaz", "metal": "Kenetli metal"},
    "wall": WALL_FINISHES,
    "upper": {"same": "Alt katla aynı", **WALL_FINISHES},
    "head": {"straight": "Düz", "arched": "Yarım kemer", "segment": "Basık kemer"},
    "feature": {
        "none": "Yok", "stone": "Kaba taş", "travertine": "Traverten", "slate": "Koyu taş", "timber": "Ahşap",
        "brick": "Tuğla", "concrete": "Brüt beton",
    },
    "slats": {"none": "Yok", "timber": "Ahşap çıta"},
    "front": {
        "none": "Yok", "frame": "Üst katı saran çerçeve", "arcade": "Kemerli revak", "veranda": "Direkli veranda",
        "columns": "Sütunlu giriş", "pergola": "Pergola",
        "portico": "Kat boyu sütunlar",
    },
    "gable": {"none": "Yok", "front": "Üçgen alınlık"},
    "trim": {"none": "Yok", "classic": "Silme ve köşe taşları"},
    "window": {"slim": "İnce kasa", "surround": "Taş söve", "deep": "Kalın söve", "casing": "Ahşap pervaz"},
    "panes": {"plain": "Bölmesiz", "halves": "İki parça", "cross": "Dört bölmeli", "grid": "Küçük kareli"},
    "glass": {"plan": "Çizimdeki gibi", "tall": "Yere kadar"},
    "shutters": {"none": "Yok", "louvred": "Panjur", "plank": "Tahta kepenk"},
    "door": {"flush": "Düz kapı", "plank": "Tahta kapı", "glazed": "Camlı kapı"},
    "canopy": {"none": "Yok", "slab": "Düz saçak", "porch": "Eğimli saçak"},
    "railing": {"glass": "Cam", "iron": "Demir", "solid": "Dolu", "slats": "Çıta"},
    "chimney": {"none": "Yok", "stone": "Taş baca", "plain": "Duvarla aynı", "flue": "Metal boru"},
}
PART_NAMES = {
    "roof": "Çatı", "slope": "Çatı eğimi", "overhang": "Saçak", "cover": "Çatı kaplaması", "wall": "Duvar",
    "upper": "Üst kat duvarı", "head": "Pencere üstü",
    "feature": "Vurgu duvarı", "slats": "Çıta", "front": "Evin önü", "gable": "Ön alınlık", "trim": "Silme", "window": "Pencere kenarı",
    "panes": "Cam bölmesi", "glass": "Camlar", "shutters": "Kepenk", "door": "Kapı", "canopy": "Kapı üstü", "railing": "Korkuluk",
    "chimney": "Baca",
}
# Colours of parts, six hexadecimal digits without "#".
COLOURS = {
    "upper_colour": "Üst kat rengi",
    "wall_colour": "Duvar rengi", "roof_colour": "Çatı rengi", "frame_colour": "Doğrama rengi",
    "door_colour": "Kapı rengi", "shutter_colour": "Kepenk rengi", "feature_colour": "Vurgu rengi",
    "front_colour": "Sütun ve direk rengi",
}

# part: the colour shown beside it, where that is not ``<part>_colour``.
COLOUR_OF = {"cover": "roof_colour", "window": "frame_colour", "shutters": "shutter_colour", "roof": ""}

# Windows of the ground floor and of the storeys above it, metres: (least, most).
WINDOWS = {"every": (0.8, 12.0), "width": (0.4, 6.0), "height": (0.4, 3.2), "sill": (0.0, 2.0)}
STOREYS = {"ground": "Giriş kat pencereleri", "upper": "Üst kat pencereleri"}

KEYS = {"floor": FLOORS, "walls": WALLS, "light": LIGHTS, "facade": FACADES}


def clean_parts(parts):
    """A checked copy of ``look.parts``. ValueError for an unknown part, choice or colour."""
    if not isinstance(parts, dict):
        raise ValueError("Cephe parçaları geçersiz.")
    out = {}
    for key, value in parts.items():
        known = isinstance(value, str) and (
            value in PARTS[key] if key in PARTS else key in COLOURS and re.fullmatch("[0-9a-f]{6}", value))
        if not known:
            raise ValueError("Cephe parçası geçersiz: " + str(key)[:40] + ".")
        out[key] = value
    return out


def clean_windows(windows):
    """A checked copy of ``look.windows``. ValueError when a size is missing or out of range."""
    fault = "Pencere düzeni geçersiz."
    if not isinstance(windows, dict) or set(windows) - set(STOREYS):
        raise ValueError(fault)
    out = {}
    for storey, size in windows.items():
        if not isinstance(size, dict) or set(size) != set(WINDOWS):
            raise ValueError(fault)
        for key, (low, high) in WINDOWS.items():
            if type(size[key]) not in (int, float) or not low <= size[key] <= high:
                raise ValueError(fault)
        if size["every"] < size["width"]:
            raise ValueError(fault)
        out[storey] = {key: round(float(size[key]), 3) for key in WINDOWS}
    return out


def clean(look):
    """Return a validated copy holding only known keys. Raise ValueError otherwise."""
    if look is None:
        return {}
    if not isinstance(look, dict):
        raise ValueError("Görünüş seçimi geçersiz.")
    out = {}
    for key, value in look.items():
        if key == "parts":
            if look.get("facade") is None:
                raise ValueError("Cephe parçaları için önce bir cephe seçilmeli.")
            parts = clean_parts(value)
            if parts:
                out[key] = parts
            continue
        if key == "windows":
            if look.get("facade") is None:
                raise ValueError("Pencere düzeni için önce bir cephe seçilmeli.")
            windows = clean_windows(value)
            if windows:
                out[key] = windows
            continue
        if key not in KEYS:
            continue
        if not isinstance(value, str) or value not in KEYS[key]:
            raise ValueError("Görünüş seçimi geçersiz: " + key + ".")
        out[key] = value
    return out


def merge(look, changes):
    """``look`` with ``changes``. Another facade comes without the parts and windows of the one before it."""
    out = {**look, **changes}
    for key in ("parts", "windows"):
        if key not in changes and out.get("facade") != look.get("facade"):
            out.pop(key, None)
    return out


def part_rows(look):
    """What the Studio lists of a photo's look: [{label, detail, colour}]. What the house does not have stays out."""
    parts, out, shown = look.get("parts") or {}, [], set()
    for storey, name in STOREYS.items():
        if storey in (look.get("windows") or {}):
            out.append(dict(label=name, detail="Sayısı ve boyu fotoğraftan", colour=None))
    for key, name in PART_NAMES.items():
        value = parts.get(key)
        if value and value != "none":
            tint = COLOUR_OF.get(key, key + "_colour")
            shown.add(tint)
            out.append(dict(label=name, detail=PARTS[key][value], colour=parts.get(tint)))
    for key, name in COLOURS.items():
        if key in parts and key not in shown:
            out.append(dict(label=name, detail="", colour=parts[key]))
    return out


def catalog():
    """Labels for prompts and the Studio, keyed like ``KEYS``."""
    return {
        "floor": {k: v[0] for k, v in FLOORS.items()},
        "walls": {k: v[0] for k, v in WALLS.items()},
        "light": {k: dict(label=v[0], detail=v[1]) for k, v in LIGHTS.items()},
        "facade": {k: dict(label=v[0], detail=v[1]) for k, v in FACADES.items()},
    }
