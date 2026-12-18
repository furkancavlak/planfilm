"""Low-sun skies and a sun bearing that actually reaches the house.

Used by the ``golden`` and ``morning`` look presets (see blend_lighting.LIGHT_PRESETS).
Two jobs, both only on request of a preset, never on the legacy path:

* ``grade_sky`` turns the world into a low-sun sky: a coloured horizon-to-zenith
  gradient and a soft glow around the sun's direction. On the modelled-landscape
  path the gradient replaces the stops of ``blend_landscape.sky``; on the HDR path
  it multiplies the photograph so its horizon warms or pales.
* ``seek_bearing`` tries sun bearings and elevations with ray casts and picks the
  lowest sun that still lands on the floors (and, in a tour, on the front facade),
  so planted trees or the house itself do not keep everything in shade.
"""

import math
from dataclasses import dataclass

import bpy
from mathutils import Vector


@dataclass(frozen=True)
class SkyGrade:
    horizon: tuple  # landscape gradient at the horizon (linear RGB, can exceed 1)
    middle: tuple  # at a quarter of the way up
    zenith: tuple  # overhead
    hdr_horizon: tuple  # HDR photograph multiplier at the horizon
    hdr_zenith: tuple  # and overhead
    glow: tuple  # colour and strength of the halo around the sun
    glow_power: float  # halo tightness; larger is smaller
    elevations: tuple  # sun elevations tried, lowest first, in degrees
    energy_floor: float  # least floor irradiance kept as the sun drops, x sin(19 deg)


SKY_GRADES = {
    "golden": SkyGrade(
        (2.35, 1.22, 0.58),
        (1.12, 0.84, 0.76),
        (0.40, 0.55, 0.98),
        (1.45, 0.86, 0.56),
        (0.86, 0.86, 1.0),
        (2.6, 1.05, 0.38),
        5.0,
        (8, 11, 14, 18),
        0.62,
    ),
    "morning": SkyGrade(
        (1.62, 1.6, 1.52),
        (1.0, 1.12, 1.32),
        (0.56, 0.78, 1.18),
        (1.08, 1.08, 1.06),
        (0.86, 0.95, 1.1),
        (1.2, 1.2, 1.1),
        9.0,
        (10, 13, 16, 20),
        0.6,
    ),
}

GLOW_NODE = "Look | sun glow"
PASSABLE = {"glass", "drapery"}


def _node(tree, kind, x, y):
    node = tree.nodes.new(kind)
    node.location = (x, y)
    return node


def grade_sky(scene, preset_id, to_sun, *, landscape):
    """Grade the world for a low sun. Returns False if the preset has no sky grade."""
    grade = SKY_GRADES.get(preset_id)
    if grade is None or scene.world is None:
        return False
    tree = scene.world.node_tree
    bg = tree.nodes.get("Background")
    color = bg.inputs["Color"]
    if not color.is_linked:
        return False
    feed = color.links[0].from_socket
    coords = _node(tree, "ShaderNodeTexCoord", -1500, -500)
    axes = _node(tree, "ShaderNodeSeparateXYZ", -1300, -500)
    tree.links.new(coords.outputs["Generated"], axes.inputs[0])
    ramp = None
    if landscape:
        ramp = next((n for n in tree.nodes if n.type == "VALTORGB"), None)
    if ramp is not None:
        stops = ramp.color_ramp.elements
        stops[0].color = (*grade.horizon, 1)
        stops[-1].color = (*grade.zenith, 1)
        if len(stops) > 2:
            stops[1].color = (*grade.middle, 1)
        graded = feed
    else:
        tint = _node(tree, "ShaderNodeValToRGB", -1100, -500)
        tint.color_ramp.elements[0].color = (*grade.hdr_horizon, 1)
        tint.color_ramp.elements[1].position = 0.45
        tint.color_ramp.elements[1].color = (*grade.hdr_zenith, 1)
        tree.links.new(axes.outputs["Z"], tint.inputs["Fac"])
        multiply = _node(tree, "ShaderNodeVectorMath", -800, -400)
        multiply.operation = "MULTIPLY"
        tree.links.new(feed, multiply.inputs[0])
        tree.links.new(tint.outputs["Color"], multiply.inputs[1])
        graded = multiply.outputs[0]
    # A halo around the sun direction, faded out below the horizon.
    toward = _node(tree, "ShaderNodeVectorMath", -1100, -750)
    toward.operation = "DOT_PRODUCT"
    toward.name = GLOW_NODE
    toward.inputs[1].default_value = tuple(to_sun)
    tree.links.new(coords.outputs["Generated"], toward.inputs[0])
    clip = _node(tree, "ShaderNodeMath", -900, -750)
    clip.operation = "MAXIMUM"
    clip.inputs[1].default_value = 0.0
    tree.links.new(toward.outputs["Value"], clip.inputs[0])
    sharp = _node(tree, "ShaderNodeMath", -700, -750)
    sharp.operation = "POWER"
    sharp.inputs[1].default_value = grade.glow_power
    tree.links.new(clip.outputs[0], sharp.inputs[0])
    above = _node(tree, "ShaderNodeMath", -900, -950)
    above.operation = "MULTIPLY"
    above.use_clamp = True
    above.inputs[1].default_value = 12.0
    tree.links.new(axes.outputs["Z"], above.inputs[0])
    shaped = _node(tree, "ShaderNodeMath", -500, -800)
    shaped.operation = "MULTIPLY"
    tree.links.new(sharp.outputs[0], shaped.inputs[0])
    tree.links.new(above.outputs[0], shaped.inputs[1])
    halo = _node(tree, "ShaderNodeVectorMath", -350, -700)
    halo.operation = "SCALE"
    halo.inputs[0].default_value = grade.glow
    tree.links.new(shaped.outputs[0], halo.inputs["Scale"])
    total = _node(tree, "ShaderNodeVectorMath", -200, -500)
    total.operation = "ADD"
    tree.links.new(graded, total.inputs[0])
    tree.links.new(halo.outputs[0], total.inputs[1])
    tree.links.new(total.outputs[0], color)
    return True


def aim_glow(scene, to_sun):
    """Move the halo after the bearing changes."""
    if scene.world is None:
        return
    node = scene.world.node_tree.nodes.get(GLOW_NODE)
    if node is not None:
        node.inputs[1].default_value = tuple(to_sun)


def ray_for(azimuth, elevation):
    """Light travel direction for a bearing (radians from +X) and an elevation in degrees."""
    e = math.radians(elevation)
    return Vector((math.cos(azimuth) * math.cos(e), math.sin(azimuth) * math.cos(e), -math.sin(e)))


def _passable(obj):
    if not getattr(obj, "visible_shadow", True):
        return True
    material = obj.active_material
    return material is not None and material.name in PASSABLE


def _sees(scene, depsgraph, point, to_sun):
    origin = point
    for _ in range(8):
        hit, location, _normal, _index, obj, _matrix = scene.ray_cast(
            depsgraph, origin, to_sun, distance=150
        )
        if not hit:
            return True
        if not _passable(obj):
            return False
        origin = location + to_sun * 0.004
    return False


def floor_points(level, rooms=None, step=0.3, z=0.03, camera=None, scene=None):
    """Sample points on room floors, optionally only those inside the camera frame."""
    from bpy_extras.object_utils import world_to_camera_view

    if camera is not None:
        bpy.context.view_layer.update()
    points = []
    for room in rooms if rooms is not None else level["rooms"]:
        if room["kind"] == "terrace":
            continue
        x, y, w, d = room["rect"]
        nx, ny = max(1, int(w / step)), max(1, int(d / step))
        for i in range(nx):
            for j in range(ny):
                p = Vector((x + (i + 0.5) * w / nx, -(y + (j + 0.5) * d / ny), z))
                if camera is not None:
                    u, v, depth = world_to_camera_view(scene, camera, p)
                    if depth <= 0 or not (0 <= u <= 1 and 0 <= v <= 1):
                        continue
                points.append(p)
    return points


def facade_points(level, step=0.6):
    """Points just outside the front (+Y plan) facade, where a tour approaches."""
    rooms = [r for r in level["rooms"] if r["kind"] != "terrace"]
    if not rooms:
        return []
    front = max(r["rect"][1] + r["rect"][3] for r in rooms)
    left = min(r["rect"][0] for r in rooms)
    right = max(r["rect"][0] + r["rect"][2] for r in rooms)
    n = max(2, int((right - left) / step))
    return [
        Vector((left + (i + 0.5) * (right - left) / n, -(front + 0.35), z))
        for i in range(n)
        for z in (0.5, 1.4, 2.3)
    ]


def seek_bearing(scene, preset_id, groups, prefer, minimum, bias=None):
    """Pick (ray, elevation, score) for the lowest sun that reaches the given points.

    ``groups`` is a list of point lists; the score is their mean lit fraction.
    ``prefer`` is the legacy light travel direction; bearings near it win ties.
    ``bias(ray)`` may add a small preference, such as raking light on a facade.
    Returns None when nothing was sampled.
    """
    grade = SKY_GRADES[preset_id]
    groups = [g[:: max(1, len(g) // 90)] for g in groups if g]
    if not groups:
        return None
    depsgraph = bpy.context.evaluated_depsgraph_get()
    base = math.atan2(prefer[1], prefer[0])
    best = None
    for elevation in grade.elevations:
        for k in range(16):
            azimuth = base + math.radians(22.5 * k)
            ray = ray_for(azimuth, elevation)
            to_sun = -ray
            lit = sum(
                sum(_sees(scene, depsgraph, p, to_sun) for p in g) / len(g) for g in groups
            ) / len(groups)
            turn = min(k, 16 - k) * 22.5
            score = lit - 0.03 * turn / 180 + (bias(ray) if bias else 0.0)
            if best is None or score > best[0]:
                best = (score, ray, elevation, lit)
        if best[3] >= minimum:
            break
    _score, ray, elevation, lit = best
    print(f"PlanFilm: {preset_id} sun at {elevation} deg, {lit:.0%} of samples in sun")
    return ray, elevation, lit


def low_sun_energy(preset_id, energy, elevation):
    """Keep some floor irradiance as the sun drops below the preset's nominal 19 degrees."""
    grade = SKY_GRADES[preset_id]
    drop = math.sin(math.radians(19)) / max(math.sin(math.radians(elevation)), 0.05)
    return energy * min(2.6, max(1.0, drop * grade.energy_floor))
