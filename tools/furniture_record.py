"""Write the record of a new piece of furniture: planfilm/furniture/models/<id>.json.

For maintainers. Reads the fetch.json that tools/asset_fetch.py leaves beside a downloaded
model, so the size and SHA-256 are those of the files that were looked at. Nothing is
contacted. An existing record is not replaced.

    python tools/asset_fetch.py model 1k sofa_04
    python tools/furniture_record.py sofa_04 --type sofa --pack klasik iskandinav
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from planfilm.furniture import packs  # noqa: E402


def record(folder, types, chosen):
    """The record of a downloaded model as a checked dict."""
    source = json.loads((folder / "fetch.json").read_text(encoding="utf-8"))
    if source["licence"] != "CC0-1.0":
        raise ValueError("Yalnız CC0 model eklenir: " + source["licence"])
    key = "polyhaven/" + folder.name
    return packs.check_model(dict(
        id=folder.name, name=source["name"], types=types, packs=chosen,
        file=f"{key}/{source['gltf']}",
        size_m=[round(v / 1000, 3) for v in source["api_dimensions_mm"]],
        source=source["source"], licence=source["licence"], page=source["page"],
        triangles=source["polycount"], authors=source["authors"],
        preview=f"https://cdn.polyhaven.com/asset_img/thumbs/{folder.name}.png?width=256&height=256",
        files=[dict(path=f"{key}/{name}", url=row["url"], size=row["size"], sha256=row["sha256"])
               for name, row in source["files"].items()],
    ), folder.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("model")
    parser.add_argument("--type", nargs="+", required=True, choices=packs.SLOTS)
    parser.add_argument("--pack", nargs="+", required=True, choices=packs.shipped())
    args = parser.parse_args()
    out = record(packs.asset_root() / "polyhaven" / args.model, args.type, args.pack)
    path = packs.MODELS / f"{args.model}.json"
    with path.open("x", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print(path)


if __name__ == "__main__":
    main()
