"""Lay a whole house with a set whose pieces keep their real size. Pure data, no Blender.

A pack with ``"rooms": "full"`` does not wait for the layout's rectangles: every room is
laid afresh from the pack's own models, each at the size it was made in, as full as a lived
in house. A piece goes where the rules of ``placement.py`` allow it; when the first choice
does not fit, a smaller one of its kind is tried, and when none fits the place stays free.
Nothing is ever drawn by code instead. Stairs, cars and the pieces of a terrace stay as the
plan has them.

Only the plan a film or picture is made from is laid (``film_style.dress``); the owner's
plan is not changed. The same plan always gives the same rooms.
"""

import itertools
import math

from . import placement
from .placement import FRONT, Floor, middle

GAP = 0.012  # between a wall and the back of a piece
KEEP_ROOMS = ("terrace", "stairs", "balcony", "garage")
TURNS = {"N": 0, "S": 180, "W": 270, "E": 90}
# Metres each side of a toilet's middle line: the least when there is any choice, and enough.
ELBOW = (0.3, 0.38)
TIE = 0.12  # places whose scores differ by less are equally good; the one with the wider way wins
ELBOWS = 0.25  # between a seat and a seat, table or bed that belongs to something else
STAND = 0.65  # floor left to stand on between a kitchen unit or stove and a chair or table
SMALL = 0.82  # a piece may shrink to this share of its real size, no further


class Side:
    """One edge of a room: the wall face there, its free stretches and its windows."""

    def __init__(self, floor, room, name):
        x, y, w, d = room["rect"]
        self.name, self.turn, self.flat = name, TURNS[name], name in "NS"
        edge = {"N": y, "S": y + d, "W": x, "E": x + w}[name]
        self.sign = 1 if name in "NW" else -1
        low, high = (x, x + w) if self.flat else (y, y + d)
        self.low, self.high = low, high
        self.across = d if self.flat else w
        faces, solid = [], []
        for wall in floor.walls:
            if not placement.straight(wall):
                continue
            x0, y0, x1, y1 = placement.box(wall)
            a, b, near, far = (x0, x1, y0, y1) if self.flat else (y0, y1, x0, x1)
            if b - a < far - near - 1e-6 and b - a < 0.3:
                continue
            if near - 0.12 <= edge <= far + 0.12 and min(b, high) - max(a, low) > 0.05:
                faces.append(far if self.sign > 0 else near)
                solid.append([max(a, low), min(b, high)])
        self.wall = bool(faces)
        self.face = (max(faces) if self.sign > 0 else min(faces)) if faces else edge
        # Walls that come out of this side end its free stretches.
        cuts = []
        inner = self.face + self.sign * 0.06
        for wall in floor.walls:
            x0, y0, x1, y1 = placement.box(wall)
            a, b, near, far = (x0, x1, y0, y1) if self.flat else (y0, y1, x0, x1)
            if not placement.straight(wall):
                hit = placement.reach(*((0, inner, 1, 0) if self.flat else (inner, 0, 0, 1)), wall)
                if hit and hit[1] > low and hit[0] < high:
                    cuts.append(hit)
                continue
            if near < inner < far and b > low and a < high:
                cuts.append((a, b))
        self.spans = []
        for a, b in sorted(solid):
            parts = [(a, b)]
            for c, e in cuts:
                parts = [q for p, r in parts for q in ((p, min(r, c)), (max(p, e), r)) if q[1] - q[0] > 0.1]
            for p in parts:
                if self.spans and p[0] - self.spans[-1][1] < 0.01:
                    self.spans[-1] = (self.spans[-1][0], p[1])
                else:
                    self.spans.append(p)
        self.windows = [
            (o.low, o.high, o.sill, o.top) for o in floor.windows
            if not o.slant and o.flat == self.flat and abs(o.line - self.face) < o.thick and o.high > low and o.low < high
        ]
        self.doors = [
            (o.low, o.high) for _, o in floor.zones
            if not o.slant and o.flat == self.flat and abs(o.line - self.face) < o.thick and o.high > low and o.low < high
        ]

    def point(self, along, out):
        """Plan point ``out`` metres into the room from the wall face."""
        across = self.face + self.sign * out
        return (along, across) if self.flat else (across, along)

    def windowed(self, a, b):
        return any(min(b, h) - max(a, l) > 0.05 for l, h, *_ in self.windows)


class Arranger:
    def __init__(self, level, records, keep=()):
        self.level, self.records = level, records
        self.floor = Floor({**level, "items": []}, records)
        self.items = [dict(i) for i in keep]
        self.kinds = {}
        for record in records.values():
            for kind in record["types"]:
                self.kinds.setdefault(kind, []).append(record)
        for kind, rows in self.kinds.items():
            rows.sort(key=lambda r: r.get("rank", {}).get(kind, 0))
        self.taken = set()
        for item in self.items:
            if item["kind"] != "stairs":
                self.taken |= self.floor.blocks(item)
        self.broken = {(k, r) for k, r, _ in self.floor.ways(self.taken)}
        self.groups = itertools.count(1)
        self.easy = Floor({**level, "items": []}, records, placement.EASY)
        self.shadows = {}
        self.wanted = {}  # (room, kind of model) -> how many times it was looked for
        self.room = None

    # -- making and placing one piece ---------------------------------------

    def choices(self, kind, small=SMALL):
        """(record, scale) of a kind: every model at its own size first, then smaller."""
        rows = self.kinds.get(kind, [])
        if self.room is not None:
            self.wanted[self.room.get("name") or self.room["kind"], kind] = tuple(self.room["rect"])
        for record in rows:
            for scale in (1.0, 0.92, 0.86, SMALL):
                if scale >= max(small, record.get("least", SMALL)) - 1e-6:
                    yield record, scale

    @staticmethod
    def size(record, scale=1.0, stretch=None):
        w, d, h = record["size_m"]
        sx, sy, sz = stretch or (1, 1, 1)
        return w * scale * sx, d * scale * sy, h * scale * sz

    def make(self, record, kind, x, y, turn, scale=1.0, **more):
        w, d, h = self.size(record, scale, more.get("stretch"))
        if turn % 180:
            w, d = d, w
        item = dict(kind=kind, model=record["id"], rotation=turn % 360, tall=round(h, 3),
                    rect=[round(x - w / 2, 4), round(y - d / 2, 4), round(w, 4), round(d, 4)])
        if scale != 1:
            item["scale"] = scale
        tall = scale * (more.get("stretch") or (1, 1, 1))[2]
        if tall != 1:
            for key in ("body", "top"):
                if record.get(key):
                    item[key] = round(record[key] * tall, 3)
        item.update(more)
        return item

    def _seats(self, a, b):
        """Whether one of two pieces in this room is a seat and the other one is used beside it."""
        soft = {a["kind"], b["kind"]}
        return bool(soft & {"chair", "sofa"}) and soft <= {"chair", "sofa", "table", "desk", "bed"} and self._together(a, b)

    def _together(self, a, b):
        """Whether both pieces stand in this room."""
        if self.room is None:
            return False
        x, y, w, d = self.room["rect"]
        return all(x <= u <= x + w and y <= v <= y + d for u, v in (middle(a), middle(b)))

    def _serves(self, a, b):
        """Whether one of two pieces in this room is a kitchen unit or a stove and the other a chair or a table."""
        return self._together(a, b) and any((p.get("unit") or "stove" in self.floor.record(p).get("types", ())) and q["kind"] in ("chair", "table")
                                            for p, q in ((a, b), (b, a)))

    def fits(self, item, gap=0.02, ways=True, inside=True):
        """Whether the rules allow a piece here, with ``gap`` to its neighbours."""
        if inside and self.room is not None and item["kind"] != "rug":
            x, y, w, d = self.room["rect"]
            a, b, c, e = placement.box(placement.corners(item))
            if a < x - 0.05 or b < y - 0.05 or c > x + w + 0.05 or e > y + d + 0.05:
                return False
        if next(iter(self.floor.alone(item)), None):
            return False
        for other in self.items:
            near = 0 if item.get("group") is not None and item.get("group") == other.get("group") else gap
            if item.get("z") or other.get("z"):
                near = 0
            elif near and self._seats(item, other):
                near = max(near, ELBOWS)
            elif near and self._serves(item, other):
                near = max(near, STAND)
            if self.floor.clash(item, other, near):
                return False
        if not self.floor.carried(item, self.items):
            return False
        return not ways or self.open(self.floor.blocks(item), item)

    def open(self, cells, *new):
        """Whether every door and every used piece is still reached with ``cells`` blocked."""
        if not cells and not new:
            return True
        found = {(k, r) for k, r, _ in self.floor.ways(self.taken | cells)}
        if found - self.broken:
            return False
        return all(self.floor.reached(i) for i in (*self.items, *new)
                   if self.floor.record(i).get("use") and i.get("z", 0) < 0.05)

    def put(self, item):
        self.items.append(item)
        self.taken |= self.floor.blocks(item)
        return item

    def try_put(self, item, **rules):
        return self.put(item) if self.fits(item, **rules) else None

    def try_all(self, items, gap=0.02):
        """Put several pieces that only make sense together, or none of them."""
        before, taken = len(self.items), set(self.taken)
        for item in items:
            if not self.fits(item, gap, ways=False):
                break
            self.put(item)
        else:
            if self.open(set(), *()) and self.open(self.taken - taken):
                return items
        del self.items[before:]
        self.taken = taken
        return None

    # -- places --------------------------------------------------------------

    def sides(self, room):
        return [Side(self.floor, room, n) for n in "NESW"]

    def spots(self, side, width, step=0.12):
        """Middles along a wall where a piece of ``width`` fits between doors and corners."""
        for a, b in side.spans:
            room = b - a - width
            if room < -1e-6:
                continue
            count = max(1, math.ceil(room / step))
            for i in range(count + 1):
                yield a + width / 2 + room * i / count

    def against(self, room, type_, kind, score=None, sides=None, small=SMALL, gap=0.02, out=0.0, **more):
        """The best place along the walls for the first piece of a kind that has one."""
        for record, scale in self.choices(type_, small):
            w, d, _ = self.size(record, scale, more.get("stretch"))
            found = []
            for side in sides or self.sides(room):
                if not side.wall:
                    continue
                for c in self.spots(side, w):
                    x, y = side.point(c, GAP + out + d / 2)
                    item = self.make(record, kind, x, y, side.turn, scale, **more)
                    found.append((score(side, c, item, w) if score else 0, side, c, item))
            found.sort(key=lambda f: -f[0])
            first = None
            for value, side, c, item in found[:60]:
                if value <= -50 or first and value < first[0] - TIE:
                    break
                if self.fits(item, gap):
                    if self.roomy(item):
                        return self.put(item)
                    first = first or (value, item)
            if first:
                return self.put(first[1])
        return None

    def roomy(self, item):
        """Whether the ways between the doors stay as easy as they were with this piece."""
        def shadow(piece):
            key = piece["kind"], piece.get("model"), piece.get("z"), piece.get("yaw"), *piece["rect"]
            if key not in self.shadows:
                self.shadows[key] = self.easy.blocks(piece)
            return self.shadows[key]
        taken = set().union(*(shadow(i) for i in self.items if i["kind"] != "stairs"))
        before = {(k, r) for k, r, _ in self.easy.ways(taken)}
        return {(k, r) for k, r, _ in self.easy.ways(taken | shadow(item))} <= before

    def corner(self, room, type_, kind, score=None, gap=0.05, small=SMALL, off=0.04, **more):
        """A piece that stands free, in the corner of the room that suits it best."""
        for record, scale in self.choices(type_, small):
            w, d, _ = self.size(record, scale)
            sides = {s.name: s for s in self.sides(room)}
            found = []
            for v in "NS":
                for h in "WE":
                    if not (sides[v].wall and sides[h].wall):
                        continue
                    for i in range(6):
                        for a, b in ((0.15 * i, 0), (0, 0.15 * i)):
                            x = sides[h].face + sides[h].sign * (w / 2 + off + a)
                            y = sides[v].face + sides[v].sign * (d / 2 + off + b)
                            item = self.make(record, kind, x, y, sides[v].turn, scale, **more)
                            found.append(((score(x, y) if score else 0) - 0.3 * i, item))
            found.sort(key=lambda f: -f[0])
            for value, item in found:
                if value > -50 and self.fits(item, gap):
                    return self.put(item)
        return None

    @staticmethod
    def at(item, right, front):
        """Plan point beside a piece, in its own directions, from its middle."""
        fx, fy = FRONT[item["rotation"]]
        x, y = middle(item)
        return x + fy * right + fx * front, y - fx * right + fy * front

    @staticmethod
    def own(item):
        """(width, depth) of a piece as seen from its front."""
        w, d = item["rect"][2:]
        return (d, w) if item["rotation"] % 180 else (w, d)

    def on(self, host, type_, right=0.0, front=0.0, turn=0, yaw=None, kind="accent", small=SMALL):
        """Lay a small thing on a piece."""
        if host is None:
            return None
        top = host.get("top") or self.floor.record(host).get("top")
        if top is None:
            return None
        for record, scale in self.choices(type_, small):
            x, y = self.at(host, right, front)
            more = {} if yaw is None else {"yaw": (host["rotation"] + yaw) % 360}
            item = self.make(record, kind, x, y, (host["rotation"] + turn) % 360, scale,
                             z=round(host.get("z", 0) + top, 3), group=host.get("group"),
                             on=next(i for i, other in enumerate(self.items) if other is host), **more)
            # What stands over the edge of its host may narrow a way.
            if self.fits(item, ways=not self.floor.blocks(item) <= self.taken):
                return self.put(item)
        return None

    def beside(self, host, type_, kind, right, front=0.0, turn=0, small=SMALL, gap=0.0, **more):
        """A piece at a host's right (or left) side, backs in one line."""
        w, d = self.own(host)
        for record, scale in self.choices(type_, small):
            pw, pd, _ = self.size(record, scale)
            out = -d / 2 + pd / 2 + front
            x, y = self.at(host, math.copysign(w / 2 + abs(right) + pw / 2, right), out)
            item = self.make(record, kind, x, y, (host["rotation"] + turn) % 360, scale, group=host.get("group"), **more)
            if self.fits(item, gap):
                return self.put(item)
        return None

    def rug(self, name, x, y, w, d, turn=0, least=0.6):
        """A rug, made smaller until it lies free of walls and doors stay clear of its edge."""
        for k in (1.0, 0.92, 0.84, 0.76, 0.68, least):
            a, b = (d * k, w * k) if turn % 180 else (w * k, d * k)
            item = dict(kind="rug", rotation=turn, rect=[round(x - a / 2, 4), round(y - b / 2, 4), round(a, 4), round(b, 4)],
                        image=name, placed=True)
            x0, y0, w0, d0 = self.room["rect"]
            inside = a / 2 <= min(x - x0, x0 + w0 - x) + 0.4 and b / 2 <= min(y - y0, y0 + d0 - y) + 0.4
            if inside and self.fits(item, ways=False):
                return self.put(item)
        return None

    # -- rooms ---------------------------------------------------------------

    def living(self, room, dining=False):
        x, y, w, d = room["rect"]
        best = None
        for table_scale, (sofa, scale) in itertools.product((1,), self.choices("sofa")):
            for side in self.sides(room):
                best = max(best, self._seat(room, side, sofa, scale), key=lambda b: b[0] if b else -99) if best else self._seat(
                    room, side, sofa, scale)
            if best:
                break
        group = next(self.groups)
        if not best:
            return self._small_seat(room, group)
        _, pieces = best
        for piece in pieces.values():
            piece["group"] = group
            self.put(piece)
        seat, table, screen = pieces["sofa"], pieces.get("table"), pieces.get("tv")
        sw, sd = self.own(seat)
        if "console" not in pieces and self.floor.behind(seat) > 0.95:
            self.beside_back(seat, "console", "cabinet", group)
        ahead = 0.0
        if table is not None:
            ahead = math.dist(middle(seat), middle(table))
            self.on(table, "tray", 0.0, 0.0, yaw=35)
        # A rug under the front legs, the table and the chairs.
        reach = 2.05
        cx, cy = self.at(seat, 0, sd / 2 - 0.25 + reach / 2)
        self.rug("h-salon", cx, cy, 3.03, reach, seat["rotation"])
        # The armchair closes the group on one side, a pouf the other.
        placed = []
        for sign in (1, -1):
            for type_ in ("pouf", "armchair") if placed else ("armchair", "pouf"):
                if type_ in placed:
                    continue
                item = self._closing(seat, table, type_, sign, ahead, group)
                if item:
                    placed.append(type_)
                    break
        for sign in (1, -1):
            if self.beside(seat, "side_table", "coffee", sign * 0.05, 0.12):
                if not self.beside(seat, "floor_lamp", "plant", sign * 0.5, 0.0):
                    self.beside(seat, "floor_lamp", "plant", -sign * 0.06, 0.0)
                break
        else:
            for sign in (1, -1):
                if self.beside(seat, "floor_lamp", "plant", sign * 0.06):
                    break
        # In the middle of the seat's depth, clear of the arm and the back.
        soft = self.floor.record(seat).get("seat")
        self.on(seat, "cat", -0.26 * sw, soft[1] * seat.get("scale", 1) / 2 if soft else 0.06, yaw=-20)
        front = middle(screen) if screen else (x + w / 2, y + d / 2)
        self.corner(room, "tree", "plant", lambda a, b: -math.dist((a, b), front))
        if dining:
            self.dining(room, inside=True)
        self.against(room, "piano", "cabinet", self._quiet(room), small=1.0)
        self.against(room, "bookcase", "cabinet", self._quiet(room))
        self.corner(room, "guitar", "plant", lambda a, b: -math.dist((a, b), (x + w / 2, y + d / 2)) * 0.2)
        self._laid(self.against(room, "sideboard", "cabinet", self._quiet(room)))
        if w * d > 26:
            self.nook(room)
        return True

    def _quiet(self, room):
        """Score of a wall piece: middle of a free stretch, away from what already stands."""
        def score(side, c, item, w):
            span = next(((a, b) for a, b in side.spans if a <= c <= b), (c, c))
            value = -abs(c - (span[0] + span[1]) / 2) * 0.4
            return value - (0.8 if side.windowed(c - w / 2, c + w / 2) else 0)
        return score

    def _seat(self, room, side, sofa, scale):
        """(score, pieces) of the best sofa group looking at this wall, or None."""
        if not side.wall:
            return None
        best = None
        opposite = next(s for s in self.sides(room) if s.turn == (side.turn + 180) % 360)
        units = self.kinds.get("tv_unit", [])[:1]
        tables = [(r, s) for r, s in self.choices("coffee_table") if s in (1.0, SMALL)]
        sw, sd, _ = self.size(sofa, scale)
        console = self.kinds.get("console", [None])[0]
        for unit in units:
            for unit_scale in (1.0, SMALL):
                uw, ud, _ = self.size(unit, unit_scale)
                if best and unit_scale < 1:
                    break
                for c in self.spots(side, uw, 0.15):
                    if side.windowed(c - 0.75, c + 0.75):
                        continue
                    ux, uy = side.point(c, GAP + ud / 2)
                    tv = self.make(unit, "tv", ux, uy, side.turn, unit_scale)
                    if not self.fits(tv, ways=False):
                        continue
                    deep = abs(opposite.face - side.face)
                    backs = [deep - GAP]
                    backs += [ud + v + sd for v in (2.7, 2.4, 3.0, 2.1, 1.8) if ud + v + sd < deep - 0.5]
                    for back in backs:
                        view = back - sd - ud
                        if not 1.35 <= view <= 4.6:
                            continue
                        sx, sy = side.point(c, back - sd / 2)
                        seat = self.make(sofa, "sofa", sx, sy, (side.turn + 180) % 360, scale)
                        if not self.fits(seat, ways=False, inside=False):
                            continue
                        behind = deep - back
                        if 0.05 < behind < 0.6 and opposite.wall:
                            continue
                        value = -abs(view - 2.7) - 0.25 * abs(c - (side.low + side.high) / 2)
                        value += 0.6 if behind < 0.05 and opposite.wall else 0
                        value += 0.9 if behind > 1.2 and not opposite.wall else 0
                        pieces = {"tv": tv, "sofa": seat}
                        for record, k in tables:
                            tw, td, _ = self.size(record, k)
                            room_ = view - td
                            if room_ < 0.75:
                                continue
                            tx, ty = side.point(c, back - sd - 0.40 - td / 2)
                            table = self.make(record, "coffee", tx, ty, seat["rotation"], k)
                            if self.fits(table, ways=False, inside=False):
                                pieces["table"] = table
                                value += 0.8
                                break
                        if console and behind > 0.95:
                            kw, kd, _ = self.size(console)
                            kx, ky = side.point(c, back + 0.03 + kd / 2)
                            rest = self.make(console, "cabinet", kx, ky, side.turn + 180, 1.0)
                            rest["rotation"] = side.turn % 360 if False else (side.turn) % 360
                            if behind > kd + 0.62 and self.fits(rest, ways=False, inside=False):
                                pieces["console"] = rest
                                value += 0.3
                        if best and value <= best[0]:
                            continue
                        cells = set().union(*(self.floor.blocks(p) for p in pieces.values()))
                        if self.open(cells, *pieces.values()):
                            best = (value, pieces)
        return best

    def beside_back(self, seat, type_, kind, group):
        """A narrow piece right behind a sofa that stands free."""
        for record, scale in self.choices(type_):
            _, pd, _ = self.size(record, scale)
            x, y = self.at(seat, 0, -self.own(seat)[1] / 2 - 0.03 - pd / 2)
            item = self.make(record, kind, x, y, seat["rotation"] + 180, scale, group=group)
            if self.fits(item, 0.0, inside=False):
                return self.put(item)
        return None

    def _closing(self, seat, table, type_, sign, ahead, group):
        """An armchair or a pouf at one end of the coffee table, turned to the group."""
        sw, sd = self.own(seat)
        half = self.own(table)[0] / 2 if table else 0.35
        for record, scale in self.choices(type_):
            w, d, _ = self.size(record, scale)
            size = max(w, d)
            for side in (half + 0.38, half + 0.55, half + 0.75, half + 0.3):
                for more in (0.15, 0.4, -0.05, 0.65):
                    x, y = self.at(seat, sign * (side + size / 2), (ahead or sd / 2 + 0.9) + more)
                    turn = (seat["rotation"] + (90 if sign > 0 else 270)) % 360
                    lean = -16 if sign > 0 else 16
                    aim = self.at(seat, 0, ahead or sd / 2 + 0.9)
                    extra = dict(yaw=(turn - lean) % 360, faces=[round(v, 3) for v in aim]) if type_ == "armchair" else {}
                    item = self.make(record, "chair" if type_ == "armchair" else "coffee", x, y, turn, scale, group=group, **extra)
                    if self.fits(item, 0.05) and all(
                        not self.floor.clash(item, other, 0.12) for other in self.items if other.get("group") == group and other["kind"] != "rug"
                    ):
                        return self.put(item)
        return None

    def _small_seat(self, room, group):
        """A living room too small for the sofa group: two armchairs at a small table."""
        x, y, w, d = room["rect"]
        first = self.against(room, "armchair", "chair", lambda s, c, i, q: -abs(c - (s.low + s.high) / 2), out=0.06, group=group)
        if first:
            self.beside(first, "side_table", "coffee", 0.08, group_=None) or self.beside(first, "side_table", "coffee", -0.08)
            for sign in (1, -1):
                if self.beside(first, "armchair", "chair", sign * 0.62):
                    break
            fx, fy = self.at(first, 0.3, 0.9)
            self.rug("h-misafir", fx, fy, 2.0, 1.4, first["rotation"])
        self.corner(room, "tree", "plant")
        self.against(room, "tv_unit", "tv", self._quiet(room))
        return bool(first)

    def nook(self, room):
        """A reading corner: an armchair, a small table and a lamp."""
        group = next(self.groups)
        x, y, w, d = room["rect"]
        for record, scale in self.choices("armchair"):
            for side in self.sides(room):
                for end in side.spans if side.wall else ():
                    for c, lean in ((end[0] + 0.62, -25), (end[1] - 0.62, 25)):
                        px, py = side.point(c, 0.62)
                        item = self.make(record, "chair", px, py, side.turn, scale, yaw=(side.turn + lean) % 360, group=group)
                        if self.fits(item, 0.1):
                            self.put(item)
                            for sign in (1, -1):
                                if self.beside(item, "side_table", "coffee", sign * 0.1, 0.1):
                                    break
                            for sign in (1, -1):
                                if self.beside(item, "floor_lamp", "plant", sign * 0.1):
                                    break
                            return item
        return None

    def dining(self, room, inside=False):
        """A table with its chairs, the lamp over it, a sideboard with a vase."""
        x, y, w, d = room["rect"]
        group, best = next(self.groups), None
        for record, scale in self.choices("dining_table"):
            tw, td, th = self.size(record, scale)
            for turn in ((0, 90) if w >= d else (90, 0)):
                a, b = (td, tw) if turn else (tw, td)
                for i, j in itertools.product(range(-8, 9), repeat=2):
                    cx, cy = x + w / 2 + i * 0.18, y + d / 2 + j * 0.18
                    if not (x + a / 2 + 0.3 < cx < x + w - a / 2 - 0.3 and y + b / 2 + 0.3 < cy < y + d - b / 2 - 0.3):
                        continue
                    value = -math.hypot(i, j) * 0.18 + (0.3 if (turn == 0) == (w >= d) else 0)
                    if best and value <= best[0]:
                        continue
                    table = self.make(record, "table", cx, cy, turn, scale, group=group)
                    if not self.fits(table, 0.55 if inside else 0.3, ways=False):
                        continue
                    chairs = self._chairs(table, group)
                    if chairs is None:
                        continue
                    best = value, table, chairs
            if best:
                break
        if not best:
            return None
        _, table, chairs = best
        self.put(table)
        for chair in chairs:
            self.put(chair)
        cx, cy = middle(table)
        for record, scale in self.choices("pendant", small=0.8):
            # It hangs over the table, not in the way through a door beside it.
            lamp = self.make(record, "accent", cx, cy, 0, scale, z=round(min(1.66, self.level["height"] - 0.6), 3), mount="ceiling", group=group)
            if self.try_put(lamp, ways=False):
                break
        self.on(table, "bowl", 0.03, 0.02)
        if not inside:
            board = self.against(room, "sideboard", "cabinet", lambda s, c, i, q: -0.5 * math.dist(middle(i), (cx, cy)) - self._dark(s, c, q))
            self._laid(board)
            self.corner(room, "tree", "plant", small=SMALL)
        return table

    @staticmethod
    def _dark(side, c, width, end=0.55):
        """Price of a sideboard's place: each end below a window has nothing tall on it."""
        low, high = c - width / 2, c + width / 2
        return 1.5 * (side.windowed(low, low + end) + side.windowed(high - end, high))

    def _laid(self, board):
        """A vase at one end of a sideboard and the coffee machine at the other, where no window is."""
        if board is None:
            return
        wide, _ = self.own(board)
        vase = next((k for k in (0.32, -0.32) if self.on(board, "vase", k * wide)), 0)
        for k in (-0.32, 0.32):
            if k != vase and self.on(board, "coffee_machine", k * wide):
                return
        if not vase:
            self.on(board, "tray", 0.0)

    def _chairs(self, table, group):
        """Chairs round a table; None when fewer than half of them have a place."""
        tw, td = self.own(table)
        record = self.kinds["dining_chair"][0]
        cw, cd, _ = self.size(record)
        along = max(1, min(3, int((tw - 0.1) / 0.62)))
        step = min(0.72, (tw - 0.2) / along)
        spots = [((i - (along - 1) / 2) * step, sign) for sign in (1, -1) for i in range(along)]
        if tw < 1.3:
            spots = [(0.0, 1), (0.0, -1)] if along == 1 else spots
        lean, out = (3, -2, 4, -3, 4, -2), []
        before, taken = len(self.items), set(self.taken)
        self.put(table)
        fine = 0
        for k, (u, sign) in enumerate(spots):
            px, py = self.at(table, u, sign * (td / 2 + cd / 2 - 0.13))
            turn = (table["rotation"] + (180 if sign > 0 else 0)) % 360
            chair = self.make(record, "chair", px, py, turn, yaw=(turn + lean[k]) % 360, group=group,
                              faces=[round(v, 3) for v in self.at(table, u, 0)])
            if self.fits(chair, 0.02):
                out.append(self.put(chair))
                fine += 1
        good = self.open(set(), *())
        del self.items[before:]
        self.taken = taken
        return out if good and fine >= max(2, len(spots) * 2 / 3) else None

    def kitchen(self, room, dining=False):
        """Units side by side along one wall, or round a corner, as long as the wall allows."""
        group, best = next(self.groups), None
        sides = [s for s in self.sides(room) if s.wall and s.spans]
        pick = {k: self.kinds[k][0] for k in ("drawer_unit", "range", "sink_unit", "fridge") if self.kinds.get(k)}
        if len(pick) < 4:
            return None
        orders = [
            ("drawer_unit", "range", "sink_unit", "fridge"), ("drawer_unit", "range", "drawer_unit", "sink_unit", "fridge"),
            ("drawer_unit", "range", "drawer_unit", "sink_unit", "drawer_unit", "fridge"),
            ("range", "sink_unit", "fridge"), ("range", "drawer_unit", "sink_unit", "fridge"),
            ("sink_unit", "drawer_unit", "range", "fridge"), ("range", "sink_unit"), ("drawer_unit", "range", "sink_unit"),
            ("sink_unit", "fridge"), ("range", "fridge"), ("range",), ("fridge",), ("sink_unit",), ("drawer_unit", "fridge"),
            ("drawer_unit", "range"), ("range", "drawer_unit", "fridge"),
        ]
        runs = []
        for side in sides:
            for span in side.spans:
                for order in orders:
                    for way in (order, order[::-1]):
                        for end in (0, 1):
                            run = self._run(side, span, way, pick, end, group)
                            if run:
                                runs.append((self._run_value(side, way, run), set(way), run, side))
        need = {"range", "sink_unit", "fridge"}
        runs.sort(key=lambda r: -r[0])
        for value, have, run, side in runs[:40]:
            if need <= have and (best is None or value > best[0]) and self._run_fits(run):
                best = value, run
                break
        if best is None or best[0] < 4:
            for (v1, h1, r1, s1), (v2, h2, r2, s2) in itertools.product(runs[:60], runs):
                if s1.name == s2.name or not need <= h1 | h2 or h1 & h2 & need:
                    continue
                value = v1 + v2 - 1.2
                if (best is None or value > best[0]) and self._run_fits(r1 + r2):
                    best = value, r1 + r2
        if best is None:  # a kitchenette: whatever the longest wall takes
            for value, have, run, side in runs:
                if self._run_fits(run):
                    best = value, run
                    break
        if best is None:
            return None
        for piece in best[1]:
            self.put(piece)
        for piece in list(best[1]):
            over = {"range": "hood", "sink_unit": "wall_shelf"}.get(piece["unit"])
            if over:
                self._above(piece, over, group)
            elif piece["unit"] == "drawer_unit":
                self._above(piece, "wall_shelf", group)
        if dining:
            self.dining(room)
        else:
            if room["rect"][2] * room["rect"][3] > 11:
                self.breakfast(room)
            self.against(room, "stove", "cabinet", self._quiet(room), out=0.2, gap=0.3, small=1.0)
        self.corner(room, "tree", "plant", small=SMALL)
        return True

    def breakfast(self, room):
        """A small table for two or four in a kitchen with floor to spare."""
        rows = self.kinds.get("dining_table", [])
        small = [r for r in rows if r["size_m"][0] < 1.5]
        if not small:
            return None
        kept, self.kinds["dining_table"] = rows, small
        try:
            return self.dining(room, inside=True)
        finally:
            self.kinds["dining_table"] = kept

    def _run(self, side, span, order, pick, end, group):
        """Units of a run from one end of a free stretch, stretched a little to fill it."""
        a, b = span[0] + 0.012, span[1] - 0.012
        sizes = [pick[k]["size_m"] for k in order]
        # One worktop: the tops of the units stand level and meet, whatever each model measures.
        tops = [pick[k].get("counter") for k in order]
        level = max((t[0] for t in tops if t), default=0)
        flip = side.turn in (180, 270)
        rims = [(t[1:][::-1] if flip else t[1:]) if t else (0, 0) for t in tops]
        joints = [0.004 - (a[1] + b[0] if s and t else 0) for a, b, s, t in zip(rims, rims[1:], tops, tops[1:])] + [0]
        length = sum(s[0] for s in sizes) + sum(joints)
        room = b - a
        least = sum(s[0] * (1 if k in ("range", "fridge") else 0.86) for k, s in zip(order, sizes)) + sum(joints)
        if least > room:
            return None
        soft = sum(s[0] for k, s in zip(order, sizes) if k not in ("range", "fridge"))
        k = 1.0
        if soft:
            wish = 1 + (room - length) / soft
            k = wish if 0.86 <= wish <= 1.16 else (1.0 if wish > 1 else wish)
        used = length + soft * (k - 1)
        at = a if not end else b - used
        # Seen from the front the left end is the low end only on two of the sides.
        out = []
        for unit, size, counter, joint in zip(order, sizes, tops, joints):
            record = pick[unit]
            wide = size[0] * (1 if unit in ("range", "fridge") else k)
            x, y = side.point(at + wide / 2, GAP + size[1] / 2)
            rise = round(level / counter[0], 4) if counter else 1
            stretch = None if abs(wide / size[0] - 1) < 1e-3 and rise == 1 else [round(wide / size[0], 4), 1, rise]
            kind = {"fridge": "cabinet", "sink_unit": "sink"}.get(unit, "counter")
            more = {"stretch": stretch} if stretch else {}
            out.append(self.make(record, kind, x, y, side.turn, 1.0, group=group, unit=unit, **more))
            at += wide + joint
        return out

    @staticmethod
    def _run_value(side, order, run):
        value = len(run) * 1.0 + 0.5 * len(set(order))
        value -= 0.6 * ("range" in order and "fridge" in order and abs(order.index("range") - order.index("fridge")) == 1)
        value += 0.3 * (order[0] == "fridge" or order[-1] == "fridge")
        for piece in run:
            a, w = (piece["rect"][0], piece["rect"][2]) if side.flat else (piece["rect"][1], piece["rect"][3])
            if side.windowed(a, a + w):
                value += {"sink_unit": 0.4, "range": -1.2}.get(piece["unit"], -0.1)
        return value

    def _run_fits(self, run):
        for i, piece in enumerate(run):
            if not self.fits(piece, ways=False):
                return False
            if any(self.floor.clash(piece, other) for other in run[:i]):
                return False
        cells = set().union(*(self.floor.blocks(p) for p in run))
        return self.open(cells, *run)

    def _above(self, piece, type_, group):
        """A hood or a shelf on the wall over a unit, when the wall is free there."""
        for record in self.kinds.get(type_, []):
            for scale in (1.0, 0.9, SMALL, 0.7):
                w, d, h = self.size(record, scale)
                wide, deep = self.own(piece)
                if w > wide + 0.1:
                    continue
                z = 1.62 if type_ == "hood" else 1.5
                if z + h > self.level["height"] - 0.03:
                    continue
                x, y = self.at(piece, 0, -deep / 2 + d / 2)
                item = self.make(record, "accent", x, y, piece["rotation"], scale, z=z, mount="wall", group=group)
                if self.fits(item, ways=False):
                    return self.put(item)
        return None

    # -- bedrooms ------------------------------------------------------------

    def bed(self, room, type_="double_bed", kind="bed", tables=2):
        """The bed with its head to a quiet wall and as many nightstands as fit."""
        table = self.kinds.get("nightstand", [None])[0]
        nw = self.size(table)[0] if table else 0
        group = next(self.groups)
        for count in range(tables, -1, -1):
            for record, scale in self.choices(type_):
                w, d, _ = self.size(record, scale)
                found = []
                for side in self.sides(room):
                    if not side.wall:
                        continue
                    for c in self.spots(side, w, 0.1):
                        x, y = side.point(c, GAP + d / 2)
                        middle_ = (side.low + side.high) / 2
                        value = -abs(c - middle_) * (0.5 if count == 2 else 0.1)
                        value -= 1.0 * bool(side.doors) + 0.4 * (side.across < d + 0.7)
                        value += 0.35 * any(s.windows for s in self.sides(room) if s.turn == (side.turn + 180) % 360)
                        found.append((value, side, c, self.make(record, kind, x, y, side.turn, scale, group=group)))
                found.sort(key=lambda f: -f[0])
                for value, side, c, item in found:
                    if not self.fits(item, ways=False):
                        continue
                    pieces, hosts = [item], []
                    for sign in (1, -1):
                        if len(hosts) == count or not table:
                            break
                        tw, td, _ = self.size(table)
                        px, py = self.at(item, sign * (w / 2 + 0.05 + tw / 2), -d / 2 + td / 2)
                        stand = self.make(table, "cabinet", px, py, side.turn, group=group)
                        if self.fits(stand, ways=False):
                            pieces.append(stand)
                            hosts.append(stand)
                    if len(hosts) < count:
                        continue
                    cells = set().union(*(self.floor.blocks(p) for p in pieces))
                    if self.open(cells, *pieces):
                        for piece in pieces:
                            self.put(piece)
                        for stand in hosts:
                            self.on(stand, "table_lamp", 0, -0.02)
                        return item
        return None

    def master(self, room):
        item = self.bed(room)
        if item is None:
            return self.guest(room)
        w, d = self.own(item)
        cx, cy = self.at(item, 0, 0.18)
        self.rug("h-ebeveyn", cx, cy, 3.15, 2.1, item["rotation"], least=0.72)
        self.against(room, "wardrobe", "cabinet", self._away(item))
        for record, scale in self.choices("bench"):
            pw, pd, _ = self.size(record, scale)
            x, y = self.at(item, 0, d / 2 + 0.06 + pd / 2)
            if self.try_put(self.make(record, "coffee", x, y, item["rotation"], scale, group=item["group"]), gap=0.05):
                break
        self.against(room, "chest", "counter", self._away(item))
        self._reading(room)
        self.corner(room, "tree", "plant", small=SMALL)
        return item

    def _reading(self, room):
        chair = self.nook(room)
        return chair

    def _away(self, other):
        """Score of a wardrobe or a chest: a dark wall, not beside the bed's head."""
        ox, oy = middle(other)

        def score(side, c, item, w):
            ends = min((abs(c - w / 2 - a) for a, _ in side.spans), default=0), min((abs(b - c - w / 2) for _, b in side.spans), default=0)
            return -min(ends) * 0.3 + 0.15 * math.dist(middle(item), (ox, oy)) - 0.5 * side.windowed(c - w / 2, c + w / 2)
        return score

    def children(self, room):
        """Two little houses to sleep in when they fit, toys, a tent and a soft rug."""
        x, y, w, d = room["rect"]
        beds = []
        for want in range(2):
            def score(side, c, item, q):
                value = 0.0
                if beds:
                    same = side.turn == beds[0]["rotation"]
                    value += 1.5 * same + 0.25 * math.dist(middle(item), middle(beds[0]))
                ends = min(abs(c - q / 2 - side.low), abs(side.high - c - q / 2))
                return value - ends * 0.5 - 0.8 * bool(side.doors)
            bed = self.against(room, "child_bed", "single", score, gap=0.55 if beds else 0.02)
            if bed is None:
                break
            beds.append(bed)
        if not beds:
            return self.guest(room)
        centre = x + w / 2, y + d / 2
        self.against(room, "toy_shelf", "cabinet", self._away(beds[0]))
        self.corner(room, "tent", "plant", lambda a, b: 0.4 * math.dist((a, b), middle(beds[0])), small=0.86)
        fx, fy = self.at(beds[0], 0, self.own(beds[0])[1] / 2 + 0.75)
        rug = (centre[0], fy) if beds[0]["rotation"] % 180 == 0 else (fx, centre[1])
        self.rug("h-cocuk", rug[0], rug[1], 2.05, 1.37, 0 if w < d else 90)
        self.loose(room, "rocking_horse", "plant", centre, yaw=-28)
        self.loose(room, "teddy", "accent", middle(beds[0]), yaw=0)
        if len(beds) < 2:
            self.work(room)
        self.against(room, "wardrobe", "cabinet", self._away(beds[0]))
        return beds[0]

    def loose(self, room, type_, kind, near, yaw=0, gap=0.08):
        """A toy or a pouf on the free floor closest to a point."""
        x, y, w, d = room["rect"]
        for record, scale in self.choices(type_, 0.9):
            spots = [(x + 0.35 + 0.15 * i, y + 0.35 + 0.15 * j)
                     for i in range(int((w - 0.7) / 0.15) + 1) for j in range(int((d - 0.7) / 0.15) + 1)]
            for px, py in sorted(spots, key=lambda p: math.dist(p, near)):
                item = self.make(record, kind, px, py, 0, scale, yaw=yaw % 360)
                if self.fits(item, gap):
                    return self.put(item)
        return None

    def work(self, room):
        """A desk with its chair."""
        group = next(self.groups)
        chair = self.kinds.get("desk_chair", [None])[0]
        for record, scale in self.choices("desk"):
            w, d, _ = self.size(record, scale)
            found = []
            for side in self.sides(room):
                for c in self.spots(side, w) if side.wall else ():
                    x, y = side.point(c, GAP + 0.03 + d / 2)
                    ends = min(abs(c - w / 2 - side.low), abs(side.high - c - w / 2))
                    found.append((-0.3 * ends + 0.2 * side.windowed(c - w / 2, c + w / 2), self.make(record, "desk", x, y, side.turn, scale, group=group)))
            for _, desk in sorted(found, key=lambda f: -f[0]):
                if not self.fits(desk, ways=False):
                    continue
                cw, cd, _ = self.size(chair)
                x, y = self.at(desk, 0.05, d / 2 + cd / 2 - 0.1)
                turn = (desk["rotation"] + 180) % 360
                seat = self.make(chair, "chair", x, y, turn, yaw=(turn + 22) % 360, group=group, faces=[round(v, 3) for v in middle(desk)])
                if self.try_all([desk, seat]):
                    return desk
        return None

    def guest(self, room):
        """A single bed, a desk and books: a guest room somebody also works in."""
        bed = self.bed(room, "single_bed", "single", 1)
        x, y, w, d = room["rect"]
        desk = self.work(room)
        if bed:
            self.against(room, "wardrobe", "cabinet", self._away(bed))
        self.against(room, "bookcase", "cabinet", self._quiet(room))
        host = bed or desk
        if host:
            px, py = self.at(host, 0, 0.35)
            other = middle(desk) if desk and bed else (px, py)
            self.rug("h-misafir", (px + other[0]) / 2, (py + other[1]) / 2, 2.18, 1.45, 90 if d > w else 0)
        self.corner(room, "tree", "plant", small=SMALL)
        return host

    def study(self, room):
        x, y, w, d = room["rect"]
        desk = self.work(room)
        self.against(room, "bookcase", "cabinet", self._quiet(room))
        self.rug("h-misafir", x + w / 2, y + d / 2, 2.18, 1.45, 90 if d > w else 0)
        self.nook(room)
        self.against(room, "bookcase", "cabinet", self._quiet(room))
        self.against(room, "piano", "cabinet", self._quiet(room), small=1.0)
        self.corner(room, "guitar", "plant")
        self.corner(room, "tree", "plant", small=SMALL)
        return desk

    def arm(self, room):
        """The rest of an L-shaped room: never a second sofa group, bed or kitchen."""
        x, y, w, d = room["rect"]
        if any(i["kind"] == "table" and x <= middle(i)[0] <= x + w and y <= middle(i)[1] <= y + d for i in self.items):
            return None
        kind = room["kind"]
        if kind == "bath":
            return None
        if kind == "kitchen":
            seat = self.breakfast(room)
        else:
            seat = self.nook(room)
            self.against(room, *(("chest", "counter") if kind == "bedroom" else ("bookcase", "cabinet")), self._quiet(room))
        self.corner(room, "tree", "plant", small=SMALL)
        return seat

    def play(self, room):
        x, y, w, d = room["rect"]
        centre = x + w / 2, y + d / 2
        self.against(room, "toy_shelf", "cabinet", self._quiet(room))
        self.corner(room, "tent", "plant", small=0.86)
        self.rug("h-cocuk", *centre, 2.05, 1.37, 0 if w > d else 90)
        self.loose(room, "rocking_horse", "plant", centre, yaw=-28)
        self.loose(room, "teddy", "accent", (x, y), yaw=0)
        self.against(room, "bookcase", "cabinet", self._quiet(room))
        self.work(room)
        return True

    # -- wet and small rooms -------------------------------------------------

    def bath(self, room, laundry=False):
        """Basin, toilet and a glazed corner shower; towels and a rug where there is floor."""
        x, y, w, d = room["rect"]
        group = next(self.groups)
        shower = None
        sides = {s.name: s for s in self.sides(room)}
        big = w * d > 3.2
        plans = []
        for size in ((0.9, 0.8) if big else ()):
            for v in "NS":
                for h in "WE":
                    if not (sides[v].wall and sides[h].wall):
                        continue
                    px = sides[h].face + sides[h].sign * (size / 2 + 0.014)
                    py = sides[v].face + sides[v].sign * (size / 2 + 0.014)
                    plans.append(dict(kind="shower", rotation=sides[v].turn, rect=[round(px - size / 2, 4), round(py - size / 2, 4), size, size],
                                      tall=2.06, placed=True, corner=v + h, group=group))
        best = None
        for tray in plans + [None]:
            before, taken = len(self.items), set(self.taken)
            if tray is not None:
                if not self.fits(tray):
                    continue
                self.put(tray)
            basin = self._basin(room, group)
            bowl = self.against(room, "toilet", "toilet", self._shy(room, ELBOW[0]), gap=0.12) or self.against(
                room, "toilet", "toilet", self._shy(room), gap=0.12)
            elbow = min(self.elbow(bowl, self.items), ELBOW[1]) if bowl else 0
            value = 4 * elbow + 2 * bool(tray) + 2.2 * bool(basin) + 2.5 * bool(bowl) + (0.3 if tray and tray["rect"][2] > 0.85 else 0)
            value += 0.05 * bool(tray and self._far_from_doors(tray))
            made = self.items[before:]
            del self.items[before:]
            self.taken = taken
            if best is None or value > best[0]:
                best = value, made
        for piece in best[1]:
            self.put(piece)
        shower = next((p for p in best[1] if p["kind"] == "shower"), None)
        basin = next((p for p in best[1] if p["kind"] == "sink"), None)
        if laundry:
            self.against(room, "washer", "counter", self._quiet(room), small=1.0)
        self.against(room, "towel_ladder", "plant", self._quiet(room), small=0.9)
        if basin:
            px, py = self.at(basin, 0, self.own(basin)[1] / 2 + 0.36)
            self.rug("h-banyo", px, py, 0.95, 0.62, basin["rotation"], least=0.68)
        self.corner(room, "basket", "accent", small=0.9)
        return bool(best[1])

    def _far_from_doors(self, item):
        cx, cy = middle(item)
        return min((placement.distance(cx, cy, z) for z, _ in self.floor.zones), default=9) > 1.4

    def _basin(self, room, group):
        for stretch in (None, [0.85, 1, 1], [0.7, 0.9, 1]):
            more = {"stretch": stretch} if stretch else {}
            item = self.against(room, "vanity", "sink", lambda s, c, i, q: -2 * s.windowed(c - q / 2, c + q / 2) - 0.2 * bool(s.doors)
                                - 0.2 * abs(c - (s.low + s.high) / 2), small=1.0, group=group, **more)
            if item:
                return item
        return None

    def elbow(self, item, others):
        """Metres from the middle line of a piece to the nearest wall or piece at its sides."""
        fx, fy = FRONT[item["rotation"]]
        cx, cy = middle(item)
        deep, near = self.own(item)[1] / 2, 9.0
        for shape in (*self.floor.walls, *(placement.corners(o) for o in others if o is not item and o["kind"] != "rug" and o.get("z", 0) < 1)):
            local = [((x - cx) * fy - (y - cy) * fx, (x - cx) * fx + (y - cy) * fy) for x, y in shape]
            if max(v for _, v in local) > -deep + 0.05 and min(v for _, v in local) < deep:
                low, high = min(u for u, _ in local), max(u for u, _ in local)
                if low >= 0 or high <= 0:
                    near = min(near, low if low >= 0 else -high)
        return near

    def _shy(self, room, least=0.0):
        """Score of a toilet: room for the elbows, and not the first thing seen from the door."""
        doors = [z for z, o in self.floor.zones]

        def score(side, c, item, w):
            cx, cy = middle(item)
            near = min((placement.distance(cx, cy, z) for z in doors), default=2)
            elbow = self.elbow(item, self.items)
            if elbow < least:
                return -99
            return min(near, 2) * 0.4 + 3 * min(elbow, ELBOW[1]) - 0.1 * min(abs(c - side.low), abs(side.high - c))
        return score

    def laundry(self, room):
        """Washing machine and a chest side by side, clean linen on top, coats by the door."""
        first = self.against(room, "washer", "counter", self._quiet(room), small=1.0)
        if first:
            chest = self.beside(first, "chest", "counter", 0.004) or self.beside(first, "chest", "counter", -0.004)
            self.on(chest or first, "basket", 0, 0, turn=0)
        self.against(room, "coat_rack", "cabinet", self._quiet(room))
        self.against(room, "chest", "counter", self._quiet(room)) if not first else None
        self.corner(room, "tree", "plant", small=SMALL)
        x, y, w, d = room["rect"]
        self.rug("h-giris", x + w / 2, y + d / 2, 1.25, 0.8, 0 if w > d else 90)
        return True

    def hall(self, room, entry=False):
        """Coats and umbrellas by the front door, a runner along a passage."""
        x, y, w, d = room["rect"]
        rack = None
        doors = [z for z, o in self.floor.zones if placement.outer(self.level, o)]
        def near_door(side, c, item, q):
            return -min((placement.distance(*middle(item), z) for z in doors), default=0)
        if entry:
            rack = self.against(room, "coat_rack", "cabinet", near_door)
            stand = rack and (self.beside(rack, "umbrella_stand", "plant", 0.06) or self.beside(rack, "umbrella_stand", "plant", -0.06))
            if not stand:
                self.corner(room, "umbrella_stand", "plant", lambda a, b: -min((placement.distance(a, b, z) for z in doors), default=0))
            for zone in doors[:1]:
                a, b, c, e = placement.box(zone)
                # Just inside the threshold, its long side along it.
                flat = next(o.flat for z, o in self.floor.zones if z is zone)
                deep = 0.45 + 0.16
                mx, my = min(max((a + c) / 2, x + deep), x + w - deep), min(max((b + e) / 2, y + deep), y + d - deep)
                self.rug("h-giris", mx, my, 1.35, 0.9, 0 if flat else 90)
            self.against(room, "bench", "coffee", self._quiet(room))
        long, short = max(w, d), min(w, d)
        if long > 2.6 and short < 2.2:
            length = min(3.75, long - 0.9)
            self.rug("h-yolluk", x + w / 2, y + d / 2, length, min(0.72, short * 0.6), 0 if w > d else 90)
        self.against(room, "console", "cabinet", self._quiet(room))
        self.corner(room, "tree", "plant", small=SMALL)
        return True

    def closet(self, room):
        self.against(room, "wardrobe", "cabinet", self._quiet(room))
        self.against(room, "wardrobe", "cabinet", self._quiet(room))
        self.against(room, "chest", "counter", self._quiet(room))
        return True


# ---------------------------------------------------------------------------
# The house


def _named(room, *words):
    name = (room.get("name") or "").casefold().replace("i̇", "i")
    return any(w in name for w in words)


def arms(level):
    """{room: the larger room it is part of}. A plan draws an L-shaped room as two or more
    rectangles of one kind and name with no wall between them; only the largest is the room."""
    rooms = level["rooms"]
    walls = placement.walls({**level, "openings": []})
    whole = list(range(len(rooms)))
    for a, one in enumerate(rooms):
        for b, two in enumerate(rooms[:a]):
            if one["kind"] != two["kind"] or one["kind"] in KEEP_ROOMS or one["kind"] in ("hall", "other"):
                continue
            if one.get("name") != two.get("name") and one["kind"] not in ("bedroom", "bath"):
                continue
            if _open_between(one["rect"], two["rect"], walls) > 0.6:
                old, new = whole[a], whole[b]
                whole = [new if w == old else w for w in whole]
    out = {}
    for w in {*whole}:
        parts = sorted((r for r in range(len(rooms)) if whole[r] == w), key=lambda r: (-round(rooms[r]["rect"][2] * rooms[r]["rect"][3], 2), r))
        out.update({r: parts[0] for r in parts[1:]})
    return out


def _open_between(one, two, walls):
    """Length of the edge two rectangles share where no wall stands."""
    best = 0.0
    for a, b in ((one, two), (two, one)):
        for along, out in ((0, 1), (1, 0)):
            if abs(a[out] + a[out + 2] - b[out]) > 0.05:
                continue
            low, high = max(a[along], b[along]), min(a[along] + a[along + 2], b[along] + b[along + 2])
            free = 0
            for i in range(max(0, int((high - low) / 0.1))):
                p = [0.0, 0.0]
                p[along], p[out] = low + 0.05 + 0.1 * i, b[out]
                free += all(placement.distance(*p, wall) > 0.02 for wall in walls)
            best = max(best, free * 0.1)
    return best


def roles(floors):
    """{(floor, room): what the room is laid as}, over the whole house."""
    out, beds = {}, []
    for f, level in enumerate(floors):
        parts = arms(level)
        for r, room in enumerate(level["rooms"]):
            kind, area = room["kind"], room["rect"][2] * room["rect"][3]
            if kind in KEEP_ROOMS:
                continue
            if r in parts:
                out[f, r] = "arm"
                continue
            if _named(room, "çamaş", "servis", "kiler", "utility", "laundry", "depo") and kind in ("hall", "other", "closet", "bath"):
                out[f, r] = "laundry" if area > 2.6 else "hall"
            elif kind == "bedroom":
                beds.append((area, f, r, room))
            elif kind in ("living", "dining", "kitchen", "bath", "hall", "study", "play", "closet"):
                out[f, r] = kind
            elif kind == "other":
                out[f, r] = "hall"
    beds.sort(key=lambda b: (-round(b[0], 2), b[1], b[2]))
    free = []
    for row in beds:
        _, f, r, room = row
        if _named(room, "çocuk", "bebek", "kid", "child"):
            out[f, r] = "children"
        elif _named(room, "ebeveyn", "master", "yatak odası 1"):
            out[f, r] = "master"
        elif _named(room, "misafir", "guest"):
            out[f, r] = "guest"
        else:
            free.append(row)
    order = [k for k in ("master", "children", "guest") if k not in out.values()] + ["guest"] * len(free)
    for (_, f, r, _), role in zip(free, order):
        out[f, r] = role
    return out


def report(level, desk, records):
    """What the owner may want to know of a laid floor, one line each, for the render log."""
    lines = [f"kusur: {fault.text}" for fault in placement.faults(level, records=records)]
    for (name, kind), (x, y, w, d) in desk.wanted.items():
        here = [i for i in level["items"] if x <= middle(i)[0] <= x + w and y <= middle(i)[1] <= y + d]
        if not any(kind in records.get(i.get("model"), {}).get("types", ()) for i in here):
            lines.append(f"konmadı: {name}, {kind}, " + ("yer yok" if desk.kinds.get(kind) else "modeli yok"))
    for item in level["items"]:
        share = round(item.get("scale", 1) * min(item.get("stretch") or [1]), 2)
        if share < 1:
            lines.append(f"küçültüldü: {item['model']} x{share}")
        elif not item.get("model") and item["kind"] not in placement.FLAT and not item.get("placed"):
            lines.append(f"bakılmadı: {item['kind']}, ölçü kaydı yok")
    return lines


ORDER = ("kitchen", "living", "arm", "dining", "master", "children", "guest", "study", "play", "bath", "laundry", "closet", "hall")


def furnish(plan, records):
    """The plan with every room laid from ``records``; other items are taken out."""
    floors = [dict(level) for level in plan["floors"]]
    what = roles(floors)
    kinds = set(what.values())
    outside = {(f, r) for f, level in enumerate(floors) for r in range(len(level["rooms"])) if (f, r) not in what}
    entry = (plan.get("tour") or {}).get("entry")
    for f, level in enumerate(floors):
        keep = []
        for item in level.get("items", []):
            room = placement.room_at(level, *middle(item))
            if item["kind"] in ("stairs", "car") or room is None or (f, room) in outside:
                keep.append(item)
        desk = Arranger(level, records, keep)
        rooms = sorted(((what[f, r], r) for r in range(len(level["rooms"])) if (f, r) in what),
                       key=lambda p: (ORDER.index(p[0]), -level["rooms"][p[1]]["rect"][2] * level["rooms"][p[1]]["rect"][3]))
        for role, r in rooms:
            room = level["rooms"][r]
            desk.room = room
            area = room["rect"][2] * room["rect"][3]
            if role == "kitchen":
                desk.kitchen(room, dining="dining" not in kinds and area > 12 and "living" not in kinds)
            elif role == "living":
                table = "dining" not in kinds
                for arm, owner in arms(level).items():  # the arm of an L is the place for the table
                    if table and owner == r:
                        desk.room = level["rooms"][arm]
                        table = not desk.dining(desk.room)
                desk.room = room
                desk.living(room, dining=table)
            elif role == "bath":
                desk.bath(room, laundry="laundry" not in kinds and area > 4)
            elif role == "hall":
                desk.hall(room, entry=f == 0 and _leads_out(level, room))
            else:
                getattr(desk, role)(room)
        level["items"] = desk.items
        level["laid"] = report(level, desk, records)
    return {**plan, "floors": floors}


def dress(plan, records):
    """The plan laid and dressed: rooms from ``records``, walls from ``trim.py``."""
    from . import trim

    what = roles(plan["floors"])
    out = furnish(plan, records)
    out["floors"] = [
        {**level, "dressing": trim.dress(level, records, {r: role for (g, r), role in what.items() if g == f})}
        for f, level in enumerate(out["floors"])
    ]
    return out


def _leads_out(level, room):
    x, y, w, d = room["rect"]
    for zone, o in placement.zones(level):
        if o.kind == "door" and placement.outer(level, o):
            a, b, c, e = placement.box(zone)
            if a < x + w and c > x and b < y + d and e > y:
                return True
    return False
