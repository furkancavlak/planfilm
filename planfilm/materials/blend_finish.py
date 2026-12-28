"""The last layer on a finished house's own surfaces: relief, wear and uneven shine.

Runs once, after the optional GLB export and before the camera and the lights, on the
materials ``blender_scene.palette`` made. Everything is worked out in metres in each
object's own frame, so nothing swims while a storey rises or a board is laid. Relief is
bump only: no mesh changes. The other sections use ``Finish`` for their own pieces.
"""

import bpy

from .blend_cladding import Nodes

AT = "planfilm_at"  # where a wall piece stands, seen from its own axes
SIZE = "planfilm_size"  # width, depth and height of a board or a tile

BOARDS = ("plank0", "plank1", "plank2", "plank3", "tile")
WOODS = tuple(k + s for k in ("oak", "ash", "walnut") for s in ("", "_rail", "_rail_y"))
JOINERY = (*WOODS, "fx_oak_frame", "fx_old_oak")
CURTAIN = 0.42  # share of the daylight that goes through a curtain


class Finish(Nodes):
    """``Nodes`` with what a surface needs: its own metres, its present inputs and relief."""

    def __init__(self, mat):
        super().__init__(mat)
        self._metres = None

    def metres(self):
        if self._metres is None:
            self._metres = self.new("TexCoord").outputs["Object"]
        return self._metres

    def random(self):
        return self.new("ObjectInfo").outputs["Random"]

    def own(self, name):
        """An object's custom property, 0 where it has none."""
        node = self.new("Attribute")
        node.attribute_type, node.attribute_name = "OBJECT", name
        return node.outputs["Vector"]

    def stretched(self, vector, x, y, z):
        return self.vec("MULTIPLY", vector, (x, y, z))

    def now(self, name):
        """What feeds a shader input today: a socket, or its plain value."""
        socket = self.bsdf.inputs[name]
        if socket.is_linked:
            return socket.links[0].from_socket
        value = socket.default_value
        return value if isinstance(value, float) else tuple(value)[:3]

    def put(self, name, value):
        self.set(self.bsdf.inputs[name], value)

    def bump(self, height, depth, normal=None, strength=1.0):
        """Relief ``depth`` metres high where ``height`` runs from 0 to 1."""
        node = self.new("Bump", Strength=strength, Distance=depth)
        self.set(node.inputs["Height"], height)
        if isinstance(normal, bpy.types.NodeSocket):
            self.set(node.inputs["Normal"], normal)
        return node.outputs[0]

    def times(self, colour, factor):
        """A colour times a colour or a single factor."""
        return self.mix(1.0, colour, factor, "MULTIPLY")

    def grey(self, colour):
        node = self.new("RGBToBW")
        self.set(node.inputs[0], colour)
        return node.outputs[0]


def wall(mat, ceiling=False):
    """Plaster drawn on by hand, then two uneven coats of paint."""
    n = Finish(mat)
    p = n.vec("ADD", n.metres(), n.own(AT))
    soft = 0.45 if ceiling else 1.0
    # The trowel leaves long flat strokes, wider along the wall than up it.
    fine = n.noise(n.stretched(p, 4, 4, 9), 2.2, 5, 0.56, 1.0)
    normal = n.bump(n.noise(p, 0.8, 1), 0.03 * soft)
    normal = n.bump(n.noise(n.stretched(p, 1.5, 1.5, 3.2), 1.6, 6, 0.52, 0.9), 0.009 * soft, normal)
    normal = n.bump(fine, 0.0016 * soft, normal)
    n.put("Normal", n.bump(n.noise(p, 240, 2, 0.6), 0.0005, normal))
    brushed = n.remap(n.noise(n.stretched(p, 1, 1, 1.5), 1.3, 8, 0.6, 0.8), 0.32, 0.68, 0, 1)
    dark = (0.95, 0.935, 0.91) if ceiling else (0.93, 0.905, 0.87)
    n.put("Base Color", n.times(n.now("Base Color"), n.mix(brushed, dark, (1.03, 1.015, 0.99))))
    n.put("Roughness", n.remap(fine, 0.35, 0.65, 0.5, 0.85))
    n.put("Specular IOR Level", 0.35)


def boards(mat, tile=False):
    """One board or tile: a dark joint, a worn edge and a shine of its own."""
    n = Finish(mat)
    p, gap = n.metres(), 0.0018
    u, v, _ = n.sep(n.new("TexCoord").outputs["Generated"])
    w, d, _ = n.sep(n.own(SIZE))

    def inside(t, size):
        middle = n.math("ABSOLUTE", n.math("SUBTRACT", t, 0.5))
        return n.math("MULTIPLY", n.math("SUBTRACT", 0.5, middle), size)

    edge = n.math("MINIMUM", inside(u, w), inside(v, d))
    colour = n.times(n.now("Base Color"), n.remap(n.random(), 0, 1, 0.84, 1.1))
    n.put("Base Color", n.times(colour, n.remap(edge, gap / 2, gap * 1.5, 0.8 if tile else 0.38, 1)))
    grain = n.now("Normal")
    if isinstance(grain, bpy.types.NodeSocket) and grain.node.type == "BUMP":
        grain.node.inputs["Distance"].default_value = 0.0022 if tile else 0.0014
        grain.node.inputs["Strength"].default_value = 0.9
    round_ = n.remap(edge, 0, 0.003 if tile else 0.006, 0, 1)
    normal = n.bump(round_, 0.001 if tile else 0.0025, grain)
    n.put("Normal", n.bump(n.noise(p, 2.2 if tile else 5, 2), 0.0022, normal))
    lo, hi = (0.24, 0.5) if tile else (0.3, 0.56)
    walked = n.remap(n.noise(p, 3, 5, 0.65), 0.3, 0.7, -0.06, 0.1)
    n.put("Roughness", n.math("ADD", n.remap(n.now("Roughness"), 0.3, 0.7, lo, hi), walked))
    n.put("Specular IOR Level", 0.5)


def joinery(mat):
    """Window frames, doors and drawn furniture: open grain that shines less where it is deep."""
    n = Finish(mat)
    colour = n.now("Base Color")
    if not isinstance(colour, bpy.types.NodeSocket):
        return
    p, grain = n.metres(), n.grey(colour)
    normal = n.bump(grain, 0.0022, n.now("Normal"))
    n.put("Normal", n.bump(n.noise(p, 3, 2), 0.0025, normal))
    handled = n.remap(n.noise(p, 6, 5, 0.65), 0.3, 0.7, -0.07, 0.09)
    n.put("Roughness", n.math("ADD", n.remap(grain, 0.15, 0.6, 0.62, 0.36), handled))
    n.put("Base Color", n.times(colour, n.remap(n.random(), 0, 1, 0.88, 1.07)))


def ceramic(mat):
    n = Finish(mat)
    p = n.metres()
    n.put("Roughness", n.remap(n.noise(p, 9, 4, 0.6), 0.3, 0.7, 0.12, 0.34))
    n.put("Normal", n.bump(n.noise(p, 160, 2), 0.0006, n.bump(n.noise(p, 3, 1), 0.002)))


def lacquer(mat, low, high):
    """Painted or plated metal and wood: no longer one even shine."""
    n = Finish(mat)
    p = n.metres()
    n.put("Normal", n.bump(n.noise(p, 500, 2), 0.00015))
    n.put("Roughness", n.remap(n.noise(p, 12, 4), 0.3, 0.7, low, high))


def pane(mat):
    """Float glass is never quite flat, and its edge light is a little green. After ``glazing``."""
    n = Finish(mat)
    shift = n.vec("MULTIPLY", n.new("CombineXYZ", X=1, Y=1, Z=1).outputs[0], n.random())
    p = n.vec("ADD", n.metres(), n.vec("MULTIPLY", shift, (19, 7, 13)))
    normal = n.bump(n.noise(p, 1.6, 1), 0.0025)
    for node in list(n.tree.nodes):
        if node.type in ("FRESNEL", "BSDF_GLOSSY"):
            n.set(node.inputs["Normal"], normal)
        if node.type == "BSDF_GLOSSY":
            node.inputs["Roughness"].default_value = 0.004
            node.inputs["Color"].default_value = (1, 1, 1, 1)
        elif node.type == "BSDF_TRANSPARENT":
            node.inputs["Color"].default_value = (0.955, 0.985, 0.965, 1)


def curtain(mat):
    n = Finish(mat)
    weave = n.now("Normal")
    if isinstance(weave, bpy.types.NodeSocket) and weave.node.type == "BUMP":
        weave.node.inputs["Strength"].default_value = 1
        weave.node.inputs["Distance"].default_value = 0.0022
    n.put("Specular IOR Level", 0.12)
    faded = n.remap(n.noise(n.metres(), 9, 4, 0.6), 0.3, 0.7, 0.9, 1.05)
    n.put("Base Color", n.times(n.now("Base Color"), faded))


def _measure(objects, materials):
    """Write on each wall piece where it stands and on each board how large it is."""
    plaster = {m.name for k, m in materials.items() if _plaster(k)}
    laid = {materials[k].name for k in BOARDS if k in materials}
    for obj in objects:
        name = obj.data.materials[0].name if obj.type == "MESH" and obj.data.materials and obj.data.materials[0] else ""
        if name in plaster:
            # The piece's own transform: its parent only lifts it while the house is built.
            own = obj.matrix_basis
            obj[AT] = list(own.to_3x3().inverted_safe() @ own.translation)
        elif name in laid:
            corners = list(zip(*obj.bound_box))
            obj[SIZE] = [max(0.001, max(c) - min(c)) for c in corners]


def _plaster(key):
    return key in ("wall", "ceiling") or key.startswith("trim_")


def house(materials, objects):
    """Finish every surface the program itself draws. Glass is ``pane``'s, after ``glazing``."""
    _measure(objects, materials)
    for key, mat in materials.items():
        if _plaster(key):
            wall(mat, key == "ceiling")
        elif key in BOARDS:
            boards(mat, key == "tile")
        elif key in JOINERY:
            joinery(mat)
    ceramic(materials["ceramic"])
    curtain(materials["drapery"])
    lacquer(materials["brass"], 0.18, 0.38)
    for key in ("black", "trim"):
        lacquer(materials[key], 0.38, 0.58)
