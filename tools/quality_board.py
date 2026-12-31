"""Draw the same twelve film frames again and put them on one board.

Four facades from outside and from inside, each with its own furniture pack, and four
gardens. Run it before and after a change to light, colour, material, garden or camera and
compare the boards: a change should improve every house, not only the one being looked at.

    python tools/quality_board.py local/pano/once
    python tools/quality_board.py local/pano/sonra --beside local/pano/once

Needs Blender and the furniture packs (local/assets); a pack that is missing is written on
its frame. About two minutes with an RTX 4060 Ti. Each frame carries its render time, the
share of its area that is burnt to white, the share of the front its garden tree hides
(outside) and, beside an earlier board, how far it moved. Frames the program's own frame
review rejects (blank, blocked, crushed to black) are marked on the board and listed.
"""

import argparse
import base64
import copy
import json
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from planfilm.agents import art_critic, brief
from planfilm import engine, film_style, grading
from planfilm.materials import looks
from planfilm.camera import edit, film_shots  # noqa: E402
from planfilm.landscape.environments import ENVIRONMENTS

# facade -> furniture pack, and garden -> facade of the house that stands in it.
HOUSES = {"modern": "iskandinav", "ege": "akdeniz", "bodrum": "klasik", "iskandinav": "endustriyel"}
GARDENS = {"lavanta": "bodrum", "japon": "villa", "sonbahar": "iskandinav", "vaha": "ege"}
READY = ("tasvilla", "japon", "ciftlik", "beton", "konak")  # houses shown once, from outside
TILE = (640, 360)
WHITE = 215  # the view transform ends near 225: above this a white wall has lost its texture


def cases():
    """(key, label, facade, pack, garden, subject) of the seventeen frames, in board order."""
    facade = {k: v["label"] for k, v in looks.catalog()["facade"].items()}
    pack = {k: v["label"] for k, v in brief.pack_catalog().items()}
    out = [(f"dis-{f}", facade[f] + " · dışarıdan", f, p, None, "exterior") for f, p in HOUSES.items()]
    out += [(f"ic-{f}", facade[f] + " · " + pack[p], f, p, None, "room") for f, p in HOUSES.items()]
    out += [
        (f"cevre-{g}", ENVIRONMENTS[g]["name"] + " · " + facade[f], f, HOUSES.get(f, "iskandinav"), g, "exterior")
        for g, f in GARDENS.items()
    ]
    out += [(f"dis-{f}", facade[f] + " · dışarıdan", f, film_style.PACKS[f], None, "exterior") for f in READY]
    return out


def dressed(plan, facade, pack, garden):
    """The plan as Studio would send it, with the pool so that water is on the board too."""
    plan = copy.deepcopy(plan)
    plan["pack"] = pack
    if garden:
        plan["environment"] = garden
    plan["look"] = {**plan.get("look", {}), "facade": facade}
    plan["site"] = {**plan.get("site", {}), "pool": True}
    return film_style.dress(plan)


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
            grading.grade_file(file, setup.subject, i).replace(file)
        file.replace(folder / f"{key}.png")
    return time.monotonic() - started


def hidden(plan):
    """Percent of the front behind the garden's front tree in the closing view."""
    cuts = edit.setups(plan)
    return 100 * film_shots.tree_share(plan, cuts, cuts[-1])


def burnt(picture):
    """Percent of the picture where even the darkest channel is as good as white."""
    r, g, b = picture.convert("RGB").split()
    darkest = ImageChops.darker(ImageChops.darker(r, g), b).histogram()
    return 100 * sum(darkest[WHITE:]) / sum(darkest)


def faults(file, plan):
    """What the program's own frame review finds wrong enough to reject in one frame."""
    source = "data:image/png;base64," + base64.b64encode(file.read_bytes()).decode()
    found = art_critic.review_frames([{"frame": None, "src": source}], plan)
    return found["issues"] if found["review"] else []


def moved(before, after):
    """Mean difference of two pictures, in percent of the full range."""
    difference = ImageChops.difference(before.convert("RGB"), after.convert("RGB").resize(before.size))
    return sum(ImageStat.Stat(difference).mean) / 3 / 2.55


def board(folders, rows, font, out, trees=None, plan=None):
    """One board; with two folders every frame stands under its earlier self."""
    w, h, bar = *TILE, 34
    picture = Image.new("RGB", (4 * w, 3 * len(folders) * (h + bar)), (24, 32, 30))
    pen = ImageDraw.Draw(picture)
    letters, small = (
        ImageFont.truetype(font, n) if font else ImageFont.load_default(n) for n in (19, 15)
    )
    times = [json.loads(p.read_text("utf-8")) if (p := f / "times.json").is_file() else {} for f in folders]
    for index, (key, label, *_) in enumerate(rows):
        earlier = None
        for k, folder in enumerate(folders):
            x, y = index % 4 * w, (index // 4 * len(folders) + k) * (h + bar)
            file = folder / f"{key}.png"
            numbers = []
            if file.is_file():
                with Image.open(file) as im:
                    im = im.convert("RGB")
                    picture.paste(im.resize((w, h), Image.LANCZOS), (x, y + bar))
                numbers.append(f"beyaz %{burnt(im):.1f}")
                if folder == folders[-1] and key in (trees or {}):
                    numbers.append(f"ağaç %{trees[key]:.0f}")
                if key in times[k]:
                    numbers.append(f"{times[k][key]:.0f} sn")
                if earlier:
                    numbers.append(f"fark %{moved(earlier, im):.1f}")
                earlier = im
                if faults(file, plan or {}):
                    numbers.append("KUSUR")
            when = "" if len(folders) == 1 else ("Önce · ", "Sonra · ")[k]
            pen.text((x + 10, y + 5), f"{index + 1}. {when}{label}", font=letters, fill="white")
            pen.text((x + w - 10, y + 8), " · ".join(numbers), font=small, fill=(190, 205, 198), anchor="ra")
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
    record = folder / "times.json"
    times = json.loads(record.read_text("utf-8")) if record.is_file() else {}
    for (facade, pack, garden), wanted in houses.items():
        seconds = draw(exe, dressed(plan, facade, pack, garden), folder, wanted, args.width, args.samples)
        times.update(dict.fromkeys(wanted, seconds / len(wanted)))
        record.write_text(json.dumps(times), encoding="utf-8")
        print(", ".join(wanted), f"{seconds:.0f} s", flush=True)
    font = grading.font_file(exe)
    trees = {
        key: hidden(dressed(plan, facade, pack, garden))
        for key, _, facade, pack, garden, subject in rows if subject == "exterior"
    }
    board([folder], rows, font, folder / "pano.jpg", trees, plan)
    if args.beside:
        board([args.beside.resolve(), folder], rows, font, folder / "once-sonra.jpg", trees, plan)
    for key, label, *_ in rows:
        if (folder / f"{key}.png").is_file():
            for issue in faults(folder / f"{key}.png", plan):
                print(f"KUSUR {key}: {issue}")
    print(folder / "pano.jpg")


if __name__ == "__main__":
    main()
