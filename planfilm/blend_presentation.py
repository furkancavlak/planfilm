"""Coloured presentation plan on the paper, for the staged opening. Runs inside Blender.

The raster comes from presentation_plan (numpy). It lies on the slab as a
camera-only emission sheet, so the masonry rises out of its poché; room names are
text objects. ``fade`` returns the two inputs to key: the sheet and the labels.
"""

import bpy
import numpy as np
from mathutils import Matrix

from planfilm import presentation_plan
from planfilm.materials import looks

# Emission that matches the blueprint paper (2.45, 2.34, 2.13) for a white pixel.
PAPER = (2.45, 2.34, 2.13)
INK = (0.032, 0.03, 0.028)


def _material(name, image=None, color=None):
    """Camera-only emission with a keyable fade (the returned socket, 1 = shown).

    The image is premultiplied: emission adds its colour, and the transparent part
    lets ``1 - alpha`` of the paper behind through.
    """
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    tree.nodes.clear()
    out = tree.nodes.new("ShaderNodeOutputMaterial")
    glow = tree.nodes.new("ShaderNodeEmission")
    clear = tree.nodes.new("ShaderNodeBsdfTransparent")
    add = tree.nodes.new("ShaderNodeAddShader")
    fade = tree.nodes.new("ShaderNodeValue")
    fade.name = "Fade"
    fade.outputs[0].default_value = 1.0
    cover = tree.nodes.new("ShaderNodeMath")
    cover.operation = "MULTIPLY"
    rest = tree.nodes.new("ShaderNodeMath")
    rest.operation = "SUBTRACT"
    rest.inputs[0].default_value = 1.0
    tint = tree.nodes.new("ShaderNodeVectorMath")
    tint.operation = "MULTIPLY"
    if image is not None:
        tex = tree.nodes.new("ShaderNodeTexImage")
        tex.image = image
        tex.interpolation = "Cubic"
        tex.extension = "CLIP"
        tree.links.new(tex.outputs["Color"], tint.inputs[0])
        tree.links.new(tex.outputs["Alpha"], cover.inputs[0])
        tint.inputs[1].default_value = PAPER
    else:
        tint.inputs[0].default_value = color
        tint.inputs[1].default_value = (1, 1, 1)
        cover.inputs[0].default_value = 1.0
    tree.links.new(fade.outputs[0], cover.inputs[1])
    tree.links.new(fade.outputs[0], glow.inputs["Strength"])
    tree.links.new(tint.outputs[0], glow.inputs["Color"])
    tree.links.new(cover.outputs[0], rest.inputs[1])
    tree.links.new(rest.outputs[0], clear.inputs["Color"])
    tree.links.new(glow.outputs[0], add.inputs[0])
    tree.links.new(clear.outputs[0], add.inputs[1])
    tree.links.new(add.outputs[0], out.inputs["Surface"])
    if hasattr(getattr(mat, "cycles", None), "emission_sampling"):
        mat.cycles.emission_sampling = "NONE"
    return mat, fade.outputs[0]


def _camera_only(obj):
    obj.visible_diffuse = obj.visible_glossy = obj.visible_shadow = False
    obj.visible_transmission = obj.visible_volume_scatter = False


def _image(rgba):
    h, w = rgba.shape[:2]
    image = bpy.data.images.new("Presentation plan", w, h, alpha=True, float_buffer=True)
    # Blender stores rows from the bottom; row 0 of the raster is the plan's rear.
    image.alpha_mode = "CHANNEL_PACKED"
    image.pixels.foreach_set(np.ascontiguousarray(rgba[::-1]).ravel())
    image.pack()
    return image


def _text(model, body, x, y, size, mat, z):
    curve = bpy.data.curves.new(f"Label | {body}", "FONT")
    curve.body = body
    curve.size = size
    curve.align_x = "CENTER"
    curve.align_y = "CENTER"
    curve.space_character = 1.06
    curve.materials.append(mat)
    obj = bpy.data.objects.new(curve.name, curve)
    model.group.objects.link(obj)
    obj.location = (x, -y, z)
    _camera_only(obj)
    return obj


def build(model, plan, level, entry):
    """Return (sheet, labels, sheet_fade, label_fade) in plan metres, unanimated."""
    floor = model.look.get("floor")
    tones = looks.FLOORS[floor][1] if floor else None
    # A furniture pack colours the drawn furniture with its own main tones.
    pack = getattr(model, "pack", None)
    furniture = presentation_plan.pack_tones(pack.get("palette")) if pack else None
    rgba, (x0, y0, x1, y1) = presentation_plan.render(level, entry, tones, furniture=furniture)
    old_group, old_datum = model.group, model.datum
    try:
        model.collection("07 | Presentation plan")
        model.datum = Matrix.Identity(4)
        mat, sheet_fade = _material("Presentation | Plan", image=_image(rgba))
        model.materials[mat.name] = mat
        z = 0.0205
        points = [(x0, -y1, z), (x1, -y1, z), (x1, -y0, z), (x0, -y0, z)]
        sheet = model.mesh(points, [(0, 1, 2, 3)], mat.name, Matrix.Identity(4), mat.name)
        uv = sheet.data.uv_layers.new(name="UVMap")
        for loop, (u, v) in zip(uv.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
            loop.uv = (u, v)
        _camera_only(sheet)
        ink, label_fade = _material("Presentation | Labels", color=INK)
        grey, _ = _material("Presentation | Area", color=tuple(c * 3.2 for c in INK))
        labels = []
        for label in presentation_plan.labels(level):
            size = label["size"]
            labels.append(_text(model, label["name"], label["x"], label["y"], size, ink, z + 0.002))
            area = f"{label['area']:.1f} m²".replace(".", ",")
            labels.append(
                _text(model, area, label["x"], label["y"] + size * 1.15, size * 0.66, grey, z + 0.002)
            )
        return sheet, labels, sheet_fade, [label_fade, grey.node_tree.nodes["Fade"].outputs[0]]
    finally:
        model.group, model.datum = old_group, old_datum
