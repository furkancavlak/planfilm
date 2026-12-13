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

PACKAGE = Path(__file__).resolve().parent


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
        self.tree = mat.node_tree
        self.bsdf = self.tree.nodes.get("Principled BSDF").inputs
        self.tint = tuple(mat.diffuse_color)
        self.coord = self.node("TexCoord", -1800, 360).outputs["Object"]
        rand = self.node("ObjectInfo", -1800, 20).outputs["Random"]
        shift = self.vector(rand, "MULTIPLY", (3.19, 5.37, 2.71), -1580, 25)
        self.offset = self.vector(self.coord, "ADD", shift, -1340, 340)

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
        tex.projection = "BOX"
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
            nap.inputs["Scale"].default_value = 62 if folder.name == "rug" else 110
            nap.inputs["Detail"].default_value = 4
            self.connect(self.offset, nap.inputs["Vector"])
            levels = self.node("MapRange", -620, 900)
            levels.inputs["To Min"].default_value = 0.53
            levels.inputs["To Max"].default_value = 1.42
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


def apply(mat, pattern):
    name = mat.name
    if name == "wall":
        pattern = "plaster"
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
    if name == "rug":
        depth, strength = 0.003, 0.45
    if pattern == "weave":
        surface.bsdf["Sheen Weight"].default_value = 0.26 if name == "velvet" else 0.14
    surface.bsdf["Roughness"].default_value = roughness
    keys = SCANS[pattern]
    if name.startswith("plank") or name == "oak":
        keys = ("oak", "veneer")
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
            extent = size * image.size[1] / image.size[0]
            height = surface.scanned(folder, image, (size, extent, extent), contrast)
            break
    else:
        height = surface.generated(pattern)
    surface.relief(height, depth, strength)
