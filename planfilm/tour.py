"""Validate a ground-floor camera path against walls, openings and cabinets."""

import math

if __package__:
    from . import orient
else:  # Blender imports the scripts directly.
    import orient


def _clip_interval(start, finish, lower, upper):
    """Return the part of the segment inside a 2D footprint or a 3D box."""
    first, last = 0.0, 1.0
    for a, b, low, high in zip(start, finish, lower, upper):
        if a == b:
            if not low <= a <= high:
                return None
            continue
        entry, exit = sorted(((low - a) / (b - a), (high - a) / (b - a)))
        first, last = max(first, entry), min(last, exit)
        if first > last:
            return None
    return first, last


def _point(start, finish, t):
    return tuple(a + (b - a) * t for a, b in zip(start, finish))


def _aperture(opening):
    center, width = opening["offset"], opening["width"]
    sill = opening.get("sill", 0)
    height = opening.get("height", 2.18)
    jamb, lintel, threshold = (0.044, 0.05, 0.009) if opening["kind"] == "door" else (0, 0, 0)
    return (
        center - width / 2 + jamb,
        center + width / 2 - jamb,
        max(sill, threshold),
        sill + height - lintel,
    )


def _fits(points, aperture):
    left, right, sill, head = aperture
    return all(left < x < right and sill < z < head for x, _, z in points)


def _cabinet_parts(w, d, height, bedside):
    """Local bounds matching blend_furniture.build, with z at each part's base."""
    if bedside:
        for side in (-1, 1):
            for end in (-1, 1):
                yield side * (w / 2 - 0.069), end * (d / 2 - 0.069), 0, 0.036, 0.036, 0.145
        yield 0, 0, 0.116, w, d, 0.398
        for i in range(2):
            yield 0, -d / 2, 0.141 + i * 0.175, w - 0.033, 0.023, 0.158
            yield 0, -d / 2 - 0.021, 0.203 + i * 0.175, 0.027, 0.027, 0.027
        yield 0, 0, 0.511, w + 0.008, d + 0.007, 0.022
        # The lamp sits at the centre, leaving the sides clear above the table.
        yield 0, 0, 0.533, 0.163, 0.163, 0.027
        yield 0, 0, 0.555, 0.028, 0.028, 0.187
        yield 0, 0, 0.63, 0.12, 0.12, 0.081
        yield 0, 0, 0.697, 0.228, 0.228, 0.229
        return
    h = min(2.19, height - 0.2)
    yield 0, 0.024, 0, w - 0.08, d - 0.072, 0.127
    yield 0, 0.009, 0.108, w - 0.024, d - 0.035, h - 0.16
    yield 0, 0, h - 0.063, w, d, 0.063
    count = max(1, round(w / 0.56))
    for i in range(count):
        x = ((i + 0.5) / count - 0.5) * w
        yield x, -d / 2 + 0.017, 0.113, w / count - 0.01, 0.033, h - 0.176
        yield x + w / count * 0.31, -d / 2 - 0.015, h * 0.71, 0.014, 0.027, 0.33


def _check_cabinets(ground, path):
    for index, item in enumerate(ground["items"], 1):
        if item["kind"] != "cabinet":
            continue
        x, y, w, d = item["rect"]
        cx, cy = x + w / 2, y + d / 2
        # Match the first room containing the centre, as in blender_scene.furnish.
        room = next(
            (
                r["kind"]
                for r in ground["rooms"]
                for u, v, a, b in [r["rect"]]
                if u <= cx <= u + a and v <= cy <= v + b
            ),
            None,
        )
        bedside = room == "bedroom" and max(w, d) < 0.78
        # rect is already rotated on the plan. Transform the path to the model's
        # local axes (front = -Y) before testing doors and protruding handles.
        angle = item.get("rotation", 0)
        c, s = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}[angle]
        if s:
            w, d = d, w
        local = [
            ((px - cx) * c + (py - cy) * s, (px - cx) * s - (py - cy) * c, pz)
            for px, py, pz in path
        ]
        for segment, (start, finish) in enumerate(zip(local, local[1:]), 1):
            # Include the lamp and handles even on very narrow items.
            limit = w / 2 + 0.115, d / 2 + 0.115
            if _clip_interval(start, finish, (-limit[0], -limit[1]), limit) is None:
                continue
            for u, v, z, a, b, h in _cabinet_parts(w, d, ground["height"], bedside):
                if min(a, b, h) < 0.0001:
                    continue
                lower = u - a / 2, v - b / 2, z
                upper = u + a / 2, v + b / 2, z + h
                if _clip_interval(start, finish, lower, upper) is not None:
                    raise ValueError(f"Rota parçası {segment} dolapla çakışıyor (eşya {index}).")


def _check_walls(level, path, margin=0, offset=0):
    """Clip the actual path against wall thickness, including the height of each storey."""
    apertures = {}
    for opening in level["openings"]:
        if opening["kind"] != "window":
            x, u, z, top = _aperture(opening)
            apertures.setdefault(opening["wall"], []).append(
                (x + margin, u - margin, z + margin, top - margin)
            )
    rails = set(level.get("parapets", []))
    for index, (x0, y0, x1, y1, thickness) in enumerate(level["walls"]):
        length = math.hypot(x1 - x0, y1 - y0)
        u, v = (x1 - x0) / length, (y1 - y0) / length
        depth = thickness / 2 + margin
        top = 0.94 if index in rails else level["height"]
        local = [((x - x0) * u + (y - y0) * v, (y - y0) * u - (x - x0) * v, z) for x, y, z in path]
        for n, (start, finish) in enumerate(zip(local, local[1:]), offset + 1):
            if min(start[1], finish[1]) > depth or max(start[1], finish[1]) < -depth:
                continue
            interval = _clip_interval(
                start, finish, (-depth, -depth, -margin), (length + depth, depth, top + margin)
            )
            if interval is None:
                continue
            points = [_point(start, finish, t) for t in interval]
            if not any(_fits(points, aperture) for aperture in apertures.get(index, [])):
                where = f"Yürüyüş, {n}. kare" if offset else f"Rota parçası {n}"
                raise ValueError(f"{where}, {index + 1}. duvarla çakışıyor.")


def validate_tour(plan):
    """Return (x, y, width, height) of the entrance in an otherwise validated plan.

    An entrance on the right, top or left facade is checked in a quarter-turned
    copy where it faces +Y, so every rule is shared; the centre is returned in
    the coordinates of the given plan, which is never modified.
    """
    turned, frame = orient.canonical(plan)
    if frame is None:
        return _validate_front(plan)
    x, y, width, height = _validate_front(turned)
    return (*frame.inverse().point((x, y)), width, height)


def _validate_front(plan):
    tour = plan.get("tour")
    if not isinstance(tour, dict):
        raise ValueError("Tur için giriş ve kamera rotası gerekli.")
    ground = plan["floors"][0]
    openings = ground["openings"]
    entry_index = tour.get("entry")
    if type(entry_index) is not int or not 0 <= entry_index < len(openings):
        raise ValueError("Tur girişi zemin kattaki bir açıklığı göstermeli.")
    entry = openings[entry_index]
    walls = ground["walls"]
    rails = set(ground.get("parapets", []))
    entry_wall = entry["wall"]
    entry_x, entry_y, wall_end_x, wall_end_y, thickness = walls[entry_wall]
    if (
        entry["kind"] not in ("door", "passage")
        or abs(wall_end_y - entry_y) >= 0.0001
        or entry_wall in rails
    ):
        raise ValueError(
            "Tur girişi dış cephedeki bir kapı veya geçit olmalı; içi oda, dışı bahçe olmalı."
        )
    direction = 1 if wall_end_x > entry_x else -1
    path = tour.get("path")
    height = ground["height"]
    if not isinstance(path, list) or not 4 <= len(path) <= 24:
        raise ValueError("Kamera rotası 4–24 nokta içermeli.")
    for point in path:
        if (
            not isinstance(point, list)
            or len(point) != 3
            or any(
                type(value) not in (float, int) or not -math.inf < value < math.inf
                for value in point
            )
            or not 0 < point[2] < height
        ):
            raise ValueError(
                "Rota noktaları metre cinsinden [x, y, z] olmalı ve kat yüksekliğine sığmalı."
            )

    target = tour.get("target", ground.get("camera", {}).get("target"))
    if "target" in tour or target is not None:
        if (
            not isinstance(target, list)
            or len(target) != 3
            or any(type(v) not in (int, float) or not -math.inf < v < math.inf for v in target)
            or math.dist(path[-1], target) < 0.05
        ):
            raise ValueError(
                "Tur hedefi kameradan ayrı, metre cinsinden geçerli bir [x, y, z] olmalı."
            )
    if path[0][1] <= entry_y + thickness / 2 or path[-1][1] >= entry_y - thickness / 2:
        raise ValueError("Kamera girişin dışından başlamalı ve içeri geçmeli.")
    ex, ey, _ = path[-1]
    if not any(
        r["kind"] != "terrace" and u <= ex <= u + a and v <= ey <= v + b
        for r in ground["rooms"]
        for u, v, a, b in [r["rect"]]
    ):
        raise ValueError("Kamera rotası zemin katta bir odada sonlanmalı.")
    segments = list(zip(path, path[1:]))
    before, after = next((a, b) for a, b in segments if a[1] > entry_y >= b[1])
    x, _, z = _point(before, after, (entry_y - before[1]) / (after[1] - before[1]))
    if not _fits((((x - entry_x) * direction, 0, z),), _aperture(entry)):
        raise ValueError("Kamera rotası seçilen girişten geçmeli.")

    _check_walls(ground, path)

    if path[0][1] <= path[1][1]:
        raise ValueError("İlk rota parçası girişe doğru ilerlemeli.")
    _check_cabinets(ground, path)
    return entry_x + direction * entry["offset"], entry_y, entry["width"], entry.get("height", 2.18)
