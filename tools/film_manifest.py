"""Write planfilm/furniture/film_files.json: the room textures and the sky every finished film uses.

Models, fabrics and outside walls are not in it: they stand in their own records
(tools/furniture_record.py, tools/surface_record.py).

For maintainers. The sizes and SHA-256 are those of tools/fetch_materials.py. Nothing is contacted.

    python tools/film_manifest.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import fetch_materials  # noqa: E402

MATERIALS = ["linen", "oak", "plaster", "rug", "stone", "veneer"]
SKY = dict(
    path="materials/daylight/afternoon.hdr",
    url="https://dl.polyhaven.org/file/ph-assets/HDRIs/hdr/2k/kloppenheim_06_puresky_2k.hdr",
    size=4434394, sha256="99451201586489ef3288c97bfac2a2ac232a5491c51a1faf0ec8ea39f3ccd533", page="https://polyhaven.com/a/kloppenheim_06_puresky",
)


def main():
    files = {}
    meta = {}
    for key in MATERIALS:
        for name, page, url, size, digest in fetch_materials.entries(key):
            path = f"materials/{key}/{name}"
            files[path] = dict(path=path, url=url, size=size, sha256=digest, page=page)
        page, _, width, _ = fetch_materials.TEXTURES[key]
        meta[f"materials/{key}/meta.json"] = dict(size_m=width, source=page, license="CC0-1.0")
    files[SKY["path"]] = SKY
    out = dict(licence="CC0-1.0", files=list(files.values()), meta=meta)
    (ROOT / "planfilm/furniture/film_files.json").write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(len(files), "files", round(sum(f["size"] for f in files.values()) / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
