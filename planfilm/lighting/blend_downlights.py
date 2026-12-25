"""Static upper-storey ceilings and lights for the finished exploration scene."""

import math

import bpy
from mathutils import Matrix

from planfilm.shared.blend import area
from planfilm.shared.rects import subtract



def _panels(level, above):
    """Cover each indoor point once. Only a stair flight continuing up needs a void."""
    occupied = [r["rect"] for r in level["rooms"] if r["kind"] == "terrace"]
    if above:
        occupied.extend(r["rect"] for r in above["rooms"] if r["kind"] == "stairs")
    for room in level["rooms"]:
        if room["kind"] == "terrace":
            continue
        pieces = subtract(room["rect"], occupied)
        occupied.extend(pieces)
        yield from pieces


def _downlight(model, x, y, ceiling, power):
    # The trim sits below the plaster. The diffuser faces down, clear of the trim.
    model.round(x, y, ceiling - 0.016, 0.112, 0.112, 0.016, "black")
    model.round(x, y, ceiling - 0.020, 0.092, 0.092, 0.004, "light")
    lamp = bpy.data.lights.new("Explore | Downlight", "SPOT")
    lamp.color = (1.0, 0.806, 0.635)
    lamp.energy = power
    lamp.spot_size = math.radians(82)
    lamp.spot_blend = 0.85
    lamp.shadow_soft_size = 0.024
    obj = bpy.data.objects.new(lamp.name, lamp)
    model.group.objects.link(obj)
    obj.location = (x, y, ceiling - 0.05)


def _light_panel(model, rect, ceiling):
    x, y, w, d = rect
    cx, cy = x + w / 2, -y - d / 2
    # A painted-wall look keeps the ceiling plaster in its original off-white.
    plaster = "ceiling" if "ceiling" in model.materials else "wall"
    model.box(cx, cy, ceiling, w, d, 0.022, plaster, 0)
    if min(w, d) < 0.9 or w * d < 1.4:
        return

    # Share the ground floor's daylight fill budget between a broad bounce
    # and soft pools of warm light. Narrow passages get one centered row.
    power = 1.02 * w * d
    area(model, (cx, cy, ceiling - 0.085), min(w, d) * 0.82, power * 0.84)
    model.group.objects[-1].visible_glossy = False
    xs = (-0.312, 0.312) if w >= 2.1 else (0.0,)
    ys = (-0.312, 0.312) if d >= 2.1 else (0.0,)
    for u in xs:
        for v in ys:
            _downlight(model, cx + u * w, cy + v * d, ceiling, power * 0.16 / (len(xs) * len(ys)))


def setup(scene, model, plan, args):
    """Complete an assembled scene without touching its daylight, ground floor or camera."""
    levels = plan["floors"]
    if len(levels) < 2 or any(c.get("explore_lighting") for c in scene.collection.children):
        return
    # The existing interior walls already carry window tracks and drapes.
    # Repeating the studio setup would also duplicate the sun and sky nodes.
    old_group, old_datum = model.group, model.datum
    try:
        model.collection("15 | Explore upper lighting")
        model.group["explore_lighting"] = True
        model.datum = Matrix.Identity(4)
        z = levels[0]["height"]
        for i, level in enumerate(levels[1:], 1):
            z += level["height"]
            above = levels[i + 1] if i + 1 < len(levels) else None
            # Leave clearance below the next 180 mm slab. At the top the
            # plaster meets the curtain rail, 24 mm below the roof.
            ceiling = z - (0.209 if above else 0.024)
            for rect in _panels(level, above):
                _light_panel(model, rect, ceiling)
    finally:
        model.group, model.datum = old_group, old_datum
