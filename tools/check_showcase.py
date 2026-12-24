"""Check the native showcase scene without rendering or saving it.

blender -b --factory-startup --python-exit-code 1 -P tools/check_showcase.py -- --plan examples/avlu.json
"""

import argparse
import json
import math
import sys
from pathlib import Path
from types import SimpleNamespace

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planfilm import blend_showcase_build, blend_showcase_room, blend_tour, blender_scene as studio
from planfilm.building import showcase
from planfilm.camera import blend as camera
from planfilm.camera.tour import validate_tour


def build(plan, *, exploration=False):
    entry = validate_tour(plan)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.frame_end = showcase.FRAMES
    scene.world = bpy.data.worlds.new("Spring daylight")
    model = studio.Model()
    height = blend_showcase_build.build(scene, model, plan, entry)
    before = set(scene.objects)
    blend_showcase_room.furnish(scene, model, plan)
    furniture = [o for o in set(scene.objects) - before if o.type == "MESH"]
    args = SimpleNamespace(
        levels=plan["floors"],
        view="interior",
        cinema=True,
        landscape=True,
        width=960,
        samples=12,
        motion=True,
    )
    blend_tour.lighting(scene, model, args.levels[0], args, presentation=plan)
    if exploration:
        from planfilm.editing.blend import explore as tour_film

        scene.frame_end = tour_film.draw_path(scene, model, plan, args)
    else:
        camera.draw_path(scene, plan, entry, height)
    return scene, furniture


def check_roof(scene):
    panels = {
        o: o.data.shape_keys.key_blocks["Retracted"]
        for o in scene.objects
        if o.type == "MESH" and o.data.shape_keys and "Retracted" in o.data.shape_keys.key_blocks
    }
    roof = [o for o in panels if o.active_material.name in {"slate", "marble"}]
    scene.frame_set(showcase.FLOORS_END)
    if not roof or any(not o.hide_render for o in roof):
        raise AssertionError("Missing roof panels or premature roof reveal")

    # Measure the visible footprint from unmodified local vertices, independent
    # of camera movement. Both finishes cover the same area in plan.
    def area(obj):
        xs, ys, _ = zip(*(v.co for v in obj.data.vertices))
        return (max(xs) - min(xs)) * (max(ys) - min(ys))

    areas = {o: area(o) for o in roof}
    total = sum(areas.values())
    last = peak = 0.0
    for frame in range(showcase.FLOORS_END + 1, showcase.ROOF_END + 1):
        scene.frame_set(frame)
        current = (
            sum(a * (1 - panels[o].value) for o, a in areas.items() if not o.hide_render) / total
        )
        delta = current - last
        if not -1e-5 <= delta <= 0.06001:
            raise AssertionError(f"Roof coverage changed by {delta:.2%} at frame {frame}")
        peak = max(peak, delta)
        last = current
    print(f"Peak roof coverage change per frame: {peak:.3%}")
    for obj, key in panels.items():
        if obj.hide_render or abs(key.value) > 1e-5:
            raise AssertionError(f"Unfinished panel at frame {scene.frame_current}: {obj.name}")


def check_furniture(scene, furniture, plan):
    scene.frame_set(showcase.ROOF_END)
    # Each group animates a translation from the mesh's original plan position.
    targets = {o: o.location.copy() for o in furniture}
    motion = showcase.placements(plan)
    if not motion or not set(motion).issubset({o["item_id"] for o in furniture}):
        raise AssertionError("Expected a furnished example with movable groups")
    for frame in (showcase.ROOF_END, showcase.ENTRY_END + 1, 450, showcase.SETTLE_END, 529, 600):
        scene.frame_set(frame)
        for obj, target in targets.items():
            matrix = obj.matrix_world
            if obj.hide_render or any(abs(s - 1) > 0.001 for s in matrix.to_scale()):
                raise AssertionError(f"Hidden or scaled furniture at frame {frame}: {obj.name}")
            if frame >= showcase.SETTLE_END and (matrix.translation - target).length > 0.001:
                raise AssertionError(f"Furniture off target at frame {frame}: {obj.name}")
        for index, (start, _, dx, dy) in motion.items():
            root = scene.objects[f"Placement | {index}"]
            if frame <= start and (root.location - Vector((dx, -dy, 0))).length > 0.001:
                raise AssertionError(f"Incorrect initial offset at frame {frame}: {root.name}")


def check_garden(scene):
    """The neutral drafting sheet must cover the lawn until trees appear."""
    sheet = scene.objects["Blueprint | Paper"]
    fade = sheet.active_material.node_tree.nodes["Garden reveal"].inputs[0]
    previous = 0.0
    for frame in range(showcase.FLOORS_END - 14, showcase.GARDEN_END - 43):
        scene.frame_set(frame)
        if abs(sheet.location.x) + abs(sheet.location.y) > 1e-5:
            raise AssertionError(f"Paper slid sideways at frame {frame}")
        if frame <= showcase.ROOF_END and (sheet.hide_render or fade.default_value > 1e-6):
            raise AssertionError(f"Lawn visible during roof assembly at frame {frame}")
        value = 1.0 if sheet.hide_render else fade.default_value
        if not -1e-6 <= value - previous <= 0.05:
            raise AssertionError(f"Discontinuous ground transition at frame {frame}")
        previous = value
    if not sheet.hide_render:
        raise AssertionError("Paper still covers the finished garden")


def check_hold(scene):
    cam = scene.camera
    dof = cam.data.dof
    for frame in range(showcase.HOLD_START, showcase.FRAMES + 1):
        scene.frame_set(frame)
        pose = [v for row in cam.matrix_world for v in row]
        pose.extend(
            (cam.data.lens, dof.focus_distance, dof.aperture_fstop, scene.cycles.film_exposure)
        )
        if frame == showcase.HOLD_START:
            reference = pose
        elif any(abs(a - b) > 1e-5 for a, b in zip(pose, reference)):
            raise AssertionError(f"Camera or exposure drift at frame {frame}")


def check_explore(scene, plan):
    from planfilm.camera import explore

    moves = explore.shots(plan)
    cues = explore.events(plan)
    last = cues[-1]["end"]
    if scene.frame_end != last:
        raise AssertionError("Chapter duration does not match Blender")
    camera = scene.camera
    door = scene.objects.get("Entry | hinge")
    west = bpy.data.lights["West light"]
    for shot, event in zip(moves, cues):
        for i in range(shot.frames):
            frame = event["start"] + i
            scene.frame_set(frame)
            eye, target = shot.sample(i / (shot.frames - 1))
            pos = Vector((eye[0], -eye[1], eye[2]))
            aim = Vector((target[0], -target[1], target[2]))
            axis = camera.matrix_world.to_quaternion() @ Vector((0, 0, -1))
            if (camera.matrix_world.translation - pos).length > 0.0002 or axis.dot(
                (aim - pos).normalized()
            ) < 0.9999:
                raise AssertionError(f"Explore camera mismatch at frame {frame}")
            expected = [
                (camera.data.lens, shot.lens),
                (camera.data.dof.focus_distance, (aim - pos).length * 0.93),
                (scene.cycles.film_exposure, shot.exposure),
                (west.energy, shot.sun),
            ]
            if door:
                expected.append(
                    (door.rotation_euler.z, -math.pi / 2 if shot.name == "entrance" else 0)
                )
            if any(abs(a - b) > 0.0002 for a, b in expected):
                raise AssertionError(f"Explore cut state mismatch at frame {frame}")
    print(f"Exploration OK - {len(moves)} chapters, {last} frames")


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Run this check in a fresh background Blender process")
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--explore", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    scene, furniture = build(plan, exploration=args.explore)
    if args.explore:
        check_explore(scene, plan)
    else:
        check_roof(scene)
        check_garden(scene)
        check_furniture(scene, furniture, plan)
        check_hold(scene)
        print(
            f"Showcase OK — roof, garden, {len(furniture)} furniture meshes, 72-frame camera hold"
        )
