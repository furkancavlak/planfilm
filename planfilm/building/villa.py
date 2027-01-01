"""The parts that reach out of the walls of a house, placed from the plan alone.

Standard library only; ``blend_exterior`` draws what this file returns. Plan metres
(+x right, +y down, the street at +y); heights are local to the storey.

* ``eaves``: over every covered part of a storey that has no storey above it, a thin slab
  reaching ``REACH`` beyond the wall, timber boards and a strip of light under it.
* ``hood``: a frame round the glazed front (and rear) of the upper storey, with a glass
  railing, a timber screen, and boards under everything that hangs over the storey below.
* ``stone``: large slabs on the front wall round the entrance and on the side wall at its
  corner, on every storey whose wall stands in the same line.
* ``canopy``: a dark blade over the front door, unless a storey or an eave shelters it.

Which of them a facade has, and in which materials, says its ``kit`` (``parts.KIT``); what
stands before the walls comes from ``fronts.py``. A part that does not fit is left out. A house with inclined walls keeps the plain flat roof.
"""

import math

from . import facades, footprint, fronts, heads, roofs

REACH = 1.6  # m, the eaves beyond the wall
RIM = 0.38  # thickness of the eaves slab
HOOD = 1.45  # how far the frame of the upper storey stands out
CANOPY = 1.6
PARAPET = 0.5  # top of the frame above the ceiling; the parapet beside it is as high
CREST = 0.85  # the stone wall ends above the parapet
SLAB = 1.2, 0.6  # of the floor before the house
STONE = 0.035  # the slabs stand out of the wall by this much
FOOT = -0.4  # the stone reaches into the ground



# ---------------------------------------------------------------- areas of rectangles

def area(keep, *shapes):
    """The rectangles (x0, y0, x1, y1) of the places where ``keep(x, y)`` holds, between the
    lines of ``shapes``."""
    xs = sorted({round(v, 6) for shape in shapes for r in shape for v in (r[0], r[2])})
    ys = sorted({round(v, 6) for shape in shapes for r in shape for v in (r[1], r[3])})
    rows = []
    for y0, y1 in zip(ys, ys[1:]):
        runs = []
        for x0, x1 in zip(xs, xs[1:]):
            if not keep((x0 + x1) / 2, (y0 + y1) / 2):
                continue
            if runs and runs[-1][1] == x0:
                runs[-1][1] = x1
            else:
                runs.append([x0, x1])
        rows.append((y0, y1, runs))
    out, below = [], {}
    for y0, y1, runs in rows:
        here = {}
        for x0, x1 in runs:
            rect = below.get((x0, x1))
            if rect and rect[3] == y0:
                rect[3] = y1
            else:
                rect = [x0, y0, x1, y1]
                out.append(rect)
            here[x0, x1] = rect
        below = here
    return [tuple(r) for r in out]


def within(rects, x, y):
    return any(a <= x <= c and b <= y <= d for a, b, c, d in rects)


def grow(rects, dx, dy=None):
    dy = dx if dy is None else dy
    return [(a - dx, b - dy, c + dx, d + dy) for a, b, c, d in rects]


def inset(rects, d, beside=()):
    """``rects`` without a border of width ``d``, except where they meet ``beside``."""
    both = [*rects, *beside]
    lines = [*rects, *grow(both, d), *grow(both, -d)]
    steps = [(i * d * 0.999, j * d * 0.999) for i in (-1, 0, 1) for j in (-1, 0, 1)]
    return area(lambda x, y: within(rects, x, y) and all(within(both, x + i, y + j) for i, j in steps), lines)


def _rings(level):
    """Outer wall faces of the covered rooms, or None when a wall is inclined."""
    outer, holes = facades.outline(level)
    if outer is None:
        return None
    rings = [outer, *holes]
    if any(min(abs(p[0] - q[0]), abs(p[1] - q[1])) > 1e-6 for r in rings for p, q in zip(r, [*r[1:], r[0]])):
        return None
    return rings


def _solid(rings):
    lines = [(min(p[0], q[0]), min(p[1], q[1]), max(p[0], q[0]), max(p[1], q[1]))
             for r in rings for p, q in zip(r, [*r[1:], r[0]])]
    return area(lambda x, y: footprint.inside(rings, x, y), lines)


# ---------------------------------------------------------------- walls and openings

class Face:
    """One straight outside wall: ``along`` is "x" or "y", ``at`` its line, ``out`` the sign of
    the way out of the house, ``holes`` its openings (start, end, sill, head, kind, index)."""

    def __init__(self, along, at, start, end, out):
        self.along, self.at, self.start, self.end, self.out = along, at, start, end, out
        self.holes = []

    def box(self, material, a, b, near, far, z0, z1):
        """A box from ``a`` to ``b`` along the wall, ``near`` to ``far`` metres in front of it."""
        p, q = sorted((self.at + self.out * near, self.at + self.out * far))
        return (material, a, p, z0, b, q, z1) if self.along == "x" else (material, p, a, z0, q, b, z1)

    def rect(self, a, b, far):
        _, x0, y0, _, x1, y1, _ = self.box("", a, b, 0.0, far, 0, 1)
        return x0, y0, x1, y1


def faces(level, rings, solid):
    out = []
    for ring in rings:
        for p, q in zip(ring, [*ring[1:], ring[0]]):
            along = "x" if abs(p[1] - q[1]) < 1e-6 else "y"
            k = 0 if along == "x" else 1
            a, b = sorted((p[k], q[k]))
            if b - a < 0.05:
                continue
            at, mid = p[1 - k], (a + b) / 2
            beyond = (mid, at + 0.02) if along == "x" else (at + 0.02, mid)
            out.append(Face(along, at, a, b, -1 if within(solid, *beyond) else 1))
    for index, o in enumerate(level.get("openings", [])):
        x1, y1, x2, y2, t = level["walls"][o["wall"]][:5]
        along = "x" if abs(y1 - y2) < 1e-6 else "y"
        length = abs(x2 - x1) + abs(y2 - y1)
        if length < 1e-6:
            continue
        u = o["offset"] / length
        x, y = x1 + (x2 - x1) * u, y1 + (y2 - y1) * u
        middle, line = (x, y) if along == "x" else (y, x)
        window = o["kind"] == "window"
        sill = o.get("sill", 0.86 if window else 0)
        head = min(sill + o.get("height", 1.38 if window else 2.18), level["height"] - 0.02)
        for face in out:
            if face.along == along and abs(face.at - line) < t / 2 + 0.12 and face.start < middle < face.end:
                half = o["width"] / 2
                face.holes.append((middle - half, middle + half, sill, head, o["kind"], index))
    for face in out:
        face.holes.sort()
    return out


def _clear(level, face, a, b, depth):
    """No open terrace of the storey lies in front of this stretch of wall."""
    x0, y0, x1, y1 = face.rect(a, b, depth)
    return not any(
        r["kind"] == "terrace" and r["rect"][0] < x1 - 0.05 and r["rect"][0] + r["rect"][2] > x0 + 0.05
        and r["rect"][1] < y1 - 0.05 and r["rect"][1] + r["rect"][3] > y0 + 0.05
        for r in level["rooms"]
    )


# ---------------------------------------------------------------- the parts

class House:
    def __init__(self, floors, entry=None, spec=None):
        spec = spec or facades.CHARACTERS["villa"]
        self.floors, self.kit = floors, spec["kit"]
        self.white, self.timber, self.dark, self.slabs = (self.kit[k] for k in ("white", "timber", "dark", "slabs"))
        self.flat, self.roof, self.rail = spec["roof"] == "flat", spec, spec.get("balustrade")
        self.tall = spec.get("glass") == "tall"
        self.garden, self.garden_stone, self.garden_pots = (spec.get(k) for k in ("garden", "garden_stone", "garden_pots"))
        self.rings = [_rings(level) for level in floors]
        self.solid = [_solid(r) if r else [] for r in self.rings]
        # What stands on each storey: the rooms above it and their open terraces.
        self.above = [
            [*self.solid[i + 1], *((x, y, x + w, y + h) for r in floors[i + 1]["rooms"] if r["kind"] == "terrace"
                                   for x, y, w, h in [r["rect"]])] if i + 1 < len(floors) else []
            for i in range(len(floors))
        ]
        self.faces = [faces(level, r, s) if r else [] for level, r, s in zip(floors, self.rings, self.solid)]
        self.door = self.front = None
        for face in self.faces[0]:
            for hole in face.holes:
                if entry is not None and hole[5] == entry and face.along == "x" and face.out > 0:
                    self.door, self.front = hole, face
        self.stone = self._stone() if self.kit["stone"] else []
        self.hoods = [self._hoods(i) if self.kit["frame"] else [] for i in range(len(floors))]
        self.run = fronts.run(self)
        self.porch = fronts.porch(self)
        self.crown = fronts.crown(self)

    def open_air(self, i, face, a, b, depth):
        """No open terrace of storey ``i`` lies in front of this stretch of wall."""
        return _clear(self.floors[i], face, a, b, depth)

    def bare(self, i):
        """The covered part of storey ``i`` without a storey above it."""
        above = grow(self.above[i], 0.05)
        found = area(lambda x, y: within(self.solid[i], x, y) and not within(above, x, y), self.solid[i], above)
        found = [r for r in found if min(r[2] - r[0], r[3] - r[1]) > 0.6]
        size = sum((c - a) * (d - b) for a, b, c, d in found)
        return found if size >= facades.LOWER_MIN_AREA else []

    def wide(self, i):
        """Whether storey ``i`` has the wide eaves in place of a parapet."""
        if not self.kit["eaves"] or not all(self.rings) or 0 < i == len(self.floors) - 1:
            return False
        core = self.bare(i)
        # A door of the storey above that opens onto this roof would have the slab across it.
        blocked = any(
            hole[2] < RIM + 0.1 and any(a < x1 and c > x0 and b < y1 and d > y0 for a, b, c, d in core)
            for face in (self.faces[i + 1] if i + 1 < len(self.floors) else []) for hole in face.holes
            for x0, y0, x1, y1 in [face.rect(hole[0], hole[1], 1.0)]
        )
        return bool(core) and not blocked

    # -- stone round the entrance

    def _stone(self):
        """[(storey, face, start, end)] of the stone; the first is the wall with the front door."""
        if not self.front:
            return []
        face, (lo, hi) = self.front, self.door[:2]
        above = [f for level in self.faces[1:] for f in level
                 if f.along == "x" and f.out > 0 and abs(f.at - face.at) < 0.35 and f.start < hi and f.end > lo]
        walls = [face, *above]

        def free(x, faces_):
            return all(not (h[0] - 0.12 < x < h[1] + 0.12) for f in faces_ for h in f.holes)

        def end(start, stop, step):
            """The nearest line past the door that cuts no window of any storey."""
            for faces_ in (walls, [face]):
                x = start
                while (stop - x) * step > 0.3:
                    if free(x, faces_):
                        return x, len(faces_) > 1 or not above
                    x += step
            return None

        if face.end - face.start <= 7.5:
            spans = [(face.start, face.end, True)]
        else:
            right, left = end(hi + 0.9, face.end, 0.1), end(lo - 0.9, face.start, -0.1)
            spans = [(face.start, right[0], right[1])] if right else []
            spans += [(left[0], face.end, left[1])] if left else []
            spans = [s for s in spans if s[1] - s[0] <= 0.6 * (face.end - face.start)]
            if not spans and left and right:
                spans = [(left[0], right[0], left[1] and right[1])]
        if not spans:
            return []
        start, stop, tall = min(spans, key=lambda s: s[1] - s[0])
        out = []
        for i, level in enumerate(self.faces):
            for f in level:
                if i and (not tall or f not in above):
                    continue
                if not i and f is not face:
                    continue
                a, b = max(start, f.start), min(stop, f.end)
                if b - a < 0.6 or any(h[0] < a < h[1] or h[0] < b < h[1] for h in f.holes):
                    continue
                out.append((i, f, a, b))
                # Round the outside corner the stone covers the whole side wall.
                for side in level:
                    if side.along != "y":
                        continue
                    for corner, way in ((a, -1), (b, 1)):
                        if (abs(side.at - corner) < 1e-3 and side.out == way and abs(side.end - f.at) < 1e-3
                                and abs(corner - (f.start if way < 0 else f.end)) < 1e-3):
                            out.append((i, side, side.start, side.end))
        return out

    def arch_cladding(self, i):
        """Slab cuts and the deep frame of a window in the feature wall."""
        out = {}
        for storey, face, a, b in self.stone:
            if storey != i:
                continue
            for lo, hi, sill, _, _, index in face.holes:
                head = heads.at(self.roof, self.floors[i]["openings"][index])
                if head and a <= lo and hi <= b:
                    out[index] = self._arch_slabs(head, face, a, lo, hi, sill, i)
        return out

    def _arch_slabs(self, head, face, a, lo, hi, sill, i):
        from . import facing

        if not self.kit["slab"]:
            return head.corners()
        wide, tall = self.kit["slab"]
        start = FOOT if not i else 0
        levels = [start - sill + k * tall for k in range(2 + math.ceil((sill + head.height - start) / tall))]
        if face.along == "x" and any(s is not face and k == i and abs(s.at - a) < 1e-3 for k, s, _, _ in self.stone):
            a -= STONE
        origin = a - (lo + hi) / 2
        cuts = [p for c in head.corners() for p in facing.courses(c, levels, wide, origin, 0.002)]
        # The outer frame's local x can run against the order in which the slabs were laid.
        if (face.along == "x") == (face.out > 0):
            cuts = [[(-x, z) for x, z in reversed(p)] for p in cuts]
        return cuts

    def _clad(self, i):
        out = []
        last = i == len(self.floors) - 1
        height = self.floors[i]["height"]
        for storey, face, a, b in self.stone:
            if storey != i:
                continue
            crest = last and i > 0 and self.flat
            low, high = FOOT if i == 0 else 0.0, height + (CREST if crest else 0.0)
            # At the corner the front slabs cover the edge of the side slabs.
            ends = [STONE if face.along == "x" and any(
                s is not face and k == i and abs(s.at - end) < 1e-3 for k, s, _, _ in self.stone) else 0.0
                for end in (a, b)]
            out += _slabs(face, a - ends[0], b + ends[1], low, high, self.slabs, self.kit["slab"])
            if crest:
                # Its ends stay 5 mm inside the parapet: two faces in one plane render black.
                out.append(face.box(self.slabs, a + 0.005, b - 0.005, -0.3, 0.0, height + 0.01, high - 0.004))
            for lo, hi, sill, head, kind, index in face.holes:
                if kind == "window" and a <= lo and hi <= b:
                    if heads.at(self.roof, self.floors[i]["openings"][index]):
                        continue
                    # A deep dark box round the window sets it into the stone.
                    out += [face.box(self.dark, lo - 0.05, lo, -0.02, 0.14, sill - 0.05, head + 0.05),
                            face.box(self.dark, hi, hi + 0.05, -0.02, 0.14, sill - 0.05, head + 0.05),
                            face.box(self.dark, lo, hi, -0.02, 0.14, head, head + 0.05),
                            face.box(self.dark, lo, hi, -0.02, 0.14, sill - 0.05, sill)]
        return out

    # -- the frame of the upper storey

    def _hoods(self, i):
        """[(face, start, end)] of the frames on the top storey of a house with more than one."""
        if i == 0 or i != len(self.floors) - 1 or not all(self.rings):
            return []
        out = []
        for face in self.faces[i]:
            if face.along != "x":
                continue
            start, stop = face.start, face.end
            for k, f, a, b in self.stone:
                if k == i and f is face:
                    # The longer rest of the wall beside the stone.
                    start, stop = max(((start, a), (b, stop)), key=lambda s: s[1] - s[0])
            glass = [h for h in face.holes if h[4] == "window" and start <= h[0] and h[1] <= stop]
            if any(h[0] < x < h[1] for h in face.holes for x in (start, stop)):
                continue
            wide = sum(h[1] - h[0] for h in glass if h[3] - h[2] > 1.0)
            if stop - start < 3.0 or wide < 0.3 * (stop - start) or not self.open_air(i, face, start, stop, HOOD + 0.3):
                continue
            if self._under(i, start, stop) > -0.06:
                continue  # the glass of the storey below reaches its ceiling
            # Nothing of the house itself stands in the frame.
            x0, y0, x1, y1 = face.rect(start + 0.05, stop - 0.05, HOOD)
            y0, y1 = (y0 + 0.02, y1) if face.out > 0 else (y0, y1 - 0.02)
            if any(a < x1 and c > x0 and b < y1 and d > y0 for a, b, c, d in self.solid[i]):
                continue
            out.append((face, start, stop))
        return out

    def _under(self, i, x0, x1):
        """How far the frame may hang below the floor of storey ``i``: it stays over the glass."""
        height = self.floors[i - 1]["height"]
        heads = [h[3] for f in self.faces[i - 1] if f.along == "x" for h in f.holes if h[0] < x1 and h[1] > x0]
        return max(-0.28, max(heads, default=0.0) - height + 0.05)

    def _frame(self, i, face, a, b):
        height, out = self.floors[i]["height"], []
        low = self._under(i, a, b)
        top0, top1 = height + 0.1, height + PARAPET
        ends = []
        for side, edge in ((1, a), (-1, b)):
            gap = min([side * ((h[0] if side > 0 else h[1]) - edge) for h in face.holes
                       if a <= h[0] and h[1] <= b], default=1.0)
            ends.append(min(0.3, max(0.12, gap - 0.04)))
        out += [face.box(self.white, a, b, 0.0, HOOD, low, 0.02), face.box(self.white, a, b, 0.0, HOOD, top0, top1),
                face.box(self.white, a, a + ends[0], 0.0, HOOD, 0.02, top0),
                face.box(self.white, b - ends[1], b, 0.0, HOOD, 0.02, top0)]
        inner = a + ends[0], b - ends[1]
        ceiling = face.rect(*inner, HOOD - 0.1)
        out += fronts.boards([ceiling], top0 - 0.025, self.timber)
        out.append(face.box("light", inner[0] + 0.05, inner[1] - 0.05, 0.1, 0.13, top0 - 0.034, top0 - 0.024))
        if any(h[2] < 0.6 for h in face.holes if a <= h[0] and h[1] <= b):
            out += [face.box("glass", *inner, HOOD - 0.13, HOOD - 0.115, 0.05, 1.08),
                    face.box(self.dark, *inner, HOOD - 0.16, HOOD - 0.085, 0.02, 0.09)]
        if b - a >= 6:
            # The screen stands on the side of the entrance.
            width = min(2.2, max(1.0, 0.2 * (b - a)))
            door = (self.door[0] + self.door[1]) / 2 if self.door else b
            first = inner[1] - width if door > (a + b) / 2 else inner[0]
            count = int(width / 0.135)
            out += [face.box(self.timber, first + (k + 0.3) * width / count, first + (k + 0.3) * width / count + 0.05,
                             HOOD - 0.4, HOOD - 0.26, 0.02, top0 - 0.03) for k in range(count)]
        return out

    def _overhang(self, i):
        """Timber under everything of storey ``i`` that hangs over the open."""
        if i == 0 or not self.solid[i] or not self.solid[i - 1]:
            return []
        below, out = self.solid[i - 1], []
        terraces = [(x, y, x + w, y + d) for r in self.floors[i - 1]["rooms"] if r["kind"] == "terrace"
                    for x, y, w, d in [r["rect"]]]
        frames = [(f.rect(a, b, HOOD), self._under(i, a, b)) for f, a, b in self.hoods[i]]
        for (frame, low), (face, a, b) in zip(frames, self.hoods[i]):
            # The slab under the frame runs back to the wall below.
            shade = grow([frame], 0, 4)
            back = area(lambda x, y: within(self.solid[i], x, y) and within(shade, x, y)
                        and not within(below, x, y) and not within(terraces, x, y),
                        self.solid[i], shade, below, terraces)
            back = [r for r in back if (r[3] > face.at - 0.01 if face.out > 0 else r[1] < face.at + 0.01)]
            out += [(self.white, r[0], r[1], low, r[2], r[3], -0.01) for r in back]
            under = area(lambda x, y: within([frame, *back], x, y) and not within(below, x, y)
                         and not within(terraces, x, y), [frame], back, below, terraces)
            timber = inset(under, 0.1, below)
            out += fronts.boards(timber, low - 0.025, self.timber)
            for wall in self.faces[i - 1]:
                if wall.along == "x" and wall.out == face.out:
                    out += _strips(wall, timber, 0.1, low - 0.034)
        slabs = [f for f, _ in frames]
        rest = area(lambda x, y: within(self.solid[i], x, y) and not within(below, x, y)
                    and not within(terraces, x, y) and not within(grow(slabs, 0, 4), x, y),
                    self.solid[i], below, terraces, grow(slabs, 0, 4))
        rest = [r for r in rest if min(r[2] - r[0], r[3] - r[1]) > 0.15]
        return out + fronts.boards(rest, -0.045, self.timber)

    # -- eaves

    def _spread(self, i):
        """The eaves slab of storey ``i``: (whole area, part over the rooms)."""
        core = self.bare(i)
        above = self.above[i]
        taken = [f.rect(a, b, HOOD) for f, a, b in (self.hoods[i + 1] if above else [])]
        # A door or a low window of the storey above keeps its view.
        for face in self.faces[i + 1] if above else []:
            taken += [face.rect(h[0] - 0.15, h[1] + 0.15, REACH + 0.01) for h in face.holes if h[2] < RIM + 0.1]
        cross = [*grow(above, REACH, 0), *grow(above, 0, REACH)]
        straight = [*grow(core, REACH, 0), *grow(core, 0, REACH)]
        every = grow(core, REACH)

        def keep(x, y):
            if within(core, x, y):
                return True
            return (within(every, x, y) and not within(above, x, y) and not within(taken, x, y)
                    and (within(straight, x, y) or not within(cross, x, y)))

        whole = area(keep, core, above, taken, cross, straight, every)
        # No splinters: a strip narrower than a hand is no roof.
        return [r for r in whole if min(r[2] - r[0], r[3] - r[1]) > 0.15], core

    def eaves(self, i):
        """(slab boxes, boxes under it) of storey ``i``; empty lists when it has none."""
        if not self.wide(i):
            return [], []
        z = self.floors[i]["height"]
        whole, core = self._spread(i)
        rim = area(lambda x, y: within(whole, x, y) and not within(inset(core, 0.3), x, y), whole, inset(core, 0.3))
        slab = [(self.white, a, b, z, c, d, z + RIM) for a, b, c, d in rim]
        slab += [("fx_gravel", a, b, z, c, d, z + 0.14) for a, b, c, d in inset(core, 0.3)]
        solid = self.solid[i]
        beside = [*solid, *self.above[i]]
        outside = area(lambda x, y: within(whole, x, y) and not within(beside, x, y), whole, beside)
        timber = inset(outside, 0.12, beside)
        under = fronts.boards(timber, z - 0.025, self.timber)
        for face in self.faces[i]:
            under += _strips(face, timber, 0.1, z - 0.034)
            if face.along == "x" and face.out > 0:
                under += _strips(face, timber, REACH - 0.24, z - 0.034)
        return slab, under

    # -- the blade over the door

    def _canopy(self):
        """(face, start, end, underside), or None when the door is sheltered already."""
        if not self.front or not self.kit["canopy"] or self.porch:
            return None
        if not self.flat and len(self.floors) == 1 and self.roof["overhang"] > 0.7:
            return None  # the eaves shelter the door
        face, (lo, hi, _, head) = self.front, self.door[:4]
        a, b = lo - 1.4, hi + 1.4
        for k, f, start, stop in self.stone:
            if k == 0 and f is face and stop - start <= 7:
                a, b = start, stop
        a, b = max(a, face.start), min(b, face.end)
        z = self.floors[0]["height"] - 0.26
        if z < head + 0.08 or any(h[3] > z - 0.02 and h[0] < b and h[1] > a for h in face.holes):
            z = max([head, *(h[3] for h in face.holes if h[0] < b and h[1] > a)]) + 0.08
        spot = (lo + hi) / 2, face.at + 0.6
        above = self.solid[1] if len(self.floors) > 1 else []
        if self.run and self.run[0] is face and self.run[1] < spot[0] < self.run[2]:
            return None
        if within(above, *spot) or (self.wide(0) and within(self._spread(0)[0], *spot)):
            return None
        if len(self.floors) > 1:
            if any(within([f.rect(p, q, HOOD)], *spot) for f, p, q in self.hoods[1]):
                return None
            for f, p, q in self.hoods[1]:
                if f.out > 0 and abs(f.at - face.at) < HOOD:  # beside the frame, never through it
                    a, b = (max(a, q), b) if q <= lo else (a, min(b, p)) if p >= hi else (a, b)
        if not self.open_air(0, face, a, b, CANOPY) or b - a < hi - lo + 0.2:
            return None
        # A low window of the storey above keeps its foot free.
        top = z + 0.12 - self.floors[0]["height"]
        if len(self.floors) > 1 and any(
            h[2] < top + 0.02 and h[0] < b and h[1] > a for f in self.faces[1] if f.along == "x" and f.out > 0
            and abs(f.at - face.at) < 0.35 for h in f.holes
        ):
            return None
        return face, a, b, z

    def front_parts(self, i):
        """Boxes fitted to the walls of storey ``i`` after the roof."""
        out = self._clad(i) + self._overhang(i)
        for face, a, b in self.hoods[i]:
            out += self._frame(i, face, a, b)
        blade = self._canopy() if i == 0 else None
        if blade:
            face, a, b, z = blade
            out.append(face.box(self.dark, a, b, 0.0, CANOPY, z, z + 0.12))
            timber = [face.rect(a + 0.05, b - 0.05, CANOPY - 0.06)]
            out += fronts.boards(timber, z - 0.025, self.timber) + _strips(face, timber, 0.12, z - 0.034)
        out += fronts.slats(self, i) if self.kit["slats"] else []
        out += fronts.trims(self, i) if self.kit["trim"] else []
        out += fronts.rails(self, i, self.rail) if self.tall else []
        return [p for p in out if min(p[4] - p[1], p[5] - p[2], p[6] - p[3]) > 1e-4]

    def shapes(self, i):
        """Boxes and shapes (``fronts.py``) of what stands before the ground floor."""
        return fronts.along_front(self) if i == 0 else []

    def _eave_volumes(self):
        """The overhang of a pitched roof over the storey that carries it."""
        reach, z = self.roof["overhang"], sum(level["height"] for level in self.floors)
        if reach < 0.8:
            return []
        drop = reach * math.tan(math.radians(self.roof["pitch"]))
        return [(a, b, z - drop - 0.05, c, d, z + self.roof["thickness"]) for a, b, c, d in grow(self.solid[-1], reach)]

    def front_roof(self):
        """The gable on the front as a ``roofs.Roof`` over the top storey, or None."""
        if not self.crown:
            return None
        x0, y0, x1, y1 = self.crown
        sp = self.roof
        roof = roofs.gable([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], (), overhang=min(sp["overhang"], 0.45),
                           pitch=sp["pitch"], base_height=self.floors[-1]["height"], thickness=sp["thickness"], ridge=(0, 1))
        return roof if roof.ok else None

    def volumes(self):
        """Coarse solids (x0, y0, z0, x1, y1, z1) above the ground, for cameras and tall plants."""
        out, base = fronts.front_volumes(self), 0.0
        if not self.flat and all(self.rings):
            out += self._eave_volumes()
        if self.crown:
            x0, y0, x1, y1 = self.crown
            top = sum(level["height"] for level in self.floors)
            out.append((x0, y0, top, x1, y1, top + (x1 - x0) / 2 * math.tan(math.radians(self.roof["pitch"]))))
        for i, level in enumerate(self.floors):
            z = base + level["height"]
            if self.wide(i):
                out += [(a, b, z - 0.05, c, d, z + RIM) for a, b, c, d in self._spread(i)[0]]
            for face, a, b in self.hoods[i]:
                x0, y0, x1, y1 = face.rect(a, b, HOOD)
                out.append((x0, y0, base - 0.3, x1, y1, z + PARAPET))
            blade = self._canopy() if i == 0 else None
            if blade:
                x0, y0, x1, y1 = blade[0].rect(blade[1], blade[2], CANOPY)
                out.append((x0, y0, blade[3] - 0.05, x1, y1, blade[3] + 0.12))
            base = z
        return out


def _strips(face, rects, off, z):
    """A strip of light ``off`` metres in front of the wall wherever the boards are."""
    out = []
    for r in rects:
        k = 0 if face.along == "x" else 1
        a, b = max(face.start, r[k]) + 0.1, min(face.end, r[k + 2]) - 0.1
        line = face.at + face.out * off
        if b - a > 0.8 and r[1 - k] - 0.01 <= line <= r[3 - k] + 0.01:
            out.append(face.box("light", a, b, off, off + 0.03, z, z + 0.01))
    return out


def _slabs(face, a, b, low, high, material, size):
    """Stone slabs in half bond over a wall, cut round its openings; one sheet without a size."""
    wide, tall = size or (2 * (b - a), high - low)
    cuts = [h[:4] for h in face.holes]
    out, z, row = [], low, 0
    while z < high - 0.01:
        top = min(high, z + tall)
        x = a - (wide / 2 if row % 2 else 0.0)
        while x < b - 0.01:
            pieces = [(max(x, a) + 0.002, z + 0.002, min(x + wide, b) - 0.002, top - 0.002)]
            for lo, hi, sill, head in cuts:
                rest = []
                for p, q, r, s in pieces:
                    u, v, m, n = max(p, lo), max(q, sill if sill > 0.02 else low), min(r, hi), min(s, head)
                    if u >= m or v >= n:
                        rest.append((p, q, r, s))
                    else:
                        rest += [(p, q, u, s), (m, q, r, s), (u, q, m, v), (u, n, m, s)]
                pieces = [c for c in rest if c[2] - c[0] > 0.01 and c[3] - c[1] > 0.01]
            out += [face.box(material, p, r, 0.0, STONE, q, s) for p, q, r, s in pieces]
            x += wide
        z, row = z + tall, row + 1
    return out


def house(plan):
    """The parts of a plan's house, or None when its facade has none of them."""
    spec = facades.character((plan or {}).get("look"))
    if not spec or not spec.get("kit") or not plan.get("floors"):
        return None
    return House(plan["floors"], (plan.get("tour") or {}).get("entry"), spec)
