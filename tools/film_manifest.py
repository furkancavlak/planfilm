"""Write planfilm/film_files.json: the exact files the "Taş ev filmi" pack downloads.

For maintainers. Reads the fetch.json records that tools/asset_fetch.py leaves in an
asset folder (default local/assets), so every entry carries the size and SHA-256 of a
file that was downloaded and looked at. Nothing is contacted.

    python tools/film_manifest.py [asset folder]
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import fetch_materials  # noqa: E402

PACK = "akdeniz"
TEXTURES = ["polyhaven/clay_roof_tiles_02", "polyhaven/rustic_stone_wall", "polyhaven/clay_plaster"]
MODELS = []
MATERIALS = ["linen", "oak", "plaster", "rug", "stone", "veneer"]
ROLES = {"color", "roughness", "displacement"}
SKY = dict(
    path="materials/daylight/afternoon.hdr",
    url="https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloppenheim_06_puresky_2k.hdr",
    size=4434394, sha256="99451201586489ef3288c97bfac2a2ac232a5491c51a1faf0ec8ea39f3ccd533", page="https://polyhaven.com/a/kloppenheim_06_puresky",
)


def main():
    assets = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "local/assets"
    pack = json.loads((ROOT / f"planfilm/packs/{PACK}.json").read_text(encoding="utf-8"))
    files, sets = {}, []

    def add(key, only=None):
        record = json.loads((assets / key / "fetch.json").read_text(encoding="utf-8"))
        assert record["licence"] == "CC0-1.0", key
        for name, row in record["files"].items():
            if only is None or name in only:
                files[f"assets/{key}/{name}"] = dict(
                    path=f"assets/{key}/{name}", url=row["url"], size=row["size"],
                    sha256=row["sha256"], page=record["page"],
                )
        return record

    for key in TEXTURES:
        record = json.loads((assets / key / "fetch.json").read_text(encoding="utf-8"))
        maps = {r: n for r, n in record["maps"].items() if r in ROLES}
        add(key, set(maps.values()))
        sets.append(dict(id=record["id"], source=record["source"], licence=record["licence"],
                         page=record["page"], tile_size_m=record["tile_size_m"],
                         maps={r: f"{key}/{n}" for r, n in maps.items()}))
    for spec in pack["assets"].values():
        add("/".join(spec["file"].split("/")[:2]))
    for scan in pack["scans"].values():
        for role in ("color", "roughness", "height"):
            if role in scan:
                key, name = scan[role].rsplit("/", 1)
                add(key, {name})
    for key in MODELS:
        add(key)
    meta = {}
    for key in MATERIALS:
        for name, page, url, size, digest in fetch_materials.entries(key):
            path = f"materials/{key}/{name}"
            files[path] = dict(path=path, url=url, size=size, sha256=digest, page=page)
        page, _, width, _ = fetch_materials.TEXTURES[key]
        meta[f"materials/{key}/meta.json"] = dict(size_m=width, source=page, license="CC0-1.0")
    files[SKY["path"]] = SKY
    out = dict(licence="CC0-1.0", files=list(files.values()), textures=sets, meta=meta)
    (ROOT / "planfilm/film_files.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(files), "files", round(sum(f["size"] for f in files.values()) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
