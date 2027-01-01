"""Native Blender tours, a short exterior arc and an extended architectural film."""

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planfilm import blend_assembly, blender_scene as studio, film_style
from planfilm.building import showcase, staging
from planfilm.building.blend import blend_blueprint, blend_facade
from planfilm.camera import blend as camera
from planfilm.camera.tour import validate_tour
from planfilm.editing import blend as editing
from planfilm.landscape import explore_site, site_layout
from planfilm.landscape.blend import blend_estate, blend_landscape
from planfilm.shared.orient import canonical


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


def assemble(scene, model, plan, entry, *, dusk=False):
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
        blend_facade.cornice(model, level, top, None if top else levels[n + 1], base)
        blend_facade.accents(model, level, None if n else entry)
        if not n:
            blend_facade.hall(model, level, entry)
        blend_facade.portal(model, level, entry, top)
        group(scene, set(scene.objects) - before, f"Eaves {n + 1}", end, end + 15, base, 0.32)
        if n:
            before = set(scene.objects)
            studio.furnish(model, level)
            studio.blend_stairs.guard(model, level)
            group(scene, set(scene.objects) - before, f"Upstairs {n}", end + 1, end + 20, base)
        elif not top:
            before = set(scene.objects)
            blend_facade.posts(model, ground, levels[1], entry)
            group(scene, set(scene.objects) - before, "Terrace posts", start, end)
        base += level["height"]
    before = set(scene.objects)
    blend_estate.exterior(model, levels, entry, pool=explore_site.wants_pool(plan))
    garden = set(scene.objects) - before
    soil = {p for p in garden if p.type == "MESH" and p.active_material.name == "estate_lawn"}
    trees = {p for p in garden if p.type == "EMPTY"}
    for i, tree in enumerate(sorted(trees, key=lambda e: e.name)):
        for t in range(115, 157):
            scale = max(0.0001, ease(t, 115 + i * 5, 146 + i * 5))
            key(tree, "scale", (scale,) * 3, t)
    group(scene, {p for p in garden - soil - trees if not p.parent}, "Garden", 108, 149, 0, -1.08)
    blend_landscape.surround(model, levels, dusk=dusk)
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


def lighting(scene, model, ground, args, *, presentation=None):
    if presentation is not None:
        from planfilm.blend_showcase_build import reveal_ceiling

    studio.cycles_materials(model)
    before = set(scene.objects)
    studio.setup(scene, model, ground, args, [])
    for obj in set(scene.objects) - before:
        if obj.type == "LIGHT" and obj.data.type == "AREA":
            # Ceiling fill simulates bounced light. Keep its disk out of the glass.
            obj.visible_glossy = False
        if obj.type != "CAMERA" and obj.name != "Afternoon":
            if obj.name != "Sun filter" and len(args.levels) > 1:
                obj.location.z -= 0.183
            if presentation is not None:
                reveal_ceiling(scene, obj, presentation)
                continue
            roof_frame = 46 + round(74 / len(args.levels))
            key(obj, "hide_render", True, roof_frame - 1)
            key(obj, "hide_render", False, roof_frame)
    sun = bpy.data.lights.new("West light", "SUN")
    sun.color = (1, 0.84, 0.66)
    sun.angle = 0.028
    obj = bpy.data.objects.new(sun.name, sun)
    scene.collection.objects.link(obj)
    studio.look(obj, (-8, -7, 8.9), (0, 0, 0))
    if presentation is not None:
        for t, power in ((305, 7.35), (371, 0.0)):
            key(sun, "energy", power, t)
        # Staged: the paper dissolves onto the grass plot right after the plan, so the
        # exposure comes down with it to an outdoor value (the dark lawn needs a little
        # more than the grey paper did) and reaches the classic value at frame 96.
        plot = ((showcase.PLAN_END + 14, 0.42),) if args.staged else ()
        for t, strength in (
            (showcase.PLAN_END - 4, 0.85),
            *plot,
            (96, 0.21),
            (showcase.ROOF_END, 0.255),
            (320, 0.255),
            (355, 0.38),
            (383, 0.74),
            (403, 1.0),
            (showcase.ENTRY_END, 1.1),
        ):
            key(scene.cycles, "film_exposure", strength, t)
        return
    for t, power in ((168, 7.35), (224, 0.0)):
        key(sun, "energy", power, t)
    for t, strength in (
        (39, 0.85),
        (78, 0.21),
        (143, 0.255),
        (183, 0.255),
        (239, 1.00),
        (279, 1.1),
    ):
        key(scene.cycles, "film_exposure", strength, t)


def draw_path(scene, plan, entry, height):
    cam = scene.camera
    cam.data.clip_start = 0.035
    cam.data.clip_end = 350
    ground = plan["floors"][0]
    tour = plan["tour"]
    site = site_layout.bounds([ground])
    left, rear, right, front = site
    cx = (left + right) / 2
    cy = (rear + front) / 2
    span = site_layout.camera_span(site)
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


def exterior_path(scene, plan, height):
    """Five seconds around the completed house. Use the settled, fully furnished scene."""
    site = site_layout.bounds(plan["floors"])
    cam = scene.camera
    cam.data.clip_end = 350
    cam.data.clip_start = 0.035
    scene.frame_set(360)
    # Hold daylight, planted geometry and a closed entrance beyond the assembly keys.
    key(scene.cycles, "film_exposure", 0.255, 361)
    west = next(o for o in scene.objects if o.name == "West light")
    if west.data.animation_data:
        key(west.data, "energy", 7.35, 361)
    door = scene.objects.get("Entry | hinge")
    if door:
        key(door, "rotation_euler", (0, 0, 0), 361)
    for frame in range(361, 481):
        t = (frame - 361) / 119
        u = 0.64 * t + 0.36 * ease(t, 0, 1)
        (a, b, c), (x, y, z), lens = site_layout.garden_camera(site, height, u)
        focus, eye = Vector((x, -y, z)), Vector((a, -b, c))
        studio.look(cam, eye, focus)
        cam.keyframe_insert(data_path="location", frame=frame)
        cam.keyframe_insert(data_path="rotation_euler", frame=frame)
        key(cam.data, "lens", lens, frame)
        key(cam.data.dof, "focus_distance", (eye - focus).length, frame)


def save_blend(path):
    """Keep the film's scene with its textures packed in, so it opens on another computer."""
    path.parent.mkdir(parents=True, exist_ok=True)
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(path.resolve()), compress=True)


def main():
    # The engine reads this script's prints as UTF-8; Blender's Python would otherwise
    # write the code page (cp1252 on Windows runners) or fail on Turkish letters.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument(
        "--dusk", action="store_true", help="Twilight exterior lighting for frame studies"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--exterior", action="store_true", help="Five-second garden camera arc")
    modes.add_argument("--showcase", action="store_true", help="25-second architectural film")
    modes.add_argument("--explore", action="store_true", help="Room-by-room villa walkthrough")
    modes.add_argument("--walk", action="store_true", help="Build and walk in one camera take")
    modes.add_argument(
        "--edit", action="store_true", help="Edited film: separate setups cut together"
    )
    parser.add_argument("--blend", type=Path, help="Also save the film's scene as a .blend")
    parser.add_argument("--frames", help="Comma-separated frame numbers for lighting tests")
    parser.add_argument("--seed", type=int, help="Cycles seed for edited film frame studies")
    parser.add_argument("--work", type=Path, help="Edited film: folder for the setup frames")
    parser.add_argument("--cuts", type=Path, help="Edited film: resolved setup list (JSON)")
    parser.add_argument("--setups", help="Edited film: comma-separated setup numbers to render")
    parser.add_argument(
        "--staged",
        action="store_true",
        help="Staged opening (as plan opening=staged) for frame studies",
    )
    parser.add_argument(
        "--camera",
        choices=[c for c in staging.CAMERAS if c != "auto"],
        help="Staged opening with this camera sequence, for frame studies",
    )
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    if args.seed is not None and not (args.edit and args.frames):
        parser.error("--seed requires --edit and --frames")
    if args.dusk and not (args.frames or args.exterior):
        parser.error("--dusk requires --frames or --exterior")
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    cuts = None
    if args.edit:
        from planfilm.camera import edit

        # Resolved on the uploaded plan (an explicit list is in its coordinates); the
        # setups themselves are in the canonical frame built below.
        if args.cuts:
            cuts = edit.from_json(json.loads(args.cuts.read_text(encoding="utf-8")))
        else:
            cuts = edit.setups(plan)
        if not args.frames and not args.work:
            parser.error("--edit requires --work or --frames")
    for level in plan.get("floors", []) if args.edit else []:
        for line in level.get("laid", []):
            print("PlanFilm: yerleşim", level.get("name", ""), line, flush=True)
    if cuts and plan.get("yard"):
        from planfilm.landscape import yard

        eyes = [eye[:2] for s in cuts if s.outside and s.subject == "exterior" and s.eye0[2] < 2.5 for eye in (s.eye0, s.eye1)]
        for _, line in yard.faults(plan, plan["yard"], eyes):
            print("PlanFilm: yerleşim Bahçe kusur:", line, flush=True)
    # The scene, facade, garden and every camera mode are laid out for a front
    # (+Y) entrance. Build a turned copy for a side or top entrance; the saved
    # plan, its opening indices and the validated route are left untouched.
    plan, _ = canonical(plan)
    entry = validate_tour(plan)
    # The staged opening replaces the plan-to-house build of the showcase, explore and
    # walk films. The short tour and the garden arc keep their own assembly.
    args.staged = args.staged or bool(args.camera) or staging.enabled(plan)
    if args.staged:
        # Study flags act on this in-memory copy only; the plan file is not touched.
        opening = staging.settings(plan)
        plan["opening"] = {
            "build": "staged",
            "camera": args.camera or opening["camera"],
            **({"seed": opening["seed"]} if opening["seed"] is not None else {}),
        }
    if args.staged and not (args.showcase or args.explore or args.walk or args.edit):
        print("PlanFilm: opening=staged applies to --showcase, --explore and --walk only.")
        args.staged = False
    if args.walk:
        from planfilm.camera.walk import validate_walk

        validate_walk(plan)
    args.levels = plan["floors"]
    args.view = "interior"
    args.cinema = True
    args.landscape = True
    args.motion = args.out
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Spring daylight")
    model = studio.Model(plan)
    model.film = args.edit and film_style.enabled(plan)
    if model.film:
        from planfilm.camera import film_shots
        from planfilm.lighting import nightfall

        model.front_tree = film_shots.tree_place(plan, cuts)
        # Lamps of the garden and the neighbours are built, dark, for the closing view.
        model.nightfall = bool(nightfall.shot(plan, cuts))
    model.tour = True
    preset = model.look.get("light")
    if preset and args.dusk:
        # The plan's own time of day wins over the twilight study flag.
        print("PlanFilm: look.light is set; --dusk is ignored.")
        args.dusk = False
    if args.showcase or args.explore or args.walk or args.edit:
        from planfilm import blend_showcase_build, blend_showcase_room

        height = blend_showcase_build.build(scene, model, plan, entry, staged=args.staged, cuts=cuts)
        blend_showcase_room.furnish(scene, model, plan, staged=args.staged)
        lighting(scene, model, plan["floors"][0], args, presentation=plan)
    else:
        height = assemble(scene, model, plan, entry, dusk=args.dusk)
        lighting(scene, model, plan["floors"][0], args)
    if args.dusk:
        from planfilm.lighting.blend import dusk

        dusk(scene, model, plan["floors"], entry)
    end_frame = showcase.FRAMES if args.showcase else 480 if args.exterior else 360
    settle = None
    if args.edit:
        # The look preset settles its low sun on the finished house.
        end_frame = settle = editing.setups.prepare(scene, model, plan, args, cuts)
    elif args.walk:
        end_frame = editing.walk.draw_path(scene, model, plan, args)
    elif args.explore:
        end_frame = editing.explore.draw_path(scene, model, plan, args)
    elif args.exterior:
        exterior_path(scene, plan, height)
    elif args.showcase:
        camera.draw_path(scene, plan, entry, height)
    else:
        draw_path(scene, plan, entry, height)
    if preset:
        from planfilm.lighting.blend import tour_light

        tour_light(
            scene, model, plan["floors"], preset, entry, settle=settle or min(end_frame, 740)
        )
    if args.staged:
        # Evening garden lights come on with the planting, not on bare masonry.
        for obj in scene.objects:
            if obj.type == "LIGHT" and obj.name.startswith("Garden | graze"):
                watt = obj.data.energy
                for frame, value in (
                    (showcase.ROOF_END + 1, 0.0),
                    (showcase.GARDEN_END - 32, watt),
                ):
                    obj.data.energy = value
                    obj.data.keyframe_insert(data_path="energy", frame=frame)
    scene.frame_end = end_frame
    scene.frame_set(361 if args.exterior else 1)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    scene.render.use_persistent_data = True
    scene.render.resolution_y = round(args.width * 9 / 32) * 2
    base = film_style.base_sampling(args.samples)
    _, scene.cycles.adaptive_threshold, scene.cycles.adaptive_min_samples = base
    # Retain the thin dimension and furniture lines while looking down at the plan.
    if args.explore:
        scene.cycles.use_denoising = True
    else:
        for t, denoise in [
            (1, False),
            (showcase.PLAN_END + 1 if args.showcase or args.walk or args.edit else 46, True),
        ]:
            key(scene.cycles, "use_denoising", denoise, t)
    if (args.showcase or args.walk or args.edit) and args.samples < 32:
        key(scene.cycles, "samples", 32, 1)
        key(scene.cycles, "samples", 32, showcase.PLAN_END)
        key(scene.cycles, "samples", args.samples, showcase.PLAN_END + 1)
    if args.edit:
        # Setups with a different budget mute the opening keys before placing the camera.
        editing.setups.configure(scene, args, plan, cuts, model, entry)
        if args.frames:
            numbers = [int(n) for n in args.frames.split(",")]
            editing.setups.frames(scene, cuts, numbers, args.out, base, args.seed)
        else:
            chosen = {int(n) for n in args.setups.split(",")} if args.setups else None
            editing.setups.render(scene, cuts, args.work, base, chosen)
    elif args.frames:
        scene.cycles.use_animated_seed = False
        scene.cycles.max_bounces = 6
        for frame in map(int, args.frames.split(",")):
            if not 1 <= frame <= (120 if args.exterior else end_frame):
                parser.error("Frame is outside the selected shot.")
            scene.frame_set(frame + (360 if args.exterior else 0))
            scene.render.filepath = str(args.out.resolve().with_suffix(f".{frame:03}.png"))
            bpy.ops.render.render(write_still=True)
    else:
        editing.motion.configure_movie(scene, args, end_frame)
        if args.exterior:
            scene.frame_start = 361
        if args.blend:
            save_blend(args.blend)

        def progress(scene, *_):
            if scene.frame_current % 12 == 0:
                offset = scene.frame_start - 1
                print(
                    f"PlanFilm: {scene.frame_current - offset} / {scene.frame_end - offset}",
                    flush=True,
                )

        bpy.app.handlers.render_write.append(progress)
        try:
            bpy.ops.render.render(animation=True)
        finally:
            bpy.app.handlers.render_write.remove(progress)


if __name__ == "__main__":
    main()
