"""Coloured presentation plan of one storey, as an RGBA raster in plan metres.

The look follows the coloured plans architects finish in Photoshop: planked or tiled
floors per room, solid dark poché walls, pale glazing, door leaves with their swing,
furniture seen from above with a soft drop shadow, and a soft shade along the walls.
Room names are not drawn here; ``labels`` places them for the Blender text objects.

Only numpy and the standard library are used, so the Blender opening and the unit
tests share the same drawing. Row 0 of the raster is the rear (smallest plan y).
"""

import math

import numpy as np

# sRGB hex. Lively but muted, so the sheet still reads as an architect's plan.
POCHE = "2a2826"
GLASS = "d4e8ee"
SWING = "6f685f"
DEFAULT_PLANKS = ("c49970", "cfa57b", "d5b08c", "c9a681")
# Furniture tones by role. A furniture pack replaces them (``pack_tones``).
FURNITURE = {
    "rug": "b9866a", "rug_field": "d0a58a", "rug_border": "a8664a",
    "sofa": "6f7c61", "cushion": "8f9c7f", "cushion_seam": "5a6650", "pillow": "c0703f",
    "bed": "6f4a35", "throw": "8a9a7b",
    "chair": "b8683f", "chair_back": "8f4d2e",
    "coffee": "7a5039", "coffee_top": "8c5d43",
    "table": "c09469", "table_boards": "9c7552",
    "cabinet": "dccab0", "cabinet_lines": "a8946f",
}
TILES = {
    "bath": ("d3e2e2", "b6c8c8", 0.3, 0.3),
    "kitchen": ("ddd2c2", "bfb3a2", 0.6, 0.6),
    "terrace": ("cbbfac", "a99d8b", 0.6, 0.3),
    "hall": ("e1d9cc", "c5bcae", 0.6, 0.6),
    "stairs": ("dcd6cc", "bdb6aa", 0.6, 0.3),
}


def rgb(hexcode):
    return np.array([b / 255 for b in bytes.fromhex(hexcode)], dtype=np.float32)


def linear(a):
    a = np.asarray(a, dtype=np.float32)
    return np.where(a <= 0.04045, a / 12.92, ((a + 0.055) / 1.055) ** 2.4).astype(np.float32)


def vivid(lin, saturation=1.22):
    """Pre-compensate the filmic view transform, which greys out flat colour."""
    grey = (lin * np.array([0.2126, 0.7152, 0.0722], np.float32)).sum(-1, keepdims=True)
    return np.clip(grey + (lin - grey) * saturation, 0, 1)


def item_frame(item):
    """Centre, rotation in degrees, and unrotated width and depth (as blend_stairs)."""
    x, y, w, d = item["rect"]
    r = item.get("rotation", 0)
    return (x + w / 2, y + d / 2, r, d, w) if r % 180 else (x + w / 2, y + d / 2, r, w, d)


def bounds(level, margin=1.2):
    points = [(x, y) for a, b, c, d, _ in level["walls"] for x, y in ((a, b), (c, d))]
    for room in level["rooms"]:
        x, y, w, d = room["rect"]
        points.extend([(x, y), (x + w, y + d)])
    for item in level.get("items", []):
        x, y, w, d = item["rect"]
        points.extend([(x, y), (x + w, y + d)])
    xs, ys = zip(*points)
    return min(xs) - margin, min(ys) - margin, max(xs) + margin, max(ys) + margin


def _blur(a, radius):
    """Three box passes, close to a Gaussian of the given radius in pixels."""
    r = max(1, int(round(radius / 1.7)))
    for axis in (0, 1):
        for _ in range(3):
            pad = [(0, 0), (0, 0)]
            pad[axis] = (r + 1, r)
            c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis, dtype=np.float64)
            hi = np.take(c, range(2 * r + 1, c.shape[axis]), axis=axis)
            lo = np.take(c, range(0, c.shape[axis] - 2 * r - 1), axis=axis)
            a = ((hi - lo) / (2 * r + 1)).astype(np.float32)
    return a


class Canvas:
    def __init__(self, box, ppm):
        self.x0, self.y0, x1, y1 = box
        self.ppm = ppm
        self.w = max(8, int(math.ceil((x1 - self.x0) * ppm)))
        self.h = max(8, int(math.ceil((y1 - self.y0) * ppm)))
        # Premultiplied colour over a transparent sheet.
        self.color = np.zeros((self.h, self.w, 3), np.float32)
        self.alpha = np.zeros((self.h, self.w), np.float32)

    def grid(self, box, pad=0.05):
        """Pixel window covering a plan box, with the plan coordinates of its centres."""
        x0, y0, x1, y1 = box
        i0 = max(0, int((x0 - pad - self.x0) * self.ppm))
        i1 = min(self.w, int(math.ceil((x1 + pad - self.x0) * self.ppm)))
        j0 = max(0, int((y0 - pad - self.y0) * self.ppm))
        j1 = min(self.h, int(math.ceil((y1 + pad - self.y0) * self.ppm)))
        if i1 <= i0 or j1 <= j0:
            return None
        xs = self.x0 + (np.arange(i0, i1, dtype=np.float32) + 0.5) / self.ppm
        ys = self.y0 + (np.arange(j0, j1, dtype=np.float32) + 0.5) / self.ppm
        X, Y = np.meshgrid(xs, ys)
        return (slice(j0, j1), slice(i0, i1)), X, Y

    def cover(self, sd):
        """Anti-aliased coverage from a signed distance in metres."""
        return np.clip(0.5 - sd * self.ppm, 0, 1).astype(np.float32)

    def put(self, window, coverage, color, opacity=1.0):
        a = coverage * opacity
        c = self.color[window]
        if np.ndim(color) == 1:
            color = np.asarray(color, np.float32)[None, None, :]
        c[:] = c * (1 - a[..., None]) + color * a[..., None]
        self.alpha[window] = self.alpha[window] + a * (1 - self.alpha[window])

    def full(self):
        return self.grid((self.x0, self.y0, self.x0 + self.w / self.ppm, self.y0 + self.h / self.ppm))


def _box_sd(U, V, w, d, r=0.0):
    qx, qy = np.abs(U) - w / 2 + r, np.abs(V) - d / 2 + r
    outside = np.hypot(np.maximum(qx, 0), np.maximum(qy, 0))
    return outside + np.minimum(np.maximum(qx, qy), 0) - r


def _segment_sd(X, Y, a, b, width):
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy or 1e-9
    t = np.clip(((X - ax) * dx + (Y - ay) * dy) / length2, 0, 1)
    return np.hypot(X - ax - t * dx, Y - ay - t * dy) - width / 2


def _noise(shape, scale_px, seed):
    """Smooth value noise in 0..1 by blurring seeded white noise."""
    rng = np.random.default_rng(seed)
    a = rng.random(shape, dtype=np.float32)
    a = _blur(a, max(1.0, scale_px))
    lo, hi = float(a.min()), float(a.max())
    return (a - lo) / max(hi - lo, 1e-6)


# ---------------------------------------------------------------------------
# Floors


def _planks(X, Y, along_x, tones, seed):
    width, length = 0.19, 1.6
    u, v = (X, Y) if along_x else (Y, X)
    row = np.floor(v / width)
    shift = (np.sin(row * 12.9898 + seed) * 43758.5453) % 1.0 * length
    col = np.floor((u + shift) / length)
    pick = (np.abs(np.sin(row * 78.233 + col * 37.719 + seed)) * 43758.5453) % 1.0
    palette = np.stack([rgb(t) for t in tones])
    color = palette[np.minimum((pick * len(tones)).astype(int), len(tones) - 1)]
    # Fine grain streaks along the board and a soft tone drift inside each board.
    grain = np.sin(u * 7.0 + np.sin(v * 90.0 + pick * 6.0) * 2.1 + pick * 9.0)
    color = color * (1 + 0.018 * grain[..., None]) * (0.96 + 0.08 * pick[..., None])
    across = (v / width) % 1.0
    lengthwise = ((u + shift) / length) % 1.0
    seam = (np.minimum(across, 1 - across) < 0.045) | (np.minimum(lengthwise, 1 - lengthwise) < 0.006)
    return np.where(seam[..., None], color * 0.78, color)


def _tiles(X, Y, tile, joint, w, d):
    a = (X / w) % 1.0
    b = (Y / d) % 1.0
    tx, ty = np.floor(X / w), np.floor(Y / d)
    pick = (np.abs(np.sin(tx * 12.9898 + ty * 78.233)) * 43758.5453) % 1.0
    color = rgb(tile)[None, None, :] * (0.97 + 0.06 * pick[..., None])
    gap = 0.012 / min(w, d)
    seam = (np.minimum(a, 1 - a) < gap * min(w, d) / w) | (np.minimum(b, 1 - b) < gap * min(w, d) / d)
    return np.where(seam[..., None], rgb(joint)[None, None, :], color)


def _floor(canvas, level, tones):
    rooms = level["rooms"]
    for n, room in enumerate(rooms):
        x, y, w, d = room["rect"]
        found = canvas.grid((x, y, x + w, y + d), pad=0)
        if found is None:
            continue
        window, X, Y = found
        sd = _box_sd(X - x - w / 2, Y - y - d / 2, w, d)
        cov = np.clip(0.5 - sd * canvas.ppm + 0.5, 0, 1)  # overlap seams between cells
        kind = room["kind"]
        if kind in TILES:
            tile, joint, tw, td = TILES[kind]
            color = _tiles(X, Y, tile, joint, tw, td)
        else:
            # Boards run along the larger cell of the same room name.
            same = [r["rect"] for r in rooms if r["name"] == room["name"]]
            big = max(same, key=lambda r: r[2] * r[3])
            color = _planks(X, Y, big[2] >= big[3], tones, seed=len(room["name"]))
        canvas.put(window, cov, color)


# ---------------------------------------------------------------------------
# Walls and openings


def _wall_pieces(level):
    """Solid wall spans, glazing and doors along each wall (blueprint segmentation)."""
    solids, windows, doors = [], [], []
    for i, (x, y, u, v, t) in enumerate(level["walls"]):
        length = math.hypot(u - x, v - y)
        if length < 1e-6:
            continue
        dx, dy = (u - x) / length, (v - y) / length

        def at(p, h=0.0, x=x, y=y, dx=dx, dy=dy):
            return x + dx * p - dy * h, y + dy * p + dx * h

        last = -t / 2
        openings = sorted((o for o in level.get("openings", []) if o["wall"] == i), key=lambda o: o["offset"])
        for o in openings:
            left, right = o["offset"] - o["width"] / 2, o["offset"] + o["width"] / 2
            if left > last:
                solids.append((at(last), at(left), t))
            last = max(last, right)
            if o["kind"] == "window":
                windows.append((at(left), at(right), t, (dx, dy)))
            elif o["kind"] == "door":
                doors.append((i, o, at, left, right, t, (dx, dy)))
        if length + t / 2 > last:
            solids.append((at(last), at(length + t / 2), t))
    return solids, windows, doors


def _wall_mask(canvas, level):
    mask = np.zeros((canvas.h, canvas.w), np.float32)
    solids, _, _ = _wall_pieces(level)
    for a, b, t in solids:
        box = (min(a[0], b[0]) - t, min(a[1], b[1]) - t, max(a[0], b[0]) + t, max(a[1], b[1]) + t)
        found = canvas.grid(box)
        if found is None:
            continue
        window, X, Y = found
        sd = _square_segment_sd(X, Y, a, b, t)
        mask[window] = np.maximum(mask[window], canvas.cover(sd))
    if not level["walls"]:
        for room in level["rooms"]:
            x, y, w, d = room["rect"]
            found = canvas.grid((x - 0.2, y - 0.2, x + w + 0.2, y + d + 0.2))
            window, X, Y = found
            sd = np.abs(_box_sd(X - x - w / 2, Y - y - d / 2, w, d)) - 0.06
            mask[window] = np.maximum(mask[window], canvas.cover(sd))
    return mask


def _square_segment_sd(X, Y, a, b, width):
    """Signed distance to a square-ended wall slab from a to b."""
    ax, ay = a
    bx, by = b
    length = math.hypot(bx - ax, by - ay) or 1e-9
    ux, uy = (bx - ax) / length, (by - ay) / length
    U = (X - ax) * ux + (Y - ay) * uy - length / 2
    V = -(X - ax) * uy + (Y - ay) * ux
    return _box_sd(U, V, length, width)


def _openings(canvas, level, centre, entry):
    _, windows, doors = _wall_pieces(level)
    ink = rgb(POCHE)
    pen = 0.022
    for a, b, t, (dx, dy) in windows:
        box = (min(a[0], b[0]) - t, min(a[1], b[1]) - t, max(a[0], b[0]) + t, max(a[1], b[1]) + t)
        found = canvas.grid(box)
        if found is None:
            continue
        window, X, Y = found
        canvas.put(window, canvas.cover(_square_segment_sd(X, Y, a, b, t * 0.62)), rgb(GLASS))
        for h in (-t * 0.31, t * 0.31, 0.0):
            p = (a[0] - dy * h, a[1] + dx * h)
            q = (b[0] - dy * h, b[1] + dx * h)
            canvas.put(window, canvas.cover(_segment_sd(X, Y, p, q, pen if h else pen * 0.6)), ink)
        for p in (a, b):
            jamb = ((p[0] + dy * t / 2, p[1] - dx * t / 2), (p[0] - dy * t / 2, p[1] + dx * t / 2))
            canvas.put(window, canvas.cover(_segment_sd(X, Y, *jamb, pen * 1.4)), ink)
    cx, cy = centre
    for _, o, at, left, right, t, (dx, dy) in doors:
        w = right - left
        x, y = at(0)
        side = 1 if dx * (cy - y) - dy * (cx - x) >= 0 else -1
        for sign in (1, -1):
            px, py = at(o["offset"], sign * w * 0.5)
            if any(
                a < px < a + b and z < py < z + d
                for room in level["rooms"]
                if room["kind"] != "terrace"
                for a, z, b, d in [room["rect"]]
            ):
                side = sign
                break
        hinge, reach = left, w
        if o is entry:
            side = -1 if dx > 0 else 1
            if dx > 0:
                hinge, reach = right, -w
        h0 = at(hinge)
        tip = at(hinge, side * w)
        box = (
            min(h0[0], tip[0], at(hinge + reach)[0]) - 0.1,
            min(h0[1], tip[1], at(hinge + reach)[1]) - 0.1,
            max(h0[0], tip[0], at(hinge + reach)[0]) + 0.1,
            max(h0[1], tip[1], at(hinge + reach)[1]) + 0.1,
        )
        found = canvas.grid(box)
        if found is None:
            continue
        window, X, Y = found
        # The swept quarter, a light wash, then the arc and the leaf.
        R = np.hypot(X - h0[0], Y - h0[1])
        lx = (X - h0[0]) * dx + (Y - h0[1]) * dy
        ly = -(X - h0[0]) * dy + (Y - h0[1]) * dx
        inside = (R < abs(w)) & (lx * np.sign(reach) > 0) & (ly * side > 0)
        canvas.put(window, inside.astype(np.float32), rgb(SWING), 0.08)
        arc = np.abs(R - abs(w)) - pen * 0.35
        canvas.put(window, canvas.cover(arc) * inside_or_edge(lx * np.sign(reach), ly * side), rgb(SWING), 0.9)
        canvas.put(window, canvas.cover(_segment_sd(X, Y, h0, tip, 0.045)), ink)


def inside_or_edge(a, b):
    return ((a > -0.01) & (b > -0.01)).astype(np.float32)


# ---------------------------------------------------------------------------
# Furniture seen from above


def _local(item, X, Y):
    cx, cy, r, w, d = item_frame(item)
    c, s = math.cos(math.radians(r)), math.sin(math.radians(r))
    U = c * (X - cx) + s * (Y - cy)
    V = -s * (X - cx) + c * (Y - cy)
    return U, V, w, d


def _item_box(item, grow=0.25):
    x, y, w, d = item["rect"]
    return x - grow, y - grow, x + w + grow, y + d + grow


def _silhouette(item, U, V, w, d):
    kind = item["kind"]
    if kind in ("plant", "coffee"):
        return np.hypot(U / (w / 2), V / (d / 2)) - 1.0
    if kind in ("chair",):
        return _box_sd(U, V, w * 0.94, d * 0.94, min(w, d) * 0.2)
    if kind in ("toilet",):
        return _box_sd(U, V, w * 0.8, d * 0.92, min(w, d) * 0.35)
    return _box_sd(U, V, w, d, 0.03)


SHADOWLESS = {"rug", "stairs"}


def _draw_item(canvas, item, tones=None):
    T = {**FURNITURE, **(tones or {})}
    found = canvas.grid(_item_box(item, 0.02))
    if found is None:
        return
    window, X, Y = found
    U, V, w, d = _local(item, X, Y)
    kind = item["kind"]
    C = canvas.cover
    put = lambda cov, hexcode, op=1.0: canvas.put(window, cov, rgb(hexcode), op)  # noqa: E731
    outline = "4b453e"

    def rim(sd, hexcode=outline, width=0.012, op=0.85):
        put(C(np.abs(sd) - width / 2), hexcode, op)

    body = _silhouette(item, U, V, w, d)
    if kind == "rug":
        put(C(_box_sd(U, V, w, d)), T["rug"])
        put(C(_box_sd(U, V, w - 0.16, d - 0.16)), T["rug_field"])
        put(C(np.abs(_box_sd(U, V, w - 0.3, d - 0.3)) - 0.012), T["rug_border"], 0.8)
        fringe = (np.sin(U * 220) > 0.2) & (np.abs(np.abs(V) - d / 2) < 0.03)
        put(fringe.astype(np.float32) * C(_box_sd(U, V, w + 0.04, d)), "efe6d8", 0.7)
    elif kind == "sofa":
        put(C(body), T["sofa"])
        arm = min(0.2, w * 0.1)
        back = min(0.24, d * 0.28)
        seat_w = w - 2 * arm
        n = max(1, round(seat_w / 0.8))
        for k in range(n):
            cxk = -seat_w / 2 + seat_w * (k + 0.5) / n
            cush = _box_sd(U - cxk, V - (back / 2 + 0.01), seat_w / n - 0.03, d - back - 0.06, 0.05)
            put(C(cush), T["cushion"])
            put(C(np.abs(cush) - 0.004), T["cushion_seam"], 0.5)
        for side in (-1, 1):
            put(C(_box_sd(U - side * (seat_w / 2 - 0.12), V + d / 2 - back - 0.1, 0.3, 0.18, 0.07)), T["pillow"])
        rim(body)
    elif kind in ("bed", "single"):
        put(C(body), T["bed"])
        put(C(_box_sd(U, V + 0.02, w - 0.07, d - 0.1, 0.03)), "f7f4ee")
        put(C(_box_sd(U, V - d * 0.18, w - 0.05, d * 0.62, 0.04)), "e6ddd0")
        put(C(_box_sd(U, V - d * 0.33, w - 0.02, d * 0.17, 0.02)), T["throw"])
        pillows = 2 if kind == "bed" else 1
        for k in range(pillows):
            px = (k + 0.5) / pillows * (w - 0.16) - (w - 0.16) / 2
            put(C(_box_sd(U - px, V + d / 2 - 0.2, (w - 0.16) / pillows - 0.06, 0.26, 0.06)), "fdfcf9")
            put(C(np.abs(_box_sd(U - px, V + d / 2 - 0.2, (w - 0.16) / pillows - 0.06, 0.26, 0.06)) - 0.004), "c9c1b5")
        rim(body)
    elif kind == "chair":
        put(C(body), T["chair"])
        put(C(_box_sd(U, V + d * 0.36, w * 0.9, d * 0.18, 0.03)), T["chair_back"])
        rim(body, op=0.6)
    elif kind == "coffee":
        put(C(body), T["coffee"])
        put(C(np.hypot(U / (w * 0.42), V / (d * 0.42)) - 1), T["coffee_top"])
        put(C(np.hypot(U - w * 0.1, V + d * 0.08) - min(w, d) * 0.09), "e9e1d4")
        rim(body, op=0.6)
    elif kind in ("table", "desk"):
        put(C(body), T["table"])
        boards = np.minimum((U / 0.18) % 1, 1 - (U / 0.18) % 1) < 0.04
        put(boards.astype(np.float32) * C(body + 0.01), T["table_boards"], 0.6)
        if kind == "desk":
            put(C(_box_sd(U, V + d * 0.05, min(0.34, w * 0.3), min(0.24, d * 0.4), 0.01)), "3a3d40")
        rim(body)
    elif kind in ("counter", "island"):
        put(C(body), "e9e4da")
        put(C(_box_sd(U, V, w - 0.05, d - 0.05, 0.01)), "f1ede5")
        rim(body, width=0.016)
    elif kind == "cabinet":
        put(C(body), T["cabinet"])
        n = max(1, round(w / 0.56))
        for k in range(1, n):
            put(C(np.abs(U + w / 2 - w * k / n) - 0.005), T["cabinet_lines"], 0.8)
        put(C(_segment_sd(U, V, (-w / 2, -d / 2), (w / 2, d / 2), 0.01)), T["cabinet_lines"], 0.5)
        rim(body)
    elif kind in ("sink", "toilet", "tub", "shower"):
        put(C(body), "fbfaf7")
        if kind == "shower":
            grid = (np.minimum((U / 0.1) % 1, 1 - (U / 0.1) % 1) < 0.06) | (np.minimum((V / 0.1) % 1, 1 - (V / 0.1) % 1) < 0.06)
            put(grid.astype(np.float32) * C(body + 0.03), "c9d5d5", 0.8)
            put(C(np.hypot(U, V) - 0.035), "8a918f")
        elif kind == "tub":
            put(C(_box_sd(U, V, w - 0.14, d - 0.14, min(w, d) * 0.3)), "e4ecee")
        elif kind == "toilet":
            put(C(np.hypot(U / (w * 0.32), (V - d * 0.08) / (d * 0.33)) - 1), "e9eeee")
            put(C(_box_sd(U, V + d * 0.36, w * 0.86, d * 0.22, 0.03)), "f4f4f1")
        else:
            put(C(np.hypot(U / (w * 0.36), V / (d * 0.32)) - 1), "e2eaeb")
            put(C(np.hypot(U, V + d * 0.3) - 0.02), "8a918f")
        rim(body, hexcode="8c8880", width=0.014)
    elif kind == "plant":
        r = min(w, d) / 2
        R = np.hypot(U, V)
        ang = np.arctan2(V, U)
        leaf = R - r * (0.82 + 0.18 * np.cos(ang * 9 + 0.6))
        put(C(leaf), "4f6f3f")
        inner = R - r * (0.6 + 0.16 * np.cos(ang * 7 + 2.1))
        put(C(inner), "6f8f52")
        veins = (np.cos(ang * 9 + 0.6) > 0.93) & (R < r * 0.95)
        put(veins.astype(np.float32), "9cb879", 0.7)
        put(C(R - r * 0.18), "3e5a31")
    elif kind == "tv":
        put(C(body), "2e3135")
    elif kind == "car":
        put(C(_box_sd(U, V, w, d, min(w, d) * 0.3)), "8f989e")
        put(C(_box_sd(U, V - d * 0.05, w * 0.8, d * 0.3, 0.1)), "4a565e")
        rim(_box_sd(U, V, w, d, min(w, d) * 0.3))
    elif kind == "stairs":
        put(C(body), "e4dfd6")
        n = max(3, round(d / 0.28))
        steps = np.minimum((V / (d / n) + 0.5) % 1, 1 - (V / (d / n) + 0.5) % 1) < 0.05
        put(steps.astype(np.float32) * C(body), "8c857b", 0.9)
        put(C(_segment_sd(U, V, (0, d * 0.36), (0, -d * 0.36), 0.014)), "5c564e")
        rim(body)
    else:
        put(C(body), "d9cfc0")
        rim(body)


def _shadows(canvas, items, offset=(0.07, 0.1), radius=0.12):
    mask = np.zeros((canvas.h, canvas.w), np.float32)
    for item in items:
        if item["kind"] in SHADOWLESS:
            continue
        found = canvas.grid(_item_box(item, 0.05))
        if found is None:
            continue
        window, X, Y = found
        U, V, w, d = _local(item, X - offset[0], Y - offset[1])
        tall = 1.3 if item["kind"] in ("cabinet", "plant", "bed", "counter") else 1.0
        mask[window] = np.maximum(mask[window], canvas.cover(_silhouette(item, U, V, w, d)) * tall)
    return np.clip(_blur(mask, radius * canvas.ppm), 0, 1.3)


# ---------------------------------------------------------------------------


def pack_tones(palette):
    """Furniture tones for the plan from a furniture pack's palette (sRGB hex by key)."""
    p = {k: v.lstrip("#") for k, v in (palette or {}).items() if isinstance(v, str)}
    pick = lambda *keys: next((p[k] for k in keys if k in p), None)  # noqa: E731
    roles = {
        "rug": pick("rug"), "rug_field": pick("rug"), "rug_border": pick("stripe", "rug"),
        "sofa": pick("sofa", "seat", "linen"), "cushion": pick("sofa", "seat", "linen"),
        "cushion_seam": pick("oak", "walnut"), "pillow": pick("velvet", "rust"),
        "bed": pick("walnut", "oak"), "throw": pick("blanket", "velvet"),
        "chair": pick("oak", "walnut"), "chair_back": pick("walnut", "oak"),
        "coffee": pick("walnut", "oak"), "coffee_top": pick("oak", "walnut"),
        "table": pick("oak", "ash"), "table_boards": pick("walnut", "oak"),
        "cabinet": pick("ash", "oak"), "cabinet_lines": pick("walnut", "oak"),
    }
    def shade(hexcode, k):
        """Towards white for k > 0, towards black for k < 0."""
        rgb_ = [int(hexcode[i : i + 2], 16) for i in (0, 2, 4)]
        return "".join(
            f"{round(c + (255 - c) * k if k > 0 else c * (1 + k)):02x}" for c in rgb_
        )

    # The rug field is a lighter shade of the pack's rug and the sofa frame a darker
    # shade of its seat cushions, as in the default drawing.
    if roles["rug_field"]:
        roles["rug_field"] = shade(roles["rug_field"], 0.22)
    if roles["sofa"]:
        roles["sofa"] = shade(roles["sofa"], -0.22)
    return {k: v for k, v in roles.items() if v}


def render(level, entry=None, tones=None, ppm=110, max_side=3600, furniture=None):
    """Return (rgba, box): premultiplied linear float32 RGBA and its plan box (x0, y0, x1, y1).

    ``tones`` are the four plank colours (sRGB hex); ``entry`` is the tour's entrance
    opening, whose leaf swings like the modelled door.
    """
    box = bounds(level)
    span = max(box[2] - box[0], box[3] - box[1])
    ppm = min(ppm, max_side / span)
    canvas = Canvas(box, ppm)
    full = canvas.full()
    points = [(x, y) for a, b, c, d, _ in level["walls"] for x, y in ((a, b), (c, d))] or [
        (r["rect"][0] + r["rect"][2] / 2, r["rect"][1] + r["rect"][3] / 2) for r in level["rooms"]
    ]
    centre = (
        (min(p[0] for p in points) + max(p[0] for p in points)) / 2,
        (min(p[1] for p in points) + max(p[1] for p in points)) / 2,
    )
    walls = _wall_mask(canvas, level)
    # The house's own soft shadow on the sheet.
    footprint = walls.copy()
    for room in level["rooms"]:
        x, y, w, d = room["rect"]
        found = canvas.grid((x, y, x + w, y + d), pad=0)
        if found:
            window, X, Y = found
            footprint[window] = np.maximum(footprint[window], canvas.cover(_box_sd(X - x - w / 2, Y - y - d / 2, w, d)))
    shift = (int(0.22 * ppm), int(0.3 * ppm))
    cast = np.zeros_like(footprint)
    cast[shift[1]:, shift[0]:] = footprint[: canvas.h - shift[1], : canvas.w - shift[0]]
    cast = _blur(cast, 0.35 * ppm)
    canvas.put(full[0], cast, np.zeros(3, np.float32), 0.32)

    _floor(canvas, level, tones or DEFAULT_PLANKS)
    floor = np.clip(footprint - walls, 0, 1)
    # Soft shade along every wall, as a rendered plan has in its corners.
    shade = _blur(walls, 0.22 * ppm)
    canvas.color *= (1 - 0.42 * np.clip(shade * 1.6, 0, 1) * floor)[..., None]
    items = level.get("items", [])
    for item in items:
        if item["kind"] == "rug":
            _draw_item(canvas, item, furniture)
    canvas.color *= (1 - 0.38 * np.clip(_shadows(canvas, items), 0, 1) * floor)[..., None]
    for item in items:
        if item["kind"] != "rug":
            _draw_item(canvas, item, furniture)
    canvas.put(full[0], walls, rgb(POCHE))
    _openings(canvas, level, centre, entry)
    rgba = np.empty((canvas.h, canvas.w, 4), np.float32)
    alpha = np.clip(canvas.alpha, 0, 1)
    straight = np.clip(canvas.color / np.maximum(alpha, 1e-6)[..., None], 0, 1)
    rgba[..., :3] = vivid(linear(straight)) * alpha[..., None]
    rgba[..., 3] = alpha
    x0, y0 = canvas.x0, canvas.y0
    return rgba, (x0, y0, x0 + canvas.w / ppm, y0 + canvas.h / ppm)


def labels(level, cap=0.27):
    """One label per room name: name, area in m², plan position and text height."""
    groups = {}
    for room in level["rooms"]:
        groups.setdefault(room["name"], []).append(room)
    blockers = [
        it["rect"] for it in level.get("items", []) if it["kind"] not in ("rug",)
    ]
    out = []
    for name, rooms in groups.items():
        if not name or not name.strip():
            continue
        area = sum(r["rect"][2] * r["rect"][3] for r in rooms)
        x, y, w, d = max((r["rect"] for r in rooms), key=lambda r: r[2] * r[3])
        if w * d < 1.2 or min(w, d) < 0.9:
            continue
        size = min(cap, (w - 0.3) / max(1, 0.6 * len(name)), d * 0.18)
        if size < 0.09:
            continue
        best, score = (x + w / 2, y + d / 2), -1e9
        for i in range(9):
            for j in range(9):
                px = x + 0.25 + (w - 0.5) * i / 8
                py = y + 0.25 + (d - 0.5) * j / 8
                half = 0.32 * size * len(name)
                clear = min(
                    [
                        max(a - (px + half), px - half - (a + b), c - (py + 1.8 * size), py - size - (c + e))
                        for a, c, b, e in blockers
                    ]
                    or [1.0]
                )
                edge = min(px - half - x, x + w - px - half, py - size - y, y + d - py - 1.8 * size)
                s = min(clear, 0.6) + min(edge, 0.3) + min(0.0, edge - 0.25) - 0.12 * math.hypot(px - x - w / 2, py - y - d / 2)
                if s > score:
                    best, score = (px, py), s
        out.append({"name": name, "area": round(area, 1), "x": best[0], "y": best[1], "size": size})
    return out
