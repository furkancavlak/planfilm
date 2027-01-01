"""Real roof tiles, facing stones and bricks, each one a piece that can be laid on its frame.

``laying`` says where they go. Here one point carries one piece, and a small node group
puts the piece on it: thousands of them cost little memory, and the build can bring every
single one in on its own frame. Runs inside Blender.
"""

import math
import random

import bpy
import numpy as np
from mathutils import Matrix, Vector

from planfilm.materials.blend import blend_cladding

from . import laying

SETTLE = 6.0  # frames a piece takes to come to rest
DROP = 0.7  # m, the last of a flight comes straight down from here
# The part of the roof's time each layer has.
TURNS = {" timbers": (0.0, 0.5), " tiles": (0.36, 0.96), " ridge": (0.8, 1.0)}


# ---------------------------------------------------------------- pieces on points


def scatter(model, name, pieces, spots):
    """One object that shows ``pieces[kind]`` at every spot.

    A spot is ``(position, rotation, size, kind, wave, come from)``: ``wave`` (0..1) is its
    turn when the build lays it, ``come from`` the offset it arrives over.
    """
    store = bpy.data.collections.new(name + " | pieces")
    for k, piece in enumerate(pieces):
        piece.name = f"{store.name} {k:04}"  # the nodes pick a piece by its place in the alphabet
        for home in list(piece.users_collection):
            home.objects.unlink(piece)
        store.objects.link(piece)
    where, turn, size, kind, wave, come = zip(*spots)
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(spots))
    mesh.vertices.foreach_set("co", np.asarray(where, np.float32).ravel())
    for key, data in (("turn", turn), ("size", size), ("come", come)):
        mesh.attributes.new(key, "FLOAT_VECTOR", "POINT").data.foreach_set("vector", np.asarray(data, np.float32).ravel())
    for key, data in (("kind", kind), ("id", range(len(spots)))):
        mesh.attributes.new(key, "INT", "POINT").data.foreach_set("value", np.asarray(data, np.int32))
    mesh.attributes.new("wave", "FLOAT", "POINT").data.foreach_set("value", np.asarray(wave, np.float32))
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj["planfilm_laid"] = 1
    model.group.objects.link(obj)
    _nodes(obj, store)
    return obj


def lay(obj, start, end, tilt=(0.0, 0.0, 0.0)):
    """Bring the pieces in one by one: the first at ``start``, the last at rest by ``end``."""
    wave = _values(obj, "wave")
    set_frames(obj, start + wave * max(1.0, end - start - SETTLE), tilt=tilt)


def set_frames(obj, arrive, leave=None, tilt=(0.0, 0.0, 0.0)):
    """Every piece's own frame of arrival and, for masonry behind plaster, of leaving."""
    for key, data in (("arrive", arrive), ("leave", leave)):
        if data is not None:
            obj.data.attributes.new(key, "FLOAT", "POINT").data.foreach_set("value", np.asarray(data, np.float32))
    _nodes(obj, _store(obj), timed=True, leaves=leave is not None, tilt=tilt)


def _values(obj, key):
    out = np.empty(len(obj.data.vertices), np.float32)
    obj.data.attributes[key].data.foreach_get("value", out)
    return out


def send(obj, arrive, flight, come, rise, spin, leave=None, pivot=None):
    """Every piece flies in along its own arc and rests from ``arrive + flight`` on.

    ``come`` is where it starts, seen from its place, ``rise`` how far it is thrown above
    that start, ``spin`` how far it still has to turn. ``pivot`` is the middle of a piece
    whose mesh does not lie round its origin."""
    for key, data in (("arrive", arrive), ("flight", flight), ("rise", rise), ("leave", leave)):
        if data is not None:
            layer = obj.data.attributes.get(key) or obj.data.attributes.new(key, "FLOAT", "POINT")
            layer.data.foreach_set("value", np.asarray(data, np.float32))
    for key, data in (("come", come), ("spin", spin), ("pivot", pivot)):
        if data is not None:
            layer = obj.data.attributes.get(key) or obj.data.attributes.new(key, "FLOAT_VECTOR", "POINT")
            layer.data.foreach_set("vector", np.asarray(data, np.float32).ravel())
    _nodes(obj, _store(obj), timed=True, leaves=leave is not None, arc=True, pivot=pivot is not None)


def _store(obj):
    nodes = obj.modifiers[0].node_group.nodes
    return next(n for n in nodes if n.bl_idname == "GeometryNodeCollectionInfo").inputs["Collection"].default_value


def _nodes(obj, store, timed=False, leaves=False, tilt=(0.0, 0.0, 0.0), arc=False, pivot=False):
    obj.modifiers.clear()
    tree = bpy.data.node_groups.new(obj.name, "GeometryNodeTree")
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    link = tree.links.new

    def node(kind, operation=None, *values, clamp=False):
        n = tree.nodes.new(kind)
        if operation:
            n.operation = operation
        if clamp:
            n.use_clamp = True
        for socket, value in zip(n.inputs, values):
            if isinstance(value, bpy.types.NodeSocket):
                link(value, socket)
            else:
                socket.default_value = value
        return n

    def maths(operation, *values, clamp=False):
        return node("ShaderNodeMath", operation, *values, clamp=clamp).outputs[0]

    def read(key, kind):
        n = tree.nodes.new("GeometryNodeInputNamedAttribute")
        n.data_type = kind
        n.inputs["Name"].default_value = key
        return next(s for s in n.outputs if s.enabled and s.name == "Attribute")

    def grown(vector, by):
        n = node("ShaderNodeVectorMath", "SCALE", vector)
        link(by, n.inputs["Scale"])
        return n.outputs[0]

    points = tree.nodes.new("NodeGroupInput").outputs[0]
    turn, shown = read("turn", "FLOAT_VECTOR"), None
    if timed:
        frame = tree.nodes.new("GeometryNodeInputSceneTime").outputs["Frame"]
        arrive = read("arrive", "FLOAT")
        done = maths("DIVIDE", maths("SUBTRACT", frame, arrive), read("flight", "FLOAT") if arc else SETTLE, clamp=True)
        left = maths("SUBTRACT", 1.0, maths("MULTIPLY", done, maths("SUBTRACT", 2.0, done)))
        shown = maths("GREATER_THAN", done, 0.0)
        if leaves:
            shown = maths("MULTIPLY", shown, maths("LESS_THAN", frame, read("leave", "FLOAT")))
        if arc:
            # A curve from the stand up, over, and straight down onto the place; it comes to
            # rest with a little speed left, so that the piece snaps home.
            soft = maths("MULTIPLY", maths("MULTIPLY", done, done), maths("SUBTRACT", 3.0, maths("MULTIPLY", 2.0, done)))
            along = maths("ADD", maths("MULTIPLY", soft, 0.65), maths("MULTIPLY", done, 0.35))
            rest = maths("SUBTRACT", 1.0, along)
            early = maths("MULTIPLY", 3.0, maths("MULTIPLY", maths("MULTIPLY", rest, rest), along))
            late = maths("MULTIPLY", 3.0, maths("MULTIPLY", maths("MULTIPLY", along, along), rest))
            height = maths("ADD", maths("MULTIPLY", early, read("rise", "FLOAT")), maths("MULTIPLY", late, DROP))
            up = node("ShaderNodeCombineXYZ", None, 0.0, 0.0, height).outputs[0]
            offset = node("ShaderNodeVectorMath", "ADD", grown(
                read("come", "FLOAT_VECTOR"), maths("ADD", maths("POWER", rest, 3.0), early)), up).outputs[0]
            turn = node("ShaderNodeVectorMath", "ADD", turn, grown(
                read("spin", "FLOAT_VECTOR"), maths("POWER", rest, 1.5))).outputs[0]
            if pivot:
                middle = read("pivot", "FLOAT_VECTOR")
                turned = tree.nodes.new("FunctionNodeRotateVector")
                link(middle, turned.inputs["Vector"])
                link(node("FunctionNodeEulerToRotation", None, turn).outputs[0], turned.inputs["Rotation"])
                aside = node("ShaderNodeVectorMath", "SUBTRACT", middle, turned.outputs[0]).outputs[0]
                offset = node("ShaderNodeVectorMath", "ADD", offset, aside).outputs[0]
        else:
            offset = grown(read("come", "FLOAT_VECTOR"), left)
        move = tree.nodes.new("GeometryNodeSetPosition")
        link(points, move.inputs["Geometry"])
        link(offset, move.inputs["Offset"])
        points = move.outputs[0]
        if any(tilt):
            turn = node("ShaderNodeVectorMath", "ADD", turn, grown(tilt, left)).outputs[0]
    source = tree.nodes.new("GeometryNodeCollectionInfo")
    source.inputs["Collection"].default_value = store
    source.inputs["Separate Children"].default_value = True
    source.inputs["Reset Children"].default_value = True
    put = tree.nodes.new("GeometryNodeInstanceOnPoints")
    put.inputs["Pick Instance"].default_value = True
    link(points, put.inputs["Points"])
    link(source.outputs[0], put.inputs["Instance"])
    link(read("kind", "INT"), put.inputs["Instance Index"])
    link(node("FunctionNodeEulerToRotation", None, turn).outputs[0], put.inputs["Rotation"])
    link(read("size", "FLOAT_VECTOR"), put.inputs["Scale"])
    if shown:
        link(shown, put.inputs["Selection"])
    link(put.outputs[0], tree.nodes.new("NodeGroupOutput").inputs[0])
    obj.modifiers.new("Pieces", "NODES").node_group = tree


def _piece(model, material, points, polygons, smooth=True):
    blend_cladding.ensure(model, material)
    model.datum = Matrix.Identity(4)
    return model.mesh(points, polygons, "Piece", Matrix.Identity(4), material, smooth=smooth)


# ---------------------------------------------------------------- roof


def _barrel(low, high, length, thick, steps, hollow=False, x0=0.0, z0=0.0):
    """Half-round tile: open below, or above when ``hollow``. Its lower end is at y = 0."""
    points = []
    for y, r in ((0.0, low), (length, high)):
        for inner in (0.0, -thick):
            for i in range(steps + 1):
                a = math.pi * i / steps
                z = (r + inner) * math.sin(a) * 0.92
                points.append((x0 + (r + inner) * math.cos(a), y, z0 + (-z if hollow else z)))
    s, faces = steps + 1, []
    for i in range(steps):
        faces += [(i, i + 1, 2 * s + i + 1, 2 * s + i), (s + i, 3 * s + i, 3 * s + i + 1, s + i + 1),
                  (i, s + i, s + i + 1, i + 1)]
    return points, faces


def _joined(*shapes):
    points, faces = [], []
    for p, f in shapes:
        faces += [tuple(len(points) + i for i in face) for face in f]
        points += p
    return points, faces


def _slopes(roof):
    """(corners, turn into the scene, corners as laying wants them) of every slope."""
    for face, tag in zip(roof.faces, roof.tags):
        if tag != "slope":
            continue
        corners = [Vector(roof.vertices[i]) for i in face]
        out = (corners[1] - corners[0]).cross(corners[2] - corners[0]).normalized()
        out = out if out.z > 0 else -out
        up = (Vector((0, 0, 1)) - out * out.z).normalized()
        along = up.cross(out)
        low = min(corners, key=lambda p: p.z)
        yield low, Matrix((along, up, out)).transposed(), [
            ((p - low).dot(along), (p - low).dot(up)) for p in corners
        ]


def roof_timbers(model, roof, name, timber):
    """The rafters and battens under every slope, seen while the roof is open."""
    beam, beams = _piece(model, timber, *_cube(), smooth=False), []
    across = [v[0] for v in roof.vertices]
    left, width = min(across), max(max(across) - min(across), 1.0)
    for low, turn, slope in _slopes(roof):
        top = max(v for _, v in slope)
        flat = turn.to_euler()
        rafters, battens = laying.timbers(slope)
        for u, length in rafters:
            spot = low + turn @ Vector((u, length / 2, -0.09))
            beams.append((spot, flat, (0.064, length, 0.115), 0, 0.6 * (spot.x - left) / width, (0, 0, 1.1)))
        for v, a, b in battens:
            spot = low + turn @ Vector(((a + b) / 2, v, -0.018))
            beams.append((spot, flat, (b - a, 0.05, 0.034), 0, 0.55 + 0.45 * v / top, (0, 0, 0.6)))
    return [scatter(model, name + " timbers", [beam], beams)] if beams else []


def sheet_roof(model, roof, name, colour=""):
    """Standing seam sheets, one after the other along the ridge; [] on slopes with cut corners."""
    slopes = [(low, turn, slope, laying.sheets(slope)) for low, turn, slope in _slopes(roof)]
    if not all(found for *_, found in slopes):
        return []
    # A flat pan with its two edges folded up, 1 m wide and long; the fold keeps its size.
    pan = [((-0.5, y, 0.0), (-0.5, y, 0.028), (-0.485, y, 0.028), (-0.48, y, 0.004),
            (0.48, y, 0.004), (0.485, y, 0.028), (0.5, y, 0.028), (0.5, y, 0.0)) for y in (0.0, 1.0)]
    faces = [(k, (k + 1) % 8, 8 + (k + 1) % 8, 8 + k) for k in range(8)] + [tuple(range(7, -1, -1)), tuple(range(8, 16))]
    sheet = _piece(model, _own("fx_sheet_metal", colour), [p for end in pan for p in end], faces, smooth=False)
    pick, spots = random.Random(7), []
    across = [v[0] for v in roof.vertices]
    left, width = min(across), max(max(across) - min(across), 1.0)
    for low, turn, slope, found in slopes:
        top, flat = max(v for _, v in slope), turn.to_euler()
        for u, w in found:
            spot = low + turn @ Vector((u, 0.0, 0.002))
            wave = 0.94 * ((low + turn @ Vector((u, 0, 0))).x - left) / width + pick.uniform(0, 0.06)
            spots.append((spot, flat, (w - 0.004, top, 1), 0, min(1.0, max(0.0, wave)), (0, 0, 0.7)))
    return [scatter(model, name + " tiles", [sheet], spots)]


def slate_roof(model, roof, name, colour=""):
    """Flat slates in courses, every other course shifted by half a slate, cut along hips and valleys."""
    own, thick = _own("fx_laid_slate", colour), 0.009
    half, long = (laying.TILE_WIDTH - 0.005) / 2, laying.TILE_LENGTH
    kinds = {None: _piece(model, own, *_sheet([(-half, 0), (half, 0), (half, long), (-half, long)], thick), smooth=False)}

    def lay(slope):
        for u, v, outline in laying.slates(slope):
            key = tuple((round(p, 3), round(q, 3)) for p, q in outline) if outline else None
            if key not in kinds:
                kinds[key] = _piece(model, own, *_sheet(key, thick), smooth=False)
            yield u, v, list(kinds).index(key)

    level = min((turn @ Vector((0, 0, 1))).z for _, turn, _ in _slopes(roof))  # cosine of the pitch
    caps = [_piece(model, own, *_joined(_plate(0.17, 0.44, 0.012, fold), _plate(0.17, 0.44, 0.012, -fold)), smooth=False)
            for fold in (math.acos(level), math.acos(level * level) / 2)]  # over a ridge, over a hip
    return _covered(model, roof, name, kinds, caps, 0.058, lay, rest=0.03, loose=0.003)


def tiled_roof(model, roof, name, colour=""):
    """Tiles and ridge tiles over every slope."""
    w = laying.TILE_WIDTH
    tile = _piece(model, _own("fx_clay_tile", colour), *_joined(
        _barrel(0.088, 0.074, laying.TILE_LENGTH, 0.014, 10, z0=0.052),
        _barrel(0.092, 0.080, laying.TILE_LENGTH, 0.013, 8, hollow=True, x0=w / 2, z0=0.088),
    ))
    cap = _piece(model, _own("fx_clay_tile", colour), *_barrel(0.135, 0.115, 0.44, 0.018, 12))
    def lay(slope):
        return [(u, v, 0) for u, v in laying.tiles(slope, walled=roof.kind == "shed")]

    return _covered(model, roof, name, {None: tile}, [cap], 0.045, lay)


def _own(name, colour):
    """The finish ``name``, in a colour of the owner's when there is one."""
    return f"{name}@{colour}" if colour else name


def _plate(width, length, thick, tilt=0.0):
    """A flat piece with its lower end at y = 0; ``tilt`` folds it down to one side of a ridge."""
    side = (tilt > 0) - (tilt < 0)
    xs = (0.0, side * width) if side else (-width / 2, width / 2)
    points = [(x * math.cos(tilt), y, z - abs(x) * math.sin(abs(tilt)) + (0.012 if side else 0.0))
              for z in (0.0, thick) for y in (0.0, length) for x in sorted(xs)]
    return points, [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]


def _sheet(outline, thick):
    """A flat piece of any outline, from z = 0 up."""
    if sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(outline, [*outline[1:], outline[0]])) < 0:
        outline = outline[::-1]
    n = len(outline)
    points = [(x, y, z) for z in (0.0, thick) for x, y in outline]
    return points, [tuple(range(n - 1, -1, -1)), tuple(range(n, 2 * n)), *((i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n))]


def _covered(model, roof, name, kinds, caps, lift, places, rest=0.012, loose=0.012):
    """The pieces of a roof cover on every slope, and the caps along its ridges and hips.

    ``places(slope)`` gives (u, v, kind) of every piece; ``rest`` is how high they lie and
    ``loose`` how unevenly. ``caps`` is the piece over a ridge and the one over a hip."""
    pick = random.Random(9)
    tiles, tops = [], []
    across = [v[0] for v in roof.vertices]
    left, width = min(across), max(max(across) - min(across), 1.0)
    for low, turn, slope in _slopes(roof):
        top = max(v for _, v in slope)
        for u, v, kind in places(slope):
            spot = low + turn @ Vector((u, v, rest))
            lie = turn @ Matrix.Rotation(-0.035, 3, "X") @ Matrix.Rotation(pick.gauss(0, loose), 3, "Z")
            wave = 0.6 * max(v, 0) / top + 0.34 * (spot.x - left) / width + pick.uniform(0, 0.06)
            tiles.append((spot, lie.to_euler(), (1, 1, 1), kind, wave, (0, 0, 0.7)))
    for kind, lines in enumerate((roof.ridges, roof.hips)):
        for i, j in lines:
            a, b = sorted((Vector(roof.vertices[i]), Vector(roof.vertices[j])), key=lambda p: p.z)
            length = (b - a).length
            if length < 0.2:
                continue
            along = (b - a).normalized()
            up = (Vector((0, 0, 1)) - along * along.z).normalized()
            lie = (Matrix((along.cross(up), along, up)).transposed() @ Matrix.Rotation(-0.03, 3, "X")).to_euler()
            for k in range(int(length / laying.CAP_ROW) + 1):
                s = min(k * laying.CAP_ROW, max(length - 0.3, 0.0))
                tops.append((a + along * s + up * lift, lie, (1, 1, 1), kind % len(caps), s / length, (0, 0, 0.5)))
    made = [scatter(model, name + " tiles", list(kinds.values()), tiles)]
    if tops:
        made.append(scatter(model, name + " ridge", caps, tops))
    return made


def lay_roof(objects, start, end):
    """Rafters first, then the tiles from the eave up, then the ridge."""
    span = end - start
    for obj in objects:
        for key, (a, b) in TURNS.items():
            if obj.name.split(".")[0].endswith(key):
                lay(obj, start + a * span, start + b * span, (-0.5, 0.2, 0.0) if key == " tiles" else (0, 0, 0))


# ---------------------------------------------------------------- walls


def _cube():
    points = [(x / 2, y / 2, z / 2) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)]
    return points, [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]


def _block(seed):
    """A rough-faced stone in a unit box: x along the wall, z up, its face towards -y."""
    pick = random.Random(seed)
    nx, nz = 13, 9
    skew = [pick.uniform(-0.03, 0.03) for _ in range(4)]
    waves = [(pick.uniform(1.5, 6), pick.uniform(1.5, 6), pick.uniform(0, 6.28), pick.uniform(0.02, 0.075))
             for _ in range(7)]
    points, faces = [], []
    for j in range(nz + 1):
        for i in range(nx + 1):
            # The grid is finer towards the rounded edges.
            u, w = (0.5 - 0.5 * math.cos(math.pi * t) for t in (i / nx, j / nz))
            soft = (1 - (1 - min(1.0, min(u, 1 - u) / 0.085)) ** 2.4) * (1 - (1 - min(1.0, min(w, 1 - w) / 0.13)) ** 2.4)
            deep = 0.45 + 0.55 * soft + soft * sum(
                a * math.sin(p * u * 2 + s) * math.cos(q * w * 2 + s * 1.7) for p, q, s, a in waves
            )
            x = u - 0.5 + skew[0 if u < 0.5 else 1] * (w - 0.5) * (1 - soft)
            z = w - 0.5 + skew[2 if w < 0.5 else 3] * (u - 0.5) * (1 - soft)
            points.append((x, -deep, z))
    s = nx + 1
    faces = [(j * s + i, j * s + i + 1, (j + 1) * s + i + 1, (j + 1) * s + i) for j in range(nz) for i in range(nx)]
    rim = ([*range(s)] + [j * s + nx for j in range(1, nz + 1)]
           + [nz * s + i for i in range(nx - 1, -1, -1)] + [j * s for j in range(nz - 1, 0, -1)])
    base = len(points)
    points += [(points[k][0], 0.0, points[k][2]) for k in rim]
    for k, a in enumerate(rim):
        after = (k + 1) % len(rim)
        faces.append((a, base + k, base + after, rim[after]))
    return points, faces


def _wave(spot, walls, low, high):
    """Left to right along the house and a little upwards."""
    xs = [x for wall in walls for x in (wall.x, wall.at(wall.length)[0])]
    return (0.7 * (spot[0] - min(xs)) / max(max(xs) - min(xs), 1.0)
            + 0.24 * (spot[2] - low) / max(high - low, 0.1))


def stone_facing(model, walls, bottom, top, name, colour="", arches=()):
    """Natural stone in uneven courses with lighter blocks at the corners."""
    pick = random.Random(61)
    pieces = [_piece(model, _own("fx_laid_stone", colour), *_block(300 + k), smooth=False) for k in range(9)]
    pieces += [_piece(model, _own("fx_corner_stone", colour), *_block(300 + k), smooth=False) for k in range(4)]
    spots, j = [], 2 * laying.STONE_JOINT
    for k, u, z, w, h, corner in laying.stones(walls, bottom, top):
        wall = walls[k]
        (x, y), (ox, oy) = wall.at(u), wall.out
        deep = 0.046 if corner else pick.uniform(0.024, 0.038)
        grow = 0.03 if corner else 0.0  # corner stones reach round to each other's face
        shift = (grow / 2) * (0 if not corner else -1 if u < wall.length / 2 else 1)
        spot = (x - ox * 0.004 + wall.dx * shift, y - oy * 0.004 + wall.dy * shift, z)
        turn = (0, 0, wall.angle) if corner else (
            pick.gauss(0, 0.006), pick.gauss(0, 0.008), wall.angle + pick.gauss(0, 0.008))
        spots.append((spot, turn, (w - j + grow, deep, h - j),
                      9 + pick.randrange(4) if corner else pick.randrange(9),
                      _wave(spot, walls, bottom, top) + pick.uniform(0, 0.06),
                      (ox * 0.55, oy * 0.55, 0.22)))
    if arches:
        from . import facing, heads

        for k, shape in facing.cut_stones(walls, bottom, top, arches):
            wall = walls[k]
            u, z = (sum(v) / len(shape) for v in zip(*shape))
            local = [(x - u, h - z) for x, h in shape]
            piece = heads.prism(local, -pick.uniform(0.024, 0.034), 0.002)
            spot = (*wall.at(u), z)
            ox, oy = wall.out
            spots.append((spot, (0, 0, wall.angle), (1, 1, 1), len(pieces),
                          _wave(spot, walls, bottom, top), (ox * 0.55, oy * 0.55, 0.22)))
            pieces.append(_piece(model, _own("fx_laid_stone", colour), *piece, smooth=False))
    return scatter(model, name, pieces, spots)
