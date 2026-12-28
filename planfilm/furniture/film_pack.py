"""The free textures and furniture of the finished film, and their download.

``film_files.json`` lists the room textures and the sky every house uses, a surface, a furniture
pack and a model name their own files in their records, each with address, size and SHA-256.
Most are CC0 files of Poly Haven, fetched straight from its download server. The stone house's
own set is MIT like the program and comes from PlanFilm's release page. Nothing else is contacted,
nothing that is downloaded is run, and a file that is already there is never overwritten.
Without them the film is still made, with textures and furniture drawn by code.

    python -m planfilm.furniture.film_pack                     what is missing
    python -m planfilm.furniture.film_pack --install           download it
    python -m planfilm.furniture.film_pack --pack klasik ...   only for this pack
    python -m planfilm.furniture.film_pack --model Sofa_01 ... one model only
    python -m planfilm.furniture.film_pack --surface dark_planks ... one wall, roof or floor only
"""

import argparse
import hashlib
import json
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

from planfilm.materials import surfaces

from . import packs

PACKAGE = Path(__file__).resolve().parent
LIST = PACKAGE / "film_files.json"
RELEASES = "/furkancavlak/planfilm/releases/download/"
# GitHub answers a release address with one on its own file servers.
STORES = ("release-assets.githubusercontent.com", "objects.githubusercontent.com")


class _SameHost(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urlparse(newurl).scheme != "https" or urlparse(newurl).hostname not in STORES:
            _check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check(url):
    parts = urlparse(url)
    ours = parts.hostname == "github.com" and parts.path.startswith(RELEASES) and ".." not in parts.path
    if parts.scheme != "https" or not (parts.hostname == "dl.polyhaven.org" or ours):
        raise ValueError("İndirme adresi listede değil.")


_OPENER = build_opener(_SameHost)


def _material_root():
    if os.getenv("PLANFILM_MATERIALS"):
        return Path(os.environ["PLANFILM_MATERIALS"]).expanduser().resolve()
    return PACKAGE.parents[1] / "local" / "materials"


def target(path):
    """Where a listed file belongs on this machine."""
    kind, _, rest = path.partition("/")
    parts = rest.split("/")
    if kind not in ("assets", "materials") or not rest or any(p in ("", ".", "..") for p in parts):
        raise ValueError("Paket listesi geçersiz.")
    root = packs.asset_root() if kind == "assets" else _material_root()
    return root.joinpath(*parts)


@packs.model_reads()
def listing(pack=None, model=None, surface=None):
    """What the films need: with every shipped pack, with one ``pack``, or one ``model`` or
    one ``surface`` alone."""
    if surface is not None:
        record = surfaces.records().get(surface)
        if record is None:
            raise ValueError("Kaplama bulunamadı: " + str(surface))
        return dict(files=_rows(record), meta={})
    if model is not None:
        record = packs.models().get(model)
        if record is None:
            raise ValueError("Mobilya bulunamadı: " + str(model))
        return dict(files=_rows(record), meta={})
    data = json.loads(LIST.read_text(encoding="utf-8"))
    rows = data["files"] + [r for record in surfaces.defaults().values() for r in _rows(record)]
    for name in [pack] if pack is not None else packs.shipped():
        chosen = packs.load({"pack": name})
        rows += _rows(chosen) + [r for a in chosen["assets"].values() for r in _rows(a)]
    return {**data, "files": list({r["path"]: r for r in rows}.values())}


def _rows(record):
    """The downloads of a pack, a model or a surface; its paths are relative to the asset folder."""
    page = record.get("page")
    return [{"page": page, **row, "path": "assets/" + row["path"]} for row in record.get("files", [])]


def _missing(data):
    out = []
    for row in data["files"]:
        path = target(row["path"])
        if not path.is_file() or path.stat().st_size != row["size"]:
            out.append(row)
    return out


def status(pack=None, model=None, surface=None):
    """{ready, files, missing, bytes}: ``bytes`` is what is left to download."""
    data = listing(pack, model, surface)
    missing = _missing(data)
    return dict(
        ready=not missing, files=len(data["files"]), missing=len(missing),
        bytes=sum(row["size"] for row in missing),
    )


def _fetch(row):
    path = target(row["path"])
    if path.exists():
        raise ValueError(f"{path.name} başka bir dosyayla dolu. Üzerine yazılmadı.")
    _check(row["url"])
    request = Request(row["url"], headers={"User-Agent": "PlanFilm/0.1 (local film pack)"})
    raw = b""
    for attempt in range(3):
        try:
            with _OPENER.open(request, timeout=60) as response:
                raw = response.read(row["size"] + 1)
            break
        except (HTTPException, OSError):
            if attempt == 2:
                raise
    if len(raw) != row["size"] or hashlib.sha256(raw).hexdigest() != row["sha256"]:
        raise ValueError(f"{path.name} doğrulanamadı. Dosya kaydedilmedi.")
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_bytes(raw)
    os.replace(part, path)


def install(progress=None, pack=None, model=None, surface=None):
    """Download what is missing. ``progress(done_bytes, total_bytes)`` after every file.

    Raises ValueError with a Turkish message; files that did arrive stay and are not
    downloaded again."""
    data = listing(pack, model, surface)
    missing = _missing(data)
    total, done = sum(row["size"] for row in missing), 0
    lock, failed = threading.Lock(), []

    def one(row):
        nonlocal done
        try:
            _fetch(row)
        except (HTTPException, OSError, ValueError) as error:
            failed.append(error)
            return
        with lock:
            done += row["size"]
            if progress:
                progress(done, total)

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(one, missing))
    for path, value in data["meta"].items():
        path = target(path)
        if not path.exists() and path.parent.is_dir():
            path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    if failed:
        own = next((e for e in failed if isinstance(e, ValueError)), None)
        raise ValueError(
            f"Film paketinin {len(failed)} dosyası indirilemedi. "
            + (str(own) if own else "Bağlantını kontrol edip yeniden dene.")
        )
    return status(pack, model, surface)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--install", action="store_true", help="download what is missing")
    parser.add_argument("--pack", help="only what this furniture pack needs")
    parser.add_argument("--model", help="only this model of the furniture list")
    parser.add_argument("--surface", help="only this wall, roof or floor")
    args = parser.parse_args()
    try:
        if args.install:
            install(
                lambda a, b: print(f"{a / 1e6:.0f} / {b / 1e6:.0f} MB", file=sys.stderr, flush=True),
                args.pack, args.model, args.surface,
            )
        now = status(args.pack, args.model, args.surface)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    print(json.dumps(now))
    return 0 if now["ready"] else 1


if __name__ == "__main__":
    sys.exit(main())
