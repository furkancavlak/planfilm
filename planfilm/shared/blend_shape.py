"""Gather boxes, turned shapes, tubes and leaves into one Blender object."""

import math

import bpy
from mathutils import Matrix, Vector


class Shape:
    """Parts of one object, each with its own material. Blender's axes, metres."""

    def __init__(self):
        self.points, self.faces, self.index, self.smooth, self.mats = [], [], [], [], []

    def add(self, points, faces, mat, matrix=None, smooth=True):
        if mat not in self.mats:
            self.mats.append(mat)
        first, slot = len(self.points), self.mats.index(mat)
        self.points += [tuple(matrix @ Vector(p)) if matrix else tuple(p) for p in points]
        self.faces += [tuple(first + i for i in face) for face in faces]
        self.index += [slot] * len(faces)
        self.smooth += [smooth] * len(faces)

    def box(self, x0, x1, y0, y1, z0, z1, mat, matrix=None):
        points = [(x, y, z) for z in (z0, z1) for y in (y0, y1) for x in (x0, x1)]
        faces = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
        self.add(points, faces, mat, matrix, smooth=False)

    def lathe(self, profile, mat, matrix=None, around=32):
        """A profile of (radius, height) turned about the z axis."""
        points = [
            (r * math.cos(math.tau * i / around), r * math.sin(math.tau * i / around), z)
            for r, z in profile for i in range(around)
        ]
        faces = [
            (k * around + i, k * around + (i + 1) % around, (k + 1) * around + (i + 1) % around, (k + 1) * around + i)
            for k in range(len(profile) - 1) for i in range(around)
        ]
        self.add(points, faces, mat, matrix)

    def tube(self, path, radius, mat, around=8, matrix=None):
        """A round tube along points; ``radius`` is one number or one per point."""
        path = [Vector(p) for p in path]
        last = len(path) - 1
        radii = [radius] * len(path) if isinstance(radius, (int, float)) else radius
        before = (path[1] - path[0]).normalized()
        side, points = before.orthogonal().normalized(), []
        for i, p in enumerate(path):
            along = (path[min(i + 1, last)] - path[max(i - 1, 0)]).normalized()
            side = (before.rotation_difference(along) @ side).normalized()
            before, other = along, along.cross(side)
            for k in range(around):
                a = math.tau * k / around
                points.append(p + (side * math.cos(a) + other * math.sin(a)) * radii[i])
        faces = [
            (i * around + k, i * around + (k + 1) % around, (i + 1) * around + (k + 1) % around, (i + 1) * around + k)
            for i in range(last) for k in range(around)
        ]
        faces += [tuple(range(around))[::-1], tuple(last * around + k for k in range(around))]
        self.add(points, faces, mat, matrix)

    def leaf(self, base, along, up, length, width, mat, fold=0.25):
        """A pointed leaf, folded along its middle."""
        along = Vector(along).normalized()
        across = Vector(up).cross(along)
        across = across.normalized() if across.length > 1e-6 else along.orthogonal().normalized()
        up, base = along.cross(across), Vector(base)
        edge = base + along * length * 0.42 + up * width * fold
        points = (base, edge + across * width / 2, base + along * length - up * length * 0.08, edge - across * width / 2, base + along * length * 0.55)
        self.add(points, ((0, 1, 4), (1, 2, 4), (0, 4, 3), (4, 2, 3)), mat)

    def build(self, name, group=None, matrix=None, bevel=0.0):
        mesh = bpy.data.meshes.new(name)
        mesh.from_pydata(self.points, [], self.faces)
        for mat in self.mats:
            mesh.materials.append(mat)
        mesh.polygons.foreach_set("material_index", self.index)
        mesh.polygons.foreach_set("use_smooth", self.smooth)
        mesh.update()
        obj = bpy.data.objects.new(name, mesh)
        obj.matrix_world = matrix or Matrix.Identity(4)
        if group:
            group.objects.link(obj)
        if bevel:
            edge = obj.modifiers.new("Edge radius", "BEVEL")
            edge.width, edge.segments, edge.limit_method = bevel, 2, "ANGLE"
            edge.angle_limit, edge.harden_normals = math.radians(40), True
        return obj
