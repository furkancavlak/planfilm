"""Window treatments and studio lighting for eye-level photographs."""

import math
import os
import random
from dataclasses import dataclass
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


def curtain(model, side, x, w, depth, height, phase):
    """Full-length linen, gathered at its track and released towards the hem."""
    from math import cos, exp, pi, sin

    # Vary the drop and fullness without consuming the room's furnishing RNG.
    tone = sin(phase * 2.13)
    pleats = max(2, round(w / 0.083 + tone * 0.64))
    cols = pleats * 14
    # Extra rings form the pressed edges of the doubled header and bottom hem.
    rows = [0.0, 0.006, 0.019, 0.053, 0.063, 0.066, 0.07, 0.075]
    rows.extend(0.084 + (height - 0.208) * j / 24 for j in range(25))
    rows.extend(
        height - s for s in (0.108, 0.1, 0.096, 0.093, 0.09, 0.081, 0.055, 0.025, 0.012, 0.004, 0)
    )
    points, faces = [], []
    for j, z0 in enumerate(rows):
        t = z0 / height
        head = height - z0
        released = 1 - exp(-head / 0.057)
        bunch = exp(-head / 0.22)
        pool = exp(-z0 / 0.132)
        fullness = 0.79 + 0.32 * (1 - t) ** 1.6 + 0.08 * pool
        border = 0.0032 * (
            exp(-(((head - 0.096) / 0.0038) ** 2)) + exp(-(((z0 - 0.066) / 0.004) ** 2))
        )
        for i in range(cols + 1):
            s = i / cols
            # Unequal spacing follows each hook down the length of the panel.
            angle = (
                2 * pi * pleats * s
                + 0.53 * sin(6.1 * s + phase)
                + 0.23 * sin(17 * s - 2.4 * phase)
                + 1.18 * (1 - t) * cos(9 * s - 4.3 * t + phase)
                + 0.22 * pool * sin(26 * s + phase)
            )
            amp = 0.043 + 0.011 * cos(13 * s + 1.6 * phase + t * 3.5)
            # Secondary tucks merge into broad folds under the header tape.
            fold = amp * (
                cos(angle) + 0.133 * sin(2 * angle + phase + 4 * s) + 0.49 * bunch * cos(3 * angle)
            )
            sway = 0.046 * (1 - t) * sin(3.7 * t + phase + 4 * s) + 0.064 * sin(phase) * sin(pi * t)
            foot = pool * (0.011 + 0.012 * sin(15 * s - 12 * z0 + phase))
            u = x + w * (
                (s - 0.5) * fullness
                + sway
                + 0.012 * sin(angle) * released
                + 0.012 * pool * sin(8 * s + 3 * phase)
            )
            # The back of the fold clears the projecting marble sill and skirting.
            offset = 0.11 + released * (fold + foot - border + 0.016 * sin(6 * s + phase + 3 * t))
            v = side * (depth + max(0.029, offset))
            z = z0 + pool * (0.012 + 0.007 * sin(angle + phase) + 0.004 * cos(12 * s + phase))
            points.append((u, v, z))
            if i and j:
                k = len(points) - 1
                quad = (k - cols - 2, k - cols - 1, k, k - 1)
                faces.append(quad if side < 0 else quad[::-1])
    model.mesh(points, faces, "Ripplefold linen", Matrix.Identity(4), "drapery", smooth=True)


def dress_window(model, level, m, w, t, sill, head):
    # Select the furnished side instead of drawing drapes onto a terrace.
    for side in (-1, 1):
        x, y, _z = model.datum @ Vector((m, side * (t / 2 + 0.25), 1))
        found = any(
            r["kind"] in ("living", "bedroom", "dining", "study", "play")
            and u <= x <= u + a
            and v <= -y <= v + d
            for r in level["rooms"]
            for u, v, a, d in [r["rect"]]
        )
        if not found:
            continue
        # The recessed track meets the ceiling, with the gathered edge inside it.
        height = level["height"] - 0.062
        width = min(0.427, w * 0.173)
        model.box(m, side * (t / 2 + 0.09), height, w, 0.034, 0.038, "brass")
        for s in (-1, 1):
            phase = 2.17 * x + 4.61 * y + 1.31 * s
            panel_width = width * (1 + 0.054 * math.sin(phase * 3.09))
            curtain(
                model,
                side,
                m + s * (w / 2 - 0.545 * panel_width),
                panel_width,
                t / 2,
                height + 0.003,
                phase,
            )
        break


def area(model, pos, size, power):
    data = bpy.data.lights.new("Softbox", "AREA")
    data.energy = power
    data.shape = "DISK"
    data.size = size
    data.color = (1, 0.884, 0.769)
    obj = bpy.data.objects.new("Softbox", data)
    obj.location = pos
    model.group.objects.link(obj)
    return obj


def pendant(model, x, y, start, height, size):
    if getattr(model, "pack", None):
        from planfilm import blend_packs

        if blend_packs.pendant(model, x, y, start, height, size):
            return
    c = model.round
    c(x, y, height - 0.029, 0.104, 0.104, 0.029, "black")
    c(x, y, start, 0.008, 0.008, height - start, "black")
    c(x, y, start - 0.067, 0.048, 0.048, 0.087, "brass")
    c(x, y, start - 0.052, size, size, 0.046, "walnut")
    c(x, y, start - 0.206, 0.199, 0.199, 0.183, "opal", ball=True)


def skyline(world, bg):
    """Hazy distant tree line. No external image maps or HDRI required."""

    def node(kind, x, y):
        item = world.nodes.new(kind)
        item.location = x, y
        return item

    link = world.links.new
    direction = node("ShaderNodeNewGeometry", -1530, 240)
    axes = node("ShaderNodeSeparateXYZ", -1270, 400)
    link(direction.outputs["Incoming"], axes.inputs[0])
    noise = node("ShaderNodeTexNoise", -1280, 120)
    noise.inputs["Scale"].default_value = 6.4
    noise.inputs["Detail"].default_value = 8
    noise.inputs["Roughness"].default_value = 0.667
    link(direction.outputs["Incoming"], noise.inputs[0])
    line = node("ShaderNodeMath", -1030, 260)
    line.operation = "MULTIPLY_ADD"
    line.inputs[1].default_value = 0.86
    link(noise.outputs["Fac"], line.inputs[0])
    link(axes.outputs["Z"], line.inputs[2])
    gradient = node("ShaderNodeValToRGB", -769, 250)
    stops = gradient.color_ramp.elements
    stops[0].color = (0.36, 0.65, 0.95, 1)
    stops[1].color = (0.16, 0.22, 0.12, 1)
    for value, tint in [
        (0.227, (0.87, 0.945, 1.0)),
        (0.307, (0.919, 0.962, 1.0)),
        (0.328, (0.46, 0.56, 0.39)),
        (0.38, (0.29, 0.397, 0.185)),
        (0.444, (0.188, 0.28, 0.117)),
        (0.57, (0.076, 0.122, 0.057)),
    ]:
        stops.new(value).color = (*tint, 1)
    link(line.outputs[0], gradient.inputs[0])
    # Keep diffuse illumination neutral while the visible sky is more luminous.
    rays = node("ShaderNodeLightPath", -746, -126)
    mix = node("ShaderNodeMixRGB", -474, 244)
    # Near-neutral, so bounced daylight does not tint the walls blue.
    mix.inputs[1].default_value = (0.5, 0.55, 0.62, 1)
    link(rays.outputs["Is Camera Ray"], mix.inputs[0])
    link(gradient.outputs[0], mix.inputs[2])
    link(mix.outputs[0], bg.inputs["Color"])


def canopy(model, level, ray):
    """Foliage outside the plan filters the sun without adding architecture."""
    # Anchor a canopy in world space. Only its shadow enters the presentation.
    # A single mesh avoids thousands of objects during camera animation.
    rng = random.Random(385)
    along = Vector(ray).normalized()
    x_axis = Vector((-along.y, along.x, 0)).normalized()
    y_axis = x_axis.cross(along).normalized()
    points, faces = [], []
    corners = [
        Vector((x, -y, level["height"] / 2)) for w in level["walls"] for x, y in (w[:2], w[2:4])
    ]
    if not corners:
        return
    near = min(p.dot(along) for p in corners) - 1.4
    # Keep the shadows stable when the operator changes camera or floor.
    centre = sum(corners, Vector()) / len(corners)
    origin = centre + (near - centre.dot(along)) * along
    span = max(abs((p - centre).dot(x_axis)) for p in corners) + 0.6
    for _ in range(min(290, max(40, int(span * 12)))):
        x = rng.uniform(-span, span)
        y = rng.uniform(-1.85, 1.85)
        for _ in range(52):
            pos = origin + x_axis * (x + rng.gauss(0, 0.31)) + y_axis * (y + rng.gauss(0, 0.23))
            angle = rng.random() * math.tau
            length = rng.uniform(0.053, 0.148)
            tip = (x_axis * math.cos(angle) + y_axis * math.sin(angle)) * length
            edge = tip.cross(along) * rng.uniform(0.24, 0.52)
            n = len(points)
            points.extend([pos - tip, pos - edge, pos + tip, pos + edge])
            faces.append((n, n + 1, n + 2, n + 3))
    obj = model.mesh(points, faces, "Sun filter", Matrix.Identity(4), "leaf")
    obj.visible_camera = obj.visible_diffuse = obj.visible_glossy = False
    obj.visible_transmission = obj.visible_volume_scatter = False


def environment_path(cinema):
    root = Path(__file__).resolve().parent
    default = root.parent / "local" / "materials"
    folder = Path(
        os.environ.get("PLANFILM_MATERIALS", default if default.is_dir() else root / "materials")
    )
    environment = folder / "daylight" / "sunrise.hdr"
    if not environment.is_file():
        environment = folder / "daylight" / "park.hdr"
    woods = folder / "daylight" / "autumn_forest_04.hdr"
    if cinema and woods.is_file():
        environment = woods
    return environment if environment.is_file() else None


DEFAULT_RAY = (-0.23, -1, -0.31)


@dataclass(frozen=True)
class LightPreset:
    elevation: float
    sun_energy: float
    sun_angle: float
    sun_color: tuple
    sky_gain: float
    sky_color: tuple
    window_gain: float
    bounce_density: float
    spot_power: float = 0.0
    pendant_power: float = 0.0
    fill_color: tuple = (1, 0.98, 0.95)  # ceiling bounce in daylight presets


# Elevation and disc diameter are in degrees. Bounce scales with softbox coverage.
LIGHT_PRESETS = {
    "morning": LightPreset(
        11, 7.5, 3.2, (0.74, 0.86, 1), 0.72, (0.74, 0.87, 1), 0.92, 0.72, fill_color=(0.8, 0.89, 1)
    ),
    "day": LightPreset(49, 10.5, 1.2, (1, 0.99, 0.97), 1.15, (1, 1, 0.97), 1.35, 1.35),
    "golden": LightPreset(19, 12.5, 1.6, (1, 0.50, 0.22), 0.6, (1, 0.76, 0.52), 0.78, 0.62),
    "dusk": LightPreset(0, 0, 1, (1, 1, 1), 0.26, (0.2, 0.45, 1), 0.35, 0.28, 7, 6),
    "night": LightPreset(0, 0, 1, (1, 1, 1), 0.012, (0.36, 0.54, 1), 0.018, 0.2, 5, 5),
}
LAMP_COLOR = (1.0, 0.77, 0.55)


def apply_light_preset(model, level, scene, key, preset_id, cinema=False, *, landscape=False):
    """Grade the existing world and light the fixtures in the interior collection."""
    from planfilm import cinematography

    preset = LIGHT_PRESETS[preset_id]
    world = scene.world.node_tree
    bg = world.nodes.get("Background")
    color = bg.inputs["Color"]
    grade = world.nodes.new("ShaderNodeVectorMath")
    grade.operation = "MULTIPLY"
    grade.inputs[1].default_value = preset.sky_color
    if color.is_linked:
        world.links.new(color.links[0].from_socket, grade.inputs[0])
    else:
        grade.inputs[0].default_value = tuple(color.default_value)[:3]
    world.links.new(grade.outputs[0], color)
    bg.inputs["Strength"].default_value *= preset.sky_gain
    _soft_look(scene)
    scene.view_settings.exposure = 0.38

    # The modelled landscape keeps its own sun bearing: its trees and clearings were
    # placed for it. The photographic path aims through the photographed room's glazing.
    ray = key.rotation_euler.to_quaternion() @ Vector((0, 0, -1))
    if not landscape:
        ray = cinematography.sun_ray(level, _camera_room(level, scene)) or ray
    azimuth = Vector((ray[0], ray[1], 0)).normalized()
    angle = math.radians(preset.elevation)
    ray = azimuth * math.cos(angle) + Vector((0, 0, -math.sin(angle)))
    key.rotation_euler = ray.to_track_quat("-Z", "Y").to_euler()
    key.data.energy = preset.sun_energy
    key.data.color = preset.sun_color
    key.data.angle = math.radians(preset.sun_angle)
    from planfilm import blend_sun

    if preset_id in blend_sun.SKY_GRADES:
        # A low sun: find a bearing that reaches the photographed floor, then paint
        # the sky for it. The sky gradient replaces the uniform tint.
        grade.inputs[1].default_value = (1, 1, 1)
        room = _camera_room(level, scene)
        points = []
        if scene.camera is not None and not getattr(model, "tour", False):
            points = blend_sun.floor_points(
                level, [room] if room else None, camera=scene.camera, scene=scene
            )
        # A tour seeks its own bearing once its scene has settled (tour_light).
        found = None
        if not getattr(model, "tour", False):
            found = blend_sun.seek_bearing(scene, preset_id, [points], ray, 0.08)
        if found:
            ray, elevation, _lit = found
            key.rotation_euler = ray.to_track_quat("-Z", "Y").to_euler()
            key.data.energy = blend_sun.low_sun_energy(preset_id, preset.sun_energy, elevation)
        blend_sun.grade_sky(scene, preset_id, -ray, landscape=landscape)
    if cinema and preset_id == "day":
        canopy(model, level, ray)

    if landscape:
        from planfilm.blend_landscape import grade_haze

        grade_haze(scene, min(1.0, preset.sky_gain), preset.sky_color)
        # Trees can block the world; this fill represents the sky visible from the glazing.
        window_sky(model, level, SKY_FILL["skyline"])
    for obj in list(model.group.objects):
        if obj.type == "LIGHT" and obj.name.startswith("Window sky"):
            obj.data.energy *= preset.window_gain
            obj.data.color = preset.sky_color
        elif obj.type == "LIGHT" and obj.name.startswith("Softbox"):
            obj.data.energy = preset.bounce_density * (obj.data.size / 0.82) ** 2
            obj.data.color = LAMP_COLOR if preset.spot_power else preset.fill_color
        elif obj.type == "MESH" and preset.spot_power:
            material = obj.active_material
            if material == model.materials["light"]:
                lamp = area(model, obj.location - Vector((0, 0, 0.014)), 0.115, preset.spot_power)
                lamp.data.spread = math.radians(95)
                lamp.data.color = LAMP_COLOR
            elif material == model.materials["opal"]:
                lamp = area(model, obj.location - Vector((0, 0, 0.10)), 0.19, preset.pendant_power)
                lamp.data.color = LAMP_COLOR
    from planfilm.blend_materials import fixture_glow

    fixture_glow(model.materials["light"], model.materials["opal"], bool(preset.spot_power))
    if getattr(model, "pack", None):
        from planfilm import blend_packs

        blend_packs.light(model, preset)


# A tour's daylight sun ("West light") at its legacy strength, and the interior key it
# shares the frame with on the landscape path. Presets scale the tour sun by the same
# ratio as the key, so exterior and interior shots keep one time of day.
TOUR_KEY = 12.3 * 0.76
# Evening: the tour sun becomes the cool residual sky light, as in blend_dusk.
TOUR_EVENING = {"dusk": (0.39, (0.73, 0.81, 1.0)), "night": (0.35, (0.55, 0.65, 1.0))}
# Lowest tour sun, in degrees: below it the planted grove shades the whole facade.
TOUR_MIN_ELEVATION = 21
# Exterior exposure lift for the evening (1 = unchanged). Daylight exteriors run at a
# quarter of the interior exposure because the sun is on the facade; in the evening the
# lamps carry both, so the exterior is brought nearer the interior.
TOUR_EXTERIOR_LIFT = {"morning": 1.25, "golden": 1.3, "dusk": 2.6, "night": 3.4}
# Frames up to the drawing keep their exposure so the plan stays legible.
TOUR_DRAWING_END = 48


def _curves(id_data):
    """Every F-curve of an ID, for both legacy and layered (4.4+) actions."""
    anim = id_data.animation_data
    action = anim.action if anim else None
    if action is None:
        return []
    curves = list(getattr(action, "fcurves", []) or [])
    if curves:
        return curves
    for layer in getattr(action, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                curves.extend(bag.fcurves)
    return curves


def _remap(id_data, path, fn):
    """Apply fn(frame, value) to every key of one animated property. True if animated."""
    found = False
    for curve in _curves(id_data):
        if curve.data_path != path:
            continue
        found = True
        for point in curve.keyframe_points:
            frame, value = point.co
            new = fn(frame, value)
            delta = new - value
            point.co.y = new
            point.handle_left.y += delta
            point.handle_right.y += delta
        curve.update()
    return found


# Drawing paper strength at the end of the build for an evening film, before the
# exterior lift: the paper takes the evening exposure instead of glowing like daylight.
TOUR_PAPER = {"dusk": 0.42, "night": 0.2}
TOUR_PAPER_SHADE = {"dusk": 0.6, "night": 0.32}


def _tour_low_sun(scene, levels, preset_id, settle):
    """One low-sun bearing for the whole film: front facade and ground floors in sun."""
    from planfilm import blend_sun

    key = scene.objects.get("Afternoon")
    west = scene.objects.get("West light")
    if key is None:
        return None
    current = scene.frame_current
    scene.frame_set(settle)
    try:
        ground = levels[0]
        prefer = (west or key).rotation_euler.to_quaternion() @ Vector((0, 0, -1))
        found = blend_sun.seek_bearing(
            scene,
            preset_id,
            [blend_sun.facade_points(ground), blend_sun.floor_points(ground)],
            prefer,
            0.2,
            # Raking light across the front facade (its normal is -Y) gives long
            # shadows and a warm edge; a sun behind the camera flattens it.
            lambda ray: 0.12 * (1 - abs(ray.y) / max(ray.length, 1e-6)),
        )
    finally:
        scene.frame_set(current)
    if not found:
        return None
    ray, elevation, _lit = found
    preset = LIGHT_PRESETS[preset_id]
    key.rotation_euler = ray.to_track_quat("-Z", "Y").to_euler()
    key.data.energy = blend_sun.low_sun_energy(preset_id, preset.sun_energy, elevation)
    blend_sun.aim_glow(scene, -ray)
    return ray, elevation


def tour_light(scene, model, levels, preset_id, entry=None, settle=None):
    """Carry a look preset across a whole tour after its cameras and keys exist.

    ``apply_light_preset`` has already graded the sky and lit the ground floor through
    ``interior``. This sets the tour's own exterior sun, the exterior exposure, the
    upstairs lamps and, in the evening, the garden lights, so outside and inside shots
    show one time of day.
    """
    preset = LIGHT_PRESETS[preset_id]
    evening = TOUR_EVENING.get(preset_id)
    west = scene.objects.get("West light")
    from planfilm import blend_sun

    low = None
    if settle and preset_id in blend_sun.SKY_GRADES:
        low = _tour_low_sun(scene, levels, preset_id, settle)
    if west is not None:
        if evening:
            gain = evening[0] / 7.35
            west.data.color = evening[1]
            west.data.angle = 0.38
        else:
            gain = preset.sun_energy / TOUR_KEY
            west.data.color = preset.sun_color
            west.data.angle = math.radians(max(1.6, preset.sun_angle))
            if low:
                # The exterior sun shares the interior key's low bearing.
                ray, elevation = low
                from planfilm import blend_sun

                gain = blend_sun.low_sun_energy(preset_id, gain, elevation)
            else:
                ray = west.rotation_euler.to_quaternion() @ Vector((0, 0, -1))
                azimuth = Vector((ray[0], ray[1], 0)).normalized()
                angle = math.radians(max(TOUR_MIN_ELEVATION, preset.elevation))
                ray = azimuth * math.cos(angle) + Vector((0, 0, -math.sin(angle)))
            west.rotation_euler = ray.to_track_quat("-Z", "Y").to_euler()
        if not _remap(west.data, "energy", lambda f, v: v * gain):
            west.data.energy *= gain
    lift = TOUR_EXTERIOR_LIFT.get(preset_id, 1.0)
    if lift != 1.0:

        def exposure(frame, value):
            if frame <= TOUR_DRAWING_END:
                return value
            # 1 for garden shots (<= 0.46), 0 for rooms (>= 1.06).
            outside = max(0.0, min(1.0, (1.06 - value) / 0.6))
            return value * (1 + (lift - 1) * outside)

        if not _remap(scene, "cycles.film_exposure", exposure):
            scene.cycles.film_exposure = exposure(TOUR_DRAWING_END + 1, scene.cycles.film_exposure)
    paper = bpy.data.materials.get("Blueprint | Paper")
    if evening and paper is not None:
        glow = next((n for n in paper.node_tree.nodes if n.type == "EMISSION"), None)
        if glow is not None:
            strength = glow.inputs["Strength"]
            for frame, value in (
                (TOUR_DRAWING_END, strength.default_value),
                (TOUR_DRAWING_END + 44, TOUR_PAPER[preset_id] / lift),
            ):
                strength.default_value = value
                strength.keyframe_insert(data_path="default_value", frame=frame)
        # The paper's daylight shade (blend_showcase_build) darkens with the evening too,
        # or the moonlit sheet reads as pale sand under the exterior lift.
        for node in paper.node_tree.nodes:
            if node.type == "BSDF_DIFFUSE":
                shade = node.inputs["Color"]
                factor = TOUR_PAPER_SHADE[preset_id]
                shade.default_value = tuple(c * factor for c in shade.default_value[:3]) + (1,)
    for obj in scene.objects:
        if obj.type != "LIGHT" or not obj.users_collection:
            continue
        if not obj.users_collection[0].name.startswith("15 |"):
            continue
        # Upstairs fixtures from blend_explore_light follow the ground floor's preset.
        if obj.data.type == "SPOT":
            if preset.spot_power:
                obj.data.energy = preset.spot_power * 1.6
                obj.data.color = LAMP_COLOR
        elif obj.data.type == "AREA":
            obj.data.energy = preset.bounce_density * (obj.data.size / 0.82) ** 2
            obj.data.color = LAMP_COLOR if preset.spot_power else preset.fill_color
    if evening and entry is not None:
        from planfilm.blend_dusk import garden_lights

        model.collection("12 | Evening garden")
        garden_lights(scene, model, levels, entry, 0.5 if preset_id == "dusk" else 0.35)


# Watts per square metre of glazing for the skylight entering each window.
SKY_FILL = {"natural": 14.0, "skyline": 9.0}
SKY_WINDOW_LIMIT = 60.0
SKY_TOTAL_LIMIT = 300.0


def window_sky(model, level, density):
    """Soft skylight just inside each real window, facing into its room.

    Only the plan's own glazing receives a source, so no light appears behind
    a solid wall. The panels are invisible to the camera, to reflections and
    through glass; they add the diffuse bounce a sky-lit room has in life.
    """
    from planfilm import cinematography

    total = 0.0
    for w in cinematography.windows(level):
        cx, cy = w["centre"]
        nx, ny = w["inward"]
        tall = w["head"] - w["sill"]
        power = min(SKY_WINDOW_LIMIT, density * w["width"] * tall)
        if total + power > SKY_TOTAL_LIMIT:
            break
        total += power
        data = bpy.data.lights.new("Window sky", "AREA")
        data.shape = "RECTANGLE"
        data.size = w["width"] * 0.9
        data.size_y = tall * 0.9
        data.energy = power
        data.color = (0.98, 0.965, 0.94)
        if hasattr(data, "spread"):
            data.spread = math.radians(150)
        obj = bpy.data.objects.new("Window sky", data)
        # Between the glazing and the drapery, clear of the reveal.
        depth = w["thickness"] / 2 + 0.02
        obj.location = (cx + nx * depth, -(cy + ny * depth), (w["sill"] + w["head"]) / 2)
        obj.rotation_euler = Vector((nx, -ny, -0.35)).to_track_quat("-Z", "Y").to_euler()
        for ray in ("visible_camera", "visible_glossy", "visible_transmission"):
            if hasattr(obj, ray):
                setattr(obj, ray, False)
        model.group.objects.link(obj)


def _camera_room(level, scene):
    cam = scene.camera
    if cam is None:
        return None
    x, y = cam.location.x, -cam.location.y
    for room in level["rooms"]:
        u, v, w, d = room["rect"]
        if room["kind"] not in ("terrace", "balcony") and u <= x <= u + w and v <= y <= v + d:
            return room
    return None


def _soft_look(scene):
    # Gentler contrast and saturation for a luminous, natural interior.
    for look in ("AgX - Base Contrast", "AgX - Medium High Contrast"):
        try:
            scene.view_settings.look = look
            return
        except (TypeError, ValueError):
            continue


def interior(model, level, scene, key, cinema=False, *, landscape=False):
    model.collection("05 | Interior lighting")
    preset = getattr(model, "look", {}).get("light")
    ceiling_material = "ceiling" if "ceiling" in model.materials else "wall"
    environment = None if landscape else environment_path(cinema)
    natural = landscape or environment is not None
    ceiling = level["height"] - 0.026
    for room in level["rooms"]:
        if room["kind"] == "terrace":
            continue
        x, y, w, d = room["rect"]
        a, b = x + w / 2, -y - d / 2
        model.box(a, b, ceiling, w, d, 0.042, ceiling_material, 0)
        if min(w, d) < 1.25:
            continue
        power = 1.02 if landscape else (0.4 if cinema else 0.28) if natural else 3.1
        softbox = area(model, (a, b, ceiling - 0.072), min(w, d) * 0.82, power * w * d)
        if not landscape:
            # A broad ceiling bounce, not a visible highlight in glass or floors.
            softbox.visible_glossy = False
        for u in (-1, 1):
            for v in (-1, 1):
                cx, cy = a + u * w * 0.312, b + v * d * 0.312
                model.round(cx, cy, ceiling - 0.018, 0.112, 0.112, 0.021, "black")
                model.round(cx, cy, ceiling - 0.021, 0.092, 0.092, 0.008, "light")
    for it in level.get("items", []):
        if it["kind"] not in ("table", "island"):
            continue
        x, y, w, d = it["rect"]
        a, b = x + w / 2, -y - d / 2
        if not any(
            u < a < u + p and v < -b < v + q and r["kind"] != "terrace"
            for r in level["rooms"]
            for u, v, p, q in [r["rect"]]
        ):
            continue
        if it["kind"] == "island":
            for j in (-1, 0, 1):
                pendant(
                    model,
                    a + j * w * 0.283 if w > d else a,
                    b if w > d else b + j * d * 0.283,
                    1.986,
                    ceiling,
                    0.318,
                )
        else:
            pendant(model, a, b, 1.931, ceiling, 0.493)
    world = scene.world.node_tree
    bg = world.nodes.get("Background")
    bg.inputs[1].default_value = 2.75
    if landscape:
        from planfilm.blend_landscape import sky

        sky(scene, bg, key)
    elif natural:
        outdoor_lighting(scene, environment, bg, key)
    else:
        skyline(world, bg)
        key.data.energy = 4.8
        key.data.angle = 0.127
        key.rotation_euler = Vector((5, -2, -4)).to_track_quat("-Z", "Y").to_euler()
        scene.view_settings.exposure = 0.25
    if not landscape:
        # Every glazed room is sky-lit, with or without an HDR installation.
        density = SKY_FILL["natural" if natural else "skyline"]
        window_sky(model, level, density * (1.15 if cinema else 1.0))
    if cinema:
        ray = DEFAULT_RAY
        if not landscape:
            from planfilm import cinematography

            # Low sun entering through the photographed room's own glazing.
            ray = cinematography.sun_ray(level, _camera_room(level, scene)) or DEFAULT_RAY
            _soft_look(scene)
            scene.view_settings.exposure += 0.1
            key.data.color = (1.0, 0.85, 0.68)
        # Without an HDR the sun alone has to carry the warm patches.
        key.data.energy *= 0.76 if natural else 1.3
        key.data.angle = 0.0088
        key.rotation_euler = Vector(ray).to_track_quat("-Z", "Y").to_euler()
        if not preset:
            canopy(model, level, ray)
    if natural or cinema:
        set_focus(scene, level, cinema)
    if preset:
        apply_light_preset(model, level, scene, key, preset, cinema, landscape=landscape)


def outdoor_lighting(scene, environment, bg, key):
    """Photographic surroundings, soft bounced daylight and warm side light."""
    tree = scene.world.node_tree

    def add(name, x, y):
        n = tree.nodes.new(name)
        n.location = (x, y)
        return n

    tex = add("ShaderNodeTexEnvironment", -760, 290)
    tex.image = bpy.data.images.load(str(environment), check_existing=True)
    tex.image.pack()
    coords = add("ShaderNodeTexCoord", -1310, 290)
    mapping = add("ShaderNodeMapping", -1060, 290)
    woodland = environment.stem == "autumn_forest_04"
    mapping.inputs["Rotation"].default_value[2] = 3.13 if woodland else 4.2
    tree.links.new(coords.outputs["Generated"], mapping.inputs["Vector"])
    tree.links.new(mapping.outputs["Vector"], tex.inputs["Vector"])
    # Suppress the tiny high-energy solar disc. The area of a finite-angle
    # directional light is sampled more efficiently in a glazed interior.
    clamp = add("ShaderNodeVectorMath", -500, 280)
    clamp.operation = "MINIMUM"
    clamp.inputs[1].default_value = (3.8, 3.65, 3.45)
    tree.links.new(tex.outputs["Color"], clamp.inputs[0])
    tree.links.new(clamp.outputs["Vector"], bg.inputs["Color"])
    bg.inputs[1].default_value = (
        2.4 if woodland else 3.4 if environment.name == "sunrise.hdr" else 4.65
    )
    key.data.energy = 12.3 if woodland else 13.7
    key.data.angle = 0.014 if woodland else 0.034
    key.data.color = (1.0, 0.811, 0.583)
    key.rotation_euler = Vector((1.41, -4.1, -1.4)).to_track_quat("-Z", "Y").to_euler()
    scene.view_settings.exposure = 0.43 if woodland else 0.14


def set_focus(scene, level, cinema):
    cam = scene.camera
    cam.data.dof.use_dof = True
    target = level.get("camera", {}).get("target")
    composed = cam.get("planfilm_focus")
    cam.data.dof.focus_distance = (
        max(1.7, (cam.location - Vector((target[0], -target[1], target[2]))).length * 0.74)
        if target
        else max(1.7, composed * 0.74)
        if composed
        else 3.6
    )
    cam.data.dof.aperture_fstop = 6.3
    if cinema and target and cam.data.lens >= 35:
        subject = Vector((target[0], -target[1], target[2]))
        cam.data.dof.focus_distance = (cam.location - subject).length
        cam.data.dof.aperture_fstop = 2.8
    scene.cycles.sample_clamp_indirect = 5
