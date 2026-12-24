"""Procedural, editable furnishings. Each piece faces local -Y."""

from math import cos, pi, sin

from mathutils import Matrix

from planfilm import blend_soft


def leaves(model, x, y, z, radius, size, count):
    """A tall leader and splayed shoots. Batch blades by colour for assembly."""
    from mathutils import Vector

    origin = model.datum.translation
    phase = origin.x * 3.19 + origin.y * 5.33 + x * 11.5 - y * 8.9
    broad = sin(phase) < 0.12
    tall = count > 16
    buckets = {key: ([], []) for key in ("leaf", "leaf2", "leaf3")}
    stalks, joints = [], []

    def tube(path, bottom, tip):
        # Parallel transport keeps the cross sections aligned on a curved stem.
        across = Vector((1, 0, 0))
        for i, centre in enumerate(path):
            axis = (path[min(i + 1, len(path) - 1)] - path[max(0, i - 1)]).normalized()
            if abs(axis.dot(across)) > 0.999:
                across = axis.orthogonal().normalized()
            normal = axis.cross(across).normalized()
            across = normal.cross(axis)
            r = bottom + (tip - bottom) * i / (len(path) - 1)
            k = len(stalks)
            for j in range(6):
                angle = j * pi / 3
                stalks.append(centre + r * (across * cos(angle) + normal * sin(angle)))
            if i:
                joints.extend(blend_soft.links(range(k - 6, k), range(k, k + 6)))

    # Preserve three random draws per blade, including the smaller lateral crowns.
    for shoot, n in enumerate([count, 9, 9, 9] if tall else [count]):
        direction = phase + shoot * 2.094
        spread = 0.39 if shoot else 0.085
        length = 0.755 if not shoot else (0.47 + 0.128 * shoot) * 0.81
        if not tall:
            length = 0.58

        def stem(t, direction=direction, spread=spread, length=length):
            angle = direction + 0.46 * sin(t * 3.9 + phase)
            offset = radius * spread * (0.19 + 0.81 * t**1.4)
            return Vector((x + offset * cos(angle), y + offset * sin(angle), z + size * t * length))

        tube(
            [stem(i / 14) for i in range(15)], radius * (0.022 if shoot else 0.031), radius * 0.005
        )
        for j in range(n):
            a = direction + 2.4 * j + model.rng.uniform(-0.21, 0.21)
            growth = model.rng.uniform(0.82, 1.08)
            tilt = model.rng.uniform(-0.095, 0.095)
            f = j / max(1, n - 1)
            base = stem((0.22 if tall else 0.09) + (0.78 if tall else 0.91) * f)
            # The youngest growth is smaller and points upwards. Outer leaves sag.
            reach = radius * (0.57 if shoot else 0.88) * growth * (1 - 0.57 * f**3)
            width = radius * (0.175 if broad else 0.112) * growth * (1 - 0.32 * f**3)
            if shoot:
                width *= 0.78
            rise = size * (0.045 + 0.174 * f + tilt) * (0.75 if tall else 1.32)
            fall = size * (0.204 if tall else 0.192) * (1 - f) ** 1.26
            lateral = Vector((-sin(a), cos(a), 0))
            forward = Vector((cos(a), sin(a), 0))
            vertical = Vector((0, 0, 1))
            bend = sin(a * 3.7 + phase)
            node = base + forward * (reach * 0.24) + vertical * (rise * 0.28)
            tube([base, node], radius * 0.009, radius * 0.005)
            tone = "leaf2" if f > 0.88 or cos(a * 8) > 0.85 else "leaf3" if f < 0.28 else "leaf"
            points, faces = buckets[tone]
            sides = (-1, -0.47, -0.045, 0, 0.045, 0.47, 1)
            stride = len(sides)
            for step in range(12):
                t = step / 11
                centre = (
                    node
                    + forward * (0.76 * reach * t)
                    + lateral * (0.17 * bend * reach * t * t)
                    + vertical * (0.72 * rise * t + 0.094 * size * sin(t * pi) - fall * t * t)
                )
                span = (
                    width * (0.012 + sin(t * pi) ** (0.64 if broad else 0.89)) * (1.16 - 0.32 * t)
                )
                twist = 0.65 * bend * (0.3 + t)
                for col, side in enumerate(sides):
                    # A raised midrib, cupped lamina and twisting margin.
                    across = side * span
                    ruffle = 0.069 * sin(14 * t + a + side) * side**4
                    relief = span * (0.21 * abs(side) + 0.059 * (side == 0) + ruffle)
                    points.append(
                        centre
                        + lateral * (across * cos(twist))
                        + vertical * (relief + across * sin(twist))
                    )
                    k = len(points) - 1
                    if step and col:
                        faces.append((k - stride - 1, k - 1, k, k - stride))
    model.mesh(stalks, joints, "Shoots", Matrix.Identity(4), "leaf3", smooth=True)
    for mat, (points, faces) in buckets.items():
        if faces:
            model.mesh(points, faces, "Foliage", Matrix.Identity(4), mat, smooth=True)


def plant(model, x, y, z, w, h, n=18):
    """Wheel-thrown planter, recessed foot, rolled lip and visible potting soil."""
    origin = model.datum.translation
    phase = sin(origin.x * 5.13 - origin.y * 2.39 + x + y)
    r = w * (0.254 + 0.014 * phase)
    height = min(h * (0.253 + 0.026 * phase), 2.1 * r)
    # Return the profile down the inside of the rim so it reads as a hollow vessel.
    profile = [
        (0.61, 0),
        (0.69, 0),
        (0.7, 0.035),
        (0.76, 0.041),
        (0.81, 0.073),
        (0.86, 0.13),
        (0.92 + 0.05 * phase, 0.36),
        (0.98, 0.78),
        (0.992, 0.943),
        (1, 0.965),
        (1, 0.984),
        (0.985, 0.998),
        (0.945, 1),
        (0.923, 0.989),
        (0.918, 0.968),
        (0.9, 0.836),
        (0.88, 0.81),
    ]
    blend_soft.lathe(
        model,
        x,
        y,
        z,
        [(u * r, v * height) for u, v in profile],
        "earth" if phase < -0.6 else "ceramic",
        n=48,
    )
    model.round(x, y, z + 0.85 * height, r * 1.834, r * 1.834, 0.052 * height, "soil")
    leaves(model, x, y, z + 0.893 * height, 0.5 * w, h - 0.893 * height, n)


def books(model, x, y, z, k):
    b = model.box
    base = model.datum
    for i, mat in enumerate(("ocean", "paper", "earth")[:k]):
        model.datum = base @ blend_soft.pose(
            (x + 0.012 * i, y - 0.01 * i, z), (0, 0, -0.129 + i * 0.211)
        )
        w, d, h = 0.242 - 0.021 * i, 0.334 - 0.029 * i, 0.034 - 0.004 * i
        for offset in (0, h - 0.003):
            b(0, 0, offset, w, d, 0.003, mat, 0.001)
        b(0, 0, 0.003, w - 0.006, d - 0.009, h - 0.006, "cotton", 0.002)
        b(-w / 2 + 0.002, 0, 0, 0.008, d, h, mat, 0.003)
        for s in (-1, 1):
            b(
                -w / 2 - 0.002,
                s * d * 0.36,
                0.003,
                0.001,
                0.006,
                h - 0.006,
                "brass",
                0.001,
            )
        if i == k - 1:
            model.round(0.012, 0.022, h, 0.13, 0.13, 0.0006, "earth" if i == 1 else "paper")
            b(-0.013, 0.002, h + 0.0006, 0.05, 0.119, 0.0007, "ocean", 0)
        z += h
    model.datum = base


def fridge(model, w, d):
    """A fridge-freezer column at the end of a kitchen run: white doors, bottom freezer."""
    b = model.box
    a, half = w / 2, d / 2
    h = 1.84
    b(0, 0.012, 0, w - 0.05, d - 0.07, 0.07, "black")
    b(0, 0, 0.07, w, d, h - 0.07, "ceramic", 0.014)
    # The seam between fridge and freezer doors and the shadow gap above the plinth.
    b(0, -half - 0.001, 0.64, w - 0.01, 0.006, 0.008, "black")
    # Tall pull on the fridge door, short one on the freezer drawer, both on the same side.
    b(-a + 0.06, -half - 0.02, 0.86, 0.022, 0.03, 0.62, "black", 0.008)
    b(-a + 0.06, -half - 0.02, 0.30, 0.022, 0.03, 0.26, "black", 0.008)
    b(0, 0, h - 0.004, w - 0.02, d - 0.02, 0.006, "ceramic")


def build(model, kind, w, d, storey, room=None):
    b, c = model.box, model.round
    a, half_depth = w / 2, d / 2
    signs = (-1, 1)

    def legs(height, margin=0.09, thick=0.05, mat="walnut"):
        for u in signs:
            for v in signs:
                b(u * (a - margin), v * (half_depth - margin), 0, thick, thick, height, mat)

    if kind == "rug":
        b(0, 0, 0.001, w, d, 0.017, "rug")
        for s in signs:
            for off, width, mat in (
                (0.045, 0.013, "stripe"),
                (0.09, 0.032, "linen"),
                (0.13, 0.007, "stripe"),
            ):
                b(0, s * (half_depth - off), 0.018, w - 0.08, width, 0.002, mat)
                b(s * (a - off), 0, 0.018, width, d - 2 * off - 0.007, 0.002, mat)
            for j in range(int(w / 0.027)):
                b(
                    -a + 0.015 + j * 0.027,
                    s * (half_depth + 0.007),
                    0.002,
                    0.017,
                    0.036,
                    0.006,
                    "linen",
                )
    elif kind in ("bed", "single"):
        blend_soft.bedding(model, w, d, kind == "single")
    elif kind == "sofa":
        blend_soft.sofa(model, w, d)
    elif kind == "chair" and w > 0.74:
        blend_soft.lounge(model, w, d)
    elif kind == "chair":
        blend_soft.dining_chair(model, w, d)
    elif kind in ("coffee", "desk", "table"):
        coffee = kind == "coffee"
        h = 0.39 if coffee else 0.76
        blend_soft.table(model, w, d, h, coffee)
        if kind == "desk":
            b(0, 0.045, h, 0.34, 0.23, 0.018, "sage")
            b(0, 0.16, h + 0.009, 0.337, 0.014, 0.231, "black", 0.006, (-0.17, 0, 0))
            b(0, 0.152, h + 0.024, 0.32, 0.014, 0.204, "sky", 0.006, (-0.17, 0, 0))
            b(0, 0.03, h + 0.018, 0.31, 0.125, 0.005, "black")
            plant(model, -a + 0.106, half_depth - 0.118, h, 0.23, 0.32, 9)
        elif coffee:
            books(model, -0.17 * w, -0.05, h, 2)
            blend_soft.coffee_tray(model, 0.216 * w, 0.03, h)
        else:
            plant(model, 0, 0, h, 0.284, 0.327, 10)
            if w > 0.75 and d > 0.63:
                n = max(1, round(w / 0.862))
                for s in signs:
                    for j in range(n):
                        x = ((j + 0.5) / n - 0.5) * w
                        blend_soft.place_setting(model, x, s * (half_depth - 0.202), h, s)
    elif kind == "cabinet" and room == "bedroom" and max(w, d) < 0.78:
        legs(0.145, 0.069, 0.036)
        b(0, 0, 0.116, w, d, 0.398, "walnut", 0.016)
        for j in range(2):
            b(0, -half_depth, 0.141 + 0.175 * j, w - 0.033, 0.023, 0.158, "ash", 0.007)
            c(0, -half_depth - 0.021, 0.203 + 0.175 * j, 0.027, 0.027, 0.027, "brass", ball=True)
        b(0, 0, 0.511, w + 0.008, d + 0.007, 0.022, "marble")
        c(0, 0, 0.533, 0.163, 0.163, 0.027, "brass")
        c(0, 0, 0.555, 0.028, 0.028, 0.187, "brass")
        c(0, 0, 0.63, 0.12, 0.12, 0.081, "walnut")
        c(0, 0, 0.697, 0.228, 0.228, 0.229, "opal", ball=True)
    elif kind == "counter" and room not in ("kitchen", "other", None):
        legs(0.149, 0.067, 0.044)
        b(0, 0, 0.135, w - 0.02, d - 0.025, 0.481, "walnut", 0.013)
        n = max(1, round(w / 0.55))
        for j in range(n):
            x = ((j + 0.5) / n - 0.5) * w
            b(x, -half_depth, 0.148, w / n - 0.016, 0.034, 0.441, "ash", 0.009)
            b(x, -half_depth - 0.021, 0.47, 0.147, 0.026, 0.013, "brass")
        b(0, 0, 0.611, w, d, 0.045, "marble")
        books(model, -w * 0.234, 0, 0.656, 3)
        plant(model, w * 0.338, 0, 0.656, min(d * 0.811, w * 0.291), 0.457, 12)
        c(w * 0.119, 0, 0.656, 0.178, 0.178, 0.23, "ceramic", ball=True)
        c(w * 0.119, 0, 0.831, 0.077, 0.077, 0.098, "ceramic")
    elif kind == "cabinet" and room == "kitchen" and 0.55 <= w <= 0.82:
        fridge(model, w, d)
    elif kind in ("island", "counter", "cabinet", "tv", "sink"):
        tall = kind == "cabinet"
        h = min(2.19, storey - 0.2) if tall else 0.435 if kind == "tv" else 0.90
        if kind == "sink":
            # A sink may stand in a counter or island: two tops in one plane render black.
            h += 0.001
        b(0, 0.024, 0, w - 0.08, d - 0.072, 0.127, "walnut")
        b(0, 0.009, 0.108, w - 0.024, d - 0.035, h - 0.16, "oak" if tall else "sage")
        n = max(1, round(w / 0.56))
        for j in range(n):
            x = ((j + 0.5) / n - 0.5) * w
            b(
                x,
                -half_depth + 0.017,
                0.113,
                w / n - 0.01,
                0.033,
                h - 0.176,
                "ash" if tall else "ocean",
            )
            b(
                x if not tall else x + (w / n * 0.31),
                -half_depth - 0.015,
                h * 0.71,
                0.14 if not tall else 0.014,
                0.027,
                0.014 if not tall else 0.33,
                "brass",
            )
        b(
            0,
            0,
            h - 0.063,
            w,
            d,
            0.063,
            "oak" if tall or kind == "tv" else "marble",
            0.009,
        )
        if kind == "tv":
            b(0, 0, h, 0.4, 0.137, 0.055, "black")
            b(0, 0, h + 0.046, w * 0.87, 0.041, w * 0.49, "black", 0.016)
            b(0, -0.021, h + 0.069, w * 0.84, 0.006, w * 0.46, "screen")
        elif kind == "sink":
            c(0, -0.044, h, 0.78 * w, 0.65 * d, 0.132, "ceramic")
            c(0, -0.044, h + 0.128, 0.665 * w, 0.55 * d, 0.006, "tile")
            c(0, -0.044, h + 0.134, 0.049, 0.049, 0.006, "black")
            c(0, half_depth - 0.079, h, 0.031, 0.031, 0.27, "brass")
            b(0, half_depth - 0.149, h + 0.24, 0.031, 0.165, 0.03, "brass")
        elif kind == "counter" and w > 0.93:
            b(-a + 0.44, 0, h, 0.603, d * 0.775, 0.014, "black")
            for u in signs:
                for v in signs:
                    x, y = -a + 0.44 + u * 0.145, v * d * 0.178
                    c(x, y, h + 0.014, 0.177, 0.177, 0.006, "slate")
                    c(x, y, h + 0.02, 0.163, 0.163, 0.005, "black")
            if w > 1.31:
                plant(model, a - 0.205, 0.044, h, 0.325, 0.399, 9)
        elif kind == "island":
            b(0.17 * w, 0, h, 0.334, 0.441, 0.025, "oak", 0.012, (0, 0, 0.19))
            c(-0.17 * w, 0.037, h, 0.333, 0.333, 0.14, "ceramic", ball=True)
            for i in range(5):
                c(
                    -0.17 * w + 0.097 * cos(i * 1.256),
                    0.037 + 0.097 * sin(i * 1.256),
                    h + 0.077,
                    0.105,
                    0.105,
                    0.097,
                    "leaf2" if i % 2 else "earth",
                    ball=True,
                )
    elif kind == "plant":
        plant(model, 0, 0, 0, min(w, d), min(1.67, 1.95 * min(w, d)), 23)
    elif kind == "toilet":
        c(0, -0.105, 0, w * 0.73, d * 0.53, 0.359, "ceramic")
        b(0, half_depth - 0.097, 0.101, w, 0.196, 0.693, "ceramic", 0.054)
        c(0, -0.073, 0.306, w, d * 0.777, 0.121, "ceramic")
        c(0, -0.091, 0.424, w * 0.94, d * 0.725, 0.043, "trim")
        c(0, half_depth - 0.097, 0.793, 0.06, 0.06, 0.006, "brass")
    elif kind in ("shower", "tub"):
        h = 0.54 if kind == "tub" else 0.072
        b(0, 0, 0, w, d, h, "ceramic", 0.034)
        b(0, 0, h, w - 0.109, d - 0.113, 0.009, "tile", 0.004)
        c(0, half_depth - 0.152, h + 0.009, 0.084, 0.084, 0.005, "black")
        if kind == "shower":
            b(0, half_depth - 0.073, h, 0.029, 0.029, 1.984, "black")
            b(0, half_depth - 0.211, h + 1.971, 0.029, 0.304, 0.029, "black")
            c(0, half_depth - 0.363, h + 1.942, 0.233, 0.233, 0.036, "brass")
    elif kind == "car":
        b(0, 0, 0.241, w * 0.97, d, 0.628, "sage", 0.286)
        b(0, 0.198, 0.667, w * 0.81, d * 0.594, 0.734, "screen", 0.29)
        b(0, 0.25, 1.31, w * 0.664, d * 0.382, 0.125, "sage", 0.06)
        for u in signs:
            for v in signs:
                c(
                    u * (a - 0.118),
                    v * half_depth * 0.65,
                    0,
                    0.629,
                    0.239,
                    0.629,
                    "black",
                    (0, pi / 2, 0),
                )
            b(
                u * w * 0.301,
                -half_depth + 0.081,
                0.48,
                w * 0.205,
                0.115,
                0.113,
                "ceramic",
                0.046,
            )
