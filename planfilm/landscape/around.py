"""The houses and roads round the plot.

Pure data, no Blender. The plan's optional ``site.around`` is ``{"houses": [{"corners": [[x, y],
...], "storeys": 2, "roof": "hip", "wall": "efece4"}, ...], "roads": [{"line": [[x, y], ...],
"width": 5, "pavement": 0}, ...]}`` in plan metres, the same coordinates as the plot. Only the
shape stands there: no address, owner or map coordinate. The windows, doors and balconies of a
neighbour are made up; its place, size, storeys, roof and colour are what the plan says.
"""

import math

from planfilm.building import roofs

from . import horizon, plot

HOUSES, ROADS, LINE = 80, 20, 60
FAR = 120.0  # metres from the plot
STOREY = 3.0
PLINTH = 0.3  # the ground floor of a neighbour above its ground
ROOFS = ("hip", "gable", "flat")
WALLS = ("efece4", "e3d3b0", "f3f1ea", "d9c3a0", "e9dcc2", "d8d4c8", "e6c9a8", "f1ede3")
WIDTH = 5.0
PAVEMENT = 3.0  # at most
KERB = 0.12
ROADSIDE = 0.4  # bare ground beside asphalt without a pavement
SHOULDER, VERGE = 1.2, 2.8  # level ground beside a road, and where the land has its own height again
YARD, BANK = 1.0, 5.0  # level ground round a neighbour, and where the land has its own height again
CLEAR = 1.5  # free air between a camera and a house
SEAM = 0.002  # metres of rounding at a shared wall


def _own(plan):
    site = plan.get("site") if isinstance(plan, dict) else None
    return (site.get("around") if isinstance(site, dict) else None) or {}


def _points(value, low, high):
    return isinstance(value, list) and low <= len(value) <= high and all(
        isinstance(p, list) and len(p) == 2 and all(plot._number(v) and abs(v) <= 1000 for v in p) for p in value
    )


def _colour(value):
    return isinstance(value, str) and len(value) == 6 and all(c in "0123456789abcdefABCDEF" for c in value)


def _footprint(base):
    sides = plot._sides(base)
    return (all(math.dist(a, b) >= 0.3 for a, b in sides) and 9 <= abs(plot.area(base)) <= 3000
            and not any(plot._cross(*a, *b) for i, a in enumerate(sides) for b in sides[i + 1:]))


def check(plan):
    """Refuse houses and roads that cannot be built, or that lie on the plot itself."""
    own, ring = plan["site"]["around"], plot.corners(plan)
    if not isinstance(own, dict) or not set(own) <= {"houses", "roads", "view", "source"}:
        raise ValueError("Çevre yalnız houses (komşu evler), roads (yollar), view (dağ ve deniz) ve source (kaynak) içerebilir.")
    if "source" in own and own["source"] != "osm":
        raise ValueError("Çevrenin harita kaynağı yalnız osm olabilir.")
    if not ring:
        raise ValueError("Komşu evler, yollar ve manzara için önce arsanın sınırı gerekir.")
    if "view" in own:
        horizon.check(plan)
    houses, roads = own.get("houses", []), own.get("roads", [])
    if not isinstance(houses, list) or len(houses) > HOUSES or not isinstance(roads, list) or len(roads) > ROADS:
        raise ValueError(f"Çevrede en çok {HOUSES} ev ve {ROADS} yol olabilir.")
    for number, house in enumerate(houses, 1):
        name = f"{number}. komşu evin "
        if not isinstance(house, dict) or not set(house) <= {"corners", "storeys", "roof", "wall"}:
            raise ValueError(name + "bilgileri yalnız corners, storeys, roof ve wall olabilir.")
        if not _points(house.get("corners"), 3, plot.CORNERS):
            raise ValueError(name + "3–40 köşesi olmalı. Her köşe metre olarak [x, y] yazılır.")
        base = [tuple(p) for p in house["corners"]]
        if not _footprint(base):
            raise ValueError(name + "tabanı bir ev tabanı değil. Köşeleri sırayla yaz (9–3.000 m²).")
        storeys = house.get("storeys", 2)
        if type(storeys) is not int or not 1 <= storeys <= 12:
            raise ValueError(name + "kat sayısı 1–12 olmalı.")
        if house.get("roof", "hip") not in ROOFS:
            raise ValueError(name + "çatısı hip (kırma), gable (beşik) ya da flat (düz) olabilir.")
        if not _colour(house.get("wall", WALLS[0])):
            raise ValueError(name + "duvar rengi altı haneli olmalı, örneğin efece4.")
        if _on_plot(ring, base):
            raise ValueError(name + "tabanı arsanın içine giriyor.")
        if min(-plot.room(ring, *p) for p in base) > FAR:
            raise ValueError(name + f"arsaya uzaklığı {FAR:.0f} metreden fazla.")
    for number, road in enumerate(roads, 1):
        name = f"{number}. yolun "
        if not isinstance(road, dict) or not set(road) <= {"line", "width", "pavement"}:
            raise ValueError(name + "bilgileri yalnız line, width ve pavement olabilir.")
        if not _points(road.get("line"), 2, LINE) or any(math.dist(a, b) < 0.3 for a, b in zip(road["line"], road["line"][1:])):
            raise ValueError(name + "çizgisi 2–60 noktadan oluşmalı. Her nokta metre olarak [x, y] yazılır.")
        if not plot._number(road.get("width", WIDTH)) or not 2 <= road.get("width", WIDTH) <= 30:
            raise ValueError(name + "genişliği 2–30 m olmalı.")
        if not plot._number(road.get("pavement", 0)) or not 0 <= road.get("pavement", 0) <= PAVEMENT:
            raise ValueError(name + f"kaldırımı 0–{PAVEMENT:.0f} m olmalı.")
        half = road.get("width", WIDTH) / 2 + road.get("pavement", 0)
        if any(plot.room(ring, x, y) > -half + 0.05 for x, y in _dense(road["line"])) or any(
            _off(x, y, road["line"]) < half - 0.05 for x, y in ring
        ):
            raise ValueError(name + "kenarı arsanın içine giriyor.")


def _on_plot(ring, base):
    inner = [plot.room(ring, *p) for p in base]
    return max(inner) > 0.05 or any(plot.room(base, *p) > 0.05 for p in ring) or any(
        plot._cross(*a, *b) for a in plot._sides(ring) for b in plot._sides(base)
    )


def _touch(ring, base):
    """Two buildings may share a wall. Test their interiors after allowing for rounding."""
    try:
        a, b = plot.inset(ring, SEAM / 2), plot.inset(base, SEAM / 2)
    except ZeroDivisionError:  # a wall doubles back on itself
        return True
    return (any(plot._within(a, *p) for p in b) or any(plot._within(b, *p) for p in a)
            or any(plot._cross(*p, *q) for p in plot._sides(a) for q in plot._sides(b)))


def _dense(line, step=1.0):
    """The line with a point at least every ``step`` metres."""
    out = []
    for (x, y), (u, v) in zip(line, line[1:]):
        count = max(1, math.ceil(math.dist((x, y), (u, v)) / step))
        out += [(x + (u - x) * i / count, y + (v - y) * i / count) for i in range(count)]
    return [*out, tuple(line[-1])]


def _off(x, y, line):
    return min(plot._to_side(x, y, a, b) for a, b in zip(line, line[1:]))


# ---------------------------------------------------------------- what stands there


def _shared(house, other):
    """Mark just the lengths covered by an opposing wall, in metres along each side."""
    ring, next_ring = house["corners"], other["corners"]
    same = (plot.area(ring) > 0) == (plot.area(next_ring) > 0)
    for i, (a, b) in enumerate(plot._sides(ring)):
        length = math.dist(a, b)
        dx, dy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        for c, d in plot._sides(next_ring):
            u, v = ((x - a[0]) * dx + (y - a[1]) * dy for x, y in (c, d))
            if (u > v) != same:
                continue
            lo, hi = max(0, min(u, v)), min(length, max(u, v))
            if hi - lo > SEAM and all(plot._to_side(a[0] + dx * t, a[1] + dy * t, c, d) <= SEAM
                                      for t in (lo, hi)):
                house.setdefault("shared", {}).setdefault(i, []).append((lo, hi))


def houses(plan):
    """The neighbours of a valid plan with every value filled in."""
    out = []
    for number, house in enumerate(_own(plan).get("houses", [])):
        base = [tuple(p) for p in house["corners"]]
        out.append({
            "number": number,
            "corners": base,
            "storeys": house.get("storeys", 2),
            "roof": house.get("roof", "hip"),
            "wall": house.get("wall", WALLS[number * 5 % len(WALLS)]).lower(),
        })
    boxes = []
    for house in out:
        xs, ys = zip(*house["corners"])
        left, back, right, front = min(xs), min(ys), max(xs), max(ys)
        for other, (x, y, u, v) in zip(out, boxes):
            if x <= right + SEAM and u >= left - SEAM and y <= front + SEAM and v >= back - SEAM:
                _shared(house, other)
                _shared(other, house)
        boxes.append((left, back, right, front))
    return out


def _clear(line, gap, obstacles):
    """Check whole chords, including a corner of a house between two samples."""
    xs, ys = zip(*line)
    left, back, right, front = min(xs) - gap, min(ys) - gap, max(xs) + gap, max(ys) + gap
    for ring, (x, y, u, v) in obstacles:
        if x > right or u < left or y > front or v < back:
            continue
        if plot._within(ring, *line[0]) or any(_off(*p, line) < gap for p in ring):
            return False
        for a, b in plot._sides(ring):
            if any(plot._to_side(*p, a, b) < gap for p in line) or any(
                plot._cross(a, b, p, q) for p, q in zip(line, line[1:])
            ):
                return False
    return True


def _bend(line, i, limit, edge, obstacles):
    """A tangent arc, or the drawn corner if its inside edge would turn back."""
    a, b, c = line[i - 1:i + 2]
    before, after = math.dist(a, b), math.dist(b, c)
    dx, dy = (b[0] - a[0]) / before, (b[1] - a[1]) / before
    u, v = c[0] - b[0], c[1] - b[1]
    turn = math.atan2(dx * v - dy * u, dx * u + dy * v)
    angle = abs(turn)
    if angle < 1e-6:
        return [b]
    # Leave room for the next bend. The old corner is trim * tan(angle / 4)
    # from the middle of the arc, so shallow turns can use long tangents.
    trim = min(before * (0.85 if i == 1 else 0.45), after * (0.85 if i == len(line) - 2 else 0.45),
               limit / math.tan(angle / 4))
    tangent = math.tan(angle / 2)
    minimum = edge * 1.01 * tangent
    while trim >= minimum:
        radius = math.copysign(trim / tangent, turn)
        count = 2 * max(6, math.ceil(angle / math.radians(4)), math.ceil(abs(radius * turn) / 2))
        arc = []
        for sample in range(count + 1):
            t = turn * sample / count
            along, across = radius * math.sin(t) - trim, radius * (1 - math.cos(t))
            arc.append((b[0] + dx * along - dy * across, b[1] + dy * along + dx * across))
        if _clear(arc, edge, obstacles):
            return arc
        if trim == minimum:
            break
        trim = max(trim * 0.75, minimum)
    return [b]


def _edge(road):
    """Include even the bare strip beside the asphalt."""
    return road["width"] / 2 + max(KERB, road["pavement"] or ROADSIDE)


def _rounded(road, line, limits, obstacles):
    edge = _edge(road)
    out = [line[0]]
    for i in range(1, len(line) - 1):
        # Moving a junction already spends some of this road's allowance.
        shift = max(math.dist(line[k], road["line"][k]) for k in (i - 1, i + 1))
        out.extend(_bend(line, i, limits[i] - shift, edge, obstacles))
    # Snapping a branch to its junction can introduce a new reversal.
    return _dense(_unwind([*out, line[-1]]))


def _foot(x, y, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = ((x - a[0]) * dx + (y - a[1]) * dy) / (dx * dx + dy * dy)
    t = min(1.0, max(0.0, t))
    return a[0] + dx * t, a[1] + dy * t, t


def _nearest(point, line):
    feet = (_foot(*point, a, b)[:2] for a, b in zip(line, line[1:]))
    return min(feet, key=lambda p: math.dist(point, p))


def _joins(lanes):
    """Branch, end, through road and the segment it meets."""
    for i, road in enumerate(lanes):
        for end in (0, -1):
            p = road["line"][end]
            for j, other in enumerate(lanes):
                line = other["line"]
                if i == j or p in (line[0], line[-1]):
                    continue
                for k, (a, b) in enumerate(zip(line, line[1:])):
                    if plot._to_side(*p, a, b) < 1e-7:
                        yield i, end, j, k
                        break


def _unwind(line):
    """Remove a retraced stretch before fitting bends or averaging opposite normals."""
    out, first = [], None
    for i, p in enumerate(line):
        while len(out) >= 2:
            a, b = out[-2:]
            dx, dy = b[0] - a[0], b[1] - a[1]
            u, v = p[0] - b[0], p[1] - b[1]
            dot = dx * u + dy * v
            if dot >= 0 or abs(dx * v - dy * u) > -dot * 1e-12:
                break
            if first is None:
                first = i
            out.pop()
        if not out or p != out[-1]:
            out.append(p)
    # An out-and-back alone still covers its outward leg.
    return out if len(out) > 1 else line[:first]


def roads(plan):
    """Build the centre lines once per caller, leaving the drawing untouched."""
    drawn = [
        {"line": _unwind(list(map(tuple, r["line"]))), "width": float(r.get("width", WIDTH)),
         "pavement": float(r.get("pavement", 0))}
        for r in _own(plan).get("roads", [])
    ]
    if not drawn:
        return []
    obstacles = []
    for ring in [plot.corners(plan), *(h["corners"] for h in _own(plan).get("houses", []))]:
        if ring:
            xs, ys = zip(*ring)
            obstacles.append((ring, (min(xs), min(ys), max(xs), max(ys))))

    # A narrow branch may have less room to move than the passing road.
    joins = list(_joins(drawn))
    limits = [[r["width"] / 2] * len(r["line"]) for r in drawn]
    for i, _, j, k in joins:
        for at in (k, k + 1):
            limits[j][at] = min(limits[j][at], drawn[i]["width"] / 2)
    lines = [r["line"][:] for r in drawn]
    built = [{**r, "line": _rounded(r, r["line"], limit, obstacles)} for r, limit in zip(drawn, limits)]
    # A branch can itself carry a junction. Propagate changes down the chain.
    for _ in range(len(drawn)):
        changed = set()
        for i, end, j, _ in joins:
            road, line = drawn[i], lines[i]
            p = road["line"][end]
            q = _nearest(p, built[j]["line"])
            if math.dist(line[end], q) < 1e-7:
                continue
            half = road["width"] / 2
            next_point = line[1 if end == 0 else -2]
            if (math.dist(p, q) > half + 1e-8 or math.dist(q, next_point) < 0.3
                    or not _clear([q, next_point], _edge(road), obstacles)):
                changed.add(i)
                continue
            line[end] = q
            changed.add(i)
        if not changed:
            return built
        for i in changed:
            built[i]["line"] = _rounded(drawn[i], lines[i], limits[i], obstacles)
    # Keep blocked or circular junctions connected as drawn. Leave independent
    # roads alone, including branches already attached to their curves.
    blocked = changed
    for _ in range(len(drawn)):
        for branch, _, main, k in joins:
            if branch in blocked or main in blocked:
                limits[main][k] = limits[main][k + 1] = 0
                blocked.update((branch, main))
    for index in blocked:
        road = drawn[index]
        built[index]["line"] = _rounded(road, road["line"], limits[index], obstacles)
    return built


def edges(road, off):
    """Use the same cross sections for all strips, even at a tight corner."""
    line, reach = _unwind(road["line"]), _edge(road)
    normals = []
    for a, b in zip(line, line[1:]):
        length = math.dist(a, b)
        normals.append(((a[1] - b[1]) / length, (b[0] - a[0]) / length))
    across, turns = [], []
    for i in range(len(line)):
        a, b = normals[max(0, i - 1)], normals[min(i, len(normals) - 1)]
        nx, ny = a[0] + b[0], a[1] + b[1]
        size = max(math.hypot(nx, ny), 1e-8)
        across.append((nx / size, ny / size))
        turns.append(size / 2)  # cosine of half the turn
    # At a corner left sharp, ease the normal out along both legs. The offset
    # must change less than the centre advances along the corner's bisector.
    for i in sorted(range(1, len(line) - 1), key=turns.__getitem__):
        for step in (-1, 1):
            k = i
            while 0 <= k + step < len(line):
                j = k + step
                limit = 0.995 * turns[i] * math.dist(line[k], line[j]) / reach
                change = math.dist(across[k], across[j])
                if change <= limit:
                    break
                x, y = across[k]
                across[j] = x + (across[j][0] - x) * limit / change, y + (across[j][1] - y) * limit / change
                k = j
    return [(x + off * u, y + off * v) for (x, y), (u, v) in zip(line, across)]


def _sections(lanes):
    """Box short stretches once so ground and planting need only test nearby segments."""
    for road in lanes:
        line, half = road["line"], road["width"] / 2 + road["pavement"]
        for i in range(0, len(line) - 1, 16):
            part = line[i:i + 17]
            xs, ys = zip(*part)
            yield min(xs) - half, min(ys) - half, max(xs) + half, max(ys) + half, road, i, part


def tall(house):
    """Height of the walls above the ground floor's ground, without the roof."""
    return house["storeys"] * STOREY + PLINTH


def roof(house):
    """The roof builders have one overhang for all sides. Stop at the walls in a terrace."""
    ring, kind, high = house["corners"], house["roof"], tall(house)
    attached = house.get("shared")
    if kind == "gable":
        made = roofs.gable(ring, overhang=0 if attached else 0.5, pitch=26, base_height=high)
        if made.ok:
            return made
    if kind != "flat":
        made = roofs.hip(ring, overhang=0 if attached else 0.55, pitch=24, base_height=high)
        if made.ok:
            return made
    return roofs.flat(ring, base_height=high, parapet_height=0.6, coping_overhang=0 if attached else 0.03)


def top(house):
    """A height the roof never passes."""
    xs, ys = zip(*house["corners"])
    span = min(max(xs) - min(xs), max(ys) - min(ys))
    return tall(house) + (0.9 if house["roof"] == "flat" else 0.3 + 0.31 * span + 0.6)


def _ease(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def _ease_end(line, high, end, target):
    """Spread a change of height over up to twelve metres, leaving the other end fixed."""
    delta = target - high[end]
    reach = min(12.0, sum(math.dist(a, b) for a, b in zip(line, line[1:])))
    distance = 0.0
    step = 1 if end == 0 else -1
    high[end] = target
    for n in range(1, len(line) - 1):
        at = end + n * step
        distance += math.dist(line[at - step], line[at])
        if distance >= reach:
            break
        high[at] += delta * _ease(1 - distance / reach)


def _common_ends(lanes):
    ends = {}
    for i, road in enumerate(lanes):
        for end in (0, -1):
            ends.setdefault(road["line"][end], []).append((i, end))
    return [group for group in ends.values() if len(group) > 1]


def _join_heights(lanes):
    """End smoothing is one-sided on a slope. Meet halfway, or follow the passing road."""
    for group in _common_ends(lanes):
        target = math.fsum(lanes[i]["high"][end] for i, end in group) / len(group)
        for i, end in group:
            _ease_end(lanes[i]["line"], lanes[i]["high"], end, target)
    for i, end, j, k in _joins(lanes):
        line, high = lanes[i]["line"], lanes[i]["high"]
        other, levels = lanes[j]["line"], lanes[j]["high"]
        _, _, t = _foot(*line[end], other[k], other[k + 1])
        _ease_end(line, high, end, levels[k] + t * (levels[k + 1] - levels[k]))


def road_lifts(lanes):
    """Separate crossing surfaces by a few millimetres, fading that gap at shared ends."""
    lifts = [[0.004 * i] * len(r["line"]) for i, r in enumerate(lanes)]
    for group in _common_ends(lanes):
        for i, end in group:
            _ease_end(lanes[i]["line"], lifts[i], end, 0.0)
    return lifts


class Ground:
    """The land with the roads laid in it and the neighbours standing on it."""

    def __init__(self, plan, rise):
        self.rise, self.houses, self.roads = rise, houses(plan), roads(plan)
        self.sections = list(_sections(self.roads))
        for road in self.roads:
            high = [rise(x, y) for x, y in road["line"]]
            for _ in range(3):  # a road takes the slope of the land, not its bumps
                high = [sum(high[max(0, i - 4): i + 5]) / len(high[max(0, i - 4): i + 5]) for i in range(len(high))]
            road["high"], road["half"] = high, road["width"] / 2 + road["pavement"]
        _join_heights(self.roads)
        for house in self.houses:
            ring = _dense([*house["corners"], house["corners"][0]], 2.0)
            house["base"] = sum(rise(x, y) for x, y in ring) / len(ring)
            xs, ys = zip(*ring)
            house["box"] = min(xs) - BANK, min(ys) - BANK, max(xs) + BANK, max(ys) + BANK
        for house in self.houses:  # a road beside it may cut the ground lower
            house["low"] = min(self(x, y) for x, y in _dense([*house["corners"], house["corners"][0]], 2.0))

    def _land(self, x, y):
        """The land with a level place for every house."""
        out = self.rise(x, y)
        for house in self.houses:
            left, back, right, front = house["box"]
            if left < x < right and back < y < front:
                away = -plot.room(house["corners"], x, y)
                if away < BANK:
                    out += (house["base"] - out) * _ease(1 - (away - YARD) / (BANK - YARD))
        return out

    def _road(self, x, y):
        """(metres beside the nearest road, its height there), or None away from every road."""
        best = None
        for left, back, right, front, road, start, part in self.sections:
            if not (left - VERGE < x < right + VERGE and back - VERGE < y < front + VERGE):
                continue
            high = road["high"]
            for i, (a, b) in enumerate(zip(part, part[1:]), start):
                u, v, t = _foot(x, y, a, b)
                off = math.hypot(x - u, y - v) - road["half"]
                if off < VERGE and (best is None or off < best[0]):
                    best = off, high[i] + (high[i + 1] - high[i]) * t
        return best

    def __call__(self, x, y):
        own, road = self._land(x, y), self._road(x, y)
        return own if not road else own + (road[1] - own) * _ease(1 - (road[0] - SHOULDER) / (VERGE - SHOULDER))

    def bed(self, x, y):
        """The land as it is modelled: under a road it lies a little lower than the road."""
        road = self._road(x, y)
        return self(x, y) - (0.06 if road and road[0] < 0.3 else 0.0)


def given(plan):
    """Whether the plan says anything about its surroundings."""
    own = _own(plan)
    return bool(own.get("houses") or own.get("roads") or own.get("view"))


def over(plan, rise):
    """``rise`` with the roads, houses and far view of the plan; unchanged for a plan without them."""
    if horizon.views(plan):
        near, far = rise, horizon.Far(plan)

        def rise(x, y):
            return near(x, y) + far(x, y)

    return Ground(plan, rise) if given(plan) else rise


def calm(plan):
    """``calm(x, y)``: how much of the invented hills is left, 0 to 1.

    Between real neighbours the land has only the slope the plan gives it. The hills begin
    behind them, or not at all where the plan says what stands on the horizon."""
    if not given(plan):
        return lambda x, y: 1.0
    ring, far = plot.corners(plan), reach(plan) + 15
    if horizon.views(plan):
        low = 0.0 if far > 15 else 0.35
        return lambda x, y: low * (1 - _ease((-plot.room(ring, x, y) - 25) / 45))
    return lambda x, y: _ease((-plot.room(ring, x, y) / far - 0.45) / 0.55)


def reach(plan):
    """Metres from the plot to the farthest corner of a house or end of a road."""
    ring = plot.corners(plan)
    spots = [p for h in houses(plan) for p in h["corners"]] + [p for r in roads(plan) for p in r["line"]]
    return max((-plot.room(ring, *p) for p in spots), default=0.0) if ring else 0.0


def free(plan):
    """``free(x, y, house, road)``: whether a spot keeps these distances to houses and roads."""
    sections, bases = list(_sections(roads(plan))), []
    for house in houses(plan):
        xs, ys = zip(*house["corners"])
        bases.append((house["corners"], min(xs), min(ys), max(xs), max(ys)))

    def ask(x, y, far=0.0, beside=0.0):
        for base, left, back, right, front in bases:
            if left - far < x < right + far and back - far < y < front + far and plot.room(base, x, y) > -far:
                return False
        for left, back, right, front, road, _, part in sections:
            if left - beside < x < right + beside and back - beside < y < front + beside and (
                    _off(x, y, part) < road["width"] / 2 + road["pavement"] + beside):
                return False
        return True

    return ask


def hides(ground):
    """``hides(eye, target)``: whether a neighbour holds the camera or stands before its aim.

    ``ground`` is what ``plot.rising`` gives."""
    shapes = [(h["corners"], plot.GROUND + h["base"] + top(h)) for h in getattr(ground, "houses", ())]

    def ask(eye, target=None):
        for base, high in shapes:
            if eye[2] < high + CLEAR and plot.room(base, eye[0], eye[1]) > -CLEAR:
                return True
            if not target:
                continue
            for a, b in plot._sides(base):
                if plot._cross(eye[:2], target[:2], a, b):
                    share = _meet(eye, target, a, b)
                    if eye[2] + (target[2] - eye[2]) * share < high:
                        return True
        return False

    return ask


def _meet(p, q, a, b):
    """How far along p-q the line a-b is met."""
    dx, dy, u, v = q[0] - p[0], q[1] - p[1], b[0] - a[0], b[1] - a[1]
    return ((a[0] - p[0]) * v - (a[1] - p[1]) * u) / (dx * v - dy * u)


# ---------------------------------------------------------------- the front of a neighbour




def front(house, lanes):
    """Number of the side with the door: the long one nearest to a road."""
    def far(side):
        a, b = side
        long = math.dist(a, b)
        x, y = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        near = min((_off(x, y, r["line"]) for r in lanes), default=0.0)
        return (long < 2.4, near - 0.25 * long)

    sides = plot._sides(house["corners"])
    return min(range(len(sides)), key=lambda i: (i in house.get("shared", {}), far(sides[i])))


def openings(house, lanes):
    """[(side, from, to, foot, top, kind)] of a neighbour: metres along the side and above its base.

    ``kind`` is window, door or balcony. The same house always gets the same ones."""
    door, out, number = front(house, lanes), [], house["number"]
    for side, (a, b) in enumerate(plot._sides(house["corners"])):
        long = math.dist(a, b)
        if long < 2.2:
            continue
        count = max(1, int((long - 0.6) / 3.1))
        step = long / count
        for storey in range(house["storeys"]):
            z = PLINTH + storey * STOREY
            for i in range(count):
                m = step * (i + 0.5)
                if side == door and storey == 0 and i == count // 2:
                    out.append((side, m - 0.55, m + 0.55, z, z + 2.2, "door"))
                elif side == door and storey and long > 5 and i == count // 2:
                    out.append((side, m - 1.0, m + 1.0, z + 0.05, z + 2.25, "balcony"))
                elif side != door and (i + storey + number) % 3 == 0:
                    out.append((side, m - 0.4, m + 0.4, z + 1.1, z + 2.1, "window"))
                elif side != door and (i * 7 + number) % 4 == 1:
                    continue  # a blank stretch of wall
                else:
                    out.append((side, m - 0.7, m + 0.7, z + 0.9, z + 2.2, "window"))
    shared = house.get("shared", {})
    return [h for h in out if not any(lo < h[2] and hi > h[1] for lo, hi in shared.get(h[0], ()))]
