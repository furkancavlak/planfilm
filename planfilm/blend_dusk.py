"""Optional architectural lighting study on the same tour geometry."""

import bpy
from planfilm.blend_lighting import area
from mathutils import Vector


def dusk(scene, model, levels, entry):
    """Cool the sky, then balance room spill against low-level landscape lights."""
    world = scene.world.node_tree
    bg = world.nodes.get("Background")
    if bg.inputs["Color"].is_linked:
        feed = bg.inputs["Color"].links[0].from_socket
        tint = world.nodes.new("ShaderNodeVectorMath")
        tint.operation = "MULTIPLY"
        tint.inputs[1].default_value = (0.37, 0.61, 1.0)
        world.links.new(feed, tint.inputs[0])
        world.links.new(tint.outputs["Vector"], bg.inputs[0])
    else:
        bg.inputs["Color"].default_value = (0.25, 0.49, 0.93, 1)
    bg.inputs["Strength"].default_value = 0.94
    scene.view_settings.exposure = 0.98
    scene.view_settings.look = "AgX - Medium High Contrast"
    for light in bpy.data.lights:
        if light.type == "SUN":
            light.animation_data_clear()
            light.energy = 0.39
            light.color = (0.73, 0.81, 1.0)
            light.angle = 0.38
        elif light.type == "POINT":
            light.energy = 19
            light.color = (1, 0.52, 0.19)
        elif light.type == "AREA":
            light.color = (1, 0.63, 0.33)
            if light.energy > 30:
                light.energy = 42
    shader = model.materials["light"].node_tree.nodes.get("Principled BSDF")
    shader.inputs["Emission Strength"].default_value = 8.0
    shader.inputs["Emission Color"].default_value = (1, 0.53, 0.18, 1)
    model.collection("12 | Dusk")
    z = 0
    for n, level in enumerate(levels):
        for room in level["rooms"]:
            u, v, w, d = room["rect"]
            if min(w, d) < 1.25:
                continue
            if room["kind"] == "terrace":
                if n == len(levels) - 1 and not u < entry[0] < u + w:
                    continue
                power = 42
            else:
                power = min(140, w * d * (6.5 if n else 5.6))
            area(
                model, (u + w / 2, -v - d / 2, z + level["height"] - 0.36), min(w, d) * 0.55, power
            )
            model.group.objects[-1].data.color = (1, 0.61, 0.33)
            model.group.objects[-1].visible_glossy = False
        z += level["height"]

    garden_lights(scene, model, levels, entry)


def garden_lights(scene, model, levels, entry, gain=1.0):
    """Warm low-level grazers under the grove, along the front wall and at the entry."""

    def wash(x, y, height, dx, dy, watt, spread):
        lamp = bpy.data.lights.new("Garden | graze", "SPOT")
        lamp.energy = watt * gain
        lamp.color = (1, 0.60, 0.28)
        lamp.spot_size = spread
        lamp.spot_blend = 0.83
        lamp.shadow_soft_size = 0.096
        obj = bpy.data.objects.new(lamp.name, lamp)
        obj.location = (x, -y, 0.24)
        obj.rotation_euler = Vector((dx, -dy, height)).to_track_quat("-Z", "Y").to_euler()
        model.group.objects.link(obj)

    for obj in scene.objects:
        if obj.type == "EMPTY" and obj.users_collection[0].name.startswith("Grove"):
            x, y, _ = obj.location
            wash(x - 1.05, -y + 1.04, 2.8, 1.05, -1.04, 250, 1.39)
    for u, v, p, q, _ in levels[0]["walls"]:
        if abs(q - v) < 0.01 and q >= entry[1] - 0.08 and abs(p - u) > 4.15:
            for x in (min(u, p) + 0.48, max(u, p) - 0.48):
                wash(x, v + 0.73, 2.15, 0, -0.72, 126, 1.39)
    for sign in (-1, 1):
        wash(entry[0] + sign * 1.63, entry[1] + 3.86, 0.8, sign * 0.2, -0.56, 41, 1.26)
