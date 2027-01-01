"""Public garden catalogue and deterministic, metre-based landscape settings."""

import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Garden:
    name: str
    description: str
    trees: tuple[str, str, str]
    foliage: tuple[str, str, str]
    stone: str
    ground: str
    flowers: str
    water: str
    density: float = 1.0
    height: float = 1.0
    spread: float = 1.0
    slope: float = 1.0
    shrubs: float = 1.0
    grass: float = 1.0
    course: float = 0.975
    columns: int = 1


_BROADLEAF = ("broadleaf",) * 3
GARDENS = {
    "avlu": Garden(
        "Avlu",
        "Açık taş yol, bahar ağaçları ve kırık beyaz çiçekler.",
        _BROADLEAF,
        ("#718b36", "#627e54", "#537130"),
        "#b6ad9c",
        "#51672f",
        "#e6e2c5",
        "#24403b",
    ),
    "ege": Garden(
        "Ege",
        "Gümüş yeşili yapraklar, ince serviler ve açık kireç taşı.",
        ("cypress", "broadleaf", "broadleaf"),
        ("#385338", "#92a078", "#72865c"),
        "#e3d4b7",
        "#a6a265",
        "#faf2da",
        "#238483",
        density=0.55,
        height=0.77,
        spread=0.88,
        slope=0.65,
        shrubs=0.74,
        grass=0.38,
        course=0.73,
        columns=2,
    ),
    "lavanta": Garden(
        "Lavanta",
        "Mor çiçek sıraları, serviler ve sıcak renkli taş döşeme.",
        ("broadleaf", "cypress", "cypress"),
        ("#788657", "#405634", "#586135"),
        "#bf8a68",
        "#8a9556",
        "#995dcc",
        "#295057",
        density=0.64,
        height=0.8,
        spread=0.8,
        slope=0.76,
        shrubs=0.47,
        grass=0.54,
        course=0.5,
        columns=3,
    ),
    "japon": Garden(
        "Japon bahçesi",
        "Kızıl yapraklar, taş fenerler ve yosun yeşili zemin.",
        _BROADLEAF,
        ("#ab3127", "#516939", "#7b2720"),
        "#686665",
        "#6a8037",
        "#f2d2ce",
        "#203c33",
        density=0.72,
        height=0.68,
        spread=0.86,
        slope=1.14,
        shrubs=0.68,
        grass=0.25,
        course=0.68,
    ),
    "alpin": Garden(
        "Dağ evi",
        "Ladinler, yükselen yamaçlar ve iri gri kayalar.",
        ("spruce", "spruce", "spruce"),
        ("#32594a", "#406150", "#26473f"),
        "#949a9d",
        "#5a734c",
        "#e8e6cd",
        "#25505c",
        density=0.95,
        height=1.05,
        spread=0.88,
        slope=1.8,
        shrubs=0.79,
        grass=0.73,
        course=0.6,
        columns=2,
    ),
    "vaha": Garden(
        "Vaha",
        "Palmiye gölgeleri, agav kümeleri ve kum rengi zemin.",
        ("palm", "palm", "palm"),
        ("#647b3a", "#48734b", "#89964b"),
        "#e4c697",
        "#c9ab7b",
        "#eca35d",
        "#148b96",
        density=0.33,
        height=0.7,
        spread=0.82,
        slope=0.44,
        shrubs=0.26,
        grass=0,
        course=1.28,
        columns=2,
    ),
    "sonbahar": Garden(
        "Sonbahar",
        "Kehribar ağaçlar ve yol kenarında dökülmüş bakır yapraklar.",
        _BROADLEAF,
        ("#ce6326", "#d7962f", "#973725"),
        "#a98d75",
        "#82723e",
        "#d7aa55",
        "#4a4632",
        density=0.9,
        height=0.96,
        spread=0.96,
        shrubs=0.86,
        grass=0.65,
        course=0.82,
    ),
    "kir": Garden(
        "Kır bahçesi",
        "Açık çayır, uzun otlar ve sarı kır çiçekleri.",
        _BROADLEAF,
        ("#839737", "#58703c", "#94a653"),
        "#c4ae85",
        "#7f983c",
        "#f4bc32",
        "#436b55",
        density=0.45,
        height=0.65,
        spread=0.88,
        slope=0.83,
        shrubs=0.5,
        grass=1.7,
        course=0.54,
    ),
    "modern": Garden(
        "Modern bahçe",
        "Geometrik çitler, geniş beton plakalar ve koyu çakıl.",
        ("cypress", "cypress", "broadleaf"),
        ("#305441", "#395640", "#52795e"),
        "#c1c1bd",
        "#55585b",
        "#f1f3e9",
        "#182c34",
        density=0.48,
        height=0.78,
        spread=0.74,
        slope=0.5,
        shrubs=0.35,
        grass=0,
        course=1.42,
        columns=2,
    ),
    "koru": Garden(
        "Orman korusu",
        "Sık ağaçlar, eğrelti otları ve dar aralıklı ahşap yol.",
        ("spruce", "broadleaf", "broadleaf"),
        ("#254c38", "#43682e", "#637f3a"),
        "#946844",
        "#42532a",
        "#e3e3c1",
        "#192f26",
        height=1.07,
        slope=1.27,
        shrubs=1.0,
        grass=0.83,
        course=0.23,
    ),
}

ENVIRONMENTS = {
    key: {
        "name": garden.name,
        "description": garden.description,
        "colors": [garden.foliage[0], garden.stone, garden.flowers],
    }
    for key, garden in GARDENS.items()
}


# Crown radius and lower edge of the tree shapes, in shares of the height.
CROWNS = {"broadleaf": (0.42, 0.30), "palm": (0.40, 0.35), "cypress": (0.13, 0.08),
          "spruce": (0.32, 0.08), "olive": (0.60, 0.28)}

# The planned garden's accents are separate from its three woodland species.
PLANTING = {
    "avlu": (("palm", "palm", "palm"), ("lavender",)),
    "ege": (("olive", "cypress", "cypress"), ("lavender", "pink")),
    "lavanta": (("cypress", "cypress", "cypress"), ("lavender",)),
}
REGIONS = {
    "aegean": {"palm": "olive"},
    "mediterranean": {},
    "marmara": {"palm": "broadleaf"},
    "black-sea": {"palm": "broadleaf", "olive": "broadleaf", "cypress": "spruce"},
    "central-anatolia": {"palm": "spruce", "olive": "broadleaf", "cypress": "spruce"},
    "east": {"palm": "spruce", "olive": "spruce", "cypress": "spruce"},
}


def planting(plan):
    trees, flowers = PLANTING.get(plan.get("environment"), PLANTING["avlu"])
    local = REGIONS.get((plan.get("site") or {}).get("region"), {})
    return tuple(local.get(tree, tree) for tree in trees), flowers


def outside(place, box, reach):
    """``place`` moved away from ``box`` until ``reach`` metres lie between them.

    ``box`` is (left, rear, right, front) of the house: a crown never grows through a wall."""
    x, y = place
    left, rear, right, front = box
    dx, dy = x - min(max(x, left), right), y - min(max(y, rear), front)
    away = math.hypot(dx, dy)
    if away >= reach or not away:
        return place
    return x + dx * (reach / away - 1), y + dy * (reach / away - 1)


def environment(model):
    key = getattr(model, "environment", "avlu")
    return key if key in GARDENS else "avlu"


def tones(color, low=0.5, high=1.4):
    """Turn a catalogue sRGB swatch into two linear shader endpoints."""
    channels = [v / 255 for v in bytes.fromhex(color[1:])]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
    return tuple(tuple(min(1.0, v * scale) for v in linear) for scale in (low, high))


def woodland(key, trees):
    """Thin an existing, camera-safe layout. Keep one root for each linked mesh."""
    if key == "avlu":
        return trees
    garden = GARDENS[key]
    rng = random.Random(5121)
    seen = set()
    result = []
    for x, y, height, width, yaw, species in trees:
        if species in seen and rng.random() >= garden.density:
            continue
        seen.add(species)
        result.append((x, y, height * garden.height, width * garden.spread, yaw, species))
    return result


def paving(key, x, width, start, end):
    """Keep every slab inside the original walk and leave the landing untouched."""
    garden = GARDENS[key]
    courses = math.ceil((end - start) / garden.course)
    course = (end - start) / courses
    column = width / garden.columns
    gap = 0.012 if key == "koru" else 0.065
    for i in range(courses):
        for j in range(garden.columns):
            center = x + (j - (garden.columns - 1) / 2) * column
            yield center, start + (i + 0.5) * course, column - 0.03, course - gap


def borders(key, site):
    """Keep new planting groups clear of the walk, pool, steps and building."""
    spacing = {
        "lavanta": (3, 0.37),
        "vaha": (2, 1.25),
        "modern": (1, 1.7),
        "sonbahar": (3, 0.63),
        "koru": (2, 0.71),
    }
    if key not in spacing:
        return
    rows, interval = spacing[key]
    for side in (-1, 1):
        for row in range(rows):
            x = site.path_x + side * (site.path_width / 2 + 0.91 + 0.7 * row)
            for i in range(int(7.5 / interval)):
                y = site.bounds[3] + 1.15 + (i + 0.45 * (row % 2)) * interval
                if side < 0 and site.pool and y < site.pool.center_y + site.pool.depth / 2 + 0.8:
                    continue
                yield x, y
