"""Blender-only observer for the small exposure renders in lighting/blend_film.py."""

from pathlib import Path
from time import perf_counter

import bpy
from bpy.app.handlers import persistent


# blend_tour resets Blender to factory settings after this script runs.
@persistent
def begin(scene, *_):
    begin.started = perf_counter()


@persistent
def finish(scene, *_):
    seconds = perf_counter() - begin.started
    name = Path(scene.render.filepath).name
    if name in {"base.exr", "full.exr", "meter.png"}:
        print(f"PlanFilm: meter {name} {seconds:.6f}", flush=True)


bpy.app.handlers.render_init.append(begin)
bpy.app.handlers.render_complete.append(finish)
