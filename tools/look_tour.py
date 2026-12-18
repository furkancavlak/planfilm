"""Render sampled tour frames for a matrix of looks and build a contact sheet.

Plain Python, run outside Blender. Each job renders a few frames of one tour mode
through planfilm/blend_tour.py at draft settings (768 px, 5 samples), the way the
Studio samples a draft.

    .venv/Scripts/python.exe tools/look_tour.py --plan examples/avlu.json \
        --out local/yonetmen-1217/look-tour
"""

import argparse
import html
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from look_study import measure  # noqa: E402
from planfilm.engine import find_blender  # noqa: E402

LOOKS = {
    "legacy": {},
    "day-oak": {"floor": "oak", "light": "day"},
    "morning-oak": {"floor": "oak", "light": "morning"},
    "golden-oak": {"floor": "oak", "light": "golden"},
    "dusk-walnut": {"floor": "walnut", "light": "dusk"},
    "night-walnut": {"floor": "walnut", "light": "night"},
    "sage-walls": {"walls": "sage"},
}

# mode: (blend_tour flag or None, frames). The walk frames are the opening plan
# drawing, the exterior, the entry and two rooms (drafts.samples picks 155, 362
# and a ranked interior frame for this plan).
MODES = {
    "walk": ("--walk", [30, 155, 362, 740, 1000]),
    "exterior": ("--exterior", [20, 103]),
    "showcase": ("--showcase", [92, 332, 530]),
    "explore": ("--explore", [104, 318, 526]),
    "tour": (None, [30, 61, 187, 310]),
}
DEFAULT_JOBS = [
    *(("walk", name) for name in LOOKS if name != "morning-oak"),
    ("walk", "morning-oak"),
    ("exterior", "golden-oak"),
    ("exterior", "dusk-walnut"),
]


def render(blender, plan, out, label, mode, frames, samples=5, width=768):
    flag, default = MODES[mode] if mode in MODES else (mode, frames)
    frames = frames or default
    plan_path = out / f"{label}.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    command = [
        blender, "--background", "--factory-startup", "--python-exit-code", "1",
        "--python", str(ROOT / "planfilm" / "blend_tour.py"), "--",
        "--plan", str(plan_path), "--out", str(out / f"{label}.png"),
        "--width", str(width), "--samples", str(samples),
        "--frames", ",".join(map(str, frames)),
    ]
    if flag:
        command.insert(command.index("--frames"), flag)
    started = time.perf_counter()
    with (out / f"{label}.log").open("wb") as log:
        result = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    seconds = time.perf_counter() - started
    images = [out / f"{label}.{n:03}.png" for n in frames]
    if result.returncode or not all(p.is_file() for p in images):
        raise RuntimeError(f"Blender failed for {label}. See {out / (label + '.log')}")
    return images, seconds


def contact_sheet(out, rows):
    blocks = []
    for label, info in rows.items():
        cards = "".join(
            f'<figure><a href="{html.escape(name)}"><img src="{html.escape(name)}" alt=""></a>'
            f"<figcaption>{html.escape(name)}<br>L {v['mean_luminance']:.3f} · "
            f"W {v['warmth'] or 0:.2f}</figcaption></figure>"
            for name, v in info["frames"].items()
        )
        blocks.append(
            f"<h2>{html.escape(label)} <small>{info['seconds']:.0f} s for "
            f"{len(info['frames'])} frames</small></h2><div class=row>{cards}</div>"
        )
    (out / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>PlanFilm tour looks</title>'
        "<style>body{font:15px system-ui;background:#161616;color:#eee;margin:1.2rem}"
        ".row{display:grid;grid-template-columns:repeat(5,1fr);gap:.6rem}"
        "figure{margin:0}img{width:100%;display:block}h2{font-size:1rem;margin:1.4rem 0 .4rem}"
        "small{color:#999;font-weight:400}</style><h1>PlanFilm tour looks</h1>"
        + "".join(blocks)
        + "</html>",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--jobs", help="Comma list of mode:look, e.g. walk:legacy,exterior:dusk-walnut")
    parser.add_argument("--frames", help="Override frames, comma separated")
    parser.add_argument("--samples", type=int, default=5)
    args = parser.parse_args()
    blender = find_blender()
    base = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    base.pop("look", None)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    jobs = [tuple(j.split(":")) for j in args.jobs.split(",")] if args.jobs else DEFAULT_JOBS
    frames = [int(f) for f in args.frames.split(",")] if args.frames else None
    stats_path = out / "stats.json"
    rows = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.is_file() else {}
    for mode, name in jobs:
        look = LOOKS[name]
        plan = dict(base, look=look) if look else dict(base)
        label = f"{mode}-{name}"
        images, seconds = render(blender, plan, out, label, mode, frames, args.samples)
        rows[label] = {
            "seconds": seconds,
            "frames": {p.name: measure(p) for p in images},
        }
        print(f"{label}: {seconds:.0f} s", flush=True)
    stats_path.write_text(json.dumps(rows, indent=2) + "\n", encoding="utf-8")
    contact_sheet(out, rows)


if __name__ == "__main__":
    main()
