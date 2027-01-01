"""A garden that fits itself to the house. Pure data, no Blender.

``lay(plan, records)`` looks at the outline of the ground floor and at the front door and
plans what stands before the front: a terrace with loungers, a parasol and a pool on the
roomier side of the walk, a table under a pergola on the other, then pots, beds and the small
things that make a garden look lived in. Every piece goes down only where it has room: not
before a door, not on the walk, not in another piece. What finds no place is left out.

The owner's wishes are in the plan's ``site``: ``pool`` false for no pool, ``garden`` false for
no garden at all, ``without`` a list of single parts (``PARTS``). A villa has a garden of its
own (``villa_yard.py``). Plan metres, x to the
right, positive y to the street; heights from the ground floor's boards.
"""

import math

from planfilm.building import villa
from planfilm.furniture import placement

from . import environments, plot

GROUND = -0.43
PAVED = GROUND + 0.055  # top of the terraces
WATER = -0.51
SOIL = 0.11  # how far the earth of a bed stays inside the bed
PARTS = {
    "pool": "Havuz", "float": "Deniz yatağı", "loungers": "Şezlonglar", "parasol": "Şemsiye", "swing": "Salıncak",
    "dining": "Bahçe masası", "pergola": "Pergola", "oven": "Taş fırın", "bicycle": "Bisiklet", "dog": "Köpek",
    "cat": "Kedi", "barrow": "El arabası", "boots": "Çizmeler", "pots": "Saksılar", "flowers": "Çiçekler",
    "palms": "Palmiyeler", "lights": "Işıklar",
}
# The ground is level this far beside the house (site_layout.rise).
REACH = 2.2
COPING = 0.36
ROAM, SWAY = 0.3, 16  # metres and degrees the thing on the water moves to either side
CANOPY = 1.46  # radius of the open parasol
FACE = 0.3  # from the edge of a room to the outside of its stone wall, and a little air
TERRACE, DINING = 2.8, 4.2  # depth of the two paved places
BESIDE, JOINT = 0.12, 0.02  # from the front path to what stands beside it, and to its paving
STRIP = 0.5  # ground narrower than this between path and paving is paved too
STEPS = 0.78
POOL = (2.8, 6.4)
PERGOLA = 6.5
# Length of a table and how many chairs stand on each long side.
TABLES = ((2.5, 3), (1.8, 2), (1.3, 1))
TABLE_DEEP, CHAIR = 0.95, 0.72
WALK = 0.7
VIEW = 5.0, 0.4  # nothing tall this far out before a door or deep window, and this much wider than it


def wanted(plan):
    """The parts the owner wants."""
    site = plan.get("site") if isinstance(plan.get("site"), dict) else {}
    if site.get("garden") is False:
        return set()
    out = set(PARTS) - {str(v) for v in site.get("without") or ()}
    if site.get("pool") is False:
        out.discard("pool")
    if "pool" not in out:
        out.discard("float")
    if "dining" not in out:
        out.discard("pergola")
    return out


def entrance(plan):
    """(x, y, width) of the front door on the ground floor, or None."""
    index = (plan.get("tour") or {}).get("entry")
    doors = placement.openings(plan["floors"][0])
    if type(index) is not int or not 0 <= index < len(doors) or not doors[index].flat or doors[index].slant:
        return None
    door = doors[index]
    return (door.low + door.high) / 2, door.line, door.high - door.low


class Yard:
    """The ground before the house and the rules for putting a piece on it."""

    def __init__(self, plan, records, entry):
        self.level, self.records = plan["floors"][0], records
        self.trees, self.flowers = environments.planting(plan)
        self.top = PAVED
        self.rooms = [r["rect"] for r in self.level["rooms"]]
        self.left = min(r[0] for r in self.rooms)
        self.right = max(r[0] + r[2] for r in self.rooms)
        self.front = max(r[1] + r[3] for r in self.rooms)
        self.rear = min(r[1] for r in self.rooms)
        x, y, door = entry
        porch = next((r["rect"] for r in self.level["rooms"] if r["kind"] == "terrace"
                      and abs(r["rect"][1] - y) < 0.2 and r["rect"][0] <= x <= r["rect"][0] + r["rect"][2]), None)
        wide = min(porch[2] if porch else max(1.65, door + 0.28), 2.4)
        start = (porch[1] + porch[3] if porch else y)
        self.door = x
        self.steps = (x - wide / 2 - 0.3, start, wide + 0.6, STEPS)
        if porch:
            self.steps = (porch[0] - 0.3, start, porch[2] + 0.6, STEPS)
        self.path = (x - (wide + 0.18) / 2, start + STEPS, wide + 0.18, max(self.front + 9.5, start + STEPS + 7) - start - STEPS)
        self.villa = villa.house(plan)
        self.parts = self.villa.volumes() if self.villa else []
        self.ring = plot.corners(plan)
        if self.ring:
            end = plot.walk_end(self.ring, self.path[0], self.path[2], self.path[1])
            if end is not None:
                self.path = (*self.path[:3], end - self.path[1])
        # Steps to a lower or higher street, with the low walls beside them.
        steps = plot.stairs(plan, self.path[0], self.path[2], self.path[1])
        self.stairs = None
        if steps and steps["fits"]:
            x, y, w, d = steps["rect"]
            self.stairs = (x - plot.CHEEK, y, w + 2 * plot.CHEEK, d)
        self.zones = [zone for zone, _ in placement.zones(self.level)]
        self.pool = None
        self.paving = []
        self.items = []

    def low(self, x0, y0, x1, y1):
        """The underside of the lowest canopy, frame or eave of a villa over a place."""
        return min((c for a, b, c, d, e, _ in self.parts if a < x1 and d > x0 and b < y1 and e > y0), default=math.inf)

    def wall(self, x0, x1):
        """How far the house comes forward between two places; so do steps that take much of them."""
        x, _, w, _ = self.steps
        rects = [*self.rooms, self.steps] if min(x1, x + w) - max(x0, x) > 0.7 else self.rooms
        return max((y + d for x, y, w, d in rects if x < x1 - 0.01 and x + w > x0 + 0.01), default=None)

    def held(self, x0, x1, y0, y1):
        """Whether this ground lies on the plot, clear of its wall. Without a plot all of it does."""
        return not self.ring or x1 > x0 and y1 > y0 and plot.holds(
            self.ring, plot.box(x0, y0, x1 - x0, y1 - y0), plot.THICK + plot.ROOM)

    def across(self, x0, x1, y0, y1):
        """The part of x0..x1 that fits on the plot from y0 to y1, cut at the end away from the door."""
        step = 0.05 if x0 >= self.door else -0.05
        while x1 - x0 > 0.5 and not self.held(x0, x1, y0, y1):
            x0, x1 = (x0, x1 - step) if step > 0 else (x0 - step, x1)
        return x0, x1

    def deep(self, x0, x1, y0, y1):
        """How far down from y0 the ground may go, at most to y1."""
        while y1 > y0 and not self.held(x0, x1, y0, y1):
            y1 -= 0.05
        return max(y0, y1)

    def shape(self, item):
        return placement.corners(item)

    def free(self, item, gap=0.04):
        """Whether a piece may stand there."""
        shape = self.shape(item)
        x0, y0, x1, y1 = placement.box(shape)
        # A tree on the side lawn reserves its whole crown, beyond the terrace.
        limit = 9 if "tree" in item else REACH + 0.6
        if x0 < self.left - limit or x1 > self.right + limit or y1 > self.path[1] + self.path[3]:
            return False
        if self.ring and not plot.holds(self.ring, shape, plot.THICK + 0.05):
            return False
        solid = [(r, 0.1) for r in self.rooms] + [(self.steps, 0.02), (self.path, 0.02)]
        if self.stairs:
            solid.append((self.stairs, 0.02))
        if self.pool and item["kind"] != "garden_float":
            x, y, w, d = self.pool
            solid.append(((x - COPING, y - COPING, w + 2 * COPING, d + 2 * COPING), -0.12))
        for (x, y, w, d), room in solid:
            if placement.depth(shape, placement.rect(x - room, y - room, x + w + room, y + d + room)) > 0:
                return False
        if any(placement.depth(shape, zone) > 0 for zone in self.zones):
            return False
        if item["kind"] == "garden_parasol" and _pokes(item, self.rooms):
            return False
        return all(placement.depth(shape, self.shape(other)) < -gap for other in self.items if not other.get("high"))

    def item(self, kind, x, y, yaw=0.0, size=None, z=None, **more):
        """A piece of ``kind``; its model is the set's first of that kind."""
        names = sorted((r["rank"][kind], n) for n, r in self.records.items() if kind in r["types"])
        if size is None and not names:
            return None
        out = {"kind": kind, "rotation": 0, "yaw": yaw, "z": self.top if z is None else z, **more}
        if size is None:
            out["model"] = names[more.get("pick", 0) % len(names)][1]
            size = self.records[out["model"]]["size_m"]
        k = out.get("scale", 1.0)
        w, d = size[0] * k, size[1] * k
        out["rect"] = [round(x - w / 2, 4), round(y - d / 2, 4), round(w, 4), round(d, 4)]
        out["tall"] = round(size[2] * k, 4)
        return out

    def put(self, kind, spots, gap=0.04, **more):
        """The piece at the first of ``spots`` (x, y, yaw) with room for it, or None."""
        for x, y, yaw in spots:
            item = self.item(kind, x, y, yaw, **more)
            if item is None:
                return None
            if self.free(item, gap):
                self.items.append(item)
                return item
        return None


def _pokes(item, rooms):
    """Whether an open parasol reaches into the wall of the house."""
    x, y = placement.middle(item)
    return any(math.hypot(max(u - x, 0, x - u - w), max(v - y, 0, y - v - d)) < CANOPY + FACE - 0.05 for u, v, w, d in rooms)


def _near(middle, low, high, step=0.15):
    """Places between two ends, the ones nearest to ``middle`` first."""
    if high < low:
        return []
    count = int((high - low) / step) + 1
    return sorted((low + (high - low) * i / max(1, count - 1) for i in range(count)), key=lambda v: abs(v - middle))


def _sides(yard, parts):
    """((x0, x1) of the pool's place, (x0, x1) of the table's place); None without room."""
    left = (yard.left - REACH, yard.path[0] - BESIDE)
    right = (yard.path[0] + yard.path[2] + BESIDE, yard.right + REACH)
    if yard.ring:
        # The paved places end where the plot does; on a short plot they are less deep.
        left, right = (yard.across(*s, yard.front - 0.1, yard.front + 1.6) for s in (left, right))
    big, small = sorted((left, right), key=lambda s: s[0] - s[1])
    least, table = POOL[0] + 2 * COPING, TABLES[-1][0] + 1.6
    if big[1] - big[0] < least:
        return None, None
    if "dining" not in parts:
        return big, None
    if small[1] - small[0] >= table:
        return big, small
    if big[1] - big[0] < least + table + 0.4:
        return big, None
    # Both on one side: the table keeps the wall by the door, the pool goes to the outer end.
    share = max(table, min(4.6, (big[1] - big[0] - 0.4) * 0.45))
    if big is right:
        return (big[0] + share + 0.4, big[1]), (big[0], big[0] + share)
    return (big[0], big[1] - share - 0.4), (big[1] - share, big[1])


def _pave(yard, x0, x1, end, name):
    """Paving from every part of the wall to one straight edge."""
    cuts = sorted({x0, x1, *(v for x, _, w, _ in [*yard.rooms, yard.steps] for v in (x, x + w) if x0 < v < x1)})
    base = yard.wall(x0, x1)
    for a, b in zip(cuts, cuts[1:]):
        start = yard.wall(a, b)
        start = base if start is None else max(start, base - 3.0)
        if b - a > 0.02 and end - start > 0.05:
            last = yard.paving[-1] if yard.paving else None
            if last and last["name"] == name and abs(last["rect"][1] - start) < 0.001 and abs(sum(last["rect"][::2]) - a) < 0.001:
                last["rect"][2] = round(b - last["rect"][0], 4)  # one field of stones, no seam
            else:
                yard.paving.append({"rect": [round(v, 4) for v in (a, start, b - a, end - start)], "name": name})


def _join(yard):
    """Lay the paving beside the front path up to the path, so no strip of earth shows between."""
    x, _, w, _ = yard.path
    rects = [area["rect"] for area in yard.paving]
    left = [r for r in rects if 0 < x - (r[0] + r[2]) < STRIP]
    right = [r for r in rects if 0 < r[0] - (x + w) < STRIP]
    if left:
        near = max(left, key=lambda r: r[0] + r[2])
        near[2] = round(x - JOINT - near[0], 4)
    if right:
        near = min(right, key=lambda r: r[0])
        end = near[0] + near[2]
        near[0] = round(x + w + JOINT, 4)
        near[2] = round(end - near[0], 4)


def _water(yard, parts, place):
    """The terrace before the wall and the pool before the terrace."""
    a, b = place
    wide = min(POOL[1], b - a - 2 * COPING - 0.3)
    deep = 3.3 if wide > 4 else 2.8
    x = max(a + COPING, min((a + b) / 2, yard.right - 1.0, max(yard.left + 1.0, (a + b) / 2)) - wide / 2)
    x = min(x, b - COPING - wide)
    ends = max(a, x - 0.9), b if b - x - wide < 1.6 else x + wide + 0.9
    wall = yard.wall(*ends)
    wall = yard.front if wall is None else wall
    edge = yard.deep(*ends, wall, wall + TERRACE)
    if "pool" in parts:
        yard.pool = _basin(yard, a, b, x, edge, wide, deep)
    _pave(yard, *ends, edge, "terrace")
    return ends, wall, edge


def _basin(yard, a, b, x, edge, wide, deep):
    """The water before the terrace, smaller where the plot is; None where it does not fit."""
    if not yard.ring:
        return x, edge + COPING, wide, deep
    for d in (deep, 2.8, 2.4):
        w = wide
        while w >= POOL[0]:
            usual = x + (wide - w) / 2
            for left in [usual, *_near(usual, a + COPING, b - COPING - w, 0.2)]:
                water = placement.rect(left - 1, edge + COPING - 1, left + w + 1, edge + COPING + d + 1)
                if any(placement.depth(water, placement.rect(u, v, u + p, v + q)) > 0 for u, v, p, q in yard.rooms):
                    continue  # a metre of ground stays between the water and the house
                if yard.held(left - COPING, left + w + COPING, edge, edge + d + 2 * COPING):
                    return left, edge + COPING, w, d
            w -= 0.4
    return None


def _rest(yard, parts, ends, wall, edge):
    """Loungers under a parasol, a swing, the animals and the float."""
    a, b = ends
    middle = yard.pool[0] + yard.pool[2] / 2 if yard.pool else (a + b) / 2
    y, pair = wall + 1.5, []
    if "loungers" in parts:
        for apart in (1.2, 1.0):
            for x in _near(middle, a + apart + 0.45, b - apart - 0.45):
                two = [yard.item("garden_lounger", x + s * apart, y, 3 * s) for s in (-1, 1)]
                if all(two) and all(map(yard.free, two)):
                    pair = two
                    break
            if pair:
                break
        yard.items += pair
        if not pair:
            one = yard.put("garden_lounger", [(x, y, 3) for x in _near(middle, a + 0.5, b - 0.5)])
            pair = [one] if one else []
    if pair:
        xs = [placement.middle(p)[0] for p in pair]
        middle = sum(xs) / len(xs)
    if "parasol" in parts:
        spots = [(middle + dx, wall + dy, 11) for dx in ((0,) if len(pair) != 1 else (0.75, -0.75)) for dy in (CANOPY + FACE, 1.9, 2.1)]
        spots += [(x, wall + CANOPY + FACE, 11) for x in _near(middle, a + 0.6, b - 0.6, 0.4)]
        yard.put("garden_parasol", spots, size=(0.54, 0.54, 2.6))
    if "swing" in parts:
        inner = b if abs(b - yard.door) < abs(a - yard.door) else a
        sign = 1 if inner == b else -1
        reach = [inner - sign * v for v in (0.75, 1.0, 1.3)] + [a + b - inner + sign * v for v in (0.75, 1.0, 1.3)]
        yard.put("garden_swing", [(x, wall + dy, 24 * (1 if x > middle else -1)) for x in reach for dy in (1.45, 1.1, 1.9)], 0.1)
    if "dog" in parts:
        spots = [(middle + dx, edge - 0.42, 62) for dx in (0, 0.2, -0.2)]
        spots += [(middle + dx, wall + dy, 75) for dy in (1.0, 0.8) for dx in (0, 0.15, -0.15)]  # in the shade
        spots += [(x, edge - 0.42, 75) for x in _near(middle, a + 0.6, b - 0.6, 0.3)]
        yard.put("garden_dog", spots)
    if pair:
        x, y = placement.middle(pair[-1])
        yard.put("basket", [(x + dx, y + dy, 20) for dx in (0.72, -0.72) for dy in (0.5, 0.2, 0.75)], scale=0.75)
    if pair and "cat" in parts:
        cat = yard.item("cat", placement.middle(pair[0])[0], placement.middle(pair[0])[1] + 0.42, 70, on=yard.items.index(pair[0]), high=True)
        if cat:
            yard.items.append(cat)
    if yard.pool and "float" in parts:
        x, y, w, d = yard.pool
        ring = yard.item("garden_float", x + w * (0.34 if x + w / 2 < yard.door else 0.66), y + max(0.95, d * 0.3), 24, z=WATER - 0.075, high=True)
        if ring and w > 2.4:
            yard.items.append(ring)


def _table(yard, parts, place):
    """A set table with chairs under a pergola, the oven and the bicycle at the wall."""
    a, b = place
    right = a > yard.door
    if right:
        b = min(b, max(yard.right, a + PERGOLA))
        a = max(a, b - PERGOLA)
    else:
        a = max(a, min(yard.left, b - PERGOLA))
        b = min(b, a + PERGOLA)
    wall = yard.wall(a, b)
    wall = yard.front if wall is None else wall
    edge = yard.deep(a, b, wall, wall + DINING)
    if edge - wall < 2.6:
        return None, None  # no room for a table and its chairs before the wall of the plot
    _pave(yard, a, b, edge, "dining")
    roof = (a, wall, b - a, edge - wall)
    pergola = _pergola(yard, roof) if "pergola" in parts else None
    c, d = a, b
    if "oven" in parts and b - a > 4.4:
        spots = [((b - v, wall + 0.84, 10) if right else (a + v, wall + 0.84, -10)) for v in (0.8, 0.95, 1.2)]
        oven = yard.put("garden_oven", spots)
        if oven:
            c, d = (a, oven["rect"][0] - 0.1) if right else (oven["rect"][0] + oven["rect"][2] + 0.1, b)
    chairs = any("garden_chair" in r["types"] for r in yard.records.values())
    middle = (c + d) / 2
    for long, count in TABLES:
        done = False
        for y in (wall + 2.15, wall + 2.4, wall + 1.9):
            for x in _near(middle, c + long / 2 + 0.25, d - long / 2 - 0.25, 0.2):
                table = yard.item("garden_table", x, y, size=(long, TABLE_DEEP, 0.75))
                seats = []
                if chairs:
                    for i in range(count):
                        u = x + (i - (count - 1) / 2) * long / count * 0.96
                        for s in (-1, 1):
                            lean = (4, -7, 5, -3, 8, -5)[(2 * i + (s > 0)) % 6]
                            seats.append(yard.item("garden_chair", u, y + s * CHAIR, (0 if s < 0 else 180) + lean, seat=True))
                else:
                    seats = [yard.item("garden_bench", x, y + s * 0.72, size=(long * 0.9, 0.34, 0.45), seat=True) for s in (-1, 1)]
                if all(yard.free(p, 0.05) for p in [table, *seats]):
                    yard.items += [table, *seats]
                    done = True
                    break
            if done:
                break
        if done:
            break
    if "bicycle" in parts:
        yard.put("garden_bicycle", [(x, wall + 0.46, 3) for x in _near(a + 1.2 if right else b - 1.2, a + 0.9, b - 0.9, 0.2)])
    return roof, pergola


def _pergola(yard, roof):
    """Posts and beams over the table; posts at the wall too where a porch is behind it."""
    x, y, w, d = roof
    front = y + d - 0.3
    count = max(2, math.ceil((w - 0.5) / 4.2) + 1)
    xs = [x + 0.12 + (w - 0.24) * i / (count - 1) for i in range(count)]
    behind = [(u - 0.1, u + a + 0.1) for u, v, a, b in (
        r["rect"] for r in yard.level["rooms"] if r["kind"] != "terrace") if abs(v + b - y) < 0.05]
    leaning = all(any(p <= u <= q for p, q in behind) for u in xs)
    posts = [(u, front) for u in xs] + [(u, y + 0.14) for u in xs if not any(p <= u <= q for p, q in behind)]
    kept = []
    for u, v in posts:
        # A post gives way sideways to a door or the steps; the beams reach over it.
        post = yard.put("garden_post", [(u + dx, v, 0) for dx in (0, 0.2, -0.2, 0.45, -0.45, 0.7, -0.7)], 0.0, size=(0.15, 0.15, 2.6), z=GROUND)
        if post:
            kept.append([round(p, 4) for p in placement.middle(post)])
    if len(kept) < len(posts):
        yard.items = [i for i in yard.items if i["kind"] != "garden_post"]
        return None
    top = min(2.62, yard.level.get("height", 3.05) - 0.42, yard.low(x - 0.1, y, x + w + 0.1, y + d + 0.15) - 0.1)
    return {"rect": [round(v, 4) for v in (x, y, w, d)], "posts": kept, "leaning": leaning, "wall": [[round(max(p, x), 4), round(min(q, x + w), 4)] for p, q in behind if min(q, x + w) - max(p, x) > 0.3], "top": round(top, 3)}


def _small(yard, parts, ends, wall, edge, roof):
    """Pots at the wall and the door, boots, the barrow and lanterns."""
    windows = [o for o in placement.openings(yard.level) if o.flat and abs(o.line - wall) < 0.4]
    if "pots" in parts:
        x, y, w, _ = yard.steps
        for sx in (x - 0.3, x + w + 0.3):
            yard.put("garden_urn", [(sx, y + dy, 0) for dy in (0.42, 0.6)], size=(0.5, 0.5, 0.43))
        spans = [(ends[0], ends[1], wall)] + ([(roof[0], roof[0] + roof[2], roof[1])] if roof else [])
        pick = 0
        for a, b, line in spans:
            for x in (a + 0.45, b - 0.45, a + 1.05, b - 1.05, (a + b) / 2, a + (b - a) * 0.3, a + (b - a) * 0.7):
                if any(o.low - 0.75 < x < o.high + 0.75 and abs(o.line - line) < 0.4 for o in windows):
                    continue
                size = (0.95, 0.72, 0.85, 0.62)[pick % 4]
                if yard.put("garden_pot", [(x, line + 0.4, 47 * pick % 360)], pick=pick, scale=size):
                    pick += 1
                if pick >= 7:
                    break
        yard.put("garden_jar", [(x, edge - 0.45, 20) for x in (ends[0] + 0.45, ends[1] - 0.45)], size=(0.6, 0.6, 0.86))
    if "boots" in parts:
        x, y, w, _ = yard.steps
        yard.put("garden_boots", [(px, y + dy, 22) for dy in (0.95, 1.15, 0.5) for px in (x + w + 0.5, x - 0.5)])
    if "barrow" in parts:
        x, y, w, d = yard.path
        # Behind the place from which the film looks at the table, not in it.
        far = [(roof[0] + roof[2] * k, roof[1] + roof[3] + 2.8, -24) for k in (0.6, 0.35, 0.85)] if roof else []
        far += [(x + w + 1.6, y + 5.2, -24), (x - 1.6, y + 7.6, 24), (x + w + 1.6, y + 3.6, -24)]
        yard.put("garden_barrow", far, z=GROUND + 0.01)
    if "lights" in parts:
        x, y, w, d = yard.path
        spots = [(x - 0.28, y + 0.35), (x + w + 0.28, y + 0.35), (ends[0] + 0.3, edge - 0.3), (ends[1] - 0.3, edge - 0.3)]
        if roof:
            spots.append((roof[0] + 0.55, roof[1] + roof[3] - 0.35))
            spots.append((roof[0] + roof[2] - 0.55, roof[1] + roof[3] - 0.35))
        for i, (px, py) in enumerate(spots):
            yard.put("garden_lantern", [(px, py, 15 + 40 * i)], scale=(1.0, 0.8, 1.0, 0.85, 0.9, 0.8)[i])


def _paved(yard, x, y):
    return any(u <= x <= u + w and v <= y <= v + d for u, v, w, d in (p["rect"] for p in yard.paving))


def _palm_fits(yard, place):
    x, y, tall = place
    if any(a - 1.3 < x < d + 1.3 and b - 1.3 < y < e + 1.3 and c < tall + 1 for a, b, c, d, e, _ in yard.parts):
        return False  # its crown would stand in the eaves of a villa
    return yard.free(yard.item("garden_palm", x, y, size=(0.5, 0.5, tall), z=GROUND), 0.1) and not _paved(yard, x, y)


def _on_plot(yard, beds):
    """The beds, shortened to the plot; one that no longer looks like a bed is left out."""
    out = []
    for x, y, w, d in beds:
        if w > d:
            while w > 0.8 and not yard.held(x, x + w, y, y + d):
                x, w = x + 0.05, w - 0.1
        else:
            d = yard.deep(x, x + w, y, y + d) - y
        if yard.held(x, x + w, y, y + d) and max(w, d) > 0.8:
            out.append([x, y, w, d])
    return out


def accents(laid):
    """Tree centres, height and full crown width in the format used by camera blockers."""
    for item in laid["items"]:
        if "tree" in item:
            x, y, w, d = item["rect"]
            yield round(x + w / 2, 4), round(y + d / 2, 4), item["tall"], w


def _accents(yard, roof):
    """Try the side lawns first. A narrow plot may only have room for a column."""
    clear = [p["rect"] for p in yard.paving]
    if roof:
        clear.append(roof)
    if yard.pool:
        x, y, w, d = yard.pool
        clear.append((x - COPING, y - COPING, w + 2 * COPING, d + 2 * COPING))
    for index, tree in enumerate(yard.trees):
        tall = {"olive": 4.8, "cypress": 7.4 - 0.5 * index, "broadleaf": 5.0, "spruce": 6.2}[tree]
        radius = environments.CROWNS[tree][0] * tall
        size = (2 * radius, 2 * radius, tall)
        first = -1 if index == 1 else 1
        places = [(side, gap, offset) for side in (first, -first)
                  for gap, offset in ((2.8, 0.5), (1.2, -1.7), (0.6, -0.4), (3.1, 3.4), (1.5, -4))]
        for side, gap, offset in places:
            x = (yard.left if side < 0 else yard.right) + side * (radius + gap)
            y = yard.front + offset
            item = yard.item("garden_" + tree, x, y, size=size, z=GROUND, tree=tree, seed=11 * (index + 1))
            if any(a - radius < x < a + w + radius and b - radius < y < b + d + radius for a, b, w, d in clear):
                continue
            if yard.low(x - radius, y - radius, x + radius, y + radius) < tall + 1:
                continue
            if yard.free(item, 0.15):
                yard.items.append(item)
                break


def _plants(yard, parts, roof):
    """(beds, palms, boxes): flower strips, palm trees and the boxes under the front windows."""
    beds, palms, boxes = [], [], []
    x, y, w, d = yard.path
    if "flowers" in parts:
        for side in (-1, 1):
            at = x - 0.62 if side < 0 else x + w + 0.62
            start = max([p["rect"][1] + p["rect"][3] for p in yard.paving if p["rect"][0] - 0.6 < at < p["rect"][0] + p["rect"][2] + 0.6] or [y])
            if yard.pool and yard.pool[0] - COPING - 0.5 < at < yard.pool[0] + yard.pool[2] + COPING + 0.5:
                start = yard.pool[1] + yard.pool[3] + COPING
            if y + d - 1.2 - start > 0.8:
                beds.append([at - 0.38, start + 0.35, 0.76, y + d - 1.2 - start])
        if yard.pool:
            px, py, pw, pd = yard.pool
            beds.append([px - COPING, py + pd + COPING + 0.35, pw + 2 * COPING - (0.9 if px + pw > x - 1.6 and px < x else 0), 0.8])
        if roof:
            outer = roof[0] + roof[2] + 0.2 if roof[0] > yard.door else roof[0] - 0.95
            beds.append([outer, roof[1] + 0.4, 0.75, roof[3] - 0.6])
        beds = [[round(v, 4) for v in b] for b in _on_plot(yard, beds)]
        for o in placement.openings(yard.level):
            if o.kind == "window" and o.flat and 0.5 < o.sill < 1.4 and yard.wall(o.low, o.high) <= o.line + o.thick / 2 + 0.05:
                boxes.append([round(v, 4) for v in ((o.low + o.high) / 2, o.line + o.thick / 2, o.high - o.low + 0.1, o.sill)])
    if "palms" in parts and "palm" not in yard.trees:
        _accents(yard, roof)
    elif "palms" in parts:
        # Beside the front, far enough out to leave the walls free in the view from the garden.
        spots = [[(yard.left - u, yard.front + v, 5.2) for u, v in ((2.7, 0.4), (3.3, 0.9), (2.7, -1.2))],
                 [(yard.right + u, yard.front + v, 4.4) for u, v in ((2.7, 0.4), (3.3, 0.9), (2.7, -1.2))],
                 [(yard.left - 2.4, yard.front - 2.9, 3.6)]]
        for px, py, tall in (p for places in spots for p in [next((p for p in places if _palm_fits(yard, p)), None)] if p):
            trunk = yard.item("garden_palm", px, py, size=(0.5, 0.5, tall), z=GROUND)
            yard.items.append(trunk)
            palms.append([round(px, 4), round(py, 4), tall])
        beds = [b for b in beds if all(math.hypot(max(b[0] - u, 0, u - b[0] - b[2]), max(b[1] - v, 0, v - b[1] - b[3])) > 0.3 for u, v, _ in palms)]
    return beds, palms, boxes


def _strings(yard, parts, ends, wall, roof, pergola):
    """Strings of bulbs: crossed under the pergola and along the wall over the terrace."""
    if "lights" not in parts:
        return []
    out = []
    if pergola:
        x, y, w, d = roof
        spans = max(1, round(w / 3.1))
        z = pergola["top"] - 0.26
        for i in range(spans):
            u, v = x + 0.3 + (w - 0.6) * i / spans, x + 0.3 + (w - 0.6) * (i + 1) / spans
            out += [[[u, y + 0.15, z], [v, y + d - 0.35, z - 0.12], 0.16, 8], [[v, y + 0.15, z], [u, y + d - 0.35, z - 0.12], 0.16, 8]]
    a, b = max(ends[0], yard.left), min(ends[1], yard.right)
    if b - a > 1.5:
        count = max(1, round((b - a) / 2.75))
        z = min(yard.level.get("height", 3.05), 3.05) - 0.33
        for i in range(count):
            out.append([[a + (b - a) * i / count, wall + 0.32, z], [a + (b - a) * (i + 1) / count, wall + 0.32, z], 0.17, 7])
    return [[[round(v, 4) for v in p], [round(v, 4) for v in q], sag, n] for p, q, sag, n in out]


def _lamps(yard, parts, palms):
    """[x, y, z, bearing] of the evening's hidden lamps, by place: ``pool`` under the water at its
    left and right ends, ``trees`` at the foot of each palm, on the side the street sees."""
    if "lights" not in parts:
        return {"pool": [], "trees": []}
    pool = []
    if yard.pool:
        x, y, w, d = yard.pool
        count = max(1, round(d / 2.4))
        pool = [[x + s, y + d * (i + 0.5) / count, WATER - 0.55, turn] for i in range(count) for s, turn in ((0.03, 90), (w - 0.03, 270))]
    roots = palms or accents({"items": yard.items})
    trees = [[x + (0.42 if x < yard.door else -0.42), y + 0.5, GROUND + 0.09, 0] for x, y, *_ in roots]
    return {"pool": [[round(v, 4) for v in p] for p in pool], "trees": [[round(v, 4) for v in p] for p in trees]}


def burning(count, second, middle):
    """How many of ``count`` bulbs burn at a second of the closing view; the last one in part.

    They come on along the cable within about two seconds, and always before ``middle``, where
    the exposure of the view is measured."""
    first, last = min(0.4, 0.15 * middle), min(2.4, 0.85 * middle)
    return count * max(0.0, min(1.0, (second - first) / max(0.01, last - first)))


def _vines(yard, parts, pergola, wall):
    """[points, radius, share in flower]: a climber over the door and one on the pergola."""
    if "flowers" not in parts:
        return []
    out, high = [], yard.level.get("height", 3.05)
    x, y, w, d = yard.path
    door = next((o for o in placement.openings(yard.level) if o.flat and o.low <= yard.door <= o.high and abs(o.line - yard.steps[1]) < 0.3), None)
    if door:
        line = door.line + door.thick / 2 + 0.1
        over = min(high - 0.3, door.top + 0.42, yard.low(door.low - 0.8, line, door.high + 0.8, line + 0.3) - 0.3)
        for side in () if over < door.top else (1, -1) if pergola and pergola["rect"][0] > yard.door else (-1, 1):
            foot = (door.high if side > 0 else door.low) + side * 0.42
            blocked = any(o is not door and o.flat and abs(o.line - door.line) < 0.3 and o.low - 0.25 < foot < o.high + 0.25 for o in placement.openings(yard.level))
            if blocked or not any(u <= foot <= u + a and abs(v + b - door.line) < 0.3 for u, v, a, b in yard.rooms):
                continue
            far = (door.low if side > 0 else door.high) - side * 0.5
            path = [(foot + side * 0.1, line + 0.05, GROUND), (foot, line, 0.7), (foot - side * 0.03, line, 1.5), (foot - side * 0.12, line, over - 0.45),
                    (foot - side * 0.45, line, over - 0.08), ((foot + far) / 2, line, over), (far + side * 0.1, line, over - 0.12), (far - side * 0.2, line, over - 0.5)]
            out.append([path, 0.25, 0.8])
            break
    if pergola:
        u, v, a, b = pergola["rect"]
        away = 1 if u > yard.door else -1
        cx, front, top = u + a - 0.12 if away > 0 else u + 0.12, v + b - 0.3, pergola["top"]
        stem = [(cx + away * 0.14, front + 0.14, GROUND), (cx + away * 0.05, front + 0.08, 0.7), (cx, front + 0.06, 1.5), (cx, front, top - 0.1)]
        out.append([stem, 0.24, 0.75])
        out.append([[stem[-1], (cx - away * 0.5, front - 0.3, top + 0.12), (cx - away * 0.27 * a, front - 0.7, top + 0.14), (cx - away * 0.45 * a, front - 0.6, top + 0.14)], 0.42, 0.8])
        out.append([[(cx, front + 0.02, top - 0.05), (cx - away * 0.35 * a, front + 0.04, top - 0.05), (cx - away * 0.68 * a, front + 0.04, top - 0.05)], 0.23, 0.8])
    return [[[[round(c, 4) for c in p] for p in path], thick, share] for path, thick, share in out]


def lay(plan, records):
    """Everything that stands before the front, or None for a house without an entrance.

    ``pool`` is the water [x, y, w, d]; ``items`` have the keys of furniture items, their
    ``z`` is the height of the ground under them and ``on`` the piece they lie on."""
    parts, entry = wanted(plan), entrance(plan) if plan.get("floors") else None
    if not parts or entry is None or not plan["floors"][0]["rooms"]:
        return None
    yard = Yard(plan, records or {}, entry)
    if yard.villa and yard.villa.garden == "villa":
        from . import villa_yard

        return villa_yard.lay(yard, parts)
    water, table = _sides(yard, parts)
    if water is None:
        return None
    ends, wall, edge = _water(yard, parts, water)
    _rest(yard, parts, ends, wall, edge)
    roof, pergola = _table(yard, parts, table) if table else (None, None)
    _small(yard, parts, ends, wall, edge, roof)
    beds, palms, boxes = _plants(yard, parts, roof)
    _join(yard)
    return {
        "pool": [round(v, 4) for v in yard.pool] if yard.pool else None,
        "path": [round(v, 4) for v in yard.path], "steps": [round(v, 4) for v in yard.steps],
        **({"stairs": [round(v, 4) for v in yard.stairs]} if yard.stairs else {}),
        "paving": yard.paving, "pergola": pergola, "items": yard.items, "beds": beds, "palms": palms,
        **({"flowers": list(yard.flowers)} if beds and yard.flowers != ("lavender",) else {}),
        "boxes": boxes, "strings": _strings(yard, parts, ends, wall, roof, pergola),
        "vines": _vines(yard, parts, pergola, wall), "lamps": _lamps(yard, parts, palms),
    }


def looks_out(level):
    """Ground that stays low before the doors and deep windows of the house, as (x0, y0, x1, y1)."""
    out = []
    for o in placement.openings(level):
        if o.sill > 0.5 or not placement.outer(level, o):
            continue
        if o.slant:  # the box round the view, on both sides of the wall
            out.append(placement.box(o.strip(VIEW[0], -VIEW[1])))
            continue
        a, b = o.low - VIEW[1], o.high + VIEW[1]
        middle = (o.low + o.high) / 2
        for s in (-1, 1):
            near, far = sorted((o.line, o.line + s * VIEW[0]))
            if placement.room_at(level, *((middle, o.line + s * 0.35) if o.flat else (o.line + s * 0.35, middle))) is None:
                out.append((a, near, b, far) if o.flat else (near, a, far, b))
    return out


def hedge(level, rng, ring=None):
    """(x, y, radius, light) of the bushes at the sides and behind, none where one looks or walks
    out, nor beyond the wall of the plot ``ring``."""
    rooms = [r["rect"] for r in level["rooms"]]
    x0, y0 = min(r[0] for r in rooms), min(r[1] for r in rooms)
    x1, y1 = max(r[0] + r[2] for r in rooms), max(r[1] + r[3] for r in rooms)
    out = [(x0 - 4 + i * (x1 - x0 + 8) / 35, y0 - rng.uniform(2.8, 4.6), rng.uniform(0.75, 1.25), i % 3 == 0) for i in range(36)]
    for x in (x0 - 2.1, x1 + 2.1):
        for j in range(math.ceil((y1 - 2.4 - y0 + 3.1) / 0.91)):
            out.append((x + rng.uniform(-0.38, 0.38), y0 - 3.1 + j * 0.91, rng.uniform(0.74, 1.18), j % 2 == 0))
    views = looks_out(level)
    if ring:
        out = [p for p in out if plot.room(ring, p[0], p[1]) > plot.THICK + 0.7 * p[2]]
    return [p for p in out if not any(a - p[2] < p[0] < c + p[2] and b - p[2] < p[1] < d + p[2] for a, b, c, d in views)]


def soil(bed):
    """The bare earth of a bed: a hand's width inside it, so that its edge lies under the plants."""
    x, y, w, d = bed
    rim = min(SOIL, w / 4, d / 4)
    return [round(v, 4) for v in (x + rim, y + rim, w - 2 * rim, d - 2 * rim)]


def level_walk(yard):
    """[x, y, w, d] of the walk up to the steps that lead to a lower or higher street."""
    x, y, w, d = yard["path"]
    return [x, y, w, yard["stairs"][1] - y] if yard.get("stairs") else [x, y, w, d]


def taken(yard):
    """[x, y, w, d] of the ground the garden uses: nothing else is planted there."""
    out = [p["rect"] for p in yard["paving"]] + [yard["path"], yard["steps"], *([yard["stairs"]] if yard.get("stairs") else [])]
    if yard["pool"]:
        x, y, w, d = yard["pool"]
        out.append([x - COPING, y - COPING, w + 2 * COPING, d + 2 * COPING])
    return out


def drift(yard, second):
    """(x, y, z, turn) by which the thing on the water lies away from its place at a second of the
    film: metres and degrees in the plan. It stays clear of the edge of the pool."""
    item = next((i for i in yard["items"] if i["kind"] == "garden_float"), None)
    if not item or not yard["pool"]:
        return None
    x, y, w, d = yard["pool"]
    cx, cy = placement.middle(item)
    turned = [placement.box(placement.corners({**item, "yaw": item["yaw"] + a})) for a in range(-SWAY, SWAY + 1, 2)]
    free = [min(b[0] - x for b in turned), min(x + w - b[2] for b in turned), min(b[1] - y for b in turned), min(y + d - b[3] for b in turned)]
    # Half the way to the nearest edge at most, and none at all where it hardly fits.
    far = max(0.0, min(ROAM, 0.5 * (min(free) - 0.04)))
    turn = SWAY if min(free) >= 0.02 else 0.0

    def wave(period, phase=0.0):
        return math.sin(math.tau * (second / period + phase))

    return far * wave(13), far * wave(17, 0.2), 0.012 * wave(4.1), turn * wave(23, 0.1)


def faults(plan, yard, eyes=()):
    """What is wrong with a planned garden: (kind, text). ``eyes`` are camera places (x, y)."""
    if not yard:
        return []
    out, rooms = [], [r["rect"] for r in plan["floors"][0]["rooms"]]
    shapes = [(i, placement.corners(i)) for i in yard["items"]]
    zones = [zone for zone, _ in placement.zones(plan["floors"][0])]

    def hits(shape, r, room=0.0):
        return placement.depth(shape, placement.rect(r[0] - room, r[1] - room, r[0] + r[2] + room, r[1] + r[3] + room)) > 0.01

    ring = plot.corners(plan)
    if ring:
        ground = [*((p["name"], placement.rect(p["rect"][0], p["rect"][1], p["rect"][0] + p["rect"][2], p["rect"][1] + p["rect"][3])) for p in yard["paving"]),
                  *(("bed", placement.rect(x, y, x + w, y + d)) for x, y, w, d in yard["beds"]), *((i["kind"], s) for i, s in shapes)]
        if yard["pool"]:
            x, y, w, d = yard["pool"]
            ground.append(("havuz", placement.rect(x - COPING, y - COPING, x + w + COPING, y + d + COPING)))
        out += [("plot", f"{name} arsa duvarının üstünde") for name, shape in ground if not plot.holds(ring, shape, plot.THICK)]
    if yard["pool"]:
        x, y, w, d = yard["pool"]
        basin = placement.rect(x, y, x + w, y + d)
        if any(hits(basin, r, 1.0) for r in rooms):
            out.append(("pool", "havuz eve bir metreden yakın"))
        if hits(basin, yard["path"]) or hits(basin, yard["steps"]):
            out.append(("path", "havuz yolun üstünde"))
    for k, (item, shape) in enumerate(shapes):
        name = item["kind"]
        if any(hits(shape, r) for r in rooms):
            out.append(("house", f"{name} evin içinde"))
        if name == "garden_parasol" and _pokes(item, rooms):
            out.append(("house", f"{name} duvarın içinde"))
        if any(placement.depth(shape, z) > 0.01 for z in zones):
            out.append(("door", f"{name} kapının önünde"))
        if hits(shape, yard["path"]) or hits(shape, yard["steps"]) or yard.get("stairs") and hits(shape, yard["stairs"]):
            out.append(("path", f"{name} yolun üstünde"))
        if yard["pool"]:
            x, y, w, d = yard["pool"]
            wet = placement.depth(shape, placement.rect(x, y, x + w, y + d)) > 0.01
            inside = all(x <= u <= x + w and y <= v <= y + d for u, v in shape)
            if wet and name != "garden_float" or name == "garden_float" and not inside:
                out.append(("pool", f"{name} suyun kenarında"))
        elif name == "garden_float":
            out.append(("pool", "havuz yokken deniz yatağı"))
        if "on" in item and placement.depth(shape, shapes[item["on"]][1]) <= 0:
            out.append(("float", f"{name} havada"))
        for other, there in shapes[k + 1:]:
            # Chairs are pushed under the edge of their table.
            tucked = 0.15 if other.get("seat") and name == "garden_table" else 0.01
            if not item.get("high") and not other.get("high") and placement.depth(shape, there) > tucked:
                out.append(("overlap", f"{name} ile {other['kind']} iç içe"))
        if any(placement.distance(*eye, shape) < 0.6 for eye in eyes):
            out.append(("camera", f"{name} kameranın önünde"))
    return out
