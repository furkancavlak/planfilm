"""Draw the same twelve film frames again and put them on one board.

Four facades from outside and from inside, each with its own furniture pack, and four
gardens. Run it before and after a change to light, colour, material, garden or camera and
compare the boards: a change should improve every house, not only the one being looked at.

    python tools/quality_board.py local/pano/once
    python tools/quality_board.py local/pano/sonra --beside local/pano/once

Needs Blender and the furniture packs (local/assets); a pack that is missing is written on
its frame. About four minutes with an RTX 4060 Ti.
"""

import argparse
import copy
import json
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from planfilm import brief, edit, engine, film_grade, film_style, film_titles, looks  # noqa: E402
from planfilm.environments import ENVIRONMENTS  # noqa: E402

# facade -> furniture pack, and garden -> facade of the house that stands in it.
HOUSES = {"modern": "iskandinav", "ege": "akdeniz", "bodrum": "klasik", "iskandinav": "endustriyel"}
GARDENS = {"lavanta": "bodrum", "japon": "modern", "sonbahar": "iskandinav", "vaha": "ege"}
TILE = (640, 360)


def cases():
    """(key, label, facade, pack, garden, subject) of the twelve frames, in board order."""
    facade = {k: v["label"] for k, v in looks.catalog()["facade"].items()}
    pack = {k: v["label"] for k, v in brief.pack_catalog().items()}
    out = [(f"dis-{f}", facade[f] + " · dışarıdan", f, p, None, "exterior") for f, p in HOUSES.items()]
    out += [(f"ic-{f}", facade[f] + " · " + pack[p], f, p, None, "room") for f, p in HOUSES.items()]
    out += [
        (f"cevre-{g}", ENVIRONMENTS[g]["name"] + " · " + facade[f], f, HOUSES[f], g, "exterior")
        for g, f in GARDENS.items()
    ]
    return out


def dressed(plan, facade, pack, garden):
    """The plan as Studio would send it: the recommended film style where one fits."""
    plan = copy.deepcopy(plan)
    plan["pack"] = pack
    if garden:
        plan["environment"] = garden
    plan["look"] = {**plan.get("look", {}), "facade": facade}
    style = next((k for k, v in film_style.PRESETS.items() if v["look"]["facade"] == facade), None)
    return film_style.apply(plan, style) if style else {**plan, "opening": "staged"}


def frame_of(cuts, subject):
    """Middle of the closing view, or of the first room."""
    rows = [(s, m) for s, m in zip(cuts, edit.middles(cuts)) if s.subject == subject]
    return (rows[-1] if subject == "exterior" else rows[0])[1]


def draw(exe, plan, folder, wanted, width, samples):
    """Render ``wanted`` ({key: subject}) of one plan into ``folder``; returns seconds."""
    cuts = edit.setups(plan)
    frames = {key: frame_of(cuts, subject) for key, subject in wanted.items()}
    name = next(iter(wanted))
    source, target = folder / f"{name}.json", folder / "kare.png"
    source.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    args = [str(exe), "--background", "--factory-startup", "--disable-autoexec", "--python-exit-code", "1",
            "--python", str(ROOT / "planfilm/blend_tour.py"), "--", "--plan", str(source), "--out", str(target),
            "--width", str(width), "--samples", str(samples), "--edit",
            "--frames", ",".join(str(n) for n in sorted(frames.values()))]
    started = time.monotonic()
    with (folder / f"{name}.log").open("w", encoding="utf-8") as log:
        subprocess.run(args, check=True, env=engine.child_env(), stdout=log, stderr=subprocess.STDOUT,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=900)
    for key, n in frames.items():
        file = target.with_suffix(f".{n:03}.png")
        if film_style.enabled(plan):
            setup, i = edit.locate(cuts, n)
            film_grade.grade_file(file, setup.subject, i).replace(file)
        file.replace(folder / f"{key}.png")
    return time.monotonic() - started


def board(folders, rows, font, out):
    """One board; with two folders every frame stands under its earlier self."""
    w, h, bar = *TILE, 34
    picture = Image.new("RGB", (4 * w, 3 * len(folders) * (h + bar)), (24, 32, 30))
    pen = ImageDraw.Draw(picture)
    letters = ImageFont.truetype(font, 21) if font else ImageFont.load_default(21)
    for index, (key, label, *_) in enumerate(rows):
        for k, folder in enumerate(folders):
            x, y = index % 4 * w, (index // 4 * len(folders) + k) * (h + bar)
            file = folder / f"{key}.png"
            if file.is_file():
                with Image.open(file) as im:
                    picture.paste(im.convert("RGB").resize((w, h), Image.LANCZOS), (x, y + bar))
            when = "" if len(folders) == 1 else ("Önce · ", "Sonra · ")[k]
            pen.text((x + 10, y + 5), f"{index + 1}. {when}{label}", font=letters, fill="white")
    picture.save(out, quality=90)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("out", type=Path)
    parser.add_argument("--plan", type=Path, default=ROOT / "examples/avlu.json")
    parser.add_argument("--beside", type=Path, help="folder of an earlier run to compare with")
    parser.add_argument("--only", nargs="*", help="frame keys to draw again, e.g. dis-ege ic-ege")
    parser.add_argument("--width", type=int, default=960)
    parser.add_argument("--samples", type=int, default=24)
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    folder = args.out.resolve()
    folder.mkdir(parents=True, exist_ok=True)
    exe = engine.find_blender()
    if not exe:
        sys.exit("Blender not found.")
    plan = json.loads(args.plan.read_text(encoding="utf-8"))
    present = {k: v["downloaded"] for k, v in brief.pack_catalog().items()}
    rows = [
        (key, label + ("" if present[pack] else " (model yok)"), facade, pack, garden, subject)
        for key, label, facade, pack, garden, subject in cases()
    ]
    houses = {}
    for key, _, facade, pack, garden, subject in rows:
        if not args.only or key in args.only:
            houses.setdefault((facade, pack, garden), {})[key] = subject
    for (facade, pack, garden), wanted in houses.items():
        seconds = draw(exe, dressed(plan, facade, pack, garden), folder, wanted, args.width, args.samples)
        print(", ".join(wanted), f"{seconds:.0f} s", flush=True)
    font = film_titles.font_file(exe)
    board([folder], rows, font, folder / "pano.jpg")
    if args.beside:
        board([args.beside.resolve(), folder], rows, font, folder / "once-sonra.jpg")
    print(folder / "pano.jpg")


if __name__ == "__main__":
    main()
