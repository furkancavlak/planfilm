"""Background vision-agent jobs for Studio uploads.

A job starts when the user picks a drawing and explicitly selects a provider. The
architect reads the image while the user types the width. After the local preview
exists, the job is bound to that exact upload token and the design loop runs. A
finished job only replaces the token's ``direction``; plans, previews, gates and
render approvals stay with the user. Any failure keeps the local proposal, and a
new job may then retry on the same preview token. A token that already received an
agent direction is never bound again.
A changed plan revision stops the job before its next model call.
"""

import copy
import importlib
import json
import math
import re
import secrets
import threading
import time
import traceback
from dataclasses import dataclass, field, replace

from . import reuse
from planfilm.agents.contract import digest, require, validate

PROVIDERS = ("claude", "codex", "fable")
PROGRESS = ("design", "draft", "critic", "revision")
FINAL = ("done", "error", "cancelled")
FAILED = ("error", "cancelled")  # a preview bound to these may be retried by a new job
JOB_LIMIT = 6  # retained records; at most one of them runs
JOB_SECONDS = 20 * 60  # retention of finished jobs and hard limit of active ones
WIDTH_SECONDS = 15 * 60  # how long the architect's findings wait for a local preview
TEXT_LIMIT = 600
REPORT_LIMIT = 2_000_000
PREVIEW_LIMIT = 8_000_000
PREVIEW_PREFIX = "data:image/png;base64,"
RESULT_TEXT = ("architect", "design", "critic", "revision", "variant")
ID = re.compile(r"[0-9a-f]{48}")
LOCAL = "Yerel öneri korunuyor."
MESSAGES = dict(
    architecture="Mimar ajan çizimi inceliyor.",
    width="Genişlik ve yerel önizleme bekleniyor.",
    design="Tasarım ajanı yerleşim öneriyor.",
    draft="Yerel Blender taslağı hazırlanıyor.",
    critic="Eleştirmen taslağı değerlendiriyor.",
    revision="Öneri gözden geçiriliyor.",
    done="Ajan önerisi hazır. Onayınız olmadan uygulanmaz.",
    cancelled="Ajan durduruldu. " + LOCAL,
)
STALE = "Plan sürümü değişti. Ajan durduruldu; " + LOCAL[0].lower() + LOCAL[1:]

# Director jobs (``/api/ai/direct``): the chosen model directs the scene of one flow
# ticket. Its final plan becomes a new flow ticket; the original one survives failures.
DIRECT_LOCAL = "Yerel önizleme geçerli."
DIRECT_PROGRESS = ("read", "build", "draft", "review", "fix")
DIRECT_MESSAGES = dict(
    read="Model film tarifini ve planı okuyor.",
    build="Sahne kuruluyor: modelin önerileri uygulanıyor.",
    draft="Blender kareyi çiziyor.",
    review="Model çizilen kareye bakıyor.",
    fix="Modelin düzeltmeleri uygulanıyor.",
    done="Yönetmen sahneyi hazırladı. Önizlemeyi inceleyip onaylayın.",
    film="Film kareleri çiziliyor. Model filmin karelerine bakacak.",
    film_fix="Düzeltilmiş film kareleri çiziliyor.",
    cancelled="Yönetmen durduruldu. " + DIRECT_LOCAL,
)
DIRECT_STALE = "Plan sürümü değişti. Yönetmen durduruldu. " + DIRECT_LOCAL
DIRECT_STAGE = "direct"  # workspace stage while the director holds ``ws.busy``
ROUND_STAGES = ("direct", "review", "film")
FILM_FRAMES = 6
FRAME_LABEL = 80
ROUND_LIMIT = 8
ROUND_TEXT = 600
ROUND_LINE = 300
ROUND_LINES = 24
SUMMARY_LIMIT = 1200
PNG_PREFIX = PREVIEW_PREFIX + "iVBORw0KGgo"  # base64 of the PNG signature


def _module(name):
    """Sibling modules are resolved at call time, so a missing partner fails visibly."""
    return importlib.import_module(f"planfilm.{name}")


def _local(text):
    text = " ".join(str(text).split())[:300] or "Ajan tamamlanamadı."
    return text if "yerel" in text.casefold() else f"{text} {LOCAL}"


class Cancelled(ValueError):
    def __init__(self):
        super().__init__(MESSAGES["cancelled"])


@dataclass(eq=False)
class Job:
    id: str
    provider: str
    revision: str
    source: str | None
    sha256: str
    raw: bytes | None
    previous: tuple
    created: float
    stage: str = "architecture"
    message: str = MESSAGES["architecture"]
    cancel: threading.Event = field(default_factory=threading.Event)
    bound: threading.Event = field(default_factory=threading.Event)
    token: str | None = None
    upload: object = None
    result: dict | None = None
    direction: dict | None = None
    thread: threading.Thread | None = None
    finished: float | None = None

    @property
    def active(self):
        return self.stage not in FINAL

    @property
    def deadline(self):
        """The single hard limit every wait of this job honours."""
        return self.created + JOB_SECONDS


@dataclass(eq=False)
class DirectJob:
    """One director run on one flow ticket. ``entry`` is that ticket's ``flow.Preview``."""

    id: str
    provider: str
    model: str
    revision: str
    source: str | None
    ticket: str
    entry: object
    raw: bytes | None
    previous: tuple
    created: float
    stage: str = "read"
    message: str = DIRECT_MESSAGES["read"]
    cancel: threading.Event = field(default_factory=threading.Event)
    upload: object = None
    calls: int = 0
    output: str | None = None  # the director's kind from round 1, for the film frames
    last: str | None = None  # last progress stage reported by the director
    filming: bool = False  # the current draft renders film frames
    rounds: list = field(default_factory=list)
    done: dict | None = None
    thread: threading.Thread | None = None
    finished: float | None = None

    @property
    def active(self):
        return self.stage not in FINAL

    @property
    def deadline(self):
        return self.created + JOB_SECONDS


def _clip(value, limit):
    """A single printable line, cut to ``limit`` characters; "" for non-strings."""
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit]


def _lines(values):
    if not isinstance(values, list):
        return []
    return [text for text in (_clip(v, ROUND_LINE) for v in values[:ROUND_LINES]) if text]


def _png(value):
    """A PNG data URI under ``PREVIEW_LIMIT`` characters, or None."""
    if (
        isinstance(value, str)
        and len(value) <= PREVIEW_LIMIT
        and value.startswith(PNG_PREFIX)
        and re.fullmatch(r"[A-Za-z0-9+/]*={0,2}", value[len(PREVIEW_PREFIX) :])
    ):
        return value
    return None


def public_round(row, position):
    """The contract's round shape. Nothing else from the director reaches the browser."""
    if not isinstance(row, dict):
        row = {}
    n = row.get("n")
    stage = row.get("stage")
    error = row.get("error")
    return dict(
        n=n if type(n) is int and 1 <= n <= ROUND_LIMIT else position + 1,
        stage=stage if stage in ROUND_STAGES else ("direct" if position == 0 else "review"),
        text=_clip(row.get("text"), ROUND_TEXT),
        seen=_lines(row.get("seen")),
        applied=_lines(row.get("applied")),
        dropped=_lines(row.get("dropped")),
        error=(_clip(error, ROUND_LINE) or "Bu turda hata oluştu.") if error is not None else None,
        image=_png(row.get("image")),
        frames=_frames(row.get("frames")),
        final=_final(row.get("final")),
    )


def _frames(values):
    """Film frame captions: {"label", "seconds"}; malformed entries are dropped."""
    out = []
    for entry in values[:FILM_FRAMES] if isinstance(values, list) else ():
        if not isinstance(entry, dict) or not (label := _clip(entry.get("label"), FRAME_LABEL)):
            continue
        seconds = entry.get("seconds")
        if not (
            type(seconds) in (int, float) and math.isfinite(seconds) and 0 <= seconds <= 3600
        ):
            seconds = None
        out.append(dict(label=label, seconds=seconds))
    return out


def _final(value):
    """The film after an applied fix: {"image", "frames"} or None."""
    if not isinstance(value, dict):
        return None
    return dict(image=_png(value.get("image")), frames=_frames(value.get("frames")))


def _without_image(row):
    final = row["final"]
    return dict(row, image=None, final=None if final is None else dict(final, image=None))


def same_architecture(before, after):
    """True when ``after`` differs from ``before`` only in items, cameras, look, style,
    the furniture pack and the film opening."""
    style = ("floors", "look", "furnishing", "environment", "opening", "pack", "site")
    floors_before, floors_after = before.get("floors"), after.get("floors")
    if not isinstance(floors_after, list) or len(floors_after) != len(floors_before):
        return False
    for old, new in zip(floors_before, floors_after):
        if not isinstance(new, dict):
            return False
        if {k: v for k, v in old.items() if k not in ("items", "camera")} != {
            k: v for k, v in new.items() if k not in ("items", "camera")
        }:
            return False
    return {k: v for k, v in before.items() if k not in style} == {
        k: v for k, v in after.items() if k not in style
    }


class AgentJobs:
    """All state lives under ``workspace.lock``; provider calls never hold it."""

    def __init__(self, workspace, conflict=ValueError):
        self.ws = workspace
        self.drafting = 0
        self.conflict = conflict
        self.jobs = {}
        self.directs = {}  # director jobs, same lifetime rules as ``jobs``
        self.applied = set()  # upload tokens that already received an agent direction

    # Lock-held helpers -------------------------------------------------------

    def _stale(self, job, revision=None):
        current = revision or digest(self.ws.data["plan"])
        if current != job.revision or self.ws.data["source"] != job.source:
            return STALE

    def _finish(self, job, stage, message):
        if not job.active:
            return False
        job.stage, job.message = stage, message
        job.finished = time.monotonic()
        job.raw = job.upload = None
        if stage != "done":
            job.cancel.set()
        return True

    def _purge(self):
        now = time.monotonic()
        revision = digest(self.ws.data["plan"])
        self.jobs = self._expire(self.jobs, now, revision, "Ajan süresi doldu. " + LOCAL, None)
        self.directs = self._expire(
            self.directs,
            now,
            revision,
            "Yönetmen süresi doldu. " + DIRECT_LOCAL,
            DIRECT_STALE,
        )
        # Applied tokens are remembered for as long as the preview itself exists, so a
        # successful direction can never be overwritten, even after its job expired.
        self.applied &= set(self.ws.upload_previews)

    def _expire(self, jobs, now, revision, late, stale_message):
        for job in jobs.values():
            if not job.active:
                continue
            if now - job.created > JOB_SECONDS:
                self._finish(job, "error", late)
            elif stale := self._stale(job, revision):
                self._finish(job, "error", stale_message or stale)
        jobs = {
            key: job for key, job in jobs.items() if job.active or now - job.finished < JOB_SECONDS
        }
        while len(jobs) > JOB_LIMIT:
            oldest = next((k for k, j in jobs.items() if not j.active), None)
            if oldest is None:
                break
            del jobs[oldest]
        return jobs

    def _supersede(self, message):
        """Lock held. Stop every running job; return the threads still alive."""
        alive = []
        for other in [*self.jobs.values(), *self.directs.values()]:
            self._finish(other, "cancelled", message)
            if other.thread is not None and other.thread.is_alive():
                alive.append(other.thread)
        return tuple(alive)

    def _get(self, job_id, expected, director=False):
        require(isinstance(job_id, str) and ID.fullmatch(job_id), "Ajan işi geçersiz.")
        require(expected, "Plan sürümü gerekli. Sayfayı yenileyin.")
        self._purge()
        job = (self.directs if director else self.jobs).get(job_id)
        require(
            job is not None,
            "Yönetmen işi bulunamadı. Önizlemeyi yeniden hazırlayın."
            if director
            else "Ajan işi bulunamadı. Çizimi yeniden seçin.",
        )
        if job.revision != expected:
            raise self.conflict("Plan sürümü değişti. Çizimi yeniden seçin.")
        return job

    # HTTP actions --------------------------------------------------------------

    def status(self):
        return _module("agents.providers").status()

    def login(self, provider, expected):
        require(provider in PROVIDERS, "Bir ajan sağlayıcısı seçin.")
        with self.ws.lock:
            require(expected, "Plan sürümü gerekli. Sayfayı yenileyin.")
            self.ws._check_revision(expected)
        result = _module("agents.providers").login(provider)
        return dict(started=True, window=result["window"], command=result["command"])

    def start(self, provider, consent, raw, expected):
        require(provider in PROVIDERS, "Bir ajan sağlayıcısı seçin.")
        require(
            consent is True, "Çizimin seçtiğiniz ajana gönderilmesi için açıkça onay verin."
        )
        key = reuse.source_key(raw)
        reuse.image_suffix(raw)
        with self.ws.lock:
            require(expected, "Plan sürümü gerekli. Sayfayı yenileyin.")
            self.ws._check_revision(expected)
            self._purge()
            previous = self._supersede("Yeni çizim seçildi. Önceki ajan durduruldu.")
            job = Job(
                id=secrets.token_hex(24),
                provider=provider,
                revision=expected,
                source=self.ws.data["source"],
                sha256=key,
                raw=raw,
                previous=previous,
                created=time.monotonic(),
            )
            self.jobs[job.id] = job
            self._purge()
            job.thread = threading.Thread(
                target=self._run, args=(job,), daemon=True, name="planfilm-ai"
            )
            job.thread.start()
        return dict(job=job.id)

    def bind(self, job_id, token, expected):
        require(isinstance(token, str) and ID.fullmatch(token), "Önizleme geçersiz.")
        ws = self.ws
        with ws.lock:
            job = self._get(job_id, expected)
            ws._check_revision(expected)
            # A failed job never resumes; retrying means a new job (``start``) binding here.
            require(job.stage not in FAILED, job.message)
            if job.token is not None:
                require(
                    job.token == token, "Ajan başka bir önizlemeye bağlı. Çizimi yeniden seçin."
                )
                return dict(ok=True)
            require(job.active, job.message)
            upload = ws.upload_previews.get(token)
            require(
                upload is not None and upload.expires > time.monotonic(),
                "Önizleme bulunamadı. Çizimi yeniden önizleyin.",
            )
            if upload.revision != job.revision or upload.source != job.source:
                raise self.conflict("Kaynak çizim değişti. Önizlemeyi yeniden hazırlayın.")
            require(
                upload.sha256 == job.sha256,
                "Ajan farklı bir çizimi inceliyor. Çizimi yeniden seçin.",
            )
            require(
                not getattr(upload, "reused", False),
                "Onaylı kayıt korunur. Ajanlar bu planı değiştirmez.",
            )
            require(
                token not in self.applied,
                "Bu önizleme için ajan önerisi zaten hazır. Çizimi yeniden önizleyin.",
            )
            # Only a cancelled or failed job releases its preview for a retry.
            require(
                all(
                    other.token != token or other.stage in FAILED
                    for other in self.jobs.values()
                    if other is not job
                ),
                "Bu önizleme başka bir ajana bağlı.",
            )
            job.token, job.upload = token, upload
            job.bound.set()
        return dict(ok=True)

    def poll(self, job_id, expected):
        with self.ws.lock:
            job = self._get(job_id, expected)
            out = dict(stage=job.stage, provider=job.provider, message=job.message)
            if job.stage == "done":
                out["result"] = copy.deepcopy(job.result)
                out["direction"] = copy.deepcopy(job.direction)
                # Same revision-bound variants as Flow.preview; clients can display,
                # never replace, the server's layouts.
                upload = self.ws.upload_previews.get(job.token)
                if upload and upload.expires > time.monotonic() and not self._stale(job):
                    out["variants"] = copy.deepcopy(upload.direction["plans"])
            return out

    def cancel(self, job_id, expected):
        with self.ws.lock:
            job = self._get(job_id, expected)
            self._finish(job, "cancelled", MESSAGES["cancelled"])
        return dict(ok=True)

    # Worker --------------------------------------------------------------------

    def _check(self, job):
        """Lock held. Stop before any further model call once the job is moot."""
        if job.cancel.is_set() or not job.active:
            raise Cancelled
        if stale := self._stale(job):
            raise ValueError(stale)
        if time.monotonic() > job.deadline:
            raise ValueError("Ajan süresi doldu. " + LOCAL)

    def _stage(self, job, stage):
        with self.ws.lock:
            self._check(job)
            job.stage, job.message = stage, MESSAGES[stage]

    def _progress(self, job):
        """Stage callback for ``creative.direct``. A stale plan stops the job here: the
        cancel event is set, so the pipeline makes no further model call."""

        def progress(stage):
            if stage not in PROGRESS:
                return
            with self.ws.lock:
                if not job.active or job.cancel.is_set():
                    return
                if stale := self._stale(job):
                    self._finish(job, "error", stale)
                else:
                    job.stage, job.message = stage, MESSAGES[stage]

        return progress

    def _wait(self, job, done, deadline, late, check=None):
        """Poll ``done`` until it is true; cancel, a stale plan or ``deadline`` end it."""
        deadline = min(deadline, job.deadline)
        check = check or self._check
        while not done():
            with self.ws.lock:
                check(job)
            if time.monotonic() > deadline:
                raise ValueError(late)
            time.sleep(0.05)

    def _wait_bind(self, job):
        with self.ws.lock:
            bound = job.bound.is_set()
        if not bound:
            self._stage(job, "width")
        self._wait(
            job,
            lambda: job.bound.wait(0.2),
            time.monotonic() + WIDTH_SECONDS,
            "Genişlik zamanında girilmedi. Ajan durduruldu.",
        )
        with self.ws.lock:
            self._check(job)
            return job.upload

    def _run(self, job):
        try:
            for thread in job.previous:
                self._wait(
                    job,
                    lambda thread=thread: not thread.is_alive(),
                    job.deadline,
                    "Önceki ajan durmadı. " + LOCAL,
                )
            job.previous = ()
            with self.ws.lock:
                self._check(job)
                raw = job.raw
            if raw is None:
                raise Cancelled
            _module("agents.providers").validate(job.provider)
            with self.ws.lock:
                self._check(job)
            creative = _module("agents.creative")
            findings = creative.analyze(job.provider, raw, job.cancel)
            require(isinstance(findings, dict), "Mimar ajanın yanıtı okunamadı.")
            upload = self._wait_bind(job)
            self._stage(job, "design")
            with self.ws.lock:
                # A download never fails a running agent; without Blender it skips its drafts.
                exe = self.ws.blender()
                self.drafting += 1
            try:
                answer = creative.direct(
                    job.provider,
                    raw,
                    findings,
                    upload,
                    exe,
                    self.ws.root,
                    job.cancel,
                    self._progress(job),
                )
            finally:
                with self.ws.lock:
                    self.drafting -= 1
            require(
                isinstance(answer, tuple) and len(answer) == 2,
                "Tasarım ajanının yanıtı okunamadı.",
            )
            self._apply(job, upload, *answer)
        except Exception as exc:
            if not isinstance(exc, ValueError):
                traceback.print_exc()  # local log only; the UI gets a fixed message
            with self.ws.lock:
                if job.cancel.is_set():
                    self._finish(job, "cancelled", MESSAGES["cancelled"])
                elif isinstance(exc, ValueError):
                    self._finish(job, "error", _local(exc))
                else:
                    self._finish(job, "error", _local("Ajan tamamlanamadı."))

    def _apply(self, job, upload, direction, result):
        direction = checked_direction(upload, direction)
        result = checked_result(result, direction)
        ws = self.ws
        with ws.lock:
            if job.cancel.is_set() or not job.active:
                raise Cancelled
            require(
                ws.upload_previews.get(job.token) is upload
                and upload.expires > time.monotonic(),
                "Önizleme değişti veya süresi doldu.",
            )
            stale = self._stale(job)
            require(not stale and upload.revision == job.revision, STALE)
            require(job.token not in self.applied, "Bu önizleme için ajan önerisi zaten hazır.")
            ws.upload_previews[job.token] = replace(upload, direction=direction)
            self.applied.add(job.token)
            job.result = result
            job.direction = copy.deepcopy(direction["report"])
            self._finish(job, "done", MESSAGES["done"])

    # Director (``/api/ai/direct``) ------------------------------------------------

    def _ticket(self, ticket, expected):
        """Lock held. The live flow ticket for ``expected`` and the current source."""
        require(isinstance(ticket, str) and ID.fullmatch(ticket), "Önizleme geçersiz.")
        entry = self.ws.flow.previews.get(ticket)
        require(
            entry is not None and entry.expires > time.monotonic(),
            "Önizleme süresi doldu. İsteği yeniden hazırla.",
        )
        if entry.revision != expected or entry.source != self.ws.data["source"]:
            raise self.conflict("Kaynak veya plan değişti. Önizlemeyi yeniden hazırla.")
        return entry

    def direct(self, provider, consent, ticket, raw, expected):
        """Start the director on one flow ticket. Nothing in the request carries a plan."""
        require(provider in PROVIDERS, "Bir ajan sağlayıcısı seçin.")
        require(
            consent is True,
            "Planın ve tarifin seçtiğiniz modele gönderilmesi için açıkça onay verin.",
        )
        require(isinstance(raw, bytes), "İstek okunamadı.")
        ws = self.ws
        with ws.lock:
            require(expected, "Plan sürümü gerekli. Sayfayı yenileyin.")
            ws._check_revision(expected)
            entry = self._ticket(ticket, expected)
            upload = entry.upload
            if entry.origin == "upload":
                require(upload is not None, "Önizlemedeki çizim bulunamadı.")
                require(
                    raw and reuse.source_key(raw) == upload.sha256,
                    "Önizlemedeki çizimi seç. Gönderilen çizim farklı.",
                )
                require(
                    not getattr(upload, "reused", False),
                    "Onaylı kayıt korunur. Ajanlar bu planı değiştirmez.",
                )
            else:
                require(not raw, "Bu önizleme için çizim gönderilmez.")
            # A render or save may run; a previous director releases the flag itself.
            require(
                not ws.busy or ws.stage == DIRECT_STAGE,
                "Yerel işlem sürüyor. Tamamlanınca yeniden dene.",
            )
            ws.require_download_idle()
            self._purge()
            previous = self._supersede("Yönetmen başlatıldı. Önceki ajan durduruldu.")
            job = DirectJob(
                id=secrets.token_hex(24),
                provider=provider,
                model=getattr(_module("agents.providers"), "MODELS", {}).get(provider, ""),
                revision=expected,
                source=ws.data["source"],
                ticket=ticket,
                entry=entry,
                raw=raw if entry.origin == "upload" else None,
                previous=previous,
                created=time.monotonic(),
                upload=upload,
            )
            self.directs[job.id] = job
            self._purge()
            job.thread = threading.Thread(
                target=self._direct_run, args=(job,), daemon=True, name="planfilm-director"
            )
            job.thread.start()
        return dict(job=job.id)

    def direct_poll(self, job_id, have, expected):
        require(
            have is None or (type(have) is int and 0 <= have <= ROUND_LIMIT),
            "Tur sayısı geçersiz.",
        )
        have = have or 0
        with self.ws.lock:
            job = self._get(job_id, expected, director=True)
            rounds = [
                row if position >= have else _without_image(row)
                for position, row in enumerate(job.rounds)
            ]
            out = dict(
                provider=job.provider,
                model=job.model,
                stage=job.stage,
                message=job.message,
                calls=job.calls,
                rounds=rounds,
            )
            if job.stage == "done" and job.done is not None:
                out.update(copy.deepcopy(job.done))
            return out

    def direct_cancel(self, job_id, expected):
        with self.ws.lock:
            job = self._get(job_id, expected, director=True)
            self._finish(job, "cancelled", DIRECT_MESSAGES["cancelled"])
        return dict(ok=True)

    def _direct_check(self, job):
        """Lock held. Stop before any further step once the director's job is moot."""
        if job.cancel.is_set() or not job.active:
            raise Cancelled
        if self._stale(job):
            raise ValueError(DIRECT_STALE)
        if time.monotonic() > job.deadline:
            raise ValueError("Yönetmen süresi doldu. " + DIRECT_LOCAL)

    def _direct_progress(self, job):
        def progress(stage):
            if stage not in DIRECT_PROGRESS:
                return
            with self.ws.lock:
                if not job.active or job.cancel.is_set():
                    return
                if self._stale(job):
                    self._finish(job, "error", DIRECT_STALE)
                    return
                if stage in ("read", "review"):
                    job.calls += 1  # a model call starts in these stages
                message = DIRECT_MESSAGES[stage]
                # The director draws film frames only in the last review: right after
                # "review" (frames to look at) and after its "fix" (the corrected film).
                if stage == "draft" and job.last == "review":
                    job.filming = True
                elif stage == "draft" and not (job.filming and job.last == "fix"):
                    job.filming = False
                if stage == "draft" and job.filming:
                    message = DIRECT_MESSAGES["film" if job.last == "review" else "film_fix"]
                job.last = stage
                job.stage, job.message = stage, message

        return progress

    def _direct_round(self, job):
        def on_round(row):
            with self.ws.lock:
                if not job.active:
                    return
                if not job.rounds and isinstance(row, dict) and isinstance(row.get("output"), str):
                    job.output = row["output"][:40]
                if len(job.rounds) < ROUND_LIMIT:
                    job.rounds.append(public_round(row, len(job.rounds)))

        return on_round

    def _film_kind(self, job, entry, prompt, options):
        """The output kind, resolved like ``_direct_finish``, once the director chose one."""

        def kind():
            if options.get("kind"):
                return options["kind"]
            brief = _module("agents.brief")
            if job.output in brief.TOURS | brief.CLIPS | brief.STILLS:
                return job.output
            return brief._match(entry.result["plan"], prompt, options)[0]["kind"]

        return kind

    def _direct_run(self, job):
        ws, holds = self.ws, False
        try:
            for thread in job.previous:
                self._wait(
                    job,
                    lambda thread=thread: not thread.is_alive(),
                    job.deadline,
                    "Önceki ajan durmadı. " + DIRECT_LOCAL,
                    self._direct_check,
                )
            job.previous = ()
            with ws.lock:
                self._direct_check(job)
                entry = job.entry
                require(
                    ws.flow.previews.get(job.ticket) is entry,
                    "Önizleme süresi doldu. İsteği yeniden hazırla.",
                )
                require(not ws.busy, "Yerel işlem sürüyor. Tamamlanınca yeniden dene.")
                ws.require_download_idle()
                ws.busy, ws.stage, holds = True, DIRECT_STAGE, True
                plan = copy.deepcopy(entry.result["plan"])
                request = copy.deepcopy(entry.request or {})
                raw = job.raw
            prompt = request.get("prompt")
            prompt = prompt if isinstance(prompt, str) else ""
            options = request.get("options")
            options = {
                k: v
                for k, v in (options if isinstance(options, dict) else {}).items()
                if v is not None and v != ""
            }
            _module("agents.providers").validate(job.provider)
            with ws.lock:
                self._direct_check(job)
            director = _module("agents.director")
            frames = None
            if ws.exe:
                frames = director.film_frames(
                    ws.exe,
                    ws.root,
                    self._film_kind(job, entry, prompt, options),
                    _quality(entry, options) or "draft",
                )
            # The director knows draft, final and cinema; the size of the film is not its matter.
            sizes = _module("film_style").SIZES
            result = director.run(
                job.provider,
                plan,
                prompt,
                {k: v for k, v in options.items() if k != "quality" or v not in sizes},
                raw,
                ws.exe,
                ws.root,
                job.cancel,
                self._direct_progress(job),
                on_round=self._direct_round(job),
                frames=frames,
            )
            self._direct_finish(job, entry, prompt, options, result)
        except Exception as exc:
            if not isinstance(exc, ValueError):
                traceback.print_exc()  # local log only; the UI gets a fixed message
            with ws.lock:
                if job.cancel.is_set() and job.stage != "error":
                    self._finish(job, "cancelled", DIRECT_MESSAGES["cancelled"])
                elif isinstance(exc, ValueError):
                    self._finish(job, "error", _direct_local(exc))
                else:
                    self._finish(job, "error", _direct_local("Yönetmen tamamlanamadı."))
        finally:
            if holds:
                with ws.lock:
                    ws.busy, ws.stage = False, "idle"

    def _direct_finish(self, job, entry, prompt, options, result):
        """Check the director's plan and register it as a new flow ticket."""
        require(
            isinstance(result, dict) and isinstance(result.get("plan"), dict),
            "Yönetmenin sonucu okunamadı.",
        )
        final = copy.deepcopy(result["plan"])
        validate(final)
        original = entry.result["plan"]
        require(
            same_architecture(original, final),
            "Yönetmen duvar, oda veya açıklıkları değiştirmeye çalıştı. Sonuç reddedildi.",
        )
        brief = _module("agents.brief")
        output = result.get("output")
        output = output if output in brief.TOURS | brief.CLIPS | brief.STILLS else None
        focus = _focus(final, result.get("focus"))
        kind = options.get("kind") or output or brief._match(original, prompt, options)[0]["kind"]
        opts = dict(options, kind=kind)
        if "floor" not in options and focus and kind not in brief.TOURS:
            opts["floor"] = focus["floor"]
        quality = _quality(entry, options)
        if "quality" not in options and quality == "cinema" and kind not in ("interior", "clip"):
            quality = "final"
        if quality:
            opts["quality"] = quality
        # An empty prompt on purpose: the model has already read the brief, so keyword
        # warnings and the keyword camera must not override the director's scene.
        prepared = brief.prepare(final, "", opts)
        settings = prepared["settings"]
        if (
            focus
            and focus["name"]
            and settings["view"] == "interior"
            and settings["floor"] == focus["floor"]
            and kind not in brief.TOURS
        ):
            settings["room"] = focus["name"]
        rounds = result.get("rounds")
        rounds = rounds[:ROUND_LIMIT] if isinstance(rounds, list) else None
        calls = result.get("calls")
        look = result.get("look")
        try:
            look = _module("materials.looks").clean(look) if isinstance(look, dict) else {}
        except ValueError:
            look = {}
        style = result.get("style") if isinstance(result.get("style"), dict) else {}
        style = {
            key: value
            for key, value in style.items()
            if key in ("furnishing", "environment") and isinstance(value, str)
        }
        ws, flow = self.ws, self.ws.flow
        with ws.lock:
            if job.cancel.is_set() or not job.active:
                raise Cancelled
            if self._stale(job):
                raise ValueError(DIRECT_STALE)
            require(
                flow.previews.get(job.ticket) is entry,
                "Önizleme süresi doldu. İsteği yeniden hazırla.",
            )
            preview = flow._finalize(prepared, entry.origin, entry.upload, None)
            if "direction" in entry.result:
                preview["direction"] = copy.deepcopy(entry.result["direction"])
            # The consumed ticket goes first, so registering never evicts another one.
            del flow.previews[job.ticket]
            ticket = flow._register(
                job.revision, entry.origin, entry.upload, preview, copy.deepcopy(entry.request)
            )
            if rounds is not None:
                job.rounds = [public_round(row, i) for i, row in enumerate(rounds)]
            if type(calls) is int and 0 <= calls <= ROUND_LIMIT:
                job.calls = calls
            job.done = dict(
                film=result.get("film") is True,
                summary=_clip(result.get("summary"), SUMMARY_LIMIT),
                output=output,
                focus=focus,
                look=look,
                style=style,
                opening=copy.deepcopy(settings.get("opening")),
                pack=settings.get("pack"),
                ticket=ticket,
                preview=dict(copy.deepcopy(preview), ticket=ticket),
            )
            self._finish(job, "done", DIRECT_MESSAGES["done"])


def _quality(entry, options):
    """The user's explicit quality, else the ticket's prompt-matched final/cinema, else None.

    Quality is the one prompt match that does not live in the plan ("sinematik"); the
    director's preview is built from an empty prompt, so it is carried over here.
    """
    if options.get("quality"):
        return options["quality"]
    settings = entry.result.get("settings")
    quality = settings.get("quality") if isinstance(settings, dict) else None
    return quality if quality in ("final", "cinema") else None


def _direct_local(text):
    text = " ".join(str(text).split())[:300] or "Yönetmen tamamlanamadı."
    return text if "yerel" in text.casefold() else f"{text} {DIRECT_LOCAL}"


def _focus(plan, value):
    """The director's focus as {"floor", "room", "name"}, checked against ``plan``."""
    if not isinstance(value, dict):
        return None
    floor, room = value.get("floor"), value.get("room")
    floors = plan["floors"]
    if type(floor) is not int or not 0 <= floor < len(floors):
        return None
    rooms = floors[floor].get("rooms", [])
    if type(room) is not int or not 0 <= room < len(rooms):
        return dict(floor=floor, room=None, name=None)
    return dict(floor=floor, room=room, name=_clip(rooms[room].get("name"), 120) or None)


def checked_direction(upload, direction):
    """Copy a creative direction. The baseline and bare trace can never be replaced."""
    from planfilm.agents.art_direction import BARE, BASELINE

    require(
        isinstance(direction, dict)
        and isinstance(direction.get("report"), dict)
        and isinstance(direction.get("plans"), dict),
        "Ajan önerisi okunamadı.",
    )
    try:
        size = len(json.dumps(direction["report"], ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError, RecursionError) as error:
        raise ValueError("Ajan raporu okunamadı.") from error
    require(size <= REPORT_LIMIT, "Ajan raporu çok büyük.")
    plans = {}
    for key, plan in direction["plans"].items():
        require(isinstance(key, str) and key and key != BARE, "Ajan önerisi okunamadı.")
        if key == BASELINE:
            require(plan == upload.plan, "Ajan temel yerleşimi değiştiremez.")
        validate(plan)
        plans[key] = copy.deepcopy(plan)
    return dict(report=copy.deepcopy(direction["report"]), plans=plans)


def checked_result(result, direction):
    """Short Turkish texts plus an optional local PNG preview. Nothing else passes."""
    from planfilm.agents.art_direction import BASELINE

    require(isinstance(result, dict), "Ajan sonucu okunamadı.")
    out = {}
    for key in RESULT_TEXT:
        value = result.get(key)
        require(isinstance(value, str), "Ajan sonucu eksik.")
        out[key] = value.strip()[:TEXT_LIMIT]
    require(
        out["variant"] == BASELINE or out["variant"] in direction["plans"],
        "Ajanın önerdiği yerleşim bulunamadı.",
    )
    preview = result.get("preview")
    if preview is not None:
        require(
            isinstance(preview, str)
            and len(preview) <= PREVIEW_LIMIT
            and preview.startswith(PREVIEW_PREFIX)
            and re.fullmatch(r"[A-Za-z0-9+/]*={0,2}", preview[len(PREVIEW_PREFIX) :]),
            "Ajan önizlemesi geçersiz.",
        )
        out["preview"] = preview
    return out
