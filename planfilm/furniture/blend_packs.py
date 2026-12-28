"""Put a furniture pack's models where the code-built pieces would stand.

Runs only when the plan names a pack (``model.pack``). Each asset is imported once per
Blender session, merged into one mesh in a normalised frame (footprint centred on the
origin, bottom at z = 0, front towards -Y, unit and turn fixes applied) and shared by
every placement. A placement is one parentless mesh object carrying ``item_id``, like the
code-built parts, so stills, clips, assemblies, tours and the staged arrival animate it
unchanged. Anything that cannot be used falls back to the code-built piece.
"""

import math

import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import blend_skin, packs, placement, upholstery

_TEMPLATES = {}  # asset name -> dict(mesh, size, triangles) or None when unusable
_SAID = set()
_STOOD = {}  # measured piece -> how it differs from the plan, None when it does not


def say(line):
    if line not in _SAID:
        _SAID.add(line)
        print("PlanFilm: pack", line, flush=True)


def _remove(objects):
    for obj in objects:
        if obj.name in bpy.data.objects:
            bpy.data.objects.remove(obj, do_unlink=True)


def template(pack, name, materials=None):
    """The shared, normalised mesh of an asset, or None (logged once) if unusable."""
    if name in _TEMPLATES:
        return _TEMPLATES[name]
    _TEMPLATES[name] = None
    spec = pack["assets"][name]
    path = packs.asset_path(spec["file"])
    if not path.is_file():
        say(f"{pack['id']}: {name} missing ({spec['file']}), code-built piece used")
        return None
    before = set(bpy.data.objects)
    try:
        with bpy.context.temp_override(collection=bpy.context.scene.collection):
            bpy.ops.import_scene.gltf(filepath=str(path), loglevel=50)
    except (RuntimeError, TypeError, ValueError) as exc:
        _remove(set(bpy.data.objects) - before)
        say(f"{pack['id']}: {name} failed to import ({exc}), code-built piece used")
        return None
    new = [o for o in bpy.data.objects if o not in before]
    meshes = [o for o in new if o.type == "MESH" and o.data.polygons]
    if not meshes:
        _remove(new)
        say(f"{pack['id']}: {name} has no mesh, code-built piece used")
        return None
    bpy.context.view_layer.update()
    for obj in new:
        obj.animation_data_clear()  # e.g. a cabinet door clip would override placement
    for obj in meshes:
        world = obj.matrix_world.copy()
        obj.parent = None
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        obj.data.transform(world)
        obj.matrix_world = Matrix.Identity(4)
    first = meshes[0]
    if len(meshes) > 1:
        with bpy.context.temp_override(
            active_object=first,
            object=first,
            selected_objects=meshes,
            selected_editable_objects=meshes,
        ):
            bpy.ops.object.join()
    mesh = first.data
    fix = Matrix.Rotation(math.radians(spec.get("yaw_deg", 0)), 4, "Z") @ Matrix.Scale(
        spec.get("scale", 1), 4
    )
    mesh.transform(fix)
    if spec.get("fabric") and materials:
        _upholster(mesh, spec["fabric"], materials)
    triangles = sum(len(p.vertices) - 2 for p in mesh.polygons)
    target = spec.get("decimate")
    if target and triangles > target:
        mod = first.modifiers.new("Pack decimate", "DECIMATE")
        mod.ratio = target / triangles
        mod.use_collapse_triangulate = True
        bpy.context.view_layer.update()
        reduced = bpy.data.meshes.new_from_object(first.evaluated_get(bpy.context.evaluated_depsgraph_get()))
        first.modifiers.clear()
        mesh = reduced
        triangles = sum(len(p.vertices) - 2 for p in mesh.polygons)
    xs, ys, zs = zip(*(v.co for v in mesh.vertices))
    low = Vector((min(xs), min(ys), min(zs)))
    high = Vector((max(xs), max(ys), max(zs)))
    mesh.transform(Matrix.Translation(-Vector(((low.x + high.x) / 2, (low.y + high.y) / 2, low.z))))
    mesh.name = "Pack | " + name
    if spec.get("tone"):
        _tone(mesh, spec["tone"])
    for mat in mesh.materials:
        if glows(mat, spec):
            glow(mat, False)
    _remove([o for o in bpy.data.objects if o not in before])
    _TEMPLATES[name] = dict(mesh=mesh, size=tuple(high - low), triangles=triangles)
    return _TEMPLATES[name]


def finish_surfaces(model):
    """Give the models that stand in the house the materials their records name."""
    for name, info in _TEMPLATES.items():
        surface = model.pack["assets"].get(name, {}).get("surface") if model.pack else None
        if info and surface and info["mesh"].users:
            blend_skin.dress(info["mesh"], surface, model.pack, name, info["size"])


def _tone(mesh, tone):
    """Shift the hue (0.5 keeps it), saturation and brightness of a model's own pictures."""
    for mat in mesh.materials:
        bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat and mat.node_tree else None
        links = bsdf.inputs["Base Color"].links if bsdf else ()
        if links:
            source, node = links[0].from_socket, mat.node_tree.nodes.new("ShaderNodeHueSaturation")
            for key, value in zip(("Hue", "Saturation", "Value"), tone):
                node.inputs[key].default_value = value
            mat.node_tree.links.new(source, node.inputs["Color"])
            mat.node_tree.links.new(node.outputs[0], bsdf.inputs["Base Color"])


def _upholster(mesh, spec, materials):
    """Dye the model's own fabric in the set's colour; its wood and metal stay as they are."""
    cloth = materials.get(spec["key"])
    if cloth is None or not mesh.uv_layers.active:
        return
    mesh.calc_loop_triangles()
    count = len(mesh.loop_triangles)
    corners, loops, owner = (np.empty(n, dtype=np.int32) for n in (count * 3, count * 3, count))
    areas, uv = np.empty(count, dtype=np.float32), np.empty(len(mesh.loops) * 2, dtype=np.float32)
    mesh.loop_triangles.foreach_get("vertices", corners)
    mesh.loop_triangles.foreach_get("loops", loops)
    mesh.loop_triangles.foreach_get("polygon_index", owner)
    mesh.loop_triangles.foreach_get("area", areas)
    mesh.uv_layers.active.data.foreach_get("uv", uv)
    corners, uv = corners.reshape(-1, 3), uv.reshape(-1, 2)[loops].reshape(-1, 3, 2)
    slots = np.empty(len(mesh.polygons), dtype=np.int32)
    mesh.polygons.foreach_get("material_index", slots)
    colours, pictures = np.zeros((count, 3)), {}
    for index, mat in enumerate(mesh.materials):
        image = _picture(mat)
        if image is None:
            continue
        pixels = np.empty(len(image.pixels), dtype=np.float32)
        image.pixels.foreach_get(pixels)
        pictures[index] = pixels.reshape(image.size[1], image.size[0], -1)
        here = slots[owner] == index
        colours[here] = upholstery.read(pictures[index], uv[here])
    dyed = upholstery.fabric(corners, len(mesh.vertices), areas, colours, spec)
    for index, picture in pictures.items():
        here = dyed & (slots[owner] == index)
        if not here.any():
            continue
        shade = np.where(colours <= 0.04045, colours / 12.92, ((colours + 0.055) / 1.055) ** 2.4)
        grey = float(np.average(shade[here] @ (0.2126, 0.7152, 0.0722), weights=areas[here]))
        where = upholstery.mask(picture, spec)
        mesh.materials.append(_dye(mesh.materials[index], tuple(cloth.diffuse_color), grey, where))
        slots[owner[here]] = len(mesh.materials) - 1
    mesh.polygons.foreach_set("material_index", slots)


def _picture(mat):
    """The image behind a material's base colour, or None."""
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat and mat.node_tree else None
    links = bsdf.inputs["Base Color"].links if bsdf else ()
    node = links[0].from_node if links else None
    return node.image if node and node.type == "TEX_IMAGE" and node.image and node.image.size[0] else None


def _dye(mat, colour, grey, where):
    """A copy of ``mat`` in ``colour``: the picture keeps its folds and weave, not its hue.

    ``where`` is the dye's strength per pixel; wood that shares a piece with the cloth is 0.
    """
    mat = mat.copy()
    tree = mat.node_tree
    socket = tree.nodes["Principled BSDF"].inputs["Base Color"]
    picture = socket.links[0].from_socket
    shade = tree.nodes.new("ShaderNodeRGBToBW")
    tree.links.new(picture, shade.inputs[0])
    # Around 1 where the cloth has its usual tone; a near-black leather has noisy
    # extremes, so the darkest creases and brightest scuffs are held back.
    level = tree.nodes.new("ShaderNodeMapRange")
    level.inputs["From Max"].default_value = 2 * max(grey, 1e-4)
    level.inputs["To Min"].default_value, level.inputs["To Max"].default_value = 0.2, 1.8
    tree.links.new(shade.outputs[0], level.inputs["Value"])
    dye = tree.nodes.new("ShaderNodeVectorMath")
    dye.operation = "SCALE"
    dye.inputs[0].default_value = colour[:3]
    tree.links.new(level.outputs[0], dye.inputs["Scale"])
    height, width = where.shape
    image = bpy.data.images.new(mat.name + " cloth", width, height, alpha=False)
    image.colorspace_settings.name = "Non-Color"
    image.pixels.foreach_set(np.dstack([where] * 3 + [np.ones_like(where)]).astype(np.float32).ravel())
    image.pack()
    cloth = tree.nodes.new("ShaderNodeTexImage")
    cloth.image = image
    for link in picture.node.inputs["Vector"].links:
        tree.links.new(link.from_socket, cloth.inputs["Vector"])
    mix = tree.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    tree.links.new(cloth.outputs["Color"], mix.inputs[0])
    tree.links.new(picture, mix.inputs[6])
    tree.links.new(dye.outputs[0], mix.inputs[7])
    tree.links.new(mix.outputs[2], socket)
    return mat


def glows(mat, spec):
    """Whether the model record names this material as part of the light."""
    return mat is not None and any(p.lower() in mat.name.lower() for p in spec.get("glow", []))


def glow(mat, on, strength=4.0, tint=(1.0, 0.72, 0.45)):
    """Keep an imported emission map, or supply a warm colour for an unpainted bulb."""
    bsdf = mat.node_tree.nodes.get("Principled BSDF") if mat.node_tree else None
    if bsdf is None:
        return
    if hasattr(mat, "cycles"):
        mat.cycles.emission_sampling = "NONE"  # the added lamp lights the room
    colour = bsdf.inputs["Emission Color"]
    if on and not colour.is_linked:
        colour.default_value = (*tint, 1)
    bsdf.inputs["Emission Strength"].default_value = strength if on else 0.0
    return bsdf


def _stats(model):
    if not hasattr(model, "pack_stats"):
        model.pack_stats = dict(models=0, triangles=0, code=0, lamps=[], hung=[])
    return model.pack_stats


def _instance(model, name, info, matrix, index=None):
    obj = bpy.data.objects.new(name, info["mesh"])
    if index is not None:
        obj["item_id"] = index
    elif hasattr(model, "item_id"):
        obj["item_id"] = model.item_id
    model.group.objects.link(obj)
    obj.matrix_world = matrix
    stats = _stats(model)
    stats["models"] += 1
    stats["triangles"] += info["triangles"]
    return obj


def place(model, level, index, item, w, d, room):
    """Place the pack's model for ``level["items"][index]``; False keeps the code piece.

    ``model.datum`` is already the item's frame (centre on the floor, front to -Y),
    and w x d is the slot in that frame, as blend_furniture.build receives them.
    """
    pack = model.pack
    stats = _stats(model)
    name = packs.slot(level, index)
    if name == "coffee_table" and room == "living":
        _ceiling_light(model, level, item, index)
    if name is None:
        return False
    measured = {}
    for asset in packs.candidates(pack, name):
        info = template(pack, asset, model.materials)
        if info is not None:
            measured[asset] = info["size"]
    choice = packs.choose(pack, level, index, measured)
    asset = choice["asset"]
    if asset is not None and asset not in measured:
        asset = None  # every candidate that fits is missing on disk
        choice["reason"] = "model files missing"
    if asset is None:
        stats["code"] += 1
        if choice["reason"] != "no model in pack":
            say(f"{pack['id']}: item {index} {item['kind']} ({name}) code-built: {choice['reason']}")
        return False
    info = _TEMPLATES[asset]
    s = choice["scale"]
    turn = Matrix.Rotation(math.pi / 2, 4, "Z") if choice["turn"] else Matrix.Identity(4)
    _instance(model, asset, info, model.datum @ turn @ Matrix.Scale(s, 4))
    if item["kind"] == "tv":
        _screen(model, w, min(w, info["size"][0] * s), info["size"][2] * s)
    return True


def exact(model, item):
    """A piece the arranger chose and measured: it stands as the item says, or not at all."""
    name = item["model"]
    known = model.pack and name in model.pack["assets"]
    info = template(model.pack, name, model.materials) if known else None
    if info is None:
        say(f"piece {name} missing, its place stays free")
        return None
    x, y, w, d = item["rect"]
    turn = item.get("yaw", item.get("rotation", 0))
    k = item.get("scale", 1.0)
    size = [k * v for v in item.get("stretch") or (1, 1, 1)]
    origin = Matrix.Translation((x + w / 2, -y - d / 2, item.get("z", 0.0)))
    matrix = origin @ Matrix.Rotation(-math.radians(turn), 4, "Z")
    obj = _instance(model, name, info, matrix @ Matrix.Diagonal((*size, 1)))
    if model.film and "item_id" in obj:
        # Only actual placements can light a room. _hang has its own lights.
        obj["film_model"] = name
    if "tall" in item:
        points = [obj.matrix_world @ Vector(c) for c in obj.bound_box]
        _STOOD[_place(item)] = placement.astray(item, [(p.x, -p.y, p.z) for p in points])
    return obj


def _place(item):
    return item["model"], *item["rect"]


def audit(items, room=lambda item: ""):
    """Stop before the first frame when a measured piece is not in the scene as planned."""
    wrong = []
    for item in items:
        if item.get("model") and "tall" in item:
            text = _STOOD.get(_place(item), "sahnede yok")
            if text:
                wrong.append(f"{room(item)} {item['model']} {text}".strip())
    _STOOD.clear()
    if wrong:
        more = f" (ve {len(wrong) - 3} parça daha)" if len(wrong) > 3 else ""
        line = "; ".join(wrong[:3]) + more
        print(packs.MISMATCH, line, flush=True)
        raise RuntimeError("The scene differs from the plan: " + line)


def _screen(model, slot_w, w, h):
    """The code-built TV on top of a model TV unit (as blend_furniture.build draws it).

    The screen top never rises above the code-built set's (0.481 + 0.49 w), which the
    layout's window check assumed; a taller unit carries a smaller screen.
    """
    b = model.box
    tall = min(w * 0.49, 0.435 + slot_w * 0.49 - h)
    if tall < 0.25:
        return
    wide = tall / 0.49
    b(0, 0, h, 0.4, 0.137, 0.055, "black")
    b(0, 0, h + 0.046, wide * 0.87, 0.041, tall, "black", 0.016)
    b(0, -0.021, h + 0.069, wide * 0.84, 0.006, tall * 0.94, "screen")


def _hang(model, slot, x, y, ceiling, lowest, footprint, index=None):
    """Hang a slot's lamp with its top at the ceiling; None when nothing suitable."""
    pack = model.pack
    stats = _stats(model)
    for asset in pack.get("slots", {}).get(slot, []):
        info = template(pack, asset, model.materials)
        if info is None:
            continue
        sx, sy, sz = info["size"]
        # Shrink to keep the head height, never below the pack's 85 percent.
        s = min(1.0, (ceiling - lowest) / sz, footprint / max(sx, sy))
        if s < packs.LOW:
            say(f"{pack['id']}: {asset} too long for {slot} here, code lamp kept")
            continue
        half = max(sx, sy) * s / 2
        if any(math.hypot(x - u, y - v) < half + r for u, v, r in stats["hung"]):
            return True  # a lamp already hangs here; do not add the code one either
        matrix = Matrix.Translation((x, y, ceiling - sz * s)) @ Matrix.Scale(s, 4)
        obj = _instance(model, asset, info, matrix, index)
        stats["hung"].append((x, y, half))
        stats["lamps"].append((obj, pack["assets"][asset], info))
        return True
    return False


def pendant(model, x, y, start, ceiling, size):
    """Replace the lighting section's pendant over a table (size 0.49) or an island (0.32)."""
    if model.pack.get("rooms") == "full":
        return True  # the arranger has hung the lamps of its tables itself
    slot = "island_pendant" if size < 0.4 else "pendant"
    # The code globe ends 0.21 m under ``start``; a model hangs no lower (walk clearance).
    return _hang(model, slot, x, y, ceiling, start - 0.21, 1.2 if slot == "pendant" else 0.8)


def _ceiling_light(model, level, item, index):
    x, y, w, d = item["rect"]
    ceiling = level["height"] - 0.026
    # Head room under a living-room fixture: 2.0 m, or a little less on low ceilings.
    _hang(model, "living_ceiling", x + w / 2, -y - d / 2, ceiling, min(2.0, ceiling - 0.6), 1.0, index)


def light(model, preset):
    """Light the pack's lamps with the look preset (dusk, night); off in daylight."""
    stats = getattr(model, "pack_stats", None)
    if not stats or not stats["lamps"]:
        return
    on = bool(preset.spot_power)
    for obj, spec, info in stats["lamps"]:
        for mat in obj.data.materials:
            if glows(mat, spec):
                glow(mat, on)
        if not on:
            continue
        data = bpy.data.lights.new("Pack lamp", "POINT")
        data.energy = preset.pendant_power * spec.get("light", 1.0) * 2.2
        data.color = (1.0, 0.77, 0.55)
        data.shadow_soft_size = 0.09
        lamp = bpy.data.objects.new("Pack lamp", data)
        model.group.objects.link(lamp)
        # A child of the fixture, at its bulbs, so it follows any arrival animation.
        lamp.parent = obj
        lamp.location = (0, 0, info["size"][2] * 0.3)
        lamp.visible_glossy = False


def finishes(materials, pack):
    """Give the code-built pieces the pack's scanned fabrics, woods and rugs."""
    from planfilm.materials.blend import blend_materials

    root = packs.asset_root()
    specs = dict(pack.get("finishes", {}))
    if "linen" in specs:
        specs.setdefault("sofa", specs["linen"])
    for key, spec in specs.items():
        scan = pack["scans"][spec["scan"]]
        path = root / scan["color"]
        if not path.is_file():
            say(f"{pack['id']}: scan {spec['scan']} missing ({scan['color']}), procedural {key} kept")
            continue
        for name, axis in ((key, 2), (key + "_rail", 0), (key + "_rail_y", 1)):
            if name in materials:
                _scan(blend_materials, materials[name], root, scan, spec, axis)


FABRIC = set("linen cotton drapery rust velvet seat sofa blanket rug stripe".split())


def _linear(code):
    """An sRGB hex colour as a linear shader colour."""
    parts = [v / 255 for v in bytes.fromhex(code.lstrip("#"))]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts) + (1,)


def _scan(bm, mat, root, scan, spec, axis):
    tint = tuple(mat.diffuse_color)
    tree = mat.node_tree
    old = tree.nodes.get("Principled BSDF")
    rough = old.inputs["Roughness"].default_value if old else 0.6
    metallic = old.inputs["Metallic"].default_value if old else 0
    tree.nodes.clear()
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    out.location = 300, 300
    bsdf = tree.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.name = "Principled BSDF"
    tree.links.new(bsdf.outputs[0], out.inputs["Surface"])
    bsdf.inputs["Base Color"].default_value = tint
    bsdf.inputs["Roughness"].default_value = rough
    bsdf.inputs["Metallic"].default_value = metallic
    surface = bm.Surface(mat)
    name = mat.name.split("_rail")[0]
    fabric = name in FABRIC
    if fabric:
        surface.bsdf["Sheen Weight"].default_value = 0.2
        surface.bsdf["Sheen Roughness"].default_value = 0.55
        # A white sheen washes dark rugs and velvets grey at grazing angles.
        surface.bsdf["Sheen Tint"].default_value = tuple(min(1, 2 * c) for c in tint[:3]) + (1,)
    else:
        surface.bsdf["Coat Weight"].default_value = 0.13
        surface.bsdf["Coat Roughness"].default_value = 0.32
        surface.grain(axis)
    image = bpy.data.images.load(str(root / scan["color"]), check_existing=True)
    size = spec.get("tile_m", scan.get("tile_m", 1.0))
    extent = size * image.size[1] / max(1, image.size[0])
    uv = surface.vector(surface.offset, "DIVIDE", (size, extent, extent), -1120, 330)
    albedo = surface.texture(image, uv, 460)
    if spec.get("contrast"):
        # Bring out a faint woven pattern (a jacquard reads flat once tinted).
        punch = surface.node("BrightContrast", -700, 520)
        punch.inputs["Contrast"].default_value = spec["contrast"]
        surface.connect(albedo, punch.inputs["Color"])
        albedo = punch.outputs["Color"]
    gain = tuple(t / a for t, a in zip(tint, bm.mean_rgb(image)))
    tinted = surface.vector(albedo, "MULTIPLY", gain, -535, 460)
    colour = surface.blend(tint, tinted, 0.88, -285, 460)
    if spec.get("figure"):
        # Two yarns: the scan's lighter figure is woven in its own colour.
        middle = sum(bm.mean_rgb(image)) / 3
        figure = surface.node("MapRange", -700, 700)
        figure.inputs["From Min"].default_value = middle * 0.92
        figure.inputs["From Max"].default_value = middle * 1.14
        surface.connect(albedo, figure.inputs["Value"])
        woven = surface.blend(colour, _linear(spec["figure"]), 0.5, -60, 560)
        surface.connect(figure.outputs[0], woven.node.inputs[0])
        colour = woven
    surface.connect(colour, surface.bsdf["Base Color"])
    for role, socket in (("roughness", "Roughness"), ("height", None)):
        if role not in scan or not (root / scan[role]).is_file():
            continue
        data = bpy.data.images.load(str(root / scan[role]), check_existing=True)
        data.colorspace_settings.name = "Non-Color"
        texture = surface.texture(data, uv, 120 if socket else -220)
        if socket:
            base = (rough, rough, rough, 1)
            surface.connect(surface.blend(base, texture, 0.5, -535, 120), surface.bsdf[socket])
        else:
            surface.relief(texture, 0.0012 if fabric else 0.0006, 0.35 if fabric else 0.22)


def report(model):
    stats = getattr(model, "pack_stats", None)
    if stats:
        say(
            f"{model.pack['id']}: {stats['models']} model pieces, {stats['triangles']} triangles, "
            f"{stats['code']} items code-built"
        )
