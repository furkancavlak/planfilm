"""Surfaces from free libraries: walls, roofs and floors, each a record of its own.

Pure data and checks, standard library only. A record is ``planfilm/materials/surfaces/<id>.json``::

    {"id": "dark_planks", "name": "Dark Planks", "kind": "wall", "facades": ["iskandinav"],
     "size_m": [2.0, 2.0], "maps": {"color": "polyhaven/dark_planks/..._diff_1k.jpg", ...},
     "source": "polyhaven", "licence": "CC0-1.0", "page": "https://...", "preview": "https://...",
     "files": [{"path": "polyhaven/dark_planks/...", "url": "https://...", "size": 1, "sha256": "..."}]}

``size_m`` is the real size of the picture, ``facades`` the exteriors that use the surface
without being asked; those come with the film pack, any other is downloaded by its id. A new
surface is a new record, not new code (``tools/surface_record.py`` writes it). A user's own
records live in ``local/surfaces`` (or ``PLANFILM_SURFACES``) with their files beside them and
never leave the computer.
"""

import json
import os
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
FOLDER = PACKAGE / "surfaces"
KINDS = ("wall", "roof", "floor")
MAPS = ("color", "roughness", "displacement")


def asset_root():
    if os.getenv("PLANFILM_ASSETS"):
        return Path(os.environ["PLANFILM_ASSETS"]).expanduser().resolve()
    return PACKAGE.parents[1] / "local" / "assets"


def own_folder():
    """Where the user's own surfaces are; it need not exist."""
    if os.getenv("PLANFILM_SURFACES"):
        return Path(os.environ["PLANFILM_SURFACES"]).expanduser().resolve()
    return PACKAGE.parents[1] / "local" / "surfaces"


def records():
    """{id: record} of every surface; a shipped one wins. ValueError names a broken record."""
    out = {}
    for folder in (own_folder(), FOLDER):
        for path in sorted(folder.glob("*.json")):
            try:
                record = json.loads(path.read_text(encoding="utf-8"))
            except ValueError as error:
                raise ValueError(f"Kaplama kaydı okunamadı: {path.stem}") from error
            out[path.stem] = check(record, path.stem)
    return out


def defaults():
    """The records a facade uses without being asked."""
    return {name: record for name, record in records().items() if record["facades"]}


def maps(name):
    """({map: path} of the files that are here, width in m), or None without the colour."""
    record = records().get(name)
    if record is None:
        return None
    found = {}
    for role, file in record["maps"].items():
        path = next((p for p in (own_folder() / file, asset_root() / file) if p.is_file()), None)
        if path:
            found[role] = path
    return (found, float(record["size_m"][0])) if "color" in found else None


def check(record, name):
    """Raise ValueError unless ``record`` is a well-formed surface record called ``name``."""

    def need(condition, message):
        if not condition:
            raise ValueError(f"Kaplama kaydı {name}: {message}")

    need(isinstance(record, dict) and record.get("id") == name, "id")
    for key in ("name", "source", "licence"):
        need(isinstance(record.get(key), str) and record[key].strip(), key)
    need(record.get("kind") in KINDS, "kind")
    facades = record.get("facades")
    need(isinstance(facades, list) and all(isinstance(f, str) for f in facades), "facades")
    size = record.get("size_m")
    need(isinstance(size, list) and len(size) == 2 and all(
        type(v) in (int, float) and 0.05 <= v <= 50 for v in size), "size_m")
    pictures = record.get("maps")
    need(isinstance(pictures, dict) and "color" in pictures and set(pictures) <= set(MAPS), "maps")
    need(all(_relative(v) for v in pictures.values()), "maps path")
    files = record.get("files", [])
    need(isinstance(files, list), "files")
    for row in files:
        need(isinstance(row, dict) and _relative(row.get("path")), "files path")
        need(isinstance(row.get("url"), str) and row["url"].startswith("https://"), "files url")
        need(type(row.get("size")) is int and row["size"] > 0, "files size")
        need(isinstance(row.get("sha256"), str) and len(row["sha256"]) == 64, "files sha256")
    return record


def _relative(value):
    if not isinstance(value, str) or not value or len(value) > 300:
        return False
    path = Path(value)
    return not path.is_absolute() and ".." not in path.parts and ":" not in value
