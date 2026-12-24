"""Light, exposure and upright camera of the edited film (see settings.py).

The build clock, the furniture and the garden are the edited film's own; this module
replaces the sky, the sun and the exposure of each camera setup.
"""

import math
import os
import tempfile
from pathlib import Path

import bpy
from mathutils import Vector

from planfilm import edit, film_shots, film_style

from . import settings
from .blend_rooms import curves

SKY = "daylight/afternoon.hdr"
# Horizontal position of the brightest cloud in that sky, in degrees of the picture.
SKY_BRIGHT = 220.6
TREES = ("Crown", "Bark")


class Film:
    """State of one render: the plan's box, the lamps and the setup that is lit now.

    ``show(scene, setup, i)`` sets the scene time and the camera of a frame."""

    def __init__(self, scene, plan, cuts, show):
        self.plan = plan
        self.show = show
        boxes = [settings.box(level) for level in plan["floors"] if level["walls"]]
        self.box = tuple(f(b[k] for b in boxes) for k, f in enumerate((min, min, max, max)))
        self.height = sum(level["height"] for level in plan["floors"])
        self.number = None
        self.exposure = 0.0
        self.lamps = {}
        for obj in scene.objects:
            if obj.type == "LIGHT" and obj.name.startswith(("Softbox", "Window sky", "Explore | Downlight")):
                keyed = [
                    p.co.y
                    for c in curves(obj.data)
                    if c.data_path == "energy"
                    for p in c.keyframe_points
                ]
                self.lamps[obj.name] = max([obj.data.energy, *keyed])
        self.lit = None
        hidden = film_shots.hidden_trees(plan, cuts)
        root = scene.objects.get("Forest reveal")
        for obj in root.children if root else ():
            x, y = obj.location.x, -obj.location.y
            if any(abs(x - a) < 0.01 and abs(y - b) < 0.01 for a, b in hidden):
                for curve in list(curves(obj)):
                    if curve.data_path == "hide_render":
                        curve.mute = True
                obj.hide_render = True
        print(f"PlanFilm: evin önünü kapatan {len(hidden)} ağaç filme alınmadı", flush=True)


def _direction(bearing, elevation):
    a, e = math.radians(bearing), math.radians(elevation)
    return Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))


def _clear_keys(owner, path):
    for curve in list(curves(owner)):
        if curve.data_path == path:
            for point in reversed(list(curve.keyframe_points)):
                curve.keyframe_points.remove(point)


def sky(scene, light):
    """The photographed sky in the light's colours, or a gradient when it is not installed."""
    from planfilm.blend_materials import material_root

    name = "Film sky"
    world = bpy.data.worlds.get(name)
    if world is None:
        world = bpy.data.worlds.new(name)
        world.use_nodes = True
        nodes, link = world.node_tree.nodes, world.node_tree.links.new
        nodes.clear()
        coords = nodes.new("ShaderNodeTexCoord")
        turn = nodes.new("ShaderNodeMapping")
        cap = nodes.new("ShaderNodeVectorMath")
        cap.operation = "MINIMUM"
        depth = nodes.new("ShaderNodeHueSaturation")
        depth.name = "Depth"
        tint = nodes.new("ShaderNodeVectorMath")
        tint.name, tint.operation = "Tint", "MULTIPLY"
        link(depth.outputs[0], tint.inputs[0])
        back = nodes.new("ShaderNodeBackground")
        link(tint.outputs[0], back.inputs["Color"])
        out = nodes.new("ShaderNodeOutputWorld")
        towards = math.atan2(
            math.cos(math.radians(settings.SKY_BEARING)),
            math.sin(math.radians(settings.SKY_BEARING)),
        )
        path = Path(material_root()) / SKY
        if path.is_file():
            picture = nodes.new("ShaderNodeTexEnvironment")
            picture.image = bpy.data.images.load(str(path), check_existing=True)
            turn.inputs["Rotation"].default_value[2] = (
                -(SKY_BRIGHT / 360 - 0.5) * math.tau - towards
            )
            link(coords.outputs["Generated"], turn.inputs["Vector"])
            link(turn.outputs[0], picture.inputs["Vector"])
            # The photographed sun is cut; the lamp is the only sun.
            cap.inputs[1].default_value = (30.0,) * 3
            link(picture.outputs[0], cap.inputs[0])
            link(cap.outputs[0], depth.inputs["Color"])
        else:
            # A soft gradient: pale and warm at the horizon, blue overhead.
            split = nodes.new("ShaderNodeSeparateXYZ")
            ramp = nodes.new("ShaderNodeValToRGB")
            stops = ramp.color_ramp.elements
            stops[0].position, stops[0].color = 0.0, (0.95, 0.80, 0.62, 1)
            stops[1].position, stops[1].color = 0.75, (0.16, 0.30, 0.62, 1)
            middle = stops.new(0.16)
            middle.color = (0.55, 0.66, 0.82, 1)
            link(coords.outputs["Generated"], split.inputs[0])
            link(split.outputs[2], ramp.inputs[0])
            link(ramp.outputs[0], depth.inputs["Color"])
        link(back.outputs[0], out.inputs["Surface"])
    nodes = world.node_tree.nodes
    nodes["Background"].inputs["Strength"].default_value = light["sky"]
    nodes["Depth"].inputs["Saturation"].default_value = light["depth"]
    nodes["Tint"].inputs[1].default_value = light["tint"]
    scene.world = world


def sun(scene, film, bearing, elevation, power, color):
    """One sun. Trees that would shade the house keep their leaves but lose the shadow."""
    towards = _direction(bearing or 0, elevation)
    lamp = None
    for obj in scene.objects:
        if obj.type == "LIGHT" and obj.name in ("Afternoon", "West light"):
            for owner in (obj, obj.data):
                owner.animation_data_clear()
            obj.data.energy = 0
            if obj.name == "Afternoon":
                lamp = obj
        elif obj.name.startswith("Sun filter"):
            obj.visible_shadow = False
    lamp.rotation_euler = (-towards).to_track_quat("-Z", "Y").to_euler()
    lamp.data.energy = 0 if bearing is None else power
    lamp.data.color = color
    lamp.data.angle = math.radians(0.8)
    left, back, right, front = film.box
    points = [
        Vector((x, -y, z))
        for x in (left, (left + right) / 2, right)
        for y in (back, (back + front) / 2, front)
        for z in (0.3, 1.6, film.height - 0.2, film.height + 1.2)
    ]
    # The front garden, where the outside cameras look.
    points += [
        Vector((left + (right - left) * u, -(front + y), 0.0))
        for u in (-0.4, 0.0, 0.5, 1.0, 1.4)
        for y in (3, 7, 11)
    ]
    for obj in scene.objects:
        if obj.type != "MESH" or not any(t in obj.name for t in TREES):
            continue
        scale, foot = obj.matrix_world.to_scale().x, obj.matrix_world.translation
        crown = [foot + Vector((0, 0, h * scale)) for h in (2.5, 4.5, 6.5, 8.5, 10.5)]
        obj.visible_shadow = not any(
            (h - p).cross(towards).length < 3.4 * scale and (h - p).dot(towards) > 0
            for p in points
            for h in crown
        )


def _meter(scene, film, target):
    """Set the exposure from small test pictures: rooms to ``target``, outside only down."""
    render, view = scene.render, scene.view_settings
    saved = render.resolution_percentage, render.filepath
    stops, steps = 0.0, 3 if target else 2
    with tempfile.TemporaryDirectory(prefix="planfilm-") as folder:
        render.resolution_percentage = max(1, round(24000 / render.resolution_x))
        render.filepath = os.path.join(folder, "meter.png")
        for _ in range(steps):
            view.exposure = stops
            bpy.ops.render.render(write_still=True)
            image = bpy.data.images.load(render.filepath, check_existing=False)
            px = image.pixels[:]
            bpy.data.images.remove(image)
            light = [
                0.2126 * px[k] + 0.7152 * px[k + 1] + 0.0722 * px[k + 2]
                for k in range(0, len(px), 4)
            ]
            stops = settings.meter(light, stops, target)
    render.resolution_percentage, render.filepath = saved
    film.exposure = stops
    print(f"PlanFilm: pozlama {stops:.2f}", flush=True)


def _light(scene, film, setup, light, yaw):
    room = setup.room is not None and not setup.outside
    view = scene.view_settings
    view.look = "AgX - Medium High Contrast"
    if hasattr(view, "use_white_balance"):
        view.use_white_balance = room
        if room:
            view.white_balance_temperature = 5600
            view.white_balance_tint = 10
    if room:
        level = film.plan["floors"][setup.floor or 0]
        bearing = settings.room_sun(level, setup.room, yaw)
    else:
        bearing = light["bearing"]
    sky(scene, light)
    sun(scene, film, bearing if light["power"] else None, light["elevation"], light["power"], light["color"])
    if setup.subject != "build" and film.lit != light["lamps"]:
        for name, energy in film.lamps.items():
            lamp = scene.objects[name].data
            lamp.animation_data_clear()
            lamp.energy = energy * light["lamps"]
        film.lit = light["lamps"]


def _stand(scene, setup, i):
    """A level camera with a shifted lens keeps door frames and corners vertical."""
    pose = edit.pose(setup, i)
    camera = scene.camera
    camera.data.shift_y = 0
    if setup.subject != "build" and abs(pose.pitch) < film_style.UPRIGHT:
        camera.rotation_euler.x = math.radians(90)
        camera.data.shift_y = (
            math.tan(math.radians(pose.pitch)) * camera.data.lens / camera.data.sensor_width
        )


def place(scene, film, setup, i):
    """Show, light and frame local frame ``i`` of a setup.

    A setup is lit and measured once, at its middle, so every frame of it is alike."""
    if setup.subject == "plan":
        film.show(scene, setup, i)
        return
    room = setup.room is not None and not setup.outside
    light = settings.scene_light(film.plan, room)
    if film.number != setup.number:
        film.number = setup.number
        middle = setup.frames // 2
        film.show(scene, setup, middle)
        _stand(scene, setup, middle)
        _clear_keys(scene, "cycles.film_exposure")
        scene.cycles.film_exposure = light["exposure"]
        _light(scene, film, setup, light, edit.pose(setup, middle).yaw)
        _meter(scene, film, light.get("target", settings.METER["target"]) if room else None)
    film.show(scene, setup, i)
    _stand(scene, setup, i)
    scene.cycles.film_exposure = light["exposure"]
    scene.view_settings.exposure = film.exposure
