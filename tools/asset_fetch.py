"""Fetch CC0 models and PBR textures from Poly Haven and ambientCG into local/assets.

Only these hosts are contacted (the two libraries and their own download CDNs):
api.polyhaven.com, dl.polyhaven.org, ambientcg.com, acg-download.struffelproductions.com.
Only model and texture files are written (gltf, glb, bin, jpg, png, exr).
ambientCG ships texture sets as zip; the zip is read in memory, only the wanted
image maps are written, and the zip itself is never stored or extracted wholesale.
Nothing downloaded is ever executed. Existing files are never overwritten: a file
that is already present is checked against its recorded size and SHA-256.

Every asset folder gets a fetch.json: source, licence, resolution, real-world size
when the source states it, and per file the byte count, SHA-256 and URL.

Licences: Poly Haven https://polyhaven.com/license (CC0 1.0),
ambientCG https://docs.ambientcg.com/license/ (CC0 1.0).

Usage:
  python tools/asset_fetch.py texture polyhaven 1k plaster_a plaster_b
  python tools/asset_fetch.py texture ambientcg 1k Plaster001
  python tools/asset_fetch.py model 1k sofa_02 ArmChair_01
  python tools/asset_fetch.py total
Options: --cap-mb N (default 800) stops before a download that would pass N MB
for everything under local/assets (excluding folders passed with --exclude).
"""

import argparse
import hashlib
import io
import json
import re
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1] / "local" / "assets"
UA = {"User-Agent": "asset-fetch/0.1"}
HOSTS = {
    "api.polyhaven.com",
    "dl.polyhaven.org",
    "ambientcg.com",
    "acg-download.struffelproductions.com",
}
EXTS = {".gltf", ".glb", ".bin", ".jpg", ".jpeg", ".png", ".exr"}
LICENCE = {
    "polyhaven": ("CC0-1.0", "https://polyhaven.com/license"),
    "ambientcg": ("CC0-1.0", "https://docs.ambientcg.com/license/"),
}
# Poly Haven texture maps, in the order we want them, and the file name role.
PH_MAPS = [("Diffuse", "color"), ("nor_gl", "normal"), ("Rough", "roughness"),
           ("Displacement", "displacement"), ("AO", "ao"), ("arm", "arm")]
ACG_MAPS = {"Color": "color", "NormalGL": "normal", "Roughness": "roughness",
            "Displacement": "displacement", "AmbientOcclusion": "ao",
            "Opacity": "opacity", "Metalness": "metalness"}


class CapExceeded(Exception):
    pass


def check_host(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname not in HOSTS:
        raise ValueError(f"host not allowed: {parsed.hostname}")


class _CheckedRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_host(newurl)  # refuse redirects to any other host
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_OPENER = build_opener(_CheckedRedirect)


def http_get(url, expect_size=None, tries=4):
    check_host(url)
    for attempt in range(tries):
        try:
            with _OPENER.open(Request(url, headers=UA), timeout=120) as resp:
                check_host(resp.geturl())  # after any redirect
                raw = resp.read()
            if expect_size is not None and len(raw) != expect_size:
                raise ValueError(f"size {len(raw)} != {expect_size}")
            time.sleep(0.2)
            return raw
        except (HTTPError, URLError, TimeoutError, ValueError, OSError) as exc:
            if isinstance(exc, HTTPError) and exc.code == 404:
                raise
            if attempt == tries - 1:
                raise
            wait = 3 * (attempt + 1)
            print(f"  retry in {wait}s: {exc}", flush=True)
            time.sleep(wait)


def get_json(url):
    return json.loads(http_get(url).decode("utf-8"))


def safe_rel(rel):
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise ValueError(f"unsafe path {rel}")
    if p.suffix.lower() not in EXTS:
        raise ValueError(f"file type not allowed {rel}")
    return p


def folder_bytes(exclude=()):
    total = 0
    if ROOT.exists():
        for f in ROOT.rglob("*"):
            if f.is_file() and not any(part in exclude for part in f.relative_to(ROOT).parts[:2]):
                total += f.stat().st_size
    return total


def write_checked(path, raw):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as fh:
        fh.write(raw)


def existing_ok(path, size, sha=None, md5=None):
    if not path.is_file() or path.stat().st_size != size:
        return False
    data = path.read_bytes()
    if sha and hashlib.sha256(data).hexdigest() != sha:
        return False
    if md5 and hashlib.md5(data).hexdigest() != md5:
        return False
    return True


def load_record(folder):
    f = folder / "fetch.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def save_record(folder, record):
    (folder / "fetch.json").write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8")


def fetch_files(folder, items, args):
    """items: list of (relpath, url, size, md5). Returns file records."""
    planned = sum(size for rel, _, size, _ in items if not (folder / rel).is_file())
    used = folder_bytes(args.exclude)
    if used + planned > args.cap_mb * 1024 * 1024:
        raise CapExceeded(f"{folder.name}: {used/1e6:.1f} MB + {planned/1e6:.1f} MB > cap {args.cap_mb} MB")
    files = {}
    for rel, url, size, md5 in items:
        rp = safe_rel(rel)
        path = folder.joinpath(*rp.parts)
        if path.exists():
            if not existing_ok(path, size, md5=md5):
                raise ValueError(f"existing file differs, not overwritten: {path}")
            raw = path.read_bytes()
        else:
            raw = http_get(url, expect_size=size)
            if md5 and hashlib.md5(raw).hexdigest() != md5:
                raise ValueError(f"md5 mismatch {url}")
            write_checked(path, raw)
        files[rp.as_posix()] = {"size": size, "sha256": hashlib.sha256(raw).hexdigest(), "url": url}
    return files


def pick_format(entry, prefer=("jpg", "png", "exr")):
    for fmt in prefer:
        if fmt in entry:
            return fmt, entry[fmt]
    return None, None


def ph_texture(asset, res, args):
    files = get_json(f"https://api.polyhaven.com/files/{asset}")
    info = get_json(f"https://api.polyhaven.com/info/{asset}")
    items, maps = [], {}
    for key, role in PH_MAPS:
        if key not in files:
            continue
        if role == "arm" and "AO" in files and "Rough" in files:
            continue
        levels = files[key]
        r = res if res in levels else ("2k" if "2k" in levels else None)
        if r is None:
            continue
        fmt, entry = pick_format(levels[r])
        if entry is None:
            continue
        name = PurePosixPath(urlparse(entry["url"]).path).name
        items.append((name, entry["url"], entry["size"], entry.get("md5")))
        maps[role] = name
    folder = ROOT / "polyhaven" / asset
    record_files = fetch_files(folder, items, args)
    dims = info.get("dimensions")
    record = {
        "id": asset, "source": "polyhaven", "type": "texture", "name": info.get("name"),
        "licence": LICENCE["polyhaven"][0], "licence_url": LICENCE["polyhaven"][1],
        "page": f"https://polyhaven.com/a/{asset}", "resolution": res,
        "tile_size_m": [round(d / 1000, 4) for d in dims] if dims else None,
        "maps": maps, "files": record_files,
    }
    save_record(folder, record)
    return record


def acg_texture(asset, res, args):
    meta = get_json(f"https://ambientcg.com/api/v3/assets?id={asset}&include=title,downloads,dimensions,maps")
    found = [a for a in meta.get("assets", []) if a["id"] == asset]
    if not found:
        raise ValueError(f"ambientCG asset not found: {asset}")
    a = found[0]
    want = f"{res.upper()}-JPG"
    dl = next((d for d in a.get("downloads", []) if d["attributes"] == want), None)
    if dl is None:
        dl = next((d for d in a.get("downloads", []) if d["attributes"] == f"{res.upper()}-PNG"), None)
    if dl is None:
        raise ValueError(f"no {want} download for {asset}")
    folder = ROOT / "ambientcg" / asset
    old = load_record(folder)
    if old and old.get("resolution") == res and all(
            existing_ok(folder / k, v["size"], sha=v["sha256"]) for k, v in old["files"].items()):
        return old
    used = folder_bytes(args.exclude)
    if used + dl["size"] > args.cap_mb * 1024 * 1024:
        raise CapExceeded(f"{asset}: {used/1e6:.1f} MB + {dl['size']/1e6:.1f} MB > cap {args.cap_mb} MB")
    raw = http_get(dl["url"], expect_size=dl["size"])
    zip_sha = hashlib.sha256(raw).hexdigest()
    pattern = re.compile(rf"^{re.escape(asset)}_{re.escape(res.upper())}-(JPG|PNG)_([A-Za-z]+)\.(jpg|png)$")
    files, maps = {}, {}
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        for zi in zf.infolist():
            base = PurePosixPath(zi.filename).name
            m = pattern.match(base)
            if not m or "/" in zi.filename.strip("/") or m.group(2) not in ACG_MAPS:
                continue
            if zi.file_size > 64 * 1024 * 1024:
                raise ValueError(f"member too large {base}")
            data = zf.read(zi)
            path = folder / safe_rel(base).name
            if path.exists():
                if path.read_bytes() != data:
                    raise ValueError(f"existing file differs, not overwritten: {path}")
            else:
                write_checked(path, data)
            files[base] = {"size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "url": dl["url"]}
            maps[ACG_MAPS[m.group(2)]] = base
    dims = a.get("dimensions") or {}
    tile = None
    if isinstance(dims, dict) and dims.get("width"):  # ambientCG states centimetres
        tile = [round(float(dims["width"]) / 100, 4), round(float(dims.get("height") or dims["width"]) / 100, 4)]
    record = {
        "id": asset, "source": "ambientcg", "type": "texture", "name": a.get("title"),
        "licence": LICENCE["ambientcg"][0], "licence_url": LICENCE["ambientcg"][1],
        "page": f"https://ambientcg.com/a/{asset}", "resolution": res,
        "tile_size_m": tile, "dimensions_raw": dims,
        "archive": {"name": dl["url"].split("=")[-1],
                    "size": dl["size"], "sha256": zip_sha, "stored": False},
        "maps": maps, "files": files,
    }
    save_record(folder, record)
    return record


def ph_model(asset, res, args):
    files = get_json(f"https://api.polyhaven.com/files/{asset}")
    info = get_json(f"https://api.polyhaven.com/info/{asset}")
    levels = files.get("gltf", {})
    r = res if res in levels else ("2k" if "2k" in levels else None)
    if r is None:
        raise ValueError(f"no glTF at {res} or 2k for {asset}")
    g = levels[r]["gltf"]
    main = PurePosixPath(urlparse(g["url"]).path).name
    items = [(main, g["url"], g["size"], g.get("md5"))]
    for rel, e in g.get("include", {}).items():
        items.append((rel, e["url"], e["size"], e.get("md5")))
    folder = ROOT / "polyhaven" / asset
    record_files = fetch_files(folder, items, args)
    dims = info.get("dimensions")
    record = {
        "id": asset, "source": "polyhaven", "type": "model", "name": info.get("name"),
        "licence": LICENCE["polyhaven"][0], "licence_url": LICENCE["polyhaven"][1],
        "page": f"https://polyhaven.com/a/{asset}", "resolution": r, "gltf": main,
        "api_dimensions_mm": dims, "polycount": info.get("polycount"),
        "authors": list((info.get("authors") or {}).keys()),
        "files": record_files,
    }
    save_record(folder, record)
    return record


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cap-mb", type=float, default=800)
    ap.add_argument("--exclude", action="append", default=[],
                    help="asset id folders not counted against the cap")
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("texture")
    t.add_argument("source", choices=["polyhaven", "ambientcg"])
    t.add_argument("res", choices=["1k", "2k"])
    t.add_argument("ids", nargs="+")
    m = sub.add_parser("model")
    m.add_argument("res", choices=["1k", "2k"])
    m.add_argument("ids", nargs="+")
    sub.add_parser("total")
    ix = sub.add_parser("index", help="write a small JSON index of fetched texture sets")
    ix.add_argument("out")
    ix.add_argument("ids", nargs="+", help="source/id, e.g. polyhaven/clay_plaster")
    args = ap.parse_args()
    if args.cmd == "index":
        sets = []
        for key in args.ids:
            rec = load_record(ROOT / key)
            if rec is None:
                print(f"missing {key}", file=sys.stderr)
                return 1
            sets.append({
                "id": rec["id"], "source": rec["source"], "name": rec.get("name"),
                "licence": rec["licence"], "licence_url": rec["licence_url"], "page": rec["page"],
                "resolution": rec["resolution"], "tile_size_m": rec.get("tile_size_m"),
                "maps": {role: f"{key}/{name}" for role, name in rec["maps"].items()},
                "bytes": sum(f["size"] for f in rec["files"].values()),
            })
        out = Path(args.out)
        out.write_text(json.dumps({
            "root": "local/assets", "note": "map paths are relative to root; normal maps are OpenGL (+Y); "
            "tile_size_m is the real-world width x height of one texture repeat when the source states it",
            "total_bytes": sum(s["bytes"] for s in sets), "sets": sets}, indent=1) + "\n", encoding="utf-8")
        print(f"wrote {out} ({len(sets)} sets)")
        return 0
    if args.cmd == "total":
        n = sum(1 for f in ROOT.rglob("*") if f.is_file() and f.name != "fetch.json") if ROOT.exists() else 0
        print(f"{folder_bytes(args.exclude)/1e6:.2f} MB in {n} files (excluding fetch.json)")
        return 0
    failed = 0
    for asset in args.ids:
        try:
            if args.cmd == "model":
                rec = ph_model(asset, args.res, args)
            elif args.source == "polyhaven":
                rec = ph_texture(asset, args.res, args)
            else:
                rec = acg_texture(asset, args.res, args)
            size = sum(f["size"] for f in rec["files"].values())
            print(f"ok {rec['source']}/{asset} {rec['resolution']} {len(rec['files'])} files {size/1e6:.2f} MB", flush=True)
        except CapExceeded as exc:
            print(f"STOP cap: {exc}", file=sys.stderr)
            return 2
        except Exception as exc:  # noqa: BLE001 - report and continue with the next asset
            print(f"FAIL {asset}: {exc}", file=sys.stderr, flush=True)
            failed += 1
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
