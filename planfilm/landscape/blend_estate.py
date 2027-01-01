"""Native Blender site dressing for PlanFilm exterior previews."""

import math
import random

import bpy
from mathutils import Matrix, Vector

from planfilm.materials.blend import transmission

from . import blend_crown, blend_meadow, blend_plot, explore_site, plot
from .environments import GARDENS, borders, environment, outside, paving, tones

LAWN_Z = -0.43


def _material(model, key, low, high=None, frequency=1.0, roughness=0.82, emission=0):
    preset = environment(model)
    if preset != "avlu":
        garden = GARDENS[preset]
        color = {
            "estate_lawn": garden.ground,
            "estate_sward": garden.ground,
            "estate_floret": garden.flowers,
            "estate_stone": garden.stone,
            "estate_paver": garden.stone,
            "estate_grass": garden.foliage[1] if preset == "vaha" else garden.ground,
        }.get(key)
        if color:
            low, high = tones(color, 0.62, 1.32)
        if key == "pond":
            low = tones(garden.water, 1)[0]
        if key == "estate_mulch" and not garden.grass:
            low, high = tones(garden.ground, 0.58, 0.95)
        if key == "estate_shrub" and preset in {"ege", "lavanta", "sonbahar", "modern", "koru"}:
            low, high = tones(garden.foliage[1], 0.27, 0.9)
    material = bpy.data.materials.new(key)
    material.diffuse_color = (*low, 1)
    material.use_nodes = True
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*low, 1)
    shader.inputs["Roughness"].default_value = roughness
    if emission:
        shader.inputs["Emission Color"].default_value = (*low, 1)
        shader.inputs["Emission Strength"].default_value = emission
    if high is not None:
        coordinates = nodes.new("ShaderNodeTexCoord")
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = frequency
        noise.inputs["Detail"].default_value = 3
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].position = 0.24
        ramp.color_ramp.elements[0].color = (*low, 1)
        ramp.color_ramp.elements[1].position = 0.78
        ramp.color_ramp.elements[1].color = (*high, 1)
        links.new(coordinates.outputs["Object"], noise.inputs["Vector"])
        links.new(noise.outputs["Fac"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], shader.inputs["Base Color"])
    model.materials[key] = material


def _turf(model):
    """Opaque grass, with broad growth variation beneath fine blade texture."""
    # Under the film's own grass the ground takes its warmer green.
    low, high = ((0.042, 0.069, 0.012), (0.19, 0.2, 0.05)) if model.film else ((0.034, 0.074, 0.018), (0.122, 0.196, 0.054))
    _material(model, "estate_lawn", low, high, 0.85, 0.93)
    mat = model.materials["estate_lawn"]
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes.get("Principled BSDF")
    flecks = nodes.new("ShaderNodeTexNoise")
    flecks.inputs["Scale"].default_value = 58
    flecks.inputs["Detail"].default_value = 2
    links.new(nodes["Texture Coordinate"].outputs["Object"], flecks.inputs["Vector"])
    mix = nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "MULTIPLY"
    mix.inputs[0].default_value = 0.68
    links.new(shader.inputs["Base Color"].links[0].from_socket, mix.inputs[1])
    links.new(flecks.outputs["Fac"], mix.inputs[2])
    links.new(mix.outputs[0], shader.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.46
    bump.inputs["Distance"].default_value = 0.026
    links.new(flecks.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs[0], shader.inputs["Normal"])


def _site_palette(model):
    _turf(model)
    _material(model, "estate_mulch", (0.026, 0.014, 0.009), (0.092, 0.065, 0.026), 32)
    _material(model, "estate_sward", (0.030, 0.069, 0.013), (0.15, 0.245, 0.047), 9)
    _material(model, "estate_floret", (0.61, 0.59, 0.37), (0.91, 0.89, 0.74), 27)
    _material(model, "estate_stone", (0.33, 0.30, 0.25), (0.57, 0.53, 0.44), 12)
    _material(model, "estate_paver", (0.24, 0.23, 0.20), (0.39, 0.37, 0.31), 12)
    _material(model, "estate_grout", (0.098, 0.096, 0.076))
    _material(model, "estate_metal", (0.031, 0.031, 0.026), roughness=0.45)
    _material(model, "estate_light", (1.0, 0.62, 0.25), emission=3.0)
    _material(model, "estate_bark", (0.095, 0.061, 0.033), (0.18, 0.12, 0.065), 9)
    _material(model, "estate_shrub", (0.025, 0.071, 0.013), (0.145, 0.262, 0.044), 5)
    _material(model, "estate_sage", (0.056, 0.115, 0.059), (0.201, 0.287, 0.156), 8)
    _material(model, "estate_grass", (0.067, 0.138, 0.019), (0.304, 0.421, 0.106), 6)
    for leaf in ("estate_shrub", "estate_grass", "estate_sage"):
        transmission(model.materials[leaf], 0.22)


def _bollard(model, x, y):
    if not _on_plot(model, x, y):
        return
    if environment(model) == "japon":
        # The wider cap still sits outside the path, 19 cm from its edge.
        for z, width, height in (
            (0, 0.29, 0.09),
            (0.09, 0.13, 0.42),
            (0.51, 0.27, 0.05),
            (0.74, 0.34, 0.05),
            (0.79, 0.24, 0.04),
            (0.83, 0.14, 0.035),
        ):
            model.box(x, -y, LAWN_Z + z, width, width, height, "estate_stone", 0.01)
        model.box(x, -y, LAWN_Z + 0.56, 0.16, 0.16, 0.18, "estate_light")
        for dx in (-0.09, 0.09):
            for dy in (-0.09, 0.09):
                model.box(x + dx, -y + dy, LAWN_Z + 0.56, 0.04, 0.04, 0.18, "estate_stone")
        model.round(x, -y, LAWN_Z + 0.86, 0.092, 0.092, 0.105, "estate_stone", ball=True)
    else:
        model.box(x, -y, LAWN_Z, 0.15, 0.15, 0.047, "estate_stone", 0.008)
        model.box(x, -y, LAWN_Z + 0.04, 0.08, 0.08, 0.57, "estate_metal", 0.004)
        model.box(x, -y, LAWN_Z + 0.61, 0.067, 0.067, 0.066, "estate_light", 0.004)
        model.box(x, -y, LAWN_Z + 0.674, 0.11, 0.11, 0.025, "estate_metal", 0.004)
    light = bpy.data.lights.new("Entry bollard | amber", "POINT")
    light.energy = 13
    light.color = (1.0, 0.67, 0.36)
    light.shadow_soft_size = 0.17
    obj = bpy.data.objects.new(light.name, light)
    obj.location = (x, -y, LAWN_Z + 0.64)
    model.group.objects.link(obj)


def _on_plot(model, x, y, gap=0.25):
    """Whether something small may stand there: anywhere, or on the plan's own plot."""
    ring = plot.corners(model.plan)
    return not ring or plot.room(ring, x, y) > plot.THICK + gap


class Planting:
    """Batch tapered twigs and folded leaf silhouettes by material."""

    def __init__(self, rng, density=1.0, house=(), ring=None):
        self.rng = rng
        self.ring = ring  # outline of the plot; nothing is planted on or beyond its wall
        self.house = house  # room rects no twig or leaf may reach into
        self.density = density
        self.selection = random.Random(981)
        self.roots = []
        self.spots = {"estate_shrub": [], "estate_sage": []}  # for the film's grown bushes
        self.parts = {key: ([], []) for key in ("estate_bark", "estate_shrub", "estate_sage")}

    def indoors(self, *points):
        """Whether any point lies within a room or its outside wall."""
        return any(
            x - 0.12 < p.x < x + w + 0.12 and y - 0.12 < -p.y < y + d + 0.12
            for p in points
            for x, y, w, d in self.house
        )

    def branch(self, start, end, base, tip):
        if self.indoors(start, end):
            return
        points, faces = self.parts["estate_bark"]
        direction = (end - start).normalized()
        across = direction.cross(Vector((1, 0, 0))).normalized()
        around = direction.cross(across)
        first = len(points)
        count = 6
        for center, radius in ((start, base), (end, tip)):
            for index in range(count):
                angle = math.tau * index / count
                points.append(
                    center + radius * (math.cos(angle) * across + math.sin(angle) * around)
                )
        for index in range(count):
            other = (index + 1) % count
            faces.append(
                (first + index, first + other, first + count + other, first + count + index)
            )

    def leaves(self, start, end, length, count, material):
        points, faces = self.parts[material]
        for index in range(count):
            t = (index + self.rng.uniform(0.25, 0.95)) / count
            angle = index * 2.39996 + self.rng.uniform(-0.6, 0.6)
            across = Vector((-math.sin(angle), math.cos(angle), 0))
            forward = Vector((math.cos(angle), math.sin(angle), self.rng.uniform(-0.62, 0.46)))
            forward.normalize()
            fold = forward.cross(across)
            size = length * self.rng.uniform(0.57, 1.32)
            base = start.lerp(end, t)
            middle = base + forward * size * 0.48
            spread = across * size * self.rng.uniform(0.15, 0.27)
            if self.indoors(base, base + forward * size, middle + spread, middle - spread):
                continue
            first = len(points)
            points.extend(
                (
                    base,
                    middle + spread,
                    base + forward * size,
                    middle - spread,
                    middle + fold * size * 0.075,
                )
            )
            faces.extend(
                (
                    (first, first + 4, first + 1),
                    (first + 1, first + 4, first + 2),
                    (first + 2, first + 4, first + 3),
                    (first + 3, first + 4, first),
                )
            )

    def shrub(self, x, y, radius, material):
        if self.ring and plot.room(self.ring, x, y) < plot.THICK + 0.8 * radius:
            return
        if self.density < 1 and self.selection.random() >= self.density:
            return
        self.roots.append((x, y, radius))
        # The grown bush keeps its leaves off the wall: a little further out, and smaller there.
        at, room = (x, y), radius + 1
        for u, v, w, d in self.house:
            at = outside(at, (u, v, u + w, v + d), 0.36)
        for u, v, w, d in self.house:
            room = min(room, math.hypot(max(u - at[0], 0, at[0] - u - w), max(v - at[1], 0, at[1] - v - d)))
        if room > 0.3:
            number = len(self.roots)
            self.spots[material].append((*at, 2.39996 * number, min(radius, room - 0.04), number % blend_crown.SHRUBS))
        root = Vector((x, -y, LAWN_Z - 0.008))
        for index in range(9):
            angle = index * 2.39996 + self.rng.uniform(-0.30, 0.30)
            outward = Vector((math.cos(angle), math.sin(angle), 0))
            length = radius * self.rng.uniform(0.36, 0.90)
            fork = root + outward * length * 0.48 + Vector((0, 0, radius * 0.52))
            end = root + outward * length + Vector((0, 0, radius * self.rng.uniform(0.60, 1.45)))
            self.branch(root, fork, 0.007, 0.003)
            self.branch(fork, end, 0.003, 0.0009)
            self.leaves(root.lerp(fork, 0.55), end, radius * 0.32, 12, material)
            lateral = Vector((-outward.y, outward.x, 0.45))
            for sign in (-1, 1):
                center = fork.lerp(end, 0.33 if sign == 1 else 0.60)
                tip = center + (lateral * sign * 0.49 + outward * 0.47) * radius
                self.branch(center, tip, 0.0025, 0.0006)
                self.leaves(center, tip, radius * 0.30, 8, material)

    def grown(self, model):
        """The film's bushes: fine leaves on real twigs instead of large folded ones."""
        shades = {"estate_shrub": ("#2f4a1c", "#7b9440"), "estate_sage": ("#4a5f45", "#93a37a")}
        key = environment(model)
        if key != "avlu":
            foliage = GARDENS[key].foliage
            shades = {"estate_shrub": (foliage[1],) * 2, "estate_sage": (foliage[2],) * 2}
        low, high = (1, 1) if key == "avlu" else (0.35, 1.15)
        for i, (name, (dark, light)) in enumerate(shades.items()):
            leaf = blend_crown.leaf_material(name + "_grown", tones(dark, low, 1)[0], tones(light, high, 1)[0])
            bushes = blend_crown.shrubs(name, 40 + 10 * i, model.materials["estate_bark"], leaf)
            blend_meadow.scatter(model, "Landscape | " + name, bushes, self.spots[name], lambda x, y: LAWN_Z, leaf, sway=1.5)

    def build(self, model):
        if model.film:
            self.grown(model)
            return
        names = ("Landscape | branches", "Landscape | dark leaves", "Landscape | sage leaves")
        for name, (material, (points, faces)) in zip(names, self.parts.items()):
            if faces:
                model.mesh(points, faces, name, Matrix.Identity(4), material)


def _grasses(model, rng, positions):
    points, faces = [], []
    for x, y in positions:
        reach = rng.uniform(0.23, 0.66)
        for _ in range(43):
            angle = rng.uniform(0, math.tau)
            dx, dy = math.cos(angle), math.sin(angle)
            outward = rng.uniform(0.08, 0.33)
            height = reach * rng.uniform(0.45, 1.2)
            width = rng.uniform(0.006, 0.017)
            start = len(points)
            for t in (0, 0.42, 0.78):
                cx, cy = x + dx * outward * t**1.5, -y + dy * outward * t**1.5
                z = LAWN_Z - 0.004 + height * (2 * t - t * t)
                points.extend(
                    (cx + sign * dy * width * (1 - t), cy - sign * dx * width * (1 - t), z)
                    for sign in (-1, 1)
                )
            points.append((x + dx * outward, -y + dy * outward, LAWN_Z + height * 0.9))
            faces.extend(
                (
                    (start, start + 1, start + 3, start + 2),
                    (start + 2, start + 3, start + 5, start + 4),
                    (start + 4, start + 5, start + 6),
                )
            )
    if points:
        model.mesh(
            points, faces, "Feather grass | planting bands", Matrix.Identity(4), "estate_grass"
        )


def _beds(model, rng, roots):
    """Merge overlapping low hummocks visually into a scalloped mulch edge."""
    points, faces = [], []
    for x, y, radius in roots:
        top = rng.uniform(0.052, 0.102)
        center = len(points)
        points.append((x, -y, LAWN_Z + top))
        for k in range(14):
            angle = math.tau * k / 14
            reach = radius * rng.uniform(0.94, 1.28)
            u, v = math.cos(angle) * reach, math.sin(angle) * reach
            for d, z in ((0.65, top * 0.63), (1.0, -0.016)):
                points.append((x + u * d, -y + v * d, LAWN_Z + z))
            a = center + 1 + 2 * k
            b = center + 1 + 2 * ((k + 1) % 14)
            faces.extend(((center, a, b), (a, a + 1, b + 1, b)))
    model.mesh(
        points, faces, "Landscape | mulch beds", Matrix.Identity(4), "estate_mulch", smooth=True
    )


def _turf_blades(model, rng, bounds, path_x, path_width, path_end, pond, blade_scale):
    """Spend most of the geometry budget in grazing views along the walk."""
    min_x, _, max_x, front = bounds
    points, faces = [], []
    cover = GARDENS[environment(model)].grass
    for index in range(round(30000 * min(cover, 1))):
        if index % 3 == 0:
            edge = path_width / 2 + rng.uniform(0.02, 1.4)
            x = path_x + rng.choice((-edge, edge))
        else:
            x = rng.uniform(min_x - 2.5, max_x + 2.5)
        y = rng.uniform(front + 0.07, path_end - 0.04)
        if abs(x - path_x) < path_width / 2 + 0.02:
            continue
        if pond and pond[0] < x < pond[1] and pond[2] < y < pond[3] or not _on_plot(model, x, y, 0.02):
            continue
        height = rng.uniform(0.016, 0.042) * max(1.0, cover * cover)
        for i in range(4):
            a = rng.uniform(0, math.tau)
            dx, dy = math.cos(a), math.sin(a)
            w = rng.uniform(0.003, 0.007)
            h = height * rng.uniform(0.68, 1.03)
            root_x, root_y = x + dx * 0.008, -y + dy * 0.008
            p = len(points)
            points.extend(
                (
                    (root_x - dy * w, root_y + dx * w, LAWN_Z - 0.003),
                    (root_x + dy * w, root_y - dx * w, LAWN_Z - 0.003),
                    (root_x + dx * h * 0.52, root_y + dy * h * 0.52, LAWN_Z + h * blade_scale),
                )
            )
            faces.append((p, p + 1, p + 2))
    if faces:
        model.mesh(points, faces, "Landscape | lawn blades", Matrix.Identity(4), "estate_sward")


def _blooms(model, rng, positions):
    """Small drifts of ivory flowers at the tops of slender green stems."""
    stems, stalk_faces, petals, faces = [], [], [], []
    for x, y in positions:
        for _ in range(rng.randint(4, 9)):
            a = rng.uniform(0, math.tau)
            r = rng.uniform(0.06, 0.26)
            cx, cy = x + r * math.cos(a), -y + r * math.sin(a)
            z = LAWN_Z + rng.uniform(0.35, 0.66)
            first = len(stems)
            for u, v, h in ((x, -y, LAWN_Z - 0.01), (cx, cy, z)):
                stems.extend(((u - 0.003, v, h), (u + 0.003, v, h), (u, v + 0.003, h)))
            for k in range(3):
                b = first + (k + 1) % 3
                stalk_faces.append((first + k, b, b + 3, first + k + 3))
            reach = rng.uniform(0.045, 0.087)
            for i in range(19):
                a = i * 2.39996
                r = reach * math.sqrt(i / 19)
                u, v = cx + r * math.cos(a), cy + r * math.sin(a)
                h = z + 0.42 * (reach - r) + rng.uniform(-0.009, 0.009)
                first = len(petals)
                petals.append((u, v, h))
                for j in range(4):
                    direction = a + math.pi / 2 * j
                    petals.append(
                        (
                            u + math.cos(direction) * 0.017,
                            v + math.sin(direction) * 0.017,
                            h + 0.008,
                        )
                    )
                    faces.append((first, first + 1 + j, first + 1 + (j + 1) % 4))
    if faces:
        model.mesh(stems, stalk_faces, "Landscape | stems", Matrix.Identity(4), "estate_shrub")
        model.mesh(petals, faces, "Landscape | spring blooms", Matrix.Identity(4), "estate_floret")


def _pool(model, x, y, w, d):
    """A shallow dark reflecting basin with narrow limestone coping."""
    _material(model, "pond", (0.018, 0.050, 0.043), roughness=0.064)
    mat = model.materials["pond"]
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    shader = nodes.get("Principled BSDF")
    shader.inputs["Metallic"].default_value = 0.37
    shader.inputs["Coat Weight"].default_value = 0.53
    shader.inputs["Coat Roughness"].default_value = 0.027
    tex = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 4.7
    noise.inputs["Detail"].default_value = 3.5
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.38
    bump.inputs["Distance"].default_value = 0.019
    links.new(tex.outputs["Object"], noise.inputs[0])
    links.new(noise.outputs[0], bump.inputs["Height"])
    links.new(bump.outputs[0], shader.inputs["Normal"])
    b = model.box
    b(x, -y, LAWN_Z - 0.01, w, d, 0.075, "estate_metal")
    b(x, -y, LAWN_Z + 0.063, w - 0.24, d - 0.24, 0.041, "pond", 0)
    key = environment(model)
    if key != "avlu":
        # Tile the original footprint without moving the exploration camera's pool edge.
        tile = GARDENS[key].course
        material = "boardwalk" if key == "koru" else "estate_stone"
        for span, offset, side in ((w - 0.48, d, False), (d, w, True)):
            count = math.ceil(span / tile)
            step = span / count
            for i in range(count):
                u = -span / 2 + (i + 0.5) * step
                for sign in (-1, 1):
                    v = sign * (offset - 0.24) / 2
                    dx, dy = (v, u) if side else (u, v)
                    a, c = (0.24, step - 0.008) if side else (step - 0.008, 0.24)
                    b(x + dx, -y + dy, LAWN_Z, a, c, 0.139, material, 0.007)
        return
    for sign in (-1, 1):
        b(x + sign * (w - 0.24) / 2, -y, LAWN_Z, 0.24, d, 0.139, "estate_stone", 0.007)
        b(x, -y + sign * (d - 0.24) / 2, LAWN_Z, w - 0.48, 0.24, 0.139, "estate_stone", 0.007)


def _approach(model, planting, rng, site, path_start):
    """Mix perennials, irregular stones and fresh grass beside a clear entry axis."""
    min_x, _, max_x, front = site.bounds
    path_x, path_width = site.path_x, site.path_width
    grass = []
    blooms = []
    pond = None
    if site.pool is not None:
        right, center_y, pond_width, depth = site.pool
        pond = (right - pond_width - 0.03, right + 0.03, center_y - depth / 2 - 0.03, center_y + depth / 2 + 0.03)
        end = center_y + depth / 2
        _pool(model, right - pond_width / 2, center_y, pond_width, depth)
        for k in range(36):
            x = right - pond_width * rng.uniform(0.03, 1.05)
            grass.append((x, front + rng.uniform(-0.09, 0.67)))
            if x < right - pond_width * 0.67 or x > right - 0.82:
                grass.append((x, end + rng.uniform(0.2, 0.74)))
        for k in range(10):
            planting.shrub(
                right - rng.uniform(0.3, pond_width),
                front + rng.uniform(0.09, 0.27),
                rng.uniform(0.23, 0.62),
                "estate_sage" if k % 4 else "estate_shrub",
            )
        blooms.extend(((right - pond_width * 0.81, end + 0.3), (right - 0.61, end + 0.34)))
        for i in range(4):
            _bollard(model, path_x - path_width / 2 - 0.24, path_start + 0.73 + 1.83 * i)
    for side in (-1, 1):
        near = path_x + side * (path_width / 2 + 0.19)
        if side > 0 or pond is None:
            for step in (1.22, 3.82, 6.31):
                _bollard(model, near, path_start + step)
        # Sweeping beds of varying depth leave the approach itself unobstructed.
        for i in range(13):
            y = front + 0.3 + i * 0.57 + rng.uniform(-0.11, 0.11)
            if side < 0 and pond is not None and (i < 8 or y < pond[3] + 0.3):
                continue
            count = 2 + round(1.5 * math.sin(0.8 * i))
            for j in range(count):
                x = near + side * (0.58 + 0.52 * j + rng.uniform(-0.13, 0.13))
                radius = rng.uniform(0.24, 0.59)
                planting.shrub(x, y, radius, "estate_sage" if i % 6 < 2 else "estate_shrub")
                if j == 0 and i in (1, 2, 7, 9, 10):
                    blooms.append((x - 0.21 * side, y + 0.16))
                for _ in range(3):
                    grass.append((x + rng.uniform(-0.35, 0.28), y + rng.uniform(-0.29, 0.48)))
        edge = max_x - 0.6 if side > 0 else min_x + 0.65
        for i in range(28):
            x = edge + rng.uniform(-1.72, 1.67)
            y = front + rng.uniform(0.4, 4.43)
            if abs(x - path_x) < path_width / 2 + 0.75 or (
                x < path_x and pond is not None and x > right - pond_width - 0.37
            ):
                continue
            planting.shrub(
                x, y, rng.uniform(0.33, 0.86), "estate_shrub" if i % 4 else "estate_sage"
            )
            grass.extend(
                (x + rng.uniform(-0.41, 0.42), y + rng.uniform(-0.39, 0.49)) for _ in range(4)
            )
    # Natural pockets of stone and grasses to the right of the walk.
    for px, py, r in [
        (3.75, 2.7, 0.62),
        (4.26, 3.2, 0.35),
        (3.20, 3.5, 0.27),
        (4.8, 2.55, 0.39),
        (4.3, 2.15, 0.42),
    ]:
        if environment(model) == "alpin":
            r *= 1.43
        x = path_x + path_width / 2 + px
        y = front + py
        if not _on_plot(model, x, y, 1.2 * r):
            continue
        boulder = model.round(
            x,
            -y,
            LAWN_Z - r * 0.42,
            r * 2.4,
            r * 1.77,
            r * 1.69,
            "estate_stone",
            (0, 0.13, r * 3),
            ball=True,
        )
        for v in boulder.data.vertices:
            v.co *= rng.uniform(0.92, 1.08)
            if v.co.z > 0.49 * r:
                v.co.z = 0.49 * r + 0.37 * (v.co.z - 0.49 * r)
        for j in range(11):
            angle = math.tau * j / 11
            grass.append((x + math.cos(angle) * r * 1.28, y + math.sin(angle) * r * 1.01))
    for j in range(30):
        x = path_x + path_width / 2 + rng.uniform(2.5, 6.35)
        y = front + rng.uniform(1.20, 4.38)
        if (x - path_x - path_width / 2 - 3.75) ** 2 + (y - front - 2.7) ** 2 > 1.3:
            planting.shrub(
                x, y, rng.uniform(0.24, 0.54), "estate_sage" if j % 4 == 1 else "estate_shrub"
            )
            grass.append((x + rng.uniform(-0.4, 0.32), y + 0.25))
    blooms.extend(
        (path_x + path_width / 2 + dx, front + dy)
        for dx, dy in ((3.3, 4.2), (4.5, 2.2), (5.2, 3.5))
    )
    return grass, blooms, pond


def _borders(model, key, site):
    """Batch folded leaves, spikes and fern pinnae rather than spawning individual objects."""
    rng = random.Random(3392)
    leaf, head = ([], []), ([], [])
    up = Vector((0, 0, 1))

    def blade(batch, base, mid, tip, across):
        points, faces = batch
        i = len(points)
        points.extend((base, mid + across, tip, mid - across))
        faces.extend(((i, i + 1, i + 2), (i + 2, i + 3, i)))

    for x, y in borders(key, site):
        if not _on_plot(model, x, y, 0.4):
            continue
        if key == "modern":
            model.box(x, -y, LAWN_Z, 0.83, 1.54, 0.2, "estate_metal", 0.017)
            model.box(x, -y, LAWN_Z + 0.16, 0.79, 1.48, 0.46, "estate_shrub", 0.085)
            continue
        root = Vector((x, -y, LAWN_Z))
        count = {"vaha": 27, "lavanta": 32, "koru": 11, "sonbahar": 56}[key]
        for i in range(count):
            angle = i * 2.39996 + rng.uniform(-0.23, 0.23)
            out = Vector((math.cos(angle), math.sin(angle), 0))
            side = up.cross(out)
            if key == "vaha":
                t = i / count
                reach = rng.uniform(0.41, 0.62) * (1 - 0.86 * t)
                height = rng.uniform(0.4, 0.59) * (0.43 + t)
                mid = root + out * (0.55 * reach) + up * (height * 0.38)
                blade(leaf, root, mid, root + out * reach + up * height, side * (0.093 - t * 0.06))
            elif key == "sonbahar":
                base = root + out * rng.uniform(0, 0.5) + up * rng.uniform(0.012, 0.04)
                size = rng.uniform(0.064, 0.135)
                blade(
                    head,
                    base,
                    base + out * size * 0.45,
                    base + out * size,
                    side * size * 0.3 + up * 0.009,
                )
            elif key == "lavanta":
                tip = root + out * rng.uniform(0.05, 0.29) + up * rng.uniform(0.43, 0.68)
                blade(leaf, root, root.lerp(tip, 0.48), tip, side * 0.015)
                for j in range(6):
                    base = tip - up * (0.022 * j)
                    blade(
                        head, base, base + up * 0.018, base + up * 0.045, side * (0.014 + j * 0.002)
                    )
            elif key == "koru":
                reach = rng.uniform(0.26, 0.54)
                tip = root + out * reach + up * rng.uniform(0.15, 0.43)
                last = root
                for j in range(1, 17):
                    t = j / 16
                    base = root.lerp(tip, t) + up * (0.15 * math.sin(math.pi * t))
                    blade(leaf, last, last.lerp(base, 0.5), base, side * 0.006)
                    for sign in (-1, 1):
                        end = base + side * (sign * 0.096 * (1 - t)) + out * 0.045
                        blade(leaf, base, base.lerp(end, 0.4), end, out * 0.017 + up * 0.006)
                    last = base
    for (points, faces), mat in ((leaf, "estate_sage"), (head, "estate_floret")):
        if faces:
            model.mesh(points, faces, f"Border | {key} | {mat}", Matrix.Identity(4), mat)


def _planned(model, planting, rng, site, yard, levels, before):
    """The garden laid by ``yard.py``: only the planting behind the house is the usual one."""
    from . import blend_yard, yard as ground
    from .blend_grove import grove

    blend_yard.lawn(model, site.bounds, yard, LAWN_Z)
    blend_yard.build(model, yard)
    grove(model, site)
    model.collection("09 | Perennial borders")
    for x, y, radius, light in ground.hedge(levels[0], rng, plot.corners(model.plan)):
        planting.shrub(x, y, radius, "estate_sage" if light else "estate_shrub")
    planting.build(model)
    _beds(model, rng, planting.roots)
    blend_meadow.lawn(model, levels, set(bpy.data.objects) - before, LAWN_Z, [*ground.taken(yard), *map(ground.soil, yard["beds"])])
    model.datum = Matrix.Identity(4)


def exterior(model, levels, entrance, *, blade_scale=1.0, pool=False):
    """Place the forecourt beyond the ground-floor landing in plan metres.

    The pool is built only when the plan asks for one (explore_site.wants_pool)."""
    yard = model.plan.get("yard") if model.film else None
    site = explore_site.forecourt(levels, entrance, pool and not yard, explore_site.ahead(model.plan))
    if site is None:
        return
    rooms = [room["rect"] for room in levels[0]["rooms"]]
    bounds = site.bounds
    min_x, min_y, max_x, front = bounds
    step_start, step_width = site.step_start, site.step_width
    path_x, path_width = site.path_x, site.path_width

    model.collection("09 | Entry forecourt & landscape")
    model.datum = Matrix.Identity(4)
    rng = random.Random(8043)
    key = environment(model)
    garden = GARDENS[key]
    before = set(bpy.data.objects)
    indoors = [r["rect"] for r in levels[0]["rooms"] if r["kind"] != "terrace"]
    ring = plot.corners(model.plan)
    planting = Planting(rng, garden.shrubs, indoors, ring)
    _site_palette(model)
    if key == "koru":
        _material(model, "boardwalk", (0.11, 0.051, 0.018), (0.43, 0.22, 0.071), 8)
    if yard:
        _planned(model, planting, rng, site, yard, levels, before)
        return
    ground_mid_y = (min_y + front) / 2
    land = plot.land(model.plan) if model.film else None
    if land:
        blend_plot.lawn(model, [], LAWN_Z)
    else:
        model.box(
            (min_x + max_x) / 2,
            -ground_mid_y,
            LAWN_Z - 0.15,
            max_x - min_x + 98,
            front - min_y + 98,
            0.15,
            "estate_lawn",
            0,
        )

    step_run = 0.39
    for index in range(2):
        start = step_start + index * step_run
        top = -0.14 * (index + 1)
        model.box(
            path_x,
            -(start + step_run / 2),
            LAWN_Z,
            step_width + 0.28 + index * 0.32,
            step_run + 0.008,
            top - LAWN_Z,
            "marble",
            0.012,
        )

    path_start = step_start + 2 * step_run
    path_end = max(front + 9.5, path_start + 7)
    if ring:
        path_end = plot.walk_end(ring, path_x - path_width / 2, path_width, path_start) or path_end
    stairs = plot.walk_stairs(model.plan) if land else None
    if stairs:
        path_end = stairs["rect"][1]
    model.box(
        path_x,
        -(path_start + path_end) / 2,
        LAWN_Z - 0.012,
        path_width,
        path_end - path_start,
        0.023,
        "estate_grout",
        0.004,
    )
    for x, y, w, d in paving(key, path_x, path_width, path_start, path_end):
        model.box(
            x,
            -y,
            LAWN_Z + 0.006,
            w,
            d,
            0.068,
            "boardwalk" if key == "koru" else "estate_stone",
            0.006,
        )
    if not ring:  # the lane; a plot has its wall there
        model.box(
            (min_x + max_x) / 2,
            -(path_end + 1.24),
            LAWN_Z - 0.014,
            max_x - min_x + 18,
            2.48,
            0.046,
            "estate_paver",
            0.005,
        )

    grass_positions, blooms, pond = _approach(model, planting, rng, site, path_start)
    from .blend_grove import grove

    grove(model, site)
    model.collection("09 | Perennial borders")
    for side in (-1, 1):
        for k in range(16):
            x = path_x + side * (1.77 + k * 0.51 + rng.uniform(-0.14, 0.14))
            ys = [v + d for u, v, w, d in rooms if u < x < u + w]
            if ys and k not in (4, 11, 12):
                y = max(ys) + rng.uniform(0.58, 1.01)
                if pond and pond[0] < x < pond[1]:
                    y = min(y, front + 0.16)
                planting.shrub(
                    x,
                    y,
                    rng.uniform(0.32, 0.73),
                    "estate_sage" if k in (3, 5, 6, 13, 14) else "estate_shrub",
                )
                grass_positions.append((x, y + 0.5))
    # Plant a broken border beyond the terraces.
    for i in range(36):
        x = min_x - 4 + i * (max_x - min_x + 8) / 35
        planting.shrub(
            x,
            min_y - rng.uniform(2.8, 4.6),
            rng.uniform(0.75, 1.25),
            "estate_shrub" if i % 3 else "estate_sage",
        )
    for x in (min_x - 2.1, max_x + 2.1):
        for j in range(16):
            planting.shrub(
                x + rng.uniform(-0.38, 0.38),
                min_y - 3.1 + j * 0.91,
                rng.uniform(0.74, 1.18),
                "estate_shrub" if j % 2 else "estate_sage",
            )
    if ring:
        grass_positions, blooms = ([p for p in points if _on_plot(model, *p)] for points in (grass_positions, blooms))
    planting.build(model)
    if key != "avlu" and garden.grass < 1:
        pick = random.Random(502)
        grass_positions = [point for point in grass_positions if pick.random() < garden.grass]
    _grasses(model, rng, grass_positions)
    _beds(model, rng, planting.roots)
    if not model.film:
        _turf_blades(model, rng, bounds, path_x, path_width, path_end, pond, blade_scale)
    _borders(model, key, site)
    if model.film:
        blend_meadow.lawn(model, levels, set(bpy.data.objects) - before, LAWN_Z, [stairs["rect"]] if stairs else ())
    if key == "kir":
        blooms.extend(grass_positions[::6])
    if key not in {"modern", "vaha", "lavanta"}:
        _blooms(model, rng, blooms)
    model.datum = Matrix.Identity(4)
