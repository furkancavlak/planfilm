"""Cycles render device choice, free of ``bpy`` so it can be tested without Blender.

Blender scripts call :func:`choose` with the Cycles add-on preferences and the scene.
The first GPU backend that lists a device of its own type is used; otherwise the scene
renders on the CPU, so a machine without a supported GPU (a CI runner, an Intel Mac
with integrated graphics) still renders. ``PLANFILM_DEVICE=CPU`` forces the CPU and
``PLANFILM_DEVICE=<backend>`` (for example ``METAL``) tries only that backend.
"""

import os
import sys

# Windows and Linux builds: NVIDIA first, then AMD, Apple and Intel. Blender rejects
# a backend its build lacks with TypeError, so the unknown ones are skipped.
BACKENDS = ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI")
# macOS builds only offer Metal (Apple Silicon and supported AMD GPUs).
MAC_BACKENDS = ("METAL",)


def backends(platform=None):
    """GPU backends to try, in order, on this operating system."""
    platform = sys.platform if platform is None else platform
    return MAC_BACKENDS if platform == "darwin" else BACKENDS


def _denoise_on_gpu(scene, log, environ):
    """Clean the picture on the card that rendered it: on the CPU this step takes longer
    than the render itself at 1080p. ``PLANFILM_DENOISE=CPU`` keeps it there for a card
    with little memory. Says so when this Blender has no such setting."""
    if str(environ.get("PLANFILM_DENOISE", "")).strip().upper() == "CPU":
        scene.cycles.denoising_use_gpu = False
        return
    if hasattr(scene.cycles, "denoising_use_gpu"):
        scene.cycles.denoising_use_gpu = True
    else:
        log("PlanFilm: denoising stays on the CPU (no denoising_use_gpu in this Blender)")


def choose(prefs, scene, *, platform=None, environ=None, log=print):
    """Select a GPU backend in ``prefs`` and set ``scene.cycles.device``; return the choice."""
    environ = os.environ if environ is None else environ
    wanted = str(environ.get("PLANFILM_DEVICE", "")).strip().upper()
    order = backends(platform)
    if wanted == "CPU":
        order = ()
    elif wanted in BACKENDS:
        order = (wanted,)
    for backend in order:
        try:
            prefs.compute_device_type = backend
            prefs.refresh_devices()
            devices = list(prefs.devices)
        except (TypeError, RuntimeError, AttributeError, ValueError):
            continue
        if any(d.type == backend for d in devices):
            for d in devices:
                d.use = d.type == backend
            scene.cycles.device = "GPU"
            _denoise_on_gpu(scene, log, environ)
            log("PlanFilm:", backend)
            return backend
    scene.cycles.device = "CPU"
    log("PlanFilm:", "CPU")
    return "CPU"
