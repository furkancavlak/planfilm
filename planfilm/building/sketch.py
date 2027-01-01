"""A whole house, rooms included, for someone who has only a photo of its front.

Pure data, no Blender. ``plan(shape)`` lays out a plan whose front is the one that was read:
the blocks of the house with their width, depth and storeys, and every window and door at its
place. What no photo of the front can show (the depth, the rear, the rooms) is made up from
ordinary sizes: rooms to the street, a corridor, rooms to the garden. The user edits it like
any other plan.

``shape`` is ``{"front": metres, "depth": metres or None, "blocks": [{"width", "forward",
"storeys"}], "openings": [{"storey", "kind", "at", "width", "height", "sill"}]}``. Blocks run
from left to right as seen from the street and ``forward`` is how far one stands out before
the rearmost; ``at`` is the middle of an opening in metres from the left corner.
"""

OUT, IN = 0.3, 0.12
STOREY = 3.0
HEAD = 0.25  # wall over an opening
CORRIDOR = 1.5
REAR = (3.9, 4.8)  # depth of the rooms to the garden; a stair needs the first
ROOM = 3.3  # least depth of a room to the street
DEPTHS = (REAR[0] + CORRIDOR + ROOM, 14.0)
FRONTS = (6.5, 40.0)
STAIRS = 2.3
ENTRY = 1.9  # usual width of the entrance hall
LEAF = (0.9, 2.0)  # width of the front door
JAMB = 0.16  # from a window to the wall of the next room
GAP = 0.12  # between two windows
NARROW = 2.6  # no room is cut narrower than this
BLOCK = 3.5  # a part of the house narrower than this joins the one beside it
NAMES = {
    "living": "Salon", "dining": "Yemek odası", "kitchen": "Mutfak", "study": "Çalışma odası", "bedroom": "Yatak odası",
    "bath": "Banyo", "hall": "Hol", "stairs": "Merdiven", "closet": "Giyinme odası", "play": "Oyun odası",
}


def plan(shape, name):
    """A plan of version 1, without furniture. The street lies at the larger y; the front door is its only outer door."""
    house = _House(shape)
    floors = [house.floor(f) for f in range(house.storeys)]
    notes = ["Bu plan bir fotoğraftan kuruldu. Ön cephe fotoğraftan okundu; derinlik, arka cephe ve odalar tahmindir."]
    return {"version": 1, "name": name, "notes": notes, "floors": floors}


def _between(value, limits):
    return min(max(value, limits[0]), limits[1])


class _House:
    def __init__(self, shape):
        self.front = _between(shape["front"], FRONTS)
        self.depth = _between(shape.get("depth") or min(0.72 * self.front, 10.5), DEPTHS)
        self.room = _between(self.front / 5, (4.6, 6.0))  # usual width of a room
        self.rear = round(_between(0.4 * self.depth, REAR), 2)
        self.blocks, x, least = [], 0.0, min(b["forward"] for b in shape["blocks"])
        for block in _wide_enough(shape["blocks"], self.front):
            end = round(x + block["width"], 2)
            self.blocks.append((x, end, round(self.depth + min(block["forward"] - least, 6.0), 2), block["storeys"]))
            x = end
        self.storeys = max(b[3] for b in self.blocks)
        openings = shape["openings"]
        if self.front != shape["front"]:
            # The photo's offsets and widths are in metres along the original front.
            scale = self.front / shape["front"]
            openings = [{**o, "at": o["at"] * scale, "width": o["width"] * scale} for o in openings]
        self.openings = [self._openings([o for o in openings if o["storey"] == f], f) for f in range(self.storeys)]
        self.door = self._door()
        self.stairs = self._stairs() if self.storeys > 1 else None

    def parts(self, f):
        """Blocks that have storey ``f``; a lower one between two higher ones is raised with them."""
        high = [i for i, b in enumerate(self.blocks) if b[3] > f]
        return self.blocks[high[0]:high[-1] + 1]

    # -- the front

    def _openings(self, given, f):
        """[(start, end, sill, height, kind)] of one storey, none across a corner or into another."""
        out = []
        doors = [o for o in given if o["kind"] == "door" and not f]
        front = min(doors, key=lambda o: abs(o["at"] - self.front / 2)) if doors else None
        for o in sorted(given, key=lambda o: (o is not front, o["at"])):
            at = o["at"]
            block = next((b for b in self.parts(f) if b[0] <= at <= b[1]), None)
            if block is None:
                continue
            kind = "door" if o is front else "window"  # any other door is one of glass
            half = (_between(o["width"], LEAF) if kind == "door" else o["width"]) / 2
            at = _between(at, (block[0] + OUT + 0.45, block[1] - OUT - 0.45)) if kind == "door" else at
            a, b = max(at - half, block[0] + OUT), min(at + half, block[1] - OUT)
            for p, q, *_ in out:  # the door came first and keeps its place
                if a < q + GAP and b > p - GAP:
                    if (a + b) / 2 < (p + q) / 2:
                        b = min(b, p - GAP)
                    else:
                        a = max(a, q + GAP)
            height = min(max(o["height"], 2.1) if o["kind"] == "door" else o["height"], STOREY - HEAD)
            sill = 0.0 if o["kind"] == "door" else min(max(0.0, o["sill"]), STOREY - HEAD - height)
            if b - a >= 0.4:
                out.append((round(a, 3), round(b, 3), round(sill, 2), round(height, 2), kind))
        return sorted(out)

    def _door(self):
        """The front door; without one in the photo it takes the widest piece of bare wall near the middle."""
        found = next((o for o in self.openings[0] if o[4] == "door"), None)
        if found:
            return found
        best = None
        for left, right, _, _ in self.blocks:
            taken = [(a, b) for a, b, *_ in self.openings[0] if left <= a <= right]
            edges = [left + OUT, *(v for span in taken for v in span), right - OUT]
            for a, b in zip(edges[::2], edges[1::2]):
                rank = min(b - a, 1.6) * 10 - abs((a + b) / 2 - self.front / 2)
                if b - a >= 1.1 and (best is None or rank > best[0]):
                    best = rank, (a + b) / 2
        if best is None:  # glass all along: the window nearest to the middle becomes the door
            near = min(self.openings[0], key=lambda o: abs((o[0] + o[1]) / 2 - self.front / 2))
            self.openings[0].remove(near)
            middle = (near[0] + near[1]) / 2
            left, right, *_ = next(b for b in self.blocks if b[0] <= middle <= b[1])
            centre = round(_between(middle, (left + OUT + 0.5, right - OUT - 0.5)), 3)
            # The door may be wider than the pane it replaces.
            windows = []
            for a, b, *rest in self.openings[0]:
                if b <= middle:
                    b = min(b, round(centre - 0.5 - GAP, 3))
                else:
                    a = max(a, round(centre + 0.5 + GAP, 3))
                if round(b - a, 3) >= 0.4:
                    windows.append((a, b, *rest))
            self.openings[0] = windows
        else:
            centre = best[1]
        door = (round(centre - 0.5, 3), round(centre + 0.5, 3), 0.0, 2.2, "door")
        self.openings[0] = sorted([*self.openings[0], door])
        return door

    def _stairs(self):
        """Left edge of the stair, opposite the entrance and under every storey."""
        top = self.parts(self.storeys - 1)
        low, high = top[0][0], top[-1][1]
        ideal = (self.door[0] + self.door[1]) / 2 - STAIRS / 2
        ends = [v for f in range(self.storeys) for v in (self.parts(f)[0][0], self.parts(f)[-1][1])]

        def slivers(x):
            """How much the rooms beside it, on any storey, fall short of a usable width."""
            rest = [abs(end - side) for end, side in zip(ends, (x, x + STAIRS) * self.storeys)]
            # The wall positions are in centimetres. Even a 1 cm strip counts.
            return sum((NARROW - v) ** 2 for v in rest if 0.001 < v < NARROW)

        spots = [low, high - STAIRS, *_steps(low, high - STAIRS)]
        return round(min(spots, key=lambda x: (slivers(x), abs(x - ideal))), 2)

    # -- one storey

    def floor(self, f):
        parts = self.parts(f)
        left, right = parts[0][0], parts[-1][1]
        level = {"name": "Zemin kat" if not f else f"{f}. Kat", "height": STOREY, "walls": [], "openings": [], "rooms": [], "items": []}
        street, garden = self._street(f, parts), self._garden(f, left, right)
        self._kinds(f, street, garden)
        middle = self.rear + CORRIDOR
        rooms = [(a, b, middle, front, kind) for a, b, front, kind in street]
        rooms += [(left, right, self.rear, middle, "hall")]
        rooms += [(a, b, 0.0, self.rear, kind) for a, b, kind in garden]
        walls = level["walls"]
        walls += [[left, 0, right, 0, OUT], [left, 0, left, parts[0][2], OUT], [right, 0, right, parts[-1][2], OUT]]
        for i, (a, b, front, _) in enumerate(parts):
            walls.append([a, front, b, front, OUT])
            if i and parts[i - 1][2] != front:
                walls.append([a, min(front, parts[i - 1][2]), a, max(front, parts[i - 1][2]), OUT])
        walls += [[left, self.rear, right, self.rear, IN], [left, middle, right, middle, IN]]
        for (a, _, front, _), before in zip(street[1:], street):
            walls.append([a, middle, a, min(front, before[2]), IN])
        walls += [[a, 0, a, self.rear, IN] for a, _, _ in garden[1:]]
        counts = {}
        for a, b, y, end, kind in rooms:
            counts[kind] = counts.get(kind, 0) + 1
            number = f" {counts[kind]}" if kind == "bedroom" else ""
            name = "Giriş" if kind == "hall" and y == middle and not f else NAMES[kind] + number
            level["rooms"].append({"name": "Kiler" if kind == "closet" and not f else name, "kind": kind,
                                   "rect": [round(v, 3) for v in (a, y, b - a, end - y)]})
        self._cut_openings(f, level, rooms, left, right, middle)
        return level

    def _street(self, f, parts):
        """[[start, end, front, kind]] of the rooms behind the front wall."""
        spans, out = [(a - JAMB, b + JAMB) for a, b, *_ in self.openings[f]], []
        entry = None
        if not f:
            middle = (self.door[0] + self.door[1]) / 2
            block = next(b for b in parts if b[0] <= middle <= b[1])
            entry = self._entry(block, middle, spans)
        for a, b, front, _ in parts:
            pieces = [(a, b, None)]
            if entry and a <= entry[0] and entry[1] <= b:
                pieces = [(a, entry[0], None), (*entry, "hall"), (entry[1], b, None)]
            for p, q, kind in pieces:
                if q - p < 0.01:
                    continue
                cuts = [p, q] if kind else _split(p, q, spans, self.room)
                out += [[u, v, front, kind] for u, v in zip(cuts, cuts[1:])]
        # Two narrow neighbours of one block and no corner between them are one room.
        for i in range(len(out) - 1, 0, -1):
            one, two = out[i - 1], out[i]
            if one[2] == two[2] and not one[3] and not two[3] and min(one[1] - one[0], two[1] - two[0]) < NARROW:
                out[i - 1:i + 1] = [[one[0], two[1], one[2], None]]
        return out

    def _entry(self, block, middle, spans):
        """(start, end) of the hall behind the front door; it swallows what is too narrow for a room.

        Its walls stand beside the windows, nearer to the door or farther from it than usual."""
        leaf, usual = (self.door[1] - self.door[0]) / 2 + JAMB, ENTRY / 2
        reach = sorted(_steps(leaf, leaf + 6.0), key=lambda v: abs(v - max(usual, leaf)))
        a = max(next((middle - v for v in reach if not _inside(middle - v, spans)), block[0]), block[0])
        b = min(next((middle + v for v in reach if not _inside(middle + v, spans)), block[1]), block[1])
        a = block[0] if a - block[0] < NARROW - 0.4 else a
        b = block[1] if block[1] - b < NARROW - 0.4 else b
        return round(a, 2), round(b, 2)

    def _garden(self, f, left, right):
        """[[start, end, kind]] of the rooms to the rear."""
        out, pieces = [], [(left, right, None)]
        if self.stairs is not None:
            s = self.stairs
            pieces = [(left, s, None), (s, s + STAIRS, "stairs"), (s + STAIRS, right, None)]
        for a, b, kind in pieces:
            if b - a > 0.01:
                cuts = [a, b] if kind else _split(a, b, [], 0.85 * self.room)
                out += [[u, v, kind] for u, v in zip(cuts, cuts[1:])]
        free = [i for i, r in enumerate(out) if not r[2]]
        if not f and len(free) == 1:  # a small house: the kitchen gives the bath its place beside the stair
            a, b, _ = out[free[0]]
            bath = _between(b - a - 2.7, (1.6, 1.9))
            cut = round(b - bath if b != right else a + bath, 2)
            out[free[0]:free[0] + 1] = [[a, cut, None], [cut, b, None]]
        return out

    def _kinds(self, f, street, garden):
        """Name the rooms: the day rooms below, the bedrooms above, a bath on every storey."""
        size = lambda r: r[1] - r[0]
        free, back = [r for r in street if not r[3]], [r for r in garden if not r[2]]
        if not f:
            living = max(free or street, key=lambda r: size(r) * (r[2] - self.rear))
            living[3] = "living"
            near = sorted(back, key=lambda r: (size(r) < 2.8, abs(r[0] + r[1] - living[0] - living[1])))
            if near:
                near.pop(0)[2] = "kitchen"
            if near:
                min(near, key=size)[2] = "bath"
            wanted = ["dining", "study", "bedroom", "play", "bedroom", "living"]
            for room in sorted((r for r in free if not r[3]), key=lambda r: abs(r[0] - living[0])):
                room[3] = wanted.pop(0) if wanted else "bedroom"
            wanted = [kind for kind in wanted if kind != "living"]
        else:
            if back:
                min(back, key=size)[2] = "bath"
            wanted = ["bedroom", "bedroom", "study", "closet", "bedroom", "play"]
            for room in free:
                room[3] = "bedroom"
        # The rest lies to the garden; what is too narrow for a bed is a store.
        for room in back:
            if not room[2]:
                small = size(room) < 2.7
                room[2] = "closet" if small else wanted.pop(0) if wanted else "bedroom"

    def _cut_openings(self, f, level, rooms, left, right, middle):
        def put(opening):
            if opening["width"] >= 0.4:
                level["openings"].append(opening)

        def wall(x0, y0, x1, y1):
            """Index and start of the wall that holds this stretch."""
            for i, (a, b, c, d, _) in enumerate(level["walls"]):
                if b == d == y0 == y1 and a - 0.001 <= x0 and x1 <= c + 0.001:
                    return i, a
                if a == c == x0 == x1 and b - 0.001 <= y0 and y1 <= d + 0.001:
                    return i, b
            return None

        for a, b, sill, height, kind in self.openings[f]:
            front = next(p[2] for p in self.parts(f) if p[0] <= (a + b) / 2 <= p[1])
            index, start = wall(a, front, b, front)
            made = dict(wall=index, kind=kind, offset=round((a + b) / 2 - start, 3), width=round(b - a, 3), height=height)
            put(made if kind == "door" else {**made, "sill": sill})
        usual = sorted((o for o in self.openings[f] if o[4] == "window"), key=lambda o: o[1] - o[0])
        _, _, sill, height, _ = usual[len(usual) // 2] if usual else (0, 0, 0.9, 1.4, "")
        width = _between(usual[len(usual) // 2][1] - usual[len(usual) // 2][0], (0.9, 2.2)) if usual else 1.4
        for a, b, y, end, kind in rooms:
            if y == self.rear:
                continue
            # The way in from the corridor.
            line, wide = (self.rear if not y else middle), {"living": 1.6, "dining": 1.4, "hall": 1.3, "stairs": 1.0, "kitchen": 1.1}.get(kind, 0.85)
            at = a + STAIRS / 2 if kind == "stairs" else (a + b) / 2
            index, start = wall(a, line, b, line)
            put(dict(wall=index, kind="door" if wide < 0.9 else "passage", offset=round(at - start, 3), width=round(min(wide, b - a - 0.5), 3)))
            if kind in ("hall", "stairs"):
                continue
            low = kind in ("bath", "closet")
            look = dict(kind="window", sill=1.3, height=0.9) if low else dict(kind="window", sill=sill, height=height)
            if kind == "kitchen" and sill < 0.9:
                look.update(sill=0.95, height=round(max(0.6, sill + height - 0.95), 2))
            if not y:
                index, start = wall(a, 0, b, 0)
                put({"wall": index, "offset": round((a + b) / 2 - start, 3), "width": round(min(0.8 if low else width * 1.2, b - a - 0.7), 3), **look})
            for x in (left, right):
                if x in (a, b) and not low and end - y > 2.6:
                    index, start = wall(x, y, x, end)
                    put({"wall": index, "offset": round((y + end) / 2 - start, 3), "width": round(min(width, end - y - 1.2), 3), **look})


def _wide_enough(blocks, front):
    """The blocks scaled to the width of the front, narrow ones joined with a neighbour."""
    scale = front / sum(b["width"] for b in blocks)
    out = [{**b, "width": b["width"] * scale} for b in blocks]
    while len(out) > 1 and min(b["width"] for b in out) < BLOCK:
        i = min(range(len(out)), key=lambda k: out[k]["width"])
        k = min((n for n in (i - 1, i + 1) if 0 <= n < len(out)), key=lambda n: (abs(out[n]["storeys"] - out[i]["storeys"]), abs(out[n]["forward"] - out[i]["forward"])))
        # Widen the taller block so its upper windows still have a wall.
        if out[i]["storeys"] > out[k]["storeys"]:
            i, k = k, i
        out[k] = {**out[k], "width": out[k]["width"] + out[i]["width"]}
        del out[i]
    return out


def _inside(x, spans):
    return any(a < x < b for a, b in spans)


def _steps(a, b, step=0.05):
    count = int(abs(b - a) / step) + 1
    return [a + (step if b > a else -step) * i for i in range(count)]


def _split(a, b, spans, usual=4.6):
    """Cuts from ``a`` to ``b`` for rooms of about ``usual`` metres, none of them through a window."""
    count = max(1, round((b - a) / usual))
    while count > 1:
        cuts, wide = [a], (b - a) / count
        for i in range(1, count):
            ideal = a + wide * i
            spots = sorted((v for v in _steps(ideal - wide / 2, ideal + wide / 2) if not _inside(v, spans)), key=lambda v: abs(v - ideal))
            spots = [v for v in spots if v - cuts[-1] >= NARROW and b - v >= NARROW * (count - i)]
            if not spots:
                break
            cuts.append(round(spots[0], 2))
        else:
            return [*cuts, b]
        count -= 1
    return [a, b]
