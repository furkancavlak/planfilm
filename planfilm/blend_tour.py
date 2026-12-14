"""PlanFilm's native, uncut 15-second building tour. Run in Blender."""

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import blend_assembly
import blend_blueprint
import blend_estate
import blend_facade
import blend_motion
import blender_scene as studio
from tour import validate_tour


def ease(t, start, stop):
    u = max(0, min(1, (t - start) / (stop - start)))
    return u * u * (3 - 2 * u)


def key(obj, field, value, t):
    setattr(obj, field, value)
    obj.keyframe_insert(data_path=field, frame=t)


def group(scene, objects, name, start, end, base=0, slide=0):
    """Parent a storey or reveal without modifying the mesh or the shader coordinates."""
    root = bpy.data.objects.new(name, None)
    scene.collection.objects.link(root)
    for obj in objects:
        obj.parent = root
        if start > 1:
            key(obj, "hide_render", True, start - 1)
            key(obj, "hide_render", False, start)
    for t in range(start, end + 1):
        u = ease(t, start, end)
        key(root, "location", (0, 0, base + slide * (1 - u)), t)
        if not slide:
            key(root, "scale", (1, 1, max(0.0001, u)), t)
    return root


def assemble(scene, model, plan, entry):
    levels = plan["floors"]
    ground = levels[0]
    opening = ground["openings"][plan["tour"]["entry"]]
    sheet, *ink = blend_blueprint.build(model, ground, opening)
    for obj in [sheet, *ink]:
        for t, z in [(49, 0), (57, -0.24)]:
            key(obj, "location", (0, 0, z), t)
    # Withdraw the drafting sheet from the front edge towards the garden.
    bottom = min(v.co.y for v in sheet.data.vertices)
    ys = [value for r in ground["rooms"] for x, y, w, d in [r["rect"]] for value in (y, y + d)]
    for t, y in [(102, 0), (103, -max(ys) - 20 - bottom), (146, -min(ys) + 60 - bottom)]:
        key(sheet, "location", (0, y, -0.24), t)
    for obj in [sheet, *ink]:
        last = 148 if obj == sheet else 58
        key(obj, "hide_render", False, last)
        key(obj, "hide_render", True, last + 1)
    base = 0
    for n, level in enumerate(levels):
        start = 46 + round(n * 74 / len(levels))
        end = 46 + round((n + 1) * 74 / len(levels))
        top = n == len(levels) - 1
        before = set(scene.objects)
        if not n:
            studio.blend_stairs.build(model, level, studio.frame)
        else:
            holes = [r["rect"] for r in level["rooms"] if r["kind"] == "stairs"]
            model.floors(level, holes)
        model.walls(level, "interior")
        parts = set(scene.objects) - before
        panes = {
            p
            for p in parts
            if p.active_material and p.active_material.name in {"glass", "drapery", "brass"}
        }
        structure = group(scene, parts - panes, f"Level {n + 1}", start, end, base)
        group(scene, panes, f"Windows {n + 1}", end, end + 15, base, -0.12)
        if not n:
            model.floors(level, [])
            if opening["kind"] == "door":
                path = plan["tour"]["path"]
                length = sum(math.dist(a, b) for a, b in zip(path, path[1:]))
                # Limit the opening time using an upper bound on the approach speed.
                clearance = path[0][1] - entry[1]
                opened = min(245, 238 + int(max(0, clearance - 0.3) / (3 * length / 122)))
                blend_facade.leaf(model, entry, structure, opened)
        before = set(scene.objects)
        blend_facade.cornice(model, level, top)
        blend_facade.accents(model, level)
        if not n:
            blend_facade.hall(model, level, entry)
        blend_facade.portal(model, level, entry, top)
        group(scene, set(scene.objects) - before, f"Eaves {n + 1}", end, end + 15, base, 0.32)
        if n:
            before = set(scene.objects)
            studio.furnish(model, level)
            group(scene, set(scene.objects) - before, f"Upstairs {n}", end + 1, end + 20, base)
        elif not top:
            before = set(scene.objects)
            blend_facade.posts(model, ground, levels[1], entry)
            group(scene, set(scene.objects) - before, "Terrace posts", start, end)
        base += level["height"]
    before = set(scene.objects)
    blend_estate.exterior(model, levels, entry)
    garden = set(scene.objects) - before
    soil = {p for p in garden if p.type == "MESH" and p.active_material.name == "estate_lawn"}
    trees = {p for p in garden if p.type == "EMPTY"}
    for i, tree in enumerate(sorted(trees, key=lambda e: e.name)):
        for t in range(115, 157):
            scale = max(0.0001, ease(t, 115 + i * 5, 146 + i * 5))
            key(tree, "scale", (scale,) * 3, t)
    group(scene, {p for p in garden - soil - trees if not p.parent}, "Garden", 108, 149, 0, -1.08)
    model.collection("11 | Foundations")
    # Ground formation below the wall footings.
    for room in ground["rooms"]:
        x, y, w, d = room["rect"]
        model.box(x + w / 2, -y - d / 2, -0.48, w, d, 0.302, "base")
    before = set(scene.objects)
    studio.furnish(model, ground)
    parts = defaultdict(list)
    for p in set(scene.objects) - before:
        parts[p["item_id"]].append(p)
    model.collection("10 | Move in")
    for index, meshes in parts.items():
        item = ground["items"][index]
        x, y, w, d = item["rect"]
        a, b = x + w / 2, y + d / 2
        kind = item["kind"]
        living = any(
            r["kind"] == "living" and u <= a <= u + rw and v <= b <= v + rd
            for r in ground["rooms"]
            for u, v, rw, rd in [r["rect"]]
        )
        delay = {"rug": 0, "sofa": 7, "chair": 13, "tv": 14, "coffee": 17, "plant": 21}.get(kind, 9)
        start = (291 if living else 134) + delay + index % 4
        blend_assembly._rig(model.group, f"{index} | {kind}", meshes, (a, -b, 0), start, 16)
    return base


def lighting(scene, model, ground, args):
    studio.cycles_materials(model)
    before = set(scene.objects)
    studio.setup(scene, model, ground, args, [])
    for obj in set(scene.objects) - before:
        if obj.type != "CAMERA" and obj.name != "Afternoon":
            if obj.name != "Sun filter" and len(args.levels) > 1:
                obj.location.z -= 0.183
            roof_frame = 46 + round(74 / len(args.levels))
            key(obj, "hide_render", True, roof_frame - 1)
            key(obj, "hide_render", False, roof_frame)
    sun = bpy.data.lights.new("West light", "SUN")
    sun.color = (1, 0.8, 0.58)
    sun.angle = 0.038
    obj = bpy.data.objects.new(sun.name, sun)
    scene.collection.objects.link(obj)
    studio.look(obj, (-8, -6, 6), (0, 0, 0))
    for t, power in ((168, 5.4), (224, 0.0)):
        key(sun, "energy", power, t)
    for t, strength in ((39, 0.85), (78, 0.28), (183, 0.28), (239, 0.97), (262, 1.0)):
        key(scene.cycles, "film_exposure", strength, t)


def draw_path(scene, plan, entry, height):
    cam = scene.camera
    cam.data.clip_start = 0.035
    cam.data.clip_end = 350
    ground = plan["floors"][0]
    tour = plan["tour"]
    bounds = [
        (x, y)
        for r in ground["rooms"]
        for u, v, w, d in [r["rect"]]
        for x, y in ((u, v), (u + w, v + d))
    ]
    xs, ys = zip(*bounds)
    cx = (min(xs) + max(xs)) / 2
    cy = (min(ys) + max(ys)) / 2
    span = max(max(xs) - min(xs) + 3.4, (max(ys) - min(ys) + 3) * 16 / 9)
    x, y, _, _ = entry
    path = [Vector((u, -v, z)) for u, v, z in tour["path"]]
    target = tour.get("target", ground.get("camera", {}).get("target", [cx, cy, 1.18]))
    final = Vector((target[0], -target[1], target[2]))
    lengths = [0.0]
    for a, b in zip(path, path[1:]):
        lengths.append(lengths[-1] + (b - a).length)

    def position(t):
        s = min(1, max(0, (t - 238) / 122))
        distance = lengths[-1] * (1 - (1 - s) ** 3)
        for i, point in enumerate(path[1:]):
            if distance <= lengths[i + 1] and lengths[i + 1] > lengths[i]:
                return path[i].lerp(point, (distance - lengths[i]) / (lengths[i + 1] - lengths[i]))
        return path[-1]

    # A measured overhead start, then an oblique view and a centered approach.
    # The final segment follows the validated polyline in plan coordinates.
    for t in range(1, 361):
        pitch = math.radians(0.01 + 52 * ease(t, 34, 129) + 35 * ease(t, 123, 190))
        yaw = math.radians(-31 * ease(t, 32, 119) * (1 - ease(t, 127, 188)))
        orient = Vector(
            (math.sin(yaw) * math.sin(pitch), -math.cos(yaw) * math.sin(pitch), math.cos(pitch))
        )
        lens = 36 - 6 * ease(t, 46, 155) - 9 * ease(t, 182, 253) + 1 * ease(t, 300, 360)
        subject = Vector((cx - 0.38, -cy + 0.48, 0)).lerp(
            Vector((cx, -cy, height * 0.44 - 0.62 * ease(t, 130, 163))), ease(t, 35, 134)
        )
        subject = subject.lerp(Vector((x, -y, 1.49)), ease(t, 163, 216))
        distance = (
            span
            * (1.11 - 0.103 * ease(t, 1, 47) + 0.21 * ease(t, 50, 102) + 0.023 * ease(t, 135, 174))
            * lens
            / 36
        )
        eye = subject + orient * distance
        start = path[0]
        velocity = (path[1] - start).normalized() * (lengths[-1] * 3 / 122)
        arrival = start + Vector((0, velocity.y, velocity.z)) * (t - 238)
        eye = eye.lerp(arrival, ease(t, 172, 238)) if t < 238 else position(t)
        if t > 218:
            front = Vector((0, 1, -0.035))
            face = (final - eye).normalized() if (final - eye).length > 0.001 else front
            gaze = front.slerp(face, ease(t, 244, 296), face)
            subject = subject.lerp(eye + gaze * max(2, (final - eye).length), ease(t, 218, 238))
        studio.look(cam, eye, subject)
        cam.keyframe_insert(data_path="location", frame=t)
        cam.keyframe_insert(data_path="rotation_euler", frame=t)
        key(cam.data, "lens", lens, t)
        cam.data.dof.focus_distance = max(0.6, (subject - eye).length * 0.86)
        cam.data.keyframe_insert(data_path="dof.focus_distance", frame=t)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument(
        "--dusk", action="store_true", help="Twilight exterior lighting for frame studies"
    )
    parser.add_argument("--frames", help="Comma-separated frame numbers for lighting tests")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if args.dusk and not args.frames:
        parser.error("--dusk requires --frames")
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    entry = validate_tour(plan)
    args.levels = plan["floors"]
    args.view = "interior"
    args.cinema = True
    args.motion = args.out
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Autumn")
    model = studio.Model()
    height = assemble(scene, model, plan, entry)
    lighting(scene, model, plan["floors"][0], args)
    if args.dusk:
        from blend_dusk import dusk

        dusk(scene, model, plan["floors"], entry)
    draw_path(scene, plan, entry, height)
    scene.frame_set(1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    scene.render.use_persistent_data = True
    scene.render.resolution_y = round(args.width * 9 / 32) * 2
    scene.cycles.adaptive_min_samples = min(args.samples, 8)
    # Retain the thin dimension and furniture lines while looking down at the plan.
    for t, denoise in [(1, False), (46, True)]:
        key(scene.cycles, "use_denoising", denoise, t)
    if args.samples <= 16:
        scene.cycles.adaptive_threshold = 0.042
    if args.frames:
        for frame in map(int, args.frames.split(",")):
            scene.frame_set(frame)
            scene.render.filepath = str(args.out.resolve().with_suffix(f".{frame:03}.png"))
            bpy.ops.render.render(write_still=True)
    else:
        blend_motion.configure_movie(scene, args, 360)
        bpy.ops.render.render(animation=True)


if __name__ == "__main__":
    main()
