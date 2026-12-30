"""Scene look shared by the director, the plan validator and the Blender builders.

Pure data and one checker. Blender imports this file by path, so it must not use
package-relative imports or anything outside the standard library.

A plan may carry an optional top-level ``look`` object::

    "look": {"floor": "walnut", "walls": "warm", "light": "golden", "facade": "ege"}

Every key is optional. A missing key, or a missing ``look``, keeps the renderer's
original appearance unchanged.
"""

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
}

KEYS = {"floor": FLOORS, "walls": WALLS, "light": LIGHTS, "facade": FACADES}


def clean(look):
    """Return a validated copy holding only known keys. Raise ValueError otherwise."""
    if look is None:
        return {}
    if not isinstance(look, dict):
        raise ValueError("Görünüş seçimi geçersiz.")
    out = {}
    for key, value in look.items():
        if key not in KEYS:
            continue
        if not isinstance(value, str) or value not in KEYS[key]:
            raise ValueError("Görünüş seçimi geçersiz: " + key + ".")
        out[key] = value
    return out


def catalog():
    """Labels for prompts and the Studio, keyed like ``KEYS``."""
    return {
        "floor": {k: v[0] for k, v in FLOORS.items()},
        "walls": {k: v[0] for k, v in WALLS.items()},
        "light": {k: dict(label=v[0], detail=v[1]) for k, v in LIGHTS.items()},
        "facade": {k: dict(label=v[0], detail=v[1]) for k, v in FACADES.items()},
    }
