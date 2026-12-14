"""Validate a ground-floor camera path against the plan's wall geometry."""

import math


def _wall_interval(start, finish, length, depth):
    """Clip the segment to a wall footprint in wall-local coordinates."""
    first, last = 0.0, 1.0
    for a, b, low, high in zip(start[:2], finish[:2], (-depth, -depth), (length + depth, depth)):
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


def validate_tour(plan):
    """Return (x, y, width, height) of the entrance in an otherwise validated plan."""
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
        raise ValueError("Tur girişi yatay bir duvardaki kapı veya geçit olmalı.")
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
        raise ValueError("Kamera girişin dışından (+y) başlamalı ve içeri geçmeli.")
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

    apertures = {}
    for opening in openings:
        if opening["kind"] != "window":
            apertures.setdefault(opening["wall"], []).append(_aperture(opening))
    for index, (x0, y0, x1, y1, thickness) in enumerate(walls):
        length = math.hypot(x1 - x0, y1 - y0)
        u, v = (x1 - x0) / length, (y1 - y0) / length
        local = [((x - x0) * u + (y - y0) * v, (y - y0) * u - (x - x0) * v, z) for x, y, z in path]
        for segment, (start, finish) in enumerate(zip(local, local[1:]), 1):
            interval = _wall_interval(start, finish, length, thickness / 2)
            if interval is None:
                continue
            points = [_point(start, finish, t) for t in interval]
            if index in rails and all(z > 0.94 for _, _, z in points):
                continue
            if not any(_fits(points, aperture) for aperture in apertures.get(index, [])):
                raise ValueError(f"Rota parçası {segment}, {index + 1}. duvarla çakışıyor.")

    if path[0][1] <= path[1][1]:
        raise ValueError("İlk rota parçası girişe doğru ilerlemeli.")
    return entry_x + direction * entry["offset"], entry_y, entry["width"], entry.get("height", 2.18)
