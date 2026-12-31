"""Local measured material scans for PlanFilm's metre-space Blender meshes.

No download at scene-build time. Images are shared across palette variants,
packed once, and box projected in object space. The original palette remains
on the Principled sockets for export to viewers without Blender shaders.

Asset contract: oak, veneer, stone, linen, plaster, rug subdirectories with
color.jpg, roughness.jpg, height.jpg. OpenGL normal.jpg isn't necessary for
box projection. Optionally include size_m (number) in each meta.json.
Oak grain is horizontal for boards. Veneer grain is vertical for cabinetry.
"""

import json
import os
from pathlib import Path

import bpy

PACKAGE = Path(__file__).resolve().parents[1]


def material_root():
    if os.getenv("PLANFILM_MATERIALS"):
        return Path(os.environ["PLANFILM_MATERIALS"]).expanduser().resolve()
    local = PACKAGE.parent / "local" / "materials"
    return local if local.is_dir() else PACKAGE / "materials"


# Typical dry finish, relief in metres, bump strength, contrast of the scan.
FINISH = {
    "wood": (0.44, 0.00065, 0.26, 0.83),
    "stone": (0.51, 0.0008, 0.23, 0.77),
    "weave": (0.83, 0.0014, 0.42, 0.91),
    "plaster": (0.79, 0.0006, 0.24, 0.115),
}


def load_image(folder, role):
    for extension in ("jpg", "png", "jpeg", "exr", "webp"):
        file = folder / f"{role}.{extension}"
        if not file.is_file():
            continue
        try:
            image = bpy.data.images.load(str(file), check_existing=True)
            if not image.size[0]:
                continue
            if not image.packed_file:
                if role != "color":
                    image.colorspace_settings.name = "Non-Color"
                image.pack()
            return image
        except (RuntimeError, OSError, TypeError) as exc:
            print(f"PlanFilm: {file.name} skipped ({exc})")
    return None


def mean_rgb(image):
    """Measure the scan in linear space, independent of its source exposure."""
    if "planfilm_mean" not in image:
        small = image.copy()
        try:
            small.scale(16, 16)
            values = small.pixels[:]
            # In Blender 4.5, byte-backed sRGB files expose encoded pixel
            # values to Python. The image texture node samples in linear space.
            if not small.is_float and small.colorspace_settings.name == "sRGB":
                values = [
                    x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in values
                ]
            image["planfilm_mean"] = [max(0.01, sum(values[i::4]) / 256) for i in range(3)]
        finally:
            bpy.data.images.remove(small)
    return image["planfilm_mean"]


class Surface:
    def __init__(self, mat):
        self.name = mat.name
        self.tree = mat.node_tree
        self.planar = False
        self.bsdf = self.tree.nodes.get("Principled BSDF").inputs
        self.tint = tuple(mat.diffuse_color)
        self.coord = self.node("TexCoord", -1800, 360).outputs["Object"]
        rand = self.node("ObjectInfo", -1800, 20).outputs["Random"]
        shift = self.vector(rand, "MULTIPLY", (3.19, 5.37, 2.71), -1580, 25)
        self.offset = self.vector(self.coord, "ADD", shift, -1340, 340)

    def grain(self, along):
        # Align the measured veneer (vertical in the source) with the long
        # axis. Unroll across the two short axes in object metres. A single
        # plank never includes joints belonging to adjacent pieces of wood.
        axes = self.node("SeparateXYZ", -1320, 580)
        self.connect(self.offset, axes.inputs[0])
        across, depth = (i for i in range(3) if i != along)
        cross = self.node("Math", -1120, 700)
        cross.operation = "ADD"
        self.connect(axes.outputs[across], cross.inputs[0])
        self.connect(axes.outputs[depth], cross.inputs[1])
        uv = self.node("CombineXYZ", -940, 630)
        self.connect(cross.outputs[0], uv.inputs[0])
        self.connect(axes.outputs[along], uv.inputs[1])
        self.planar = True
        self.offset = uv.outputs[0]

    def node(self, kind, x, y):
        node = self.tree.nodes.new("ShaderNode" + kind)
        node.location = x, y
        return node

    def connect(self, source, socket):
        if isinstance(source, bpy.types.NodeSocket):
            self.tree.links.new(source, socket)
        else:
            socket.default_value = source

    def vector(self, value, operation, other, x, y):
        node = self.node("VectorMath", x, y)
        node.operation = operation
        self.connect(value, node.inputs[0])
        self.connect(other, node.inputs[1])
        return node.outputs[0]

    def texture(self, image, vector, y):
        tex = self.node("TexImage", -890, y)
        tex.image = image
        tex.projection = "FLAT" if self.planar else "BOX"
        tex.projection_blend = 0.16
        tex.extension = "REPEAT"
        self.connect(vector, tex.inputs["Vector"])
        return tex.outputs["Color"]

    def blend(self, a, b, weight, x, y):
        mix = self.node("MixRGB", x, y)
        mix.inputs[0].default_value = weight
        self.connect(a, mix.inputs[1])
        self.connect(b, mix.inputs[2])
        return mix.outputs[0]

    def scanned(self, folder, image, size, contrast):
        uv = self.vector(self.offset, "DIVIDE", size, -1120, 330)
        albedo = self.texture(image, uv, 460)
        gain = tuple(t / avg for t, avg in zip(self.tint, mean_rgb(image)))
        tinted = self.vector(albedo, "MULTIPLY", gain, -535, 460)
        color = self.blend(self.tint, tinted, contrast, -285, 460)
        # Fine yarn structure filters out under perspective. Retain the
        # broader changes in nap at chair and room viewing distances.
        if folder.name in ("rug", "linen"):
            nap = self.node("TexNoise", -870, 905)
            nap.inputs["Scale"].default_value = 56 if folder.name == "rug" else 95
            nap.inputs["Detail"].default_value = 4
            self.connect(self.offset, nap.inputs["Vector"])
            levels = self.node("MapRange", -620, 900)
            strength = {
                "rug": 0.41,
                "linen": 0.15,
                "drapery": 0.22,
                "blanket": 0.31,
                "velvet": 0.15,
            }.get(self.name, 0.11)
            levels.inputs["To Min"].default_value = 1 - strength
            levels.inputs["To Max"].default_value = 1 + strength
            self.connect(nap.outputs["Fac"], levels.inputs[0])
            color = self.vector(color, "MULTIPLY", levels.outputs[0], -280, 780)
        self.connect(color, self.bsdf["Base Color"])
        roughness = load_image(folder, "roughness")
        if roughness:
            rough = self.texture(roughness, uv, 120)
            base = self.bsdf["Roughness"].default_value
            response = self.blend((base, base, base, 1), rough, 0.46, -535, 120)
            self.connect(response, self.bsdf["Roughness"])
        # Tangent-space normal maps have no consistent tangent basis across
        # box projections. Derive the normal from the same projected height.
        height = load_image(folder, "height")
        return self.texture(height, uv, -220) if height else tinted

    def generated(self, pattern):
        scale = {
            "wood": (1.65, 45, 11),
            "weave": (215,) * 3,
            "stone": (3.2,) * 3,
            "plaster": (100,) * 3,
        }[pattern]
        coord = self.vector(self.offset, "MULTIPLY", scale, -1120, 340)
        noise = self.node("TexNoise", -875, 340)
        self.connect(coord, noise.inputs[0])
        noise.inputs["Scale"].default_value = 1
        noise.inputs["Detail"].default_value = 5
        noise.inputs["Distortion"].default_value = 0.42 if pattern == "wood" else 0.22
        ramp = self.node("ValToRGB", -592, 340)
        amount = {"wood": 0.29, "weave": 0.21, "stone": 0.12, "plaster": 0.048}[pattern]
        for stop, sign in zip(ramp.color_ramp.elements, (-1, 1)):
            stop.position = 0.5 + sign * 0.24
            stop.color = tuple(min(1, c * (1 + amount * sign)) for c in self.tint[:3]) + (1,)
        self.connect(noise.outputs[0], ramp.inputs[0])
        self.connect(ramp.outputs[0], self.bsdf["Base Color"])
        return noise.outputs[0]

    def relief(self, height, depth, strength):
        bump = self.node("Bump", -283, -160)
        bump.inputs["Distance"].default_value = depth
        bump.inputs["Strength"].default_value = strength
        self.connect(height, bump.inputs["Height"])
        self.connect(bump.outputs[0], self.bsdf["Normal"])


# Fallback widths in metres when a scan has no accompanying metadata.
SCANS = {
    "wood": ("veneer", "oak"),
    "stone": ("stone",),
    "weave": ("linen",),
    "plaster": ("plaster",),
}
SIZE = {
    "oak": 1.2,
    "veneer": 1.83,
    "stone": 1.5,
    "marble": 2.0,
    "linen": 0.27,
    "plaster": 1.0,
    "rug": 0.27,
}


# Relative yarn size, roughness, bump distance, strength, albedo detail, sheen.
FABRICS = {
    "cotton": (0.54, 0.72, 0.00046, 0.23, 0.50, 0.11),
    "linen": (0.83, 0.81, 0.0011, 0.41, 0.67, 0.16),
    "sofa": (0.83, 0.81, 0.0011, 0.41, 0.67, 0.16),
    "drapery": (0.88, 0.78, 0.0008, 0.34, 0.7, 0.20),
    "rust": (1.02, 0.8, 0.0011, 0.39, 0.8, 0.17),
    "seat": (0.95, 0.83, 0.0012, 0.39, 0.65, 0.16),
    "velvet": (0.86, 0.71, 0.001, 0.38, 0.61, 0.25),
    "blanket": (1.42, 0.84, 0.0023, 0.58, 0.92, 0.22),
    "rug": (1.24, 0.92, 0.004, 0.6, 0.96, 0.13),
    "stripe": (1.24, 0.89, 0.002, 0.45, 0.85, 0.12),
}


def apply(mat, pattern):
    name = mat.name
    if name == "wall":
        pattern = "plaster"
    if name in ("leaf", "leaf2", "leaf3"):
        surface = Surface(mat)
        surface.bsdf["Roughness"].default_value = 0.42
        surface.bsdf["Coat Weight"].default_value = 0.17
        surface.bsdf["Coat Roughness"].default_value = 0.3
        mottling = surface.node("TexNoise", -1060, 450)
        surface.connect(surface.offset, mottling.inputs[0])
        mottling.inputs["Scale"].default_value = 24
        mottling.inputs["Detail"].default_value = 3
        tint = surface.tint
        color = surface.blend(
            tuple(0.48 * x for x in tint[:3]) + (1,),
            tuple(1.52 * x for x in tint[:3]) + (1,),
            0.5,
            -530,
            460,
        )
        surface.connect(mottling.outputs[0], color.node.inputs[0])
        surface.connect(color, surface.bsdf["Base Color"])
        return
    if not pattern:
        return
    surface = Surface(mat)
    roughness, depth, strength, contrast = FINISH[pattern]
    if pattern == "wood":
        surface.bsdf["Coat Weight"].default_value = 0.13
        surface.bsdf["Coat Roughness"].default_value = 0.32
    if name == "marble":
        roughness, depth, strength = 0.26, 0.00025, 0.16
        surface.bsdf["Coat Weight"].default_value = 0.18
        surface.bsdf["Coat Roughness"].default_value = 0.23
    scale = 1.0
    if pattern == "weave":
        scale, roughness, depth, strength, contrast, sheen = FABRICS[name]
        surface.bsdf["Sheen Weight"].default_value = sheen
        surface.bsdf["Sheen Roughness"].default_value = 0.57
    surface.bsdf["Roughness"].default_value = roughness
    keys = SCANS[pattern]
    if pattern == "wood":
        contrast = 0.56 if name.startswith("plank") else 0.59
    elif name == "marble":
        keys = ("marble", "stone")
    elif name in ("rug", "stripe"):
        keys = ("rug", "linen")
    root = material_root()
    for key in keys:
        folder = root / key
        image = load_image(folder, "color")
        if image:
            size = SIZE[key]
            metadata = folder / "meta.json"
            if metadata.is_file():
                try:
                    width = json.loads(metadata.read_text(encoding="utf-8-sig"))["size_m"]
                    if isinstance(width, (int, float)) and 0.01 <= width <= 100:
                        size = width
                except (OSError, ValueError, KeyError, TypeError):
                    pass
            if key == "stone" and name == "marble":
                # The standard Marble 01 scan contains grout. Mirror the
                # continuous central patch for seamless counter slabs.
                half = (size * 0.21,) * 3
                wrap = surface.node("VectorMath", -1570, -260)
                wrap.operation = "WRAP"
                surface.connect(surface.offset, wrap.inputs[0])
                wrap.inputs[1].default_value = half
                wrap.inputs[2].default_value = tuple(-x for x in half)
                mirrored = surface.vector(wrap.outputs[0], "ABSOLUTE", half, -1340, -80)
                surface.offset = surface.vector(
                    mirrored, "ADD", (0.34 * size, 0.03 * size, 0.03 * size), -1135, -80
                )
            if pattern == "wood" and key == "veneer":
                horizontal = name.endswith("_rail") or name.startswith("plank")
                surface.grain(0 if horizontal else 1 if name.endswith("_rail_y") else 2)
            size *= scale
            extent = size * image.size[1] / image.size[0]
            height = surface.scanned(folder, image, (size, extent, extent), contrast)
            break
    else:
        height = surface.generated(pattern)
    surface.relief(height, depth, strength)


def opal(mat):
    """Thin opal globe with a soft luminous centre and a reflective rim."""
    s = Surface(mat)
    facing = s.node("LayerWeight", -740, 180)
    strength = s.node("MapRange", -460, 180)
    strength.inputs["To Min"].default_value = 0.82
    strength.inputs["To Max"].default_value = 0.075
    s.connect(facing.outputs["Facing"], strength.inputs["Value"])
    s.connect(strength.outputs[0], s.bsdf["Emission Strength"])
    s.bsdf["Emission Color"].default_value = (1.0, 0.68, 0.39, 1)
    s.bsdf["Coat Weight"].default_value = 0.32
    s.bsdf["Coat Roughness"].default_value = 0.18


def fixture_glow(disc, globe, on):
    """Give the visible fixtures a warm glow while their area sources light the room.

    ``on`` is true, false or a share between them."""
    for mat in (disc, globe):
        if hasattr(mat, "cycles"):
            mat.cycles.emission_sampling = "NONE"
    disc.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"].default_value = 5 * on
    globe_strength = globe.node_tree.nodes["Principled BSDF"].inputs["Emission Strength"]
    falloff = globe_strength.links[0].from_node
    falloff.inputs["To Min"].default_value = 4.5 * on
    falloff.inputs["To Max"].default_value = 0.5 * on


def glazing(mat):
    """Thin clear window with straight-through daylight and Fresnel reflections.

    The mesh is a closed box. Only shade the entry face so that the exit
    cannot cause total internal reflection on an unrefracted ray.
    """
    tree = mat.node_tree
    surface = tree.nodes.get("Material Output").inputs["Surface"]
    tree.nodes.remove(tree.nodes["Principled BSDF"])

    def node(name, x, y):
        n = tree.nodes.new("ShaderNode" + name)
        n.location = x, y
        return n

    clear = node("BsdfTransparent", -620, 220)
    mirror = node("BsdfAnisotropic", -620, 40)
    mirror.inputs["Roughness"].default_value = 0.024
    fresnel = node("Fresnel", -1060, 450)
    fresnel.inputs["IOR"].default_value = 1.52
    # Approximate the two interfaces of a pane by 2 R / (1 + R).
    twice = node("Math", -860, 570)
    twice.operation = "MULTIPLY"
    twice.inputs[1].default_value = 2
    denom = node("Math", -860, 370)
    denom.operation = "ADD"
    denom.inputs[1].default_value = 1
    reflectance = node("Math", -620, 470)
    reflectance.operation = "DIVIDE"
    link = tree.links.new
    for index, part in enumerate((twice, denom)):
        link(fresnel.outputs[0], part.inputs[0])
        link(part.outputs[0], reflectance.inputs[index])
    mix = node("MixShader", -385, 220)
    link(reflectance.outputs[0], mix.inputs[0])
    link(clear.outputs[0], mix.inputs[1])
    link(mirror.outputs[0], mix.inputs[2])
    outside = node("MixShader", -130, 265)
    link(node("NewGeometry", -390, 660).outputs["Backfacing"], outside.inputs[0])
    link(mix.outputs[0], outside.inputs[1])
    link(clear.outputs[0], outside.inputs[2])
    link(outside.outputs[0], surface)


def transmission(mat, weight):
    """Backlight a thin sheet of cloth or foliage using its actual albedo."""
    tree = mat.node_tree
    opaque = tree.nodes["Principled BSDF"]
    diffuse = tree.nodes.new("ShaderNodeBsdfTranslucent")
    diffuse.location = 210, -340
    albedo = opaque.inputs["Base Color"]
    if albedo.is_linked:
        tree.links.new(albedo.links[0].from_socket, diffuse.inputs["Color"])
    else:
        diffuse.inputs["Color"].default_value = albedo.default_value
    blend = tree.nodes.new("ShaderNodeMixShader")
    blend.location = 550, 140
    blend.inputs[0].default_value = weight
    tree.links.new(opaque.outputs[0], blend.inputs[1])
    tree.links.new(diffuse.outputs[0], blend.inputs[2])
    output = tree.nodes["Material Output"]
    output.location = 800, 140
    tree.links.new(blend.outputs[0], output.inputs["Surface"])
