"""A camera-independent landscape built for the continuous camera move."""

import math

import bpy
from mathutils import Matrix

from . import around, blend_around, blend_horizon, blend_meadow, blend_plot, horizon, plot, site_layout
from .blend_estate import LAWN_Z, _turf
from .blend_woodland import choose, prototypes
from .environments import GARDENS, environment, woodland


def _landform(model, site, rise, land=None, reach=0.0):
    """The ground as one mesh; ``rise(x, y)`` is its height, cut along the plot where ``land`` slopes."""
    x1, y1, x2, y2 = site
    rise = getattr(rise, "bed", rise)
    far = max(77, math.ceil(reach) + 12)
    width, depth, most = x2 - x1 + 2 * far, y2 - y1 + 2 * far + 14, 220 if far == 77 else 330
    nx, ny = min(most, math.ceil(width)), min(most, math.ceil(depth))
    points, faces = [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            x, y = x1 - far + i * width / nx, y1 - far + j * depth / ny
            if land:
                points.append((x, y))
                continue
            points.append((x, -y, LAWN_Z - 0.034 + rise(x, y)))
            if i and j:
                k = len(points) - 1
                faces.append((k, k - nx - 1, k - nx - 2, k - 1))
    if land:
        # A sloping plot: the land is cut along its wall, and the garden inside stays level.
        steps = plot.walk_stairs(model.plan)
        points, faces = blend_plot.surface(
            blend_plot.middle(plot.corners(model.plan)), points, [steps["rect"]] if steps and steps["rise"] < 0 else [],
            lambda x, y: LAWN_Z - 0.034 + rise(x, y), LAWN_Z - 0.034)
    return model.mesh(
        points, faces, "Woodland floor", Matrix.Identity(4), "estate_lawn", smooth=True
    )


def window_view(model, levels, floor):
    """Use linked tree meshes and terrain only, without the tour's close-up forecourt."""
    _turf(model)
    root = surround(model, levels, reveal=None)
    # A standalone floor is built at z=0 even when it is upstairs.
    root.location.z = -sum(level["height"] for level in levels[:floor])


def surround(model, levels, *, dusk=False, reveal=(103, 139)):
    """Place linked tree meshes once. Their shadows, silhouettes and reflections agree."""
    site = plot.ground(model.plan, levels)
    key = environment(model)
    slope = GARDENS[key].slope
    model.collection("13 | Spring woodland" if key == "avlu" else f"13 | {GARDENS[key].name}")
    model.datum = Matrix.Identity(4)
    root = bpy.data.objects.new("Window landscape" if reveal is None else "Forest reveal", None)
    model.group.objects.link(root)
    land = plot.land(model.plan) if model.film else None
    own = model.plan if model.film else plot.level(model.plan)  # only the finished film shows them
    calm = around.calm(own)
    ground = around.over(own, lambda x, y: slope * site_layout.rise(site, x, y) * calm(x, y) + (land(x, y) if land else 0.0))
    floor = _landform(model, site, ground, land, around.reach(own))
    floor.parent = root
    if model.film and model.plan.get("yard"):
        from .blend_yard import dig

        dig(model.plan["yard"], floor)
    if model.film:
        for grass in blend_meadow.field(model, site, ground, LAWN_Z, bool(land)):
            grass.parent = root
    for piece in blend_plot.wall(model, levels, reveal is None):
        piece.parent = root
    beyond = []
    if horizon.views(own):
        xs, ys = zip(*(v.co[:2] for v in floor.data.vertices))
        beyond = blend_horizon.build(model, own, ground, (min(xs), -max(ys), max(xs), -min(ys)), LAWN_Z)
        blend_horizon.blend_in(model, own)
        for piece in beyond:
            piece.parent = root
    if around.given(own):
        for piece in blend_around.build(model, ground, LAWN_Z):
            piece.parent = root
    models = prototypes(model)
    for piece in blend_horizon.scrub(model, own, ground, models, LAWN_Z) if beyond else ():
        piece.parent = root
    used = set()
    for number, (x, y, h, width, yaw, species) in enumerate([*woodland(key, plot.woods(own, levels)), *woodland(key, horizon.trees(own, ground))]):
        z = LAWN_Z + ground(x, y) - 0.21
        for source in choose(models[species], number, h):
            obj = source
            if source in used:
                obj = source.copy()
                model.group.objects.link(obj)
            obj.parent = root
            obj["tree"] = number
            obj.location = x, -y, z
            obj.rotation_euler.z = yaw
            obj.scale = (width / 10, width / 10, h / 10)
            used.add(source)
    parts = [obj for variants in models for pair in variants for obj in pair]
    leaves = {obj.active_material for obj in parts}
    for obj in parts:
        if obj not in used:
            bpy.data.objects.remove(obj)
    # A hint of blue scattered daylight separates successive layers of trees.
    # The distance comes from the actual mesh hit, including in reflections.
    # In the film the air is clear: only the far rows pale a little, without turning blue.
    near, far, depth, color = (10, 120, 0.07, (0.80, 0.84, 0.86, 1)) if model.film else (8, 65, 0.145, (0.61, 0.76, 0.89, 1))
    for material in leaves:
        tree = material.node_tree
        distance = tree.nodes.new("ShaderNodeCameraData")
        haze = tree.nodes.new("ShaderNodeMapRange")
        haze.inputs["From Min"].default_value = near
        haze.inputs["From Max"].default_value = far
        haze.inputs["To Max"].default_value = 0.026 if dusk else depth
        if hasattr(material, "cycles"):
            material.cycles.emission_sampling = "NONE"
        bsdf = tree.nodes.get("Principled BSDF")
        bsdf.inputs["Emission Color"].default_value = color
        tree.links.new(distance.outputs["View Distance"], haze.inputs["Value"])
        tree.links.new(haze.outputs["Result"], bsdf.inputs["Emission Strength"])
    if reveal is None:
        return root
    # Rise from beneath the opaque lawn as the plans give way to the finished site.
    for frame, z in ((reveal[0], -40), (reveal[1], 0)):
        root.location.z = z
        root.keyframe_insert(data_path="location", frame=frame)
        for piece in beyond:  # a mountain stands still while the wood rises
            piece.location.z = -z
            piece.keyframe_insert(data_path="location", frame=frame)


def sky(scene, bg, sun):
    """A clear daylight gradient with a luminous horizon. Only modeled geometry forms the land."""
    tree = scene.world.node_tree
    coords = tree.nodes.new("ShaderNodeTexCoord")
    axes = tree.nodes.new("ShaderNodeSeparateXYZ")
    tree.links.new(coords.outputs["Generated"], axes.inputs[0])
    gradient = tree.nodes.new("ShaderNodeValToRGB")
    stops = gradient.color_ramp.elements
    stops[0].color = (1.25, 1.49, 1.68, 1)
    stops.new(0.26).color = (0.54, 0.89, 1.4, 1)
    stops[1].color = (0.34, 0.65, 1.20, 1)
    tree.links.new(axes.outputs["Z"], gradient.inputs["Fac"])
    tree.links.new(gradient.outputs["Color"], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = 2.55
    sun.data.energy = 12.3
    sun.data.color = (1, 0.811, 0.583)
    scene.view_settings.exposure = 0.43


def hazes(scene):
    """(strength, colour) sockets of the light scattered in front of the distant trees."""
    # A still uses the window landscape; a tour plants the same trees as its forest reveal.
    root = scene.objects.get("Window landscape") or scene.objects.get("Forest reveal")
    out = []
    for mat in {obj.active_material for obj in root.children if obj.active_material} if root else ():
        shader = mat.node_tree.nodes.get("Principled BSDF")
        strength = shader.inputs["Emission Strength"]
        if strength.is_linked:
            out.append((strength.links[0].from_node.inputs["To Max"], shader.inputs["Emission Color"]))
    return out


def grade_haze(scene, gain, tint):
    """Match the trees' distant scattering to the preset's exterior light."""
    for strength, color in hazes(scene):
        strength.default_value *= gain
        color.default_value = (*[value * channel for value, channel in zip(color.default_value, tint)], 1)
