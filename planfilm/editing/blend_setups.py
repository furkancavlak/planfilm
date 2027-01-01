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
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

import bpy

from planfilm import film_style
from planfilm.building import opened, showcase, staging
from planfilm.building.blend import blend_opened
from planfilm.camera import blend as camera
from planfilm.camera import edit, film_shots
from planfilm.landscape import horizon
from planfilm.lighting import nightfall
from planfilm.shared.blend import curves

from .blend_static import static_room

FILM = None  # set by configure() unless the plan asks for the plain film


def _key(target, field, value, frame):
    setattr(target, field, value)
    target.keyframe_insert(data_path=field, frame=frame)


def _drop_keys(id_data, path, after):
    for curve in curves(id_data):
        if curve.data_path != path:
            continue
        for point in reversed(list(curve.keyframe_points)):
            if point.co.x > after:
                curve.keyframe_points.remove(point)
        curve.update()


def prepare(scene, model, plan, args, cuts):
    """Lights, door and per-setup exposure. Returns the first finished scene frame."""
    from . import blend_walk

    blend_walk._reveal(scene, model, plan, args)
    door = scene.objects.get("Entry | hinge")
    if door:
        # A closed front door in every finished view but the one through it.
        door.animation_data_clear()
        door.rotation_euler.z = 0
    cam = scene.camera
    cam.animation_data_clear()
    if cam.data.animation_data:
        cam.data.animation_data_clear()
    cam.data.clip_start = 0.035
    # Mountains and the sea of the plan lie kilometres away.
    cam.data.clip_end = 20000 if horizon.views(plan) else 350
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
    return [
        c
        for owner, path in ((scene, "cycles.film_exposure"), (west, "energy"))
        for c in curves(owner)
        if c.data_path == path
    ]


def _samples(cycles, settings):
    cycles.samples, cycles.adaptive_threshold, cycles.adaptive_min_samples = settings


def _start(scene, setup, base):
    # Keep the exact switch on the build clock, even on a fractional frame or
    # when a still goes back to the plan. Mute the keys only for a changed budget.
    target = film_style.sampling(setup, scene.render.resolution_x, base[0])
    for curve in curves(scene):
        if curve.data_path in ("cycles.samples", "cycles.use_denoising"):
            curve.mute = target != base
    _samples(scene.cycles, base)
    if target != base:
        scene.cycles.use_denoising = True
        return target


def _show(yard, closing=None, lids=None, night=False, smoke=None):
    """Camera and garden of a frame. ``lids`` are the roof and the upper storeys, which one
    shot takes off the house. What lies on the water, the plants and the dog move in the garden
    views only, ``smoke`` rises over the chimney in the evening, and
    in the closing view of an evening the bulbs come on one after another. With ``night`` the
    evening comes only in that view, and the bulbs are off until then."""
    from planfilm.landscape.blend import blend_wind, blend_yard

    def show(scene, setup, i):
        camera.place_upright(scene, setup, i)
        outside = setup.outside and setup.subject not in ("plan", "build")
        blend_yard.move(yard, (setup.scene0 + i) / 24 if outside else None)
        # Seen from a room the garden stands still, so Cycles keeps it from frame to frame.
        second = (setup.scene0 + i) / 24 if outside else 0.0
        blend_wind.blow(second)
        blend_yard.live(second)
        last = outside and setup.number == closing
        if smoke:
            smoke.hide_render = not (last if night else outside and setup.subject != "opened")
        if lids:
            lids.show(opened.heights(i, len(lids.levels)) if setup.subject == "opened" else [])
        door = scene.objects.get("Entry | hinge")
        if door:
            door.rotation_euler.z = -0.5 * math.pi * edit.door_open(setup, i) if setup.subject == "entry" else 0.0
        if night:
            blend_yard.light(max(0, i - nightfall.BULBS) / 24 if last else 0, 10)
        else:
            blend_yard.light(*((i / 24, setup.frames // 2 / 24) if last else ()))
    return show


def _frame(scene, setup, i, base=None):
    """Place a frame; the finished film also lights it."""
    if FILM is None:
        camera.place(scene, setup, i)
        return
    from planfilm.lighting import blend as lighting

    target = _start(scene, setup, base) if base else None
    lighting.place(scene, FILM, setup, i)
    # place() meters the middle frame at the original budget, once per setup.
    if target:
        _samples(scene.cycles, target)


@contextmanager
def _shutter(scene, setup, i):
    """Motion blur of a half open shutter, for a staged build and the way in through the door only.

    Bricks and beams fly fast, and the lens passes close to the frame of the door; without blur
    they jump from picture to picture. Every other move of the film is slow and far enough."""
    if FILM is not None and setup.subject == "build" and staging.enabled(FILM.plan):
        # A third of a film frame of build time; the camera hardly moves and stays unkeyed.
        scene.render.use_motion_blur = True
        scene.render.motion_blur_shutter = 0.35 * (setup.scene1 - setup.scene0) / setup.frames
        try:
            yield
        finally:
            scene.render.use_motion_blur = False
        return
    if FILM is None or setup.subject != "entry":
        yield
        return
    moving = [scene.camera, *filter(None, [scene.objects.get("Entry | hinge")])]
    now, ways = scene.frame_current, []
    for j in (i - 1, i + 1, i):  # the frame itself last, so that all stays as it was placed
        FILM.show(scene, setup, min(max(j, 0), setup.frames - 1))
        ways.append([(o.location.copy(), o.rotation_euler.copy()) for o in moving])
    for (_, before), (_, after), (_, turn) in zip(*ways):  # never the long way round
        before.make_compatible(turn)
        after.make_compatible(turn)
    try:
        for frame, way in zip((now - 1, now + 1, now), ways):
            for obj, (place, turn) in zip(moving, way):
                obj.location, obj.rotation_euler = place, turn
                obj.keyframe_insert("location", frame=frame)
                obj.keyframe_insert("rotation_euler", frame=frame)
        for obj in moving:
            for curve in curves(obj):
                for point in curve.keyframe_points:
                    point.interpolation = "LINEAR"
        scene.frame_set(now)
        scene.render.use_motion_blur, scene.render.motion_blur_shutter = True, 0.5
        yield
    finally:
        scene.render.use_motion_blur = False
        for obj in moving:
            obj.animation_data_clear()


def _still(scene, path):
    scene.render.filepath = str(path)
    bpy.ops.render.render(write_still=True)


def configure(scene, args, plan=None, cuts=(), model=None, entry=None):
    global FILM
    FILM = None
    if film_style.enabled(plan):
        from planfilm.landscape.blend import blend_wind
        from planfilm.lighting import blend as lighting

        camera.clear_view(scene, plan, cuts)
        lids = blend_opened.Lids(scene, plan) if any(s.subject == "opened" for s in cuts) else None
        dusk = nightfall.shot(plan, cuts)
        late = dusk or (plan.get("look") or {}).get("light") in ("dusk", "night")
        smoke = blend_wind.smoke(scene) if late else None
        show = _show(plan.get("yard"), cuts[-1].number if cuts else None, lids, bool(dusk), smoke)
        FILM = lighting.Film(scene, plan, show, film_shots.side_of(plan, cuts))
        if dusk:
            FILM.night = lighting.Nightfall(scene, model, plan, dusk, entry)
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


def frames(scene, cuts, film_frames, out, base, seed=None):
    """Stills of one-based film frames, written next to ``out`` as out.NNN.png."""
    for n in film_frames:
        setup, i = edit.locate(cuts, n)
        _frame(scene, setup, i, base)
        # A noise study changes only the final render, never the meter pictures.
        path = out.resolve().with_suffix(f".{n:03}.png")
        if seed is None:
            with _shutter(scene, setup, i):
                _still(scene, path)
            continue
        previous = scene.cycles.seed
        scene.cycles.seed = seed
        began = time.monotonic()
        try:
            with _shutter(scene, setup, i):
                _still(scene, path)
        finally:
            scene.cycles.seed = previous
        print(f"PlanFilm: render seconds {time.monotonic() - began:.3f}", flush=True)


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


def render(scene, cuts, work, base, chosen=None):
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
        (folder / "done.json").unlink(missing_ok=True)
        began = time.monotonic()
        _frame(scene, s, 0, base)
        with static_room(scene, s) if FILM is not None else nullcontext():
            for i in range(s.frames):
                if i:
                    _frame(scene, s, i)
                frame = folder / f"{i + 1:04}.png"
                with _shutter(scene, s, i):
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
