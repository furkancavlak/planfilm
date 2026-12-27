"""Masonry, plaster coat and paint on the wall material, for the staged opening.

The finished wall shader is kept untouched and mixed in last. Before it, a grey
light plaster climbs the walls from the footing, and before that the walls are bare
block masonry with mortar joints. The coursing is laid out in world space along each
face, so a rising storey shows whole courses being laid. Both fronts are animated
values; after the paint they sit far past the house, so every wall ends on exactly
the original shader. Runs inside Blender.
"""

import bpy

from .staging import BLOCK, COURSE, JOINT, ease

BRICK = ((0.50, 0.17, 0.085), (0.42, 0.13, 0.065))
MORTAR = (0.25, 0.24, 0.22)
PLASTER = (0.70, 0.68, 0.63)


def _key(socket, value, frame):
    socket.default_value = value
    socket.keyframe_insert(data_path="default_value", frame=frame)


class _Nodes:
    def __init__(self, tree):
        self.tree = tree

    def __call__(self, kind, **inputs):
        node = self.tree.nodes.new("ShaderNode" + kind)
        for key, value in inputs.items():
            if key.startswith("op"):
                node.operation = value
            else:
                self.set(node.inputs[int(key[1:]) if key[1:].isdigit() else key], value)
        return node

    def set(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        else:
            socket.default_value = value

    def math(self, op, a, b=0.0, clamp=False):
        node = self("Math", op=op)
        node.use_clamp = clamp
        self.set(node.inputs[0], a)
        self.set(node.inputs[1], b)
        return node.outputs[0]


SCREED = (0.36, 0.355, 0.34)


def screed(mat):
    """A light grey cement screed copy of the slab material, for the staged opening."""
    copy = mat.copy()
    copy.name = "base screed"
    for node in copy.node_tree.nodes:
        if node.type == "BSDF_PRINCIPLED":
            node.inputs["Base Color"].default_value = (*SCREED, 1)
            node.inputs["Roughness"].default_value = 0.86
    return copy


def _front(n, value, edge, softness, ragged):
    """0 above the front, 1 below it, with a ragged, slightly soft edge."""
    off = n.math("SUBTRACT", value, edge)
    off = n.math("ADD", off, ragged)
    return n.math("MULTIPLY", off, 1.0 / softness, clamp=True)


OUTSIDE = "planfilm_outside"


def mark_outside(objects, rooms):
    """Face attribute 1 on wall faces that look out of the storey's rooms, else 0."""
    cells = [r["rect"] for r in rooms if r["kind"] != "terrace"]
    for obj in objects:
        mesh = obj.data
        if OUTSIDE in mesh.attributes:
            continue
        world = obj.matrix_world
        turn = world.to_3x3()
        values = []
        for poly in mesh.polygons:
            n = turn @ poly.normal
            if abs(n.z) > 0.5 or n.length < 1e-6:
                values.append(0.0)
                continue
            n.z = 0
            n.normalize()
            c = world @ poly.center
            x, y = c.x + n.x * 0.3, -(c.y + n.y * 0.3)
            # Two cells meet on the line of the wall between them: neither may miss it by a hair.
            inside = any(
                u - 0.01 <= x <= u + w + 0.01 and v - 0.01 <= y <= v + d + 0.01 for u, v, w, d in cells
            )
            values.append(0.0 if inside else 1.0)
        attr = mesh.attributes.new(OUTSIDE, "FLOAT", "FACE")
        attr.data.foreach_set("value", values)


def stage(mat, plaster, paint, height, rear, front, facade=None, span=None):
    """Insert the build-up before the material output. Returns nothing.

    ``plaster`` and ``paint`` are frame windows; ``height`` is the top of the house
    in metres; ``rear`` and ``front`` bound the plan depth the paint is rolled over.
    """
    tree = mat.node_tree
    out = next(n for n in tree.nodes if n.type == "OUTPUT_MATERIAL" and n.is_active_output)
    final = out.inputs["Surface"].links[0].from_socket
    n = _Nodes(tree)
    geo = n("NewGeometry")
    pos = n("SeparateXYZ")
    n.set(pos.inputs[0], geo.outputs["Position"])
    nrm = n("SeparateXYZ")
    n.set(nrm.inputs[0], geo.outputs["Normal"])
    # Distance along the face: x on faces looking along y and the reverse. Tops of
    # the walls show the blocks from above (x along, y across).
    lying = n.math("ABSOLUTE", nrm.outputs["Z"])
    along = n.math(
        "ADD",
        n.math(
            "MULTIPLY",
            pos.outputs["X"],
            n.math("ADD", n.math("ABSOLUTE", nrm.outputs["Y"]), lying),
        ),
        n.math("MULTIPLY", pos.outputs["Y"], n.math("ABSOLUTE", nrm.outputs["X"])),
    )
    coords = n("CombineXYZ")
    n.set(coords.inputs[0], along)
    n.set(
        coords.inputs[1],
        n.math("ADD", pos.outputs["Z"], n.math("MULTIPLY", pos.outputs["Y"], lying)),
    )
    brick = n(
        "TexBrick",
        Color1=(*BRICK[0], 1),
        Color2=(*BRICK[1], 1),
        Mortar=(*MORTAR, 1),
        Scale=1.0,
        **{"Mortar Size": JOINT, "Mortar Smooth": 0.15, "Bias": 0.0},
        **{"Brick Width": BLOCK, "Row Height": COURSE},
    )
    brick.offset = 0.5
    brick.squash = 1.0
    n.set(brick.inputs["Vector"], coords.outputs[0])
    grit = n("TexNoise", Scale=38.0, Detail=6.0, Roughness=0.62)
    n.set(grit.inputs["Vector"], geo.outputs["Position"])
    tone = n("MixRGB", Fac=0.18)
    tone.blend_type = "MULTIPLY"
    n.set(tone.inputs[1], brick.outputs["Color"])
    n.set(tone.inputs[2], grit.outputs["Color"])
    masonry = n("BsdfPrincipled", Roughness=0.88)
    n.set(masonry.inputs["Base Color"], tone.outputs[0])
    bump = n("Bump", Strength=0.55, Distance=0.006)
    n.set(bump.inputs["Height"], brick.outputs["Fac"])
    bump.invert = True
    n.set(masonry.inputs["Normal"], bump.outputs[0])

    # Fresh light lime plaster: warm off-white, trowel marks and faint damp patches.
    patch = n("TexNoise", Scale=1.6, Detail=3.0)
    n.set(patch.inputs["Vector"], geo.outputs["Position"])
    damp = n("MapRange", **{"From Min": 0.35, "From Max": 0.7, "To Min": 0.8, "To Max": 1.06})
    n.set(damp.inputs[0], patch.outputs["Fac"])
    coat = n("VectorMath", op="MULTIPLY", i1=PLASTER)
    n.set(coat.inputs[0], damp.outputs[0])
    render = n("BsdfPrincipled", Roughness=0.95)
    n.set(render.inputs["Base Color"], coat.outputs[0])
    trowel = n("TexNoise", Scale=60.0, Detail=8.0, Roughness=0.7)
    n.set(trowel.inputs["Vector"], geo.outputs["Position"])
    rough = n("Bump", Strength=0.22, Distance=0.002)
    n.set(rough.inputs["Height"], trowel.outputs["Fac"])
    n.set(render.inputs["Normal"], rough.outputs[0])

    ragged = n.math("MULTIPLY", n.math("SUBTRACT", patch.outputs["Fac"], 0.5), 0.5)
    level = n("Value")
    level.name = "Plaster front"
    covered = _front(n, level.outputs[0], pos.outputs["Z"], 0.04, ragged)
    first = n("MixShader")
    n.set(first.inputs[0], covered)
    n.set(first.inputs[1], masonry.outputs[0])
    n.set(first.inputs[2], render.outputs[0])

    # Paint rolls from the rear of the plan to the front (world y is -plan y).
    roll = n("Value")
    roll.name = "Paint front"
    depth = n.math("MULTIPLY", pos.outputs["Y"], -1.0)
    streak = n("TexNoise", Scale=2.4, Detail=2.0)
    n.set(streak.inputs["Vector"], geo.outputs["Position"])
    edge = n.math("MULTIPLY", n.math("SUBTRACT", streak.outputs["Fac"], 0.5), 0.9)
    painted = _front(n, roll.outputs[0], depth, 0.06, edge)
    if facade is not None:
        # Outside faces: a second roller crosses the facade from left to right.
        sweep = n("Value")
        sweep.name = "Facade front"
        drip = n.math("MULTIPLY", n.math("SUBTRACT", streak.outputs["Fac"], 0.5), 0.7)
        drip = n.math("ADD", drip, n.math("MULTIPLY", pos.outputs["Z"], -0.12))
        outside = _front(n, sweep.outputs[0], pos.outputs["X"], 0.05, drip)
        mark = n("Attribute")
        mark.attribute_type = "GEOMETRY"
        mark.attribute_name = OUTSIDE
        swap = n.math("SUBTRACT", outside, painted)
        painted = n.math("ADD", painted, n.math("MULTIPLY", swap, mark.outputs["Fac"]))
    last = n("MixShader")
    n.set(last.inputs[0], painted)
    n.set(last.inputs[1], first.outputs[0])
    tree.links.new(final, last.inputs[2])
    tree.links.new(last.outputs[0], out.inputs["Surface"])

    socket = level.outputs[0]
    _key(socket, -1.0, plaster[0])
    for t in range(plaster[0], plaster[1] + 1):
        _key(socket, -0.6 + (height + 1.2) * ease(t, *plaster), t)
    _key(socket, 1000.0, plaster[1] + 1)
    socket = roll.outputs[0]
    _key(socket, rear - 1.5, paint[0])
    for t in range(paint[0], paint[1] + 1):
        _key(socket, rear - 1.0 + (front - rear + 2.0) * ease(t, *paint), t)
    _key(socket, 1000.0, paint[1] + 1)
    fronts = [level.outputs[0], roll.outputs[0]]
    if facade is not None:
        socket = sweep.outputs[0]
        left, right = span
        _key(socket, left - 1.5, facade[0])
        for t in range(facade[0], facade[1] + 1):
            _key(socket, left - 1.0 + (right - left + 2.0) * ease(t, *facade), t)
        _key(socket, 1000.0, facade[1] + 1)
        fronts.append(socket)
    for socket in fronts:
        _constant(tree, socket)


def _constant(tree, socket):
    """No easing between the last front and the far value, so the jump is invisible."""
    action = tree.animation_data.action if tree.animation_data else None
    if action is None:
        return
    path = socket.path_from_id("default_value")
    for curve in _curves(action):
        if curve.data_path == path:
            points = curve.keyframe_points
            points[-2].interpolation = "CONSTANT"


def _curves(action):
    curves = getattr(action, "fcurves", None)
    if curves is not None:
        return curves
    out = []
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in strip.channelbags:
                out.extend(bag.fcurves)
    return out
