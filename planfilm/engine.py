"""Single-job local renderer with restartable, revision-specific artifacts."""

import json
import os
import shutil
import struct
import subprocess
import tempfile
import time
import uuid
from pathlib import Path

from .agents import ROOT, VIEWS, digest, require, validate


def find_blender():
    explicit = os.getenv("PLANFILM_BLENDER")
    if explicit:
        return Path(explicit) if Path(explicit).is_file() else None
    path = shutil.which("blender")
    if path:
        return Path(path)
    bases = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
    ]
    candidates = [Path("/Applications/Blender.app/Contents/MacOS/Blender")]
    for base in bases:
        candidates.extend(
            sorted(base.glob("Blender Foundation/Blender */blender.exe"), reverse=True)
        )
    return next((p for p in candidates if p.is_file()), None)


def write(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8"
        )
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def render_options(plan, floor, view, quality):
    validate(plan)
    require(type(floor) is int and 0 <= floor < len(plan["floors"]), "Kat numarasını kontrol edin.")
    require(view in VIEWS and quality in ("draft", "final"), "Görüş veya kalite seçimi geçersiz.")
    level = plan["floors"][floor]
    require(level["rooms"], "Render için en az bir zemin alanı ekleyin.")
    require(
        sum(room["rect"][2] * room["rect"][3] for room in level["rooms"]) <= 2500,
        "Tek render 2500 m² ile sınırlı. Alanı veya ölçeği kontrol edin.",
    )
    return (1920, 32 if view != "interior" else 48) if quality == "final" else (1000, 8)


def check_artifacts(base, width):
    from PIL import Image, ImageStat

    with Image.open(base.with_suffix(".png")) as frame:
        require(
            frame.format == "PNG" and frame.width == width and frame.height > 100,
            "Görüntü boyutu beklenenden farklı.",
        )
        frame.load()
        require(
            max(ImageStat.Stat(frame.convert("RGB")).stddev) > 1,
            "Görüntü boş görünüyor. Kamerayı kontrol edin.",
        )
        size = frame.size
    glb = base.with_suffix(".glb")
    with glb.open("rb") as f:
        magic, version, length = struct.unpack("<4sII", f.read(12))
        require(
            magic == b"glTF" and version == 2 and length == glb.stat().st_size,
            "3B model doğrulanamadı.",
        )
    require(base.with_suffix(".blend").stat().st_size > 1024, "Blender dosyası eksik.")
    return size


def render(
    plan,
    folder,
    floor=0,
    view="iso",
    quality="draft",
    *,
    onstage=None,
    blender=None,
    movie=False,
    assembly=False,
):
    """No shell command, output path or Blender script is taken from the input JSON."""
    width, samples = render_options(plan, floor, view, quality)
    require(
        type(assembly) is bool and (not assembly or (movie and view == "iso")),
        "Kurulum animasyonu için izometrik klip seçin.",
    )
    if movie:
        require(view in ("iso", "interior"), "Klip için izometrik veya iç mekân görünümünü seçin.")
        width, samples = (1280, 8) if quality == "final" else (768, 4)
    exe = blender or find_blender()
    require(exe, "Blender bulunamadı. PLANFILM_BLENDER ile blender.exe yolunu seçin.")
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    uid = f"kat-{floor + 1}-{view}-{uuid.uuid4().hex[:10]}"
    if movie:
        uid += "-assembly" if assembly else "-motion"
    base = folder / uid
    with tempfile.TemporaryDirectory(dir=folder, prefix="work-") as td:
        tmp = Path(td) / uid
        write(tmp.with_suffix(".json"), plan)
        cmd = [
            str(exe),
            "--background",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            str(ROOT / "planfilm/blender_scene.py"),
            "--",
            "--plan",
            str(tmp.with_suffix(".json")),
            "--floor",
            str(floor),
            "--view",
            view,
            "--width",
            str(width),
            "--samples",
            str(samples),
        ]
        cmd.extend(
            ("--out", str(tmp.with_suffix(".png")), "--blend", str(tmp.with_suffix(".blend")))
        )
        if not movie:
            cmd.extend(("--glb", str(tmp.with_suffix(".glb"))))
        if assembly:
            cmd.append("--assembly")
        if movie:
            cmd.extend(("--motion", str(tmp.with_suffix(".mp4"))))
        with base.with_suffix(".log").open("w", encoding="utf-8") as log:
            result = subprocess.run(
                cmd,
                cwd=td,
                check=False,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=1800,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        if result.returncode:
            raise ValueError(f"Blender işlemi başarısız. Yerel kayıt {uid}.log")
        if onstage:
            onstage("qa")
        if movie:
            size = check_motion(tmp.with_suffix(".mp4"))
            extensions = (".mp4", ".blend")
        else:
            size = check_artifacts(tmp, width)
            extensions = (".png", ".blend", ".glb")
        for ext in extensions:
            os.replace(tmp.with_suffix(ext), base.with_suffix(ext))
    meta = {
        "movie": movie,
        "assembly": assembly,
        "floor": floor,
        "view": view,
        "quality": quality,
        "file": uid,
        "revision": digest(plan),
        "size": list(size),
        "seconds": round(time.monotonic() - started, 2),
    }
    write(base.with_suffix(".json"), meta)
    return meta


def check_motion(path):
    import cv2

    clip = cv2.VideoCapture(str(path))
    try:
        require(
            clip.isOpened()
            and int(clip.get(cv2.CAP_PROP_FRAME_COUNT)) == 144
            and abs(clip.get(cv2.CAP_PROP_FPS) - 24) < 0.01,
            "Kamera klibi eksik veya bozuk.",
        )
        first = None
        for i in (0, 72, 143):
            clip.set(cv2.CAP_PROP_POS_FRAMES, i)
            ok, bgr = clip.read()
            require(ok and bgr.std() > 1, "Klipte görüntü bulunamadı.")
            if first is None:
                first = bgr
        require(cv2.absdiff(first, bgr).mean() > 0.1, "Klipte hareket saptanmadı.")
        return [bgr.shape[1], bgr.shape[0]]
    finally:
        clip.release()
