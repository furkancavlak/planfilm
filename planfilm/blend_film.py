"""Light, exposure and upright camera of a film style (see film_style.py).

Runs only for the edited film of a plan that chose a style. The build clock, the
furniture and the garden are the edited film's own; this module replaces the sky, the
sun and the exposure of each camera setup.
"""

import math
import os
import tempfile
from pathlib import Path

from planfilm import blend_lighting
import bpy
from planfilm import edit, film_shots, film_style
from mathutils import Vector

SKY = "daylight/afternoon.hdr"
# Horizontal position of the brightest cloud in that sky, in degrees of the picture.
SKY_BRIGHT = 220.6
TREES = ("Crown", "Bark")


class Film:
    """State of one render: the plan's box, the lamps and the setup that is lit now."""

    def __init__(self, scene, plan, cuts):
        self.level = plan["floors"][0]
        self.box = film_style.box(self.level)
        self.number = None
        self.exposure = 0.0
        self.lamps = {}
        for obj in scene.objects:
            if obj.type == "LIGHT" and obj.name.startswith(("Softbox", "Window sky")):
                keyed = [
                    p.co.y
                    for c in blend_lighting._curves(obj.data)
                    if c.data_path == "energy"
                    for p in c.keyframe_points
                ]
                self.lamps[obj.name] = max([obj.data.energy, *keyed])
        self.dimmed = False
        hidden = film_shots.hidden_trees(plan, cuts)
        root = scene.objects.get("Forest reveal")
        for obj in root.children if root else ():
            x, y = obj.location.x, -obj.location.y
            if any(abs(x - a) < 0.01 and abs(y - b) < 0.01 for a, b in hidden):
                for curve in list(blend_lighting._curves(obj)):
                    if curve.data_path == "hide_render":
                        curve.mute = True
                obj.hide_render = True
        print(f"PlanFilm: evin önünü kapatan {len(hidden)} ağaç filme alınmadı", flush=True)


def _direction(bearing, elevation):
    a, e = math.radians(bearing), math.radians(elevation)
    return Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))


def _clear_keys(owner, path):
    for curve in list(blend_lighting._curves(owner)):
        if curve.data_path == path:
            for point in reversed(list(curve.keyframe_points)):
                curve.keyframe_points.remove(point)


def sky(scene, strength):
    """The photographed evening sky, or Blender's own sky when it is not installed."""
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
        back = nodes.new("ShaderNodeBackground")
        out = nodes.new("ShaderNodeOutputWorld")
        towards = math.atan2(
            math.cos(math.radians(film_style.SKY_BEARING)),
            math.sin(math.radians(film_style.SKY_BEARING)),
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
            link(cap.outputs[0], back.inputs["Color"])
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
            link(ramp.outputs[0], back.inputs["Color"])
        link(back.outputs[0], out.inputs["Surface"])
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = strength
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
        for z in (0.3, 1.6, 2.8, 4.2)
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


def _meter(scene, film):
    """Set the room's exposure from three small test pictures."""
    render, view = scene.render, scene.view_settings
    saved = render.resolution_percentage, render.filepath
    stops = 0.0
    with tempfile.TemporaryDirectory(prefix="planfilm-") as folder:
        render.resolution_percentage = max(1, round(24000 / render.resolution_x))
        render.filepath = os.path.join(folder, "meter.png")
        for _ in range(3):
            view.exposure = stops
            bpy.ops.render.render(write_still=True)
            image = bpy.data.images.load(render.filepath, check_existing=False)
            px = image.pixels[:]
            bpy.data.images.remove(image)
            light = [
                0.2126 * px[k] + 0.7152 * px[k + 1] + 0.0722 * px[k + 2]
                for k in range(0, len(px), 4)
            ]
            stops, _ = film_style.meter(light, stops)
    render.resolution_percentage, render.filepath = saved
    film.exposure = stops
    print(f"PlanFilm: oda pozlaması {stops:.2f}", flush=True)


def _light(scene, film, setup, yaw):
    room = setup.room is not None and not setup.outside
    view = scene.view_settings
    view.look = "AgX - Medium High Contrast"
    if hasattr(view, "use_white_balance"):
        view.use_white_balance = room
        if room:
            view.white_balance_temperature = 5600
            view.white_balance_tint = 10
    if room:
        k = film_style.INSIDE
        bearing = film_style.room_sun(film.level, setup.room, yaw)
    else:
        k = film_style.OUTSIDE
        bearing = k["bearing"]
    sky(scene, k["sky"])
    sun(scene, film, bearing, k["elevation"], k["power"], k["color"])
    if setup.subject != "build" and not film.dimmed:
        for name, energy in film.lamps.items():
            lamp = scene.objects[name].data
            lamp.animation_data_clear()
            lamp.energy = energy * film_style.LAMPS
        film.dimmed = True


def place(scene, film, setup, i):
    """Light and frame local frame ``i`` of a setup, after the edited film placed it."""
    if setup.subject == "plan":
        return
    room = setup.room is not None and not setup.outside
    pose = edit.pose(setup, i)
    camera = scene.camera
    camera.data.shift_y = 0
    if setup.subject != "build" and abs(pose.pitch) < film_style.UPRIGHT:
        # A level camera with a shifted lens keeps door frames and corners vertical.
        camera.rotation_euler.x = math.radians(90)
        camera.data.shift_y = (
            math.tan(math.radians(pose.pitch)) * camera.data.lens / camera.data.sensor_width
        )
    _clear_keys(scene, "cycles.film_exposure")
    scene.cycles.film_exposure = (film_style.INSIDE if room else film_style.OUTSIDE)["exposure"]
    if film.number != setup.number:
        film.number = setup.number
        _light(scene, film, setup, edit.pose(setup, setup.frames // 2).yaw)
        film.exposure = 0.0
        if room:
            _meter(scene, film)
    scene.view_settings.exposure = film.exposure
