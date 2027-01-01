"""Reusable deciduous trees, conifers and palms for the villa tour."""

import math
import random

import bpy
from mathutils import Matrix, Vector

from . import blend_crown
from .environments import GARDENS, environment, tones
from .tree_form import Habit

UP = Vector((0, 0, 1))


def _direction(angle, rise=0):
    return Vector((math.cos(angle), math.sin(angle), rise))


def _surface(model, name, low, high, leaves=False, fissures=False):
    mat = bpy.data.materials.new(name)
    model.materials[name] = mat
    mat.use_nodes = True
    mat.diffuse_color = (*high, 1)
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Roughness"].default_value = 0.65 if leaves else 0.94
    shader.inputs["Specular IOR Level"].default_value = 0.23
    ramp = nodes.new("ShaderNodeValToRGB")
    for stop, value, color in zip(ramp.color_ramp.elements, (0.19, 0.82), (low, high)):
        stop.position = value
        stop.color = (*color, 1)
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Detail"].default_value = 2.5
    coords = nodes.new("ShaderNodeTexCoord").outputs["Object"]
    tone = noise.outputs["Fac"]
    if leaves:
        # Keep spring flushes clustered, with smaller differences between individual blades.
        noise.inputs["Scale"].default_value = 0.88
        island = nodes.new("ShaderNodeNewGeometry").outputs["Random Per Island"]
        variation = nodes.new("ShaderNodeMixRGB")
        variation.inputs[0].default_value = 0.31
        links.new(tone, variation.inputs[1])
        links.new(island, variation.inputs[2])
        tone = variation.outputs[0]
        transmitted = nodes.new("ShaderNodeBsdfTranslucent")
        links.new(ramp.outputs[0], transmitted.inputs["Color"])
        mix = nodes.new("ShaderNodeMixShader")
        mix.inputs[0].default_value = 0.27
        links.new(shader.outputs[0], mix.inputs[1])
        links.new(transmitted.outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], nodes.get("Material Output").inputs["Surface"])
    else:
        grain = nodes.new("ShaderNodeVectorMath")
        grain.operation = "MULTIPLY"
        grain.inputs[1].default_value = (23.0, 23.0, 3.2)
        links.new(coords, grain.inputs[0])
        coords = grain.outputs[0]
        noise.inputs["Scale"].default_value = 1.0
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.45
        bump.inputs["Distance"].default_value = 0.024
        if fissures:
            # Long, dark cracks in the grey ridges of the trunk.
            grain.inputs[1].default_value = (38.0, 38.0, 4.5)
            ramp.color_ramp.elements[0].position = 0.39
            ramp.color_ramp.elements[1].position = 0.54
            bump.inputs["Strength"].default_value = 0.75
        links.new(ramp.outputs[0] if fissures else tone, bump.inputs["Height"])
        links.new(bump.outputs[0], shader.inputs["Normal"])
    links.new(coords, noise.inputs["Vector"])
    links.new(tone, ramp.inputs["Fac"])
    links.new(ramp.outputs[0], shader.inputs["Base Color"])


def accent(model, item):
    shape = item["tree"]
    bark, leaf = "garden " + shape + " bark", "garden " + shape + " leaf"
    if bark not in model.materials:
        if shape == "olive":
            _surface(model, bark, *tones("#857e73", 0.24, 1.4), fissures=True)
            mat = blend_crown.leaf_material(leaf, *tones("#758361", 0.62, 1.38),
                                           through=0.19, underside=tones("#b5b9aa", 1, 1)[0])
        else:
            _surface(model, bark, (0.029, 0.02, 0.014), (0.19, 0.149, 0.107))
            color = {"cypress": "#25472e", "spruce": "#355542", "broadleaf": "#658340"}[shape]
            mat = blend_crown.leaf_material(leaf, *needles(color), through=0.12)
        model.materials[leaf] = mat
    return blend_crown.accent(model, shape, item["seed"], item["tall"], model.materials[bark], model.materials[leaf])


def _point(path, t):
    u = t * (len(path) - 1)
    i = min(int(u), len(path) - 2)
    return path[i].lerp(path[i + 1], u - i)


class _Tree:
    def __init__(self, seed):
        self.rand = random.Random(seed).uniform
        self.wood, self.rings = [], []
        self.blades, self.folds = [], []

    def branch(self, path, radii, sides):
        """Connect rings along a bent stem, sharing vertices at each elbow."""
        axis = (path[-1] - path[0]).normalized()
        x = axis.orthogonal().normalized()
        y = axis.cross(x)
        offsets = []
        for j in range(sides):
            a = math.tau * j / sides
            offsets.append(x * math.cos(a) + y * math.sin(a))
        for i, (origin, radius) in enumerate(zip(path, radii)):
            base = len(self.wood)
            self.wood.extend(origin + r * radius for r in offsets)
            if i:
                for j in range(sides):
                    a = base + j
                    b = base + (j + 1) % sides
                    self.rings.append((a - sides, b - sides, b, a))

    def spray(self, tip, angle, size):
        """Each blade has two angled faces meeting on its midrib."""
        rand = self.rand
        tilt = rand(-0.53, 0.48)
        for j in range(22):
            u = (j + rand(0.15, 1.0)) / 22
            base = _point(tip, 0.08 + 0.92 * u)
            yaw = angle + (-1 if j % 2 else 1) * rand(0.5, 1.8)
            length = size * rand(0.61, 1.22) * (1.15 - 0.27 * u)
            axis = _direction(yaw, tilt + rand(-0.65, 0.72)).normalized()
            across = _direction(yaw + math.pi / 2, rand(-0.7, 0.7)).normalized()
            width = across * (length * rand(0.24, 0.36))
            middle = base + (axis * 0.44 + axis.cross(across) * rand(0.06, 0.13)) * length
            i = len(self.blades)
            self.blades.extend((base, middle - width, base + axis * length, middle + width))
            self.folds.extend(((i, i + 1, i + 2), (i, i + 2, i + 3)))

    def shoots(self, branch, heading, size):
        rand = self.rand
        for j in range(9):
            start = _point(branch, (j + rand(1.2, 1.95)) / 10)
            angle = heading + (-1 if j % 2 else 1) * rand(0.31, 1.62)
            length = rand(0.35, 0.83)
            rise = rand(-0.65, 1.15)
            elbow = start + _direction(angle, rise) * (length * 0.52)
            end = elbow + _direction(angle + rand(-0.53, 0.53), rise + 0.34) * (length * 0.48)
            twig = [start, elbow, end]
            self.branch(twig, (0.006, 0.0031, 0.0008), 3)
            self.spray(twig, angle, size)

    def crown(self, fork, width, habit):
        rand = self.rand
        lean = _direction(rand(0, math.tau)) * rand(0.34, 0.94)
        trunk = [Vector((0, 0, 0))]
        radii = [0.34]
        for i in range(1, 17):
            t = i / 16
            trunk.append(UP * (9.1 * t) + lean * t + _direction(i * 1.62) * rand(0.04, 0.14))
            radii.append(0.013 + 0.22 * (1 - t) ** 0.85)
        self.branch(trunk, radii, 10)
        twist = rand(0, math.tau)
        for i in range(21):
            t = (i + rand(0.02, 0.95)) / 21
            angle = twist + i * 2.39996 + rand(-0.36, 0.36)
            start = _point(trunk, fork + (1 - fork) * t)
            reach = width * rand(0.71, 1.15) * (1 - 0.82 * t**2.6)
            lift = (habit + rand(-0.16, 0.2)) * (1 - t) + 0.25
            limb = [start]
            for k in range(4):
                direction = _direction(angle + rand(-0.4, 0.4), lift + rand(-0.38, 0.38))
                limb.append(limb[-1] + direction * (0.25 * reach))
            self.branch(limb, [r * (1 - t * 0.74) for r in (0.11, 0.078, 0.05, 0.029, 0.011)], 6)
            for k in range(8):
                base = _point(limb, 0.22 + (k + rand(0, 0.98)) * 0.097)
                heading = angle + (-1 if k % 2 else 1) * rand(0.59, 1.52)
                length = rand(0.58, 1.34) * (1 - 0.29 * t)
                tilt = rand(-0.27, 0.92)
                side = [base]
                for _ in range(3):
                    direction = _direction(heading + rand(-0.39, 0.39), tilt + rand(-0.31, 0.31))
                    side.append(side[-1] + direction * (length / 3))
                self.branch(side, (0.026, 0.018, 0.011, 0.003), 4)
                self.shoots(side, heading, rand(0.155, 0.219))

    def conifer(self, narrow):
        """Whorled boughs with drooping tips on spruce and upright fans on cypress."""
        trunk = [UP * n for n in range(11)]
        self.branch(trunk, [0.025 + 0.019 * (10 - n) for n in range(11)], 9)
        for tier in range(19):
            t = tier / 19
            root = UP * (1.1 + 8.55 * t)
            radius = 0.91 * (1 - t**4) if narrow else 2.9 * (1 - t) ** 0.86
            for i in range(8):
                angle = i * math.tau / 8 + 1.91 * tier + self.rand(-0.19, 0.19)
                out = _direction(angle)
                reach = radius * self.rand(0.76, 1.04)
                tip = root + out * reach + UP * (reach * (0.82 if narrow else -0.15))
                elbow = root.lerp(tip, 0.58) - UP * (0.12 * reach)
                limb = [root, elbow, tip]
                self.branch(limb, (0.036, 0.017, 0.002), 4)
                for j in range(8):
                    base = _point(limb, 0.12 + 0.11 * j)
                    yaw = angle + (-1 if j % 2 else 1) * self.rand(0.55, 1.28)
                    size = min(0.72, reach * 0.55) * (1 - 0.06 * j)
                    end = base + _direction(yaw, 1.6 if narrow else -0.35) * size
                    twig = [base, base.lerp(end, 0.5), end]
                    self.branch(twig, (0.006, 0.003, 0.001), 3)
                    self.spray(twig, yaw, 0.22 if narrow else 0.29)

    def palm(self):
        """A leaning trunk, arching fronds and individually folded, tapered leaflets."""
        lean = _direction(self.rand(0, math.tau)) * 0.43
        trunk = [UP * (7.1 * t / 32) + lean * math.sin(t * 0.076) for t in range(33)]
        self.branch(trunk, [0.19 + 0.035 * (i % 2) + 0.06 * (i / 32) ** 5 for i in range(33)], 9)
        for i in range(27):
            t = i / 27
            angle = i * 2.39996
            out, side = _direction(angle), _direction(angle + math.pi / 2)
            length = (2.95 - 1.6 * t**3) * self.rand(0.85, 1.06)
            frond = []
            for k in range(13):
                u = k / 12
                z = (1.1 + 2.9 * t) * u - (2.8 - 1.5 * t) * u * u
                frond.append(trunk[-1] + out * (length * u) + UP * z)
            self.branch(frond, [0.044 - k * 0.0034 for k in range(13)], 5)
            for k in range(31):
                u = 0.105 + k * 0.029
                root = _point(frond, u)
                reach = (0.17 + 0.53 * math.sin(u * math.pi)) * self.rand(0.86, 1.04)
                for sign in (-1, 1):
                    offset = (side * sign + out * 0.55) * reach
                    mid = root + offset * 0.46 - UP * (0.15 * reach)
                    tip = root + offset - UP * (0.76 * reach)
                    a = len(self.blades)
                    self.blades.extend((root, mid - out * 0.045, tip, mid + out * 0.045))
                    self.folds.extend(((a, a + 1, a + 2), (a, a + 2, a + 3)))

    def objects(self, model, name, height=10.0, bark="Bark"):
        scale = height / max(p.z for p in self.blades)
        for points in (self.wood, self.blades):
            for v in points:
                v *= scale
        return [
            model.mesh(
                self.wood, self.rings, name + " | Bark", Matrix.Identity(4), bark, smooth=True
            ),
            model.mesh(self.blades, self.folds, name + " | Crown", Matrix.Identity(4), name),
        ]


def specimen(model, name, seed, shape, height=10, bark="Bark"):
    tree = _Tree(seed)
    if shape == "palm":
        tree.palm()
    else:
        tree.conifer(narrow=shape == "cypress")
    return tree.objects(model, name, height, bark)


# The finished film's trees: per species the courtyard's leaf colours and two grown forms,
# then one low bush with several stems for the edge of the wood.
_FILM = (
    ("#3d5226", "#7d9246", ((82, Habit()), (511, Habit(fork=2.2, radius=3.6)))),
    ("#375027", "#6b8a43", ((317, Habit(fork=3.0, radius=4.1)), (640, Habit(fork=2.5, radius=3.8, lobes=24)))),
    ("#465829", "#8b9c51", ((204, Habit(fork=2.0, radius=3.4)), (733, Habit(fork=2.8, radius=3.9, lobes=18)))),
)
_BUSH = Habit(fork=0.7, radius=4.3, lobes=17, lobe=1.7, leaf=0.17, droop=0.5)
BUSH_HEIGHT = 5.2


def _grown(model, name, index, garden, key):
    """Variants of one broadleaved species, the bush last."""
    dark, light, forms = _FILM[index]
    if key == "avlu":
        dark, light = tones(dark, 1, 1)[0], tones(light, 1, 1)[0]
    else:
        dark, light = tones(garden.foliage[index], 0.4, 1.2)
    leaf = blend_crown.leaf_material(name, dark, light)
    model.materials[name] = leaf
    bark = model.materials["Bark"]
    made = [
        blend_crown.broadleaf(model, f"{name} {'ab'[i]}", seed, habit, bark, leaf)
        for i, (seed, habit) in enumerate(forms)
    ]
    return [*made, blend_crown.broadleaf(model, f"{name} bush", 900 + index, _BUSH, bark, leaf)]


def needles(color):
    """Dark and light end of a conifer's green."""
    return tones(color, 0.45, 1.5)


def choose(variants, number, height):
    """The variant a planted tree shows: bushes low down, the grown forms in turn above."""
    if len(variants) < 3:
        return variants[number % len(variants)]
    return variants[-1] if height < BUSH_HEIGHT else variants[number % (len(variants) - 1)]


def prototypes(model):
    """Per species its variants: linked wood/foliage pairs with origins at the root flare."""
    _surface(model, "Bark", (0.029, 0.02, 0.014), (0.19, 0.149, 0.107))
    variants = (
        ("Hornbeam", 82, 0.23, 2.53, 0.51, (0.022, 0.057, 0.011), (0.23, 0.36, 0.049)),
        ("Beech", 317, 0.29, 2.87, 0.24, (0.014, 0.04, 0.011), (0.13, 0.249, 0.041)),
        ("Linden", 204, 0.35, 2.36, 0.69, (0.032, 0.066, 0.018), (0.274, 0.392, 0.086)),
    )
    pairs = []
    old_datum = model.datum
    try:
        model.datum = Matrix.Identity(4)
        key = environment(model)
        garden = GARDENS[key]
        for index, (name, seed, fork, width, habit, dark, light) in enumerate(variants):
            shape = garden.trees[index]
            if key != "avlu":
                dark, light = tones(garden.foliage[index], 0.3, 1.55)
            if shape != "broadleaf":
                name = f"{shape.title()} {index + 1}"
            if shape == "broadleaf" and model.film:
                pairs.append(_grown(model, name, index, garden, key))
                continue
            if shape in blend_crown.CONIFERS and model.film:
                leaf = blend_crown.leaf_material(name, *needles(garden.foliage[index]), through=0.12)
                bark = model.materials["Bark"]
                pairs.append([blend_crown.conifer(model, f"{name} {s}", seed + s, shape, bark, leaf) for s in (0, 1)])
                continue
            _surface(model, name, dark, light, leaves=True)
            if shape != "broadleaf":
                pairs.append([specimen(model, name, seed, shape)])
                continue
            tree = _Tree(seed)
            tree.crown(fork, width, habit)
            pairs.append([tree.objects(model, name)])
    finally:
        model.datum = old_datum
    return pairs
