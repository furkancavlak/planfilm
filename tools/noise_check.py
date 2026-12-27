"""Measure the noise of one ungraded film frame with two Cycles seeds.

    python tools/noise_check.py --plan examples/avlu.json --quality 720p

By default use the middle of the first room. Times include writing the PNG but
exclude Blender startup, building the scene and metering the light.
"""

import argparse
import json
import math
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageChops

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from planfilm import engine, film_style
from planfilm.agents.contract import read_plan
from planfilm.camera import edit
from tools.quality_board import frame_of


def difference(first, second):
    """RMS and 99th percentile of absolute RGB channel differences, from 0 to 255."""
    if first.size != second.size:
        raise ValueError("The frames have different sizes.")
    histogram = ImageChops.difference(first.convert("RGB"), second.convert("RGB")).histogram()
    counts = [sum(histogram[i::256]) for i in range(256)]
    total = sum(counts)
    rms = math.sqrt(sum(i * i * n for i, n in enumerate(counts)) / total)
    seen = 0
    for i, n in enumerate(counts):
        seen += n
        if seen * 100 >= total * 99:
            return rms, i


def draw(exe, folder, frame, width, samples, seed):
    target = folder / f"seed-{seed}.png"
    log = target.with_suffix(".log")
    args = [
        str(exe), "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
        "--python", str(ROOT / "planfilm/blend_tour.py"), "--", "--plan", str(folder / "plan.json"),
        "--out", str(target), "--width", str(width), "--samples", str(samples),
        "--edit", "--frames", str(frame), "--seed", str(seed),
    ]
    engine._blender_run(args, folder, log, 900)
    for line in log.read_text(encoding="utf-8").splitlines():
        if line.startswith("PlanFilm: render seconds "):
            return target.with_suffix(f".{frame:03}.png"), float(line.split()[-1])
    raise ValueError("Missing frame time in Blender output.")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--plan", type=Path, default=ROOT / "examples/avlu.json")
    parser.add_argument("--frame", type=int, help="One-based film frame")
    parser.add_argument("--quality", choices=engine.EDIT_QUALITIES, default="720p")
    args = parser.parse_args()
    plan = read_plan(args.plan)
    width, samples = engine.tour_options(plan, args.quality, edit=True)
    plan = film_style.dress(plan)
    cuts = edit.setups(plan)
    frame = args.frame
    if frame is None:
        if not any(s.subject == "room" for s in cuts):
            parser.error("This film has no room shot. Choose a frame with --frame.")
        frame = frame_of(cuts, "room")
    edit.locate(cuts, frame)
    exe = engine.find_blender()
    if not exe:
        sys.exit("Blender not found.")
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp).resolve()
        (folder / "plan.json").write_text(json.dumps(plan), encoding="utf-8")
        first, a = draw(exe, folder, frame, width, samples, 1)
        second, b = draw(exe, folder, frame, width, samples, 2)
        with Image.open(first) as left, Image.open(second) as right:
            rms, p99 = difference(left, right)
    print(f"Frame {frame} ({args.quality}) · RMS {rms:.2f} · p99 {p99} · seeds 1, 2: {a:.3f} s, {b:.3f} s")


if __name__ == "__main__":
    main()
