"""Revision-bound Studio previews. Never accept a replacement plan at approval."""

import copy
import secrets
import time
from dataclasses import dataclass

from . import access, brief, daylight, drafts, reuse
from .agents import ROOT, digest, read_plan, require


@dataclass
class Preview:
    revision: str
    source: str | None
    origin: str
    upload: object
    result: dict
    expires: float


class Flow:
    def __init__(self, workspace):
        self.ws = workspace
        self.previews = {}

    def _guard(self, expected):
        require(expected, "Önizleme için sayfayı yenile.")
        self.ws._check_revision(expected)
        require(not self.ws.busy, "Yerel işlem sürüyor. Tamamlanınca yeniden dene.")

    def _same_source(self, upload):
        if not upload:
            return False
        path = self.ws._source_path()
        if not path or self.ws.data.get("sourceWidth") != upload.source_width:
            return False
        with path.open("rb") as stream:
            raw = stream.read(reuse.IMAGE_LIMIT + 1)
        return bool(
            raw and len(raw) <= reuse.IMAGE_LIMIT and reuse.source_key(raw) == upload.sha256
        )

    def _get(self, ticket, expected):
        self._guard(expected)
        entry = self.previews.get(ticket)
        require(
            entry and entry.expires > time.monotonic(),
            "Önizleme süresi doldu. İsteği yeniden hazırla.",
        )
        self.ws._check_revision(entry.revision)
        require(self.ws.data["source"] == entry.source, "Kaynak değişti. Önizlemeyi yenile.")
        return entry

    def preview(self, body, expected):
        ws = self.ws
        with ws.lock:
            self._guard(expected)
            origin = body.get("source")
            upload = None
            if origin == "example":
                plan = read_plan(ROOT / "examples" / "avlu.json")
            elif origin == "current":
                plan = ws.data["plan"]
            elif origin == "json":
                plan = body.get("plan")
                require(isinstance(plan, dict), "PlanFilm proje dosyasını kontrol et.")
            elif origin == "upload":
                upload = ws.upload_previews.get(body.get("token"))
                require(
                    upload and upload.expires > time.monotonic(),
                    "Çizimin süresi doldu. Planı tekrar yükle.",
                )
                ws._check_revision(upload.revision)
                require(upload.source == ws.data["source"], "Kaynak değişti. Çizimi yeniden yükle.")
                plan = upload.bare if body.get("bare") is True else upload.plan
                if body.get("passages") is True and any(upload.passages):
                    plan = access.with_access(plan, upload.passages)
                if body.get("windows") is True and any(upload.windows):
                    plan = daylight.with_windows(plan, upload.windows)
            else:
                raise ValueError("Önce bir plan seç.")
            result = brief.prepare(plan, body.get("prompt"), body.get("options", {}))
            if origin == "upload":
                result["warnings"].append(
                    "Çizimden okunan ölçüleri, açıklıkları ve oda adlarını kontrol et."
                )
            changed_source = (
                origin != "current"
                and (ws.data["source"] is not None or upload is not None)
                and not self._same_source(upload)
            )
            result["replaces"] = bool(ws.state_file.exists() or ws.data["outputs"]) and (
                result["plan"] != ws.data["plan"] or changed_source
            )
            ticket = secrets.token_hex(24)
            now = time.monotonic()
            self.previews = {key: v for key, v in self.previews.items() if v.expires > now}
            if len(self.previews) >= 6:
                del self.previews[next(iter(self.previews))]
            self.previews[ticket] = Preview(
                expected, ws.data["source"], origin, upload, result, now + 900
            )
            return dict(copy.deepcopy(result), ticket=ticket)

    def frames(self, ticket, expected):
        ws = self.ws
        with ws.lock:
            entry = self._get(ticket, expected)
            require(not entry.result["issue"], entry.result["issue"])
            require(ws.exe, "Blender bulunamadı.")
            ws.busy = True
            ws.stage = "preview"
        try:
            return drafts.render(ws.exe, ws.root, entry.result)
        finally:
            with ws.lock:
                ws.busy = False
                ws.stage = "idle"

    def finish(self, ticket, raw, expected, *, edit=False):
        ws = self.ws
        with ws.lock:
            entry = self._get(ticket, expected)
            if not edit:
                require(not entry.result["issue"], entry.result["issue"])
                require(ws.exe, "Blender bulunamadı.")
            plan = entry.result["plan"]
            if upload := entry.upload:
                require(upload.sha256 == reuse.source_key(raw), "Önizlemedeki çizimi seç.")
                if self._same_source(upload):
                    ws.save(plan, expected=expected)
                else:
                    ws._install_upload(
                        raw, plan, upload.source_width, upload.suffix, expected=expected
                    )
            else:
                keep = entry.origin == "current" or ws.data["source"] is None
                ws.save(plan, source=False if keep else None, expected=expected)
            del self.previews[ticket]
            if edit:
                return ws.state()
            body, movie = brief.request(entry.result)
            return ws.submit(body, movie, expected=digest(ws.data["plan"]))
