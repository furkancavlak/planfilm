"""Optional 720p film benchmark. Keep Blender's PNGs separate from the colour pass."""

import hashlib
import json
import math
import os
import time
from pathlib import Path

from PIL import Image

from planfilm import engine, film_style, grading, render_device
from planfilm.camera import edit

ROOT = Path(__file__).resolve().parents[1]
QUALITY = "720p"
SEED = 1
SUBJECTS = ("exterior", "room")


def conditions(folder):
    """Use the resolved shots, since a room can override the base sampling preset."""
    lines = (folder / "blender.log").read_text(encoding="utf-8").splitlines()
    version = next((line for line in lines if line.startswith("Blender ") and line[8:9].isdigit()), None)
    backend = next((key for key in (*render_device.BACKENDS, "CPU") if f"PlanFilm: {key}" in lines), None)
    if not version or not backend:
        raise ValueError("Blender version or render device missing in the log.")
    cpu = backend == "CPU" or os.getenv("PLANFILM_DENOISE", "").strip().upper() == "CPU"
    cpu |= any(line.startswith("PlanFilm: denoising stays on the CPU") for line in lines)
    cuts = edit.from_json(json.loads((folder / "cuts.json").read_text(encoding="utf-8")))
    preset = film_style.FILM_SIZES[QUALITY]
    sampling = {}
    for subject in SUBJECTS:
        shot = next(s for s in cuts if s.subject == subject)
        sampling[subject] = list(film_style.sampling(shot, *preset))
    return dict(version=version, backend=backend, seed=SEED, preset=list(preset),
                sampling=sampling, denoise="CPU" if cpu else "GPU")


def _times(log):
    """Each main still closes one group of small light-meter renders."""
    expected = {
        "exterior": [("meter.png", "meter.png")],
        "room": [("base.exr", "meter.png"), ("base.exr", "full.exr", "meter.png")],
    }
    times, names, total = [], [], 0.0
    meter, still = "PlanFilm: meter ", "PlanFilm: render seconds "
    for line in log.read_text(encoding="utf-8").splitlines():
        if not line.startswith((meter, still)):
            continue
        seconds = float(line.split()[-1])
        if not math.isfinite(seconds) or seconds <= 0:
            raise ValueError(f"Invalid render time. Check {log}")
        if line.startswith(meter):
            names.append(line.split()[-2])
            total += seconds
        else:
            if len(times) >= len(SUBJECTS) or tuple(names) not in expected[SUBJECTS[len(times)]]:
                raise ValueError(f"Unexpected light meter renders. Check {log}")
            digest = hashlib.sha256(",".join(names).encode("ascii")).hexdigest()
            times.append((seconds, (total, digest)))
            names, total = [], 0.0
    if len(times) != len(SUBJECTS) or names:
        raise ValueError(f"Incomplete render times. Check {log}")
    return times


def _digest(path, width):
    with Image.open(path) as image:
        if image.format != "PNG" or image.size != (width, round(width * 9 / 32) * 2):
            raise ValueError(f"Unexpected frame format or size in {path}")
        rgb = image.convert("RGB")
        if all(lo == hi for lo, hi in rgb.getextrema()):
            raise ValueError(f"Blank frame in {path}")
        return hashlib.sha256(rgb.tobytes()).hexdigest()


def render_once(exe, plan, folder):
    """One fresh Blender process. Per-frame seconds exclude setup and light metering."""
    width, samples = film_style.FILM_SIZES[QUALITY]
    dressed = film_style.dress(plan)
    cuts = edit.setups(dressed)
    frames = {}
    for cut, middle in zip(cuts, edit.middles(cuts), strict=True):
        frames.setdefault(cut.subject, middle)
    if not all(subject in frames for subject in SUBJECTS):
        raise ValueError("The benchmark needs both an exterior and a room shot.")

    folder = folder.resolve()
    folder.mkdir(parents=True, exist_ok=False)
    source, shots = folder / "plan.json", folder / "cuts.json"
    source.write_text(json.dumps(dressed, allow_nan=False), encoding="utf-8")
    shots.write_text(json.dumps(edit.to_json(cuts), allow_nan=False), encoding="utf-8")
    target, log = folder / "raw.png", folder / "blender.log"
    cmd = [
        str(exe), "--background", "--factory-startup", "--disable-autoexec",
        "--python-exit-code", "1", "--python", str(ROOT / "tools/benchmark_meter.py"),
        "--python", str(ROOT / "planfilm/blend_tour.py"), "--",
        "--plan", str(source), "--cuts", str(shots), "--out", str(target),
        "--width", str(width), "--samples", str(samples), "--edit",
        "--frames", ",".join(str(frames[s]) for s in SUBJECTS), "--seed", str(SEED),
    ]
    started = time.perf_counter()
    engine._blender_run(cmd, folder, log, 1800)
    elapsed = time.perf_counter() - started

    result = {}
    raw, graded = hashlib.sha256(), hashlib.sha256()
    grading_seconds = 0.0
    for subject, (seconds, meter) in zip(SUBJECTS, _times(log), strict=True):
        frame = frames[subject]
        path = target.with_suffix(f".{frame:03}.png")
        digest = _digest(path, width)
        raw.update(digest.encode("ascii"))
        result[f"render/{subject}"] = seconds, digest
        result[f"meter/{subject}"] = meter
        _, index = edit.locate(cuts, frame)
        started = time.perf_counter()
        finished = grading.grade_file(path, subject, index + 1).replace(folder / f"{subject}.png")
        grading_seconds += time.perf_counter() - started
        graded.update(_digest(finished, width).encode("ascii"))
    result["render/process"] = elapsed, raw.hexdigest()
    result["grading"] = grading_seconds, graded.hexdigest()
    return result
