"""Day, morning and golden side by side for several environments.

Plain Python, run outside Blender. For each environment it renders the ground
floor interior still (cinema at 16 samples and draft at 5 samples, 768 px) and
walk frames 362 (exterior) and 740 (interior) at draft settings, for the light
presets day, morning and golden. Results go to OUT/<phase>/ with stats.json;
a contact sheet index.html and a summary ozet.png compare the phases.

    .venv/Scripts/python.exe tools/look_golden.py --plan examples/avlu.json \
        --out local/yonetmen-1217/look-golden --phase after
"""

import argparse
import html
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))

from planfilm.engine import find_blender  # noqa: E402

LIGHTS = ("day", "morning", "golden")
# "hdr" is a plan without an environment key: the photographic HDR still path.
ENVIRONMENTS = ("hdr", "avlu", "ege", "koru", "modern", "sonbahar")
SHOTS = ("cinema", "draft", "walk362", "walk740")


def measure(path):
    """Mean luminance, warmth (R/B) and the warmth of the top fifth (sky) of a PNG."""
    import numpy as np
    from PIL import Image

    with Image.open(path) as image:
        rgb = np.asarray(image.convert("RGB"), dtype=np.float64) / 255
    weights = np.array([0.2126, 0.7152, 0.0722])
    top = rgb[: rgb.shape[0] // 5].reshape(-1, 3).mean(0)
    mean = rgb.reshape(-1, 3).mean(0)
    return {
        "luminance": float((rgb @ weights).mean()),
        "warmth": float(mean[0] / max(mean[2], 1e-6)),
        "top_warmth": float(top[0] / max(top[2], 1e-6)),
    }


def plan_for(base, env, light):
    plan = dict(base, look={"floor": "oak", "light": light})
    plan.pop("environment", None)
    if env != "hdr":
        plan["environment"] = env
    return plan


def run(blender, command, log):
    with log.open("wb") as handle:
        return subprocess.run(command, cwd=ROOT, stdout=handle, stderr=subprocess.STDOUT).returncode


def still(blender, plan, out, label, cinema):
    plan_path = out / f"{label}.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    image = out / f"{label}.png"
    command = [
        blender, "--background", "--factory-startup", "--python-exit-code", "1",
        "--python", str(ROOT / "planfilm" / "blender_scene.py"), "--",
        "--plan", str(plan_path), "--out", str(image), "--floor", "0",
        "--view", "interior", "--width", "768", "--samples", "16" if cinema else "5",
    ] + (["--cinema"] if cinema else [])
    if run(blender, command, out / f"{label}.log") or not image.is_file():
        raise RuntimeError(f"Blender failed for {label}")
    return [image]


def walk(blender, plan, out, label):
    plan_path = out / f"{label}.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    command = [
        blender, "--background", "--factory-startup", "--python-exit-code", "1",
        "--python", str(ROOT / "planfilm" / "blend_tour.py"), "--",
        "--plan", str(plan_path), "--out", str(out / f"{label}.png"),
        "--width", "768", "--samples", "5", "--walk", "--frames", "362,740",
    ]
    images = [out / f"{label}.362.png", out / f"{label}.740.png"]
    if run(blender, command, out / f"{label}.log") or not all(p.is_file() for p in images):
        raise RuntimeError(f"Blender failed for {label}")
    return images


def render_phase(plan_path, out, envs, lights, workers):
    blender = find_blender()
    base = json.loads(plan_path.read_text(encoding="utf-8-sig"))
    base.pop("look", None)
    out.mkdir(parents=True, exist_ok=True)
    jobs = []
    for env in envs:
        for light in lights:
            plan = plan_for(base, env, light)
            stem = f"{env}-{light}"
            jobs.append(lambda p=plan, s=stem: still(blender, p, out, s + "-cinema", True))
            jobs.append(lambda p=plan, s=stem: still(blender, p, out, s + "-draft", False))
            jobs.append(lambda p=plan, s=stem: walk(blender, p, out, s + "-walk"))
    with ThreadPoolExecutor(workers) as pool:
        images = [p for result in pool.map(lambda job: job(), jobs) for p in result]
    stats_path = out / "stats.json"
    stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.is_file() else {}
    stats.update({p.name: measure(p) for p in images})
    stats_path.write_text(json.dumps(stats, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def shot_file(env, light, shot):
    if shot in ("cinema", "draft"):
        return f"{env}-{light}-{shot}.png"
    return f"{env}-{light}-walk.{shot[4:]}.png"


def sheet(out, phases):
    stats = {
        phase: json.loads((out / phase / "stats.json").read_text(encoding="utf-8"))
        for phase in phases
        if (out / phase / "stats.json").is_file()
    }
    parts = []
    for env in ENVIRONMENTS:
        for shot in SHOTS:
            for phase in stats:
                cells = []
                for light in LIGHTS:
                    name = shot_file(env, light, shot)
                    value = stats[phase].get(name)
                    if value is None:
                        cells.append("<figure></figure>")
                        continue
                    src = html.escape(f"{phase}/{name}")
                    cells.append(
                        f'<figure><a href="{src}"><img src="{src}" alt=""></a><figcaption>'
                        f"{light} · L {value['luminance']:.3f} · W {value['warmth']:.2f} · "
                        f"sky W {value['top_warmth']:.2f}</figcaption></figure>"
                    )
                parts.append(
                    f"<h2>{env} · {shot} · {phase}</h2><div class=row>{''.join(cells)}</div>"
                )
    (out / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Day, morning, golden</title>'
        "<style>body{font:14px system-ui;background:#151515;color:#eee;margin:1rem}"
        ".row{display:grid;grid-template-columns:repeat(3,1fr);gap:.5rem}figure{margin:0}"
        "img{width:100%;display:block}h2{font-size:.95rem;margin:1.2rem 0 .3rem}</style>"
        "<h1>Day · morning · golden</h1>" + "".join(parts) + "</html>",
        encoding="utf-8",
    )


# The owner's summary: a handful of telling rows, not the whole matrix.
SUMMARY_ROWS = (
    ("hdr", "cinema"),
    ("ege", "cinema"),
    ("ege", "walk362"),
    ("modern", "walk362"),
    ("koru", "cinema"),
    ("sonbahar", "walk362"),
)


def summary(out, phase, rows, target):
    """One PNG: the given (environment, shot) rows, columns day | morning | golden."""
    from PIL import Image, ImageDraw

    w, h, pad = 420, 236, 26
    canvas = Image.new("RGB", (pad * 6 + w * 3, pad + (h + pad) * len(rows)), (20, 20, 20))
    draw = ImageDraw.Draw(canvas)
    try:
        from PIL import ImageFont

        font = ImageFont.truetype("segoeui.ttf", 18)
    except OSError:
        font = None
    for c, light in enumerate(("Gün", "Sabah", "Altın saat")):
        draw.text((pad * 6 + c * w + 6, 2), light, fill=(235, 235, 235), font=font)
    for r, (env, shot) in enumerate(rows):
        y = pad + r * (h + pad)
        draw.text((6, y + h // 2), f"{env}\n{shot}", fill=(200, 200, 200), font=font)
        for c, light in enumerate(LIGHTS):
            path = out / phase / shot_file(env, light, shot)
            if path.is_file():
                with Image.open(path) as image:
                    tile = image.convert("RGB")
                    tile.thumbnail((w - 6, h))
                canvas.paste(tile, (pad * 6 + c * w, y))
    canvas.save(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--phase", default="after")
    parser.add_argument("--envs", default=",".join(ENVIRONMENTS))
    parser.add_argument("--lights", default=",".join(LIGHTS))
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--sheet-only", action="store_true")
    args = parser.parse_args()
    out = args.out.resolve()
    envs = args.envs.split(",")
    if not args.sheet_only:
        render_phase(args.plan, out / args.phase, envs, args.lights.split(","), args.workers)
    sheet(out, ("before", "after"))
    if (out / "after").is_dir():
        summary(out, "after", SUMMARY_ROWS, out / "ozet.png")


if __name__ == "__main__":
    main()
