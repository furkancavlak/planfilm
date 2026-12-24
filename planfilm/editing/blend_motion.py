"""Native Cycles camera pass. No composited stills or external encoder."""

from math import cos, pi, radians

import bpy
from mathutils import Euler, Vector


def configure_movie(scene, args, frames):
    scene.frame_start = 1
    scene.frame_end = frames
    r = scene.render
    r.fps = 24
    r.resolution_x = args.width // 2 * 2
    r.resolution_y = round(r.resolution_x * 9 / 32) * 2
    r.use_persistent_data = True
    r.use_file_extension = True
    scene.cycles.use_animated_seed = False
    scene.cycles.max_bounces = 6 if args.cinema else 4
    args.motion.parent.mkdir(parents=True, exist_ok=True)
    if hasattr(r.image_settings, "media_type"):
        r.image_settings.media_type = "VIDEO"
    r.image_settings.file_format = "FFMPEG"
    r.ffmpeg.format = "MPEG4"
    r.ffmpeg.codec = "H264"
    r.ffmpeg.constant_rate_factor = "PERC_LOSSLESS" if args.cinema else "HIGH"
    r.ffmpeg.audio_codec = "NONE"
    r.filepath = str(args.motion.resolve())


def animate(scene, args):
    cam = scene.camera
    configure_movie(scene, args, 144)
    r = scene.render
    base = cam.location.copy()
    orient = cam.rotation_euler.to_matrix()
    if cam.data.type == "ORTHO":
        bpy.context.view_layer.update()
        coords = [
            o.matrix_world @ Vector(p)
            for o in scene.objects
            if o.type == "MESH" and not any(c.name.startswith("04 |") for c in o.users_collection)
            for p in o.bound_box
        ]
        if not coords:
            raise ValueError("No architectural geometry")
        # Sample the projected envelope over the entire move, then smooth
        # the focus and focal width to keep long flat plans inside frame.
        poses = []
        for frame in range(1, scene.frame_end + 1):
            t = (frame - 1) / (scene.frame_end - 1)
            u = (1 - cos(t * pi)) / 2
            angles = Euler((radians(4 + 44 * u), 0, radians(-6 + 39 * u)))
            rot = angles.to_matrix()
            inv = rot.transposed()
            pts = [inv @ pt for pt in coords]
            lo, hi = (
                Vector(tuple(map(min, zip(*pts)))),
                Vector(tuple(map(max, zip(*pts)))),
            )
            extent = hi - lo
            span = max(extent.x, extent.y * r.resolution_x / r.resolution_y) * 1.107
            poses.append((rot @ ((lo + hi) * 0.5), angles, span))
        for i, (focus, angles, span) in enumerate(poses):
            window = poses[max(0, i - 9) : i + 10]
            focus = sum((p[0] for p in window), Vector()) / len(window)
            cam.location = focus + angles.to_matrix() @ Vector((0, 0, 165))
            cam.rotation_euler = angles
            cam.data.ortho_scale = sum(p[2] for p in window) / len(window)
            cam.keyframe_insert(data_path="location", frame=i + 1)
            cam.keyframe_insert(data_path="rotation_euler", frame=i + 1)
            cam.data.keyframe_insert(data_path="ortho_scale", frame=i + 1)
    else:
        # Modest dolly that respects the operator's chosen eye point.
        focus = max(0.1, cam.data.dof.focus_distance)
        travel = min(1.0, focus / 2.4)
        if args.cinema:
            cam.data.dof.use_dof = True
            cam.data.dof.aperture_fstop = min(4.0, cam.data.dof.aperture_fstop)
        for frame in range(1, scene.frame_end + 1):
            u = (1 - cos(pi * (frame - 1) / (scene.frame_end - 1))) / 2
            if args.cinema:
                # A slow lateral truck and push, pivoting around the subject.
                u *= travel
                cam.location = base + orient @ Vector((0.38 * u, 0.015 * u, -0.47 * u))
                target = base + orient @ Vector((0.125 * u, 0, -focus))
                cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
                cam.data.dof.focus_distance = (target - cam.location).length
                cam.data.keyframe_insert(data_path="dof.focus_distance", frame=frame)
                cam.keyframe_insert(data_path="rotation_euler", frame=frame)
            else:
                cam.location = base + orient @ Vector((0.18 * u, 0, -0.34 * u))
            cam.keyframe_insert(data_path="location", frame=frame)
    if getattr(args, "assembly", False):
        from planfilm import blend_assembly

        blend_assembly.stage(scene, args)
    scene.frame_set(1)
    if args.blend:
        args.blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))
    if getattr(args, "frames", None):
        if hasattr(r.image_settings, "media_type"):
            r.image_settings.media_type = "IMAGE"
        r.image_settings.file_format = "PNG"
        for frame in map(int, args.frames.split(",")):
            if not 1 <= frame <= scene.frame_end:
                raise ValueError("Preview frame outside the selected clip.")
            scene.frame_set(frame)
            r.filepath = str(args.out.resolve().with_suffix(f".{frame:03}.png"))
            bpy.ops.render.render(write_still=True)
        return
    bpy.ops.render.render(animation=True)
