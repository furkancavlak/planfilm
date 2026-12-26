"""Draw the wall dressing that ``decor.dress`` plans: wall cabinets, hood, pictures, shelf.

Every piece carries the ``item_id`` of the furniture it belongs to, so stills, clips,
assemblies and the staged arrival treat it as part of that piece. Objects are flagged
``decor`` for tools that want to leave wall dressing out of a furniture animation.
"""

import math

from mathutils import Matrix

from . import blend_furniture, blend_soft, decor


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


def _shape(model, points, y, tone, name="Print"):
    """A flat printed form facing the room, from its outline in the picture's plane."""
    model.mesh([(x, y, z) for x, z in points], [tuple(range(len(points)))], name, Matrix.Identity(4), tone)


def _hills(model, x0, z0, w, h, y, seed):
    """A sun over folded hills: broad curved fields, each lower one nearer."""
    tones = ("rust", "stripe", "sky", "sofa") if seed % 2 == 0 else ("sofa", "rust", "velvet", "ocean")
    cx, cz, r = x0 + w * (0.62 if seed % 2 == 0 else 0.36), z0 + h * 0.74, w * 0.17
    _shape(model, [(cx + r * math.cos(k * math.tau / 40), cz + r * math.sin(k * math.tau / 40)) for k in range(40)],
           y, "velvet" if seed % 2 == 0 else "rust")
    for k, tone in enumerate(tones):
        top, swing, phase = 0.58 - 0.145 * k, 0.075 - 0.008 * k, seed * 1.3 + k * 2.1
        edge = [
            (x0 + w * i / 28, z0 + h * (top + swing * math.sin(phase + 4.4 * i / 28) + 0.02 * math.sin(phase * 2 + 9 * i / 28)))
            for i in range(29)
        ]
        _shape(model, [(x0 + w, z0), (x0, z0), *edge], y - 0.0006 * (k + 1), tone)


def _sprig(model, x0, z0, w, h, y, seed):
    """One upright stem with paired leaves, like a pressed plant."""
    cx = x0 + w / 2
    tone = ("sofa", "velvet", "ocean")[seed % 3]
    stem = w * 0.008
    _shape(model, [(cx - stem, z0 + h * 0.08), (cx + stem, z0 + h * 0.08), (cx + stem, z0 + h * 0.92), (cx - stem, z0 + h * 0.92)], y, tone)
    for k in range(6):
        foot, length = z0 + h * (0.2 + 0.115 * k), w * (0.36 - 0.035 * k)
        for side in (-1, 1):
            a = math.radians(38 + 4 * k)
            ux, uz = side * math.cos(a), math.sin(a)
            leaf = [(t / 10, 0.17 * math.sin(math.pi * t / 10) ** 0.8) for t in range(11)]
            leaf += [(t, -s) for t, s in reversed(leaf[1:-1])]
            _shape(model, [(cx + length * (t * ux - s * uz), foot + length * (t * uz + s * ux)) for t, s in leaf],
                   y - 0.0006, tone)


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
    if h > w:
        # Upright pictures hang in pairs: hills beside hills, or a pressed plant.
        inner_w, inner_h = w - 0.13, h - 0.13
        (_sprig if seed % 6 in (4, 5) else _hills)(model, -inner_w / 2, z + 0.065, inner_w, inner_h, y, seed)
        return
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


def splash(model, w, d, z, h):
    """Hand-made square tiles, each set a hair differently, on their joint."""
    model.box(0, 0.002, z, w, max(0.004, d - 0.004), h, "tile", 0)
    n, m = max(1, round(w / 0.1)), max(1, round(h / 0.1))
    a, b, gap = w / n, h / m, 0.0025
    points, faces = [], []
    for i in range(n):
        for j in range(m):
            x, k = -w / 2 + i * a, len(points)
            lean, tip = 0.0011 * math.sin(i * 5.1 + j * 2.7), 0.0011 * math.sin(i * 1.9 + j * 6.3)
            ring = ((x + gap / 2, z + j * b + gap / 2), (x + a - gap / 2, z + j * b + gap / 2),
                    (x + a - gap / 2, z + (j + 1) * b - gap / 2), (x + gap / 2, z + (j + 1) * b - gap / 2))
            for depth in (0.0, 0.006):
                for (u, v), (s, t) in zip(ring, ((-1, -1), (1, -1), (1, 1), (-1, 1))):
                    points.append((u, -d / 2 - depth - (lean * s + tip * t if depth else 0), v))
            faces += [(k + 4, k + 5, k + 6, k + 7)] + [(k + q, k + (q + 1) % 4, k + 4 + (q + 1) % 4, k + 4 + q) for q in range(4)]
    model.mesh(points, faces, "Tiles", Matrix.Identity(4), "ceramic")


def lamp(model, w, h):
    """A floor lamp: three splayed wooden legs under a linen drum shade."""
    r, shade = w / 2, h * 0.24
    top = h - shade - 0.02
    for k in range(3):
        a = math.tau * k / 3 + 0.5
        foot, head = (r * 0.92 * math.cos(a), r * 0.92 * math.sin(a), 0.0), (0.028 * math.cos(a), 0.028 * math.sin(a), top)
        blend_soft.piping(model, [foot, head], Matrix.Identity(4), "walnut", 0.0125, False, 12)
    model.round(0, 0, top - 0.03, 0.09, 0.09, 0.03, "walnut")
    model.round(0, 0, top, 0.022, 0.022, 0.12, "brass")
    model.round(0, 0, top + 0.1, 0.12, 0.12, 0.12, "opal", ball=True)
    low, high = r * 0.98, r * 0.82
    blend_soft.lathe(model, 0, 0, h - shade, [(low - 0.004, 0.0), (low, 0.0), (high, shade), (high - 0.004, shade), (low - 0.004, 0.001)], "drapery", 48)


def side(model, w, h, seed=0):
    """A small round table with a book and a cup."""
    r = w / 2
    blend_soft.lathe(model, 0, 0, 0, [(r * 0.62, 0), (r * 0.62, 0.014), (0.03, 0.03), (0.022, 0.06), (0.022, h - 0.05), (0.05, h - 0.03), (0.05, h - 0.028)], "walnut", 40)
    blend_soft.lathe(model, 0, 0, h - 0.028, [(r - 0.006, 0), (r, 0.006), (r, 0.022), (r - 0.004, 0.028), (0.001, 0.028)], "marble", 64)
    base = model.datum
    blend_furniture.books(model, -0.05, 0.04, h, 1)
    model.datum = base
    blend_soft.lathe(model, 0.1, -0.07, h, [(0.03, 0), (0.04, 0.012), (0.041, 0.085), (0.037, 0.085), (0.035, 0.02), (0.001, 0.018)], "earth", 32)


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
    placed = decor.dress(level, getattr(model, "film", False))
    for piece in placed:
        w, d = _frame(model, frame, piece["rect"], piece["rotation"])
        model.item_id = piece["host"]
        before = set(model.group.objects)
        kind = piece["kind"]
        if kind == "upper":
            upper(model, w, d, piece["z"], piece["h"])
        elif kind == "hood":
            hood(model, w, d, piece["z"], piece["h"])
        elif kind == "splash":
            splash(model, w, d, piece["z"], piece["h"])
        elif kind == "lamp":
            lamp(model, w, piece["h"])
        elif kind == "side":
            side(model, w, piece["h"], piece.get("seed", 0))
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
