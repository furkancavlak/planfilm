"""Optional six-second illustration of a storey assembling in native 3D."""

import json
from collections import defaultdict

import bpy
from mathutils import Matrix, Vector


def _rig(group, label, objects, pivot, start, duration, vertical=False, lift=0.0):
    """Animate one parent about its footprint. Mesh transforms and UVs are untouched."""
    if not objects:
        return
    parent = bpy.data.objects.new(label, None)
    group.objects.link(parent)
    parent.empty_display_size = 0.1
    pivot = Vector(pivot)
    inverse = Matrix.Translation(-pivot)
    for part in objects:
        part.parent = parent
        part.matrix_parent_inverse = inverse
    # The first pose is below the floor. A tiny nonzero scale keeps transforms invertible.
    # Explicit samples keep easing consistent across Blender action / F-curve versions.
    for frame in range(start, start + duration + 1):
        t = (frame - start) / duration
        ease = t * t * t * (10 - 15 * t + 6 * t * t)
        factor = 0.00001 + 0.99999 * ease
        if vertical:
            scale = (1, 1, factor)
            dz = -0.012 * (1 - ease)
        else:
            scale = (factor,) * 3
            dz = -0.003 * (1 - ease) + lift * 16 * t * t * (1 - t) * (1 - t)
        parent.scale = scale
        parent.location = pivot + Vector((0, 0, dz))
        parent.keyframe_insert(data_path="scale", frame=frame)
        parent.keyframe_insert(data_path="location", index=2, frame=frame)


def _room_order(level):
    """Combine split rectangles for the same room, then sort by area-weighted centre."""
    centres = defaultdict(lambda: [0, 0, 0])
    cells = []
    for room in level["rooms"]:
        x, y, w, d = room["rect"]
        key = room["kind"], room["name"]
        area = w * d
        acc = centres[key]
        acc[0] += (x + w / 2) * area
        acc[1] += (y + d / 2) * area
        acc[2] += area
        cells.append((key, x, y, x + w, y + d))
    points = {}
    for index, item in enumerate(level.get("items", [])):
        if item["kind"] == "stairs":
            continue
        x, y, w, d = item["rect"]
        cx, cy = x + w / 2, y + d / 2
        room = next((key for key, u, v, p, q in cells if u <= cx <= p and v <= cy <= q), None)
        if room is None:
            points[index] = (cx, cy)
        else:
            u, v, total = centres[room]
            points[index] = (u / total, v / total)
    ranks = {p: i for i, p in enumerate(sorted(set(points.values())))}
    return {idx: ranks[p] / max(1, len(ranks) - 1) for idx, p in points.items()}


def stage(scene, args):
    """Fit-out starts after the stair rise and finishes by frame 113 of 144."""
    if scene.camera.data.type != "ORTHO":
        raise ValueError("Assembly requires an orthographic view")
    levels = json.loads(args.plan.read_text(encoding="utf-8-sig"))["floors"]
    level = levels[args.floor]
    group = bpy.data.collections.new("06 | Assembly")
    scene.collection.children.link(group)
    structure = []
    stairs = []
    furniture = defaultdict(list)
    for obj in scene.objects:
        if obj.type != "MESH":
            continue
        collection = obj.users_collection[0].name
        material = obj.active_material.name if obj.active_material else ""
        if collection.startswith("02 |"):
            if material != "base":
                structure.append(obj)
        elif collection.startswith("00 |"):
            # Leave the lower slab and the lining of the upper stairwell intact.
            if args.floor and (
                material == "wall" or obj.location.z < -levels[args.floor - 1]["height"]
            ):
                continue
            stairs.append(obj)
        elif collection.startswith("03 |"):
            furniture[int(obj["item_id"])].append(obj)
    # Structure and joinery rise as one. No independent floating windows.
    _rig(group, "01 | Walls & openings", structure, (0, 0, 0), 6, 34, vertical=True)
    base = -levels[args.floor - 1]["height"] if args.floor else 0
    _rig(group, "02 | Stairs", stairs, (0, 0, base), 36, 20, vertical=True)
    order = _room_order(level)
    for index, objects in furniture.items():
        item = level["items"][index]
        x, y, w, d = item["rect"]
        kind = item["kind"]
        phase = order[index]
        delay = {"rug": 0, "chair": 5, "coffee": 5, "plant": 7}.get(kind, 3)
        start = 52 + round(39 * phase) + delay
        # Rugs open flush before feet make contact; loose fixtures settle last.
        lift = 0 if kind == "rug" else min(0.102, 0.091 * min(w, d))
        duration = 10 if kind == "rug" else 15
        _rig(
            group,
            f"03 | {index:03d} {kind}",
            objects,
            (x + w / 2, -y - d / 2, 0),
            start,
            duration,
            lift=lift,
        )
