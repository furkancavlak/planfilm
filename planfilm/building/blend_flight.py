"""The pieces of a staged build in the air: bricks from their pallets, beams and roof panels.

``flight`` says where they wait, where they go and when; ``blend_laying`` moves them, one
point per piece. Runs inside Blender.
"""

import math
import random

import bmesh
import bpy
from mathutils import Matrix, Vector

from planfilm.materials.blend import blend_cladding
from planfilm.shared.blend import Shape

from . import blend_laying, flight, site_pieces, staging

BRICK = 0.2, 0.1  # length and height of a brick, with its joint
JOINT = 0.011
PROUD = 0.004  # the bricks stand this far out of the wall they hide
DECK = 0.145  # height of a pallet
FULL = 5, 8, 8  # bricks along, across and up a full pallet


class Yard:
    """The stands round the house. ``ground`` is the height of the earth they lie on."""

    def __init__(self, model, places, ground):
        self.model, self.ground = model, ground
        self.places = places
        self.tile = None

    def pallets(self, name, pieces, start, end, piece, size, count=FULL, scale=None):
        """Pallets with a stack that shrinks as its pieces leave: ``pieces`` holds the moments
        they leave every stand. ``size`` is the room one piece takes in the stack; a ``piece``
        of its own size gets ``scale`` 1."""
        pick, model = random.Random(3), self.model
        w, d, h = size
        blend_cladding.ensure(model, "fx_pale_timber")
        spots, leave = [], []
        for k, (x, y, turn) in enumerate(self.places):
            gone = sorted(pieces.get(k, ()))
            if not gone:
                continue
            place = Matrix.Translation((x, y, self.ground)) @ Matrix.Rotation(turn, 4, "Z")
            model.datum = place
            made = []
            for u in (-0.42, 0.0, 0.42):
                made.append(model.box(u, 0, 0, 0.1, 0.92, 0.1, "fx_pale_timber", 0.004))
            for v in range(6):
                made.append(model.box(0, -0.4 + 0.16 * v, 0.1, 1.12, 0.11, 0.022, "fx_pale_timber", 0.003))
            for obj in made:
                _window(obj, start, end)
            along, across, layers = count
            total = along * across * layers
            for n in range(total):
                level, rest = divmod(n, along * across)
                i, j = divmod(rest, across)
                low = 0.5 if scale is None else 0.0
                spot = place @ Vector(((i - (along - 1) / 2) * (w + 0.012), (j - (across - 1) / 2) * (d + 0.01) - (0.5 - low) * d,
                                       DECK - 0.02 + (level + low) * h))
                spots.append((spot, (0, 0, turn + pick.gauss(0, 0.015)), scale or (w, d, h - 0.003), 0, 0.0, (0, 0, 0)))
                # The last brick of the stack goes first.
                leave.append(gone[min(len(gone) - 1, round((total - 1 - n) / total * len(gone)))])
        model.datum = Matrix.Identity(4)
        if spots:
            obj = blend_laying.scatter(model, name, [piece], spots)
            blend_laying.set_frames(obj, [start - 20.0] * len(spots), leave)
            _window(obj, start, end)  # two stacks on one place would show black

    def throw(self, obj, landing, top, longest, seed=7, turns=1.0, leave=None, pivots=None, first=None, across=None, above=None):
        """Send the pieces of ``obj`` from the stands; each rests at its ``landing``.

        ``across`` holds the lengths of beams that come in along their own line instead, from
        the left and the right by turns. ``above`` lets the pieces down from that many metres,
        as a crane does. Returns the moments the pieces leave every stand."""
        pick = random.Random(seed)
        ends = pivots or [tuple(v.co) for v in obj.data.vertices]
        z0 = obj.location.z
        come, rise, spin, start, time, left = [], [], [], [], [], {}
        order = sorted(range(len(ends)), key=lambda n: landing[n])
        height = dict(zip(order, (1 - k / max(1, len(order)) for k in range(len(order)))))
        for n, (x, y, z) in enumerate(ends):
            z += z0
            if across:
                k, side = 0, -1 if n % 2 else 1
                begin, up = (x + side * (across[n] + 5.0), y + pick.uniform(-1.5, 0.5), z + pick.uniform(0.6, 1.8)), 1.2
            elif above:
                k, up = 0, 0.2
                begin = (x + pick.uniform(-0.6, 0.6), y + pick.uniform(-0.6, 0.6), z + above * pick.uniform(0.85, 1.15))
            elif self.places:
                k = flight.source(self.places, x, y, pick)
                px, py, turn = self.places[k]
                a, b = pick.uniform(-0.4, 0.4), pick.uniform(-0.35, 0.35)
                c, s = math.cos(turn), math.sin(turn)
                begin = (px + a * c - b * s, py + a * s + b * c, self.ground + DECK + 0.75 * height[n])
                up = flight.lift(begin, (x, y, z), top)
            else:  # no room beside the house: from above
                k, begin, up = 0, (x, y, z + 2.4), 0.4
            far = math.dist(begin[:2], (x, y))
            took = min(longest, 7.0 + 0.9 * far) * pick.uniform(0.92, 1.08)
            go = landing[n] - took
            if first is not None and go < first:
                go = first + pick.uniform(0, 1.0)
                took = max(3.0, landing[n] - go)
            come.append((begin[0] - x, begin[1] - y, begin[2] - z))
            rise.append(up)
            spin.append(tuple(
                turns * share * pick.choice((-1, 1)) * pick.uniform(0.6, 1.0) * math.pi
                for share in ((0.08, 0.35, 1.0) if across else (1.0, 0.35, 0.7))))
            start.append(go)
            time.append(took)
            left.setdefault(k, []).append(go)
        blend_laying.send(obj, start, time, come, rise, spin, leave, pivots)
        return left


def _window(obj, start, end):
    """Seen from ``start`` up to ``end`` only."""
    for frame, hidden in site_pieces.visibility(start, end):
        obj.hide_render = hidden
        obj.keyframe_insert(data_path="hide_render", frame=frame)


def supplies(yard, places, clock, slate):
    """One mesh per piece or change of size, sharing the roof's own tile mesh."""
    model = yard.model
    model.collection("09 | Building plot")
    times = site_pieces.windows(clock)

    def material(key):
        return model.materials[blend_cladding.ensure(model, key)]

    def show(obj, window):
        _window(obj, *window)
        for t, hidden in site_pieces.visibility(*window):
            obj.hide_viewport = hidden
            obj.keyframe_insert(data_path="hide_viewport", frame=t)

    wood, steel = material("fx_pale_timber"), material("fx_metal@a6afb3")
    for p in places:
        matrix = Matrix.Translation((p.x, -p.y, yard.ground)) @ Matrix.Rotation(-p.angle, 4, "Z")
        shape = Shape()
        if p.kind == "scaffold":
            site_pieces.scaffold(shape, len(clock["levels"]), steel, wood, material("fx_dark_metal"))
        elif p.kind == "timber":
            site_pieces.timber(shape, wood, material("fx_old_oak"))
        elif p.kind == "sand":
            site_pieces.shovel(shape, steel, wood)
            for i, window in enumerate(times["sand"]):
                heap = Shape()
                site_pieces.heap(heap, i, model.materials["plot_sand"])
                show(heap.build("Site sand", model.group, matrix), window)
        elif p.kind == "tiles":
            if yard.tile is None:
                continue
            site_pieces.pallet(shape, wood)
            for i, window in enumerate(times["tiles"]):
                spots = [(pos, (0, 0, 0), (1, 1, 1), 0, 0, (0, 0, 0)) for pos in site_pieces.tiles(i, slate)]
                obj = blend_laying.scatter(model, "Site tiles", [_store_piece(yard.tile)], spots)
                obj.matrix_world = matrix
                show(obj, window)
        show(shape.build("Site " + p.kind, model.group, matrix, bevel=0.002), times["whole"])


# ---------------------------------------------------------------- walls


def _brick(model):
    """A brick with two strips of mortar that close its joints just behind either face."""
    blend_cladding.ensure(model, "fx_mortar")
    points, faces = blend_laying._cube()
    strips = [(x * 1.075, side * 0.43 + y * 0.07, z * 1.15) for side in (-1, 1) for x, y, z in points]
    piece = blend_laying._piece(model, "fx_laid_brick", points + strips,
                                [tuple(i + k for i in f) for k in (0, 8, 16) for f in faces], smooth=False)
    piece.data.materials.append(model.materials["fx_mortar"])
    for face in piece.data.polygons[6:]:
        face.material_index = 1
    return piece


def walls(yard, level, name, first, last, stacked, plaster, height, base, bounds, above):
    """The masonry of one storey, brick by brick, until the plaster hides it.

    The pallets stand there over the frames ``stacked``; no brick moves before they do.
    ``height`` is that of the whole house, ``above`` the height the flights have to clear."""
    model, pick = yard.model, random.Random(5)
    found = flight.bricks(level, *BRICK, base=0.0 if base else -0.1)
    if not found:
        return None
    beam = blend_laying._piece(model, blend_cladding.ensure(model, "fx_concrete"), *blend_laying._cube(), smooth=False)
    spots, leave = [], []
    for b in found:
        deep = b.depth + 2 * PROUD + pick.uniform(-0.0025, 0.0025)
        turn = (pick.gauss(0, 0.003), pick.gauss(0, 0.003), b.angle + pick.gauss(0, 0.004))
        spots.append(((b.x, b.y, b.z), turn, (max(0.008, b.width - JOINT), deep, max(0.006, b.height - JOINT)),
                      1 if b.lintel else 0, 0.0, (0, 0, 1)))
        # A close shot shows the time between two frames too: no waiting for the next one.
        leave.append(staging.when((base + b.z + 0.6) / (height + 1.2), *plaster))
    model.collection("02 | Structure & joinery")
    obj = blend_laying.scatter(model, name, [_brick(model), beam], spots)
    obj.location.z += base
    first = max(first, stacked[0])
    window = last - first
    landing = flight.landings(found, bounds, first + 0.2 * window, last - 0.5)
    left = yard.throw(obj, landing, above, min(15.0, 0.42 * window), leave=leave, first=first)
    yard.pallets(name + " | pallets", left, *stacked, _brick(model), (0.2, 0.1, 0.075))
    return obj


# ---------------------------------------------------------------- roof


def _parts(whole):
    """The faces of every loose part."""
    cells, seen = {}, set()
    for first in whole.faces:
        if first in seen:
            continue
        part, queue = [], [first]
        seen.add(first)
        while queue:
            face = queue.pop()
            part.append(face)
            for vert in face.verts:
                for other in vert.link_faces:
                    if other not in seen:
                        seen.add(other)
                        queue.append(other)
        cells[len(cells)] = part
    return cells


def _grid(whole, size):
    """The faces in every square of a plan grid, after cutting the mesh along its lines."""
    lo = [min(v.co[k] for v in whole.verts) for k in (0, 1)]
    hi = [max(v.co[k] for v in whole.verts) for k in (0, 1)]
    counts = [max(1, round((b - a) / s)) for a, b, s in zip(lo, hi, size)]
    lines = [[a + (b - a) * i / n for i in range(1, n)] for a, b, n in zip(lo, hi, counts)]
    for axis in (0, 1):
        normal = Vector((axis == 0, axis == 1, 0))
        for at in lines[axis]:
            bmesh.ops.bisect_plane(whole, geom=whole.verts[:] + whole.edges[:] + whole.faces[:],
                                   plane_co=normal * at, plane_no=normal, dist=1e-5)
    cells = {}
    for face in whole.faces:
        c = face.calc_center_median()
        key = tuple(sum(c[axis] > at for at in lines[axis]) for axis in (0, 1))
        cells.setdefault(key, []).append(face)
    return cells


def cut(obj, size):
    """The mesh of ``obj`` cut into closed pieces of about ``size`` metres on a plan grid.

    Without a ``size`` every loose part is a piece. Their coordinates stay those of the whole
    object, so its materials run on."""
    whole = bmesh.new()
    whole.from_mesh(obj.data)
    cells = _parts(whole) if size is None else _grid(whole, size)
    pieces = []
    for key in sorted(cells):
        part = bmesh.new()
        verts = {}
        for face in cells[key]:
            corners = [verts.get(v) or verts.setdefault(v, part.verts.new(v.co)) for v in face.verts]
            try:
                new = part.faces.new(corners)
            except ValueError:
                continue
            new.material_index, new.smooth = face.material_index, face.smooth
        part.normal_update()
        bmesh.ops.holes_fill(part, edges=[e for e in part.edges if e.is_boundary], sides=0)
        mesh = bpy.data.meshes.new(f"{obj.name} piece")
        part.to_mesh(mesh)
        part.free()
        for mat in obj.data.materials:
            mesh.materials.append(mat)
        points = [v.co for v in mesh.vertices]
        middle = tuple((min(p[k] for p in points) + max(p[k] for p in points)) / 2 for k in range(3))
        pieces.append((mesh, middle))
    whole.free()
    return pieces


def sheets(yard, left, material, start, end):
    """Stacks of roof panels on the pallets, for the moments ``left`` they leave every stand."""
    name = blend_cladding.ensure(yard.model, material) if material.startswith("fx_") else material
    yard.model.collection("08 | Eaves")
    piece = blend_laying._piece(yard.model, name, *blend_laying._cube(), smooth=False)
    yard.pallets("Roof panels | pallets", left, start, end, piece, (1.5, 1.05, 0.1), (1, 1, 6))


def panels(yard, obj, size, land, end, top, longest=14.0, under=None, turns=1.0, first=None, seed=11, above=None):
    """Bring ``obj`` in as pieces; ``land(x, y, z)`` says when each rests. From ``end`` on it is
    whole. ``under`` is a material for the lower side, seen while a panel turns in the air.
    Returns the moments the pieces leave every stand."""
    model, pieces, spots, pivots, landing = yard.model, [], [], [], []
    for mesh, middle in cut(obj, size):
        if under:
            mesh.materials.append(model.materials[blend_cladding.ensure(model, under)])
            for face in mesh.polygons:
                if face.normal.z < -0.5:
                    face.material_index = len(mesh.materials) - 1
        piece = bpy.data.objects.new(mesh.name, mesh)
        spots.append(((0, 0, 0), (0, 0, 0), (1, 1, 1), len(pieces), 0.0, (0, 0, 1)))
        pieces.append(piece)
        pivots.append(middle)
        landing.append(min(end - 0.5, land(*(m + p for m, p in zip(middle, obj.location)))))
    made = blend_laying.scatter(model, obj.name + " | in pieces", pieces, spots)
    made.location = obj.location
    left = yard.throw(made, landing, top, longest, seed=seed, turns=turns, leave=[float(end)] * len(spots), pivots=pivots, first=first, above=above)
    obj.hide_render = True
    obj.keyframe_insert(data_path="hide_render", frame=end - 1)
    obj.hide_render = False
    obj.keyframe_insert(data_path="hide_render", frame=end)
    return left


def _spans(rings, y):
    """Where the line at depth ``y`` runs inside the rings (even-odd), plan metres."""
    found = sorted(
        p + (y - q) * (u - p) / (v - q)
        for ring in rings for (p, q), (u, v) in zip(ring, ring[1:] + ring[:1]) if (q > y) != (v > y)
    )
    return list(zip(found[::2], found[1::2]))


def beams(yard, rings, z, land, end, first, top, apart=0.75):
    """Timber beams across the house, laid from the rear before the panels, gone with ``end``."""
    model = yard.model
    beam = blend_laying._piece(model, "fx_pale_timber", *blend_laying._cube(), smooth=False)
    low, high = min(y for r in rings for _, y in r), max(y for r in rings for _, y in r)
    count = max(2, round((high - low) / apart))
    spots, landing = [], []
    for k in range(count + 1):
        y = low + 0.12 + (high - low - 0.24) * k / count
        for a, b in _spans(rings, y):
            parts = max(1, math.ceil((b - a) / 6.0))
            for i in range(parts):
                w = (b - a - 0.1) / parts
                x = a + 0.05 + w * (i + 0.5)
                spots.append(((x, -y, z), (0, 0, 0), (w - 0.004, 0.09, 0.19), 0, 0.0, (0, 0, 1)))
                landing.append(land(x, -y, z) + 1.2 * i)
    if not spots:
        return None
    model.collection("08 | Eaves")
    obj = blend_laying.scatter(model, "Roof beams", [beam], spots)
    yard.throw(obj, landing, top, 13.0, seed=13, turns=0.3, leave=[float(end)] * len(spots), first=first,
               across=[size[0] for _, _, size, *_ in spots])
    return obj


def cover(yard, obj, first, last, top, longest=12.0, stacked=None):
    """The rafters, tiles, metal sheets or facing stones of ``obj``, each by its own turn.

    Tiles wait on pallets over the frames ``stacked``."""
    waves = blend_laying._values(obj, "wave")
    long = max(v for spot in obj.data.attributes["size"].data for v in spot.vector) > 1.5
    landing = [first + longest * 0.6 + float(w) * max(1.0, last - first - longest * 0.6) for w in waves]
    left = yard.throw(obj, landing, top, longest, seed=19, turns=0.3 if long else 0.8, first=first)
    if stacked and obj.name.split(".")[0].endswith(" tiles") and not long:
        if obj.name.startswith("Roof main"):
            yard.tile = obj
        yard.model.collection("08 | Eaves")
        tile = _store_piece(obj)
        yard.pallets(obj.name + " | pallets", left, *stacked, tile, (0.22, 0.43, 0.1), (5, 2, 7), (1, 1, 1))
    return left


def _store_piece(obj):
    """A copy of the first piece of a laid object, to be stacked."""
    first = sorted(blend_laying._store(obj).objects, key=lambda o: o.name)[0]
    return bpy.data.objects.new(first.name, first.data)
