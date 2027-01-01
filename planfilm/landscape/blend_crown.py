"""Build the finished film's broadleaved trees in Blender (shape in ``tree_form``)."""

import bpy
import numpy as np

from . import tree_form

CONIFERS = ("cypress", "spruce")


def leaf_material(name, dark, light, through=0.34, underside=None):
    """Leaves in the shades between ``dark`` and ``light``, softly shaded and lit through.

    Every tree, every spray and every leaf is a little different."""
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*light, 1)
    mat.use_nodes = True
    tree = mat.node_tree
    new, link = tree.nodes.new, tree.links.new
    shader = tree.nodes["Principled BSDF"]
    shader.inputs["Roughness"].default_value = 0.5
    shader.inputs["Specular IOR Level"].default_value = 0.22
    leaf, one = new("ShaderNodeNewGeometry"), new("ShaderNodeObjectInfo")
    where = new("ShaderNodeTexCoord")
    patch = new("ShaderNodeTexNoise")
    patch.inputs["Scale"].default_value, patch.inputs["Detail"].default_value = 0.8, 2.0
    link(where.outputs["Object"], patch.inputs["Vector"])
    tone = new("ShaderNodeMix")
    tone.inputs[0].default_value = 0.45
    link(patch.outputs["Fac"], tone.inputs[2])
    link(leaf.outputs["Random Per Island"], tone.inputs[3])
    ramp = new("ShaderNodeValToRGB")
    for stop, place, color in zip(ramp.color_ramp.elements, (0.2, 0.8), (dark, light)):
        stop.position, stop.color = place, (*color, 1)
    link(tone.outputs[0], ramp.inputs[0])
    own = new("ShaderNodeHueSaturation")
    for key, low, high in (("Hue", 0.485, 0.512), ("Value", 0.8, 1.2)):
        span = new("ShaderNodeMapRange")
        span.inputs["To Min"].default_value, span.inputs["To Max"].default_value = low, high
        link(one.outputs["Random"], span.inputs["Value"])
        link(span.outputs[0], own.inputs[key])
    link(ramp.outputs[0], own.inputs["Color"])
    color = own.outputs[0]
    if underside:
        sides = new("ShaderNodeMixRGB")
        link(leaf.outputs["Backfacing"], sides.inputs[0])
        link(color, sides.inputs[1])
        sides.inputs[2].default_value = (*underside, 1)
        color = sides.outputs[0]
    link(color, shader.inputs["Base Color"])
    # A leaf faces partly the way its whole mass of foliage does.
    puff, world, blend = new("ShaderNodeAttribute"), new("ShaderNodeVectorTransform"), new("ShaderNodeMix")
    puff.attribute_name = "puff"
    world.vector_type, world.convert_from, world.convert_to = "NORMAL", "OBJECT", "WORLD"
    link(puff.outputs["Vector"], world.inputs[0])
    blend.data_type = "VECTOR"
    blend.inputs[0].default_value = 0.2 if underside else 0.6
    link(leaf.outputs["Normal"], blend.inputs[4])
    link(world.outputs[0], blend.inputs[5])
    even = new("ShaderNodeVectorMath")
    even.operation = "NORMALIZE"
    link(blend.outputs[1], even.inputs[0])
    link(even.outputs[0], shader.inputs["Normal"])
    behind, glow, mix = (new("ShaderNode" + n) for n in ("HueSaturation", "BsdfTranslucent", "MixShader"))
    behind.inputs["Hue"].default_value = 0.49
    behind.inputs["Saturation"].default_value, behind.inputs["Value"].default_value = 1.1, 1.5
    mix.inputs[0].default_value = through
    link(color, behind.inputs["Color"])
    link(behind.outputs[0], glow.inputs["Color"])
    link(shader.outputs[0], mix.inputs[1])
    link(glow.outputs[0], mix.inputs[2])
    link(mix.outputs[0], tree.nodes["Material Output"].inputs["Surface"])
    return mat


def _mesh(name, points, faces, mats, smooth=False):
    faces = np.asarray(faces, np.int32)
    mesh = bpy.data.meshes.new(name)
    mesh.vertices.add(len(points))
    mesh.vertices.foreach_set("co", np.asarray(points, np.float32).ravel())
    mesh.loops.add(faces.size)
    mesh.loops.foreach_set("vertex_index", faces.ravel())
    mesh.polygons.add(len(faces))
    mesh.polygons.foreach_set("loop_start", np.arange(0, faces.size, 4, dtype=np.int32))
    mesh.polygons.foreach_set("use_smooth", np.full(len(faces), smooth))
    for mat in mats:
        mesh.materials.append(mat)
    mesh.update(calc_edges=True)
    return mesh


def _soften(mesh, puff):
    mesh.attributes.new("puff", "FLOAT_VECTOR", "POINT").data.foreach_set("vector", puff.astype(np.float32).ravel())


def _object(model, name, points, faces, mat, smooth=False):
    obj = bpy.data.objects.new(name, _mesh(name, points, faces, (mat,), smooth))
    model.group.objects.link(obj)
    return obj


_SHRUB = tree_form.Habit(
    fork=0.8, radius=6.6, lobes=15, lobe=2.5, points=620, leaf=0.62, droop=1.1, grain=2.6
)
SHRUBS = 3


def shrubs(name, seed, bark, leaf):
    """Loose bushes of radius one, not yet in the scene; ``blend_meadow.scatter`` places them."""
    made = []
    for i in range(SHRUBS):
        form = tree_form.grow(seed + i, _SHRUB, 11.0)
        points, faces = tree_form.wood(form)
        green, blades, puff = tree_form.leaves(form, seed + i, _SHRUB, twigs=4, each=9, fine=True)
        mesh = _mesh(name, np.concatenate([points, green]) * 0.13, [*faces, *(blades + len(points))], (bark, leaf))
        mesh.polygons.foreach_set("material_index", np.repeat([0, 1], [len(faces), len(blades)]))
        _soften(mesh, np.concatenate([np.zeros_like(points), puff]))
        made.append(bpy.data.objects.new(name, mesh))
    return made


def accent(model, shape, seed, height, bark, leaf):
    points, faces, blades, quads, puff = tree_form.accent(shape, seed, height)
    trunk = _object(model, shape + " | Bark", points, faces, bark, smooth=True)
    crown = _object(model, shape + " | Crown", blades, quads, leaf)
    _soften(crown.data, puff)
    return trunk, crown


def conifer(model, name, seed, shape, bark, leaf, height=10.0):
    """[wood, foliage] of a cypress or a spruce."""
    points, faces, blades, quads, puff = getattr(tree_form, shape)(seed)
    trunk = _object(model, name + " | Bark", points * (height / 10), faces, bark, smooth=True)
    crown = _object(model, name + " | Crown", blades * (height / 10), quads, leaf)
    _soften(crown.data, puff)
    return [trunk, crown]


def broadleaf(model, name, seed, habit, bark, leaf, height=10.0, fine=False, parts=("Bark", "Crown")):
    """[wood, foliage] of one tree ``height`` metres high, the root flare at the origin."""
    scale = height / 10
    form = tree_form.grow(seed, habit)
    points, faces = tree_form.wood(form)
    trunk = _object(model, f"{name} | {parts[0]}", points * scale, faces, bark, smooth=True)
    points, faces, puff = tree_form.leaves(form, seed, habit, fine=fine)
    crown = _object(model, f"{name} | {parts[1]}", points * scale, faces, leaf)
    _soften(crown.data, puff)
    return [trunk, crown]
