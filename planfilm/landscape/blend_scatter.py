"""Many linked copies on points, each growing or landing at its own moment."""

import bpy
import numpy as np

from . import blend_wind

START, SPAN = "Growth start", "Growth span"


def scatter(group, name, sources, places, how="grow", fall=0.45, sway=0.0):
    """One light object. ``places`` are (point, euler, scale (x, y, z), late 0..1, pick).

    Everything stands from the first frame until ``time`` says when it comes.
    ``sway`` is how many degrees they give way to the wind."""
    if not places:
        return None
    kinds = bpy.data.collections.new(name + " | pieces")
    for i, obj in enumerate(sources):
        obj.name = f"{name} {i:02d}"
        for home in list(obj.users_collection):
            home.objects.unlink(obj)
        kinds.objects.link(obj)
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(places))
    columns = list(zip(*places))
    mesh.vertices.foreach_set("co", np.asarray(columns[0], np.float32).ravel())
    for key, kind, field, values in (
        ("turn", "FLOAT_VECTOR", "vector", columns[1]), ("size", "FLOAT_VECTOR", "vector", columns[2]),
        ("late", "FLOAT", "value", columns[3]), ("pick", "INT", "value", columns[4]),
    ):
        data = np.asarray(values, np.int32 if kind == "INT" else np.float32)
        mesh.attributes.new(key, kind, "POINT").data.foreach_set(field, data.ravel())
    for slot in sources[0].data.materials:
        mesh.materials.append(slot)
    obj = bpy.data.objects.new(name, mesh)
    group.objects.link(obj)
    nodes = bpy.data.node_groups.new(name, "GeometryNodeTree")
    for way in ("INPUT", "OUTPUT"):
        nodes.interface.new_socket("Geometry", in_out=way, socket_type="NodeSocketGeometry")
    new, link = nodes.nodes.new, nodes.links.new

    def read(key, kind):
        node = new("GeometryNodeInputNamedAttribute")
        node.data_type = kind
        node.inputs["Name"].default_value = key
        return next(s for s in node.outputs if s.enabled and s.name == "Attribute")

    def math(op, *values, clamp=False):
        node = new("ShaderNodeMath")
        node.operation, node.use_clamp = op, clamp
        for socket, value in zip(node.inputs, values):
            if isinstance(value, bpy.types.NodeSocket):
                link(value, socket)
            else:
                socket.default_value = value
        return node.outputs[0]

    def number(label, value):
        node = new("ShaderNodeValue")
        node.name, node.outputs[0].default_value = label, value
        return node.outputs[0]

    begin = math("ADD", number(START, -1e6), math("MULTIPLY", read("late", "FLOAT"), number(SPAN, 0.0)))
    done = math("DIVIDE", math("SUBTRACT", new("GeometryNodeInputSceneTime").outputs["Frame"], begin), 10.0, clamp=True)
    source, copies = new("GeometryNodeCollectionInfo"), new("GeometryNodeInstanceOnPoints")
    source.inputs["Collection"].default_value = kinds
    source.inputs["Separate Children"].default_value = source.inputs["Reset Children"].default_value = True
    copies.inputs["Pick Instance"].default_value = True
    points = new("NodeGroupInput").outputs[0]
    if how == "drop":
        amount = math("GREATER_THAN", done, 0.0)
        left = math("SUBTRACT", 1.0, math("MULTIPLY", done, math("SUBTRACT", 2.0, done)))
        lift, moved = new("ShaderNodeCombineXYZ"), new("GeometryNodeSetPosition")
        link(math("MULTIPLY", left, fall), lift.inputs[2])
        link(points, moved.inputs["Geometry"])
        link(lift.outputs[0], moved.inputs["Offset"])
        points = moved.outputs[0]
    else:
        amount = math("MULTIPLY", done, math("SUBTRACT", 2.0, done))
    size, turn = new("ShaderNodeVectorMath"), new("FunctionNodeEulerToRotation")
    size.operation = "SCALE"
    link(read("size", "FLOAT_VECTOR"), size.inputs[0])
    link(amount, size.inputs["Scale"])
    link(read("turn", "FLOAT_VECTOR"), turn.inputs[0])
    for value, socket in (
        (points, copies.inputs["Points"]), (source.outputs[0], copies.inputs["Instance"]),
        (read("pick", "INT"), copies.inputs["Instance Index"]), (blend_wind.sway(nodes, turn.outputs[0], sway) if sway else turn.outputs[0], copies.inputs["Rotation"]),
        (size.outputs[0], copies.inputs["Scale"]), (math("GREATER_THAN", amount, 0.0), copies.inputs["Selection"]),
        (copies.outputs[0], new("NodeGroupOutput").inputs[0]),
    ):
        link(value, socket)
    obj.modifiers.new("Scatter", "NODES").node_group = nodes
    obj["scatter"] = True
    return obj


def time(obj, start, span):
    """The first copy comes at ``start``, the last one ``span`` frames later."""
    for mod in obj.modifiers:
        if mod.type == "NODES":
            mod.node_group.nodes[START].outputs[0].default_value = start
            mod.node_group.nodes[SPAN].outputs[0].default_value = span
