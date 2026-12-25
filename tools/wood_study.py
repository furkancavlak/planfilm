"""Compare the four floor woods, and a proposed smoked-oak tone, on visible boards.

Plain Python, run outside Blender. Renders the ground-floor interior still of a
plan with its rugs removed (so the boards fill the lower frame) for each wood under
day, golden and night, at 768 px and 16 samples with --cinema. The proposal is
rendered through a temporary in-memory override of looks.FLOORS["smoked"];
planfilm/materials/looks.py itself is never written.

Board pixels are those whose colour changes between the oak and walnut renders of
the same light. stats.json gives, per image, their mean luminance and R/B warmth.
"""

import argparse
import html
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from planfilm.engine import find_blender  # noqa: E402

WOODS = ("oak", "walnut", "ash", "smoked", "smoked-proposal")
LIGHTS = ("day", "golden", "night")
PROPOSAL = ("6e6257", "75685c", "685c52", "7b6d60")

OVERRIDE = (
    "import sys, importlib.util; "
    "spec = importlib.util.spec_from_file_location('looks', r'{path}'); "
    "mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); "
    "label = mod.FLOORS['smoked'][0]; mod.FLOORS['smoked'] = (label, {tones!r}); "
    "sys.modules['planfilm.materials.looks'] = mod"
)


def render(blender, plan, out, label, proposal):
    plan_path = out / f"{label}.json"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    image = out / f"{label}.png"
    command = [blender, "--background", "--factory-startup", "--python-exit-code", "1"]
    if proposal:
        expr = OVERRIDE.format(path=ROOT / "planfilm/materials/looks.py", tones=PROPOSAL)
        command += ["--python-expr", expr]
    command += [
        "--python", str(ROOT / "planfilm" / "blender_scene.py"), "--",
        "--plan", str(plan_path), "--out", str(image), "--floor", "0",
        "--view", "interior", "--width", "768", "--samples", "16", "--cinema",
    ]
    with (out / f"{label}.log").open("wb") as log:
        code = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT).returncode
    if code or not image.is_file():
        raise RuntimeError(f"Blender failed for {label}")
    return image


def load(path):
    import numpy as np
    from PIL import Image

    with Image.open(path) as image:
        return np.asarray(image.convert("RGB"), dtype=np.float64) / 255


def main():
    import numpy as np

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--environment", help="Optional environment key for the still")
    args = parser.parse_args()
    blender = find_blender()
    base = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    base.pop("look", None)
    if args.environment:
        base["environment"] = args.environment
    else:
        base.pop("environment", None)
    for level in base["floors"]:
        level["items"] = [it for it in level.get("items", []) if it["kind"] != "rug"]
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    for light in LIGHTS:
        for wood in WOODS:
            floor = "smoked" if wood == "smoked-proposal" else wood
            plan = dict(base, look={"floor": floor, "light": light})
            render(blender, plan, out, f"{wood}-{light}", wood == "smoked-proposal")
    weights = np.array([0.2126, 0.7152, 0.0722])
    stats = {}
    for light in LIGHTS:
        oak, walnut = load(out / f"oak-{light}.png"), load(out / f"walnut-{light}.png")
        mask = np.abs((oak - walnut) @ weights) > 0.04
        for wood in WOODS:
            rgb = load(out / f"{wood}-{light}.png")[mask]
            mean = rgb.mean(0)
            stats[f"{wood}-{light}"] = {
                "board_pixels": float(mask.mean()),
                "board_luminance": float((rgb @ weights).mean()),
                "board_warmth": float(mean[0] / max(mean[2], 1e-6)),
            }
    (out / "stats.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    rows = []
    for light in LIGHTS:
        cells = "".join(
            f'<figure><img src="{w}-{light}.png" alt=""><figcaption>{html.escape(w)} · '
            f"boards L {stats[f'{w}-{light}']['board_luminance']:.3f} · "
            f"R/B {stats[f'{w}-{light}']['board_warmth']:.2f}</figcaption></figure>"
            for w in WOODS
        )
        rows.append(f"<h2>{light}</h2><div class=row>{cells}</div>")
    (out / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Floor woods</title>'
        "<style>body{font:14px system-ui;background:#151515;color:#eee;margin:1rem}"
        ".row{display:grid;grid-template-columns:repeat(5,1fr);gap:.5rem}figure{margin:0}"
        "img{width:100%;display:block}</style><h1>Floor woods</h1>"
        f"<p>Proposed smoked tones: {', '.join(PROPOSAL)}</p>" + "".join(rows) + "</html>",
        encoding="utf-8",
    )
    # A strip: the board region of each wood under day, side by side.
    from PIL import Image

    tiles = []
    for light in LIGHTS:
        row = [Image.open(out / f"{w}-{light}.png").convert("RGB") for w in WOODS]
        h = row[0].height
        crop = [im.crop((0, h // 2, im.width, h)).resize((300, 150)) for im in row]
        tiles.append(crop)
    strip = Image.new("RGB", (300 * len(WOODS), 150 * len(LIGHTS)))
    for r, crop in enumerate(tiles):
        for c, tile in enumerate(crop):
            strip.paste(tile, (c * 300, r * 150))
    strip.save(out / "strip.png")


if __name__ == "__main__":
    main()
