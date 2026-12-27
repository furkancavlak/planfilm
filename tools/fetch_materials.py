"""Install selected CC0 material maps and daylight panoramas for PlanFilm.

Only --install makes network requests. Nothing is fetched during rendering.
Asset license: CC0 1.0, https://polyhaven.com/license
https://creativecommons.org/publicdomain/zero/1.0/

Original public files from Poly Haven. No account, API key or analytics.
All texture images are unchanged JPEGs. The normal maps are OpenGL.
The measured linen is blue. The Blender shader applies the scene palette.
Stone is a pale marble tile scan. The rug uses a curly pile fabric scan.
"""

import argparse
import hashlib
import json
import os
import sys
from http.client import HTTPException
from pathlib import Path
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1] / "local" / "materials"
DOWNLOADS = "https://dl.polyhaven.org/file/ph-assets"
MAPS = {"color": "diff", "roughness": "rough", "height": "disp", "normal": "nor_gl"}

# Public reference page, resolution, physical extent in metres, pinned files
# (byte count and SHA-256). No credentials or local project paths.
TEXTURES = {
    "oak": (
        "https://polyhaven.com/a/oak_wood_planks",
        "2k",
        1.2,
        {
            "color": (2736142, "ec3d2deb1fe21150ede5f987b48c691b3c7dbffe4183850a9b8717e904917a46"),
            "roughness": (
                3396426,
                "18b2a97f44b18e1a794652dbb2ec4bbdfc35869e2f028e4bbb85441258da1018",
            ),
            "height": (772661, "00fde4caabb0538e3b058627fcf2105178c9d80f807e2653d5e4f0fb75c0e35d"),
            "normal": (2125233, "340a51d81e5ec2ead28a1c864637375becb00a1e11861e47a72dde4c03950968"),
        },
    ),
    "veneer": (
        "https://polyhaven.com/a/oak_veneer_01",
        "2k",
        1.83,
        {
            "color": (2831117, "0718c2e1a209afe6138ccb41d70e1a18cd825d1e73db33ad7cf80806fa9ce5a4"),
            "roughness": (
                3968436,
                "5c81718ee172299c44e0754fadbe652758b6feed05a8fd88be6efff5aa70ca1e",
            ),
            "height": (72499, "a6770b37d3d5580e2cc24b46a1aab7b3bbd0ea61cd6658d251b61449b0c9363b"),
            "normal": (2429019, "e74a9d3ddcd86473a21815a28464f4dac4ceb8f86e7f170226dede8ed70d8eb9"),
        },
    ),
    "plaster": (
        "https://polyhaven.com/a/white_plaster_02",
        "1k",
        1,
        {
            "color": (527219, "a1ebbe091bd1ae93d2abd5de8d69f9003a8d0ee6532bcf9a87c2492c97051f23"),
            "roughness": (
                295900,
                "4ff1fe957cd161b07f721fe6c28a9459c8c2e8ec65627a26c16e483a07c80d85",
            ),
            "height": (282756, "72c6b1f2015cc35c0323c514be5b36a6460917336783aa7fe1200845f38ce56b"),
            "normal": (652310, "eb572ca3630d5bfde72e2601b1f02412da23ca005cd19384dced8690be4cb783"),
        },
    ),
    "stone": (
        "https://polyhaven.com/a/marble_01",
        "2k",
        1.5,
        {
            "color": (1269188, "d403786171716f86718bdd67eba923d4fb6125c0636bacef0e6a21dd5d623a48"),
            "roughness": (
                281388,
                "1b970e033856c93ee7390d947da5340e101b489fc8c1463354ea9e6655ce039a",
            ),
            "height": (231514, "7f9b2a458bb6f5b5314380a26ab800d0e8b93cfc350351326328e539fed4988e"),
            "normal": (409581, "d5e17ccb2913adbf28fcb781fddf0aa711259ddea6c1c918442f9a3589aa4660"),
        },
    ),
    "linen": (
        "https://polyhaven.com/a/rough_linen",
        "1k",
        0.27,
        {
            "color": (835801, "04897d7611d7390ddf5b2c6f7273f448dfc48341fdbd1f4f207fa30b331d7f57"),
            "roughness": (
                1083725,
                "734ad6718841a6e296aacaa6e9ee2e1686eed5f62bb8d71c915c5605e162bcb4",
            ),
            "height": (882066, "38b1cd43b45e5ef0c09df779787ef18a6bcf3c7665f78c7d698d755f5305ac65"),
            "normal": (916843, "e2402166d1a489f7414814e69e1836ab672aa24e30bec2d41fea356f81687e53"),
        },
    ),
    "rug": (
        "https://polyhaven.com/a/curly_teddy_natural",
        "1k",
        0.27,
        {
            "color": (673494, "3e524df3f6b35bfd87b71ed6a1e2d0c96797e55ec4c1a5b2f7c4332b635a1d79"),
            "roughness": (
                812202,
                "b6e3c3eba019ec5d97b690c97fc602891d29de2428b536c0cc8b814e7c23520b",
            ),
            "height": (346134, "4019693d1f698891b4a1cf9501a1edb05f7c8ae37957e0c3803b93027373b6aa"),
            "normal": (576152, "a6cea84bddf31c9d4643a25a09c3ec8fa8884e3c3e2d8ac291623e3f702159b8"),
        },
    ),
}
DAYLIGHT = {
    "sunrise": (
        "https://polyhaven.com/a/spruit_sunrise",
        5934209,
        "be35af1e825dc7506df48bf86568f9c05f8a8552cf57edf36beb16e54534ec57",
    ),
    "park": (
        "https://polyhaven.com/a/green_point_park",
        6591186,
        "01ee12eae82eddb9fd01d428217ce50c6b9e54e5332f2c428abd52cea46b120b",
    ),
}
CINEMA = {
    "autumn_forest_04": (
        "https://polyhaven.com/a/autumn_forest_04",
        30215494,
        "bbe572bfd985e169d762605a356398fa376a9e85b468a1ebea48d4f5986c7528",
    ),
}
PANORAMAS = {"daylight": ("2k", DAYLIGHT), "cinema": ("4k", CINEMA)}


def entries(key):
    if key in PANORAMAS:
        res, panoramas = PANORAMAS[key]
        for name, (page, size, digest) in panoramas.items():
            asset = page.rsplit("/", 1)[1]
            url = f"{DOWNLOADS}/HDRIs/hdr/{res}/{asset}_{res}.hdr"
            yield name + ".hdr", page, url, size, digest
        return
    page, res, _, maps = TEXTURES[key]
    asset = page.rsplit("/", 1)[1]
    for role, (size, digest) in maps.items():
        url = f"{DOWNLOADS}/Textures/jpg/{res}/{asset}/{asset}_{MAPS[role]}_{res}.jpg"
        yield role + ".jpg", page, url, size, digest


def write_new(path, raw):
    # Never replace existing or manually edited assets.
    path.parent.mkdir(parents=True, exist_ok=True)
    # An interrupted write leaves only the .part file, which the next try writes again.
    part = path.with_name(f"{path.name}.{os.getpid()}.part")
    part.write_bytes(raw)
    if path.exists():
        raise FileExistsError(path)
    part.replace(path)


def ensure_file(path, url, size, digest, install):
    if path.is_file():
        if path.stat().st_size == size:
            with path.open("rb") as file:
                if hashlib.file_digest(file, "sha256").hexdigest() == digest:
                    return
        raise ValueError("Mevcut dosya farklı. Üzerine yazılmadı.")
    if not install:
        raise ValueError("Eksik dosya.")
    request = Request(url, headers={"User-Agent": "PlanFilm/0.1 (local CC0 material install)"})
    with urlopen(request, timeout=60) as response:
        raw = response.read(size + 1)
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Boyut veya SHA-256 doğrulanmadı. Dosya kaydedilmedi.")
    write_new(path, raw)


def ensure_scale(folder, key, install):
    page, _, width, _ = TEXTURES[key]
    path = folder / "meta.json"
    if not path.exists() and install:
        metadata = {"size_m": width, "source": page, "license": "CC0-1.0"}
        write_new(path, (json.dumps(metadata, indent=2) + "\n").encode("utf-8"))
    if not path.exists():
        raise ValueError("Ölçek dosyası eksik.")
    actual = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(actual, dict) or actual.get("size_m") != width:
        raise ValueError("Ölçek değişmiş. Üzerine yazılmadı.")


def group_folder(key):
    return ROOT / ("daylight" if key in PANORAMAS else key)


def pack_status():
    """Cheap local inventory; the installer verifies hashes before reusing files."""
    total, missing = 0, 0
    ready = True
    for key in (*TEXTURES, *PANORAMAS):
        folder = group_folder(key)
        for name, _, _, size, _ in entries(key):
            total += size
            path = folder / name
            if not path.is_file() or path.stat().st_size != size:
                missing += size
        if key in TEXTURES:
            try:
                ensure_scale(folder, key, False)
            except (OSError, ValueError):
                ready = False
    return dict(ready=ready and not missing, bytes=total, missing=missing)


def process(selected, *, install=False, listing=False, progress=None):
    failed = False
    done = 0
    total = sum(row[3] for key in selected for row in entries(key)) if progress else 0
    for key in selected:
        files = list(entries(key))
        if listing:
            pages = dict.fromkeys(row[1] for row in files)
            print(key, "CC0-1.0", sum(row[3] for row in files), "bayt", *pages)
            continue
        folder = group_folder(key)
        try:
            if folder.resolve() != folder:
                raise ValueError("Bağlantılı klasör kullanılamaz.")
            for name, _, url, size, digest in files:
                print(f"{folder.name}/{name}", flush=True)
                ensure_file(folder / name, url, size, digest, install)
                done += size
                if progress:
                    progress(done, total)
            if key in TEXTURES:
                ensure_scale(folder, key, install)
            print(f"{key} doğrulandı.")
        except (HTTPException, OSError, ValueError) as exc:
            print(f"{key} tamamlanamadı. {exc}", file=sys.stderr)
            failed = True
    if failed:
        print("Eksik dosyalar için --install ile yeniden deneyin.", file=sys.stderr)
    return int(failed)


def install_pack(progress=None):
    """Install the same full pack as the command line."""
    if process([*TEXTURES, *PANORAMAS], install=True, progress=progress):
        raise ValueError("Malzeme paketi tamamlanamadı. Studio günlüğünde ayrıntı var.")


def main():
    parser = argparse.ArgumentParser(description="PlanFilm için isteğe bağlı CC0 malzeme paketi.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--list", action="store_true", help="Kaynak bağlantılarını çevrimdışı göster."
    )
    mode.add_argument("--check", action="store_true", help="Yerel dosyaları çevrimdışı doğrula.")
    mode.add_argument(
        "--install", action="store_true", help="Eksik dosyaları Poly Haven'dan indir."
    )
    keys = [*TEXTURES, *PANORAMAS]
    parser.add_argument(
        "groups", nargs="*", metavar="grup", help="Varsayılan tümü. " + ", ".join(keys)
    )
    args = parser.parse_args()
    selected = list(dict.fromkeys(args.groups or keys))
    if not all(key in keys for key in selected):
        parser.error("Geçerli gruplar " + ", ".join(keys))
    return process(selected, install=args.install, listing=args.list)


if __name__ == "__main__":
    sys.exit(main())
