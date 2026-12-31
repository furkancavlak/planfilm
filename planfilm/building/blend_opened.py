"""Lift the roof and the upper storeys of the finished house, see ``opened``. Runs inside Blender."""

from mathutils import Matrix, Vector

from . import opened

WALLS = {"wall", "cap", "trim"}
ROUND = 2.4  # metres round the walls that eaves, canopies and lamps may reach


class Lids:
    """The objects of every lid of one finished house, found the first time it opens."""

    def __init__(self, scene, plan):
        self.scene, self.levels = scene, plan["floors"]
        self.found, self.moved = None, False

    def show(self, heights):
        """Put every lid so far above its place; an empty list closes the house."""
        if not heights and not self.moved:
            return
        if self.found is None:
            self.found = self._find()
        for obj, number, turn in self.found:
            high = heights[number - 1] if heights else 0.0
            obj.delta_location = turn @ Vector((0, 0, high))
        self.moved = bool(heights)

    def _find(self):
        rects = [r["rect"] for level in self.levels for r in level["rooms"]]
        left, right = min(r[0] for r in rects) - ROUND, max(r[0] + r[2] for r in rects) + ROUND
        low, high = -max(r[1] + r[3] for r in rects) - ROUND, -min(r[1] for r in rects) + ROUND
        tops, total = [], 0.0
        for level in self.levels:
            total += level["height"]
            tops.append(total)
        numbers = {}

        def number(obj):
            if obj in numbers:
                return numbers[obj]
            children = [number(child) for child in obj.children]
            place = obj.matrix_world.translation
            if "planfilm_storey" in obj:
                found = obj["planfilm_storey"]
            elif obj.type == "EMPTY" and obj.instance_type != "COLLECTION":
                # A group moves as one only when all of it belongs to one lid.
                found = children[0] if children and len(set(children)) == 1 else 0
            elif obj.type in ("LIGHT", "EMPTY"):
                inside = left <= place.x <= right and low <= place.y <= high
                found = opened.lid(place.z, place.z, tops) if inside else 0
            elif obj.type not in ("MESH", "CURVE", "FONT"):
                found = 0
            else:
                box = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
                xs, ys, zs = zip(*box)
                inside = left <= min(xs) and max(xs) <= right and low <= min(ys) and max(ys) <= high
                walls = obj.active_material is not None and obj.active_material.name in WALLS
                found = opened.lid(min(zs), max(zs), tops, walls, hanging=max(xs) - min(xs) < 2.5) if inside else 0
            numbers[obj] = found
            return found

        out = []
        for obj in self.scene.objects:
            k = number(obj)
            if not k:
                continue
            above = obj.parent
            while above is not None and not number(above):
                above = above.parent
            if above is None:
                turn = obj.parent.matrix_world.to_3x3().inverted_safe() if obj.parent else Matrix.Identity(3)
                out.append((obj, k, turn))
        return out
