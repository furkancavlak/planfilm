"""Studio director job: the model directs one flow ticket's scene in the background.

``planfilm.director`` and ``planfilm.providers`` are replaced by in-memory fakes; no
CLI, network or Blender runs.
"""

import copy
import json
import sys
import threading
import time
import types
import unittest
from http.client import HTTPConnection
from tempfile import TemporaryDirectory
from unittest.mock import patch

from planfilm.studio import agent_jobs, reuse
from planfilm.agents import creative
from planfilm.agents.contract import ROOT, read_plan
from planfilm.materials import looks
from planfilm.studio.server import UploadPreview, make_server

PNG = (
    "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgYAAAAAMA"
    "ASsJTYQAAAAASUVORK5CYII="
)
JPEG = "data:image/png;base64,/9j/4AAQSkZJRgABAQ=="


def two_floors():
    plan = read_plan(ROOT / "examples/avlu.json")
    upper = copy.deepcopy(plan["floors"][0])
    upper["name"] = "Üst kat"
    plan["floors"].append(upper)
    return plan


class FakeDirector:
    """Records every call. Tests steer it with ``gate``, ``edit`` and ``error``."""

    def __init__(self):
        self.module = types.ModuleType("planfilm.agents.director")
        self.module.run = self.run
        self.module.film_frames = self.film_frames
        self.made = []  # film_frames(exe, root, kind, quality) calls
        self.film = False  # the last review looks at film frames
        self.kinds = []  # what the frames callable's kind resolved to after round 1
        self.calls = []
        self.gate = threading.Event()
        self.gate.set()
        self.reviewing = threading.Event()
        self.edit = None  # callable(plan) -> None, mutates the director's plan
        self.error = None
        self.output = "interior"
        self.focus = dict(floor=0, room=1, name="Salon")
        self.look = {"floor": "walnut", "light": "dusk"}
        self.round_image = PNG

    def run(
        self, provider, plan, prompt, options, source, exe, root, cancel, progress, *,
        on_round=None, rounds=2, ask=None, frames=None,
    ):
        self.calls.append(
            dict(provider=provider, plan=copy.deepcopy(plan), prompt=prompt,
                 options=copy.deepcopy(options), source=source, exe=exe, root=root,
                 frames=frames)
        )
        progress("read")
        first = dict(n=1, stage="direct", text="Sıcak bir akşam salonu istendi. " * 40,
                     seen=[], applied=["Kanepe kaydırıldı."], dropped=[5, "x" * 900],
                     changes=[{"type": "move"}], image=self.round_image, error=None,
                     output=self.output)
        on_round(first)
        if frames is not None:
            self.kinds.append(frames.kind())
        progress("build")
        progress("draft")
        progress("review")
        self.reviewing.set()
        while not self.gate.wait(0.02):
            if cancel.is_set():
                raise ValueError("Yapay zekâ işlemi iptal edildi.")
        if cancel.is_set():
            raise ValueError("Yapay zekâ işlemi iptal edildi.")
        if self.error:
            raise self.error
        second = dict(n=2, stage="review", text="Kare dengeli.", seen=["Işık sıcak."],
                      applied=[], dropped=[], changes=[], image=PNG, error=None)
        if self.film:
            captions = [
                dict(label="Giriş turu · kare 1", seconds=0.04),
                "not a frame",
                dict(label="", seconds=1.0),
                dict(label="L" * 200, seconds=True),
                dict(label="Giriş turu · kare 3", seconds=float("nan")),
                dict(label="Giriş turu · kare 4", seconds=4),
                dict(label="Giriş turu · kare 5", seconds=-1),
                dict(label="Giriş turu · kare 6", seconds=6.5),
                dict(label="Giriş turu · kare 7", seconds=7.5),
            ]
            second.update(stage="film", frames=captions,
                          final=dict(image=PNG, frames=captions[:1] + [{"seconds": 2}]))
        on_round(second)
        progress("done")
        final = copy.deepcopy(plan)
        level = final["floors"][self.focus["floor"]]
        level["items"] = level["items"][1:]
        level["camera"] = dict(eye=[4.0, 4.0, 1.5], target=[2.0, 3.0, 1.2], lens=24)
        final["look"] = dict(self.look)
        if self.edit:
            self.edit(final)
        return dict(
            plan=final, output=self.output, focus=dict(self.focus), look=dict(self.look),
            style={"furnishing": final.get("furnishing", "avlu"), "environment": "avlu"},
            rounds=[first, second], calls=2, provider=provider, model="fake-model",
            summary="Yönetmen iki model isteği yaptı.",
            **({"film": True} if self.film else {}),
        )

    def film_frames(self, exe, root, kind, quality="draft"):
        self.made.append(dict(exe=exe, root=root, kind=kind, quality=quality))

        def frames(plan):
            raise AssertionError("the fake director never renders")

        frames.kind = kind
        return frames


class DirectorJobTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.director = FakeDirector()
        self.providers = types.ModuleType("planfilm.agents.providers")
        self.providers.MODELS = {
            "claude": "claude-opus-5-5", "codex": "gpt-6.3-astra", "fable": "claude-fable-5-2"
        }
        self.validated = []
        self.providers.validate = self.validated.append
        models = self.providers.MODELS
        self.providers.status = lambda: {k: dict(model=v) for k, v in models.items()}
        self.enterContext(
            patch.dict(
                sys.modules,
                {"planfilm.agents.director": self.director.module, "planfilm.agents.providers": self.providers},
            )
        )
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=None))
        self.server = self.enterContext(make_server(directory, 0))
        self.ws = self.server.workspace
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.stop_jobs)
        self.rev = self.ws.state()["revision"]

    def stop_jobs(self):
        self.director.gate.set()
        for job in list(self.ws.ai.directs.values()):
            job.cancel.set()
            if job.thread:
                job.thread.join(5)

    def request(self, url, body=None, *, revision=True, origin=True):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=8)
        headers = {}
        if revision:
            headers["If-Match"] = f'"{self.rev if revision is True else revision}"'
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{self.server.server_port}"
        if isinstance(body, dict):
            body = json.dumps(body)
        try:
            connection.request("GET" if body is None else "POST", url, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def ticket(self, **body):
        body = {"source": "example", "prompt": "Salonu akşam ışığında sinematik göster", **body}
        status, reply = self.request("/api/flow/preview", body)
        self.assertEqual(status, 200, reply)
        return reply["ticket"]

    def start(self, ticket, raw=b"", provider="claude", expect=202):
        status, reply = self.request(
            f"/api/ai/direct?provider={provider}&consent=1&ticket={ticket}", raw
        )
        self.assertEqual(status, expect, reply)
        if expect == 202:
            self.assertEqual(set(reply), {"job"})
            self.assertRegex(reply["job"], r"^[0-9a-f]{48}$")
            return reply["job"]
        return reply

    def poll(self, job, have=0):
        status, reply = self.request("/api/ai/direct/poll", {"job": job, "have": have})
        self.assertEqual(status, 200, reply)
        return reply

    def wait(self, job, stages=agent_jobs.FINAL):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            reply = self.poll(job)
            if reply["stage"] in stages:
                return reply
            time.sleep(0.02)
        self.fail("Director job did not reach " + ", ".join(stages))

    def settle(self, job):
        """Wait for the worker thread, which releases ``ws.busy`` on its way out."""
        self.ws.ai.directs[job].thread.join(5)
        self.assertFalse(self.ws.busy)
        self.assertEqual(self.ws.stage, "idle")

    # Tests ----------------------------------------------------------------------

    def test_happy_path_registers_the_directors_plan_as_a_new_ticket(self):
        original = self.ticket()
        expected_plan = copy.deepcopy(self.ws.flow.previews[original].result["plan"])
        self.director.gate.clear()
        job = self.start(original)
        self.assertTrue(self.director.reviewing.wait(5))
        live = self.poll(job)
        self.assertEqual(live["stage"], "review")
        self.assertEqual(live["message"], agent_jobs.DIRECT_MESSAGES["review"])
        self.assertEqual(
            (live["provider"], live["model"], live["calls"]), ("claude", "claude-opus-5-5", 2)
        )
        self.assertEqual(len(live["rounds"]), 1)
        self.assertEqual(live["rounds"][0]["image"], PNG)
        self.assertTrue(self.ws.busy)
        self.assertEqual(self.ws.stage, agent_jobs.DIRECT_STAGE)
        # Nothing else may render or preview while the director holds the workspace.
        busy = self.request("/api/flow/preview", {"source": "example", "prompt": "x"})
        self.assertEqual(busy[0], 400)
        self.director.gate.set()
        done = self.wait(job)
        self.assertEqual(done["stage"], "done", done)
        self.settle(job)

        call = self.director.calls[0]
        self.assertEqual(call["plan"], expected_plan)
        self.assertEqual(call["prompt"], "Salonu akşam ışığında sinematik göster")
        self.assertEqual(call["options"], {})
        self.assertIsNone(call["source"])
        self.assertIsNone(call["frames"])  # no Blender, no film frames
        self.assertEqual(self.director.made, [])
        self.assertIs(done["film"], False)
        self.assertEqual((first_round := done["rounds"][0])["frames"], [])
        self.assertIsNone(first_round["final"])
        self.assertEqual(call["root"], self.ws.root)
        self.assertEqual(self.validated, ["claude"])

        self.assertNotIn(original, self.ws.flow.previews)
        ticket = done["ticket"]
        self.assertEqual(done["preview"]["ticket"], ticket)
        entry = self.ws.flow.previews[ticket]
        plan = entry.result["plan"]
        self.assertEqual(plan["look"], {"floor": "walnut", "light": "dusk"})
        before = len(expected_plan["floors"][0]["items"])
        self.assertEqual(len(plan["floors"][0]["items"]), before - 1)
        self.assertEqual(plan["floors"][0]["camera"]["eye"], [4.0, 4.0, 1.5])  # brief kept it
        self.assertEqual(done["preview"]["plan"], plan)
        settings = done["preview"]["settings"]
        chosen = settings["kind"], settings["floor"], settings["room"]
        self.assertEqual(chosen, ("interior", 0, "Salon"))
        self.assertEqual(settings["look"], {"floor": "walnut", "light": "dusk"})
        self.assertEqual(settings["quality"], "cinema")  # "sinematik" survives the empty prompt
        self.assertEqual(entry.request["prompt"], "Salonu akşam ışığında sinematik göster")
        self.assertEqual(done["summary"], "Yönetmen iki model isteği yaptı.")
        self.assertEqual(done["focus"], {"floor": 0, "room": 1, "name": "Salon"})
        self.assertEqual(done["look"], {"floor": "walnut", "light": "dusk"})
        self.assertEqual(done["output"], "interior")
        self.assertEqual(done["calls"], 2)
        # Round texts are cut, non-strings dropped, private fields never sent.
        first = done["rounds"][0]
        self.assertEqual(
            set(first),
            {
                "n", "stage", "text", "seen", "applied", "dropped", "error", "image",
                "frames", "final",
            },
        )
        self.assertLessEqual(len(first["text"]), agent_jobs.ROUND_TEXT)
        self.assertEqual(len(first["dropped"]), 1)
        self.assertLessEqual(len(first["dropped"][0]), agent_jobs.ROUND_LINE)

        # The new ticket is an ordinary flow ticket.
        status, state = self.request(f"/api/flow/finish?ticket={ticket}&edit=1", b"{}")
        self.assertEqual(status, 200, state)
        self.assertEqual(self.ws.data["plan"], plan)
        # The consumed ticket cannot start a second director.
        self.rev = state["revision"]
        self.start(original, expect=400)

    def test_directors_kind_and_floor_unless_the_user_chose_them(self):
        self.director.output = "clip"
        self.director.focus = dict(floor=1, room=1, name="Salon")
        job = self.start(self.ticket(source="json", plan=two_floors(), prompt="Salonu göster"))
        done = self.wait(job)
        settings = done["preview"]["settings"]
        chosen = settings["kind"], settings["floor"], settings["view"]
        self.assertEqual(chosen, ("clip", 1, "interior"))
        self.assertEqual(done["preview"]["plan"]["floors"][1]["camera"]["lens"], 24)

        options = {"kind": "interior", "floor": 0}
        job = self.start(self.ticket(source="json", plan=two_floors(), options=options))
        done = self.wait(job)
        self.assertEqual(self.director.calls[-1]["options"], options)
        settings = done["preview"]["settings"]
        self.assertEqual((settings["kind"], settings["floor"]), ("interior", 0))

        self.director.output = None
        self.director.focus = dict(floor=0, room=None, name=None)
        job = self.start(self.ticket(prompt="Üstten görünüm"))
        self.assertEqual(self.wait(job)["preview"]["settings"]["kind"], "top")

    def test_explicit_user_kind_beats_the_director(self):
        job = self.start(self.ticket(options={"kind": "top"}))
        done = self.wait(job)
        self.assertEqual(done["stage"], "done", done)
        self.assertEqual(done["preview"]["settings"]["kind"], "top")
        self.assertEqual(done["preview"]["settings"]["quality"], "final")
        self.assertEqual(done["output"], "interior")  # reported, not applied

    def test_architecture_change_is_refused_and_the_ticket_survives(self):
        for edit in (
            lambda plan: plan["floors"][0]["walls"].pop(),
            lambda plan: plan["floors"][0]["rooms"][0].update(name="Başka"),
            lambda plan: plan["tour"].update(entry=0) or plan.update(name="Yeni ad"),
            lambda plan: plan["floors"].append(copy.deepcopy(plan["floors"][0])),
        ):
            with self.subTest():
                self.director.edit = edit
                original = self.ticket()
                job = self.start(original)
                failed = self.wait(job)
                self.assertEqual(failed["stage"], "error")
                self.assertIn(agent_jobs.DIRECT_LOCAL, failed["message"])
                self.assertNotIn("ticket", failed)
                self.assertEqual(len(failed["rounds"]), 2)
                self.settle(job)
                self.assertIn(original, self.ws.flow.previews)
        status, _ = self.request(f"/api/flow/finish?ticket={original}&edit=1", b"{}")
        self.assertEqual(status, 200)

    def test_director_error_and_provider_failure_keep_the_ticket(self):
        self.director.error = ValueError("Model yanıtı okunamadı.")
        original = self.ticket()
        job = self.start(original)
        failed = self.wait(job)
        self.assertEqual(failed["stage"], "error")
        self.assertTrue(failed["message"].startswith("Model yanıtı okunamadı."))
        self.settle(job)
        self.assertIn(original, self.ws.flow.previews)

        self.director.error = None

        def refuse(provider):
            raise ValueError("Claude Code oturumu kapalı.")

        self.providers.validate = refuse
        job = self.start(original)
        failed = self.wait(job)
        self.assertEqual(failed["stage"], "error")
        self.assertIn("oturumu kapalı", failed["message"])
        self.assertEqual(failed["rounds"], [])
        self.assertFalse(self.director.calls[1:])
        self.settle(job)
        self.assertIn(original, self.ws.flow.previews)

        self.director.error = RuntimeError("secret local path")
        self.providers.validate = lambda provider: None
        with patch("planfilm.studio.agent_jobs.traceback.print_exc") as logged:
            job = self.start(original)
            failed = self.wait(job)
        logged.assert_called_once()
        self.assertNotIn("secret", failed["message"])
        self.settle(job)

    def test_stale_revision(self):
        original = self.ticket()
        status, reply = self.request(
            f"/api/ai/direct?provider=claude&consent=1&ticket={original}", b"", revision="0" * 64
        )
        self.assertEqual(status, 412, reply)
        # The plan changes under a running job: the job stops and keeps nothing.
        self.director.gate.clear()
        job = self.start(original)
        self.assertTrue(self.director.reviewing.wait(5))
        with self.ws.lock:
            self.ws.data["plan"]["name"] = "Başka sekmede düzenlendi"
        self.director.gate.set()
        failed = self.wait(job)
        self.assertEqual(failed["stage"], "error")
        self.assertEqual(failed["message"], agent_jobs.DIRECT_STALE)
        self.settle(job)
        self.assertIn(original, self.ws.flow.previews)
        self.assertEqual(len(self.ws.flow.previews), 1)

    def test_cancel(self):
        original = self.ticket()
        self.director.gate.clear()
        job = self.start(original)
        self.assertTrue(self.director.reviewing.wait(5))
        self.assertEqual(self.request("/api/ai/direct/cancel", {"job": job}), (200, {"ok": True}))
        stopped = self.poll(job)
        self.assertEqual(stopped["stage"], "cancelled")
        self.assertEqual(stopped["message"], agent_jobs.DIRECT_MESSAGES["cancelled"])
        self.settle(job)
        self.assertEqual(self.poll(job)["stage"], "cancelled")
        self.assertIn(original, self.ws.flow.previews)
        self.assertEqual(self.request("/api/ai/direct/cancel", {"job": "x"})[0], 400)

    def test_a_new_director_supersedes_the_running_one(self):
        original = self.ticket()
        self.director.gate.clear()
        first = self.start(original)
        self.assertTrue(self.director.reviewing.wait(5))
        second = self.start(original, provider="fable")
        self.assertEqual(self.poll(first)["stage"], "cancelled")
        self.director.gate.set()
        done = self.wait(second)
        self.assertEqual(done["stage"], "done", done)
        self.assertEqual((done["provider"], done["model"]), ("fable", "claude-fable-5-2"))
        self.settle(second)

    def test_upload_tickets_need_the_same_drawing_bytes(self):
        raw = b"\x89PNG\r\n\x1a\n" + b"drawing"
        plan = read_plan(ROOT / "examples/avlu.json")
        self.ws.upload_previews["t" * 48] = UploadPreview(
            self.rev, None, reuse.source_key(raw), ".png", 12, 12, plan, plan, [], [],
            float("inf"),
        )
        original = self.ticket(source="upload", token="t" * 48)
        self.start(original, raw=b"", expect=400)
        self.assertIn("farklı", self.start(original, raw=b"other bytes", expect=400)["error"])
        self.assertEqual(self.director.calls, [])
        job = self.start(original, raw=raw)
        done = self.wait(job)
        self.assertEqual(done["stage"], "done", done)
        self.assertEqual(self.director.calls[0]["source"], raw)
        entry = self.ws.flow.previews[done["ticket"]]
        self.assertEqual((entry.origin, entry.upload.sha256), ("upload", reuse.source_key(raw)))
        self.assertIsNone(entry.alternative)
        # Non-upload tickets never carry a drawing.
        self.start(self.ticket(), raw=raw, expect=400)

    def test_have_trims_round_images(self):
        self.director.round_image = JPEG  # not a PNG: never forwarded
        job = self.start(self.ticket())
        self.wait(job)
        rounds = self.poll(job, have=0)["rounds"]
        self.assertEqual([r["image"] for r in rounds], [None, PNG])
        self.director.round_image = PNG
        job = self.start(self.ticket())
        self.wait(job)
        self.assertEqual([r["image"] for r in self.poll(job, have=0)["rounds"]], [PNG, PNG])
        self.assertEqual([r["image"] for r in self.poll(job, have=1)["rounds"]], [None, PNG])
        self.assertEqual([r["image"] for r in self.poll(job, have=2)["rounds"]], [None, None])
        self.assertEqual([r["n"] for r in self.poll(job, have=2)["rounds"]], [1, 2])
        for have in (-1, "1", True, 1.5):
            status, _ = self.request("/api/ai/direct/poll", {"job": job, "have": have})
            self.assertEqual(status, 400, have)
        self.assertEqual(self.request("/api/ai/direct/poll", {"job": job})[0], 200)
        self.assertEqual(
            self.request("/api/ai/direct/poll", {"job": job}, revision="0" * 64)[0], 412
        )

    def test_start_guards(self):
        ticket = self.ticket()
        url = f"/api/ai/direct?provider=claude&consent=1&ticket={ticket}"
        self.assertEqual(self.request(url, b"", origin=False)[0], 403)
        self.assertEqual(self.request(url, b"", revision=False)[0], 400)
        self.assertEqual(self.request(url.replace("&consent=1", ""), b"")[0], 400)
        self.assertEqual(self.request(url.replace("claude", "other"), b"")[0], 400)
        self.assertEqual(self.request(url + "&provider=codex", b"")[0], 400)
        self.assertEqual(self.request(url.replace(ticket, "f" * 48), b"")[0], 400)
        self.assertEqual(self.request(url.replace(ticket, "../x"), b"")[0], 400)
        self.ws.busy, self.ws.stage = True, "render"
        self.assertEqual(self.request(url, b"")[0], 400)
        self.ws.busy, self.ws.stage = False, "idle"
        self.assertEqual(self.director.calls, [])
        self.assertFalse(self.ws.ai.directs)

    def test_three_providers_are_accepted(self):
        self.assertEqual(agent_jobs.PROVIDERS, ("claude", "codex", "fable"))
        self.assertEqual(creative._provider("fable"), ("Claude Code", "claude-fable-5-2"))
        for provider in agent_jobs.PROVIDERS:
            with self.subTest(provider=provider):
                job = self.start(self.ticket(), provider=provider)
                done = self.wait(job)
                self.assertEqual(done["stage"], "done", done)
                self.assertEqual(done["provider"], provider)
                self.assertEqual(done["model"], self.providers.MODELS[provider])
                self.settle(job)
        self.assertEqual(self.validated, list(agent_jobs.PROVIDERS))
        status, reply = self.request("/api/ai/status")
        self.assertEqual((status, set(reply)), (200, {"claude", "codex", "fable"}))

    def test_film_round_passes_through_with_frames_and_final(self):
        self.ws.exe = "blender-fake"
        self.director.film = True
        self.director.output = "tour"
        job = self.start(self.ticket(prompt="Evi sinematik gezdir"))
        done = self.wait(job)
        self.assertEqual(done["stage"], "done", done)
        self.assertIs(done["film"], True)
        made = self.director.made[0]
        self.assertEqual((made["exe"], made["root"]), ("blender-fake", self.ws.root))
        self.assertEqual(made["quality"], "final")  # the ticket matched "sinematik" for a tour
        self.assertEqual(self.director.kinds, ["tour"])  # the director's round-1 output
        self.assertIs(self.director.calls[0]["frames"].kind, made["kind"])
        film = done["rounds"][1]
        self.assertEqual(film["stage"], "film")
        self.assertEqual(film["image"], PNG)
        self.assertEqual(
            film["frames"],
            [
                {"label": "Giriş turu · kare 1", "seconds": 0.04},
                {"label": "L" * agent_jobs.FRAME_LABEL, "seconds": None},
                {"label": "Giriş turu · kare 3", "seconds": None},
                {"label": "Giriş turu · kare 4", "seconds": 4},
            ],
        )
        self.assertEqual(
            film["final"],
            {"image": PNG, "frames": [{"label": "Giriş turu · kare 1", "seconds": 0.04}]},
        )
        trimmed = self.poll(job, have=2)["rounds"][1]
        self.assertIsNone(trimmed["image"])
        self.assertEqual(trimmed["final"], {"image": None, "frames": film["final"]["frames"]})
        self.assertEqual(self.poll(job, have=1)["rounds"][1]["final"]["image"], PNG)
        self.assertEqual(done["preview"]["settings"]["kind"], "tour")

        # The user's kind wins for the frames too, and the prompt decides without either.
        self.director.output = None
        job = self.start(self.ticket(options={"kind": "orbit"}))
        self.wait(job)
        self.assertEqual(self.director.kinds[-1], "orbit")
        self.assertEqual(self.director.made[-1]["quality"], "final")
        job = self.start(self.ticket(prompt="Evi gezdir"))
        self.wait(job)
        self.assertEqual(self.director.kinds[-1], "walk")

    def test_film_render_is_named_in_the_progress_message(self):
        self.ws.exe = "blender-fake"
        self.director.gate.clear()
        job = self.start(self.ticket())
        self.assertTrue(self.director.reviewing.wait(5))
        record = self.ws.ai.directs[job]
        progress = self.ws.ai._direct_progress(record)
        progress("draft")  # right after "review": the film frames
        self.assertEqual(self.poll(job)["message"], agent_jobs.DIRECT_MESSAGES["film"])
        progress("fix")
        progress("draft")
        self.assertEqual(self.poll(job)["message"], agent_jobs.DIRECT_MESSAGES["film_fix"])
        self.assertEqual(self.poll(job)["stage"], "draft")
        progress("build")
        progress("draft")  # an ordinary room draft
        self.assertEqual(self.poll(job)["message"], agent_jobs.DIRECT_MESSAGES["draft"])
        self.director.gate.set()
        self.assertEqual(self.wait(job)["stage"], "done")

    def test_catalogue_offers_looks_and_swatches(self):
        status, catalog = self.request("/api/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(catalog["look"], looks.catalog())
        swatches = catalog["lookSwatches"]
        self.assertEqual(set(swatches["floor"]), set(looks.FLOORS))
        self.assertEqual(set(swatches["walls"]), set(looks.WALLS))
        for tones in swatches["floor"].values():
            self.assertEqual(len(tones), 4)
            self.assertTrue(all(t.startswith("#") and len(t) == 7 for t in tones))
        self.assertTrue(all(t.startswith("#") and len(t) == 7 for t in swatches["walls"].values()))

    def test_local_preview_writes_the_users_look(self):
        status, preview = self.request(
            "/api/flow/preview",
            {
                "source": "example",
                "prompt": "Gece salonu göster",
                "options": {"look": {"light": "night", "walls": "sage"}},
            },
        )
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["plan"]["look"], {"light": "night", "walls": "sage"})
        self.assertEqual(preview["settings"]["look"], {"light": "night", "walls": "sage"})
        self.assertFalse(any("Özel ışık" in w for w in preview["warnings"]))
        status, reply = self.request(
            "/api/flow/preview",
            {"source": "example", "prompt": "Salon", "options": {"look": {"light": "moon"}}},
        )
        self.assertEqual(status, 400, reply)
        status, reply = self.request(
            "/api/flow/suggest", {"prompt": "Salon", "options": {"look": {"floor": "oak"}}}
        )
        self.assertEqual(status, 200, reply)
        self.assertEqual(
            self.request(
                "/api/flow/suggest", {"prompt": "Salon", "options": {"look": {"floor": 3}}}
            )[0],
            400,
        )

    def test_catalogue_offers_facade_swatches_and_the_opening(self):
        status, catalog = self.request("/api/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(catalog["look"]["facade"]["ege"]["label"], "Ege taş ev")
        self.assertEqual(set(catalog["lookSwatches"]["facade"]), set(looks.FACADES))
        for tones in catalog["lookSwatches"]["facade"].values():
            self.assertEqual(len(tones), 3)
        opening = catalog["opening"]
        self.assertEqual(opening["films"], ["edit", "explore", "showcase", "walk"])
        self.assertEqual(opening["builds"]["staged"]["label"], "Kademeli inşa")
        self.assertEqual(opening["cameras"]["overhead"]["label"], "Kuşbakışı")

    def test_local_preview_carries_facade_and_opening(self):
        options = {"kind": "walk", "look": {"facade": "bodrum"},
                   "opening": {"build": "staged", "camera": "entrance"}}
        status, preview = self.request(
            "/api/flow/preview", {"source": "example", "prompt": "", "options": options}
        )
        self.assertEqual(status, 200, preview)
        self.assertEqual(preview["plan"]["look"], {"facade": "bodrum"})
        self.assertEqual(preview["plan"]["opening"], {"build": "staged", "camera": "entrance"})
        self.assertEqual(preview["settings"]["opening"], preview["plan"]["opening"])
        # A still ignores the opening; an invalid one is refused.
        still = dict(options, kind="iso")
        status, preview = self.request(
            "/api/flow/preview", {"source": "example", "prompt": "", "options": still}
        )
        self.assertEqual(status, 200, preview)
        self.assertNotIn("opening", preview["plan"])
        self.assertIsNone(preview["settings"]["opening"])
        bad = dict(options, opening={"build": "classic", "camera": "corner"})
        status, reply = self.request(
            "/api/flow/preview", {"source": "example", "prompt": "", "options": bad}
        )
        self.assertEqual(status, 400, reply)

    def test_directors_opening_is_accepted_and_reported(self):
        self.director.output = "showcase"
        self.director.edit = lambda plan: plan.update(opening={"build": "staged", "camera": "corner"})
        job = self.start(self.ticket(prompt="İnşaat aşamalarını göster"))
        done = self.wait(job)
        self.assertEqual(done["stage"], "done", done)
        self.assertEqual(done["preview"]["plan"]["opening"], {"build": "staged", "camera": "corner"})
        self.assertEqual(done["opening"], {"build": "staged", "camera": "corner"})
        self.assertEqual(done["preview"]["settings"]["kind"], "showcase")
        # The user's own opening reaches the director and the final preview.
        self.director.edit = None
        options = {"kind": "walk", "opening": "staged"}
        job = self.start(self.ticket(prompt="Gezdir", options=options))
        done = self.wait(job)
        self.assertEqual(self.director.calls[-1]["options"], options)
        self.assertEqual(self.director.calls[-1]["plan"]["opening"], "staged")
        self.assertEqual(done["preview"]["plan"]["opening"], "staged")
        self.assertEqual(done["opening"], "staged")

    def test_pack_reaches_catalog_preview_and_director(self):
        status, catalog = self.request("/api/catalog")
        self.assertEqual(status, 200)
        self.assertEqual(catalog["pack"]["klasik"]["label"], "Klasik takım")
        self.assertIn(catalog["pack"]["klasik"]["downloaded"], (True, False))
        status, preview = self.request(
            "/api/flow/preview",
            {"source": "example", "prompt": "", "options": {"kind": "iso", "pack": "klasik"}},
        )
        self.assertEqual(status, 200, preview)
        self.assertEqual((preview["plan"]["pack"], preview["settings"]["pack"]), ("klasik",) * 2)
        status, reply = self.request(
            "/api/flow/preview",
            {"source": "example", "prompt": "", "options": {"kind": "iso", "pack": "barok"}},
        )
        self.assertEqual(status, 400, reply)
        self.director.edit = lambda plan: plan.update(pack="akdeniz")
        job = self.start(self.ticket())
        done = self.wait(job)
        self.assertEqual(done["stage"], "done", done)
        self.assertEqual(done["preview"]["plan"]["pack"], "akdeniz")
        self.assertEqual(done["pack"], "akdeniz")

    def test_opening_is_not_an_architecture_change(self):
        plan = read_plan(ROOT / "examples/avlu.json")
        self.assertTrue(agent_jobs.same_architecture(plan, dict(plan, opening="staged")))
        self.assertTrue(agent_jobs.same_architecture(plan, dict(plan, pack="klasik")))
        self.assertFalse(agent_jobs.same_architecture(plan, dict(plan, name="Başka")))


if __name__ == "__main__":
    unittest.main()
