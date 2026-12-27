"""Revision-bound Studio previews. Never accept a replacement plan at approval."""

import copy
import secrets
import time
from dataclasses import dataclass, field

from . import access, daylight, reuse
from planfilm.agents import art_direction, brief, drafts
from planfilm.agents.contract import ROOT, digest, read_plan, require


@dataclass
class Preview:
    revision: str
    source: str | None
    origin: str
    upload: object
    result: dict
    expires: float
    request: dict = field(default_factory=dict)
    # Second candidate for one bounded frame retry: {"plan", "variant"} or None.
    alternative: dict | None = None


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

    @staticmethod
    def _upload_plans(upload, body):
        """Return (plan, variant, alternative). Proposals apply only when explicitly chosen.

        ``body["variant"]`` names a safe, scored variant kept server-side (or ``"bare"``);
        anything else is refused. Plans never come from the request body. The legacy
        ``"direction": true`` picks the recommendation and ``"bare": true`` the bare trace.
        """
        BASELINE = art_direction.BASELINE

        def extras(plan):
            if body.get("passages") is True and any(upload.passages):
                plan = access.with_access(plan, upload.passages)
            if body.get("windows") is True and any(upload.windows):
                plan = daylight.with_windows(plan, upload.windows)
            return plan

        choice = body.get("variant")
        if body.get("bare") is True or choice == art_direction.BARE:
            return extras(upload.bare), art_direction.BARE, None
        direction = getattr(upload, "direction", None) or {}
        plans = direction.get("plans") or {}
        report = direction.get("report") or {}
        allowed = [k for k in report.get("order", []) if k in plans and k != BASELINE]
        if choice in (None, ""):
            selected = report.get("selected", BASELINE)
            use = body.get("direction") is True and selected in allowed
            choice = selected if use else BASELINE
        require(
            isinstance(choice, str) and (choice == BASELINE or choice in allowed),
            "Bu yerleşim seçilemez. Planı yeniden yükle veya önerilen yerleşimi seç.",
        )

        def pick(key):
            return upload.plan if key == BASELINE else plans[key]

        plan = extras(pick(choice))
        # One bounded retry: the next safe variant in the director's order, the
        # baseline included whenever another variant was chosen.
        ranked = [k for k in report.get("order", []) if k == BASELINE or k in allowed]
        pool = [k for k in ranked if k != choice]
        if choice != BASELINE and BASELINE not in pool:
            pool.append(BASELINE)
        alternative = None
        for other in pool:
            try:
                second = extras(pick(other))
            except ValueError:
                continue
            if second != plan:
                alternative = dict(plan=second, variant=other)
                break
        return plan, choice, alternative

    def _finalize(self, result, origin, upload, variant=None):
        """Shared preview annotations. Call with ws.lock held."""
        ws = self.ws
        if origin == "upload":
            result["warnings"].append(
                "Çizimden okunan ölçüleri, açıklıkları ve oda adlarını kontrol et."
            )
            report = (getattr(upload, "direction", None) or {}).get("report")
            if report is not None:
                result["direction"] = art_direction.for_variant(report, variant)
        changed_source = (
            origin != "current"
            and (ws.data["source"] is not None or upload is not None)
            and not self._same_source(upload)
        )
        result["replaces"] = bool(ws.state_file.exists() or ws.data["outputs"]) and (
            result["plan"] != ws.data["plan"] or changed_source
        )
        return result

    def _register(self, revision, origin, upload, result, request, alternative=None):
        ticket = secrets.token_hex(24)
        now = time.monotonic()
        self.previews = {key: v for key, v in self.previews.items() if v.expires > now}
        if len(self.previews) >= 6:
            del self.previews[next(iter(self.previews))]
        self.previews[ticket] = Preview(
            revision,
            self.ws.data["source"],
            origin,
            upload,
            result,
            now + 900,
            request,
            alternative,
        )
        return ticket

    def preview(self, body, expected):
        ws = self.ws
        with ws.lock:
            self._guard(expected)
            origin = body.get("source")
            upload = None
            variant = alternative = None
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
                plan, variant, alternative = self._upload_plans(upload, body)
            else:
                raise ValueError("Önce bir plan seç.")
            request = dict(prompt=body.get("prompt"), options=body.get("options", {}))
            result = brief.prepare(plan, request["prompt"], request["options"])
            self._finalize(result, origin, upload, variant)
            ticket = self._register(expected, origin, upload, result, request, alternative)
            return dict(copy.deepcopy(result), ticket=ticket)

    def frames(self, ticket, expected):
        ws = self.ws
        with ws.lock:
            entry = self._get(ticket, expected)
            ws.require_download_idle()
            require(not entry.result["issue"], entry.result["issue"])
            require(ws.blender(), "Blender bulunamadı.")
            ws.busy = True
            ws.stage = "preview"
        retry = None
        try:
            result = drafts.render(ws.exe, ws.root, entry.result)
            critique = art_direction.review_draft(result["images"], entry.result["plan"])
            if critique["status"] == "review" and entry.alternative and art_direction.FRAME_RETRIES:
                retry = self._retry(entry, critique)
        finally:
            with ws.lock:
                ws.busy = False
                ws.stage = "idle"
        alternative = self._offer(entry, retry) if retry and retry.get("result") else None
        public = None
        if retry:
            public = {k: v for k, v in retry.items() if k not in ("result", "images")}
        return dict(result, critique=critique, retry=public, alternative=alternative)

    def _retry(self, entry, critique):
        """One second-candidate draft. Returns evidence; never changes the reviewed ticket."""
        ws, second = self.ws, entry.alternative
        base = dict(variant=second["variant"], attempts=1)
        try:
            result = brief.prepare(
                second["plan"], entry.request.get("prompt"), entry.request.get("options", {})
            )
        except ValueError as exc:
            return dict(base, status="skipped", detail="İkinci aday hazırlanamadı: " + str(exc))
        if result["issue"]:
            detail = "İkinci aday bu çekime uygun değil: " + result["issue"]
            return dict(base, status="skipped", detail=detail)
        try:
            draft = drafts.render(ws.exe, ws.root, result)
        except (RuntimeError, ValueError, OSError) as exc:
            return dict(base, status="error", detail="İkinci aday işlenemedi: " + str(exc)[:200])
        review = art_direction.review_draft(draft["images"], result["plan"])
        if not art_direction.better(critique, review):
            score = review["score"] if review["score"] is not None else "—"
            return dict(
                base,
                status="kept",
                critique=review,
                detail=f"İkinci aday daha iyi değil ({score}/100). Mevcut sahne korunuyor.",
            )
        return dict(
            base,
            status="better",
            critique=review,
            detail=(
                f"İkinci aday daha iyi puan aldı: {critique['score']} → {review['score']}. "
                "Kullanmak için incele ve onayla."
            ),
            result=result,
            images=draft["images"],
        )

    def _offer(self, entry, retry):
        """Register the better candidate under its own ticket only if nothing changed."""
        ws = self.ws
        with ws.lock:
            try:
                ws._check_revision(entry.revision)
                require(ws.data["source"] == entry.source, "Kaynak değişti.")
            except ValueError:
                retry.update(status="stale", detail="Plan değişti. İkinci aday kaydedilmedi.")
                return None
            result = self._finalize(retry["result"], entry.origin, entry.upload, retry["variant"])
            result["candidate"] = True
            ticket = self._register(
                entry.revision, entry.origin, entry.upload, result, entry.request
            )
            return dict(
                copy.deepcopy(result),
                ticket=ticket,
                images=retry["images"],
                critique=retry["critique"],
            )

    def finish(self, ticket, raw, expected, *, edit=False):
        ws = self.ws
        with ws.lock:
            entry = self._get(ticket, expected)
            if not edit:
                ws.require_download_idle()
                require(not entry.result["issue"], entry.result["issue"])
                require(ws.blender(), "Blender bulunamadı.")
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
