"""Studio vision-agent jobs: consent, early start, binding, cancellation and failures.

Providers and the creative pipeline are replaced by in-memory fakes; no CLI runs.
"""

import copy
import json
import sys
import threading
import time
import types
import unittest
from dataclasses import replace
from http.client import HTTPConnection
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageDraw

from planfilm.studio import agent_jobs
from planfilm.agents.contract import digest
from planfilm.studio.flow import Flow
from planfilm.studio.reuse import register
from planfilm.studio.server import make_server

PNG_PREVIEW = "data:image/png;base64,iVBORw0KGgo="


def raster(color="black"):
    stream = BytesIO()
    image = Image.new("RGB", (150, 128), "white")
    ImageDraw.Draw(image).rectangle((15, 15, 135, 115), outline=color, width=5)
    image.save(stream, format="PNG")
    return stream.getvalue()


def traced_plan():
    return {
        "version": 1,
        "name": "Plan taslağı",
        "floors": [
            {
                "name": "Zemin",
                "height": 3.05,
                "walls": [[0, 0, 12, 0, 0.2]],
                "openings": [],
                "items": [],
                "rooms": [{"kind": "other", "name": "Oda 1", "rect": [0, 0, 12, 10]}],
                "source_box": [15, 15, 120, 100],
                "px_per_m": 10,
            }
        ],
    }


def local_direction():
    return {"report": {"order": ["baseline"], "selected": "baseline"}, "plans": {}}


class FakeCreative:
    """Records calls; tests steer it with events and overridable answers."""

    def __init__(self):
        self.module = types.ModuleType("planfilm.agents.creative")
        self.module.analyze = self.analyze
        self.module.direct = self.direct
        self.analyzed = []
        self.directed = []
        self.release = threading.Event()  # cleared: the architect keeps "thinking"
        self.release.set()
        self.gate = threading.Event()
        self.gate.set()
        self.answer = None
        self.error = None
        self.running = 0
        self.peak = 0
        self.lock = threading.Lock()

    def analyze(self, provider, raw, cancel):
        with self.lock:
            self.running += 1
            self.peak = max(self.peak, self.running)
            self.analyzed.append((provider, raw, cancel))
        try:
            while not self.release.wait(0.02):
                if cancel.is_set():
                    raise ValueError("İstek iptal edildi.")
            return {"rooms": 1, "notes": ["Tek oda"]}
        finally:
            with self.lock:
                self.running -= 1

    def direct(self, provider, raw, findings, upload, exe, root, cancel, progress):
        self.directed.append(dict(provider=provider, raw=raw, findings=findings, upload=upload))
        for stage in ("design", "draft", "critic"):
            progress(stage)
        while not self.gate.wait(0.05):
            if cancel.is_set():
                raise ValueError("İstek iptal edildi.")
        progress("revision")
        if self.error:
            raise self.error
        if self.answer is not None:
            return self.answer(upload)
        plan = copy.deepcopy(upload.plan)
        plan["floors"][0]["items"] = [{"kind": "sofa", "rect": [2, 2, 2.2, 0.9]}]
        direction = dict(
            report={"order": ["ai-1", "baseline"], "selected": "ai-1", "summary": "Ajan"},
            plans={"ai-1": plan, "baseline": copy.deepcopy(upload.plan)},
        )
        result = dict(
            architect="Tek oda okundu.",
            design="Kanepe önerildi.",
            critic="Taslak dengeli.",
            revision="Değişiklik gerekmedi.",
            preview=PNG_PREVIEW,
            variant="ai-1",
        )
        return direction, result


class AgentJobTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.creative = FakeCreative()
        self.providers = types.ModuleType("planfilm.agents.providers")
        self.providers.status = lambda: {
            "claude": dict(installed=True, connected=True, model="claude-opus-5-5", message="Hazır"),
            "codex": dict(installed=False, connected=False, model="gpt-6.3-astra", message="Yok"),
        }
        self.logins = []
        self.login_result = {"window": True, "command": None}

        def login(provider):
            self.logins.append(provider)
            return self.login_result

        self.providers.login = login
        self.providers.validate = lambda provider: None
        self.enterContext(
            patch.dict(
                sys.modules,
                {"planfilm.agents.creative": self.creative.module, "planfilm.agents.providers": self.providers},
            )
        )
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=None))
        self.server = self.enterContext(make_server(directory, 0))
        self.ws = self.server.workspace
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.stop_jobs)
        self.raw = raster()
        self.base = traced_plan()
        self.furnished = traced_plan()
        self.furnished["floors"][0]["items"] = [{"kind": "desk", "rect": [1, 1, 1.2, 0.6]}]
        self.rev = self.ws.state()["revision"]

    def stop_jobs(self):
        self.creative.gate.set()
        self.creative.release.set()
        for job in list(self.ws.ai.jobs.values()):
            job.cancel.set()
            if job.thread:
                job.thread.join(5)

    def request(self, url, body=None, *, revision=True, origin=True, method=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=8)
        headers = {}
        if revision:
            headers["If-Match"] = f'"{self.rev if revision is True else revision}"'
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{self.server.server_port}"
        if isinstance(body, dict):
            body = json.dumps(body)
        try:
            connection.request(
                method or ("GET" if body is None else "POST"), url, body=body, headers=headers
            )
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def start(self, raw=None, provider="claude"):
        status, body = self.request(f"/api/ai/start?provider={provider}&consent=1", raw or self.raw)
        self.assertEqual(status, 200, body)
        self.assertRegex(body["job"], r"^[0-9a-f]{48}$")
        return body["job"]

    def preview(self, raw=None, try_reuse=0):
        with (
            patch("planfilm.studio.server.trace", return_value=self.base),
            patch("planfilm.agents.autolayout.suggest_layout", return_value=self.furnished),
            patch("planfilm.studio.server.direct_upload", return_value=local_direction()),
        ):
            status, body = self.request(
                f"/api/preview?width=12&reuse={try_reuse}", raw or self.raw
            )
        self.assertEqual(status, 200, body)
        return body["token"]

    def poll(self, job):
        status, body = self.request("/api/ai/poll", {"job": job})
        self.assertEqual(status, 200, body)
        return body

    def wait_for(self, job, *stages):
        deadline = time.monotonic() + 6
        while time.monotonic() < deadline:
            body = self.poll(job)
            if body["stage"] in stages:
                return body
            time.sleep(0.02)
        self.fail(f"{stages} bekleniyordu, son durum: {body}")

    def test_agents_start_before_width_and_bind_to_the_local_preview(self):
        self.creative.gate.clear()
        job = self.start()
        waiting = self.wait_for(job, "width")
        self.assertEqual(waiting["provider"], "claude")
        self.assertNotIn("result", waiting)
        provider, raw, cancel = self.creative.analyzed[0]
        self.assertEqual((provider, raw), ("claude", self.raw))
        self.assertIsInstance(cancel, threading.Event)
        token = self.preview()
        local = self.ws.upload_previews[token]
        self.assertEqual(self.request("/api/ai/bind", {"job": job, "token": token}), (200, {"ok": True}))
        self.assertEqual(self.wait_for(job, "critic")["message"], agent_jobs.MESSAGES["critic"])
        # Until the agent finishes, the token keeps its local direction untouched.
        self.assertIs(self.ws.upload_previews[token], local)
        self.creative.gate.set()
        done = self.wait_for(job, "done", "error")
        self.assertEqual(done["stage"], "done", done)
        self.assertEqual(done["result"]["variant"], "ai-1")
        self.assertEqual(done["variants"]["ai-1"], self.ws.upload_previews[token].direction["plans"]["ai-1"])
        self.assertEqual(done["result"]["preview"], PNG_PREVIEW)
        self.assertEqual(done["direction"]["selected"], "ai-1")
        self.assertIs(self.creative.directed[0]["upload"], local)
        self.assertEqual(self.creative.directed[0]["findings"]["rooms"], 1)
        updated = self.ws.upload_previews[token]
        self.assertEqual(updated.plan, local.plan)
        self.assertEqual(updated.bare, local.bare)
        self.assertEqual(updated.revision, local.revision)
        self.assertEqual(updated.sha256, local.sha256)
        self.assertEqual(set(updated.direction["plans"]), {"ai-1", "baseline"})
        # Existing Flow selection honours the new safe variant, never the request body.
        plan, variant, alternative = Flow._upload_plans(updated, {"variant": "ai-1"})
        self.assertEqual(variant, "ai-1")
        self.assertEqual(plan["floors"][0]["items"][0]["kind"], "sofa")
        self.assertEqual(alternative["plan"], local.plan)
        self.assertEqual(Flow._upload_plans(updated, {})[0], local.plan)
        # Nothing was applied to the workspace.
        self.assertEqual(self.ws.state()["revision"], self.rev)
        self.assertIsNone(self.ws.data["source"])
        self.assertIsNone(self.ws.ai.jobs[job].raw)
        # The local approval path still works with the same token.
        status, body = self.request(f"/api/analyze?width=12&token={token}&bare=0", self.raw)
        self.assertEqual(status, 200, body)

    def test_early_binding_skips_the_width_wait(self):
        self.creative.release.clear()
        stages = patch.object(self.ws.ai, "_stage", wraps=self.ws.ai._stage)
        staged = self.enterContext(stages)
        job = self.start()
        token = self.preview()
        self.assertEqual(self.request("/api/ai/bind", {"job": job, "token": token})[0], 200)
        # Rebinding the same token is idempotent.
        self.assertEqual(self.request("/api/ai/bind", {"job": job, "token": token})[0], 200)
        self.assertEqual(self.poll(job)["stage"], "architecture")
        self.creative.release.set()
        self.assertEqual(self.wait_for(job, "done", "error")["stage"], "done")
        self.assertEqual([c.args[1] for c in staged.call_args_list], ["design"])

    def test_start_requires_studio_origin_consent_provider_revision_and_image(self):
        url = "/api/ai/start?provider=claude&consent=1"
        self.assertEqual(self.request(url, self.raw, origin=False)[0], 403)
        self.assertEqual(self.request(url.replace("&consent=1", ""), self.raw)[0], 400)
        self.assertEqual(self.request(url.replace("consent=1", "consent=yes"), self.raw)[0], 400)
        self.assertEqual(self.request(url.replace("claude", "gemini"), self.raw)[0], 400)
        self.assertEqual(self.request(url + "&provider=codex", self.raw)[0], 400)
        self.assertEqual(self.request(url, self.raw, revision=False)[0], 400)
        self.assertEqual(self.request(url, self.raw, revision="0" * 64)[0], 412)
        status, body = self.request(url, b"not an image")
        self.assertEqual(status, 400)
        self.assertIn("PNG", body["error"])
        self.assertEqual(self.request(url, self.raw, method="GET")[0], 404)
        time.sleep(0.1)
        self.assertEqual(self.creative.analyzed, [])
        self.assertEqual(self.ws.ai.jobs, {})

    def test_cancel_stops_a_running_architect(self):
        self.creative.release.clear()
        job = self.start(provider="codex")
        deadline = time.monotonic() + 5
        while not self.creative.analyzed and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(self.poll(job)["stage"], "architecture")
        self.assertEqual(self.request("/api/ai/cancel", {"job": job}), (200, {"ok": True}))
        body = self.poll(job)
        self.assertEqual(body["stage"], "cancelled")
        self.assertIn("Yerel", body["message"])
        self.ws.ai.jobs[job].thread.join(5)
        self.assertFalse(self.ws.ai.jobs[job].thread.is_alive())
        token = self.preview()
        status, body = self.request("/api/ai/bind", {"job": job, "token": token})
        self.assertEqual(status, 400, body)

    def test_new_selection_supersedes_and_runs_one_agent_at_a_time(self):
        self.creative.release.clear()
        first = self.start()
        while not self.creative.analyzed:
            time.sleep(0.01)
        second = self.start(raster("blue"))
        self.assertEqual(self.poll(first)["stage"], "cancelled")
        self.assertEqual(self.poll(second)["stage"], "architecture")
        self.creative.release.set()
        self.assertEqual(self.wait_for(second, "width")["stage"], "width")
        self.assertEqual(len(self.creative.analyzed), 2)
        self.assertEqual(self.creative.peak, 1)
        self.assertEqual(sum(job.active for job in self.ws.ai.jobs.values()), 1)
        # The superseded job cannot be bound to the new preview.
        token = self.preview(raster("blue"))
        self.assertEqual(self.request("/api/ai/bind", {"job": first, "token": token})[0], 400)
        self.assertEqual(self.request("/api/ai/bind", {"job": second, "token": token})[0], 200)

    def test_binding_requires_same_bytes_fresh_token_and_editable_upload(self):
        job = self.start()
        self.wait_for(job, "width")
        other = self.preview(raster("blue"))
        status, body = self.request("/api/ai/bind", {"job": job, "token": other})
        self.assertEqual(status, 400)
        self.assertIn("farklı", body["error"])
        self.assertEqual(self.request("/api/ai/bind", {"job": job, "token": "0" * 48})[0], 400)
        self.assertEqual(self.request("/api/ai/bind", {"job": job, "token": "x"})[0], 400)
        self.assertEqual(self.request("/api/ai/bind", {"job": "../x", "token": other})[0], 400)
        self.assertEqual(self.request("/api/ai/poll", {"job": "f" * 48})[0], 400)
        token = self.preview()
        self.assertEqual(self.request("/api/ai/bind", {"job": job, "token": token}, revision="0" * 64)[0], 412)
        self.ws.upload_previews[token] = replace(self.ws.upload_previews[token], expires=0)
        self.assertEqual(self.request("/api/ai/bind", {"job": job, "token": token})[0], 400)
        token = self.preview()
        self.assertEqual(self.request("/api/ai/bind", {"job": job, "token": token})[0], 200)
        fresh = self.preview()
        status, body = self.request("/api/ai/bind", {"job": job, "token": fresh})
        self.assertEqual(status, 400)
        self.assertIn("bağlı", body["error"])

    def test_approved_library_record_is_read_only_for_agents(self):
        source = self.ws.root / "drawing.png"
        source.write_bytes(self.raw)
        register(self.ws.root, source, self.base, 12)
        job = self.start()
        self.wait_for(job, "width")
        token = self.preview(try_reuse=1)
        self.assertTrue(self.ws.upload_previews[token].reused)
        status, body = self.request("/api/ai/bind", {"job": job, "token": token})
        self.assertEqual(status, 400)
        self.assertIn("Onaylı", body["error"])

    def test_failures_keep_the_local_direction(self):
        cases = {
            "provider": lambda upload: (_ for _ in ()).throw(ValueError("Model yanıtı okunamadı.")),
            "baseline": lambda upload: (
                dict(report={}, plans={"baseline": dict(upload.plan, name="Değişti")}),
                {},
            ),
            "invalid plan": lambda upload: (dict(report={}, plans={"ai": {"floors": []}}), {}),
            "bad preview": lambda upload: (
                dict(report={}, plans={}),
                dict(
                    architect="a",
                    design="b",
                    critic="c",
                    revision="d",
                    variant="baseline",
                    preview="https://example.com/x.png",
                ),
            ),
            "crash": lambda upload: 1 / 0,
        }
        messages = {}
        for name, answer in cases.items():
            with self.subTest(name):
                self.creative.answer = answer
                job = self.start()
                self.wait_for(job, "width")
                token = self.preview()
                local = self.ws.upload_previews[token]
                with patch("traceback.print_exc"):
                    self.request("/api/ai/bind", {"job": job, "token": token})
                    body = self.wait_for(job, "error", "done")
                self.assertEqual(body["stage"], "error", body)
                self.assertIn("Yerel öneri korunuyor", body["message"])
                self.assertNotIn("result", body)
                self.assertIs(self.ws.upload_previews[token], local)
                self.assertEqual(local.direction, local_direction())
                messages[name] = body["message"]
        self.assertTrue(messages["provider"].startswith("Model yanıtı okunamadı."))
        self.assertIn("temel yerleşimi", messages["baseline"])
        self.assertTrue(messages["crash"].startswith("Ajan tamamlanamadı."))

    def test_plan_change_stops_the_job_and_guards_every_post(self):
        self.creative.gate.clear()
        job = self.start()
        self.wait_for(job, "width")
        token = self.preview()
        self.request("/api/ai/bind", {"job": job, "token": token})
        self.wait_for(job, "critic")
        edit = dict(self.ws.data["plan"], name="Başka sekme")
        self.assertEqual(self.request("/api/plan", edit)[0], 200)
        old = self.rev
        self.rev = digest(edit)
        self.assertEqual(self.request("/api/ai/poll", {"job": job})[0], 412)
        self.assertEqual(self.request("/api/ai/cancel", {"job": job})[0], 412)
        record = self.ws.ai.jobs[job]
        self.assertEqual(record.stage, "error")
        self.assertTrue(record.cancel.is_set())
        self.rev = old
        body = self.poll(job)
        self.assertIn("Plan sürümü değişti", body["message"])
        self.creative.gate.set()
        record.thread.join(5)
        self.assertEqual(self.poll(job)["stage"], "error")
        self.assertEqual(self.ws.upload_previews[token].direction, local_direction())

    def test_width_wait_times_out_and_finished_jobs_expire(self):
        with patch.object(agent_jobs, "WIDTH_SECONDS", 0.2):
            job = self.start()
            body = self.wait_for(job, "error")
        self.assertIn("Genişlik", body["message"])
        with patch.object(agent_jobs, "JOB_SECONDS", 0):
            status, body = self.request("/api/ai/poll", {"job": job})
        self.assertEqual(status, 400)
        self.assertIn("bulunamadı", body["error"])
        self.assertEqual(self.ws.ai.jobs, {})

    def test_status_and_explicit_login(self):
        status, body = self.request("/api/ai/status")
        self.assertEqual(status, 200)
        self.assertEqual(body["claude"]["model"], "claude-opus-5-5")
        self.assertFalse(body["codex"]["connected"])
        self.assertEqual(self.request("/api/ai/login", {"provider": "claude"}, origin=False)[0], 403)
        self.assertEqual(self.request("/api/ai/login", {"provider": "claude"}, revision=False)[0], 400)
        self.assertEqual(self.request("/api/ai/login", {"provider": "other"})[0], 400)
        self.assertEqual(self.logins, [])
        for result in (self.login_result, {"window": False, "command": "codex login"}):
            self.login_result = result
            self.assertEqual(
                self.request("/api/ai/login", {"provider": "codex"}),
                (200, {"started": True, **result}),
            )
        self.assertEqual(self.logins, ["codex", "codex"])

        def refuse(provider):
            raise ValueError("Giriş başlatılamadı.")

        self.providers.login = refuse
        self.assertEqual(
            self.request("/api/ai/login", {"provider": "claude"}),
            (400, {"error": "Giriş başlatılamadı."}),
        )

    # Retry, stale revisions, cancellation and the brief -------------------------

    def bind(self, job, token):
        return self.request("/api/ai/bind", {"job": job, "token": token})

    def edit_plan(self):
        edit = dict(self.ws.data["plan"], name="Başka sekme")
        self.assertEqual(self.request("/api/plan", edit)[0], 200)
        self.rev = digest(edit)

    def test_failed_or_cancelled_job_releases_its_preview_for_a_retry(self):
        token = self.preview()
        local = self.ws.upload_previews[token]
        # The critic fails on this preview; the local proposal stays.
        self.creative.error = ValueError("Eleştirmen yanıtı okunamadı.")
        failed = self.start()
        self.assertEqual(self.bind(failed, token), (200, {"ok": True}))
        self.assertEqual(self.wait_for(failed, "error", "done")["stage"], "error")
        self.assertIs(self.ws.upload_previews[token], local)
        # A failed job never resumes, not even on its own preview.
        self.assertEqual(self.bind(failed, token)[0], 400)
        # A cancelled retry also releases the same preview.
        self.creative.error = None
        self.creative.gate.clear()
        cancelled = self.start()
        self.assertEqual(self.bind(cancelled, token), (200, {"ok": True}))
        self.wait_for(cancelled, "critic")
        self.assertEqual(self.request("/api/ai/cancel", {"job": cancelled}), (200, {"ok": True}))
        self.ws.ai.jobs[cancelled].thread.join(5)
        self.assertIs(self.ws.upload_previews[token], local)
        # The next retry binds the very same token and succeeds.
        self.creative.gate.set()
        retry = self.start()
        self.assertEqual(self.bind(retry, token), (200, {"ok": True}))
        done = self.wait_for(retry, "done", "error")
        self.assertEqual(done["stage"], "done", done)
        applied = self.ws.upload_previews[token]
        self.assertEqual(applied.direction["report"]["selected"], "ai-1")
        self.assertEqual(applied.plan, local.plan)
        # Superseded jobs never apply, and a successful preview is never re-bound.
        self.assertEqual(self.ws.ai.jobs[failed].stage, "error")
        self.assertEqual(self.ws.ai.jobs[cancelled].stage, "cancelled")
        self.assertEqual(self.bind(retry, token), (200, {"ok": True}))
        again = self.start()
        status, body = self.bind(again, token)
        self.assertEqual(status, 400, body)
        self.assertIn("zaten hazır", body["error"])
        self.assertIs(self.ws.upload_previews[token], applied)
        self.assertEqual(len(self.creative.directed), 3)

    def test_an_active_job_keeps_its_preview(self):
        self.creative.gate.clear()
        token = self.preview()
        first = self.start()
        self.assertEqual(self.bind(first, token)[0], 200)
        self.wait_for(first, "critic")
        record = self.ws.ai.jobs[first]
        # A second record (as if raced in) cannot take the active job's preview.
        with self.ws.lock:
            intruder = replace(
                record,
                id="e" * 48,
                token=None,
                upload=None,
                thread=None,
                cancel=threading.Event(),
                bound=threading.Event(),
            )
            self.ws.ai.jobs[intruder.id] = intruder
        status, body = self.bind(intruder.id, token)
        self.assertEqual(status, 400, body)
        self.assertIn("başka bir ajana", body["error"])
        with self.ws.lock:
            self.ws.ai._finish(intruder, "cancelled", "test")

    def test_plan_change_while_waiting_prevents_further_model_calls(self):
        # Bound early, the architect still thinking: the edit lands meanwhile.
        self.creative.release.clear()
        job = self.start()
        token = self.preview()
        self.assertEqual(self.bind(job, token)[0], 200)
        while not self.creative.analyzed:
            time.sleep(0.01)
        self.edit_plan()
        self.creative.release.set()
        record = self.ws.ai.jobs[job]
        record.thread.join(5)  # nobody polls; the worker notices by itself
        self.assertFalse(record.thread.is_alive())
        self.assertEqual(record.stage, "error")
        self.assertIn("Plan sürümü değişti", record.message)
        self.assertEqual(self.creative.directed, [])
        self.assertEqual(self.ws.upload_previews[token].direction, local_direction())

    def test_plan_change_during_design_cancels_the_next_stage(self):
        self.creative.gate.clear()
        job = self.start()
        token = self.preview()
        self.assertEqual(self.bind(job, token)[0], 200)
        self.wait_for(job, "critic")
        record = self.ws.ai.jobs[job]
        self.edit_plan()  # no poll afterwards: only the progress callback sees it
        self.creative.gate.set()
        record.thread.join(5)
        self.assertEqual(record.stage, "error")
        self.assertTrue(record.cancel.is_set())
        self.assertIn("Plan sürümü değişti", record.message)
        self.assertIsNone(record.result)
        self.assertEqual(self.ws.upload_previews[token].direction, local_direction())

    def test_repeated_cancel_does_not_hang_behind_a_stuck_agent(self):
        stuck, entered = threading.Event(), threading.Event()
        self.addCleanup(stuck.set)

        def analyze(provider, raw, cancel):  # a provider call that ignores cancel
            entered.set()
            stuck.wait(10)
            return {}

        self.creative.module.analyze = analyze
        first = self.start()
        self.assertTrue(entered.wait(5))
        entered.clear()
        second = self.start(raster("blue"))  # waits for the stuck first worker
        self.assertEqual(self.poll(first)["stage"], "cancelled")
        self.assertEqual(self.poll(second)["stage"], "architecture")
        for _ in range(3):
            self.assertEqual(self.request("/api/ai/cancel", {"job": second}), (200, {"ok": True}))
            self.assertEqual(self.request("/api/ai/cancel", {"job": first}), (200, {"ok": True}))
        record = self.ws.ai.jobs[second]
        record.thread.join(2)
        self.assertFalse(record.thread.is_alive())
        self.assertEqual(self.poll(second)["stage"], "cancelled")
        self.assertFalse(entered.is_set())  # the cancelled job never called the model
        stuck.set()
        self.ws.ai.jobs[first].thread.join(5)
        self.assertEqual(self.poll(first)["stage"], "cancelled")

    def test_brief_uses_the_selected_agent_plan_only_when_chosen(self):
        token = self.preview()
        local = self.ws.upload_previews[token]
        job = self.start()
        self.assertEqual(self.bind(job, token)[0], 200)
        self.assertEqual(self.wait_for(job, "done", "error")["stage"], "done")
        brief = {"source": "upload", "token": token, "prompt": "izometrik"}
        status, chosen = self.request("/api/flow/preview", dict(brief, variant="ai-1"))
        self.assertEqual(status, 200, chosen)
        self.assertEqual(chosen["plan"]["floors"][0]["items"][0]["kind"], "sofa")
        self.assertEqual(chosen["direction"]["variant"], "ai-1")
        self.assertTrue(chosen["direction"]["applied"])
        self.assertTrue(chosen["direction"]["recommended"])
        self.assertRegex(chosen["ticket"], r"^[0-9a-f]{48}$")
        status, default = self.request("/api/flow/preview", brief)
        self.assertEqual(status, 200, default)
        self.assertEqual(default["plan"]["floors"], json.loads(json.dumps(local.plan["floors"])))
        self.assertFalse(default["direction"]["applied"])
        status, body = self.request("/api/flow/preview", dict(brief, variant="ghost"))
        self.assertEqual(status, 400, body)
        # A brief never renders or applies anything by itself.
        self.assertEqual(self.ws.state()["revision"], self.rev)
        self.assertIsNone(self.ws.data["source"])


class ResultCheckTests(unittest.TestCase):
    def test_result_keeps_only_short_known_texts(self):
        direction = dict(report={}, plans={"ai-1": traced_plan()})
        result = dict(
            architect=" " + "a" * 900,
            design="b",
            critic="c",
            revision="d",
            variant="ai-1",
            secret="x",
            preview=None,
        )
        out = agent_jobs.checked_result(result, direction)
        self.assertEqual(set(out), {"architect", "design", "critic", "revision", "variant"})
        self.assertEqual(len(out["architect"]), agent_jobs.TEXT_LIMIT)
        with self.assertRaises(ValueError):
            agent_jobs.checked_result(dict(result, variant="ghost"), direction)
        with self.assertRaises(ValueError):
            agent_jobs.checked_result(dict(result, critic=None), direction)

    def test_direction_drops_nothing_silently_and_protects_bare(self):
        upload = types.SimpleNamespace(plan=traced_plan())
        with self.assertRaises(ValueError):
            agent_jobs.checked_direction(upload, dict(report={}, plans={"bare": traced_plan()}))
        with self.assertRaises(ValueError):
            agent_jobs.checked_direction(upload, dict(report={"x": float("nan")}, plans={}))
        with self.assertRaises(ValueError):
            agent_jobs.checked_direction(upload, {"report": {}})
        out = agent_jobs.checked_direction(upload, dict(report={}, plans={"baseline": traced_plan()}))
        self.assertEqual(out["plans"]["baseline"], upload.plan)


if __name__ == "__main__":
    unittest.main()
