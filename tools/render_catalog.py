"""Generate Studio's WebP catalogue from the public Avlu scene."""

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from planfilm.agents import read_plan  # noqa: E402
from planfilm.engine import find_blender, write  # noqa: E402
from planfilm.landscape.environments import ENVIRONMENTS
from planfilm.furniture.furnishings import FURNISHINGS  # noqa: E402


def shots():
    yield (
        {"furnishing": "avlu", "environment": "avlu"},
        {
            285: "environment-avlu.webp",
            685: "furnishing-avlu.webp",
        },
    )
    for garden in ENVIRONMENTS:
        if garden != "avlu":
            yield {"furnishing": "avlu", "environment": garden}, {285: f"environment-{garden}.webp"}
    for style in FURNISHINGS:
        if style != "avlu":
            yield {"furnishing": style, "environment": "avlu"}, {685: f"furnishing-{style}.webp"}


def main():
    parser = argparse.ArgumentParser(
        description="Stüdyo için Avlu sahnesinden WebP önizlemeleri üretir.",
    )
    parser.add_argument(
        "--keep-avlu",
        action="store_true",
        help="Mevcut iki Avlu önizlemesini korur.",
    )
    args = parser.parse_args()
    exe = find_blender()
    if not exe:
        raise SystemExit("Blender kurulumunu kontrol edin.")
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise SystemExit("FFmpeg kurulumunu kontrol edin.")
    target = ROOT / "web" / "catalog"
    target.mkdir(parents=True, exist_ok=True)
    local = ROOT / "local"
    local.mkdir(exist_ok=True)
    example = read_plan(ROOT / "examples" / "avlu.json")
    with tempfile.TemporaryDirectory(prefix="catalog-independent-", dir=local) as tmp:
        folder = Path(tmp)
        source = folder / "plan.json"
        for setup, outputs in shots():
            if args.keep_avlu and setup["environment"] == setup["furnishing"] == "avlu":
                outputs = {
                    frame: name for frame, name in outputs.items() if not (target / name).is_file()
                }
                if not outputs:
                    continue
            print(", ".join(outputs.values()), flush=True)
            write(source, dict(example, **setup))
            frames = ",".join(map(str, outputs))
            subprocess.run(
                [
                    str(exe),
                    "--background",
                    "--quiet",
                    "--factory-startup",
                    "--disable-autoexec",
                    "--python-exit-code",
                    "1",
                    "--python",
                    str(ROOT / "planfilm" / "blend_tour.py"),
                    "--",
                    "--plan",
                    str(source),
                    "--out",
                    str(folder / "frame"),
                    "--walk",
                    "--width",
                    "576",
                    "--samples",
                    "8",
                    "--frames",
                    frames,
                ],
                cwd=folder,
                check=True,
            )
            for index, name in outputs.items():
                frame, webp = folder / f"frame.{index}.png", folder / name
                subprocess.run(
                    [
                        ffmpeg,
                        "-hide_banner",
                        "-loglevel",
                        "error",
                        "-y",
                        "-i",
                        str(frame),
                        "-frames:v",
                        "1",
                        "-c:v",
                        "libwebp",
                        "-quality",
                        "86",
                        "-compression_level",
                        "6",
                        str(webp),
                    ],
                    cwd=folder,
                    check=True,
                )
                webp.replace(target / name)
                frame.unlink()


if __name__ == "__main__":
    main()
