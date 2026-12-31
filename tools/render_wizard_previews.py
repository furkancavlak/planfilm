"""Sample photos for the request wizard: one Blender render per answer, same house and camera.

The wizard shows these next to the plan so a click on "Ceviz" or "Altın saat" changes the
picture at once. They are samples of the Avlu example ("Örnek oda"), never the user's plan.

    .venv/Scripts/python.exe tools/render_wizard_previews.py            # everything missing
    .venv/Scripts/python.exe tools/render_wizard_previews.py --group room --force
    .venv/Scripts/python.exe tools/render_wizard_previews.py --list

Groups (file names under web/catalog/preview/):
    room-<floor|base>-<walls|base>  interior without the rug, default still camera, draft light (5 x 7)
    light-<id>                      same camera, each light preset              (5)
    pack-<id>                       furniture pack, the "model" card camera     (4)
    facade-<id|base>                exterior, walk frame 340                    (5)
    env-<facade|base>-<environment> the same exterior in every environment      (5 x 10)
    env-<facade|base>-<env>-pool    the same garden with the reflecting pool     (5 x 10)

The two film-<id> pictures of the ready-made looks are frames of the closing view of an edited
film (invented houses, 864 px); this script does not draw them.

"base" means the answer "Değiştirme": the example as it is. light-base is room-base-base
and pack-base is the existing model-<style> card, so neither is rendered twice.
Renders run one after another (one Blender at a time). manifest.json records every
file with its scene choices, camera, render seconds and size.
"""

import argparse
import copy
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools"))
from planfilm.materials import looks
from planfilm.agents.contract import read_plan
from planfilm.engine import find_blender, write  # noqa: E402
from planfilm.landscape.environments import ENVIRONMENTS
from render_scene_cards import CAMERAS  # noqa: E402

OUT = ROOT / "web" / "catalog" / "preview"
WIDTH = 864
SAMPLES = 20
WALK_FRAME = 340
PACKS = ("iskandinav", "klasik", "endustriyel", "akdeniz")
FACADES = [name for name in looks.FACADES if name != "villa"]  # the wizard does not offer the villa yet


def jobs():
    """(name, group, choices, view): every preview the wizard can show, in render order."""
    for floor in ("base", *looks.FLOORS):
        for walls in ("base", *looks.WALLS):
            look = {k: v for k, v in (("floor", floor), ("walls", walls)) if v != "base"}
            yield f"room-{floor}-{walls}", "room", {"look": look}, "interior"
    for light in looks.LIGHTS:
        yield f"light-{light}", "light", {"look": {"light": light}}, "interior"
    for facade in ("base", *FACADES):
        yield f"facade-{facade}", "facade", ({} if facade == "base" else {"look": {"facade": facade}}), "walk"
    for pack in PACKS:
        yield f"pack-{pack}", "pack", {"pack": pack}, "model"
    # Çevre step: the facade confirmed one step earlier stays on the house in every garden.
    for facade in ("base", *FACADES):
        for environment in ENVIRONMENTS:
            choices = {"environment": environment}
            if facade != "base":
                choices["look"] = {"facade": facade}
            yield f"env-{facade}-{environment}", "env", choices, "walk"
    # "Havuz ekle" in the Çevre step: the same gardens with site.pool, so the click shows it.
    for facade in ("base", *FACADES):
        for environment in ENVIRONMENTS:
            choices = {"environment": environment, "site": {"pool": True}}
            if facade != "base":
                choices["look"] = {"facade": facade}
            yield f"env-{facade}-{environment}-pool", "pool", choices, "walk"


def scene_for(plan, choices, view):
    scene = copy.deepcopy(plan)
    scene.pop("look", None)
    scene.pop("pack", None)
    scene.update(copy.deepcopy(choices))
    if view == "interior":
        # The salon rug hides most of the floor; the finish sample shows the planks bare.
        for level in scene["floors"]:
            level["items"] = [item for item in level.get("items", []) if item.get("kind") != "rug"]
    if view == "model":
        # Same framing, style and environment as the model-<style> cards, so a pack sits
        # next to its style card without a camera jump.
        scene.update(furnishing="avlu", environment="ege")
        scene["floors"][0]["camera"] = CAMERAS["model"]
    return scene


def command(blender, view, source, frame):
    if view == "walk":
        script, extra = "blend_tour.py", ["--walk", "--frames", str(WALK_FRAME)]
    else:
        script, extra = "blender_scene.py", ["--view", "interior"]
        if view == "model":
            extra.append("--cinema")
    return [
        str(blender), "--background", "--quiet", "--factory-startup", "--disable-autoexec",
        "--python-exit-code", "1", "--python", str(ROOT / "planfilm" / script), "--",
        "--plan", str(source), "--out", str(frame), "--width", str(WIDTH),
        "--samples", str(SAMPLES), *extra,
    ]


# The 100 garden views (with and without the pool) share one folder budget (about 8 MB in all) with the rest.
QUALITY = {"env": 72, "pool": 72}


def to_webp(png, target, quality=80):
    from PIL import Image

    with Image.open(png) as image:
        image.convert("RGB").save(target, "WEBP", quality=quality, method=6)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="Optional subset of preview names")
    parser.add_argument("--group", choices=("room", "light", "facade", "pack", "env", "pool"), action="append")
    parser.add_argument("--force", action="store_true", help="Render again even if the file exists")
    parser.add_argument("--list", action="store_true", help="Print the matrix and exit")
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args()
    todo = [j for j in jobs() if (not args.group or j[1] in args.group) and (not args.names or j[0] in args.names)]
    if args.list:
        for name, group, choices, view in todo:
            print(name, group, view, json.dumps(choices, ensure_ascii=False))
        return
    blender = find_blender()
    if not blender:
        raise SystemExit("Blender bulunamadı.")
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest_path = out / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.is_file() else {}
    plan = read_plan(ROOT / "examples" / "avlu.json")
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        for name, group, choices, view in todo:
            target = out / (name + ".webp")
            if target.is_file() and not args.force:
                continue
            source, frame = folder / (name + ".json"), folder / (name + ".png")
            write(source, scene_for(plan, choices, view))
            start = time.monotonic()
            log = folder / (name + ".log")
            with log.open("wb") as handle:
                code = subprocess.run(command(blender, view, source, frame), cwd=folder, stdout=handle,
                                      stderr=subprocess.STDOUT).returncode
            rendered = folder / f"{name}.{WALK_FRAME}.png" if view == "walk" else frame
            if code or not rendered.is_file():
                print(log.read_text(encoding="utf-8", errors="replace")[-2000:])
                raise SystemExit(f"Blender failed for {name}")
            to_webp(rendered, target, QUALITY.get(group, 80))
            seconds = round(time.monotonic() - start, 1)
            manifest[name] = dict(group=group, choices=choices, camera=view, rug=view != "interior", width=WIDTH, samples=SAMPLES,
                                  quality=QUALITY.get(group, 80),
                                  seconds=seconds, bytes=target.stat().st_size,
                                  rendered=time.strftime("%Y-%m-%d %H:%M"))
            manifest_path.write_text(json.dumps(dict(sorted(manifest.items())), ensure_ascii=False, indent=1) + "\n",
                                     encoding="utf-8")
            print(f"{name} {seconds}s {target.stat().st_size // 1024} KB", flush=True)
            rendered.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
