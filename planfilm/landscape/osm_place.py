"""Fit a local map to the plot. The same placement is used by Studio and the command line."""

import math

from . import around, osm_file, plot


def _box(ring):
    x, y = zip(*ring)
    return min(x), min(y), max(x), max(y)


def _along(a, b, ring, gap):
    """Cut the road at the two distances from the outline. Work along the road in metres."""
    length = math.dist(a, b)
    if length < 1e-7:
        return
    dx, dy = (b[0] - a[0]) / length, (b[1] - a[1]) / length

    def point(t):
        return [round(a[0] + dx * t, 4), round(a[1] + dy * t, 4)]

    local = [((x - a[0]) * dx + (y - a[1]) * dy, (y - a[1]) * dx - (x - a[0]) * dy) for x, y in ring]
    cuts = {0, length}
    # The boundary at a given distance consists of parallel sides and arcs about the corners.
    for (x, y), (u, v) in plot._sides(local):
        w, h = u - x, v - y
        size = math.hypot(w, h)
        for radius in (gap, around.FAR - 0.002):
            if abs(y) < radius:
                reach = math.sqrt(radius ** 2 - y ** 2)
                cuts.update((x - reach, x + reach))
            if abs(h) > 1e-10:
                for off in (-radius / size, radius / size):
                    t = -(y + w * off) / h
                    if 0 <= t <= 1:
                        cuts.add(x + t * w - h * off)
    cuts = sorted(t for t in cuts if 0 <= t <= length)
    for lo, hi in zip(cuts, cuts[1:]):
        if hi - lo > 1e-8 and gap <= -plot.room(ring, *point((lo + hi) / 2)) <= around.FAR - 0.002:
            yield point(lo), point(hi)


def _pieces(line, ring, gap):
    part = []
    for a, b in zip(line, line[1:]):
        for p, q in _along(a, b, ring, gap):
            if p == q:
                continue
            if not part or p != part[-1]:
                if len(part) > 1:
                    yield part
                part = [p]
            elif len(part) > 1 and part[-1] != a:
                # Ignore cuts from a more distant side along this same segment.
                part.pop()
            part.append(q)
    if len(part) > 1:
        yield part


def _valid(own, group, item):
    try:
        around.check({"site": {"plot": own, "around": {group: [item]}}})
        return True
    except ValueError:
        return False


def _roads(roads, put, ring, own, obstacles, omitted):
    candidates = []
    for road in roads:
        line = put(road["line"])
        before = len(candidates)
        for part in _pieces(line, ring, around._edge(road) + 0.005):
            # A cut just beside a bend may leave a stub shorter than the minimum segment.
            if math.dist(*part[:2]) < 0.301:
                part = part[1:]
            if len(part) > 1 and math.dist(*part[-2:]) < 0.301:
                part = part[:-1]
            for i in range(0, len(part) - 1, around.LINE - 1):
                piece = part[i:i + around.LINE]
                if any(math.dist(a, b) < 0.301 for a, b in zip(piece, piece[1:])):
                    continue
                distance = min(min(-plot.room(ring, *p) for p in piece), min(around._off(*p, piece) for p in ring))
                candidates.append((distance, dict(road, line=piece)))
        if before == len(candidates):
            omitted["roads"] += 1
    kept = []
    for _, road in sorted(candidates, key=lambda pair: pair[0]):
        if len(kept) == around.ROADS:
            break
        for factor in (1, 0.85, 0.7):
            narrower = road if factor == 1 else dict(road, width=max(2, round(road["width"] * factor, 3)))
            if around._clear(road["line"], around._edge(narrower), obstacles) and _valid(own, "roads", narrower):
                kept.append(narrower)
                break
    omitted["roads"] += len(candidates) - len(kept)
    return kept


def _check_map(data):
    # The browser sends back only the preview, never the original XML.
    if not isinstance(data, dict) or not isinstance(data.get("omitted"), dict):
        return False
    count = 0
    for group, key, low in (("houses", "corners", 3), ("roads", "line", 2)):
        lost = data["omitted"].get(group)
        if type(lost) is not int or not 0 <= lost <= osm_file.LIMIT or not isinstance(data.get(group), list):
            return False
        for item in data[group]:
            if not isinstance(item, dict) or not isinstance(item.get(key), list) or len(item[key]) < low:
                return False
            count += len(item[key])
            if count > osm_file.POINTS or group == "houses" and len(item[key]) > plot.CORNERS:
                return False
            if not all(isinstance(p, list) and len(p) == 2 and all(plot._number(x) and abs(x) <= 41e6 for x in p)
                       for p in item[key]):
                return False
            if group == "roads" and not all(plot._number(item.get(k)) and lo <= item[k] <= hi
                                            for k, lo, hi in (("width", 2, 30), ("pavement", 0, 3))):
                return False
    return True


def place(data, own, at=(0, 0), turn=0):
    """Put the centre of the plot's bounding box at x,y, rotated clockwise on the map."""
    if not own:
        raise ValueError("Komşu evler, yollar ve manzara için önce arsanın sınırı gerekir.")
    plan = {"site": {"plot": own}}
    plot.check(plan)
    if (not isinstance(at, (list, tuple)) or len(at) != 2 or not all(plot._number(v) and abs(v) <= 41e6 for v in at)
            or not plot._number(turn) or not _check_map(data)):
        raise ValueError("Harita veya arsanın haritadaki konumu geçersiz.")
    ring = plot.corners(plan)
    x, y, u, v = _box(ring)
    angle = math.radians(turn % 360)
    c, s = math.cos(angle), math.sin(angle)

    def put(points):
        out = []
        for a, b in points:
            dx, dy = a - at[0], b - at[1]
            out.append([round((x + u) / 2 + dx * c + dy * s, 4), round((y + v) / 2 + dy * c - dx * s, 4)])
        return out

    omitted = {k: data["omitted"][k] for k in ("houses", "roads")}
    boundary = [(ring, _box(ring))]
    houses, placed = [], []
    candidates = [dict(h, corners=put(h["corners"])) for h in data["houses"]]
    for house in sorted(candidates, key=lambda h: min(-plot.room(ring, *p) for p in h["corners"])):
        if len(houses) == around.HOUSES:
            break
        base = house["corners"]
        if not _valid(own, "houses", house):
            continue
        if not around._clear([*base, base[0]], 0.002, boundary) or plot._within(base, *ring[0]):
            continue
        left, back, right, front = _box(base)
        if any(x < right and u > left and y < front and v > back and around._touch(base, other)
               for other, (x, y, u, v) in placed):
            continue
        placed.append((base, (left, back, right, front)))
        houses.append(house)
    omitted["houses"] += len(candidates) - len(houses)
    roads = _roads(data["roads"], put, ring, own, boundary + placed, omitted)
    near = {"source": "osm", "houses": houses, "roads": roads}
    plan["site"]["around"] = near
    around.check(plan)
    return {"around": near, "omitted": omitted}
