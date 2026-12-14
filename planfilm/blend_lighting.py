"""Window treatments and studio lighting for eye-level photographs."""

import math
import os
import random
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


def pendant(model, x, y, start, height, size):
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
    mix.inputs[1].default_value = (0.465, 0.543, 0.645, 1)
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


def interior(model, level, scene, key, cinema=False, *, landscape=False):
    model.collection("05 | Interior lighting")
    environment = None if landscape else environment_path(cinema)
    natural = landscape or environment is not None
    ceiling = level["height"] - 0.026
    for room in level["rooms"]:
        if room["kind"] == "terrace":
            continue
        x, y, w, d = room["rect"]
        a, b = x + w / 2, -y - d / 2
        model.box(a, b, ceiling, w, d, 0.042, "wall", 0)
        if min(w, d) < 1.25:
            continue
        power = 1.02 if landscape else 0.28 if natural else 3.1
        area(model, (a, b, ceiling - 0.072), min(w, d) * 0.82, power * w * d)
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
        from blend_landscape import sky

        sky(scene, bg, key)
    elif natural:
        outdoor_lighting(scene, environment, bg, key)
    else:
        skyline(world, bg)
        key.data.energy = 4.8
        key.data.angle = 0.127
        key.rotation_euler = Vector((5, -2, -4)).to_track_quat("-Z", "Y").to_euler()
        scene.view_settings.exposure = 0.25
    if cinema:
        ray = (-0.23, -1, -0.31)
        key.data.energy *= 0.76
        key.data.angle = 0.0088
        key.rotation_euler = Vector(ray).to_track_quat("-Z", "Y").to_euler()
        canopy(model, level, ray)
    if natural or cinema:
        set_focus(scene, level, cinema)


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
    cam.data.dof.focus_distance = (
        max(1.7, (cam.location - Vector((target[0], -target[1], target[2]))).length * 0.74)
        if target
        else 3.6
    )
    cam.data.dof.aperture_fstop = 6.3
    if cinema and target and cam.data.lens >= 35:
        subject = Vector((target[0], -target[1], target[2]))
        cam.data.dof.focus_distance = (cam.location - subject).length
        cam.data.dof.aperture_fstop = 2.8
    scene.cycles.sample_clamp_indirect = 5
