"""The garden of a villa: a stone terrace, a long pool that runs over, hedges and planters.

``yard.lay`` hands the ground before a house with the villa facade to ``lay``. The terrace lies
level with the ground floor, and the water level with the terrace: it runs over the edge on
the lawn side. The rules for putting a piece down are those of ``yard.Yard``. Pure data.
"""

import math

from planfilm.building import villa
from planfilm.furniture import placement

from . import yard as ground

TOP = -0.03  # of the terrace, just under the boards of the ground floor
WATER = -0.07
LIP = 0.16  # the wall over which the water runs
DEPTH = 4.2  # of the terrace
POOL = 12.0, 4.0
MOWN = 7.0  # metres of lawn beyond the level garden, before the meadow begins
SIDE = 0.75  # terrace beside the pool
MARGIN = 2.5  # the terrace reaches at most this far past the pool
HEDGE = 0.5, 0.5  # width and height
PLANTER, BOLLARD, FIRE = (0.56, 0.56, 1.25), (0.1, 0.1, 0.55), (1.3, 0.5, 0.36)
# Parts of the other garden that have no place in this one.
ABSENT = {"float", "pergola", "bicycle", "barrow", "boots"}


def _basin(yard, parts, place):
    """((x0, x1) of the terrace, its wall, its edge) and the pool before it."""
    a, b = place
    side = SIDE if b - a > 5.5 else 0.1
    wide = min(POOL[0], b - a - 2 * ground.COPING - 2 * side)
    x = (a + b - wide) / 2
    ends = max(a, x - ground.COPING - MARGIN), min(b, x + wide + ground.COPING + MARGIN)
    wall = yard.wall(*ends)
    wall = yard.front if wall is None else wall
    best = None
    for depth in (DEPTH, 3.4, 2.8) if yard.ring and "pool" in parts else (DEPTH,):
        edge = yard.deep(*ends, wall, wall + depth)
        pool = ground._basin(yard, a, b, x, edge, wide, POOL[1] if wide > 6 else 3.2) if "pool" in parts else None
        size = pool[2] * pool[3] if pool else 0
        if best is None or size > best[0] + 0.5:
            best = size, edge, pool
    _, edge, yard.pool = best
    return ends, wall, edge


def _beside(yard, ends):
    """The terrace goes on beside the pool as far as the water does."""
    if not yard.pool:
        return
    x, y, w, d = yard.pool
    k, top = ground.COPING, y - ground.COPING
    for x0, x1 in ((ends[0], x - k), (x + w + k, ends[1])):
        if x1 - x0 > 0.3 and yard.held(x0, x1, top, y + d + LIP):
            yard.paving.append({"rect": [round(v, 4) for v in (x0, top, x1 - x0, y + d + LIP - top)], "name": "side"})


def _loungers(yard, parts, ends, edge):
    """Two pairs before a long pool, one before a short one, and a parasol for the first."""
    a, b = ends
    x, w = (yard.pool[0], yard.pool[2]) if yard.pool else (a, b - a)
    y, pairs = edge - 1.35, []
    for middle in (x + w * 0.24, x + w * 0.76) if w > 8 else (x + w / 2,):
        for u in ground._near(middle, a + 1.4, b - 1.4) if "loungers" in parts else ():
            two = [yard.item("garden_lounger", u + s * 0.95, y, 0) for s in (-1, 1)]
            if all(two) and all(map(yard.free, two)):
                yard.items += two
                pairs.append((u, two))
                break
    for u, _ in pairs or [(x + w / 2, None)]:
        if "parasol" in parts and yard.put("garden_parasol", [(u, y - v, 0) for v in (0.1, -0.2, 0.5)], size=(0.5, 0.5, 2.6)):
            break
    if pairs and "cat" in parts:
        bed = pairs[-1][1][-1]
        cat = yard.item("cat", *(p + q for p, q in zip(placement.middle(bed), (0, 0.42))), 70, on=yard.items.index(bed), high=True)
        yard.items += [cat] if cat else []
    if "dog" in parts:
        yard.put("garden_dog", [(u, edge - 0.5, 70) for u in ground._near(x + w / 2, a + 0.8, b - 0.8, 0.3)])


def _pieces(yard, parts, ends, wall, edge, roof):
    """The swing and the fire at the ends of the terrace, planters at the walls, lights on the walk."""
    a, b = ends
    outer, inner = (a, b) if abs(a - yard.door) > abs(b - yard.door) else (b, a)
    way = 1 if inner > outer else -1
    if "swing" in parts:
        yard.put("garden_swing", [(x + s * v, wall + dy, -s * 24) for x, s in ((outer, way), (inner, -way)) for v in (1.0, 1.4, 1.9) for dy in (1.3, 1.6)], 0.1)
    if "oven" in parts:
        yard.put("garden_fire", [(x, edge - dy, 0) for dy in (0.6, 0.9) for x in ground._near((a + b) / 2, a + 1, b - 1, 0.3)], 0.35, size=FIRE)
    if "pots" in parts:
        x, y, w, _ = yard.steps
        for u in (x - 0.42, x + w + 0.42):
            _stand(yard, [(u, y + v, 0) for v in (0.45, 0.6)], PLANTER, "garden_planter")
        # None at the inner corner: there it would hide the front door from the film's cameras.
        for u, v in ((outer + way * 0.5, edge - 0.5), *(((roof[0] + 0.5, roof[1] + roof[3] - 0.5), (roof[0] + roof[2] - 0.5, roof[1] + roof[3] - 0.5)) if roof else ())):
            yard.put("garden_planter", [(u, v, 0)], 0.1, size=PLANTER)
    if "lights" in parts:
        x, y, w, d = yard.path
        first = max([p["rect"][1] + p["rect"][3] for p in yard.paving if p["rect"][0] < x + w + 1 and p["rect"][0] + p["rect"][2] > x - 1] or [y]) + 0.3
        for i in range(int(max(0, y + d - 1 - first) / 2.2) + 1):
            for u in (x - 0.2, x + w + 0.2):
                yard.put("garden_bollard", [(u, first + 2.2 * i, 0)], size=BOLLARD, z=ground.GROUND)


def _stand(yard, spots, size, kind):
    """The piece at the first place with room, on the terrace or on the lawn beside it."""
    for spot in spots:
        if yard.put(kind, [spot], size=size, z=TOP if ground._paved(yard, *spot[:2]) else ground.GROUND):
            return


def _hedges(yard, parts):
    """Clipped hedges along the walk, from the end of the terrace towards the street."""
    if "flowers" not in parts:
        return []
    x, y, w, d = yard.path
    out, wide = [], HEDGE[0]
    for x0 in (x - 0.42 - wide, x + w + 0.42):
        used = [p["rect"] for p in yard.paving]
        if yard.pool:
            u, v, p, q = yard.pool
            used.append([u - ground.COPING, v, p + 2 * ground.COPING, q + ground.COPING])
        start = max([r[1] + r[3] for r in used if r[0] < x0 + wide + 0.2 and r[0] + r[2] > x0 - 0.2] or [y]) + 0.3
        if y + d - 1 - start > 1.2:
            out.append([x0, start, wide, y + d - 1 - start])
    return [[round(v, 4) for v in r] for r in ground._on_plot(yard, out)]


def slabs(yard):
    """Every rectangle of the raised floor: the paving and the stone round three sides of the pool."""
    out = [tuple(p["rect"]) for p in yard["paving"]]
    if yard["pool"]:
        (x, y, w, d), k = yard["pool"], ground.COPING
        out += [(x - k, y - k, w + 2 * k, k), (x - k, y, k, d + LIP), (x + w, y, k, d + LIP)]
    return out


def tiles(rects):
    """The slabs of the floor (x0, y0, x1, y1), all in one straight grid."""
    if not rects:
        return []
    (long, deep), out = villa.SLAB, []
    left, back = min(r[0] for r in rects), min(r[1] for r in rects)
    for x, y, w, d in rects:
        for i in range(int((x - left) / long + 1e-6), math.ceil((x + w - left) / long - 1e-6)):
            for j in range(int((y - back) / deep + 1e-6), math.ceil((y + d - back) / deep - 1e-6)):
                x0, x1 = max(x, left + i * long), min(x + w, left + (i + 1) * long)
                y0, y1 = max(y, back + j * deep), min(y + d, back + (j + 1) * deep)
                if x1 - x0 > 0.005 and y1 - y0 > 0.005:
                    out.append(tuple(round(v, 4) for v in (x0, y0, x1, y1)))
    return out


def rims(yard, rooms):
    """(x0, y0, x1, y1, dx, dy) of the open edges of the raised floor, and the way out of each."""
    floor = slabs(yard)
    solid = [*floor, *((x - 0.3, y - 0.3, w + 0.6, d + 0.6) for x, y, w, d in rooms), yard["steps"], *([yard["pool"]] if yard["pool"] else [])]
    out = []
    for x, y, w, d in floor:
        for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            k = 1 if dx else 0  # the edge runs along this axis
            low, high = (y, y + d) if dx else (x, x + w)
            line = (x + w * (dx > 0)) if dx else (y + d * (dy > 0))
            cuts = sorted({low, high, *(v for r in solid for v in (r[k], r[k] + r[k + 2]) if low < v < high)})
            for p, q in zip(cuts, cuts[1:]):
                spot = [(p + q) / 2] * 2
                spot[1 - k] = line + 0.01 * (dx + dy)
                if any(r[0] <= spot[0] <= r[0] + r[2] and r[1] <= spot[1] <= r[1] + r[3] for r in solid):
                    continue
                last = out[-1] if out else None
                if last and last[4:] == [dx, dy] and last[2 + k] == p and last[1 - k] == line:
                    last[2 + k] = q
                else:
                    out.append([line, p, line, q, dx, dy] if dx else [p, line, q, line, dx, dy])
    return [[round(v, 4) for v in r] for r in out if abs(r[2] - r[0]) + abs(r[3] - r[1]) > 0.3]


def footing(floor, edges, back):
    """The walls under the raised floor: as wide as it, but ``back`` metres in at its open edges."""
    out = []
    for x, y, w, d in floor:
        sides = [x, y, x + w, y + d]
        for x0, y0, x1, y1, dx, dy in edges:
            k = 0 if dx else 1
            i = k + 2 * (dx + dy > 0)
            line, low, high = ((x0, y0, y1), (y0, x0, x1))[k]
            a, b = ((y, y + d), (x, x + w))[k]
            here = (x, y, x + w, y + d)[i]
            if abs(line - here) < 0.001 and low < b - 0.01 and high > a + 0.01:
                sides[i] = here - back * (dx + dy)
        out.append(tuple(sides))
    return out


def _lamps(yard, parts, palms):
    """The hidden lamps of the evening: a row under the water on the house's side, one at each palm."""
    out = ground._lamps(yard, parts, palms)
    if out["pool"]:
        x, y, w, _ = yard.pool
        count = max(2, round(w / 2))
        out["pool"] = [[round(x + w * (i + 0.5) / count, 4), round(y + 0.03, 4), round(WATER - 0.5, 4), 0] for i in range(count)]
    return out


def lay(yard, parts):
    """The garden as ``yard.lay`` gives it, with ``style`` villa, ``top`` and ``water`` (heights of
    the floor and of the water), ``rims`` (the open edges of the floor), ``glow`` (whether they are lit) and ``mown``."""
    parts, yard.top = parts - ABSENT, TOP
    water, table = ground._sides(yard, parts)
    if water is None:
        return None
    ends, wall, edge = _basin(yard, parts, water)
    ground._pave(yard, *ends, edge, "terrace")
    _beside(yard, ends)
    _loungers(yard, parts, ends, edge)
    roof = ground._table(yard, parts - {"oven"}, table)[0] if table else None
    ground._join(yard)
    _pieces(yard, parts, ends, wall, edge, roof)
    _, palms, _ = ground._plants(yard, parts & {"palms"}, roof)
    out = {
        "style": "villa", "top": TOP, "water": WATER, "mown": MOWN,
        "pool": [round(v, 4) for v in yard.pool] if yard.pool else None,
        "path": [round(v, 4) for v in yard.path], "steps": [round(v, 4) for v in yard.steps],
        **({"stairs": [round(v, 4) for v in yard.stairs]} if yard.stairs else {}),
        "paving": yard.paving, "pergola": None, "items": yard.items, "beds": _hedges(yard, parts), "palms": palms,
        "boxes": [], "strings": [], "vines": [], "lamps": _lamps(yard, parts, palms),
    }
    for key, colour in (("stone", yard.villa.garden_stone), ("pots", yard.villa.garden_pots)):
        if colour:
            out[key] = colour
    return {**out, "rims": rims(out, yard.rooms), "glow": "lights" in parts}
