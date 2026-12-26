"""Make a light copy of GLB models: fewer triangles, smaller pictures, same size and place.

    blender -b --factory-startup -P tools/blend_shrink.py -- jobs.json

``jobs.json``: {"jobs": [{"in": "a.glb", "out": "b.glb", "scale": 1, "yaw": 0,
"triangles": 60000, "picture": 2048, "shots": "folder"}]}. The heavy file is only read.
Run it through ``tools/shrink_models.py``, which writes the jobs and the model records.
"""

import json
import math
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector


def load(path):
    bpy.ops.import_scene.gltf(filepath=str(path), loglevel=50)
    meshes = [o for o in bpy.data.objects if o.type == "MESH"]
    for obj in meshes:
        world = obj.matrix_world.copy()
        obj.parent = None
        obj.data.transform(world)
        obj.matrix_world = Matrix.Identity(4)
    for obj in [o for o in bpy.data.objects if o not in meshes]:
        bpy.data.objects.remove(obj)
    if len(meshes) > 1:
        with bpy.context.temp_override(
            active_object=meshes[0], object=meshes[0], selected_objects=meshes, selected_editable_objects=meshes
        ):
            bpy.ops.object.join()
    return meshes[0]


def bounds(mesh):
    co = np.empty(len(mesh.vertices) * 3)
    mesh.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    return co.min(0), co.max(0)


def triangles(mesh):
    return sum(len(p.vertices) - 2 for p in mesh.polygons)


def lighten(obj, target):
    """Collapse to ``target`` triangles; the full mesh keeps lending its normals."""
    full = obj.copy()
    full.data = obj.data.copy()
    bpy.context.scene.collection.objects.link(full)
    # The file stores a seam as two rows of points; joined first, or it would tear open.
    b = bmesh.new()
    b.from_mesh(obj.data)
    bmesh.ops.remove_doubles(b, verts=b.verts, dist=1e-5)
    b.to_mesh(obj.data)
    b.free()
    count = triangles(obj.data)
    if count > target:
        mod = obj.modifiers.new("fewer", "DECIMATE")
        mod.ratio = target / count
        mod.use_collapse_triangulate = True
    mod = obj.modifiers.new("normals", "DATA_TRANSFER")
    mod.object = full
    mod.use_loop_data = True
    mod.data_types_loops = {"CUSTOM_NORMAL"}
    mod.loop_mapping = "POLYINTERP_NEAREST"
    bpy.context.view_layer.update()
    light = bpy.data.meshes.new_from_object(obj.evaluated_get(bpy.context.evaluated_depsgraph_get()))
    obj.modifiers.clear()
    obj.data = light
    bpy.data.objects.remove(full)


def shoot(obj, stem):
    """Two close looks at a model, the same for the heavy and the light file."""
    scene = bpy.context.scene
    low, high = bounds(obj.data)
    size = high - low
    reach, middle = float(max(size)), Vector((low + high) / 2)
    world = bpy.data.worlds.new("w")
    scene.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.9, 0.92, 0.95, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
    data = bpy.data.lights.new("a", "AREA")
    data.energy, data.size = 110 * reach * reach, reach
    lamp = bpy.data.objects.new("a", data)
    scene.collection.objects.link(lamp)
    bpy.ops.mesh.primitive_plane_add(size=reach * 14, location=(0, 0, float(low[2]) - 0.001))
    floor = bpy.context.object
    lens = bpy.data.cameras.new("c")
    cam = bpy.data.objects.new("c", lens)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.engine = "CYCLES"
    scene.cycles.samples, scene.cycles.use_denoising = 24, True
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "METAL"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
            if any(d.type == kind for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == kind
                scene.cycles.device = "GPU"
                break
        except TypeError:
            pass
    scene.render.resolution_x = scene.render.resolution_y = 560
    scene.view_settings.view_transform = "AgX"
    for name, turn, up, focal, aim in (("butun", 30, 16, 62, 0.0), ("yakin", 20, 18, 150, 0.18)):
        a, e = math.radians(turn), math.radians(up)
        way = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
        at = middle + Vector((0, 0, float(size[2]) * aim))
        lens.lens = focal
        cam.location = at + way * reach * 2.35
        cam.rotation_euler = (-way).to_track_quat("-Z", "Y").to_euler()
        lamp.location = middle + Vector((reach * 1.2, -reach * 1.1, reach * 1.6))
        lamp.rotation_euler = (middle - lamp.location).to_track_quat("-Z", "Y").to_euler()
        scene.render.filepath = f"{stem}-{name}.png"
        bpy.ops.render.render(write_still=True)
    for thing in (lamp, cam, floor):
        bpy.data.objects.remove(thing)


def main():
    jobs = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
    for job in jobs["jobs"]:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        obj = load(job["in"])
        obj.data.transform(
            Matrix.Rotation(math.radians(job.get("yaw", 0)), 4, "Z") @ Matrix.Scale(job.get("scale", 1), 4)
        )
        low, high = bounds(obj.data)
        obj.data.transform(Matrix.Translation((-(low[0] + high[0]) / 2, -(low[1] + high[1]) / 2, -low[2])))
        before = triangles(obj.data)
        shots = job.get("shots")
        if shots:
            shoot(obj, f"{shots}/{job['id']}-once")
        lighten(obj, min(job["triangles"], before))
        for image in bpy.data.images:
            width, height = image.size
            limit = job["picture"]
            if max(width, height) > limit:
                image.scale(max(1, width * limit // max(width, height)), max(1, height * limit // max(width, height)))
        for thing in bpy.data.objects:
            thing.select_set(thing == obj)
        out = Path(job["out"])
        out.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(
            filepath=str(out), export_format="GLB", use_selection=True, export_image_format="WEBP",
            export_image_quality=job.get("quality", 82), export_animations=False,
            export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=6,
            export_draco_position_quantization=14, export_draco_normal_quantization=10,
            export_draco_texcoord_quantization=13,
        )
        bpy.ops.wm.read_factory_settings(use_empty=True)
        obj = load(out)
        low, high = bounds(obj.data)
        after = triangles(obj.data)
        if shots:
            shoot(obj, f"{shots}/{job['id']}-sonra")
        print("SHRUNK", json.dumps(dict(
            id=job["id"], size=[round(float(v), 3) for v in high - low], low=[round(float(v), 4) for v in low],
            before=before, after=after, bytes=out.stat().st_size, heavy=Path(job["in"]).stat().st_size,
        )), flush=True)


main()
