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
from .explore import events as explore_events
from .showcase import FRAMES as SHOWCASE_FRAMES
from .showcase import events as showcase_events
from .tour import validate_tour
from .walk import events as walk_events
from .walk import validate_walk


def find_blender():
    """Prefer an explicit override, then the local install, PATH and system locations."""

    def usable(path):
        try:
            return (
                path.is_absolute()
                and path.name.lower() in {"blender", "blender.exe"}
                and path.is_file()
                and os.access(path, os.X_OK)
            )
        except (OSError, ValueError):
            return False

    explicit = Path(os.getenv("PLANFILM_BLENDER", "").strip())
    if usable(explicit):
        return explicit
    try:
        saved = (ROOT / "local/blender-path.txt").read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        saved = ""
    local = Path(saved)
    if usable(local):
        return local
    path = shutil.which("blender")
    if path:
        # Blender runs in a temporary work directory, so PATH entries must be absolute.
        found = Path(path).absolute()
        if usable(found):
            return found
    bases = [
        Path(os.environ.get("PROGRAMFILES", "C:/Program Files")),
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
    ]
    candidates = [Path("/Applications/Blender.app/Contents/MacOS/Blender")]
    for base in bases:
        candidates.extend(
            sorted(base.glob("Blender Foundation/Blender */blender.exe"), reverse=True)
        )
    return next((p for p in candidates if usable(p)), None)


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


QUALITIES = ("draft", "final", "cinema")


def render_options(plan, floor, view, quality, *, movie=False):
    validate(plan)
    require(type(floor) is int and 0 <= floor < len(plan["floors"]), "Kat numarasını kontrol edin.")
    require(view in VIEWS and quality in QUALITIES, "Görüş veya kalite seçimi geçersiz.")
    level = plan["floors"][floor]
    require(level["rooms"], "Render için en az bir zemin alanı ekleyin.")
    require(
        sum(room["rect"][2] * room["rect"][3] for room in level["rooms"]) <= 2500,
        "Tek render 2500 m² ile sınırlı. Alanı veya ölçeği kontrol edin.",
    )
    if quality == "cinema":
        require(view == "interior", "Sinematik kalite için iç mekânı seçin.")
        return (1280, 32) if movie else (2304, 128)
    if movie:
        require(view in ("iso", "interior"), "Klip için izometrik veya iç mekân görünümünü seçin.")
        return (1280, 8) if quality == "final" else (768, 4)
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
    width, samples = render_options(plan, floor, view, quality, movie=movie)
    require(
        type(assembly) is bool and (not assembly or (movie and view == "iso")),
        "Kurulum animasyonu için izometrik klip seçin.",
    )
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
        if quality == "cinema":
            cmd.append("--cinema")
        if assembly:
            cmd.append("--assembly")
        if movie:
            cmd.extend(("--motion", str(tmp.with_suffix(".mp4"))))
        with base.with_suffix(".log").open("w", encoding="utf-8") as log:
            if movie and onstage:
                onstage("render", base.with_suffix(".log"), 144)
            result = subprocess.run(
                cmd,
                cwd=td,
                check=False,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=7200 if movie and quality == "cinema" else 1800,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        if result.returncode:
            raise ValueError(f"Blender işlemi başarısız. Yerel kayıt {uid}.log")
        if onstage:
            onstage("qa")
        if movie:
            size = check_motion(tmp.with_suffix(".mp4"), width)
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


TOUR_QUALITIES = {"draft": (960, 12), "final": (1920, 48)}


def tour_options(plan, quality="draft", *, presentation=False, walk=False):
    """Reject invalid jobs before the studio saves a plan or launches Blender."""
    render_options(plan, 0, "interior", quality)
    require(quality in TOUR_QUALITIES, "Tur kalitesi draft veya final olmalı.")
    validate_tour(plan)
    if presentation or walk:
        require(
            all(f["rooms"] for f in plan["floors"]),
            "Sunum, keşif ve yürüyüş için her kata en az bir oda ekleyin.",
        )
    require(
        sum(
            room["rect"][2] * room["rect"][3] for level in plan["floors"] for room in level["rooms"]
        )
        <= 2500,
        "Tur için tüm katların toplam alanı 2500 m² ile sınırlı.",
    )
    if walk:
        validate_walk(plan)
    return TOUR_QUALITIES[quality]


def render_tour(
    plan,
    folder,
    quality="draft",
    *,
    blender=None,
    onstage=None,
    exterior=False,
    showcase=False,
    explore=False,
    walk=False,
):
    """Render and verify a native Blender tour before publishing its MP4."""
    require(type(exterior) is bool, "Bahçe çekimi seçimi geçersiz.")
    require(type(showcase) is bool, "Sunum turu seçimi geçersiz.")
    require(type(explore) is bool, "Keşif turu seçimi geçersiz.")
    require(type(walk) is bool, "Yürüyüş seçimi geçersiz.")
    require(sum((showcase, exterior, explore, walk)) <= 1, "Birden çok tur aynı anda seçilemez.")
    width, samples = tour_options(
        plan, quality, presentation=showcase or explore or walk, walk=walk
    )
    exe = blender or find_blender()
    require(exe, "Blender bulunamadı. PLANFILM_BLENDER ile blender.exe yolunu seçin.")
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    kind, frames = ("exterior", 120) if exterior else ("tour", 360)
    events = None
    if showcase:
        kind, frames = "showcase", SHOWCASE_FRAMES
        events = showcase_events(plan)
    elif explore:
        events = explore_events(plan)
        kind, frames = "explore", events[-1]["end"]
    elif walk:
        events = walk_events(plan)
        kind, frames = "walk", events[-1]["end"]
    uid = f"kat-1-{kind}-{uuid.uuid4().hex[:10]}"
    output = folder / f"{uid}.mp4"
    log_path = folder / f"{uid}.log"
    with tempfile.TemporaryDirectory(dir=folder, prefix="work-") as td:
        work = Path(td)
        source = work / "plan.json"
        clip = work / output.name
        write(source, plan)
        cmd = [
            str(exe),
            "--background",
            "--quiet",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            str(ROOT / "planfilm/blend_tour.py"),
            "--",
            "--plan",
            str(source),
            "--out",
            str(clip),
            "--width",
            str(width),
            "--samples",
            str(samples),
        ]
        if exterior:
            cmd.append("--exterior")
        elif showcase:
            cmd.append("--showcase")
        elif explore:
            cmd.append("--explore")
        elif walk:
            cmd.append("--walk")
        with log_path.open("w", encoding="utf-8") as log:
            if onstage:
                onstage("render", log_path, frames, 360 if exterior else 0)
            try:
                result = subprocess.run(
                    cmd,
                    cwd=td,
                    check=False,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    # Long walks can take more than six hours on a single workstation.
                    timeout=max(21600, frames * (30 if quality == "final" else 10))
                    if walk
                    else 21600,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except subprocess.TimeoutExpired as error:
                raise ValueError(
                    f"Blender turu zaman aşımına uğradı. Yerel kayıt {log_path.name}"
                ) from error
        if result.returncode:
            raise ValueError(f"Blender işlemi başarısız. Yerel kayıt {log_path.name}")
        if onstage:
            onstage("qa")
        size = check_motion(clip, width, frames=frames)
        os.replace(clip, output)
    return {
        "file": output.name,
        "revision": digest(plan),
        "quality": quality,
        "size": size,
        "frames": frames,
        "fps": 24,
        **({"events": events} if events is not None else {}),
        "seconds": round(time.monotonic() - started, 2),
    }


def check_motion(path, width=None, *, frames=144):
    import cv2

    clip = cv2.VideoCapture(str(path))
    try:
        require(
            clip.isOpened()
            and int(clip.get(cv2.CAP_PROP_FRAME_COUNT)) == frames
            and abs(clip.get(cv2.CAP_PROP_FPS) - 24) < 0.01,
            "Kamera klibi eksik veya bozuk.",
        )
        first = None
        for i in range(frames):
            ok, bgr = clip.read()
            require(ok, f"Klipte {i + 1}. kare okunamadı.")
            if width is not None:
                require(
                    bgr.shape[:2] == (round(width * 9 / 32) * 2, width),
                    "Klip boyutu beklenenden farklı.",
                )
            # Check every decoded frame, including the stretches between keyframes.
            thumb = cv2.resize(bgr, (160, 90), interpolation=cv2.INTER_AREA)
            require(thumb.std() > 1, f"Klipte {i + 1}. kare boş görünüyor.")
            if first is None:
                first = thumb
        require(cv2.absdiff(first, thumb).mean() > 0.1, "Klipte hareket saptanmadı.")
        return [bgr.shape[1], bgr.shape[0]]
    finally:
        clip.release()
