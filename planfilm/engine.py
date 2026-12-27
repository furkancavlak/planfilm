"""Single-job local renderer with restartable, revision-specific artifacts."""

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path

from planfilm.building.showcase import events as showcase_events
from planfilm.camera import edit as edit_film
from planfilm.camera.explore import events as explore_events
from planfilm.camera.tour import validate_tour
from planfilm.camera.walk import events as walk_events
from planfilm.camera.walk import validate_walk

from . import film_style
from planfilm.agents.contract import ROOT, VIEWS, digest, require, validate


MISSING_BLENDER = (
    "Blender bulunamadı. PLANFILM_BLENDER ile blender.exe yolunu seçin."
    if os.name == "nt"
    else "Blender bulunamadı. PLANFILM_BLENDER ile Blender programının tam yolunu seçin."
)
MISSING_FONT = (
    "Film başlatılmadı: açılış ve kapanış yazıları için gereken Inter yazı tipi Blender klasöründe "
    "yok. Blender'ı blender.org'dan yeniden kurun ya da PlanFilm klasöründe "
    "python install.py --blender komutunu çalıştırın."
)

# Program names inside a Blender folder: Windows, Linux tarball, macOS app bundle.
_PROGRAMS = ("blender.exe", "blender", "Blender.app/Contents/MacOS/Blender")
_LTS = (4, 5)


def child_env():
    """Environment for Blender and child Pythons: their prints reach our logs as UTF-8
    whatever the code page (cp1252 on GitHub's Windows runners). Blender's own Python
    may ignore these, so its scripts also reconfigure their streams (see utf8_stdio)."""
    return dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")


def _usable_blender(path):
    try:
        return (
            path.is_absolute()
            and path.name.lower() in {"blender", "blender.exe"}
            and path.is_file()
            and os.access(path, os.X_OK)
        )
    except (OSError, ValueError):
        return False


def _program(path):
    """A macOS ``Blender.app`` bundle stands for the program inside it."""
    if path.suffix.lower() == ".app":
        return path / "Contents" / "MacOS" / "Blender"
    return path


def _blender_version(text):
    """Last ``major.minor[.patch]`` in a folder name such as ``blender-4.5.3-linux-x64``."""
    found = re.findall(r"(?<![\d.])(\d{1,2})\.(\d{1,2})(?:\.(\d{1,3}))?(?![\d])", text)
    return tuple(int(n or 0) for n in found[-1]) if found else None


def _prefer_lts(paths, base):
    """Blender 4.5 LTS first, then unversioned folders, then the newest other version."""

    def key(path):
        try:
            text = path.relative_to(base).as_posix()
        except ValueError:
            text = path.as_posix()
        version = _blender_version(text)
        if version is None:
            return (1, (), text)
        rank = 0 if version[:2] == _LTS else 2
        return (rank, tuple(-n for n in version), text)

    return sorted(paths, key=key)


def _portable_blenders(folder):
    """Blender unpacked under ``local/blender`` (any OS layout, up to two folders deep)."""
    found = []
    for depth in ("", "*/", "*/*/"):
        for program in _PROGRAMS:
            found.extend(folder.glob(depth + program))
        found.extend(p / "Contents/MacOS/Blender" for p in folder.glob(depth + "*.app"))
    unique = list(dict.fromkeys(found))
    return _prefer_lts(unique, folder)


def _system_blenders(platform=None, home=None, root=None):
    """Standard installation places for this operating system, most likely first.

    ``home`` and ``root`` (the file-system root) exist so tests can use a fake tree.
    """
    platform = sys.platform if platform is None else platform
    home = Path.home() if home is None else Path(home)
    root = Path("/") if root is None else Path(root)
    if platform == "win32":
        bases = [
            Path(os.environ.get("PROGRAMFILES", "C:/Program Files")),
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
        ]
        candidates = []
        for base in bases:
            candidates.extend(sorted(base.glob("Blender Foundation/Blender */blender.exe")))
        # One order over every root: 4.5 LTS first (wherever it is), then the newest other version.
        # The version comes from the last "x.y" in the path, i.e. the "Blender x.y" folder.
        return _prefer_lts(list(dict.fromkeys(candidates)), Path(""))
    if platform == "darwin":
        candidates = []
        # Homebrew's cask and the official disk image both install to /Applications.
        for apps in (root / "Applications", home / "Applications"):
            bundles = [apps / "Blender.app"] + sorted(apps.glob("Blender*.app"))
            candidates.extend(
                _program(p) for p in _prefer_lts(list(dict.fromkeys(bundles)), apps)
            )
        return candidates
    candidates = [root / p for p in ("snap/bin", "usr/local/bin", "usr/bin")]
    candidates = [folder / "blender" for folder in candidates]
    for base in (root / "opt", home):
        folders = _prefer_lts(sorted(base.glob("blender*")), base)
        candidates.extend(folder / "blender" for folder in folders)
    return candidates


def find_blender():
    """Prefer an explicit override, then the local install, PATH and system locations."""
    explicit = os.getenv("PLANFILM_BLENDER", "").strip()
    if explicit:
        explicit = _program(Path(explicit))
        if _usable_blender(explicit):
            return explicit
    try:
        saved = (ROOT / "local/blender-path.txt").read_text(encoding="utf-8-sig").strip()
    except (OSError, UnicodeError):
        saved = ""
    if saved and "\n" not in saved:
        local = _program(Path(saved))
        if not local.is_absolute():
            # A downloader may record the path relative to the project folder.
            local = ROOT / local
        if _usable_blender(local):
            return local
    portable = next(
        (p for p in _portable_blenders(ROOT / "local" / "blender") if _usable_blender(p)), None
    )
    if portable:
        return portable
    path = shutil.which("blender")
    if path:
        # Blender runs in a temporary work directory, so PATH entries must be absolute.
        found = Path(path).absolute()
        if _usable_blender(found):
            return found
    return next((p for p in _system_blenders() if _usable_blender(p)), None)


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


def failure(log_path):
    """What to tell the user after Blender stopped with an error."""
    from planfilm.furniture.packs import MISMATCH

    text = f"Blender işlemi başarısız. Yerel kayıt {log_path.name}"
    try:
        lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return text
    found = next((line.split(MISMATCH, 1)[1].strip() for line in reversed(lines) if MISMATCH in line), None)
    return f"Çekim başlamadan durdu, sahne plana uymuyor. {found}. Yerel kayıt {log_path.name}" if found else text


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
    require(exe, MISSING_BLENDER)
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
                env=child_env(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        if result.returncode:
            raise ValueError(failure(folder / f"{uid}.log"))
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
# The edited film also has the sizes the Studio offers.
EDIT_QUALITIES = {**TOUR_QUALITIES, **film_style.SIZES}


def tour_options(plan, quality="draft", *, presentation=False, walk=False, edit=False):
    """Reject invalid jobs before the studio saves a plan or launches Blender."""
    scene = plan
    if edit:
        plan, scene = film_style.settled(plan), film_style.dress(plan)
    render_options(plan, 0, "interior", "draft" if edit and quality in film_style.SIZES else quality)
    if edit:
        require(quality in EDIT_QUALITIES, "Film boyutu 360p, 720p, 1080p veya 4k olmalı (draft ve final de geçerli).")
    require(edit or quality in TOUR_QUALITIES, "Tur kalitesi draft veya final olmalı.")
    validate_tour(plan)
    if presentation or walk or edit:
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
    if edit:
        edit_film.validate_edit(scene)
    width, samples = (EDIT_QUALITIES if edit else TOUR_QUALITIES)[quality]
    if edit and film_style.enabled(plan):
        samples = min(samples, film_style.SAMPLES)
    return width, samples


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
    edit=False,
):
    """Render and verify a native Blender tour before publishing its MP4."""
    require(type(edit) is bool, "Kurgu filmi seçimi geçersiz.")
    if edit:
        require(not (exterior or showcase or explore or walk), "Birden çok tur aynı anda seçilemez.")
        return render_edit(plan, folder, quality, blender=blender, onstage=onstage)
    require(type(exterior) is bool, "Bahçe çekimi seçimi geçersiz.")
    require(type(showcase) is bool, "Sunum turu seçimi geçersiz.")
    require(type(explore) is bool, "Keşif turu seçimi geçersiz.")
    require(type(walk) is bool, "Yürüyüş seçimi geçersiz.")
    require(sum((showcase, exterior, explore, walk)) <= 1, "Birden çok tur aynı anda seçilemez.")
    width, samples = tour_options(
        plan, quality, presentation=showcase or explore or walk, walk=walk
    )
    exe = blender or find_blender()
    require(exe, MISSING_BLENDER)
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    kind, frames = ("exterior", 120) if exterior else ("tour", 360)
    events = None
    if showcase:
        # The storyboard's own end, so a longer staged opening is counted.
        events = showcase_events(plan)
        kind, frames = "showcase", max(e["end"] for e in events)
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
            "--blend",
            str(clip.with_suffix(".blend")),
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
                env=child_env(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except subprocess.TimeoutExpired as error:
                raise ValueError(
                    f"Blender turu zaman aşımına uğradı. Yerel kayıt {log_path.name}"
                ) from error
        if result.returncode:
            raise ValueError(failure(log_path))
        if onstage:
            onstage("qa")
        size = check_motion(clip, width, frames=frames)
        os.replace(clip, output)
        scene = clip.with_suffix(".blend")
        kept = scene.is_file()
        if kept:
            os.replace(scene, output.with_suffix(".blend"))
    return {
        "file": output.name,
        "revision": digest(plan),
        "quality": quality,
        "size": size,
        "frames": frames,
        "fps": 24,
        **({"events": events} if events is not None else {}),
        **({"blend": True} if kept else {}),
        "seconds": round(time.monotonic() - started, 2),
    }


def check_motion(path, width=None, *, frames=144, fade=0):
    """Decode and check every frame; the last ``fade`` frames may be black."""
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
            require(thumb.std() > 1 or i >= frames - fade, f"Klipte {i + 1}. kare boş görünüyor.")
            if first is None:
                first = thumb
        require(cv2.absdiff(first, thumb).mean() > 0.1, "Klipte hareket saptanmadı.")
        return [bgr.shape[1], bgr.shape[0]]
    finally:
        clip.release()


_QUIET = ("Fra:", "Time:", "Append frame", "Saved:")


def _blender_run(cmd, cwd, log_path, timeout):
    """Run Blender, keeping only the lines worth reading in the log.

    Cycles prints a progress line per object and sample; over a thousand separately
    rendered frames that made a log of half a gigabyte, so those lines are dropped.
    """
    with log_path.open("a", encoding="utf-8") as log:
        process = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
                env=child_env(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        killed = []
        timer = threading.Timer(timeout, lambda: (killed.append(True), process.kill()))
        timer.start()
        try:
            for raw in process.stdout:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if line.strip() and not line.startswith(_QUIET):
                    log.write(line + "\n")
                    log.flush()
            process.wait()
        finally:
            timer.cancel()
            process.stdout.close()
    if killed:
        raise ValueError(f"Blender zaman aşımına uğradı. Yerel kayıt {log_path.name}")
    if process.returncode:
        raise ValueError(failure(log_path))


def edit_selection(numbers, cuts):
    """Validated, sorted setup numbers to re-render (None renders every setup)."""
    if numbers is None:
        return None
    chosen = sorted(set(numbers))
    require(
        chosen and all(type(n) is int and 1 <= n <= len(cuts) for n in chosen),
        f"Çekim numarası 1–{len(cuts)} arasında olmalı.",
    )
    return chosen


def render_edit(plan, folder, quality="draft", *, blender=None, onstage=None, work=None, setups=None):
    """Render the edited film setup by setup, then join the clips with plain cuts.

    ``work`` keeps the setup frames and clips (``<uid>-kurgu`` beside the film when
    omitted). With ``setups`` (setup numbers) only those are rendered again in an
    existing work folder of the same plan revision and quality; the others are reused
    and every clip is joined again.
    """
    revision = digest(plan)
    width, samples = tour_options(plan, quality, presentation=True, edit=True)
    plan = film_style.dress(plan)
    exe = blender or find_blender()
    require(exe, MISSING_BLENDER)
    if film_style.enabled(plan):
        from planfilm import grading

        # Hours of rendering must not end in a film without its titles.
        font = grading.font_file(exe)
        require(font, MISSING_FONT)
    folder = Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    started = time.monotonic()
    cuts = edit_film.setups(plan)
    events = edit_film.events(plan)
    frames = events[-1]["end"]
    uid = f"kat-1-edit-{uuid.uuid4().hex[:10]}"
    if work is None:
        require(setups is None, "Tek çekimi yeniden çizmek için önceki çalışma klasörünü verin.")
        work = folder / f"{uid}-kurgu"
    work = Path(work).resolve()
    manifest = work / "manifest.json"
    chosen = edit_selection(setups, cuts)
    if chosen is not None:
        try:
            saved = json.loads(manifest.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise ValueError("Çalışma klasöründe önceki kurgu bulunamadı.") from error
        require(
            saved.get("revision") == revision and saved.get("quality") == quality,
            "Çalışma klasörü bu plan sürümüne veya kaliteye ait değil.",
        )
    work.mkdir(parents=True, exist_ok=True)
    write(work / "plan.json", plan)
    write(work / "cuts.json", edit_film.to_json(cuts))
    write(manifest, dict(revision=revision, quality=quality, width=width, samples=samples))
    log_path = folder / f"{uid}.log"
    log_path.write_text("", encoding="utf-8")
    script = [str(exe), "--background", "--factory-startup", "--disable-autoexec",
              "--python-exit-code", "1", "--python"]
    render_cmd = script + [
        str(ROOT / "planfilm/blend_tour.py"), "--",
        "--plan", str(work / "plan.json"),
        "--out", str(work / "still.png"),
        "--width", str(width),
        "--samples", str(samples),
        "--edit",
        "--work", str(work),
        "--cuts", str(work / "cuts.json"),
    ]
    if chosen is not None:
        render_cmd += ["--setups", ",".join(map(str, chosen))]
    count = frames if chosen is None else sum(cuts[n - 1].frames for n in chosen)
    if onstage:
        onstage("render", log_path, frames, 0)
    # Several times the usual or the known speed: only a render that hangs is stopped.
    patience = max(10, 5 * film_style.SPEED[quality], 5 * film_style.speeds()[quality][0])
    _blender_run(render_cmd, work, log_path, max(21600, count * patience))
    if film_style.enabled(plan):
        from planfilm.editing import music

        grading.folders(work, cuts, grading.titles(plan, cuts), font)
        music.write(work / "music.wav", cuts)
    if onstage:
        onstage("qa")
    film = work / "film.mp4"
    join_cmd = script + [
        str(ROOT / "planfilm/editing/blend_join.py"), "--",
        "--work", str(work),
        "--cuts", str(work / "cuts.json"),
        "--out", str(film),
        "--width", str(width),
    ]
    if film_style.enabled(plan):
        join_cmd += ["--music", str(work / "music.wav")]
    _blender_run(join_cmd, work, log_path, 3600)
    fade = 0
    if film_style.enabled(plan):
        from .grading import FADE_OUT as fade
    size = check_motion(film, width, frames=frames, fade=fade)
    output = folder / f"{uid}.mp4"
    shutil.copyfile(film, output)
    if film_style.enabled(plan) and chosen is None:
        film_style.note_speed(
            quality, time.monotonic() - started, frames, rooms=film_style.room_frames(cuts),
        )
    timing = {}
    for s in cuts:
        try:
            done = json.loads((work / f"setup-{s.number:02}" / "done.json").read_text(encoding="utf-8"))
            timing[s.number] = done.get("seconds")
        except (OSError, ValueError):
            timing[s.number] = None
    return {
        "file": output.name,
        "revision": revision,
        "quality": quality,
        "size": size,
        "frames": frames,
        "fps": 24,
        "events": events,
        "work": str(work),
        "rendered": chosen or [s.number for s in cuts],
        "setupSeconds": timing,
        "seconds": round(time.monotonic() - started, 2),
    }
