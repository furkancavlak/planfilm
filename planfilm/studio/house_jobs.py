"""One photo of a house at a time, read in the background (``/api/ai/house``).

The photo stays in memory until the model has answered; Studio keeps no copy. (Codex reads
pictures from a file: agents/providers.py writes one to a temporary folder and deletes it.) The
answer changes nothing by itself: it is a look the user may choose for the film or, with
``whole``, a new plan to begin with.
"""

import importlib
import secrets
import threading
import time
import traceback
from dataclasses import dataclass, field

from . import reuse
from planfilm.agents.contract import require

SECONDS = 6 * 60  # how long an answer is waited for, and kept
MESSAGES = dict(
    reading="Model fotoğraftaki evi inceliyor.",
    done="Evin mimarisi okundu.",
    cancelled="Fotoğraf okuma durduruldu.",
)
FAILED = "Fotoğraf okunamadı. Biraz sonra yeniden dene."


@dataclass(eq=False)
class HouseJob:
    id: str
    created: float
    stage: str = "reading"
    message: str = MESSAGES["reading"]
    result: dict | None = None
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


class HouseJobs:
    def __init__(self):
        self.lock = threading.Lock()
        self.job = None

    def start(self, provider, consent, raw, language="tr", whole=False):
        from .agent_jobs import PROVIDERS

        require(provider in PROVIDERS, "Bir ajan sağlayıcısı seçin.")
        require(consent is True, "Fotoğrafın seçtiğin modele gönderilmesi için açıkça onay ver.")
        reuse.image_suffix(raw)
        with self.lock:
            self._stop()
            job = self.job = HouseJob(secrets.token_hex(24), time.monotonic())
            job.thread = threading.Thread(target=self._run, args=(job, provider, raw, language, whole), daemon=True, name="planfilm-house")
            job.thread.start()
        return dict(job=job.id)

    def poll(self, job_id):
        with self.lock:
            job = self._get(job_id)
            if job.stage == "reading" and time.monotonic() - job.created > SECONDS:
                self._finish(job, "error", FAILED)
            return dict(stage=job.stage, message=job.message, result=job.result)

    def cancel(self, job_id):
        with self.lock:
            self._get(job_id)
            self._stop()
        return dict(ok=True)

    def _get(self, job_id):
        require(self.job is not None and job_id == self.job.id, "Fotoğraf işi bulunamadı. Fotoğrafı yeniden seç.")
        return self.job

    def _stop(self):
        if self.job is not None:
            self._finish(self.job, "cancelled", MESSAGES["cancelled"])

    def _finish(self, job, stage, message, result=None):
        if job.stage != "reading":
            return
        job.stage, job.message, job.result = stage, message, result
        if stage != "done":
            job.cancel.set()

    def _run(self, job, provider, raw, language, whole):
        try:
            importlib.import_module("planfilm.agents.providers").validate(provider)
            result = importlib.import_module("planfilm.agents.house_photo").read(provider, raw, job.cancel, language, whole)
            with self.lock:
                self._finish(job, "done", MESSAGES["done"], result)
        except Exception as exc:
            if not isinstance(exc, ValueError):
                traceback.print_exc()  # local log only; the page gets a fixed message
            # The messages of the drawing's agents end with a word about the local plan.
            text = str(exc).replace(" Yerel öneri geçerli.", "") if isinstance(exc, ValueError) else FAILED
            with self.lock:
                self._finish(job, "error", text[:300] or FAILED)
