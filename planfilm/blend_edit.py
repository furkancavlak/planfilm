"""Render the edited film ("Kurgu filmi") one setup at a time, inside Blender.

The scene is the walk's: the staged (or classic) build of frames 1-288, then the
finished house. Build setups sample that build clock at their own slice of scene
time (fractional frames are evaluated with ``frame_set(frame, subframe)``); every
finished setup has its own window of static scene time far after the build, where
its exposure and sun are keyed so the look preset grades them like the walk's.

The camera is never keyed: it is placed before each frame is rendered. Each setup
writes PNG frames into ``<work>/setup-NN/``; ``blend_join.py`` turns them into a clip
per setup and joins the clips into one MP4.
"""

import json
import math
from pathlib import Path

import bpy

from planfilm import edit, film_style, showcase

FILM = None  # set by configure() unless the plan asks for the plain film


def _key(target, field, value, frame):
    setattr(target, field, value)
    target.keyframe_insert(data_path=field, frame=frame)


def _drop_keys(id_data, path, after):
    from planfilm.lighting.blend import curves

    for curve in curves(id_data):
        if curve.data_path != path:
            continue
        for point in reversed(list(curve.keyframe_points)):
            if point.co.x > after:
                curve.keyframe_points.remove(point)
        curve.update()


def prepare(scene, model, plan, args, cuts):
    """Lights, door and per-setup exposure. Returns the first finished scene frame."""
    from planfilm import blend_walk

    blend_walk._reveal(scene, model, plan, args)
    door = scene.objects.get("Entry | hinge")
    if door:
        # A closed front door in every finished view.
        door.animation_data_clear()
        door.rotation_euler.z = 0
    cam = scene.camera
    cam.animation_data_clear()
    if cam.data.animation_data:
        cam.data.animation_data_clear()
    cam.data.clip_start = 0.035
    cam.data.clip_end = 350
    cam.data.dof.use_dof = True
    west = bpy.data.lights["West light"]
    # The build keeps the opening's own exposure and sun; after the garden the scene
    # belongs to the setups.
    _drop_keys(scene, "cycles.film_exposure", showcase.GARDEN_END)
    _drop_keys(west, "energy", showcase.GARDEN_END)
    _key(west, "energy", edit.EXTERIOR_SUN, showcase.GARDEN_END)
    first = None
    for s in cuts:
        if s.subject in ("plan", "build"):
            continue
        a, b = int(s.scene0), int(s.scene1) - 1
        first = a if first is None else min(first, a)
        for frame in (a, b):
            _key(scene.cycles, "film_exposure", s.exposure, frame)
            _key(west, "energy", s.sun, frame)
    for curve in _curves_of(scene, west):
        for point in curve.keyframe_points:
            if point.co.x > showcase.GARDEN_END:
                point.interpolation = "CONSTANT"
    return first or showcase.FRAMES


def _curves_of(scene, west):
    from planfilm.lighting.blend import curves

    return [
        c
        for owner, path in ((scene, "cycles.film_exposure"), (west, "energy"))
        for c in curves(owner)
        if c.data_path == path
    ]


def place(scene, setup, i):
    """Set the scene time and the camera for local frame ``i`` of a setup."""
    t = edit.scene_time(setup, i)
    whole = math.floor(t)
    scene.frame_set(whole, subframe=t - whole)
    p = edit.pose(setup, i)
    cam = scene.camera
    x, y, z = p.eye
    cam.location = (x, -y, z)
    cam.rotation_euler = (math.radians(90 + p.pitch), 0.0, -math.radians(p.yaw))
    cam.data.lens = p.lens
    cam.data.dof.focus_distance = p.focus
    cam.data.dof.aperture_fstop = setup.fstop


def _frame(scene, setup, i):
    """Place a frame; the finished film also lights it."""
    if FILM is None:
        place(scene, setup, i)
        return
    from planfilm.lighting import blend as lighting

    lighting.place(scene, FILM, setup, i)


def _still(scene, path):
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def configure(scene, args, plan=None, cuts=()):
    global FILM
    FILM = None
    if film_style.enabled(plan):
        from planfilm.lighting import blend as lighting

        FILM = lighting.Film(scene, plan, cuts, place)
    r = scene.render
    r.fps = 24
    r.resolution_x = args.width // 2 * 2
    r.resolution_y = round(r.resolution_x * 9 / 32) * 2
    r.resolution_percentage = 100
    r.use_persistent_data = True
    r.use_file_extension = False
    if hasattr(r.image_settings, "media_type"):
        r.image_settings.media_type = "IMAGE"
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGB"
    scene.cycles.use_animated_seed = False
    scene.cycles.max_bounces = 6


def frames(scene, cuts, film_frames, out):
    """Stills of one-based film frames, written next to ``out`` as out.NNN.png."""
    for n in film_frames:
        setup, i = edit.locate(cuts, n)
        _frame(scene, setup, i)
        _still(scene, out.resolve().with_suffix(f".{n:03}.png"))


def complete_png(path):
    """True when the file ends with a PNG IEND chunk (not cut short)."""
    try:
        with open(path, "rb") as f:
            head = f.read(8)
            f.seek(0, 2)
            if f.tell() < 64 or head != b"\x89PNG\r\n\x1a\n":
                return False
            f.seek(-12, 2)
            return f.read()[4:8] == b"IEND"
    except OSError:
        return False


def render(scene, cuts, work, chosen=None):
    """PNG frames of the chosen setups (all when None) into ``work/setup-NN/``."""
    work = Path(work)
    starts = edit.starts(cuts)
    total = sum(s.frames for s in cuts if chosen is None or s.number in chosen)
    done = 0
    for s, start in zip(cuts, starts):
        if chosen is not None and s.number not in chosen:
            continue
        folder = work / f"setup-{s.number:02}"
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.png"):
            old.unlink()
        clip = work / f"setup-{s.number:02}.mp4"
        clip.unlink(missing_ok=True)
        import time

        (folder / "done.json").unlink(missing_ok=True)
        began = time.monotonic()
        for i in range(s.frames):
            _frame(scene, s, i)
            frame = folder / f"{i + 1:04}.png"
            _still(scene, frame)
            if not complete_png(frame):
                # A full disk truncates the file without an error from the writer.
                raise RuntimeError(f"Setup {s.number}: frame {i + 1} was not written completely")
            done += 1
            # Film frame for the Studio progress reader.
            print(f"PlanFilm kare {start + i}", flush=True)
            if done % 12 == 0:
                print(f"PlanFilm: {done} / {total}", flush=True)
        seconds = round(time.monotonic() - began, 1)
        (folder / "done.json").write_text(
            json.dumps({"number": s.number, "frames": s.frames, "seconds": seconds}),
            encoding="utf-8",
        )
        print(f"PlanFilm: çekim {s.number} {seconds} sn", flush=True)
