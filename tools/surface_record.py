"""Write the record of a new surface: planfilm/materials/surfaces/<id>.json.

For maintainers. Reads the fetch.json that tools/asset_fetch.py leaves beside a downloaded
texture, so the size and SHA-256 are those of the files that were looked at. Nothing is
contacted. An existing record is not replaced.

    python tools/asset_fetch.py texture polyhaven 1k dark_planks
    python tools/surface_record.py dark_planks --kind wall --facade iskandinav modern
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from planfilm.materials import surfaces  # noqa: E402


def record(folder, kind, facades):
    """The record of a downloaded texture as a checked dict."""
    source = json.loads((folder / "fetch.json").read_text(encoding="utf-8"))
    if source["licence"] != "CC0-1.0":
        raise ValueError("Yalnız CC0 kaplama eklenir: " + source["licence"])
    key = f"{source['source']}/{folder.name}"
    maps = {role: source["maps"][role] for role in surfaces.MAPS if role in source["maps"]}
    return surfaces.check(dict(
        id=folder.name, name=source["name"], kind=kind, facades=facades,
        size_m=source["tile_size_m"], maps={role: f"{key}/{name}" for role, name in maps.items()},
        source=source["source"], licence=source["licence"], page=source["page"],
        preview=f"https://cdn.polyhaven.com/asset_img/thumbs/{folder.name}.png?width=256&height=256",
        files=[dict(path=f"{key}/{name}", **{k: source["files"][name][k] for k in ("url", "size", "sha256")})
               for name in maps.values()],
    ), folder.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("surface")
    parser.add_argument("--kind", required=True, choices=surfaces.KINDS)
    parser.add_argument("--facade", nargs="*", default=[], help="exteriors that use it without being asked")
    args = parser.parse_args()
    out = record(surfaces.asset_root() / "polyhaven" / args.surface, args.kind, args.facade)
    surfaces.FOLDER.mkdir(exist_ok=True)
    path = surfaces.FOLDER / f"{args.surface}.json"
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(path)


if __name__ == "__main__":
    main()
