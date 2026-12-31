"""What stands in front of the outside walls: arcade, veranda, columned porch, portico, pergola, slats,
string courses, corner stones and the railing of tall glass upstairs.

Standard library only. Every function reads a ``villa.House`` and returns parts in plan metres
(+x right, +y down, the street at +y), heights local to the storey. A part is a box
``(material, x0, y0, z0, x1, y1, z1)`` or a shape that ``blend_exterior`` draws:

* ``("profile", material, along, v0, v1, [(u, z), ...])``: masonry from v0 to v1 whose outline,
  seen from the front, is the polygon: a whole row of piers and arches without a joint.
* ``("column", material, x, y, z0, z1, radius)``: a round column with base and capital.
* ``("slope", material, x0, y0, x1, y1, z0, z1, thick)``: a sheet from z0 at y0 to z1 at y1.
* ``("pediment", material, x0, x1, y0, y1, z, rise)``: a gable over a porch, ridge along y.

A part that does not fit is left out.
"""

import math

BOARD, JOINT = 0.13, 0.008
# (depth, width of a pier, usual distance between piers) of what runs along the front.
RUNS = {"arcade": (2.7, 0.42, 3.0), "veranda": (2.4, 0.17, 2.9), "pergola": (2.9, 0.17, 3.4),
        "portico": (2.5, 0.5, 2.1)}
PORTICO = 9.0  # m, the widest portico
PORCH = 2.0  # depth of the porch with columns
SLAT, STEP = 0.045, 0.1
HEAD = 2.0  # least height under anything a visitor walks under


def boards(rects, z, timber):
    """Timber boards along x filling every rectangle, their top 25 mm above ``z``."""
    out = []
    for x0, y0, x1, y1 in rects:
        if x1 - x0 < 0.05 or y1 - y0 < 0.03:
            continue
        count = max(1, round((y1 - y0) / (BOARD + JOINT)))
        step = (y1 - y0) / count
        out += [(timber, x0, y0 + k * step, z, x1, y0 + (k + 1) * step - JOINT, z + 0.025) for k in range(count)]
    return out


def box_of(part):
    """The space ``(x0, y0, z0, x1, y1, z1)`` a part or shape takes."""
    kind = part[0]
    if kind == "profile":
        _, _, along, v0, v1, outline = part
        us, zs = [u for u, _ in outline], [z for _, z in outline]
        u0, u1, z0, z1 = min(us), max(us), min(zs), max(zs)
        return (u0, v0, z0, u1, v1, z1) if along == "x" else (v0, u0, z0, v1, u1, z1)
    if kind == "column":
        _, _, x, y, z0, z1, r = part
        return x - 1.35 * r, y - 1.35 * r, z0, x + 1.35 * r, y + 1.35 * r, z1
    if kind == "slope":
        _, _, x0, y0, x1, y1, z0, z1, thick = part
        return x0, y0, min(z0, z1) - thick, x1, y1, max(z0, z1)
    if kind == "pediment":
        _, _, x0, x1, y0, y1, z, rise = part
        return x0, y0, z, x1, y1, z + rise
    return part[1:]


def is_box(part):
    return part[0] not in ("profile", "column", "slope", "pediment")


# ---------------------------------------------------------------- what runs along the front

def _bays(a, b, wide, usual, doors, windows):
    """Middles of the piers from ``a`` to ``b``: none before a door, few before glass."""
    length, best = b - a - wide, None
    for count in range(max(1, math.ceil(length / 3.9)), max(1, int(length / 1.9)) + 1):
        places = [a + wide / 2 + length * k / count for k in range(count + 1)]
        if any(lo - wide / 2 - 0.12 < x < hi + wide / 2 + 0.12 for x in places for lo, hi in doors):
            continue
        before = sum(any(lo < x < hi for lo, hi in windows) for x in places)
        cost = before + 1.2 * abs(length / count - usual)
        if best is None or cost < best[0]:
            best = cost, places
    return best[1] if best else None


def run(house):
    """``(face, start, end, depth, [middles of the piers])`` of the arcade, veranda or pergola."""
    kind = house.kit["front"]
    if kind not in RUNS or not all(house.rings):
        return None
    depth, wide, usual = RUNS[kind]
    if kind == "portico":
        return _portico_place(house, depth, wide, usual)
    found = []
    for face in house.faces[0]:
        if face.along != "x" or face.out < 0:
            continue
        spans = [(face.start, face.end)]
        for k, f, a, b in house.stone:
            if k == 0 and f is face:
                spans = [(p, q) for lo, hi in spans for p, q in ((lo, min(hi, a)), (max(lo, b), hi)) if q > p]
        for a, b in spans:
            x0, y0, x1, y1 = face.rect(a, b, depth + 0.1)
            blocked = any(p < x1 - 0.05 and r > x0 + 0.05 and q < y1 and s > y0 + 0.05 for p, q, r, s in house.solid[0])
            if b - a < 3.0 or blocked or not house.open_air(0, face, a, b, depth):
                continue
            holes = [h for h in face.holes if a < (h[0] + h[1]) / 2 < b]
            glass = sum(h[1] - h[0] for h in holes)
            piers = _bays(a, b, wide, usual, [h[:2] for h in holes if h[4] != "window"],
                          [h[:2] for h in holes if h[4] == "window"])
            if piers and glass:
                found.append((glass + 0.2 * (b - a), face, a, b, depth, piers))
    return max(found, key=lambda f: f[0])[1:] if found else None


def in_line(house, i, face):
    """The wall of storey ``i`` that stands over (or is) ``face``, or None."""
    return next((f for f in house.faces[i] if f.along == "x" and f.out == face.out and abs(f.at - face.at) < 0.35
                 and f.start < face.end - 0.5 and f.end > face.start + 0.5), None)


def _portico_place(house, depth, wide, usual):
    """The wall with the front door, as far as every storey above stands on it."""
    face = house.front
    if not face:
        return None
    walls = [in_line(house, i, face) for i in range(len(house.floors))]
    if None in walls or not _beam(house):
        return None
    a, b = max(f.start for f in walls), min(f.end for f in walls)
    lo, hi = house.door[:2]
    widest = PORTICO
    if house.kit["gable"] and not house.flat:  # its gable is no wider than the main roof can take
        widest = min(widest, _behind(house, walls[-1], lo, hi) - 0.45, 6.2 / math.tan(math.radians(house.roof["pitch"])))
    middle = min(max((lo + hi) / 2, a + widest / 2), b - widest / 2) if b - a > widest else (a + b) / 2
    a, b = max(a, middle - widest / 2) + 0.01, min(b, middle + widest / 2) - 0.01
    if b - a < 3.0 or not (a < lo and hi < b):
        return None
    x0, y0, x1, y1 = face.rect(a, b, depth + 0.1)
    for i, solid in enumerate(house.solid):
        if any(p < x1 - 0.05 and r > x0 + 0.05 and q < y1 and s > y0 + 0.05 for p, q, r, s in solid):
            return None
        if not house.open_air(i, face, a, b, depth):
            return None
    # Even spaces, none of the inner columns before the door.
    length, rows = b - a - wide, []
    for count in range(max(1, math.ceil(length / 3.9)), int(length / 1.75) + 1):
        piers = [a + wide / 2 + length * k / count for k in range(count + 1)]
        if not any(lo - 0.1 < x < hi + 0.1 for x in piers[1:-1]):
            rows.append((abs(length / count - usual), piers))
    return (face, a, b, depth, min(rows)[1]) if rows else None


def _foot(material, x, y, r):
    """The block under a column: the walk to the door lies lower than the terraces beside it."""
    wide = 1.35 * r + 0.015
    return material, x - wide, y - wide, -0.55, x + wide, y + wide, -0.045


def _beam(house):
    """``(underside, top)`` of the beam on the tall columns, lower on a low storey, or None without room for one."""
    # Under a gable the beam meets its foot; without one the eaves reach over the flat roof.
    top = sum(level["height"] for level in house.floors) - (0.02 if house.kit["gable"] and not house.flat else 0.16)
    under = max(top - 0.62, min(top - 0.34, max(HEAD, house.door[3]) + 0.2))
    return (under, top) if under > max(HEAD, house.door[3]) + 0.06 else None


def _portico(house):
    """Columns from the ground to the roof, a beam on them and a ceiling between beam and wall."""
    face, a, b, depth, piers = house.run
    stone, r = house.kit["order"] or house.kit["masonry"], 0.22
    under, top = _beam(house)
    board = under + 0.62 * (top - 0.14 - under)  # the ceiling
    out = [face.box(stone, a, b, 0.0, depth - 0.06, board, top - 0.14),
           face.box(stone, a, b, depth - 0.5, depth - 0.06, under, board),
           face.box(stone, a, a + 0.44, 0.0, depth - 0.5, under, board),
           face.box(stone, b - 0.44, b, 0.0, depth - 0.5, under, board),
           face.box(stone, a, b, 0.0, depth, top - 0.14, top - 0.07),
           face.box(stone, a, b, 0.0, depth + 0.06, top - 0.07, top)]
    y = face.at + face.out * (depth - 0.28)
    for x in piers:
        out += [("column", stone, x, y, -0.05, under, r), _foot(stone, x, y, r)]
    for x in (piers[0], piers[-1]):  # flat pillars where the beam meets the wall
        out.append(face.box(stone, x - 0.19, x + 0.19, 0.0, 0.08, -0.05, under))
    middle = sum(house.door[:2]) / 2
    out.append(face.box("light", middle - 0.13, middle + 0.13, depth / 2 - 0.13, depth / 2 + 0.13, board - 0.05, board))
    return out


def crown(house):
    """``(x0, y0, x1, y1)`` of the gable on the front of the main roof, its ridge along y, or None.

    Over the portico it stands on the beam. Else it takes the foremost wall of the top storey that
    is no wider than the house is deep behind it, or a middle part of the longest one. It runs
    back only as far as the main roof covers it."""
    if not house.kit["gable"] or house.flat or not all(house.rings):
        return None
    tan, last = math.tan(math.radians(house.roof["pitch"])), len(house.floors) - 1
    depth = 0.0
    if house.run and house.kit["front"] == "portico":
        face, a, b, depth, _ = house.run
        spots = [(in_line(house, last, face), a, b)]
    else:
        fronts = [f for f in house.faces[last] if f.along == "x" and f.out > 0 and f.end - f.start > 2.4]
        spots = [(f, f.start, f.end) for f in sorted(fronts, key=lambda f: -f.at)]
        for f in sorted(fronts, key=lambda f: f.start - f.end):
            half = min(2.6, (f.end - f.start) / 3)
            near = [x for x in ((f.start + f.end) / 2, f.start + half, f.end - half)]
            spots += [(f, x - half, x + half) for x in near]
    for face, a, b in spots:
        half = (b - a) / 2
        back = face.at - (half + 0.35)
        if _behind(house, face, a, b) >= 2 * half + 0.4 and tan * half < 3.2:
            return a, back, b, face.at + depth
    return None


def _behind(house, face, a, b):
    """How far the top storey reaches back from a front wall over the whole width from ``a`` to ``b``."""
    solid = house.solid[-1]
    y, lines = face.at, sorted({r[1] for r in solid if r[1] < face.at - 0.1}, reverse=True)
    for line in lines:
        middle = (line + y) / 2
        cover = sorted((max(p, a), min(r, b)) for p, q, r, s in solid if q <= middle <= s and p < b and r > a)
        x = a
        for p, r in cover:
            if p <= x + 0.02:
                x = max(x, r)
        if x < b - 0.02:
            break
        y = line
    return face.at - y


def _heads(house, i, face, a, b):
    return max((h[3] for h in face.holes if h[0] < b and h[1] > a), default=0.0)


def _over(house, a, b, at):
    """Whether a wall of the storey above stands just behind the roof of a porch."""
    return len(house.floors) > 1 and any(
        f.along == "x" and f.out > 0 and abs(f.at - at) < 0.6 and f.start < b - 0.3 and f.end > a + 0.3
        for f in house.faces[1])


def _arcade(house):
    place = house.run
    face, a, b, depth, piers = place
    masonry, wide = house.kit["masonry"], RUNS["arcade"][1]
    high = house.floors[0]["height"]
    low, top = high - 0.26, high - 0.02  # of the slab
    apex = low - 0.2
    if apex < HEAD + 0.2:
        return []
    rim = top + (0.9 if _over(house, a, b, face.at) else 0.24)
    far = face.at + face.out * depth
    out = [face.box(masonry, a + 0.05, b - 0.05, 0.0, depth - 0.05, low, top),
           face.box("fx_terracotta_deck", a + 0.2, b - 0.2, 0.0, depth - 0.2, top, top + 0.015)]

    def row(u0, u1, openings):
        """Outline of piers and arches from u0 to u1, from the ground to the rim."""
        outline = [(u0, rim), (u0, -0.05)]
        for lo, hi in openings:
            rise, n = min((hi - lo) / 2, 0.95, apex - 1.75), 20
            outline.append((lo, -0.05))
            outline += [((lo + hi) / 2 - (hi - lo) / 2 * math.cos(math.pi * k / n),
                         apex - rise + rise * math.sin(math.pi * k / n)) for k in range(n + 1)]
            outline.append((hi, -0.05))
        return outline + [(u1, -0.05), (u1, rim)]

    fronts = [(p + wide / 2, q - wide / 2) for p, q in zip(piers, piers[1:])]
    out.append(("profile", masonry, "x", *sorted((far, far - face.out * wide)), row(a, b, fronts)))
    # The two ends reach into the corner piers, so that no joint shows there.
    side = sorted((face.at, far - face.out * 0.06))
    opening = sorted((face.at + face.out * 0.16, far - face.out * wide))
    out += [("profile", masonry, "y", x0, x1, row(*side, [opening])) for x0, x1 in ((a, a + wide), (b - wide, b))]
    for p, q in zip(piers, piers[1:]):
        # A lantern under the middle of every bay.
        m = (p + q) / 2
        out += [face.box("fx_dark_metal", m - 0.008, m + 0.008, depth / 2 - 0.008, depth / 2 + 0.008, low - 0.3, low),
                face.box("light", m - 0.06, m + 0.06, depth / 2 - 0.06, depth / 2 + 0.06, low - 0.48, low - 0.32),
                face.box("fx_dark_metal", m - 0.08, m + 0.08, depth / 2 - 0.08, depth / 2 + 0.08, low - 0.32, low - 0.3)]
    return out


def _veranda(house):
    face, a, b, depth, piers = house.run
    timber, wide = house.kit["posts"] or house.kit["timber"], RUNS["veranda"][1]
    high = house.floors[0]["height"]
    wall = high - (0.42 if len(house.floors) == 1 else 0.06)  # the roof at the wall, under the eaves
    eave = wall - 0.2
    if eave - 0.22 < HEAD or wall - 0.139 < _heads(house, 0, face, a, b):
        return []
    y0, y1 = face.at, face.at + face.out * (depth + 0.3)
    out = [("slope", house.kit["lean"], a - 0.25, y0, b + 0.25, y1, wall, eave - 0.02, 0.04)]
    out.append(face.box(timber, a, b, depth - wide, depth, eave - 0.22, eave - 0.05))
    out.append(face.box(timber, a, b, 0.0, 0.07, wall - 0.14, wall - 0.06))
    out += [face.box(timber, x - wide / 2, x + wide / 2, depth - wide, depth, -0.05, eave - 0.22) for x in piers]
    count = max(2, round((b - a) / 0.6))
    rows = 12
    for k in range(count + 1):
        # Rafters follow the slope in short steps, hidden above the boards of the beam.
        x = a + 0.05 + (b - a - 0.1) * k / count
        for j in range(rows):
            near, far = depth * j / rows, depth * (j + 1) / rows
            z = wall - 0.045 - (wall - eave) * far / (depth + 0.3)
            out.append(face.box(timber, x - 0.025, x + 0.025, near, far, z - 0.1, z))
    for x in piers:
        out.append(face.box("light", x - 0.03, x + 0.03, depth - wide - 0.05, depth - wide, eave - 0.42, eave - 0.3))
    return out


def _pergola(house):
    face, a, b, depth, piers = house.run
    timber, wide = house.kit["posts"] or house.kit["timber"], RUNS["pergola"][1]
    z = min(house.floors[0]["height"] - 0.3, 2.75)
    if z - 0.2 < max(HEAD, _heads(house, 0, face, a, b) - 0.1):
        return []
    out = [face.box(timber, a, b, depth - wide, depth, z - 0.2, z), face.box(timber, a, b, 0.0, 0.08, z - 0.2, z)]
    out += [face.box(timber, x - wide / 2, x + wide / 2, depth - wide, depth, -0.05, z - 0.2) for x in piers]
    count = max(3, round((b - a) / 0.34))
    out += [face.box(timber, x - 0.03, x + 0.03, 0.0, depth + 0.25, z, z + 0.14)
            for x in (a + 0.05 + (b - a - 0.1) * k / count for k in range(count + 1))]
    return out


def porch(house):
    """``(face, start, end, underside, top)`` of the porch with columns, or None. It also takes the place of a portico that does not fit."""
    if house.kit["front"] not in ("columns", "portico") or house.run or not house.front:
        return None
    face, (lo, hi, _, head) = house.front, house.door[:4]
    half, middle = max(1.55, (hi - lo) / 2 + 0.95), (lo + hi) / 2
    a, b = middle - half, middle + half
    high = house.floors[0]["height"]
    top = high - 0.06
    under = max(head + 0.12, min(top - 0.42, 2.75))
    x0, y0, x1, y1 = face.rect(a, b, PORCH + 0.2)
    if any(p < x1 and r > x0 and q < y1 and s > y0 + 0.05 for p, q, r, s in house.solid[0]):
        return None
    if top - under < 0.2 or b > face.end + 0.6 or a < face.start - 0.6 or not house.open_air(0, face, a, b, PORCH):
        return None
    return face, a, b, under, top


def _columns(house):
    face, a, b, under, top = house.porch
    masonry, r = house.kit["order"] or house.kit["masonry"], 0.17
    out = [face.box(masonry, a, b, 0.0, PORCH, under, top - 0.1),
           face.box(masonry, a - 0.06, b + 0.06, 0.0, PORCH + 0.06, top - 0.1, top - 0.04),
           face.box(masonry, a - 0.12, b + 0.12, 0.0, PORCH + 0.12, top - 0.04, top)]
    y = face.at + face.out * (PORCH - 0.26)
    lo, hi = house.door[:2]
    inner = [x for x in (lo - 0.42, hi + 0.42) if a + 0.75 < x < b - 0.75]
    for x in (a + 0.26, *inner, b - 0.26):
        out += [("column", masonry, x, y, -0.05, under, r), _foot(masonry, x, y, r)]
    for x in (a + 0.26, b - 0.26):
        out.append(face.box(masonry, x - 0.17, x + 0.17, 0.0, 0.07, -0.05, under))
    middle = (a + b) / 2
    out.append(face.box("light", middle - 0.11, middle + 0.11, PORCH / 2 - 0.11, PORCH / 2 + 0.11, under - 0.05, under))
    if _over(house, a, b, face.at):
        # A balcony with turned balusters stands on the porch.
        out += [face.box(masonry, a, b, PORCH - 0.18, PORCH, top + 0.74, top + 0.84),
                face.box(masonry, a, b, PORCH - 0.18, PORCH, top, top + 0.09)]
        for x in (a, b - 0.18):
            out += [face.box(masonry, x, x + 0.18, 0.0, PORCH - 0.18, top + 0.74, top + 0.84),
                    face.box(masonry, x, x + 0.18, 0.0, PORCH - 0.18, top, top + 0.09)]
        front = face.at + face.out * (PORCH - 0.09)
        for x0, y0, x1, y1 in ((a + 0.09, front, b - 0.09, front), (a + 0.09, face.at + face.out * 0.1, a + 0.09, front),
                               (b - 0.09, face.at + face.out * 0.1, b - 0.09, front)):
            count = max(2, round(math.hypot(x1 - x0, y1 - y0) / 0.21))
            out += [("column", masonry, x0 + (x1 - x0) * k / count, y0 + (y1 - y0) * k / count, top + 0.09, top + 0.74, 0.042)
                    for k in range(count + 1)]
    else:
        ends = sorted((face.at - face.out * 0.9, face.at + face.out * (PORCH + 0.12)))
        out.append(("pediment", masonry, a - 0.12, b + 0.12, *ends, top, 0.2 * (b - a)))
    return out


def along_front(house):
    """Parts of the ground floor that a visitor meets before the house."""
    if house.porch:
        return _columns(house)
    if not house.run:
        return []
    return {"arcade": _arcade, "veranda": _veranda, "pergola": _pergola, "portico": _portico}[house.kit["front"]](house)


def front_volumes(house):
    """Coarse solids of ``along_front`` for cameras and plants: every pier, and the roof."""
    parts = [p for p in along_front(house) if p[0] != "light"]
    if not parts:
        return []
    made = [box_of(p) for p in parts]
    # A row of arches stands on its piers; their middles are known.
    solid = [b for p, b in zip(parts, made) if b[2] < 0.5 and p[0] != "profile"]
    if house.run:
        face, _, _, depth, piers = house.run
        wide = RUNS[house.kit["front"]][1]
        solid += [face.box("", x - wide / 2, x + wide / 2, depth - wide, depth, -0.05, 2.0)[1:] for x in piers]
    low = min(b[2] for b in made if b[2] >= 0.5 and b[5] - b[2] > 0.02)
    return [*solid, (min(b[0] for b in made), min(b[1] for b in made), low,
                     max(b[3] for b in made), max(b[4] for b in made), max(b[5] for b in made))]


# ---------------------------------------------------------------- on the walls

def _blank(house, i, face):
    """Stretches of a wall without an opening, a hand's width clear of everything."""
    taken = sorted([(h[0] - 0.14, h[1] + 0.14) for h in face.holes]
                   + [(a - 0.05, b + 0.05) for k, f, a, b in house.stone if k == i and f is face]
                   + [(a, b) for f, a, b in house.hoods[i] if f is face])
    out, x = [], face.start + 0.12
    for a, b in [*taken, (face.end - 0.12, math.inf)]:
        if a - x > 0.95:
            out.append((x, a))
        x = max(x, b)
    return out


def slats(house, i):
    """Upright timber before dark boards over blank walls, so that no side of the house is bare."""
    out, high = [], house.floors[i]["height"]
    low = 0.12 if i == 0 else 0.0
    top = high - 0.06
    for face in house.faces[i]:
        for a, b in _blank(house, i, face):
            if not house.open_air(i, face, a, b, 0.3):
                continue
            count = max(4, round((b - a) / STEP))
            step = (b - a) / count
            out.append(face.box("fx_dark_cladding", a, b, 0.0, 0.02, low, top))
            out += [face.box(house.kit["timber"], a + (k + 0.5) * step - SLAT / 2, a + (k + 0.5) * step + SLAT / 2,
                             0.02, 0.07, low, top) for k in range(count)]
    return out


def _corner(house, i, x, y, dx, dy):
    """Whether the wall ends at an outside corner: open ground on three sides of it."""
    solid = house.solid[i]
    inside = [any(a <= x + sx * 0.05 <= c and b <= y + sy * 0.05 <= d for a, b, c, d in solid)
              for sx in (-1, 1) for sy in (-1, 1)]
    return sum(inside) == 1


def trims(house, i):
    """String courses, the cornice under the roof and the corner stones of a classic house."""
    stone, out = house.kit["order"] or house.kit["masonry"], []
    high, last = house.floors[i]["height"], i == len(house.floors) - 1
    for face in house.faces[i]:
        reach = [0.0, 0.0]
        for k, end in enumerate((face.start, face.end)):
            x, y = (end, face.at) if face.along == "x" else (face.at, end)
            if not _corner(house, i, x, y, 0, 0):
                continue
            reach[k] = 1.0
            sign, z, row = 1 if k == 0 else -1, 0.45 if i == 0 else 0.14, 0
            # Long and short stones take turns, on the other wall the other way round.
            while z + 0.3 < high - 0.34:
                wide = (0.52, 0.3)[(row + (face.along == "y")) % 2]
                p, q = sorted((end - sign * 0.028, end + sign * wide))
                if not any(h[0] - 0.2 < q and h[1] + 0.2 > p for h in face.holes):
                    out.append(face.box(stone, p, q, 0.0, 0.028, z + 0.008, z + 0.3))
                z, row = z + 0.308, row + 1
        head = max((h[3] for h in face.holes), default=0.0)

        def course(z0, z1, deep):
            out.append(face.box(stone, face.start - deep * reach[0], face.end + deep * reach[1], 0.0, deep, z0, z1))

        if i:
            course(-0.12, 0.02, 0.07)
            course(0.02, 0.08, 0.11)
        if last and head < high - 0.3:
            course(high - 0.3, high - 0.18, 0.05)
            course(high - 0.18, high - 0.07, 0.12)
            course(high - 0.07, high - 0.005, 0.2)
    return out


def rails(house, i, kind):
    """A railing right before tall glass upstairs, where no frame or terrace has one."""
    out = []
    if i == 0:
        return out
    dark = house.kit["dark"]
    for face in house.faces[i]:
        framed = [(a, b) for f, a, b in house.hoods[i] if f is face]
        for lo, hi, sill, head, what, _ in face.holes:
            if what != "window" or sill > 0.5 or any(a <= lo and hi <= b for a, b in framed):
                continue
            if not house.open_air(i, face, lo, hi, 0.3):
                continue
            a, b = lo - 0.03, hi + 0.03
            if kind == "glass":
                out += [face.box("glass", a, b, 0.09, 0.102, sill + 0.03, 1.05),
                        face.box(dark, a, b, 0.075, 0.117, 1.05, 1.08)]
            else:
                count = max(3, round((b - a) / 0.115))
                out += [face.box(dark, a, b, 0.08, 0.12, 1.02, 1.06), face.box(dark, a, b, 0.09, 0.11, sill + 0.05, sill + 0.08)]
                out += [face.box(dark, x - 0.008, x + 0.008, 0.092, 0.108, sill + 0.08, 1.02)
                        for x in (a + (b - a) * k / count for k in range(count + 1))]
            for x in (a, b - 0.03):
                out.append(face.box(dark, x, x + 0.03, 0.0, 0.12, 0.98, 1.05))
    return out
