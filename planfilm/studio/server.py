"""A loopback-only workspace. Model calls require explicit opt-in on fresh uploads."""

import base64
import copy
import json
import os
import re
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from install import blender_version
from tools import fetch_blender, fetch_materials

from planfilm import film_style
from planfilm.landscape.environments import ENVIRONMENTS
from planfilm.materials import looks
from planfilm.shared import lang

from . import access, daylight, doubts, naming, reuse
from planfilm.agents import brief
from planfilm.furniture import film_pack
from .agent_jobs import AgentJobs
from .house_jobs import HouseJobs
from planfilm.agents.contract import ROOT, digest, inspect, read_plan, require, validate
from planfilm.reader import straight
from planfilm.reader.vision import trace
from planfilm.engine import find_blender, render, render_options, render_tour, tour_options, write
from .flow import Flow
from planfilm.furniture.furnishings import FURNISHINGS

EXAMPLE = ROOT / "examples/avlu.json"
COMPANIONS = ("photo", "before", "detail")
PRESENTATION_TOURS = ("showcase", "explore", "walk", "edit")
TOUR_VARIANTS = ("exterior", *PRESENTATION_TOURS)
UPLOAD_PREVIEW_LIMIT = 8
PLOT_LIMIT = 10_000_000  # bytes of a file with the outline of a plot
UPLOAD_PREVIEW_SECONDS = 15 * 60
RAW_UPLOAD_ROUTES = (
    "/api/analyze",
    "/api/match",
    "/api/plot",
    "/api/osm",
    "/api/preview",
    "/api/straight",
    "/api/flow/finish",
    "/api/ai/start",
    "/api/ai/house",
    "/api/ai/direct",
)
# Raw routes that accept an empty body (a director ticket without an upload).
EMPTY_BODY_ROUTES = ("/api/ai/direct",)
STATIC = {
    "/": "flow.html",
    "/index.html": "flow.html",
    "/flow.js": "flow.js",
    "/lang.js": "lang.js",
    "/lang/tr.json": "lang/tr.json",
    "/lang/en.json": "lang/en.json",
    "/scene.js": "scene.js",
    "/garden.js": "garden.js",
    "/plot.js": "plot.js",
    "/osm.js": "osm.js",
    "/flow.css": "flow.css",
    "/overlay.js": "overlay.js",
    "/editor": "index.html",
    "/app.js": "app.js",
    "/plan.js": "plan.js",
    "/route.js": "route.js",
    "/design.js": "design.js",
    "/studio.css": "studio.css",
}
# Served types that must not depend on the operating system's registry.
MIME_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".webp": "image/webp",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".glb": "model/gltf-binary",
    ".blend": "application/octet-stream",
    ".txt": "text/plain; charset=utf-8",
    ".log": "text/plain; charset=utf-8",
}


def tour_mode(record):
    """Resolve the single selected variant, including legacy unflagged tours."""
    if not record.get("tour"):
        return None
    return next((key for key in TOUR_VARIANTS if record.get(key)), "tour")


def local_models():
    conn = HTTPConnection("127.0.0.1", 11434, timeout=1)
    try:
        conn.request("GET", "/api/tags")
        response = conn.getresponse()
        if response.status != 200:
            return []
        rows = json.loads(response.read(512_000))["models"]
        return [
            m["name"]
            for m in rows
            if m.get("size", 0) > 0
            and not m.get("remote_host")
            and isinstance(m["name"], str)
            and "cloud" not in m["name"].lower()
        ]
    except (OSError, KeyError, ValueError, TypeError, HTTPException, AttributeError):
        return []
    finally:
        conn.close()


def look_swatches():
    """CSS colours for the look picker: four plank tones per floor, one paint per wall,
    and roof, wall and accent colours per exterior character (facade)."""
    from planfilm.building.facades import SWATCHES

    return dict(
        floor={key: ["#" + tone for tone in value[1]] for key, value in looks.FLOORS.items()},
        walls={key: "#" + value[1] for key, value in looks.WALLS.items()},
        facade={key: ["#" + tone for tone in SWATCHES[key]] for key in looks.FACADES},
    )


def wizard_previews():
    """Sample photos of the request wizard that exist under web/catalog/preview.

    Names come from the look and pack catalogues only (tools/render_wizard_previews.py
    renders them), so a request can never name another file.
    """
    names = {f"room-{f}-{w}" for f in ("base", *looks.FLOORS) for w in ("base", *looks.WALLS)}
    names |= {f"light-{k}" for k in looks.LIGHTS}
    names |= {f"facade-{k}" for k in ("base", *looks.FACADES)}
    names |= {f"pack-{k}" for k in brief.PACKS} | {f"film-{k}" for k in film_style.PRESETS}
    names |= {f"env-{f}-{e}" for f in ("base", *looks.FACADES) for e in ENVIRONMENTS}
    names |= {f"env-{f}-{e}-pool" for f in ("base", *looks.FACADES) for e in ENVIRONMENTS}
    folder = ROOT / "web" / "catalog" / "preview"
    return sorted(n for n in names if (folder / (n + ".webp")).is_file())


def preserve_comparison(original, before):
    """Keep the last frame without making a valid render depend on extra storage."""
    try:
        os.link(original, before)
    except FileExistsError:
        return
    except OSError:
        # A FAT volume or network drive may not support hard links.
        try:
            with tempfile.TemporaryDirectory(dir=before.parent) as tmp:
                staged = Path(tmp) / before.name
                shutil.copyfile(original, staged)
                if not before.exists() and not before.is_symlink():
                    os.replace(staged, before)
        except OSError:
            return


class RevisionConflict(ValueError):
    """A guarded request no longer applies to the active plan."""


class AgentDisabled(ValueError):
    """The Studio user has not enabled the requested action."""


class DownloadConflict(ValueError):
    """A download and another local job cannot run together."""


@dataclass(frozen=True)
class UploadPreview:
    revision: str
    source: str | None
    sha256: str
    suffix: str
    width: float
    source_width: float
    plan: dict
    bare: dict
    windows: list
    passages: list
    expires: float
    # {"report": public art-direction report, "plans": {candidate id: plan}}
    direction: dict | None = None
    # An approved library record: read-only, agents never propose changes to it.
    reused: bool = False


def direct_upload(raw, bare, plan):
    """Run local art direction for a fresh trace. Failures keep the baseline, visibly."""
    from planfilm.agents import art_direction

    try:
        report, plans = art_direction.direct(raw, bare, plan)
    except Exception as exc:  # the upload must stay usable with its baseline suggestion
        import traceback

        traceback.print_exc()
        report, plans = art_direction.failed(exc), {}
    return dict(report=report, plans=plans)


class Workspace:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.state_file = self.root / "session.json"
        self.exe = find_blender()
        self.models = local_models()
        self.busy = False
        self.stage = "idle"
        self.frame_log = None
        self.error = None
        self.connected = False
        self.approval = None
        self.pending = None
        self.connection_id = 0
        self.walk_check = (None, None)
        self.upload_previews = {}
        self.setup_token = secrets.token_hex(24)
        self.blender_info = None
        self.downloads = {
            name: dict(running=False, done=0, total=0, error=None, success=False)
            for name in ("blender", "materials", "film-pack")
        }
        self.flow = Flow(self)
        self.ai = AgentJobs(self, conflict=RevisionConflict)
        self.house = HouseJobs()
        self.data = {"plan": read_plan(EXAMPLE), "outputs": [], "source": None}
        if self.state_file.exists():
            self.data = json.loads(self.state_file.read_text(encoding="utf8"))
            validate(self.data["plan"])

    def companion(self, record, kind="photo"):
        """Match a local editorial comparison to one exact interior still."""
        if record["view"] == "interior" and not record.get("movie"):
            name = record["file"] + f"-{kind}.png"
            if (
                Path(name).name == name
                and (self.root / name).is_file()
                and not (self.root / name).is_symlink()
            ):
                return name

    def files(self):
        # Only artifacts for the current revision are addressable. No path traversal.
        allow = set()
        if self.data["source"]:
            allow.add(self.data["source"])
        for item in self.data["outputs"]:
            if item.get("tour"):
                allow.add(item["file"] + ".mp4")
                if item.get("blend"):
                    allow.add(item["file"] + ".blend")
                continue
            for kind in COMPANIONS:
                if name := self.companion(item, kind):
                    allow.add(name)
            for ext in ("mp4", "blend") if item.get("movie") else ("png", "glb", "blend"):
                allow.add(item["file"] + "." + ext)
        return {
            "/files/" + p: self.root / p
            for p in allow
            if Path(p).name == p and not (self.root / p).is_symlink()
        }

    def _progress(self):
        """Read only the tail of the active Blender log, never expose log content."""
        if self.stage != "render" or not self.frame_log:
            return None
        path, total, offset = self.frame_log
        try:
            with path.open("rb") as log:
                log.seek(max(0, log.seek(0, 2) - 16384))
                tail = log.read()
            # The edited film renders scene times out of order; it reports film frames.
            frames = re.findall(rb"PlanFilm kare (\d{1,8})\b", tail) or re.findall(
                rb"(?:^|[\r\n])Fra:(\d{1,8})\b", tail
            )
        except OSError:
            return None
        if frames and 1 <= (frame := int(frames[-1]) - offset) <= total:
            return dict(frame=frame, total=total)

    def film_pack(self):
        """State of the film style's free texture and furniture pack."""
        with self.lock:
            return dict(film_pack.status(), **self.downloads["film-pack"])

    def active_download(self):
        return next((name for name, job in self.downloads.items() if job["running"]), None)

    def require_download_idle(self):
        if self.active_download():
            raise DownloadConflict("İndirme sürüyor. Tamamlanınca yeniden dene.")

    def setup(self):
        with self.lock:
            exe = self.blender()
            known = self.blender_info
        if exe and (known is None or known[1] != str(exe)):
            # The first start of Blender can take seconds: ask outside the lock.
            version = blender_version(exe)
            known = version, str(exe)
            if version:
                self.blender_info = known
        with self.lock:
            platform = fetch_blender.current_platform()
            entry = fetch_blender.MANIFEST.get(platform)
            version, path = known if exe else (None, None)
            return dict(
                token=self.setup_token,
                active=self.active_download(),
                blender=dict(
                    ready=bool(exe), version=version, path=path,
                    bytes=entry["size"] if entry else None,
                    disk=fetch_blender.required_space(entry) if entry else None,
                    **self.downloads["blender"],
                ),
                materials=dict(fetch_materials.pack_status(), **self.downloads["materials"]),
            )

    def fetch_setup(self, name):
        if name == "blender":
            platform = fetch_blender.current_platform()
            require(platform, "Bu sistemde Blender’ı blender.org üzerinden kur.")
            entry = fetch_blender.MANIFEST[platform]

            def install(progress):
                fetch_blender.install(
                    fetch_blender.ROOT, platform, entry, fetch_blender.DOWNLOADS, progress=progress
                )
                with self.lock:
                    self.exe = find_blender()
                    if not self.exe:
                        raise ValueError("Blender executable was not found after install")

            self._start_download(name, install, self.blender)
        else:
            self._start_download(
                name, fetch_materials.install_pack, lambda: fetch_materials.pack_status()["ready"]
            )
        return self.setup()

    def fetch_film_pack(self):
        self._start_download("film-pack", film_pack.install, lambda: film_pack.status()["ready"])
        return self.film_pack()

    def _start_download(self, name, install, ready):
        """Use the same workspace lock for download and render starts."""
        with self.lock:
            self.require_download_idle()
            if self.busy or self.ai.drafting:
                raise DownloadConflict("Yerel işlem sürüyor. Tamamlanınca yeniden dene.")
            if ready():
                return
            job = self.downloads[name]
            job.update(running=True, done=0, total=0, error=None, success=False)

        def progress(done, total):
            with self.lock:
                job.update(done=done, total=total)

        def work():
            error = None
            try:
                install(progress)
            except Exception as exc:
                print(f"[Studio {name}] {exc}", file=sys.stderr)
                label = {
                    "blender": "Blender",
                    "materials": "Malzeme paketi",
                    "film-pack": "Film paketi",
                }[name]
                hint = "Bağlantıyı ve boş disk alanını kontrol edip yeniden dene."
                if isinstance(exc, fetch_blender.Failure) and exc.code == 5:
                    hint = "Diskte yer açıp yeniden dene."
                error = f"{label} kurulamadı. {hint}"
            finally:
                with self.lock:
                    job.update(running=False, error=error, success=error is None)

        try:
            threading.Thread(target=work, daemon=True).start()
        except RuntimeError:
            with self.lock:
                job.update(running=False)
            raise

    def blender(self):
        """The Blender to use; looked up again while none is known (installed after start)."""
        if self.exe is None and not self.downloads["blender"]["running"]:
            self.exe = find_blender()
        return self.exe

    def state(self):
        from planfilm.reader.room_reader import ocr_status, tesseract_status

        with self.lock:
            self.blender()
            report = inspect(self.data["plan"])
            floors = report["floors"]
            joined = {}
            for rec in self.data["outputs"]:
                prefix = "/files/" + rec["file"]
                o = joined.setdefault(
                    (rec["floor"], rec["view"]),
                    dict(floor=rec["floor"], view=rec["view"], quality=rec["quality"]),
                )
                if kind := tour_mode(rec):
                    if kind in PRESENTATION_TOURS:
                        o[kind + "Events"] = rec.get("events", [])
                    o[kind + "Quality"] = rec["quality"]
                    o[kind] = prefix + ".mp4"
                    if rec.get("blend"):
                        o[kind + "Blend"] = prefix + ".blend"
                elif rec.get("assembly"):
                    o["assemblyQuality"] = rec["quality"]
                    o["assembly"] = prefix + ".mp4"
                    o["assemblyBlend"] = prefix + ".blend"
                elif rec.get("movie"):
                    o["clipQuality"] = rec["quality"]
                    o["movie"] = prefix + ".mp4"
                    o["motionBlend"] = prefix + ".blend"
                else:
                    o["stillQuality"] = rec["quality"]
                    for kind in COMPANIONS:
                        if name := self.companion(rec, kind):
                            o[kind] = "/files/" + name
                    o.update(url=prefix + ".png", blend=prefix + ".blend", glb=prefix + ".glb")
            outputs = list(joined.values())
            n = sum(f["walls"] for f in floors)
            missing = report["review"]
            route_issue = report["routeIssue"]
            walk_issue = None
            plan = self.data["plan"]
            if not route_issue and "walk" in plan.get("tour", {}):
                if self.walk_check[0] != report["revision"]:
                    try:
                        tour_options(plan, "draft", presentation=True, walk=True)
                    except ValueError as exc:
                        walk_issue = str(exc)
                    self.walk_check = report["revision"], walk_issue
                walk_issue = self.walk_check[1]
            geometry = [issue for issue in missing if issue != route_issue]
            if walk_issue:
                missing.append(walk_issue)
            done = "done" if outputs else "waiting"
            running = self.stage in ("render", "qa")
            agents = [
                dict(name="Plan okuyucu", status="done", detail=f"{len(floors)} kat · {n} duvar"),
                dict(
                    name="Geometri denetimi",
                    status="waiting" if geometry else "done",
                    detail=geometry[0] if geometry else "Ölçü ve açıklık denetimi geçti",
                ),
                dict(
                    name="Yerleşim",
                    status="running" if self.stage == "advise" else "done",
                    detail="Model önerisi hazırlanıyor"
                    if self.stage == "advise"
                    else f"{sum(f['items'] for f in floors)} nesne · {sum(f['openings'] for f in floors)} açıklık",
                ),
                dict(
                    name="Blender",
                    status="error"
                    if self.error
                    else "running"
                    if self.stage == "render"
                    else "done"
                    if running
                    else done,
                    detail="Sahne işleniyor"
                    if self.stage == "render"
                    else "Yerel render"
                    if self.exe
                    else "Kurulum gerekli",
                ),
                dict(
                    name="Çıktı kontrolü",
                    status="running" if self.stage == "qa" else done,
                    detail=f"{len(outputs)} görünüm" if outputs else "PNG · GLB · BLEND",
                ),
            ]
            if "tour" in self.data["plan"]:
                agents.insert(
                    3,
                    dict(
                        name="Kamera ve rota",
                        status="error" if route_issue or walk_issue else "done",
                        detail=route_issue
                        or walk_issue
                        or f"{len(self.data['plan']['tour']['path'])} nokta · Duvar, açıklık ve dolap denetimi geçti",
                    ),
                )
            custom = os.getenv("PLANFILM_MATERIALS")
            textures = ROOT / "local" / "materials"
            if custom:
                textures = Path(custom).expanduser()
            elif not textures.is_dir():
                textures = ROOT / "planfilm" / "materials"
            # Check the maps used by Blender, without reading image data at every poll.
            groups = ("oak", "veneer", "stone", "linen", "plaster", "rug")

            def available(group, role):
                return any(
                    (textures / group / f"{role}.{ext}").is_file()
                    for ext in ("jpg", "png", "jpeg", "exr", "webp")
                )

            active = [group for group in groups if available(group, "color")]
            complete = len(active) == len(groups) and all(
                available(group, role) for group in groups for role in ("height", "roughness")
            )
            return dict(
                plan=self.data["plan"],
                connection=self.connection(),
                source=("/files/" + self.data["source"] if self.data["source"] else None),
                textures=dict(
                    active=active,
                    complete=complete,
                    custom=bool(custom),
                    woodland=(textures / "daylight" / "autumn_forest_04.hdr").is_file(),
                ),
                blender=bool(self.exe),
                tesseract=tesseract_status(),
                ocr=ocr_status(),
                saved=self.state_file.exists(),
                progress=self._progress(),
                models=self.models,
                outputs=outputs,
                agents=agents,
                busy=self.busy,
                error=self.error,
                review=missing,
                routeIssue=route_issue,
                walkIssue=walk_issue,
                revision=report["revision"],
            )

    def _check_revision(self, expected, plan=None):
        """Check under self.lock, in the same critical section as the write or job start."""
        if expected is None:
            return  # Older clients do not send If-Match.
        current = self.data["plan"]
        if expected != digest(current) or (plan is not None and plan != current):
            raise RevisionConflict(
                "Plan sürümü değişti. Düzenlemelerinizi JSON olarak indirip sayfayı yenileyin."
            )

    def save(self, plan, source=False, *, expected=None, source_width=None):
        with self.lock:
            self._check_revision(expected)
            require(not self.busy, "İşlem tamamlanana kadar bekleyin.")
            validate(plan)
            if self.pending and plan == self.pending["proposal"]:
                self.pending = None
            fresh = plan != self.data["plan"] or source is not False
            if fresh:
                data = dict(
                    plan=plan, outputs=[], source=self.data["source"] if source is False else source
                )
                width = self.data.get("sourceWidth") if source is False else source_width
                if width is not None:
                    data["sourceWidth"] = width
                write(self.state_file, data)
                self.data = data
                self.approval = self.pending = None
                self.connection_id += 1
                if source is not False:
                    self.connected = False
            self.error = None
            return self.state()

    def _source_path(self):
        name = self.data["source"]
        if name and Path(name).name == name:
            path = self.root / name
            if path.is_file() and not path.is_symlink():
                return path

    def remember(self, expected):
        with self.lock:
            self._check_revision(expected)
            source = self._source_path()
            require(source is not None, "Kaydetmek için kaynak çizimi yükleyin.")
            return reuse.register(
                self.root, source, self.data["plan"], self.data.get("sourceWidth")
            )

    def match_upload(self, raw, width=None):
        return reuse.summary(reuse.approved(self.root, reuse.source_key(raw), width))

    def straighten(self, raw):
        """A crooked or shaded drawing made straight, for the browser to go on with."""
        if reuse.approved(self.root, reuse.source_key(raw), None):
            return dict(image=None)  # its approved plan belongs to the picture as it is
        better = straight.photo(raw)
        return dict(image=None if better is raw else base64.b64encode(better).decode("ascii"))

    def _trace_upload(self, raw, width):
        with tempfile.TemporaryDirectory(dir=self.root) as folder:
            path = Path(folder) / "source"
            path.write_bytes(raw)
            return trace(path, width)

    def preview_upload(self, raw, width, *, try_reuse, expected=None, token=None, answers=None):
        """Read a drawing and furnish it. With the ``token`` of an earlier preview of the same
        drawing and the user's ``answers`` about its rooms, that reading is furnished again."""
        from planfilm.agents.autolayout import suggest_layout

        with self.lock:
            self._check_revision(expected)
            require(not self.busy, "İşlem tamamlanana kadar bekleyin.")
            revision, source = digest(self.data["plan"]), self.data["source"]
            earlier = self.upload_previews.get(token) if token else None
        key = reuse.source_key(raw)
        reuse.check_width(width)
        suffix = reuse.image_suffix(raw)
        if token:
            require(
                earlier is not None and earlier.expires > time.monotonic() and not earlier.reused
                and (earlier.sha256, earlier.width) == (key, width),
                "Önizleme oturumu bulunamadı. Çizimi yeniden önizleyin.",
            )
        record = reuse.approved(self.root, key, width) if try_reuse else None
        if record is None:
            if token:
                traces = naming.named(earlier.bare, answers)
            else:
                traces = [self._trace_upload(raw, width)]
            for bare in traces:
                plan = suggest_layout(bare)
                if "tour" in plan:
                    break
            validate(plan)
            direction = direct_upload(raw, bare, plan)
        else:
            from planfilm.agents.art_direction import protected

            plan = bare = record["plan"]
            note = "Onaylı kayıt yeniden kullanıldı. Ajanlar bu planı değiştirmez."
            direction = dict(report=protected(plan, note), plans={})
        windows = daylight.suggest_windows(plan) if record is None else []
        passages = access.suggest_access(plan, windows) if record is None else []
        token = os.urandom(24).hex()
        with self.lock:
            self._check_revision(revision)
            if self.data["source"] != source:
                raise RevisionConflict("Kaynak çizim değişti. Önizlemeyi yeniden hazırlayın.")
            now = time.monotonic()
            self.upload_previews = {
                old_token: preview
                for old_token, preview in self.upload_previews.items()
                if preview.expires > now
            }
            if len(self.upload_previews) >= UPLOAD_PREVIEW_LIMIT:
                del self.upload_previews[next(iter(self.upload_previews))]
            self.upload_previews[token] = UploadPreview(
                revision=revision,
                source=source,
                sha256=key,
                suffix=suffix,
                width=width,
                source_width=record["width"] if record else width,
                plan=plan,
                bare=bare,
                windows=windows,
                passages=passages,
                expires=now + UPLOAD_PREVIEW_SECONDS,
                direction=direction,
                reused=record is not None,
            )
        return dict(
            token=token,
            plan=copy.deepcopy(plan),
            reused=record is not None,
            suggested=plan != bare,
            windowProposals=copy.deepcopy(windows),
            accessProposals=copy.deepcopy(passages),
            barePlan=copy.deepcopy(bare) if plan != bare else None,
            direction=copy.deepcopy(direction["report"]),
            rooms=naming.listing(bare, plan) if record is None else None,
            doubts=doubts.signs(bare) if record is None and earlier is None else [],
            # Display-only. Flow resolves every choice again using this upload token.
            variants={
                key: copy.deepcopy(value)
                for key, value in direction["plans"].items()
                if key != "baseline" and key in direction["report"].get("order", ())
            },
        )

    def _install_upload(self, raw, plan, width, suffix, *, expected=None):
        path = self.root / ("plan-" + os.urandom(8).hex() + suffix)
        try:
            path.write_bytes(raw)
            return self.save(plan, path.name, expected=expected, source_width=width)
        except Exception:
            with self.lock:
                if self.data["source"] != path.name:
                    path.unlink(missing_ok=True)
            raise

    def apply_upload(
        self, raw, width, token, *, bare, windows=False, passages=False, expected=None
    ):
        reuse.check_width(width)
        key = reuse.source_key(raw)
        with self.lock:
            self._check_revision(expected)
            require(not self.busy, "İşlem tamamlanana kadar bekleyin.")
            preview = self.upload_previews.get(token)
            require(
                preview is not None and preview.expires > time.monotonic(),
                "Önizleme oturumu bulunamadı. Çizimi yeniden önizleyin.",
            )
            self._check_revision(preview.revision)
            if self.data["source"] != preview.source:
                raise RevisionConflict("Kaynak çizim değişti. Önizlemeyi yeniden hazırlayın.")
            require(preview.sha256 == key, "Önizlemedeki kaynak çizimi yeniden seçin.")
            require(preview.width == width, "Önizleme genişliği değişti.")
            plan = preview.bare if bare else preview.plan
            if passages:
                require(any(preview.passages), "Bu önizlemede geçiş önerisi yok.")
                plan = access.with_access(plan, preview.passages)
            if windows:
                require(any(preview.windows), "Bu önizlemede pencere önerisi yok.")
                plan = daylight.with_windows(plan, preview.windows)
            source = self._source_path() if plan == self.data["plan"] else None
            if source is not None:
                with source.open("rb") as stream:
                    saved_raw = stream.read(reuse.IMAGE_LIMIT + 1)
                if saved_raw == raw:
                    # Keep the active revision and every existing render for it.
                    result = self.save(self.data["plan"], expected=preview.revision)
                    del self.upload_previews[token]
                    return result
            result = self._install_upload(
                raw, plan, preview.source_width, preview.suffix, expected=preview.revision
            )
            del self.upload_previews[token]
            return result

    def upload(self, raw, width, *, expected=None):
        with self.lock:
            self._check_revision(expected)
            require(not self.busy, "İşlem tamamlanana kadar bekleyin.")
        plan = self._trace_upload(raw, width)
        suffix = reuse.image_suffix(raw)
        # Another tab may have saved a different plan while tracing the image.
        return self._install_upload(raw, plan, width, suffix, expected=expected)

    def submit(self, body, movie=False, *, expected=None):
        plan = body.get("plan")
        args = (body.get("floor"), body.get("view"), body.get("quality"))
        assembly = body.get("assembly", False)
        require(
            type(assembly) is bool and (not assembly or (movie and args[1] == "iso")),
            "Kurulum animasyonu için izometrik klip seçin.",
        )
        tour = body.get("tour", False)
        require(type(tour) is bool, "Tur seçimi geçersiz.")
        variants = [body.get(key, False) for key in TOUR_VARIANTS]
        require(all(type(v) is bool for v in variants), "Tur türü geçersiz.")
        require(
            not any(variants) or (tour and sum(variants) == 1 and not assembly),
            "Her çekim için tek bir tur türü seçin.",
        )
        mode = tour_mode(body)
        if tour:
            require(
                movie and type(args[0]) is int and args[:2] == (0, "interior") and not assembly,
                "Tur için zemin kat iç mekân klibini seçin.",
            )
            tour_options(
                plan,
                args[2],
                presentation=mode in PRESENTATION_TOURS,
                walk=mode == "walk",
                edit=mode == "edit",
            )
        else:
            render_options(plan, *args, movie=movie)
        with self.lock:
            self._check_revision(expected, plan)
            self.require_download_idle()
            require(self.blender(), "Blender bulunamadı. PLANFILM_BLENDER ayarını kontrol edin.")
            self.save(plan)
            self.approval = None
            # JSON round trips in a browser can turn 1.0 into 1. Render the saved
            # representation so the artifact always carries the workspace digest.
            plan = self.data["plan"]
            self.busy = True
            self.stage = "render"
            threading.Thread(
                target=self._work,
                args=(copy.deepcopy(plan), args, movie, assembly, mode),
                daemon=True,
            ).start()
            return self.state()

    def _work(self, plan, args, movie, assembly, mode=None):
        def onstage(stage, log=None, frames=None, offset=0):
            with self.lock:
                self.frame_log = (log, frames, offset) if log else None
                self.stage = stage

        try:
            if mode:
                options = {mode: True} if mode in TOUR_VARIANTS else {}
                result = render_tour(
                    plan, self.root, args[2], blender=self.exe, onstage=onstage, **options
                )
                # The local work folder of an edited film stays out of the session record.
                result.pop("work", None)
                # The tour CLI returns a filename. Session records use extensionless stems.
                meta = dict(
                    result,
                    file=result["file"].removesuffix(".mp4"),
                    floor=0,
                    view="interior",
                    movie=True,
                    tour=True,
                    **options,
                )
            else:
                meta = render(
                    plan,
                    self.root,
                    *args,
                    blender=self.exe,
                    movie=movie,
                    assembly=assembly,
                    onstage=onstage,
                )
            with self.lock:
                old = self.data["outputs"]

                def same(r):
                    return (
                        r["floor"] == args[0]
                        and r["view"] == args[1]
                        and bool(r.get("movie")) == movie
                        and bool(r.get("assembly")) == assembly
                        and tour_mode(r) == mode
                    )

                if not movie and args[1] == "interior":
                    previous = next((r for r in old if same(r)), None)
                    if (
                        previous
                        and previous.get("revision")
                        and previous["revision"] == meta["revision"]
                    ):
                        original = self.files().get("/files/" + previous["file"] + ".png")
                        if original and original.is_file():
                            before = self.root / (meta["file"] + "-before.png")
                            preserve_comparison(original, before)
                data = dict(self.data, outputs=[meta] + [r for r in old if not same(r)])
                write(self.state_file, data)
                self.data = data
        except Exception as exc:
            self.error = str(exc)[:400] or "Üretim tamamlanamadı."
        finally:
            with self.lock:
                self.stage = "idle"
                self.frame_log = None
                self.busy = False

    def connection(self):
        with self.lock:
            return dict(
                enabled=self.connected,
                approved=bool(self.approval),
                pending=bool(self.pending),
                busy=self.busy,
            )

    def control(self, action, expected):
        with self.lock:
            require(expected, "Plan sürümü gerekli.")
            self._check_revision(expected)
            if action == "disable":
                self.connected = False
                self.pending = self.approval = None
                self.connection_id += 1
            elif action == "enable":
                self.connected = True
            elif action == "approve":
                require(
                    self.connected and not self.busy and not self.pending,
                    "Önce bağlantıyı açın ve bekleyen öneriyi inceleyin.",
                )
                require(self.blender(), "Blender kurulumunu kontrol edin.")
                self.approval = expected
            elif action == "revoke":
                self.approval = None
            elif action == "reject":
                self.pending = None
            elif action == "review":
                require(self.pending, "Bekleyen rota yok.")
                return self.pending
            else:
                require(action == "setup", "Bilinmeyen bağlantı işlemi.")
            return self.connection()

    def _agent_guard(self):
        if not self.connected:
            raise AgentDisabled("Studio’da Ajan bağla bölümünden erişimi açın.")

    def agent_state(self):
        with self.lock:
            self._agent_guard()
            state = self.state()
            result = {
                k: state[k]
                for k in (
                    "plan",
                    "revision",
                    "busy",
                    "error",
                    "outputs",
                    "blender",
                    "review",
                    "routeIssue",
                )
            }
            return dict(result, pending=bool(self.pending), approved=bool(self.approval))

    def agent_route(self, body, expected):
        with self.lock:
            self._agent_guard()
            session = self.connection_id
        args = {k: body.get(k) for k in ("entry", "points", "doors")}
        preview = self.route_preview(args, expected=expected)
        with self.lock:
            self._agent_guard()
            self._check_revision(expected)
            require(
                session == self.connection_id and not self.busy, "Oturum değişti, tekrar deneyin."
            )
            require(not self.pending, "Önce bekleyen rotayı Studio’da inceleyin.")
            self.approval = None
            self.pending = dict(args=args, **preview)
            return {k: preview[k] for k in ("frames", "events", "parent")}

    def agent_render(self, body, expected):
        with self.lock:
            self._agent_guard()
            self._check_revision(expected)
            if not expected or self.approval != expected:
                raise AgentDisabled("Studio’da bu plan sürümü için bir rendera izin verin.")
            kind = body.get("kind")
            require(
                kind in ("still", "clip", "assembly", "tour", *TOUR_VARIANTS),
                "Çıktı türü geçersiz.",
            )
            require(
                set(body) <= {"kind", "floor", "view", "quality"},
                "Yalnız kayıtlı plan kullanılabilir.",
            )
            job = dict(
                plan=self.data["plan"],
                floor=body.get("floor", 0),
                view=body.get("view", "iso" if kind == "assembly" else "interior"),
                quality=body.get("quality", "draft"),
                assembly=kind == "assembly",
                tour=kind in ("tour", *TOUR_VARIANTS),
            )
            if kind in TOUR_VARIANTS:
                job[kind] = True
            state = self.submit(job, kind != "still", expected=expected)
            return {k: state[k] for k in ("revision", "busy", "outputs")}

    def room_preview(self, body, expected):
        from planfilm.agents.rooms import furnish_room

        with self.lock:
            require(expected and not self.busy, "Planı açın ve işlemin bitmesini bekleyin.")
            self._check_revision(expected)
            current = self.data["plan"]
        candidate = furnish_room(current, body.get("floor"), body.get("room"), body.get("group"))
        return dict(parent=expected, proposal=candidate)

    def route_preview(self, body, *, expected=None):
        """Prepare a walk for review without changing the workspace or its outputs."""
        from planfilm.agents.route import build_route
        from planfilm.camera.walk import events

        with self.lock:
            require(expected is not None, "Önce güncel planı açın.")
            self._check_revision(expected)
            require(not self.busy, "İşlem tamamlanana kadar bekleyin.")
            current = self.data["plan"]
        proposal = build_route(current, body.get("entry"), body.get("points"), body.get("doors"))
        timeline = events(proposal)
        with self.lock:
            self._check_revision(expected)
        return dict(parent=expected, proposal=proposal, frames=timeline[-1]["end"], events=timeline)

    def advise(self, body, *, expected=None):
        from planfilm.agents.adviser import propose

        plan = body.get("plan")
        model = body.get("model")
        validate(plan)
        with self.lock:
            self._check_revision(expected, plan)
            require(model in self.models, "Yüklü bir yerel model seçin.")
            require(not self.busy, "Şu an başka bir işlem sürüyor.")
            if expected is not None:
                plan = self.data["plan"]
            self.busy = True
            self.stage = "advise"
            source = self.data["source"] if plan == self.data["plan"] else None
        try:
            revised = propose(plan, self.root / source if source else None, model=model)
            validate(revised)
            return {"proposal": revised, "parent": digest(plan)}
        finally:
            with self.lock:
                self.busy = False
                self.stage = "idle"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data=None, path=None):
        mimetype = "application/json; charset=utf-8"
        if path:
            if not path.is_file():
                return self.reply(404, {"error": "Dosya bulunamadı."})
            # A fixed table only: on Windows mimetypes reads the registry, which may lack
            # .webp, map .js to text/plain (nosniff then makes the browser refuse it) or
            # name any suffix text/html. Whatever is not listed downloads as bytes.
            mimetype = MIME_TYPES.get(path.suffix.lower(), "application/octet-stream")
            length = path.stat().st_size
        else:
            requested = self.headers.get_all(lang.HEADER, [])
            language = requested[0] if len(requested) == 1 else None
            data = lang.response(data, language, urlsplit(self.path).path)
            payload = json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
            length = len(payload)
        start = 0
        size = length
        video = path and path.suffix == ".mp4"
        if video:
            mimetype = "video/mp4"
            request = self.headers.get("Range")
            if request:
                match = re.fullmatch(r"bytes=([0-9]{0,18})-([0-9]{0,18})", request.strip())
                if match and any(match.groups()):
                    lo, hi = match.groups()
                    start = int(lo) if lo else max(0, size - int(hi))
                    end = min(size - 1, int(hi)) if hi and lo else size - 1
                else:
                    end = -1
                if start > end:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                length = end - start + 1
                code = 206
        self.send_response(code)
        if video:
            self.send_header("Accept-Ranges", "bytes")
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{start + length - 1}/{size}")
        self.send_header("Content-Type", mimetype)
        self.send_header("Content-Length", str(length))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data: blob:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )
        self.end_headers()
        if path:
            with path.open("rb") as f:
                if code == 206:
                    f.seek(start)
                    while length:
                        block = f.read(min(length, 65536))
                        if not block:
                            break
                        self.wfile.write(block)
                        length -= len(block)
                else:
                    shutil.copyfileobj(f, self.wfile)
        else:
            self.wfile.write(payload)

    def handle_request(self, post):
        hosts = {f"{h}:{self.server.server_port}" for h in ("localhost", "127.0.0.1")}
        host = self.headers.get("Host")
        if (
            host not in hosts
            or self.headers.get("Origin", "http://" + host) != "http://" + host
            or self.headers.get("Sec-Fetch-Site") == "cross-site"
        ):
            return self.reply(403, {"error": "Yalnızca yerel istekler kabul edilir."})
        ws = self.server.workspace
        request = urlsplit(self.path)
        q = parse_qs(request.query, keep_blank_values=True)
        p = request.path
        if not post:
            if p == "/api/catalog":
                from planfilm.agents.rooms import ROOM_GROUPS

                return self.reply(
                    200,
                    dict(
                        environment=ENVIRONMENTS,
                        furnishing=FURNISHINGS,
                        groups=ROOM_GROUPS,
                        look=looks.catalog(),
                        lookSwatches=look_swatches(),
                        opening=brief.opening_catalog(),
                        pack=brief.pack_catalog(),
                        film=brief.film_catalog(),
                        garden=brief.garden_catalog(),
                        previews=wizard_previews(),
                    ),
                )
            if p.startswith("/catalog/"):
                name = p.removeprefix("/catalog/")
                if any(
                    name == f"{prefix}-{key}.webp"
                    for prefix, catalog in (
                        ("environment", ENVIRONMENTS),
                        ("furnishing", FURNISHINGS),
                        ("model", FURNISHINGS),
                        ("detail", FURNISHINGS),
                        ("light-day", FURNISHINGS),
                        ("light-cinema", FURNISHINGS),
                    )
                    for key in catalog
                ):
                    return self.reply(200, path=ROOT / "web" / "catalog" / name)
                if name.startswith("preview/") and name.endswith(".webp"):
                    if name[len("preview/") : -len(".webp")] in wizard_previews():
                        return self.reply(200, path=ROOT / "web" / "catalog" / name)
            if p == "/api/agent":
                return self.reply(200, ws.agent_state())
            if p == "/api/connection":
                return self.reply(200, ws.connection())
            if p == "/api/ai/status":
                return self.reply(200, ws.ai.status())
            if p == "/api/state":
                # app and instance let install.py prove which Studio owns the port.
                return self.reply(
                    200,
                    dict(
                        ws.state(),
                        app="planfilm",
                        instance=os.environ.get("PLANFILM_INSTANCE", ""),
                    ),
                )
            if p == "/api/film-pack":
                return self.reply(200, ws.film_pack())
            if p == "/api/setup":
                return self.reply(200, ws.setup())
            if p == "/api/example":
                return self.reply(200, read_plan(EXAMPLE))
            if p in ("/example-interior.png", "/example-iso.png"):
                return self.reply(200, path=ROOT / "docs" / p[1:])
            if p in STATIC:
                return self.reply(200, path=ROOT / "web" / STATIC[p])
            with ws.lock:
                media = ws.files().get(p)
            if media:
                return self.reply(200, path=media)
        else:
            size = int(self.headers.get("Content-Length", 0))
            require(
                (0 <= size if p in EMPTY_BODY_ROUTES else 0 < size)
                and size <= (reuse.IMAGE_LIMIT if p in RAW_UPLOAD_ROUTES else 3_000_000),
                "Dosya boyutunu kontrol edin.",
            )
            self.body_read = True
            raw = self.rfile.read(size)
            require(len(raw) == size, "Dosya tamamlanamadı. Yeniden yükleyin.")
            expected = self.headers.get("If-Match")
            if expected is not None:
                match = re.fullmatch(r'"([0-9a-f]{64})"', expected.strip())
                if not match or len(self.headers.get_all("If-Match")) != 1:
                    raise RevisionConflict("Plan sürümü geçersiz. Sayfayı yenileyin.")
                expected = match[1]
            studio_page = self.headers.get("Origin") == "http://" + host
            if p == "/api/ai/start":
                # Sending a drawing to a provider needs the Studio page, never a script.
                if not studio_page:
                    raise AgentDisabled("Görsel ajanları yalnız Studio’dan başlatılır.")
                provider = q.get("provider", [])
                require(len(provider) == 1, "Bir ajan sağlayıcısı seçin.")
                consent = q.get("consent") == ["1"]
                return self.reply(200, ws.ai.start(provider[0], consent, raw, expected))
            if p == "/api/ai/house":
                # So does the photo of a house; it is not kept and changes no plan.
                if not studio_page:
                    raise AgentDisabled("Fotoğraf yalnız Studio’dan gönderilir.")
                provider = q.get("provider", [])
                require(len(provider) == 1, "Bir ajan sağlayıcısı seçin.")
                return self.reply(202, ws.house.start(
                    provider[0], q.get("consent") == ["1"], raw, lang.language(self.headers.get(lang.HEADER)),
                    whole=q.get("plan") == ["1"]))
            if p == "/api/ai/direct":
                # Sending the plan and the brief to a provider needs the Studio page.
                if not studio_page:
                    raise AgentDisabled("Yönetmen yalnız Studio’dan başlatılır.")
                provider = q.get("provider", [])
                require(len(provider) == 1, "Bir ajan sağlayıcısı seçin.")
                ticket = q.get("ticket", [])
                require(len(ticket) == 1, "Önizleme geçersiz.")
                consent = q.get("consent") == ["1"]
                return self.reply(
                    202, ws.ai.direct(provider[0], consent, ticket[0], raw, expected)
                )
            if p == "/api/flow/finish":
                edit = q.get("edit", ["0"])
                require(edit in (["0"], ["1"]), "İşlem seçimini kontrol et.")
                return self.reply(
                    200 if edit == ["1"] else 202,
                    ws.flow.finish(q.get("ticket", [""])[0], raw, expected, edit=edit == ["1"]),
                )
            if p == "/api/match":
                width = float(q["width"][0]) if "width" in q else None
                return self.reply(200, ws.match_upload(raw, width))
            if p == "/api/osm":
                from planfilm.landscape import osm_file

                return self.reply(200, osm_file.read(raw))
            if p == "/api/plot":
                from planfilm.landscape import plot_file

                require(size <= PLOT_LIMIT, "Arsa dosyası en çok 10 MB olabilir.")
                unit = q.get("unit", [None])[0]
                require(unit is None or unit in plot_file.UNITS, "Çizimin ölçü birimini seç.")
                return self.reply(200, plot_file.read(raw, unit))
            if p == "/api/straight":
                return self.reply(200, ws.straighten(raw))
            if p == "/api/preview":
                width = float(q.get("width", ["12"])[0])
                find_approved = q.get("reuse", ["1"])
                require(find_approved in (["0"], ["1"]), "Planı yeniden kullanma seçimi geçersiz.")
                token, answers = q.get("token", [""])[0], None
                if token:
                    answers = json.loads(q.get("answers", ["null"])[0])
                return self.reply(
                    200,
                    ws.preview_upload(
                        raw,
                        width,
                        try_reuse=find_approved == ["1"] and not token,
                        expected=expected,
                        token=token,
                        answers=answers,
                    ),
                )
            if p == "/api/analyze":
                width = float(q.get("width", ["12"])[0])
                if "token" in q:
                    token = q["token"]
                    bare = q.get("bare", ["0"])
                    windows = q.get("windows", ["0"])
                    passages = q.get("access", ["0"])
                    require(passages in (["0"], ["1"]), "Geçiş seçimi geçersiz.")
                    require(windows in (["0"], ["1"]), "Pencere seçimi geçersiz.")
                    require(
                        len(token) == 1 and re.fullmatch(r"[0-9a-f]{48}", token[0]),
                        "Önizleme geçersiz.",
                    )
                    require(bare in (["0"], ["1"]), "Yerleşim seçimi geçersiz.")
                    return self.reply(
                        200,
                        ws.apply_upload(
                            raw,
                            width,
                            token[0],
                            bare=bare == ["1"],
                            windows=windows == ["1"],
                            passages=passages == ["1"],
                            expected=expected,
                        ),
                    )
                return self.reply(200, ws.upload(raw, width, expected=expected))
            body = json.loads(raw)
            require(isinstance(body, dict), "Bir proje nesnesi bekleniyor.")
            if p == "/api/osm/place":
                from planfilm.landscape import osm_place

                return self.reply(200, osm_place.place(body.get("map"), body.get("plot"),
                                                      body.get("at", [0, 0]), body.get("turn", 0)))
            if p == "/api/ai/login":
                if not studio_page:
                    raise AgentDisabled("Ajan girişini Studio’dan başlatın.")
                return self.reply(200, ws.ai.login(body.get("provider"), expected))
            if p == "/api/ai/bind":
                return self.reply(200, ws.ai.bind(body.get("job"), body.get("token"), expected))
            if p == "/api/ai/poll":
                return self.reply(200, ws.ai.poll(body.get("job"), expected))
            if p == "/api/ai/cancel":
                return self.reply(200, ws.ai.cancel(body.get("job"), expected))
            if p == "/api/ai/house/poll":
                return self.reply(200, ws.house.poll(body.get("job")))
            if p == "/api/ai/house/cancel":
                return self.reply(200, ws.house.cancel(body.get("job")))
            if p == "/api/ai/direct/poll":
                return self.reply(
                    200, ws.ai.direct_poll(body.get("job"), body.get("have", 0), expected)
                )
            if p == "/api/ai/direct/cancel":
                return self.reply(200, ws.ai.direct_cancel(body.get("job"), expected))
            if p == "/api/flow/film":
                require(isinstance(body.get("plan"), dict), "Plan gerekli.")
                return self.reply(200, brief.film_offer(body["plan"], body.get("photo")))
            if p == "/api/film-pack":
                # A download starts only from the Studio page, on the user's click.
                if not studio_page:
                    raise AgentDisabled("Film paketi yalnız Studio’dan indirilir.")
                return self.reply(202, ws.fetch_film_pack())
            if p == "/api/setup":
                if not studio_page or body.get("token") != ws.setup_token:
                    raise AgentDisabled("Kurulumu başlatmak için Studio sayfasını yenile.")
                require(set(body) == {"token", "package"} and not q, "Kurulum isteği geçersiz.")
                name = body["package"]
                require(name in ("blender", "materials"), "Kurulum seçimi geçersiz.")
                return self.reply(202, ws.fetch_setup(name))
            if p == "/api/flow/suggest":
                return self.reply(200, brief.suggest(body))
            if p == "/api/flow/preview":
                return self.reply(200, ws.flow.preview(body, expected))
            if p == "/api/flow/frames":
                return self.reply(200, ws.flow.frames(body.get("ticket"), expected))
            if p == "/api/remember":
                require(not body, "Yalnızca Studio'da kayıtlı çizim ve plan saklanabilir.")
                return self.reply(200, ws.remember(expected))
            if p == "/api/connection":
                if self.headers.get("Origin") != "http://" + host:
                    raise AgentDisabled("Ajan izinlerini Studio’dan yönetin.")
                action = body.get("action")
                result = ws.control(action, expected)
                if action == "setup":
                    from importlib.util import find_spec

                    result.update(
                        ready=find_spec("mcp") is not None,
                        config=dict(
                            command=sys.executable,
                            args=[str(ROOT / "run_mcp.py"), "--port", str(self.server.server_port)],
                        ),
                    )
                return self.reply(200, result)
            if p == "/api/agent/route":
                return self.reply(200, ws.agent_route(body, expected))
            if p == "/api/agent/render":
                return self.reply(202, ws.agent_render(body, expected))
            if p == "/api/plan":
                source = None if q.get("reset") == ["1"] else False
                return self.reply(200, ws.save(body, source, expected=expected))
            if p in ("/api/render", "/api/motion"):
                return self.reply(202, ws.submit(body, p == "/api/motion", expected=expected))
            if p == "/api/room":
                return self.reply(200, ws.room_preview(body, expected))
            if p == "/api/route":
                return self.reply(200, ws.route_preview(body, expected=expected))
            if p == "/api/advise":
                return self.reply(200, ws.advise(body, expected=expected))
        self.reply(404, {"error": "Bulunamadı."})

    def route(self, post):
        try:
            self.handle_request(post)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except RevisionConflict as error:
            self.reply(412, {"error": str(error)})
        except AgentDisabled as error:
            self.reply(403, {"error": str(error)})
        except DownloadConflict as error:
            self.reply(409, {"error": str(error)})
        except (
            ValueError,
            TypeError,
            KeyError,
            OverflowError,
            RecursionError,
            RuntimeError,
            OSError,
        ) as e:
            self.reply(400, {"error": str(e)[:380] or "İstek okunamadı."})
        except Exception:
            import traceback

            traceback.print_exc()
            self.reply(500, {"error": "İşlem tamamlanamadı. Yerel günlüğü kontrol edin."})

    def do_GET(self):
        self.route(False)

    def do_POST(self):
        self.body_read = False
        self.route(True)
        if not self.body_read:
            self.discard_body()

    def discard_body(self, seconds=5.0, limit=128_000_000):
        """Take in the body of a refused request, within bounds.

        Closing a connection with unread data resets it: the browser then reports a broken
        connection and the reason for the refusal never reaches the user."""
        try:
            left = min(int(self.headers.get("Content-Length", 0)), limit)
            end = time.monotonic() + seconds
            while left > 0 and (rest := end - time.monotonic()) > 0:
                self.connection.settimeout(rest)
                block = self.rfile.read1(min(left, 65536))
                if not block:
                    break
                left -= len(block)
        except (OSError, ValueError):
            pass  # the sender went away or sent a length that is no number


class StudioServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR can silently share a port with another service.
    # The browser must always reach this workspace, including after a restart.
    allow_reuse_address = os.name != "nt"
    allow_reuse_port = False

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(folder, port):
    server = StudioServer(("127.0.0.1", port), Handler)
    server.workspace = Workspace(folder)
    return server
