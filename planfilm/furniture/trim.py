"""What a fully laid house wears on its walls: paint, tiles, pictures, mirror, screen.

Pure data, no Blender. ``arrange.py`` lays the pieces; this looks at where they stand and
hangs what belongs to them. A picture hangs only where it is free: beside windows and their
curtains, above low pieces, never behind a tall one. Every entry is a dict in the floor's
``dressing`` list::

    type   paint | tiles | art | mirror | screen | rod | box
    host   index of the item it belongs to: it arrives in the film together with it
    room   index of the room
    at     [x, y] on the wall face, turn = side the wall looks to (as an item's rotation)
    z, size  bottom above the floor and [width, height], metres
"""

import math

from . import placement
from .arrange import Side
from .placement import Floor, middle

FIXED = ("paint", "tiles")  # part of the wall: shown with its piece, but it does not move
CURTAIN = 0.3  # kept free beside a window
LONG = 1.2  # metres to spare beside a picture on a wall that still looks empty
CLOSE = 0.6  # an armchair this near to a wall belongs to it
SHADES = {"master": "9fa88f", "children": "b8c7c4", "guest": "5c7584", "living": "d6bfa6", "laundry": "aab39c"}


class Walls:
    def __init__(self, level, records):
        self.level, self.floor = level, Floor(level, records)
        self.items = level["items"]
        self.out = []
        self.used = []  # (room, side, low, high, z0, z1)
        self.sides = {}

    def side(self, room, name):
        key = room, name
        if key not in self.sides:
            self.sides[key] = Side(self.floor, self.level["rooms"][room], name)
        return self.sides[key]

    def behind(self, item):
        """(room, side) of the wall a piece stands against, or None."""
        room = placement.room_at(self.level, *middle(item))
        if room is None:
            return None
        name = {0: "N", 180: "S", 270: "W", 90: "E"}[item.get("rotation", 0) % 360]
        side = self.side(room, name)
        x, y, w, d = item["rect"]
        back = {"N": y, "S": y + d, "W": x, "E": x + w}[name]
        return (room, side) if side.wall and abs(back - side.face) < 0.2 else None

    def free(self, room, side, c, width, z0, z1, host=None, curtain=CURTAIN, reach=0.45):
        """Whether a flat thing of this size has the wall to itself."""
        a, b = c - width / 2, c + width / 2
        if not any(low - 1e-6 <= a and b <= high + 1e-6 for low, high in side.spans):
            return False
        if any(a < high + curtain and b > low - curtain and z0 < top + 0.05 and z1 > sill - 0.05 for low, high, sill, top in side.windows):
            return False
        if any(r == room and s == side.name and a < h + 0.1 and b > l - 0.1 and z0 < q + 0.05 and z1 > p - 0.05 for r, s, l, h, p, q in self.used):
            return False
        for i, item in enumerate(self.items):
            if i == host or item["kind"] == "rug":
                continue
            low, high = self.floor.span(item)
            if high < z0 + 0.02 or low > z1:
                continue
            x0, y0, x1, y1 = placement.box(placement.corners(item))
            along, near = ((x0, x1), (y0, y1)) if side.flat else ((y0, y1), (x0, x1))
            if side.sign * (near[0] + near[1] - 2 * side.face) < 0:
                continue  # it stands in the room behind this wall
            gap = min(abs(near[0] - side.face), abs(near[1] - side.face))
            if along[0] < b + 0.04 and along[1] > a - 0.04 and gap < reach:
                return False
        return True

    def hang(self, type_, room, side, c, width, height, z, host=None, check=True, **more):
        rules = {k: more.pop(k) for k in ("curtain", "reach") if k in more}
        if z + height > self.level["height"] - 0.1:
            return None
        if check and not self.free(room, side, c, width, z, z + height, host, **rules):
            return None
        self.used.append((room, side.name, c - width / 2, c + width / 2, z, z + height))
        spec = dict(type=type_, host=host, room=room, at=[round(v, 4) for v in side.point(c, 0)], turn=side.turn,
                    z=round(z, 3), size=[round(width, 4), round(height, 4)], **more)
        self.out.append(spec)
        return spec

    def row(self, room, side, c, size, z, images, host=None, gap=0.1, **more):
        """Pictures side by side about ``c``; all of them or none."""
        w, h = size
        n = len(images)
        total = n * w + (n - 1) * gap
        if not self.free(room, side, c, total, z, z + h, host):
            return False
        for i, image in enumerate(images):
            self.hang("art", room, side, c - total / 2 + w / 2 + i * (w + gap), w, h, z, host, check=False, image=image, **more)
        return True


def _along(side, item):
    x, y = middle(item)
    return x if side.flat else y


def dress(level, records, roles):
    """The ``dressing`` of one laid floor; ``roles`` maps room index to what it is laid as."""
    walls = Walls(level, records)
    items = level["items"]
    pairs, singles = [["t1", "t2"]], ["t9", "t10", "t1", "t2", "t6", "t4", "t5", "t3"]
    kinds = {i: set(records.get(it.get("model"), {}).get("types", ())) for i, it in enumerate(items)}
    for i, item in enumerate(items):  # screens, mirrors, tiles: what a piece cannot do without
        have = kinds[i]
        found = walls.behind(item)
        if "tv_unit" in have and found:
            room, side = found
            for w in (1.42, 1.2, 1.0, 0.85):
                if walls.hang("screen", room, side, _along(side, item), w, w * 0.575, 0.84, i, curtain=0.02):
                    break
        if "vanity" in have and found:
            room, side = found
            c = _along(side, item)
            for w in (0.78, 0.62, 0.5):
                if walls.hang("mirror", room, side, c, w, w, 1.3, i, curtain=0.02, reach=0.2):
                    break
            for low, high in side.spans:
                if low <= c <= high:
                    _tiles(walls, room, side, low, high, 0.0, 1.24, "cini-yesil", i)
        if item["kind"] == "shower":
            room = placement.room_at(level, *middle(item))
            for name in item["corner"]:
                side = walls.side(room, name)
                x, y, w, d = item["rect"]
                a, b = (x, x + w) if side.flat else (y, y + d)
                grow = 0.014
                a, b = max(a - grow, side.low), min(b + grow, side.high)
                _tiles(walls, room, side, a, b, 0.04, 2.2, "cini-yesil", i)
        if have & {"hood"} and found is None:
            found = walls.behind(item)
        if "hood" in have:
            low, high = walls.floor.span(item)
            x, y = middle(item)
            x0, y0, w, d = item["rect"]
            turned = item["rotation"] % 180
            fx, fy = placement.FRONT[item["rotation"]]
            deep = d if not turned else w
            wide, thick = (w if not turned else d) * 0.394, deep * 0.825
            cx, cy = x - fx * (deep - thick) / 2, y - fy * (deep - thick) / 2
            a, b = (thick, wide) if turned else (wide, thick)
            top = level["height"] - 0.03
            if top - high > 0.02:
                walls.out.append(dict(type="box", host=i, room=placement.room_at(level, x, y), rect=[round(v, 4) for v in (cx - a / 2, cy - b / 2, a, b)],
                                      z=round(high - 0.004, 3), h=round(top - high + 0.004, 3), color="e1d2bd"))
        if "pendant" in have or "stove" in have:
            high = walls.floor.span(item)[1]
            walls.out.append(dict(type="rod", host=i, room=placement.room_at(level, *middle(item)), at=[round(v, 4) for v in middle(item)],
                                  r=0.004 if "pendant" in have else 0.065, z=round(high - 0.02, 3), top=round(level["height"] - 0.026, 3)))
    _splash(walls, kinds)
    for i, item in enumerate(items):  # pictures over what stands low
        have, found = kinds[i], walls.behind(item)
        if not found:
            continue
        room, side = found
        c = _along(side, item)
        if "sofa" in have and pairs:
            if walls.row(room, side, c, (0.62, 0.86), 1.15, pairs[0], i):
                pairs.pop()
        elif "double_bed" in have:
            walls.hang("art", room, side, c, 1.05, 0.72, 1.4, i, image="t3") or walls.hang("art", room, side, c, 0.8, 0.55, 1.42, i, image="t3")
        elif "child_bed" in have:
            walls.row(room, side, c, (0.46, 0.64), 1.72, ["t7", "t8"], i, wood="ash")
        elif have & {"single_bed"}:
            walls.row(room, side, c, (0.43, 0.6), 1.36, ["t4", "t6"], i)
        elif have & {"piano", "chest", "bench"}:
            walls.row(room, side, c, (0.43, 0.6), 1.47, ["t4", "t6", "t5"], i, gap=0.09) or walls.hang("art", room, side, c, 0.5, 0.7, 1.42, i, image="t6")
        elif have & {"sideboard"}:
            walls.hang("art", room, side, c, 0.62, 0.86, 1.32, i, image="t10")
    for r, role in sorted(roles.items()):  # one picture on a wall that is still bare
        count = {"living": 2, "dining": 2, "hall": 1, "study": 2, "guest": 1, "master": 1, "arm": 1, "kitchen": 1, "children": 1}.get(role, 0)
        have = [s for s in walls.out if s["type"] == "art" and s["room"] == r]
        # A picture hangs again only when every other one already does.
        times = [s["image"] for s in walls.out if s["type"] == "art"]
        for image in (["t7", "t8"] if role == "children" else sorted(singles, key=times.count)):
            if len(have) >= count + 2:
                break
            if any(s.get("image") == image for s in have):
                continue
            wide = image == "t3"
            spot = _bare(walls, r, 1.05 if wide else 0.62, 0.72 if wide else 0.86)
            # Past the usual number only a long empty wall gets one more.
            if spot and (len(have) < count or spot[0] > LONG):
                _, side, c = spot
                have.append(walls.hang("art", r, side, c, 1.05 if wide else 0.62, 0.72 if wide else 0.86, 1.25, image=image))
    _corners(walls, kinds, singles)
    out = _paint(walls, roles, kinds) + walls.out
    for spec in out:
        if spec["host"] is None:  # a wall's own picture comes with the nearest piece of the room
            x, y = spec["at"]
            near = [(math.dist((x, y), middle(it)), i) for i, it in enumerate(items) if placement.room_at(level, *middle(it)) == spec["room"]]
            spec["host"] = min(near)[1] if near else None
    return [s for s in out if s["host"] is not None]


def _corners(walls, kinds, images):
    """A picture on the empty wall beside an armchair: the corner someone sits in is looked at."""
    for i, item in enumerate(walls.items):
        room = placement.room_at(walls.level, *middle(item)) if "armchair" in kinds[i] else None
        if room is None:
            continue
        x0, y0, x1, y1 = placement.box(placement.corners(item))
        found = []
        for name, gap in (("W", x0), ("E", x1), ("N", y0), ("S", y1)):
            side = walls.side(room, name)
            seat = _along(side, item)
            if not side.wall or abs(gap - side.face) > CLOSE:
                continue
            if any(s["type"] in ("art", "mirror", "screen") and s["room"] == room and s["turn"] == side.turn
                   and abs(s["at"][0 if side.flat else 1] - seat) < 1.5 for s in walls.out):
                found = []  # this corner has something to look at
                break
            spots = [seat + s * 0.1 * k for k in range(8) for s in (1, -1)]
            found += [(abs(c - seat), n, side, c) for n, c in enumerate(spots) if walls.free(room, side, c, 0.78, 1.25, 2.11)]
        if found:
            _, _, side, c = min(found, key=lambda f: f[:2])
            art, spot = [s for s in walls.out if s["type"] == "art"], side.point(c, 0)
            times = [s["image"] for s in art]
            here = {s["image"] for s in art if s["room"] == room}
            # The picture seen least; of those the one whose twin hangs farthest away.
            image = min((v for v in images if v != "t3" and v not in here), default=None, key=lambda v: (
                times.count(v), -min((math.dist(s["at"], spot) for s in art if s["image"] == v), default=99)))
            if image:
                walls.hang("art", room, side, c, 0.62, 0.86, 1.25, image=image)


def _bare(walls, room, width, height):
    """(length to spare, side, middle) of the widest free stretch for one picture, or None."""
    best = None
    for name in "NESW":
        side = walls.side(room, name)
        for a, b in side.spans if side.wall else ():
            n = int((b - a - width - 0.2) / 0.1)
            spots = [a + width / 2 + 0.1 + 0.1 * k for k in range(n + 1)] if n >= 0 else []
            good = [c for c in spots if walls.free(room, side, c, width + 0.16, 1.25, 1.25 + height)]
            runs, run = [], []
            for c in good:
                if run and c - run[-1] > 0.11:
                    runs.append(run)
                    run = []
                run.append(c)
            for r in runs + [run]:
                if r and (best is None or r[-1] - r[0] > best[0]):
                    best = r[-1] - r[0], side, (r[0] + r[-1]) / 2
    return best


def _tiles(walls, room, side, low, high, z0, z1, image, host):
    """Tiles on a stretch of wall, cut out round its windows."""
    parts, cursor = [], low
    for a, b, sill, top in sorted(side.windows):
        a, b = max(a - 0.03, low), min(b + 0.03, high)
        if b <= low or a >= high or b <= a:
            continue
        if sill - 0.04 >= z1:
            continue
        parts.append((cursor, a, z0, z1))
        parts.append((a, b, z0, min(z1, sill - 0.04)))
        if top + 0.03 < z1:
            parts.append((a, b, top + 0.03, z1))
        cursor = b
    parts.append((cursor, high, z0, z1))
    for a, b, p, q in parts:
        if b - a > 0.02 and q - p > 0.02:
            spec = dict(type="tiles", host=host, room=room, at=[round(v, 4) for v in side.point((a + b) / 2, 0)], turn=side.turn,
                        z=round(p, 3), size=[round(b - a, 4), round(q - p, 4)], image=image,
                        # The pattern runs on over a cut: where this part starts on the wall.
                        start=[round((a - side.low) if side.turn in (0, 270) else (side.high - b), 4), round(p, 3)])
            walls.out.append(spec)


def _splash(walls, kinds):
    """Tiles between the units of a kitchen run and what hangs over them."""
    runs = {}
    for i, item in enumerate(walls.items):
        if item.get("unit") and item["unit"] != "fridge":
            found = walls.behind(item)
            if found:
                room, side = found
                c, w = _along(side, item), item["rect"][2 if side.flat else 3]
                runs.setdefault((room, side.name), []).append((c - w / 2, c + w / 2, i))
    for (room, name), rows in runs.items():
        side = walls.side(room, name)
        rows.sort()
        start, end, host = rows[0]
        for a, b, i in rows[1:] + [(99, 99, None)]:
            if a - end > 0.05:
                _tiles(walls, room, side, start, end, 0.84, 1.56, "cini-krem", host)
                start, host = a, i
            end = b


def _paint(walls, roles, kinds):
    """One wall of a room in a colour of its own; the children's room all round, low."""
    out = []
    for r, role in sorted(roles.items()):
        colour = SHADES.get(role)
        if colour is None:
            continue
        if role == "children":
            bed = next((i for i, item in enumerate(walls.items) if "child_bed" in kinds[i] and placement.room_at(walls.level, *middle(item)) == r), None)
            if bed is not None:
                out.append(dict(type="paint", host=bed, room=r, sides="NESW", color=colour, top=1.25))
            continue
        for i, item in enumerate(walls.items):
            anchor = {"master": "double_bed", "guest": "single_bed", "living": "tv_unit", "laundry": "washer"}[role]
            if anchor in kinds[i] and (found := walls.behind(item)) and found[0] == r:
                out.append(dict(type="paint", host=i, room=r, sides=found[1].name, color=colour))
                break
    return out
