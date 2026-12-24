"""The camera inside Blender: poses of the edited film and the baked showcase move."""

import math

from planfilm.building.showcase import FRAMES, HOLD_START
from planfilm.shared.blend import curves

from . import edit, film_shots
from .showcase_camera import camera_path

# Steeper views keep their tilt; shifting the lens that far would stretch the picture.
UPRIGHT = 14.0


def place(scene, setup, i):
    """Set the scene time and the camera for local frame ``i`` of a setup."""
    # Only the building moves. A finished house stays on one moment of its shot, so
    # nothing but the camera changes and Blender keeps what it has prepared.
    moving = setup.subject in ("plan", "build")
    t = edit.scene_time(setup, i) if moving else math.floor(setup.scene0)
    whole = math.floor(t)
    if moving or scene.frame_current != whole or scene.frame_subframe:
        scene.frame_set(whole, subframe=t - whole)
    p = edit.pose(setup, i)
    cam = scene.camera
    x, y, z = p.eye
    cam.location = (x, -y, z)
    cam.rotation_euler = (math.radians(90 + p.pitch), 0.0, -math.radians(p.yaw))
    cam.data.lens = p.lens
    cam.data.dof.focus_distance = p.focus
    cam.data.dof.aperture_fstop = setup.fstop


def place_upright(scene, setup, i):
    """``place``, with a level camera and a shifted lens that keep walls vertical."""
    place(scene, setup, i)
    pitch = edit.pose(setup, i).pitch
    camera = scene.camera
    camera.data.shift_y = 0
    if setup.subject not in ("plan", "build") and abs(pitch) < UPRIGHT:
        camera.rotation_euler.x = math.radians(90)
        camera.data.shift_y = (
            math.tan(math.radians(pitch)) * camera.data.lens / camera.data.sensor_width
        )


def clear_view(scene, plan, cuts):
    """Leave the trees that would cover the house in one of the shots out of the film."""
    hidden = film_shots.hidden_trees(plan, cuts)
    root = scene.objects.get("Forest reveal")
    for obj in root.children if root else ():
        x, y = obj.location.x, -obj.location.y
        if any(abs(x - a) < 0.01 and abs(y - b) < 0.01 for a, b in hidden):
            for curve in list(curves(obj)):
                if curve.data_path == "hide_render":
                    curve.mute = True
            obj.hide_render = True
    print(f"PlanFilm: evin önünü kapatan {len(hidden)} ağaç filme alınmadı", flush=True)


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
