"""A light wind: linked copies of plants lean with gusts that travel over the garden.

The copies turn about their own foot, where they are placed on their points; no plant is bent.
The time is a number in the node groups and not the clock of the scene: in views from a room it
stands still, so Cycles keeps the garden it has."""

import math

import bpy
from mathutils import Vector

from planfilm.shared.blend import curves

SECONDS = "Wind seconds"
WAY = (0.8, 0.6)  # where it blows to
GUST = 0.17  # waves of a gust in a metre
PACE = 1.1  # metres a gust travels in a second
TALL, ROOT, WIDE, BENT = 5.5, 0.2, 0.6, 2.2  # metres of smoke: height, radius at the pot, what it gains, how far it bends
LEAN, FLUTTER = 1.5, 0.22  # of the degrees a plant gives way: the gust, and the tremble of each copy


def sway(nodes, rotation, degrees):
    """The socket of a copy's rotation, leaning by up to about ``degrees``."""
    new, link = nodes.nodes.new, nodes.links.new

    def calc(op, *values):
        node = new("ShaderNodeMath")
        node.operation = op
        for socket, value in zip(node.inputs, values):
            if isinstance(value, bpy.types.NodeSocket):
                link(value, socket)
            else:
                socket.default_value = value
        return node.outputs[0]

    clock = new("ShaderNodeValue")
    clock.name, clock.outputs[0].default_value = SECONDS, 0.0
    place, drift, moved = new("GeometryNodeInputPosition"), new("ShaderNodeCombineXYZ"), new("ShaderNodeVectorMath")
    for axis, part in enumerate(WAY):
        link(calc("MULTIPLY", clock.outputs[0], -PACE * part), drift.inputs[axis])
    link(place.outputs[0], moved.inputs[0])
    link(drift.outputs[0], moved.inputs[1])
    noise = new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = GUST, 1.0
    link(moved.outputs[0], noise.inputs["Vector"])
    own = new("FunctionNodeRandomValue")
    phase = next(s for s in own.outputs if s.enabled)
    wave = calc("SINE", calc("ADD", calc("MULTIPLY", clock.outputs[0], math.tau * 0.8), calc("MULTIPLY", phase, math.tau)))
    lean = calc("ADD", calc("MULTIPLY", calc("SUBTRACT", noise.outputs[0], 0.5), 2 * LEAN), calc("MULTIPLY", wave, FLUTTER))
    turn, out = new("FunctionNodeAxisAngleToRotation"), new("FunctionNodeRotateRotation")
    turn.inputs["Axis"].default_value = (-WAY[1], WAY[0], 0.0)
    link(calc("MULTIPLY", lean, math.radians(degrees)), turn.inputs["Angle"])
    out.rotation_space = "GLOBAL"
    link(rotation, out.inputs[0])
    link(turn.outputs[0], out.inputs[1])
    return out.outputs[0]


def blow(seconds):
    """Every plant as it leans at this moment."""
    for group in (*bpy.data.node_groups, *(m.node_tree for m in bpy.data.materials if m.node_tree)):
        node = group.nodes.get(SECONDS)
        if node and node.outputs[0].default_value != seconds:
            node.outputs[0].default_value = seconds


def smoke(scene):
    """A thin line of smoke over the chimney, or None on a house without one."""
    pots = [o for o in scene.objects if o.type == "MESH" and " chimney" in o.name]
    if not pots:
        return None
    corners = []
    for o in pots:
        # It is still up in the air on the first frame: measure it where it lands.
        way = [c for c in curves(o) if c.data_path == "location" and c.array_index == 2]
        drop = way[0].keyframe_points[-1].co.y - o.location.z if way else 0.0
        corners += [o.matrix_basis @ v.co + Vector((0, 0, drop)) for v in o.data.vertices]
    top = max(v.z for v in corners)
    rim = [v for v in corners if v.z > top - 0.05]
    foot = sum(rim, Vector()) / len(rim)
    points, faces, sides = [], [], 12
    for k in range(13):
        h = k / 12
        for s in range(sides):
            a, r = math.tau * s / sides, 1.08 * (ROOT + WIDE * h)
            points.append((WAY[0] * BENT * h ** 1.6 + r * math.cos(a), WAY[1] * BENT * h ** 1.6 + r * math.sin(a), TALL * h))
        if k:
            low, high = (k - 1) * sides, k * sides
            faces += [(low + s, low + (s + 1) % sides, high + (s + 1) % sides, high + s) for s in range(sides)]
    faces += [tuple(reversed(range(sides))), tuple(range(12 * sides, 13 * sides))]
    mesh = bpy.data.meshes.new("Chimney smoke")
    mesh.from_pydata(points, [], faces)
    mesh.materials.append(_haze())
    obj = bpy.data.objects.new("Chimney smoke", mesh)
    obj.location = foot
    obj.visible_shadow = False
    scene.collection.objects.link(obj)
    return obj


def _haze():
    mat = bpy.data.materials.new("chimney_smoke")
    mat.use_nodes = True
    nodes, link = mat.node_tree.nodes, mat.node_tree.links.new
    nodes.clear()

    def calc(op, *values, clamp=False):
        node = nodes.new("ShaderNodeMath")
        node.operation, node.use_clamp = op, clamp
        for socket, value in zip(node.inputs, values):
            if isinstance(value, bpy.types.NodeSocket):
                link(value, socket)
            else:
                socket.default_value = value
        return node.outputs[0]

    clock = nodes.new("ShaderNodeValue")
    clock.name, clock.outputs[0].default_value = SECONDS, 0.0
    place, axes = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeSeparateXYZ")
    link(place.outputs["Object"], axes.inputs[0])
    up = calc("DIVIDE", axes.outputs[2], TALL, clamp=True)
    bend = calc("MULTIPLY", calc("POWER", up, 1.6), BENT)
    aside = [calc("SUBTRACT", axes.outputs[k], calc("MULTIPLY", bend, WAY[k])) for k in (0, 1)]
    wide = calc("ADD", ROOT, calc("MULTIPLY", up, WIDE))
    out = calc("DIVIDE", calc("SQRT", calc("ADD", calc("MULTIPLY", aside[0], aside[0]), calc("MULTIPLY", aside[1], aside[1]))), wide)
    moved, noise = nodes.new("ShaderNodeCombineXYZ"), nodes.new("ShaderNodeTexNoise")
    # The curls rise and are drawn out on their way.
    for k, value in enumerate((aside[0], aside[1], calc("SUBTRACT", calc("MULTIPLY", axes.outputs[2], 0.55), calc("MULTIPLY", clock.outputs[0], 0.5)))):
        link(value, moved.inputs[k])
    link(moved.outputs[0], noise.inputs["Vector"])
    noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 2.6, 3.0
    noise.inputs["Distortion"].default_value = 0.6
    curls = calc("MULTIPLY", calc("SUBTRACT", noise.outputs[0], 0.42), 4.0, clamp=True)
    edge = calc("SUBTRACT", 1.0, out, clamp=True)
    thin = calc("POWER", calc("DIVIDE", ROOT, wide), 1.25)
    fade = calc("POWER", calc("SUBTRACT", 1.0, up, clamp=True), 1.1)
    dense = calc("MULTIPLY", calc("MULTIPLY", curls, edge), calc("MULTIPLY", calc("MULTIPLY", thin, fade), 12.0))
    haze, target = nodes.new("ShaderNodeVolumePrincipled"), nodes.new("ShaderNodeOutputMaterial")
    haze.inputs["Color"].default_value = (0.82, 0.84, 0.88, 1.0)
    link(dense, haze.inputs["Density"])
    link(haze.outputs[0], target.inputs["Volume"])
    return mat
