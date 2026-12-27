"""Signs that a drawing was read wrong, said before the user builds a film on it.

The limits were measured on drawings whose rooms are known: generated houses in three drawing
styles, at full size and shrunk, and nine sheets from old house catalogues and the web. No sheet
that was read right at full size reaches any of them."""

from planfilm.agents.art_critic import assess
from planfilm.agents.autolayout import _room_groups
from planfilm.reader import vision

# Thinner than this, walls and door gaps run into each other. Pixels per metre.
SMALL = 34
# One room that fills this much of a floor of a whole house: its inner walls were missed.
WHOLE_SHARE, WHOLE_M2 = 0.7, 60
# Rooms without a way in: this share of a floor, and at least this many.
SHUT_SHARE, SHUT_ROOMS = 0.25, 3
# A bedroom or bath open to its neighbour over this many metres is no doorway.
OPEN_M = 2.5


def _metres(value):
    return f"{value:.1f}".replace(".", ",")


def signs(bare):
    """Sentences for the user about a fresh trace that is probably wrong; none for a good one."""
    found = []
    scales = [level["px_per_m"] for level in bare["floors"] if level.get("px_per_m")]
    if scales and min(scales) < SMALL:
        found.append(
            f"Plan görselde çok küçük: evin bir metresi yalnız {round(min(scales))} piksel. "
            "Planı yakından tara ya da daha büyük bir görselini yükle."
        )
    checked = assess(None, bare)["metrics"]["floors"]
    for level, seen in zip(bare["floors"], checked, strict=True):
        sizes = [
            sum(level["rooms"][i]["rect"][2] * level["rooms"][i]["rect"][3] for i in group)
            for group in _room_groups(level)
        ]
        whole, biggest = sum(sizes), max(sizes, default=0)
        name = level["name"]
        if biggest >= WHOLE_M2 and biggest >= WHOLE_SHARE * whole:
            found.append(
                f"{name}: ara duvarlar okunamadı, katın %{round(100 * biggest / whole)} kadarı "
                "tek oda görünüyor. Duvarları koyu ve net çizilmiş bir görsel dene."
            )
        if f"{name} · {vision.LOST}" in bare.get("notes", ()):
            found.append(
                f"{name}: odaların arasında duvarları olan bir yer boş kaldı, büyük bir oda eksik "
                "olabilir. Duvarları koyu ve net çizilmiş bir görsel dene."
            )
        shut, rooms = seen.get("unreachable_rooms", 0), seen.get("regions", 0)
        if shut >= SHUT_ROOMS and shut >= SHUT_SHARE * rooms:
            found.append(
                f"{name}: {rooms} alanın {shut} tanesine giren kapı bulunamadı. Kapıları ve "
                "pencereleri çizilmiş bir plan dene."
            )
        if seen.get("open_private_m", 0) >= OPEN_M:
            found.append(
                f"{name}: bir yatak odası ya da banyonun {_metres(seen['open_private_m'])} metre "
                "boyunca duvarı okunamadı. Duvarları net görünen bir görsel dene."
            )
    return found
