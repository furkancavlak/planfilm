"""Three individually animatable, lightweight specimen trees for PlanFilm."""

import math
import random

import bpy
from mathutils import Matrix, Vector

from . import blend_crown, plot
from .blend_woodland import needles, specimen
from .environments import CROWNS, GARDENS, environment, outside, tones
from .tree_form import Habit

GROUND = -0.43


def _material(model, name, dark, light, cell, roughness, foliage=False):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*light, 1)
    material.use_nodes = True
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Roughness"].default_value = roughness
    coordinates = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = cell
    noise.inputs["Detail"].default_value = 2
    tones = nodes.new("ShaderNodeValToRGB")
    tones.color_ramp.elements[0].position = 0.22
    tones.color_ramp.elements[0].color = (*dark, 1)
    tones.color_ramp.elements[1].position = 0.77
    tones.color_ramp.elements[1].color = (*light, 1)
    links.new(coordinates.outputs["Object"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], tones.inputs["Fac"])
    links.new(tones.outputs["Color"], shader.inputs["Base Color"])
    if foliage:
        # A little transmitted light gives backlit leaves recognizable color.
        translucency = nodes.new("ShaderNodeBsdfTranslucent")
        mix = nodes.new("ShaderNodeMixShader")
        mix.inputs[0].default_value = 0.17
        links.new(tones.outputs["Color"], translucency.inputs["Color"])
        links.new(shader.outputs[0], mix.inputs[1])
        links.new(translucency.outputs[0], mix.inputs[2])
        links.new(mix.outputs[0], nodes.get("Material Output").inputs["Surface"])
    model.materials[name] = material


def _radial(angle, rise=0):
    return Vector((math.cos(angle), math.sin(angle), rise))


class Specimen:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.wood, self.wood_faces = [], []
        self.leaf, self.leaf_faces = [], []

    def branch(self, start, end, base, tip):
        axis = (end - start).normalized()
        side = axis.cross(Vector((0, 1, 0))).normalized()
        out = axis.cross(side)
        first = len(self.wood)
        segments = 5
        for center, radius in ((start, base), (end, tip)):
            for index in range(segments):
                angle = math.tau * index / segments
                self.wood.append(center + radius * (math.cos(angle) * side + math.sin(angle) * out))
        for index in range(segments):
            next_index = (index + 1) % segments
            self.wood_faces.append(
                (
                    first + index,
                    first + next_index,
                    first + segments + next_index,
                    first + segments + index,
                )
            )

    def foliage(self, start, end, span, angle):
        for index in range(21):
            t = (index + self.rng.uniform(0.12, 0.99)) / 21
            bearing = angle + (index % 2 * 2 - 1) * self.rng.uniform(0.68, 1.57)
            axis = _radial(bearing, self.rng.uniform(-0.81, 0.67)).normalized()
            side = _radial(bearing + math.pi / 2, self.rng.uniform(-0.38, 0.38)).normalized()
            bend = axis.cross(side)
            size = span * self.rng.uniform(0.59, 1.26) * (1 - 0.22 * t)
            width = size * self.rng.uniform(0.22, 0.34)
            base = start.lerp(end, t)
            mid = base + axis * (0.49 * size)
            first = len(self.leaf)
            self.leaf.extend(
                (
                    base,
                    mid + side * width,
                    base + axis * size,
                    mid - side * width,
                    mid + bend * (size * 0.10),
                )
            )
            self.leaf_faces.extend(
                (
                    (first, first + 4, first + 1),
                    (first + 1, first + 4, first + 2),
                    (first + 2, first + 4, first + 3),
                    (first + 3, first + 4, first),
                )
            )

    def crown(self, height, spread, leaf_size):
        twist = self.rng.uniform(0, math.tau)
        for stem, fraction in enumerate((0.98, 0.82, 0.72)):
            angle = twist + (0, 2.04, 4.38)[stem]
            direction = _radial(angle)
            stalk = height * fraction
            foot = direction * (height * (0.016 + 0.009 * stem))
            foot.z = -0.035
            knee = foot + direction * (stalk * 0.068) + Vector((0, 0, stalk * 0.28))
            fork = knee + direction * (stalk * 0.13) + Vector((0, 0, stalk * 0.29))
            tip = fork + direction * (stalk * 0.045) + Vector((0, 0, stalk * 0.36))
            base = height * (0.021 - stem * 0.003)
            self.branch(foot, knee, base, base * 0.69)
            self.branch(knee, fork, base * 0.69, base * 0.44)
            self.branch(fork, tip, base * 0.44, 0.004)
            for index in range(7):
                position = 0.46 + 0.082 * index
                node = (
                    knee.lerp(fork, (position - 0.28) / 0.29)
                    if position < 0.57
                    else fork.lerp(tip, (position - 0.57) / 0.36)
                )
                heading = (
                    angle
                    + (index % 2 * 2 - 1) * (0.48 + 0.15 * index)
                    + self.rng.uniform(-0.22, 0.22)
                )
                reach = stalk * spread * self.rng.uniform(0.73, 1.15) * (1 - 0.07 * index)
                elbow = node + _radial(heading, 0.25) * (reach * 0.56)
                end = elbow + _radial(heading + 0.25, 0.66) * (reach * 0.44)
                self.branch(node, elbow, base * (0.38 - index * 0.036), 0.008)
                self.branch(elbow, end, 0.008, 0.003)
                for spray in range(12):
                    t = 0.17 + spray * 0.072
                    start = (
                        node.lerp(elbow, t / 0.56)
                        if t < 0.56
                        else elbow.lerp(end, (t - 0.56) / 0.44)
                    )
                    spray_angle = heading + (spray % 2 * 2 - 1) * self.rng.uniform(0.55, 1.45)
                    distance = reach * self.rng.uniform(0.31, 0.65)
                    curve = start + _radial(spray_angle, 0.19) * (distance * 0.53)
                    spray_end = curve + _radial(spray_angle + 0.48, 0.36) * (distance * 0.47)
                    self.branch(start, curve, 0.0031, 0.0017)
                    self.branch(curve, spray_end, 0.0017, 0.0007)
                    self.foliage(start, spray_end, leaf_size, spray_angle)


def grove(model, site):
    """Build three collections, each with a boundary-level animation pivot."""
    min_x, min_y, max_x, front = site.bounds
    path_x = site.path_x
    model.datum = Matrix.Identity(4)
    _material(model, "grove bark", (0.053, 0.035, 0.021), (0.169, 0.113, 0.069), 14, 0.94)
    trees = (
        (
            "June serviceberry",
            max(max_x - 2.28, path_x + 3.0),
            front + 2.3,
            4.6,
            0.23,
            0.196,
            92,
            (0.045, 0.126, 0.017),
            (0.252, 0.364, 0.067),
        ),
        (
            "Olive specimen",
            min(min_x + 1.08, path_x - 3.0),
            front + 2.7,
            3.3,
            0.28,
            0.151,
            162,
            (0.048, 0.098, 0.042),
            (0.201, 0.292, 0.156),
        ),
        (
            "Rear garden tree",
            max_x + 1.5,
            min_y - 1.0,
            6.0,
            0.23,
            0.195,
            94,
            (0.042, 0.08, 0.028),
            (0.195, 0.276, 0.082),
        ),
    )
    if getattr(model, "film", False):
        # The film shows the whole front and its sunny left corner: one tree stands to
        # the right of the house, the other behind it on the left.
        # ``front_tree`` is the place the film's cameras leave free for the first.
        spots = {0: model.front_tree or (max_x + 1.9, front + 2.3), 1: (min_x - 2.6, min_y - 0.6)}
        trees = tuple((t[0], *spots.get(i, t[1:3]), *t[3:]) for i, t in enumerate(trees))
    key = environment(model)
    garden = GARDENS[key]
    for index, (name, x, y, height, spread, size, seed, dark, light) in enumerate(trees, 1):
        shape = garden.trees[index - 1]
        if key != "avlu":
            name = f"{garden.name} | {shape} {index}"
            dark, light = tones(garden.foliage[index - 1], 0.42, 1.65)
            clearance = site.path_width / 2 + 2.4
            if index == 1 and not getattr(model, "front_tree", None):
                x = max(x, path_x + clearance)
            if index == 2:
                x = min(x, path_x - clearance)
                if site.pool:
                    x = min(x, site.pool.right - site.pool.width - 0.72)
            height *= 1.12 if shape != "broadleaf" else min(1, garden.height)
            spread *= garden.spread
        if getattr(model, "film", False):
            x, y = outside((x, y), site.bounds, CROWNS[shape][0] * height)
        ring = plot.corners(model.plan)
        if ring and plot.room(ring, x, y) < plot.THICK + 0.3:
            continue  # no room for this tree between the house and the wall of the plot
        model.collection(f"Grove {index:02d} | {name}")
        root = bpy.data.objects.new(name, None)
        model.group.objects.link(root)
        root.location = (x, -y, GROUND)
        if getattr(model, "film", False) and shape == "broadleaf":
            dark, light = tones(garden.foliage[index - 1], 0.33, 1.12)
            leaf = blend_crown.leaf_material(name, dark, light)
            habit = Habit(fork=1.9, radius=3.9, leaf=min(0.24, 0.072 * 10 / height), lobes=20)
            for part in blend_crown.broadleaf(
                model, name, seed, habit, model.materials["grove bark"], leaf, height, True, ("structure", "foliage")
            ):
                part.parent = root
            continue
        if getattr(model, "film", False) and shape in blend_crown.CONIFERS:
            leaf = blend_crown.leaf_material(name, *needles(garden.foliage[index - 1]), through=0.12)
            for part in blend_crown.conifer(model, name, seed, shape, model.materials["grove bark"], leaf, height):
                part.parent = root
            continue
        _material(model, name, dark, light, 9.5, 0.81, foliage=True)
        if shape != "broadleaf":
            for part in specimen(model, name, seed, shape, height, "grove bark"):
                part.parent = root
            continue
        tree = Specimen(seed)
        tree.crown(height, spread, size)
        for part, vertices, faces, material in (
            ("structure", tree.wood, tree.wood_faces, "grove bark"),
            ("foliage", tree.leaf, tree.leaf_faces, name),
        ):
            obj = model.mesh(vertices, faces, f"{name} | {part}", Matrix.Identity(4), material)
            obj.parent = root
