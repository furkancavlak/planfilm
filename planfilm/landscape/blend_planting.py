"""Garden plants built leaf by leaf: lavender, geranium, bougainvillea, lemon, box and palm."""

import math
import random

from mathutils import Matrix, Quaternion, Vector

from planfilm.materials.blend import blend_cladding
from planfilm.shared.blend import Shape

from . import blend_meadow

rgb = blend_cladding.rgb

UP = Vector((0, 0, 1))
_SHADES = {
    "lavender leaf": (("6f8467", "819576", "95a68a"), 0.3), "lavender": (("6a4fa3", "7d5fb8", "8f74c8", "a48ad6", "5b4294"), 0.35),
    "vine leaf": (("3f6a2b", "4d7a33", "60903f"), 0.4), "vine flower": (("c2185b", "d81b72", "e0408c", "b3145a", "e85a9e"), 0.5),
    "geranium": (("c62828", "d93a32", "e0524a", "b71c1c"), 0.45), "lemon leaf": (("2f5a25", "3b6b2c", "4b7d36"), 0.3),
    "box leaf": (("2c4a1f", "38591f", "456b2a", "52792f"), 0.25),
    "palm leaf": (("35562a", "446a33", "557d3c", "6b8f49"), 0.28), "palm dry": (("a58a58", "8d7345", "bfa26c"), 0.2),
}


def material(model, name):
    if name not in model.materials:
        shades, through = _SHADES[name]
        model.materials[name] = blend_meadow._material(model, "garden " + name, [rgb(s) for s in shades], through)
    return model.materials[name]


def face(direction, spin=0.0):
    """Euler angles that turn a shoot's z axis to ``direction``."""
    return tuple((UP.rotation_difference(Vector(direction).normalized()) @ Quaternion(UP, spin)).to_euler())


def _bend(rng, start, along, length, steps, stray, lift=0.0):
    point, along = Vector(start), Vector(along).normalized()
    path = [point.copy()]
    for _ in range(steps):
        along = (along + Vector((rng.gauss(0, stray), rng.gauss(0, stray), rng.gauss(0, stray) + lift))).normalized()
        point = point + along * (length / steps)
        path.append(point.copy())
    return path, along


def _around(rng, low, high):
    turn, rise = rng.uniform(0, math.tau), rng.uniform(low, high)
    return Vector((math.cos(turn) * math.cos(rise), math.sin(turn) * math.cos(rise), math.sin(rise)))


def lavender(model, kinds=4):
    leaf, bloom, out = material(model, "lavender leaf"), material(model, "lavender"), []
    for q in range(kinds):
        rng, shape = random.Random(40 + q), Shape()
        for _ in range(230):
            way = _around(rng, 0.35, 1.35)
            foot = Vector((rng.gauss(0, 0.05), rng.gauss(0, 0.05), rng.uniform(0, 0.05))) + way * rng.uniform(0, 0.14)
            shape.leaf(foot, way, (rng.gauss(0, 1), rng.gauss(0, 1), 1), rng.uniform(0.05, 0.09), 0.007, leaf)
        for _ in range(100):
            lean = math.radians(90 - abs(rng.gauss(0, 24)))
            path, along = _bend(rng, (rng.gauss(0, 0.045), rng.gauss(0, 0.045), 0.02), _around(rng, lean, lean), rng.uniform(0.3, 0.48), 4, 0.05, 0.03)
            shape.tube(path, 0.0014, leaf, 3)
            side = along.orthogonal().normalized()
            head = rng.uniform(0.05, 0.085)
            for k in range(7):
                for j in range(5):
                    out_ = Quaternion(along, math.tau * j / 5 + k * 0.7) @ side
                    shape.leaf(path[-1] + along * head * k / 6 + out_ * 0.0015, out_ + along * 0.7, along, 0.016 * (1.1 - 0.07 * k), 0.01, bloom, 0.2)
        out.append(shape.build("lavender"))
    return out


def shoots(model, leaf, kinds, length, leaves, size, seed, flower=None):
    """Leafy shoots along z. ``flower`` is (material, count, length, width, lowest share)."""
    leaf, bark, out = material(model, leaf), model.materials["garden wood"], []
    for q in range(kinds):
        rng, shape = random.Random(seed * 97 + q), Shape()
        path, _ = _bend(rng, (0, 0, 0), UP, length, 6, 0.09)
        shape.tube(path, [0.0035 - 0.0003 * i for i in range(7)], bark, 4)

        def at(u, path=path):
            k = min(5, int(u * 6))
            return path[k].lerp(path[k + 1], u * 6 - k)

        for i in range(leaves):
            way = _around(rng, 0.25, 0.75)
            shape.leaf(at((i + 0.5) / leaves), way, (rng.gauss(0, 0.4), rng.gauss(0, 0.4), 1), size[0] * rng.uniform(0.7, 1.15), size[1] * rng.uniform(0.8, 1.15), leaf)
        if flower:
            bloom, count, long, wide, low = flower
            for i in range(count):
                spot = at(rng.uniform(low, 1)) + Vector((rng.gauss(0, 0.032), rng.gauss(0, 0.032), rng.gauss(0, 0.02)))
                way = Vector((rng.gauss(0, 1), rng.gauss(0, 1), rng.gauss(0.3, 0.8))).normalized()
                side = way.orthogonal().normalized()
                for j in range(3):
                    shape.leaf(spot, Quaternion(way, math.tau * j / 3 + i) @ side + way * 0.75, way, long * rng.uniform(0.8, 1.15), wide, material(model, bloom), 0.3)
        out.append(shape.build("shoot"))
    return out


def bedding(model, flower):
    if flower == "pink":
        return shoots(model, "vine leaf", 4, 0.38, 19, (0.094, 0.06), 38, ("vine flower", 34, 0.034, 0.028, 0.52))
    return lavender(model)


def palm(model, group, x, y, z, tall, seed):
    """A feather palm: a ringed trunk and arching fronds of folded leaflets."""
    rng, shape = random.Random(seed), Shape()
    bark, leaf, dry = model.materials["palm bark"], material(model, "palm leaf"), material(model, "palm dry")
    lean, turn = rng.uniform(0.02, 0.07) * tall, rng.uniform(0, math.tau)
    path, radii = [], []
    steps = int(tall / 0.045)
    for i in range(steps + 1):
        u = i / steps
        path.append(Vector((math.cos(turn) * lean * u * u, math.sin(turn) * lean * u * u, tall * u)))
        # A swollen foot, a slim shaft, and a scar where every old frond sat.
        radii.append((0.135 + 0.13 * math.exp(-7 * u) + 0.05 * max(0, u - 0.9) * 10) * (1 + 0.075 * (1 - (i % 4) / 3)))
    shape.tube(path, radii, bark, 18)
    top = path[-1]
    fronds, long = 34, min(2.5, 0.9 + 0.32 * tall)
    for i in range(fronds):
        age = (i + 0.5) / fronds
        old = age > 0.93
        heading = i * 2.39996 + rng.uniform(-0.15, 0.15)
        out = Vector((math.cos(heading), math.sin(heading), 0))
        rise = math.radians(82 - 100 * age ** 1.05 + rng.uniform(-6, 6))
        drop = math.radians(38 + 42 * age + rng.uniform(-8, 8))
        length = long * (0.72 + 0.4 * math.sin(math.pi * min(1, age + 0.12))) * (0.6 if old else 1)
        spine, tangent = [top + out * 0.05 - UP * 0.28 * age], []
        for k in range(21):
            angle = rise - drop * (k / 20) ** 1.35
            way = out * math.cos(angle) + UP * math.sin(angle)
            tangent.append(way)
            if k < 20:
                spine.append(spine[-1] + way * length / 20)
        colour = dry if old else leaf
        shape.tube(spine, [0.021 * (1 - 0.88 * k / 20) for k in range(21)], colour, 5)
        side = UP.cross(out)
        pairs = 46
        for j in range(pairs):
            u = 0.13 + 0.86 * j / (pairs - 1)
            k = min(19, int(u * 20))
            base, along = spine[k].lerp(spine[k + 1], u * 20 - k), tangent[k]
            normal = side.cross(along).normalized() * -1
            if normal.z < 0:
                normal.negate()
            blade = 0.24 * long * (math.sin(math.pi * (0.16 + 0.8 * u)) ** 0.7) * rng.uniform(0.9, 1.08)
            for sign in (-1, 1):
                sweep = 0.55 + 0.75 * u + rng.uniform(-0.08, 0.08)
                way = (side * sign + along * sweep + normal * (0.35 - 0.1 * age + rng.uniform(-0.1, 0.1))).normalized()
                width, points = 0.017 * long / 2, []
                fall = (0.16 + 0.24 * age) * blade
                across = (along - way * along.dot(way)).normalized()
                for m, wide in ((0.0, 0.5), (0.35, 1.0), (0.72, 0.75), (1.0, 0.05)):
                    middle = base + way * blade * m - UP * fall * m * m
                    points += [middle + across * width * wide + normal * width * 0.6 * wide, middle, middle - across * width * wide + normal * width * 0.6 * wide]
                shape.add(points, [(3 * m + n, 3 * m + n + 1, 3 * m + n + 4, 3 * m + n + 3) for m in range(3) for n in range(2)], colour)
    return shape.build("Palm", group, Matrix.Translation((x, -y, z)))
