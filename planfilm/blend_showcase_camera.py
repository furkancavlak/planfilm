"""Bake the showcase camera move into a Blender scene."""

from planfilm.showcase import FRAMES, HOLD_START
from planfilm.showcase_camera import camera_path


def draw_path(scene, plan, entry, height):
    cam = scene.camera
    lens = cam.data
    lens.clip_start = 0.035
    lens.clip_end = 350
    lens.dof.use_dof = True
    for frame, shot in enumerate(camera_path(plan, entry, height, living=True), 1):
        if HOLD_START < frame < FRAMES:
            continue
        x, y, z = shot.eye
        cam.location = (x, -y, z)
        cam.rotation_euler = (shot.pitch, 0.0, shot.yaw)
        lens.lens = shot.lens
        lens.dof.focus_distance = shot.focus
        lens.dof.aperture_fstop = shot.aperture
        cam.keyframe_insert(data_path="location", frame=frame)
        cam.keyframe_insert(data_path="rotation_euler", frame=frame)
        lens.keyframe_insert(data_path="lens", frame=frame)
        lens.keyframe_insert(data_path="dof.focus_distance", frame=frame)
        lens.keyframe_insert(data_path="dof.aperture_fstop", frame=frame)
