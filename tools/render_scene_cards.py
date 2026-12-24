"""Rebuild the scene chooser with the same models, cameras and shaders as Studio."""

import argparse
import copy
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from planfilm.agents import read_plan  # noqa: E402
from planfilm.engine import find_blender, write  # noqa: E402
from planfilm.furniture.furnishings import FURNISHINGS  # noqa: E402

CAMERAS = {
    "model": {"eye": [4.71, 3.99, 1.21], "target": [1.94, 5.54, 0.49], "lens": 32},
    "detail": {"eye": [3.49, 4.27, 0.85], "target": [2.04, 4.61, 0.36], "lens": 42},
}
LIGHTS = ("day", "cinema")


def cards(plan):
    for style in FURNISHINGS:
        for shot, camera in CAMERAS.items():
            scene = copy.deepcopy(plan)
            scene.update(furnishing=style, environment="ege")
            scene["floors"][0]["camera"] = camera
            yield f"{shot}-{style}", scene, True
        for light in LIGHTS:
            yield (
                f"light-{light}-{style}",
                dict(plan, furnishing=style, environment="ege"),
                light == "cinema",
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", help="Optional subset of card IDs")
    parser.add_argument(
        "--lighting", action="store_true", help="Build only the light comparison pairs"
    )
    parser.add_argument("--out", type=Path, default=ROOT / "web" / "catalog")
    parser.add_argument("--samples", type=int)
    args = parser.parse_args()
    exe, ffmpeg = find_blender(), shutil.which("ffmpeg")
    if not exe or not ffmpeg:
        raise SystemExit("Install Blender and FFmpeg first.")

    materials = Path(os.environ.get("PLANFILM_MATERIALS", ROOT / "local" / "materials"))
    for name in ("linen", "veneer", "stone", "plaster", "rug", "oak"):
        for role in ("color", "height", "roughness"):
            if not (materials / name / (role + ".jpg")).is_file():
                raise SystemExit(
                    "Install the scanned material pack with tools/fetch_materials.py --install"
                )
    target = args.out.resolve()
    target.mkdir(parents=True, exist_ok=True)
    plan = read_plan(ROOT / "examples" / "avlu.json")
    with tempfile.TemporaryDirectory() as td:
        folder = Path(td)
        for name, scene, cinema in cards(plan):
            if args.lighting and not name.startswith("light-"):
                continue
            if args.names and name not in args.names:
                continue
            print(name, flush=True)
            source, frame = folder / "scene.json", folder / (name + ".png")
            write(source, scene)
            cmd = [
                str(exe),
                "--background",
                "--quiet",
                "--factory-startup",
                "--disable-autoexec",
                "--python-exit-code",
                "1",
                "--python",
                str(ROOT / "planfilm" / "blender_scene.py"),
                "--",
                "--plan",
                str(source),
                "--out",
                str(frame),
                "--view",
                "interior",
                "--width",
                "864",
                "--samples",
                str(args.samples or (32 if name.startswith("detail-") else 20)),
            ]
            if cinema:
                cmd.append("--cinema")
            subprocess.run(cmd, cwd=folder, check=True, stdout=subprocess.DEVNULL)
            subprocess.run(
                [
                    ffmpeg,
                    "-v",
                    "error",
                    "-y",
                    "-i",
                    str(frame),
                    "-frames:v",
                    "1",
                    "-c:v",
                    "libwebp",
                    "-quality",
                    "93",
                    "-compression_level",
                    "6",
                    str(target / (name + ".webp")),
                ],
                cwd=folder,
                check=True,
            )


if __name__ == "__main__":
    main()
