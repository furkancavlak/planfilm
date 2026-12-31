"""Light the arranger's fixtures once the finished house is in place."""

import bpy

from planfilm.furniture import packs
from planfilm.furniture.blend import blend_packs

from . import lamps
from .blend_rooms import LIGHT_PRESETS


def _shade(mat, fade, emission):
    """Let shadow rays through the shade while the base still casts a shadow."""
    tree = mat.node_tree
    output = tree.get_output_node("CYCLES")
    if not output or not output.inputs["Surface"].is_linked:
        return
    surface = output.inputs["Surface"]
    link = tree.links.new
    # The joined mesh spans 0..1 in Generated Z even when the item is stretched.
    coords = tree.nodes.new("ShaderNodeTexCoord")
    axes = tree.nodes.new("ShaderNodeSeparateXYZ")
    mask = tree.nodes.new("ShaderNodeMapRange")
    mask.clamp = True
    mask.inputs["From Min"].default_value, mask.inputs["From Max"].default_value = fade
    link(coords.outputs["Generated"], axes.inputs[0])
    link(axes.outputs["Z"], mask.inputs["Value"])
    if emission:
        bsdf = blend_packs.glow(mat, True, tint=lamps.WARM)
        if bsdf:
            strength = tree.nodes.new("ShaderNodeMath")
            strength.name, strength.operation = "Lamp glow", "MULTIPLY"
            strength.inputs[1].default_value = emission
            link(mask.outputs[0], strength.inputs[0])
            link(strength.outputs[0], bsdf.inputs["Emission Strength"])

    # A closed glTF shade can otherwise swallow the entire point source.
    rays = tree.nodes.new("ShaderNodeLightPath")
    shadow = tree.nodes.new("ShaderNodeMath")
    shadow.operation = "MULTIPLY"
    link(rays.outputs["Is Shadow Ray"], shadow.inputs[0])
    link(mask.outputs[0], shadow.inputs[1])
    clear = tree.nodes.new("ShaderNodeBsdfTransparent")
    clear.inputs["Color"].default_value = (0.85, 0.85, 0.85, 1)
    mix = tree.nodes.new("ShaderNodeMixShader")
    link(shadow.outputs[0], mix.inputs[0])
    link(surface.links[0].from_socket, mix.inputs[1])
    link(clear.outputs[0], mix.inputs[2])
    link(mix.outputs[0], surface)


def _light(scene, obj, bulb, watts, spec):
    for slot in obj.material_slots:
        mat = slot.material
        if not mat or not mat.node_tree:
            continue
        # The mesh and its original materials also belong to other placements.
        slot.link = "OBJECT"
        slot.material = mat.copy()
        emit = not spec.get("glow") or blend_packs.glows(mat, spec)
        _shade(slot.material, bulb.fade, bulb.glow if emit else 0)

    data = bpy.data.lights.new("Pack lamp", "POINT")
    data.energy = watts
    data.color = lamps.WARM
    data.shadow_soft_size = bulb.radius
    light = bpy.data.objects.new("Pack lamp", data)
    scene.collection.objects.link(light)
    light.parent = obj
    light.location = (0, 0, max(c[2] for c in obj.bound_box) * bulb.height)
    light.visible_glossy = False


def setup(scene, plan, time):
    """Call once at the first finished shot, after the ceiling and furniture have settled."""
    if not lamps.evening(time):
        return {}
    pack = packs.load(plan)
    if pack:
        bulbs = lamps.bulbs(pack, LIGHT_PRESETS[time].pendant_power)
        for obj in list(scene.objects):
            name = obj.get("film_model")
            if name in bulbs and not obj.hide_render:
                _light(scene, obj, *bulbs[name], pack["assets"][name])
        bpy.context.view_layer.update()
    lights = (
        (obj.name, getattr(obj.data, "size", 0), obj.data.energy, obj.matrix_world.translation)
        for obj in scene.objects if obj.type == "LIGHT" and not obj.hide_render
    )
    return lamps.panels(plan, lights)
