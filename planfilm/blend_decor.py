"""Draw the wall dressing that ``decor.dress`` plans: wall cabinets, hood, pictures, shelf.

Every piece carries the ``item_id`` of the furniture it belongs to, so stills, clips,
assemblies and the staged arrival treat it as part of that piece. Objects are flagged
``decor`` for tools that want to leave wall dressing out of a furniture animation.
"""

import math

from planfilm import blend_furniture, decor


def _frame(model, frame, rect, rotation):
    x, y, w, d = rect
    model.datum = frame(x + w / 2, -y - d / 2, 0, -math.radians(rotation))
    return (d, w) if rotation % 180 else (w, d)


def upper(model, w, d, z, h):
    b = model.box
    n = max(1, round(w / 0.5))
    b(0, 0.0, z, w, d - 0.02, h, "sage", 0.008)
    for j in range(n):
        x = ((j + 0.5) / n - 0.5) * w
        b(x, -d / 2 + 0.006, z + 0.01, w / n - 0.008, 0.02, h - 0.02, "ocean", 0.006)
        side = -1 if j % 2 else 1
        b(x + side * (w / n * 0.38), -d / 2 - 0.006, z + 0.05, 0.014, 0.022, 0.16, "brass")


def hood(model, w, d, z, h):
    b = model.box
    # Slanted canopy over the hob and a chimney up to the ceiling.
    b(0, 0, z, w, d, 0.1, "black", 0.012)
    b(0, 0, z + 0.1, w - 0.16, d - 0.2, 0.06, "black", 0.01)
    b(0, d / 2 - 0.11, z + 0.1, 0.3, 0.2, max(0.05, h - 0.1), "black", 0.006)


_ART = (
    ("sage", "sky", "earth"),
    ("rust", "paper", "ocean"),
    ("sky", "ocean", "sage"),
    ("earth", "sage", "paper"),
)


def art(model, w, d, z, h, seed=0):
    b = model.box
    front = -d / 2
    b(0, 0, z, w, d, h, "walnut", 0.004)
    border = 0.05
    b(0, front - 0.001, z + border / 2, w - border, 0.004, h - border, "cotton")
    ink = _ART[seed % len(_ART)]
    inner_w, inner_h = w - 0.2, h - 0.2
    x0 = -inner_w / 2
    y = front - 0.004
    if seed % 2:
        # A large field with a smaller one and a line.
        b(x0 + inner_w * 0.32, y, z + 0.1, inner_w * 0.64, 0.003, inner_h, ink[0], 0.001)
        b(x0 + inner_w * 0.82, y, z + 0.1 + inner_h * 0.12, inner_w * 0.34, 0.003, inner_h * 0.52, ink[1], 0.001)
        b(x0 + inner_w * 0.82, y, z + 0.1 + inner_h * 0.72, inner_w * 0.34, 0.003, 0.018, ink[2], 0.001)
    else:
        # Three horizon bands, like a landscape.
        for k, (share, tone) in enumerate(zip((0.5, 0.28, 0.22), ink)):
            bottom = z + 0.1 + inner_h * sum((0.5, 0.28, 0.22)[:k])
            b(0, y, bottom, inner_w, 0.003, inner_h * share, tone, 0.001)


def shelf(model, w, d, z, seed=0):
    b = model.box
    for level, lift in enumerate((0.0, 0.4)):
        b(0, 0, z + lift, w, d, 0.03, "oak", 0.006)
    # Books on the lower board, a vase on the upper one.
    base = model.datum
    blend_furniture.books(model, -w * 0.28, 0.0, z + 0.03, 3)
    model.datum = base
    model.round(w * 0.26, 0.0, z + 0.43, 0.12, 0.12, 0.17, "ceramic", ball=True)
    model.round(w * 0.26, 0.0, z + 0.58, 0.05, 0.05, 0.09, "ceramic")
    model.round(-w * 0.1, 0.0, z + 0.43, 0.07, 0.07, 0.26, "sage")


def ledge(model, w, d, z, seed=0):
    """A narrow board with two leaning frames and a small vase."""
    b = model.box
    b(0, 0, z, w, d, 0.03, "oak", 0.006)
    ink = _ART[seed % len(_ART)]
    for k, (x, fw, fh) in enumerate(((-w * 0.22, 0.34, 0.26), (-w * 0.22 + 0.3, 0.26, 0.34))):
        y = d / 2 - 0.04 - 0.01 * k
        b(x, y, z + 0.03, fw, 0.02, fh, "walnut", 0.004)
        b(x, y - 0.011, z + 0.03 + 0.03, fw - 0.06, 0.003, fh - 0.06, "cotton")
        b(x, y - 0.0135, z + 0.03 + 0.06, fw - 0.12, 0.003, (fh - 0.12) * 0.6, ink[k % 3], 0.001)
    model.round(w * 0.3, 0.0, z + 0.03, 0.1, 0.1, 0.15, "ceramic", ball=True)
    model.round(w * 0.3, 0.0, z + 0.17, 0.045, 0.045, 0.08, "ceramic")
    model.round(w * 0.4, 0.0, z + 0.03, 0.06, 0.06, 0.12, "sage")


def dress(model, level, frame):
    """Hang everything ``decor.dress`` plans for this floor."""
    placed = decor.dress(level)
    for piece in placed:
        w, d = _frame(model, frame, piece["rect"], piece["rotation"])
        model.item_id = piece["host"]
        before = set(model.group.objects)
        kind = piece["kind"]
        if kind == "upper":
            upper(model, w, d, piece["z"], piece["h"])
        elif kind == "hood":
            hood(model, w, d, piece["z"], piece["h"])
        elif kind == "art":
            art(model, w, d, piece["z"], piece["h"], piece.get("seed", 0))
        elif kind == "ledge":
            ledge(model, w, d, piece["z"], piece.get("seed", 0))
        elif kind == "shelf":
            shelf(model, w, d, piece["z"], piece.get("seed", 0))
        for obj in set(model.group.objects) - before:
            obj["decor"] = kind
    if hasattr(model, "item_id"):
        del model.item_id
    return placed
