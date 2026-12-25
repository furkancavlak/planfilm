"""Render the finished building and the whole exploration in one native animation."""

import math

import bpy

from planfilm import blend_explore_bath, blend_explore_study, blender_scene as studio
from planfilm.building import showcase
from planfilm.camera import explore
from planfilm.lighting import blend as lighting


def _settle(scene):
    scene.frame_set(showcase.FRAMES)
    # Retain the final transforms, shape keys, visibility and light levels.
    # Only the cinematography will move during the tour.
    for data in (bpy.data.objects, bpy.data.lights, bpy.data.shape_keys, (scene,)):
        for obj in data:
            if obj.animation_data:
                obj.animation_data_clear()


def _world(point):
    x, y, z = point
    return x, -y, z


def draw_path(scene, model, plan, args):
    _settle(scene)
    lighting.downlights(scene, model, plan, args)
    blend_explore_bath.setup(model, plan)
    blend_explore_study.setup(model, plan)
    cam = scene.camera
    lens = cam.data
    lens.clip_start = 0.035
    lens.clip_end = 350
    lens.dof.use_dof = True
    lens.dof.aperture_fstop = 6.3
    door = scene.objects.get("Entry | hinge")
    if door:
        door.rotation_euler.z = 0
    west = bpy.data.lights["West light"]
    frame = 1
    for shot in explore.shots(plan):
        for t in range(shot.frames):
            eye, aim = shot.sample(t / (shot.frames - 1))
            studio.look(cam, _world(eye), _world(aim))
            cam.keyframe_insert(data_path="location", frame=frame)
            cam.keyframe_insert(data_path="rotation_euler", frame=frame)
            lens.dof.focus_distance = math.dist(eye, aim) * 0.93
            lens.keyframe_insert(data_path="dof.focus_distance", frame=frame)
            if t in (0, shot.frames - 1):
                if door:
                    door.rotation_euler.z = -math.pi / 2 if shot.name == "entrance" else 0
                    door.keyframe_insert(data_path="rotation_euler", index=2, frame=frame)
                lens.lens = shot.lens
                lens.keyframe_insert(data_path="lens", frame=frame)
                scene.cycles.film_exposure = shot.exposure
                scene.cycles.keyframe_insert(data_path="film_exposure", frame=frame)
                west.energy = shot.sun
                west.keyframe_insert(data_path="energy", frame=frame)
            frame += 1
    return frame - 1
