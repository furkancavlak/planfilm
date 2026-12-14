"""A loopback-only, single-editor workspace. No uploads to public servers."""

import copy
import json
import mimetypes
import os
import re
import shutil
import socket
import tempfile
import threading
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .agents import ROOT, inspect, read_plan, require, trace, validate
from .engine import find_blender, render, render_options, render_tour, tour_options, write

EXAMPLE = ROOT / "examples/avlu.json"
COMPANIONS = ("photo", "before", "detail")
STATIC = {
    "/": "index.html",
    "/index.html": "index.html",
    "/app.js": "app.js",
    "/plan.js": "plan.js",
    "/studio.css": "studio.css",
}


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
        self.error = None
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

    def state(self):
        with self.lock:
            report = inspect(self.data["plan"])
            floors = report["floors"]
            joined = {}
            for rec in self.data["outputs"]:
                prefix = "/files/" + rec["file"]
                o = joined.setdefault(
                    (rec["floor"], rec["view"]),
                    dict(floor=rec["floor"], view=rec["view"], quality=rec["quality"]),
                )
                if rec.get("tour"):
                    kind = "exterior" if rec.get("exterior") else "tour"
                    o[kind + "Quality"] = rec["quality"]
                    o[kind] = prefix + ".mp4"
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
            done = "done" if outputs else "waiting"
            running = self.stage in ("render", "qa")
            agents = [
                dict(name="Plan okuyucu", status="done", detail=f"{len(floors)} kat · {n} duvar"),
                dict(
                    name="Geometri denetimi",
                    status="waiting" if missing else "done",
                    detail=missing[0] if missing else "Ölçü ve açıklık denetimi geçti",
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
                source=("/files/" + self.data["source"] if self.data["source"] else None),
                textures=dict(
                    active=active,
                    complete=complete,
                    custom=bool(custom),
                    woodland=(textures / "daylight" / "autumn_forest_04.hdr").is_file(),
                ),
                blender=bool(self.exe),
                models=self.models,
                outputs=outputs,
                agents=agents,
                busy=self.busy,
                error=self.error,
                review=missing,
                revision=report["revision"],
            )

    def save(self, plan, source=False):
        with self.lock:
            require(not self.busy, "İşlem tamamlanana kadar bekleyin.")
            validate(plan)
            fresh = plan != self.data["plan"] or source is not False
            if fresh:
                data = dict(
                    plan=plan, outputs=[], source=self.data["source"] if source is False else source
                )
                write(self.state_file, data)
                self.data = data
            self.error = None
            return self.state()

    def upload(self, raw, width):
        from PIL import Image

        path = self.root / ("plan-" + os.urandom(8).hex())
        path.write_bytes(raw)
        try:
            p = trace(path, width)
            with Image.open(path) as im:
                require(im.format in ("PNG", "JPEG"), "PNG veya JPEG seçin.")
                suffix = ".png" if im.format == "PNG" else ".jpg"
            path = path.rename(path.with_suffix(suffix))
            return self.save(p, path.name)
        except Exception:
            path.unlink(missing_ok=True)
            raise

    def submit(self, body, movie=False):
        plan = body.get("plan")
        args = (body.get("floor"), body.get("view"), body.get("quality"))
        assembly = body.get("assembly", False)
        require(
            type(assembly) is bool and (not assembly or (movie and args[1] == "iso")),
            "Kurulum animasyonu için izometrik klip seçin.",
        )
        tour = body.get("tour", False)
        require(type(tour) is bool, "Tur seçimi geçersiz.")
        exterior = body.get("exterior", False)
        require(
            type(exterior) is bool and (not exterior or tour),
            "Dış çekim için villa turunu seçin.",
        )
        if tour:
            require(
                movie and type(args[0]) is int and args[:2] == (0, "interior") and not assembly,
                "Tur için zemin kat iç mekân klibini seçin.",
            )
            tour_options(plan, args[2])
        else:
            render_options(plan, *args, movie=movie)
        with self.lock:
            require(self.exe, "Blender bulunamadı. PLANFILM_BLENDER ayarını kontrol edin.")
            self.save(plan)
            self.busy = True
            self.stage = "render"
            threading.Thread(
                target=self._work,
                args=(copy.deepcopy(plan), args, movie, assembly, tour, exterior),
                daemon=True,
            ).start()
            return self.state()

    def _work(self, plan, args, movie, assembly, tour=False, exterior=False):
        def onstage(stage):
            self.stage = stage

        try:
            if tour:
                options = {"exterior": True} if exterior else {}
                result = render_tour(
                    plan, self.root, args[2], blender=self.exe, onstage=onstage, **options
                )
                # The tour CLI returns a filename. Session records use extensionless stems.
                meta = dict(
                    result,
                    file=result["file"].removesuffix(".mp4"),
                    floor=0,
                    view="interior",
                    movie=True,
                    tour=True,
                    exterior=exterior,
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
                        and bool(r.get("tour")) == tour
                        and bool(r.get("exterior")) == exterior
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
                self.busy = False

    def advise(self, body):
        from .adviser import propose

        plan = body.get("plan")
        model = body.get("model")
        validate(plan)
        require(model in self.models, "Yüklü bir yerel model seçin.")
        with self.lock:
            require(not self.busy, "Şu an başka bir işlem sürüyor.")
            self.busy = True
            self.stage = "advise"
            source = self.data["source"] if plan == self.data["plan"] else None
        try:
            revised = propose(plan, self.root / source if source else None, model=model)
            validate(revised)
            return {"proposal": revised}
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
            mimetype = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
            if path.suffix == ".js":
                mimetype = "text/javascript; charset=utf-8"
            length = path.stat().st_size
        else:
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
        q = parse_qs(request.query)
        p = request.path
        if not post:
            if p == "/api/state":
                return self.reply(200, ws.state())
            if p == "/api/example":
                return self.reply(200, read_plan(EXAMPLE))
            if p in STATIC:
                return self.reply(200, path=ROOT / "web" / STATIC[p])
            with ws.lock:
                media = ws.files().get(p)
            if media:
                return self.reply(200, path=media)
        else:
            size = int(self.headers.get("Content-Length", 0))
            require(
                0 < size <= (24 * 1024**2 if p == "/api/analyze" else 3_000_000),
                "Dosya boyutunu kontrol edin.",
            )
            raw = self.rfile.read(size)
            if p == "/api/analyze":
                return self.reply(200, ws.upload(raw, float(q.get("width", ["12"])[0])))
            body = json.loads(raw)
            require(isinstance(body, dict), "Bir proje nesnesi bekleniyor.")
            if p == "/api/plan":
                return self.reply(200, ws.save(body, None if q.get("reset") == ["1"] else False))
            if p in ("/api/render", "/api/motion"):
                return self.reply(202, ws.submit(body, p == "/api/motion"))
            if p == "/api/advise":
                return self.reply(200, ws.advise(body))
        self.reply(404, {"error": "Bulunamadı."})

    def route(self, post):
        try:
            self.handle_request(post)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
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
        self.route(True)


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
