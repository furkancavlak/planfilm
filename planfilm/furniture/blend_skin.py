"""Give a furniture model the materials its record names (see ``skin.py``). Runs in Blender.

Works on the shared mesh of a pack's model, after the optional GLB export. The model's own
picture stays; the masks found in it are packed three to an image. A part whose scan is not
on this computer keeps the picture alone.
"""

import bpy
import numpy as np

from planfilm.materials.blend import blend_finish

from . import packs, skin

DONE = "planfilm_skin"
EVEN = "planfilm_even"
_SCANS = {}  # path of a scan -> a sample of its pixels


def _pixels(image):
    values = np.empty(image.size[0] * image.size[1] * 4, np.float32)
    image.pixels.foreach_get(values)
    return values.reshape(image.size[1], image.size[0], 4)[..., :3]


def _source(socket, seen=None):
    """The first picture node upstream of a shader input."""
    seen = set() if seen is None else seen
    for link in socket.links:
        node = link.from_node
        if node in seen:
            continue
        seen.add(node)
        if node.type == "TEX_IMAGE":
            if node.image and node.image.size[0]:
                return node, link.from_socket
            continue
        for back in node.inputs:
            found = _source(back, seen)
            if found:
                return found
    return None


class _Skin(blend_finish.Finish):
    def __init__(self, mat, name, picture, pack):
        super().__init__(mat)
        self.name, self.pack = name, pack
        links = picture.inputs["Vector"].links
        self.uv = links[0].from_socket if links else None

    def masks(self, *values):
        """Up to three masks in one picture; a socket for each."""
        flat = np.ones((*values[0].shape, 4), np.float32)
        flat[..., :3] = 0
        for i, value in enumerate(values):
            flat[..., i] = np.clip(value, 0, 1)
        height, width = flat.shape[:2]
        image = bpy.data.images.new(self.name + " skin", width, height, alpha=False)
        image.colorspace_settings.name = "Non-Color"
        image.pixels.foreach_set(flat.ravel())
        image.pack()
        node = self.new("TexImage")
        node.image = image
        if self.uv:
            self.set(node.inputs["Vector"], self.uv)
        split = self.new("SeparateColor")
        self.set(split.inputs[0], node.outputs["Color"])
        return [split.outputs[i] for i in range(len(values))]

    def scan(self, name, role, tile, vector=None):
        """(socket, pixels) of a scan of the pack laid on the piece in metres, or None."""
        file = self.pack.get("scans", {}).get(name, {}).get(role)
        path = packs.asset_path(file) if file else None
        if not path or not path.is_file():
            return None
        image = bpy.data.images.load(str(path), check_existing=True)
        if role != "color":
            image.colorspace_settings.name = "Non-Color"
        node = self.new("TexImage")
        node.image = image
        if vector is None:
            node.projection, node.projection_blend = "BOX", 0.2
        place = self.vec("DIVIDE", self.metres() if vector is None else vector, (tile, tile, tile))
        self.set(node.inputs["Vector"], place)
        if str(path) not in _SCANS:
            _SCANS[str(path)] = _pixels(image)[::7, ::7].copy()
        return node.outputs["Color"], _SCANS[str(path)]

    def threads(self, found, power):
        """A scan's light and dark round 1, so it can weave a colour without changing it."""
        colour, pixels = found
        mean = float((skin.linear(pixels) @ (0.2126, 0.7152, 0.0722)).mean())
        return self.math("POWER", self.math("DIVIDE", self.grey(colour), max(mean, 1e-4)), power)

    def only(self, mask, colour, factor):
        return self.mix(mask, colour, factor, "MULTIPLY")

    def lerp(self, mask, a, b):
        """``a`` where the mask is 0 and ``b`` where it is 1."""
        node = self.new("MapRange")
        for key, value in (("Value", mask), ("To Min", a), ("To Max", b)):
            self.set(node.inputs[key], value)
        return node.outputs[0]


def _made_of(n, colour, rgb, metal, rows):
    """Shine, relief, glaze and light for every part of the piece."""
    made, wiped = skin.maps(rgb, metal, rows), skin.clean(rows)
    p = n.metres()
    rough, height, coat = n.masks(made["roughness"], made["height"], made["coat"])
    uneven = (-0.01, 0.01) if wiped else (-0.07, 0.08)
    n.put("Roughness", n.math("ADD", rough, n.remap(n.noise(p, 14, 4, 0.65), 0.3, 0.7, *uneven)))
    normal = n.bump(height, 0.0032, n.now("Normal"))
    used = [(row, here) for row, here in zip(rows, made["parts"]) if here.mean() > 0.004]
    where = [m for i in range(0, len(used), 3) for m in n.masks(*[here for _, here in used[i : i + 3]])]
    leaf = None
    for (row, _), mask in zip(used, where):
        if row["kind"] == "leaf":
            leaf = mask
        if "scan" in row:
            found = n.scan(row["scan"], "height", row["tile_m"])
            if found:
                normal = n.bump(n.math("MULTIPLY", found[0], mask), row["depth"] * 1.6, normal)
                threads = n.remap(found[0], *skin.centred(found[1][..., 0]), *row["tones"])
                colour = n.only(mask, colour, threads)
        elif "grain" in row:
            waves, depth = row["grain"]
            # A brush leaves its marks along the board, so painted wood is not grainy but streaked.
            at = n.stretched(p, 0.08, 1, 1) if row["kind"] == "paint" else p
            normal = n.bump(n.math("MULTIPLY", n.noise(at, waves, 2, 0.6), mask), depth * 1.6, normal)
    n.put("Normal", normal)
    if made["coat"].max() > 0:
        n.put("Coat Weight", coat)
        n.put("Coat Roughness", 0.12)
        n.put("Coat Normal", normal)
    light = [made[k] for k in ("through", "inside", "sheen")]
    through = None
    if max(m.max() for m in light) > 0:
        through, inside, sheen = n.masks(*light)
        if light[1].max() > 0:
            n.put("Subsurface Weight", inside)
            n.put("Subsurface Radius", (1, 0.5, 0.2))
            n.put("Subsurface Scale", 0.012)
        if light[2].max() > 0:
            n.put("Sheen Weight", sheen)
            n.put("Sheen Tint", colour)
            n.put("Sheen Roughness", 0.5)
            n.put("Specular IOR Level", n.remap(sheen, 0, 0.12, 0.5, 0.15))
    if not wiped:
        colour = n.times(colour, n.remap(n.noise(p, 5, 4, 0.6), 0.3, 0.7, 0.9, 1.07))
    if leaf is not None:
        # From nylon green to a living one, and no two leaves alike.
        alive = n.new("HueSaturation", Saturation=0.8)
        n.set(alive.inputs["Color"], colour)
        n.set(alive.inputs["Hue"], n.remap(n.noise(p, 9, 1), 0.3, 0.7, 0.468, 0.5))
        n.set(alive.inputs["Value"], n.remap(n.noise(p, 6, 2), 0.3, 0.7, 0.95, 1.4))
        n.set(alive.inputs["Fac"], leaf)
        colour = alive.outputs[0]
    n.put("Base Color", colour)
    if through is not None and light[0].max() > 0:
        out = n.tree.get_output_node("CYCLES")
        back = n.new("BsdfTranslucent")
        n.set(back.inputs["Color"], colour)
        n.set(back.inputs["Normal"], normal)
        both = n.new("MixShader")
        n.set(both.inputs[0], through)
        n.set(both.inputs[1], n.bsdf.outputs[0])
        n.set(both.inputs[2], back.outputs[0])
        n.set(out.inputs["Surface"], both.outputs[0])


def _even(mesh, rgb, cloth):
    """Write the factor that takes the painted-in light out of a model's cloth."""
    height, width = cloth.shape
    points, uv = np.empty(len(mesh.vertices) * 3, np.float32), np.empty(len(mesh.loops) * 2, np.float32)
    loops, edges = np.empty(len(mesh.loops), np.int32), np.empty(len(mesh.edges) * 2, np.int32)
    mesh.vertices.foreach_get("co", points)
    mesh.uv_layers.active.data.foreach_get("uv", uv)
    mesh.loops.foreach_get("vertex_index", loops)
    mesh.edges.foreach_get("vertices", edges)
    u, v = (uv.reshape(-1, 2) % 1).T
    at = np.minimum((v * height).astype(int), height - 1), np.minimum((u * width).astype(int), width - 1)
    factor = skin.even(
        points.reshape(-1, 3), loops, edges.reshape(-1, 2), skin.linear(rgb[at]), (cloth[at] > 0.9).astype(float)
    )
    layer = mesh.attributes.get(EVEN) or mesh.attributes.new(EVEN, "FLOAT_COLOR", "POINT")
    layer.data.foreach_set("color", np.hstack([factor, np.ones((len(factor), 1), np.float32)]).ravel())


def _upholstered(n, colour, rgb, metal, rows, mesh, size):
    """A piece whose cloth and wood are both taken from scans."""
    cloth = next((r for r in rows if r["kind"] == "cloth"), None)
    timber = next((r for r in rows if r["kind"] == "timber"), None)
    p = n.metres()
    mask, bare, nothing = 0.0, 1.0, (0, 0, 0)
    if cloth:
        found = skin.solid(skin.masks(rgb, metal, [cloth])[0])
        if mesh.uv_layers.active:
            _even(mesh, rgb, found)
        (mask,) = n.masks(found)
        bare = n.math("SUBTRACT", 1.0, mask)
        node = n.new("Attribute")
        node.attribute_name = EVEN
        colour = n.only(mask, colour, node.outputs["Color"])
        if cloth["nap"]:
            # Velvet lies one way here and another there, about a hand wide.
            lying = n.remap(n.noise(p, 7, 3), 0.3, 0.7, 1 - cloth["nap"], 1 + 0.75 * cloth["nap"])
            colour = n.only(mask, colour, lying)
    rough, normal = 0.55, None
    grain = None
    if timber:
        longest = max((0, 1), key=lambda i: size[i])
        along = {"x": 0, "y": 1, "z": 2}.get(timber["along"], longest)
        across = [i for i in range(3) if i != along]
        axes = n.sep(p)
        side, length = n.math("ADD", axes[across[0]], axes[across[1]]), axes[along]
        if timber["legs"]:
            # A board lies, a leg stands: below this height the grain runs upwards. A face at
            # the end of the piece has no length to run along, so it does there too.
            foot = min((v.co.z for v in mesh.vertices), default=0)
            low = n.math("LESS_THAN", axes[2], foot + timber["legs"])
            facing = n.math("ABSOLUTE", n.sep(n.new("TexCoord").outputs["Normal"])[along])
            leg = n.math("MAXIMUM", low, n.math("GREATER_THAN", facing, 0.7))
            side = n.lerp(leg, side, n.math("ADD", axes[0], axes[1]))
            length = n.lerp(leg, length, axes[2])
        flat = n.comb(side, length)
        grain = {r: n.scan(timber["scan"], r, timber["tile_m"], flat) for r in ("color", "roughness", "height")}
        if grain["color"]:
            colour = n.only(bare, colour, n.threads(grain["color"], timber["contrast"]))
        if grain["roughness"]:
            rough = n.remap(grain["roughness"][0], 0, 1, *timber["roughness"])
        if grain["height"]:
            normal = n.bump(grain["height"][0], timber["depth"], strength=0.8)
    if not cloth:
        n.put("Base Color", colour)
        n.put("Roughness", rough)
        n.put("Specular IOR Level", 0.4)
        if normal is not None:
            n.put("Normal", normal)
        return
    tone = n.new("HueSaturation", Saturation=cloth["colourful"])
    n.set(tone.inputs["Color"], colour)
    colour = n.mix(mask, colour, tone.outputs[0])
    woven = {r: n.scan(cloth["scan"], r, cloth["tile_m"]) for r in ("color", "roughness", "height")}
    if woven["color"]:
        colour = n.only(mask, colour, n.threads(woven["color"], cloth["contrast"]))
    dull = sum(cloth["roughness"]) / 2
    if woven["roughness"]:
        socket, values = woven["roughness"]
        dull = n.remap(socket, *skin.spread(values[..., 0]), *cloth["roughness"])
    n.put("Base Color", colour)
    n.put("Roughness", n.lerp(mask, rough, dull))
    n.put("Specular IOR Level", n.lerp(mask, 0.4, cloth["specular"]))
    n.put("Diffuse Roughness", mask)
    n.put("Metallic", 0.0)
    for link in list(n.bsdf.inputs["Metallic"].links):
        n.tree.links.remove(link)
    # Someone has sat here: broad, shallow creases under the weave.
    sat = n.math("MULTIPLY", n.noise(p, 6, 2, 0.5, 1.2), mask)
    normal = n.bump(sat, cloth["crease"] * 3, normal, 0.7)
    if woven["height"]:
        normal = n.bump(n.math("MULTIPLY", woven["height"][0], mask), cloth["depth"], normal)
    n.put("Normal", normal)
    if cloth["sheen"]:
        n.put("Sheen Weight", n.math("MULTIPLY", mask, cloth["sheen"]))
        n.put("Sheen Roughness", 0.4)
        n.put("Sheen Tint", colour)


def _metal(n, shape):
    """The model's own metal map (blue in a glTF picture), or none."""
    found = _source(n.bsdf.inputs["Metallic"])
    if not found:
        return np.full(shape, n.bsdf.inputs["Metallic"].default_value, np.float32)
    values = skin.shrink(_pixels(found[0].image))[..., 2]
    return values if values.shape == shape else np.zeros(shape, np.float32)


def dress(mesh, surface, pack, name, size):
    """Rebuild every material of a model from the parts its record names."""
    rows = skin.parts(surface)
    for mat in mesh.materials:
        if not mat or not mat.node_tree or mat.get(DONE):
            continue
        bsdf = mat.node_tree.nodes.get("Principled BSDF")
        found = _source(bsdf.inputs["Base Color"]) if bsdf else None
        if not found:
            continue
        mat[DONE] = True
        n = _Skin(mat, name, found[0], pack)
        rgb = skin.shrink(_pixels(found[0].image))
        metal, colour = _metal(n, rgb.shape[:2]), n.now("Base Color")
        if any(row["kind"] in ("cloth", "timber") for row in rows):
            _upholstered(n, colour, rgb, metal, rows, mesh, size)
        else:
            _made_of(n, colour, rgb, metal, rows)
