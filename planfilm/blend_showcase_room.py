"""Furnish the villa at world scale, then settle separate groups along the floor."""

from collections import defaultdict

import bpy

from planfilm import blender_scene as studio
from planfilm.building.showcase import SETTLE_END, placements
from planfilm.furniture import trim


def _cushions(meshes, start, end):
    """Give the fabric and its sewn edge the same small inertial settling motion."""
    cushions = {tuple(o.location) for o in meshes if o.name.startswith("Scatter cushion")}
    for obj in meshes:
        if (
            not obj.name.startswith(("Scatter cushion", "Welt"))
            or tuple(obj.location) not in cushions
        ):
            continue
        z = obj.location.z
        for frame, lift in (
            (start, 0),
            (end - 5, 0.018),
            (end, -0.004),
            (end + 3, 0.003),
            (end + 7, 0),
        ):
            obj.location.z = z + lift
            obj.keyframe_insert(data_path="location", index=2, frame=min(frame, SETTLE_END))


def _arrive(model, plan, index, meshes):
    """Staged opening: lower one piece into its room before the roof edge passes it."""
    from planfilm.building import staging
    from planfilm.blend_showcase_build import _Sweep

    items = plan["floors"][0]["items"]
    # What lies on a piece follows it down.
    under = items[index].get("on")
    index, late = (index, 0) if under is None else (under, 4)
    x, y, w, d = items[index]["rect"]
    roof = _Sweep(plan["floors"], 0)
    first, last = staging.timeline(1)["furniture"]
    start = min(last - 10, max(first, min(last - 10, roof.arrival(y + d / 2) - 14) + index % 3) + late)
    root = bpy.data.objects.new(f"Arrival | {index}", None)
    model.group.objects.link(root)
    root.location = (x + w / 2, -y - d / 2, 0)
    from mathutils import Matrix

    for obj in meshes:
        if obj.parent is None and obj.get("decor") not in trim.FIXED:
            obj.parent = root
            obj.matrix_parent_inverse = Matrix.Translation(root.location).inverted()
        obj.hide_render = True
        obj.keyframe_insert(data_path="hide_render", frame=start - 1)
        obj.hide_render = False
        obj.keyframe_insert(data_path="hide_render", frame=start)
    for frame in range(start, start + 11):
        t = (frame - start) / 10
        drop = (1 - t) ** 3
        root.location.z = 0.9 * drop
        root.keyframe_insert(data_path="location", index=2, frame=frame)
        root.scale = (1 - 0.25 * drop,) * 3
        root.keyframe_insert(data_path="scale", frame=frame)


def furnish(scene, model, plan, staged=False):
    """Furnish the ground floor. ``staged`` brings every piece in before the roof."""
    ground = plan["floors"][0]
    before = set(scene.objects)
    studio.furnish(model, ground)
    parts = defaultdict(list)
    for obj in set(scene.objects) - before:
        parts[obj["item_id"]].append(obj)
    motion = placements(plan)
    model.collection("14 | Living room")
    from planfilm.building import staging

    early = staged and len(plan["floors"]) == 1
    reveal = staging.furnished(len(plan["floors"])) if staged and not early else staging.reveal(plan)
    for i, meshes in sorted(parts.items()):
        if early:
            # Living-room pieces too: the room is furnished before the roof closes.
            _arrive(model, plan, i, meshes)
            continue
        for obj in meshes:
            obj.hide_render = True
            obj.keyframe_insert(data_path="hide_render", frame=reveal - 1)
            obj.hide_render = False
            obj.keyframe_insert(data_path="hide_render", frame=reveal)
        if i not in motion:
            continue
        start, end, dx, dy = motion[i]
        root = bpy.data.objects.new(f"Placement | {i}", None)
        model.group.objects.link(root)
        for obj in meshes:
            if obj.get("decor") not in trim.FIXED:
                obj.parent = root
        for frame in range(start, end + 1):
            t = (frame - start) / (end - start)
            offset = 1 - t**3 * (10 - 15 * t + 6 * t**2)
            root.location = (dx * offset, -dy * offset, 0)
            root.keyframe_insert(data_path="location", frame=frame)
        if ground["items"][i]["kind"] == "sofa":
            _cushions(meshes, start, end)
