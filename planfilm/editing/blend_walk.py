"""Bake the architectural build and the walk as one uninterrupted Cycles camera."""

import math

import bpy

from planfilm import blend_explore_bath, blend_explore_study
from planfilm.building import showcase
from planfilm.camera import walk
from planfilm.lighting import blend as lighting


def _landing(model, levels):
    """Hang an original print on a solid return wall opposite a switchback landing."""
    if len(levels) < 2:
        return
    from planfilm.building.blend import blend_stairs
    from planfilm.blender_scene import frame

    ground, upper = levels[:2]
    flights = [it for it in ground["items"] if it["kind"] == "stairs"]
    for a in flights:
        if a.get("rotation", 0) != 180 or not any(blend_stairs.paired(a, b) for b in flights):
            continue
        x, y, _, depth = a["rect"]
        center = y + depth - min(0.96, depth * 0.32) / 2
        for room in upper["rooms"]:
            left, rear, w, d = room["rect"]
            if room["kind"] != "stairs" or not (
                left < x < left + w and rear + 0.5 < center < rear + d - 0.5
            ):
                continue
            for i, wall in enumerate(ground["walls"]):
                u, start, v, end, t = wall
                if u != v or abs(left - u) > 0.02 or wall not in upper["walls"]:
                    continue
                if min(start, end) > center - 0.5 or max(start, end) < center + 0.5:
                    continue
                if any(
                    j in level.get("parapets", []) or any(o["wall"] == j for o in level["openings"])
                    for level, j in ((ground, i), (upper, upper["walls"].index(wall)))
                ):
                    continue
                old_group, old_datum = model.group, model.datum
                try:
                    model.collection("17 | Landing")
                    model.datum = frame(
                        u + t / 2 + 0.012, -center, ground["height"] / 2 + 0.69, math.pi / 2
                    )
                    blend_explore_study._print(model, 0.76, -1)
                finally:
                    model.group, model.datum = old_group, old_datum
                return


def _reveal(scene, model, plan, args):
    # The upper lights, bath and desk dressing are local to the finished house.
    # Keep them off the paper and out of the rising walls.
    scene.frame_set(showcase.FRAMES)
    before = set(scene.objects)
    lighting.downlights(scene, model, plan, args)
    blend_explore_bath.setup(model, plan)
    blend_explore_study.setup(model, plan)
    _landing(model, plan["floors"])
    for obj in set(scene.objects) - before:
        obj.hide_render = True
        obj.keyframe_insert(data_path="hide_render", frame=showcase.ROOF_END - 1)
        obj.hide_render = False
        obj.keyframe_insert(data_path="hide_render", frame=showcase.ROOF_END)
    # Tub replacements can have a visibility track from the construction phase.
    for obj in before:
        if obj.get("item_id") is not None and obj.hide_render and obj.animation_data:
            obj.animation_data_clear()
            obj.hide_render = True


def _key(target, field, value, frame):
    setattr(target, field, value)
    target.keyframe_insert(data_path=field, frame=frame)


def draw_path(scene, model, plan, args):
    _reveal(scene, model, plan, args)
    door = scene.objects.get("Entry | hinge")
    if door:
        door.animation_data_clear()
        for t in range(57):
            u = t / 56
            door.rotation_euler.z = -0.5 * math.pi * u * u * (3 - 2 * u)
            door.keyframe_insert(data_path="rotation_euler", index=2, frame=422 + t)
    camera = scene.camera
    lens = camera.data
    lens.dof.use_dof = True
    lens.clip_start = 0.035
    lens.clip_end = 350
    # Keep the original daylight for the drawing and the roof reveal.
    west = bpy.data.lights["West light"]
    west.animation_data_clear()
    _key(west, "energy", 7.35, 1)
    ref = iter(
        walk.showcase_camera.camera_path(
            plan, walk.tour.validate_tour(plan), sum(f["height"] for f in plan["floors"])
        )
    )
    for frame, p in enumerate(walk.poses(plan), 1):
        x, y, z = p.eye
        _key(camera, "location", (x, -y, z), frame)
        _key(camera, "rotation_euler", (math.radians(90 + p.pitch), 0, -math.radians(p.yaw)), frame)
        _key(lens, "lens", p.lens, frame)
        _key(lens.dof, "focus_distance", p.focus, frame)
        if frame <= showcase.GARDEN_END:
            _key(lens.dof, "aperture_fstop", next(ref).aperture, frame)
        if frame >= showcase.GARDEN_END:
            _key(scene.cycles, "film_exposure", p.exposure, frame)
            _key(west, "energy", p.west, frame)
    return frame
