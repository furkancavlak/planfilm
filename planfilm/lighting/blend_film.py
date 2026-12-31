"""Light and exposure of the edited film (see settings.py).

The build clock, the furniture and the garden are the edited film's own; this module
replaces the sky, the sun and the exposure of each camera setup.
"""

import math
import os
import tempfile
import types
from pathlib import Path

import bpy
from mathutils import Vector

from planfilm.shared.blend import curves

from . import nightfall, settings, sun_path

SKY = "daylight/afternoon.hdr"
# Horizontal position of the brightest cloud in that sky, in degrees of the picture.
SKY_BRIGHT = 220.6
TREES = ("Crown", "Bark")


class Film:
    """State of one render: the plan's box, the lamps and the setup that is lit now.

    ``show(scene, setup, i)`` sets the scene time and the camera of a frame. ``side`` is the
    corner the film looks at (1 left, -1 right of the front); the sun stands behind it."""

    def __init__(self, scene, plan, show, side=1):
        self.plan = plan
        self.side = side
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
        self.panels = None
        self.added = None
        self.way = None  # exposures outside and inside, of the view through the front door
        self.night = None  # a blend_nightfall.Nightfall when the film ends in the evening


def _direction(bearing, elevation):
    a, e = math.radians(bearing), math.radians(elevation)
    return Vector((math.sin(a) * math.cos(e), math.cos(a) * math.cos(e), math.sin(e)))


def _clear_keys(owner, path):
    for curve in list(curves(owner)):
        if curve.data_path == path:
            for point in reversed(list(curve.keyframe_points)):
                curve.keyframe_points.remove(point)


def sky(scene, light, side=1):
    """The photographed sky in the light's colours, or a gradient when it is not installed."""
    from planfilm.materials.blend import material_root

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
            side * math.sin(math.radians(settings.SKY_BEARING)),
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


def _aim(lamp, towards, power, color, angle):
    lamp.rotation_euler = (-towards).to_track_quat("-Z", "Y").to_euler()
    lamp.data.energy = power
    lamp.data.color = color
    lamp.data.angle = math.radians(angle)


def sun(scene, film, bearing, elevation, power, color, angle):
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
    _aim(lamp, towards, 0 if bearing is None else power, color, angle)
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


def _picture(scene, folder, filename):
    scene.render.filepath = os.path.join(folder, filename)
    bpy.ops.render.render(write_still=True)
    image = bpy.data.images.load(scene.render.filepath, check_existing=False)
    try:
        px = image.pixels[:]
    finally:
        bpy.data.images.remove(image)
    return [
        0.2126 * px[k] + 0.7152 * px[k + 1] + 0.0722 * px[k + 2]
        for k in range(0, len(px), 4)
    ]


def _windows(panels, share):
    for lamp, energy in panels:
        lamp.energy = energy * share


def _room_meter(scene, folder, light, panels):
    image = scene.render.image_settings
    saved = image.file_format, image.color_mode, image.color_depth
    scene.view_settings.exposure = 0.0
    scene.cycles.film_exposure = 1.0
    scene.cycles.use_denoising = True
    try:
        image.file_format = "OPEN_EXR"
        image.color_depth = "32"
        _windows(panels, 0.0)
        base = _picture(scene, folder, "base.exr")
        fill = None
        if panels:
            # Subtraction isolates the panels without counting emissive surfaces twice.
            _windows(panels, 1.0)
            full = _picture(scene, folder, "full.exr")
            fill = [max(0.0, b - a) for a, b in zip(base, full, strict=True)]
    finally:
        image.file_format, image.color_mode, image.color_depth = saved

    share, stops = settings.room_balance(base, fill, light)
    _windows(panels, share)
    scene.cycles.film_exposure = light["exposure"] * 2 ** stops
    checked = _picture(scene, folder, "meter.png")
    # A target of white leaves only the room's peak limit in play. Even a white
    # window therefore costs at most (1 - limit) * gain stops.
    correction = min(0.0, settings.meter(checked, 0.0, target=1.0))
    return share, max(settings.METER["low"], stops + correction)


def _meter(scene, light, room, panels):
    """Rooms use up to three small pictures. Outside only the burnt share is corrected."""
    render, view = scene.render, scene.view_settings
    saved = render.resolution_percentage, render.filepath
    cycles = scene.cycles
    exposure = cycles.film_exposure, view.exposure, cycles.use_denoising
    try:
        with tempfile.TemporaryDirectory(prefix="planfilm-") as folder:
            render.resolution_percentage = max(1, round(24000 / render.resolution_x))
            if room:
                return _room_meter(scene, folder, light, panels)
            stops = 0.0
            for _ in range(2):
                view.exposure = stops
                stops = settings.meter(_picture(scene, folder, "meter.png"), stops, None)
            return 1.0, stops
    finally:
        render.resolution_percentage, render.filepath = saved
        cycles.film_exposure, view.exposure, cycles.use_denoising = exposure
        _windows(panels, 1.0)


def _add_window_panels(scene, film):
    """Give every floor built without window panels its own, so that all rooms can be metered.

    A tour has them only on the ground floor, and only when its plan names a time of day.
    Outside setups keep the added ones off."""
    film.added = set()
    heights = [scene.objects[name].location.z for name in film.lamps if name.startswith("Window sky")]
    from . import blend_rooms

    preset = blend_rooms.LIGHT_PRESETS[(film.plan.get("look") or {}).get("light") or "day"]
    group = bpy.data.collections.new("Film window panels")
    scene.collection.children.link(group)
    base = 0.0
    for level in film.plan["floors"]:
        if any(base <= z < base + level["height"] for z in heights):
            base += level["height"]
            continue
        known = {obj.name for obj in group.objects}
        blend_rooms.window_sky(types.SimpleNamespace(group=group), level, blend_rooms.SKY_FILL["skyline"])
        for obj in group.objects:
            if obj.name in known:
                continue
            obj.location.z += base
            obj.data.color = preset.sky_color
            film.lamps[obj.name] = obj.data.energy * preset.window_gain
            film.added.add(obj.name)
        base += level["height"]
    bpy.context.view_layer.update()


def _lamps(scene, film, light, room, window):
    """Reset lamp strengths and collect the panels the meter can vary."""
    if not room and film.lit == light["lamps"]:
        return []
    if film.added is None:
        _add_window_panels(scene, film)
    if film.panels is None:
        from . import blend_lamps  # brings every furniture builder along

        time = (film.plan.get("look") or {}).get("light") or "day"
        film.panels = blend_lamps.setup(scene, film.plan, time)
    panels = []
    for name, energy in film.lamps.items():
        lamp = scene.objects[name].data
        lamp.animation_data_clear()
        lamp.energy = energy * light["lamps"] * film.panels.get(name, 1.0)
        if not room and name in film.added:
            lamp.energy = 0.0
        if not room or "target" in light:
            continue
        if name.startswith("Window sky"):
            if window:
                panels.append((lamp, lamp.energy))
            else:
                lamp.energy = 0.0
        elif window and name.startswith("Softbox") and lamp.size > 0.5:
            # The small Softboxes are the lights inside downlights and pendants.
            lamp.energy = 0.0
    # Room shares belong to one camera setup, even when the next preset is the same.
    film.lit = None if room else light["lamps"]
    return panels


def _light(scene, film, setup, light, yaw):
    room = setup.room is not None and not setup.outside
    side = film.side
    view = scene.view_settings
    # Evening rooms are dark enough already; the stronger look would sink the furniture.
    evening = "target" in light
    view.look = "AgX - High Contrast" if room and not evening else "AgX - Medium High Contrast"
    if hasattr(view, "use_white_balance"):
        view.use_white_balance = room
        if room:
            # Closer to the lamps in the evening, or the wood turns orange.
            view.white_balance_temperature = 4000 if evening else 4800
            view.white_balance_tint = 8
    elevation = light["elevation"]
    if room:
        level = film.plan["floors"][setup.floor or 0]
        base = sum(f["height"] for f in film.plan["floors"][:setup.floor or 0])
        camera = scene.camera
        eye = camera.location
        direction = sun_path.room_light(
            level, setup.room, (eye.x, -eye.y, eye.z - base), yaw, camera.data.lens, elevation,
            pitch=math.degrees(camera.rotation_euler.x) - 90, shift=camera.data.shift_y,
        )
        bearing, elevation = direction or (None, elevation)
    else:
        eye, lens = scene.camera.location, scene.camera.data.lens
        side = settings.sun_side(film.plan["floors"][0], (eye.x, -eye.y), yaw, lens, light, side)
        bearing = light["bearing"] if side > 0 else 360 - light["bearing"]
        film.sunny = side
    sky(scene, light, side)
    sun(
        scene, film, bearing if light["power"] else None, elevation, light["power"],
        light["color"], 0.53 if room else 0.8,
    )
    if setup.subject == "build":
        return []
    return _lamps(scene, film, light, room, bearing is not None)


def _enter(scene, film, setup, i):
    """The view through the front door: the garden's light, measured before the door and again in
    the hall. Between the two the exposure follows the lens, as an eye would."""
    out, inn = (settings.scene_light(film.plan, inside) for inside in (False, True))
    view = scene.view_settings
    if film.number != setup.number:
        film.number = None
        _clear_keys(scene, "cycles.film_exposure")
        film.show(scene, setup, 0)
        _light(scene, film, setup, out, -math.degrees(scene.camera.rotation_euler.z))
        panels = _lamps(scene, film, inn, True, True)
        scene.cycles.film_exposure = out["exposure"]
        _, stops = _meter(scene, out, False, panels)
        film.show(scene, setup, setup.frames - 1)
        share, inside = _meter(scene, inn, True, panels)
        _windows(panels, share)
        film.way = math.log2(out["exposure"]) + stops, math.log2(inn["exposure"]) + inside
        film.number = setup.number
        print(f"PlanFilm: kapı pozlaması {film.way[0]:.2f} → {film.way[1]:.2f}", flush=True)
    film.show(scene, setup, i)
    line = film.plan["floors"][0]["walls"][film.plan["floors"][0]["openings"][film.plan["tour"]["entry"]]["wall"]][1]
    used = settings.indoors(line + scene.camera.location.y)
    view.exposure = 0.0
    scene.cycles.film_exposure = 2 ** (film.way[0] + (film.way[1] - film.way[0]) * used)
    if hasattr(view, "use_white_balance"):
        # From daylight to the setting of the rooms.
        evening = "target" in inn
        view.use_white_balance = True
        view.white_balance_temperature = 6500 + ((4000 if evening else 4800) - 6500) * used
        view.white_balance_tint = 10 - 2 * used


def _fall(scene, film, setup, i):
    """The closing view in which the evening comes, measured by day and in the dark."""
    night, view = film.night, scene.view_settings

    def light(k):
        now = nightfall.light(film.plan, k)
        sky(scene, now, film.sunny)
        bearing = now["bearing"] if film.sunny > 0 else 360 - now["bearing"]
        _aim(scene.objects["Afternoon"], _direction(bearing, now["elevation"]), now["power"], now["color"], 0.8)
        night.show(k, now["lamps"])
        scene.cycles.film_exposure = now["exposure"]
        return now

    if film.number != setup.number:
        film.number = None
        _clear_keys(scene, "cycles.film_exposure")
        film.show(scene, setup, 0)
        _light(scene, film, setup, nightfall.light(film.plan, 0), -math.degrees(scene.camera.rotation_euler.z))
        night.begin(film)
        film.lit = None  # the lamps are the evening's now
        stops = []
        for k in (0, setup.frames - 1):
            film.show(scene, setup, k)
            light(k)
            stops.append(_meter(scene, None, False, [])[1])
        night.stops = stops
        film.number = setup.number
        print(f"PlanFilm: akşam pozlaması {stops[0]:.2f} → {stops[1]:.2f}", flush=True)
    film.show(scene, setup, i)
    light(i)
    view.exposure = nightfall.exposure(*night.stops, i)


def place(scene, film, setup, i):
    """Show and light local frame ``i`` of a setup.

    A setup is lit and measured once, at its middle, so every frame of it is alike."""
    if setup.subject == "plan":
        film.show(scene, setup, i)
        return
    if setup.subject == "entry":
        _enter(scene, film, setup, i)
        return
    if film.night and setup.number == film.night.setup.number:
        _fall(scene, film, setup, i)
        return
    room = setup.room is not None and not setup.outside
    light = settings.scene_light(film.plan, room)
    if film.number != setup.number:
        film.number = None
        middle = setup.frames // 2
        film.show(scene, setup, middle)
        if film.night:
            film.night.show(None)
        _clear_keys(scene, "cycles.film_exposure")
        scene.cycles.film_exposure = light["exposure"]
        panels = _light(scene, film, setup, light, -math.degrees(scene.camera.rotation_euler.z))
        share, film.exposure = _meter(scene, light, room, panels)
        _windows(panels, share)
        film.number = setup.number
        fill = f", pencere desteği %{100 * share:.1f}" if panels else ""
        print(f"PlanFilm: pozlama {film.exposure:.2f}{fill}", flush=True)
    film.show(scene, setup, i)
    scene.cycles.film_exposure = light["exposure"] * 2 ** film.exposure if room else light["exposure"]
    scene.view_settings.exposure = 0.0 if room else film.exposure
