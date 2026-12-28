"""Draw what ``trim.py`` hangs, the rugs and the glazed shower of a fully laid house."""

import math
import random

import bpy
from mathutils import Matrix

from . import packs


def _frame(x, y, z, turn):
    return Matrix.Translation((x, -y, z)) @ Matrix.Rotation(-math.radians(turn), 4, "Z")


def picture(name, path, rough=0.9, sheen=0.0, bump=0.0):
    """A material that shows an image; ``bump`` gives it the pile of a rug."""
    if name in bpy.data.materials:
        return bpy.data.materials[name]
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    tree = mat.node_tree
    shader = tree.nodes.get("Principled BSDF")
    image = tree.nodes.new("ShaderNodeTexImage")
    image.image = bpy.data.images.load(str(path), check_existing=True)
    image.interpolation = "Cubic"
    tree.links.new(image.outputs["Color"], shader.inputs["Base Color"])
    shader.inputs["Roughness"].default_value = rough
    if sheen:
        shader.inputs["Sheen Weight"].default_value = sheen
        shader.inputs["Sheen Roughness"].default_value = 0.5
    if bump:
        where, noise = tree.nodes.new("ShaderNodeTexCoord"), tree.nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value, noise.inputs["Detail"].default_value = 230, 3
        grey, add, relief = (tree.nodes.new("ShaderNode" + n) for n in ("RGBToBW", "Math", "Bump"))
        add.operation = "MULTIPLY_ADD"
        add.inputs[1].default_value = 0.6
        relief.inputs["Strength"].default_value, relief.inputs["Distance"].default_value = bump, 0.006
        for source, target in (
            (where.outputs["Object"], noise.inputs["Vector"]), (image.outputs["Color"], grey.inputs[0]),
            (noise.outputs["Fac"], add.inputs[0]), (grey.outputs[0], add.inputs[2]),
            (add.outputs[0], relief.inputs["Height"]), (relief.outputs[0], shader.inputs["Normal"]),
        ):
            tree.links.new(source, target)
    return mat


def _image(model, name):
    """File of one of the set's pictures, or None when the set does not have it."""
    file = (model.pack or {}).get("images", {}).get(name)
    path = packs.asset_path(file) if file else None
    return path if path and path.is_file() else None


def _sheet(model, name, verts, faces, uvs, mat, matrix, smooth=False):
    data = bpy.data.meshes.new(name)
    data.from_pydata(verts, [], faces)
    layer = data.uv_layers.new(name="UV")
    for loop in data.loops:
        layer.data[loop.index].uv = uvs[loop.vertex_index]
    data.materials.append(mat)
    if smooth:
        data.polygons.foreach_set("use_smooth", [True] * len(data.polygons))
    data.update()
    obj = bpy.data.objects.new(name, data)
    if hasattr(model, "item_id"):
        obj["item_id"] = model.item_id
    model.group.objects.link(obj)
    obj.matrix_world = matrix
    return obj


def rug(model, item):
    """A woven rug with its own picture, a rounded edge and a faint wave; False without one."""
    path = _image(model, item.get("image"))
    if path is None:
        return False
    x, y, w, d = item["rect"]
    cx, cy, turn = x + w / 2, y + d / 2, item.get("rotation", 0)
    if turn % 180:
        w, d = d, w
    size = bpy.data.images.load(str(path), check_existing=True).size
    upright = (size[1] > size[0]) != (d > w)  # the picture's long side lies along the rug's
    mat = picture("Rug " + path.stem, path, 0.96, 0.25, 0.55)
    nx, ny, thick = max(8, int(w / 0.03)), max(8, int(d / 0.03)), 0.014
    rng = random.Random(int(1000 * (x + y)))
    wave = [rng.uniform(-0.004, 0.004) for _ in range(64)]
    verts, uvs, faces = [], [], []
    for j in range(ny + 1):
        for i in range(nx + 1):
            u, v = i / nx, j / ny
            px, py, edge = (u - 0.5) * w, (v - 0.5) * d, min(min(u, 1 - u) * w, min(v, 1 - v) * d)
            z = 0.002 + thick * min(1, edge / 0.012 + 0.05) + 0.0018 * math.sin(9 * px + 1.3) * math.sin(7 * py)
            if edge == 0:
                px, py, z = px + wave[(i * 7) % 64], py + wave[(j * 5) % 64], 0.001
            verts.append((px, py, z))
            uvs.append((v, u) if upright else (u, v))
            if i and j:
                k = len(verts) - 1
                faces.append((k - nx - 2, k - nx - 1, k, k - 1))
    _sheet(model, "Rug", verts, faces, uvs, mat, _frame(cx, cy, 0, turn), True)
    return True


def shower(model, item):
    """A low tray in its corner behind two panes, with a brass shower head."""
    x, y, w, d = item["rect"]
    model.datum = Matrix.Identity(4)
    cx, cy, high, rail = x + w / 2, -(y + d / 2), 2.02, 0.012
    model.box(cx, cy, 0, w, d, 0.045, "ceramic", 0.012)
    model.round(cx, cy, 0.0455, 0.1, 0.1, 0.004, "brass")
    v, h = item["corner"]
    # The fixed pane stands opposite the side wall, the open one leaves a way in.
    gx = x + w if h == "W" else x
    model.box(gx, cy, 0.045, 0.008, d, high, "glass", 0)
    model.box(gx, cy, 0.045 + high, 0.018, d, rail, "brass", 0.002)
    gy, way = -(y + d) if v == "N" else -y, w * 0.5
    px = cx + (way / 2 if h == "W" else -way / 2)
    model.box(px, gy, 0.045, w - way, 0.008, high, "glass", 0)
    model.box(px, gy, 0.045 + high, w - way, 0.018, rail, "brass", 0.002)
    model.box(gx, gy, 0.045, 0.018, 0.018, high + rail, "brass", 0.002)
    model.datum = _frame(x if h == "W" else x + w, y + d / 2, 0, 270 if h == "W" else 90)
    model.round(0, -0.03, 0.95, 0.022, 0.022, 1.2, "brass")
    model.box(0, -0.2, 2.13, 0.022, 0.36, 0.022, "brass", 0.004)
    model.round(0, -0.36, 2.085, 0.24, 0.24, 0.016, "brass")
    model.box(0, -0.03, 1.02, 0.22, 0.05, 0.05, "brass", 0.01)


def _colour(model, code, rough=0.86):
    from planfilm.blender_scene import finish

    key = "trim_" + code
    if key not in model.materials:
        model.materials[key] = finish(key, code, rough, "plaster")
    return key


def paint(model, level, spec):
    """A thin coat on the walls of a room, open at doors and windows."""
    from .arrange import Side
    from .placement import Floor

    key, floor = _colour(model, spec["color"]), Floor(level, {})
    top, low = min(level["height"] - 0.03, spec.get("top", 99)), 0.083
    model.datum = Matrix.Identity(4)
    for name in spec["sides"]:
        side = Side(floor, level["rooms"][spec["room"]], name)
        if not side.wall:
            continue
        # Stretches of wall, then what is over a door and round a window.
        parts = []
        for a, b in side.spans:
            cursor = a
            for lo, hi, sill, head in sorted(side.windows):
                lo, hi = max(lo, a), min(hi, b)
                if hi <= lo:
                    continue
                parts += [(cursor, lo, low, top), (lo, hi, low, min(sill - 0.03, top)), (lo, hi, head, top)]
                cursor = hi
            parts.append((cursor, b, low, top))
        for a, b, z0, z1 in parts:
            if b - a < 0.004 or z1 - z0 < 0.004:
                continue
            x, y = side.point((a + b) / 2, 0.0015)
            w, d = (b - a, 0.003) if side.flat else (0.003, b - a)
            model.box(x, -y, z0, w, d, z1 - z0, key, 0)


def tiles(model, spec):
    path = _image(model, spec["image"])
    if path is None:
        return
    w, h = spec["size"]
    thick, (u0, v0) = 0.011, spec.get("start", (0, 0))
    model.datum = _frame(*spec["at"], spec["z"], spec["turn"])
    mat = picture("Tiles " + path.stem, path, 0.22)
    u0, v0, u1, v1 = u0 / 1.4, v0 / 0.93, (u0 + w) / 1.4, (v0 + h) / 0.93
    _sheet(model, "Tiles", [(-w / 2, -thick, 0), (w / 2, -thick, 0), (w / 2, -thick, h), (-w / 2, -thick, h)],
           [(0, 1, 2, 3)], [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], mat, model.datum)
    model.box(0, -thick / 2 + 0.0004, 0, w, thick - 0.001, h, "trim", 0)


def art(model, spec):
    path = _image(model, spec["image"])
    if path is None:
        return
    w, h = spec["size"]
    model.datum = _frame(*spec["at"], spec["z"], spec["turn"])
    b, wood, f, deep, mount = model.box, spec.get("wood", "oak"), 0.022, 0.03, 0.05
    b(0, -deep / 2, 0, w, deep, f, wood, 0.003)
    b(0, -deep / 2, h - f, w, deep, f, wood, 0.003)
    for s in (-1, 1):
        b(s * (w / 2 - f / 2), -deep / 2, f, f, deep, h - 2 * f, wood, 0.003)
    b(0, -0.008, f, w - 2 * f, 0.012, h - 2 * f, "cotton", 0)
    x, z0, z1 = w / 2 - f - mount, f + mount, h - f - mount
    _sheet(model, "Picture", [(-x, -0.0155, z0), (x, -0.0155, z0), (x, -0.0155, z1), (-x, -0.0155, z1)], [(0, 1, 2, 3)],
           [(0, 0), (1, 0), (1, 1), (0, 1)], picture("Picture " + path.stem, path, 0.55), model.datum)


def mirror(model, spec):
    if "mirror" not in model.materials:
        mat = bpy.data.materials.new("mirror")
        mat.use_nodes = True
        shader = mat.node_tree.nodes.get("Principled BSDF")
        shader.inputs["Base Color"].default_value = (0.92, 0.93, 0.93, 1)
        shader.inputs["Metallic"].default_value, shader.inputs["Roughness"].default_value = 1, 0.015
        model.materials["mirror"] = mat
    model.datum = _frame(*spec["at"], spec["z"], spec["turn"])
    r, n, f = spec["size"][0] / 2, 96, 0.016
    disc = [(math.cos(math.tau * i / n), math.sin(math.tau * i / n)) for i in range(n)]
    model.mesh([(r * a, -0.018, r + r * b) for a, b in disc], [tuple(range(n))], "Mirror", Matrix.Identity(4), "mirror")
    ring = [p for a, b in disc for p in (
        (r * a, -0.02, r + r * b), (r * a, -0.028, r + r * b),
        ((r + f) * a, -0.028, r + (r + f) * b), ((r + f) * a, 0, r + (r + f) * b))]
    faces = [(4 * i + k, 4 * ((i + 1) % n) + k, 4 * ((i + 1) % n) + k + 1, 4 * i + k + 1) for i in range(n) for k in range(3)]
    model.mesh(ring, faces, "Mirror frame", Matrix.Identity(4), "brass")


def screen(model, spec):
    w, h = spec["size"]
    model.datum = _frame(*spec["at"], spec["z"], spec["turn"])
    model.box(0, -0.03, 0, w, 0.035, h, "black", 0.004)
    model.box(0, -0.05, 0.008, w - 0.016, 0.004, h - 0.016, "screen", 0)


def finish_surfaces():
    """Glaze the wall tiles, thicken the rugs and put glass before the pictures."""
    from planfilm.materials.blend import blend_finish

    for mat in list(bpy.data.materials):
        kind = mat.name.split(" ")[0]
        if kind not in ("Tiles", "Rug", "Picture") or not mat.node_tree or not mat.users:
            continue
        n = blend_finish.Finish(mat)
        p, colour = n.metres(), n.now("Base Color")
        if kind == "Tiles":
            normal = n.bump(n.noise(p, 14, 2), 0.0035)
            normal = n.bump(n.grey(colour), 0.003, normal)
            n.put("Normal", n.bump(n.noise(p, 120, 2), 0.0002, normal))
            n.put("Roughness", n.remap(n.noise(p, 22, 3), 0.3, 0.7, 0.08, 0.3))
            n.put("Coat Weight", 0.4)
            n.put("Coat Roughness", 0.06)
        elif kind == "Rug":
            normal = n.bump(n.noise(p, 420, 2, 0.7), 0.004, n.now("Normal"))
            n.put("Normal", n.bump(n.noise(p, 28, 3), 0.006, normal))
            n.put("Base Color", n.times(colour, n.remap(n.noise(p, 260, 2, 0.8), 0.3, 0.7, 0.72, 1.2)))
            n.put("Specular IOR Level", 0.05)
            n.put("Sheen Weight", 0.35)
            n.put("Sheen Roughness", 0.5)
        else:
            n.put("Coat Weight", 0.6)
            n.put("Coat Roughness", 0.03)


def dress(model, level):
    """Build a floor's ``dressing``; each part moves with the piece it belongs to."""
    for i, spec in enumerate(level.get("dressing", [])):
        before = set(model.group.objects)
        host = spec.get("host")
        if host is not None:
            model.item_id = host
        elif hasattr(model, "item_id"):
            del model.item_id
        kind = spec["type"]
        if kind == "paint":
            paint(model, level, spec)
        elif kind == "rod":
            model.datum = Matrix.Identity(4)
            x, y = spec["at"]
            model.round(x, -y, spec["z"], 2 * spec["r"], 2 * spec["r"], spec["top"] - spec["z"], "black")
        elif kind == "box":
            model.datum = Matrix.Identity(4)
            x, y, w, d = spec["rect"]
            model.box(x + w / 2, -y - d / 2, spec["z"], w, d, spec["h"], _colour(model, spec["color"]), 0.004)
        else:
            dict(tiles=tiles, art=art, mirror=mirror, screen=screen)[kind](model, spec)
        for obj in set(model.group.objects) - before:
            obj["decor"] = kind
    if hasattr(model, "item_id"):
        del model.item_id
    model.datum = Matrix.Identity(4)
