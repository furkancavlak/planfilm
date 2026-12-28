"""Compare offline PlanFilm workloads. See docs/performance.md for the measurement protocol."""

import argparse
import hashlib
import json
import os
import platform
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy
import PIL
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from planfilm import engine, film_style  # noqa: E402
from planfilm.agents import autolayout, brief  # noqa: E402
from planfilm.agents.contract import inspect, read_plan  # noqa: E402
from planfilm.camera import edit  # noqa: E402
from planfilm.furniture import film_pack  # noqa: E402
from planfilm.reader import room_reader, vision  # noqa: E402
from tools import benchmark_render  # noqa: E402


def digest(value):
    raw = json.dumps(value, sort_keys=True, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def drawing(path):
    """A fixed two-storey drawing. No fonts, user uploads or network."""
    image = Image.new("L", (640, 800), 255)
    pen = ImageDraw.Draw(image)
    for y in (50, 450):
        pen.rectangle((65, y - 5, 575, y + 305), outline=0, width=11)
        pen.line((270, y, 270, y + 300), fill=0, width=9)
        pen.line((270, y + 150, 570, y + 150), fill=0, width=9)
    image.save(path)
    return hashlib.sha256(image.tobytes()).hexdigest()


def cases(plan, film, sheet):
    scene = film_style.dress(film)
    empty = {**plan, "floors": [{**level, "items": []} for level in plan["floors"]]}

    def preview():
        result = brief.prepare(plan, "", {"film": "tasev"})
        if result["issue"]:
            raise ValueError(result["issue"])
        return result

    def shots():
        # Force a fresh search. Studio also has a separate fast path for an unchanged plan.
        edit._MEMO.clear()
        return edit.to_json(edit.setups(scene))

    return {
        "drawing/read": lambda: vision.analyze(sheet, 10),
        "plan/check": lambda: inspect(plan),
        "catalogue/list": brief.pack_catalog,
        "downloads/check": film_pack.status,
        "layout/suggest": lambda: autolayout.suggest_layout(empty),
        "film/furnish": lambda: film_style.dress(film),
        "shots/search": shots,
        "shots/reuse": lambda: edit.to_json(edit.setups(scene)),
        "studio/offer": lambda: brief.film_offer(plan),
        "studio/prepare": preview,
    }


def measure(cases):
    results = {}
    for name, run in cases.items():
        started = time.perf_counter()
        value = run()
        seconds = time.perf_counter() - started
        results[name] = seconds, digest(value)
    return results


def summarize(trials):
    rows = {}
    for name in trials[0]:
        times, hashes = zip(*(sample[name] for sample in trials), strict=True)
        rows[name] = dict(ms=[round(t * 1000, 4) for t in times], outputs=sorted(set(hashes)))
    return rows


def compare(report, previous=None, limit=None):
    """Changed output or a different workload must never count as a speedup."""
    old = previous["stages"] if previous is not None else {}
    comparable = previous is None or previous["conditions"] == report["conditions"]
    ok = comparable
    if not comparable:
        print("INCOMPARABLE conditions:", ", ".join(
            key for key in sorted(previous["conditions"].keys() | report["conditions"].keys())
            if previous["conditions"].get(key) != report["conditions"].get(key)
        ))
    print(f"{'workload':23} {'median ms':>11}  comparison")
    for name, row in report["stages"].items():
        ms = statistics.median(row["ms"])
        match = old.get(name)
        flag = ""
        if len(row["outputs"]) != 1:
            flag, ok = "UNSTABLE output", False
        elif previous is not None and not match:
            flag, ok = "NEW workload", False
        elif match and row["outputs"] != match["outputs"]:
            flag, ok = "CHANGED output", False
        elif match and comparable:
            before = statistics.median(match["ms"])
            if before > 0:
                delta = (ms / before - 1) * 100
                flag = f"{delta:+.1f}%"
                if limit is not None and delta > limit:
                    flag, ok = flag + " SLOWER", False
        print(f"{name:23} {ms:11.3f}  {flag}")
    for name in sorted(old.keys() - report["stages"].keys()):
        print(name, "MISSING workload")
        ok = False
    return ok


def run(folder, repeats, renders):
    folder.mkdir(parents=True, exist_ok=False)
    plan = read_plan(ROOT / "examples/avlu.json")
    film = film_style.apply(plan, "tasev")
    sheet = folder / "drawing.png"
    conditions = dict(
        protocol=1, system=platform.system(), machine=platform.machine(),
        processor=platform.processor(), cpus=os.cpu_count(), python=platform.python_version(),
        numpy=numpy.__version__, opencv=cv2.__version__, pillow=PIL.__version__,
        plan=digest(plan), drawing=drawing(sheet), pack=film["pack"], ocr=room_reader.ocr_status(),
        repeats=repeats, renders=renders,
        catalogue=digest(brief.pack_catalog()), assets=film_pack.status(),
    )
    print(f"Furniture: {film['pack']}. Missing files: {conditions['assets']['missing']}", flush=True)
    checks = cases(plan, film, sheet)
    # Warm each case once, then repeat in the same order. Do not time result hashing.
    print("Warming up CPU workloads...", flush=True)
    measure(checks)
    trials = []
    for n in range(repeats):
        print(f"CPU sample {n + 1} of {repeats}", flush=True)
        trials.append(measure(checks))
    stages = summarize(trials)
    if renders:
        exe = engine.find_blender()
        if not exe:
            raise ValueError("Blender not found. Set PLANFILM_BLENDER.")
        samples = []
        for n in range(renders):
            target = folder / f"stills-{n + 1}"
            print(f"Rendering pair {n + 1} of {renders}", flush=True)
            samples.append(benchmark_render.render_once(exe, film, target))
            lines = (target / "blender.log").read_text(encoding="utf-8").splitlines()
            version = next((line for line in lines if line.startswith("Blender ") and
                            line[8:9].isdigit()), "unknown")
            devices = {"OPTIX", "CUDA", "HIP", "METAL", "ONEAPI", "CPU"}
            backend = next((line.split()[-1] for line in lines if line.startswith("PlanFilm: ")
                            and line[10:] in devices), "unknown")
            settings = dict(version=version, backend=backend, seed=benchmark_render.SEED,
                            preset=list(film_style.FILM_SIZES[benchmark_render.QUALITY]))
            if conditions.setdefault("renderer", settings) != settings:
                raise ValueError("Blender settings changed during the run.")
        stages.update(summarize(samples))
    return dict(conditions=conditions, stages=stages)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="New output directory, e.g. local/perf-before")
    parser.add_argument("--repeat", type=int, default=5, help="CPU samples after warm-up")
    parser.add_argument("--render", type=int, default=0, metavar="PAIRS", help="720p Blender pairs")
    parser.add_argument("--compare", type=Path, help="Directory of a previous run")
    parser.add_argument("--max-slowdown", type=float, help="Optional local median limit in percent")
    args = parser.parse_args()
    if args.repeat < 1 or args.render < 0:
        parser.error("Use at least one repeat and a non-negative render count.")
    if args.max_slowdown is not None and (not args.compare or not 0 <= args.max_slowdown < float("inf")):
        parser.error("--max-slowdown needs --compare and a finite non-negative percent.")
    name = "benchmark.json"
    previous = json.loads((args.compare / name).read_text(encoding="utf-8")) if args.compare else None
    report = run(args.folder, args.repeat, args.render)
    (args.folder / name).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if compare(report, previous, args.max_slowdown) else 1


if __name__ == "__main__":
    sys.exit(main())
