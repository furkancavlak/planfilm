"""Tour preflight, routing and artifact isolation through the local HTTP service."""

import json
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from planfilm.agents import digest, read_plan
from planfilm.studio import EXAMPLE, Workspace, make_server


class StudioTourTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("planfilm.studio.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.find_blender", return_value=Path("fake")))
        self.tour = self.enterContext(patch("planfilm.studio.render_tour"))
        self.render = self.enterContext(patch("planfilm.studio.render"))
        self.server = self.enterContext(make_server(root, 0))
        self.ws = self.server.workspace
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.plan = read_plan(EXAMPLE)
        self.body = dict(plan=self.plan, floor=0, view="interior", quality="draft", tour=True)

    def request(self, url, body=None, **headers):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            if body is None:
                conn.request("GET", url, headers=headers)
            else:
                conn.request("POST", url, json.dumps(body), headers=headers)
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

    def submit(self, **options):
        status, response = self.request("/api/motion", dict(self.body, **options))
        self.assertEqual(status, 202, response)
        deadline = time.monotonic() + 4
        while self.ws.busy and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.ws.busy)
        self.assertEqual(self.ws.stage, "idle")
        return json.loads(self.request("/api/state")[1])

    def test_preflight_rejects_bad_options_and_paths_before_saving(self):
        second = dict(self.plan, floors=self.plan["floors"] * 2)
        bad_path = dict(self.plan, tour=dict(self.plan["tour"], entry=0))
        invalid = dict(self.plan, tour=dict(self.plan["tour"], target=[False, 1, 1]))
        for options in (
            dict(tour=1),
            dict(tour="true"),
            dict(tour=None),
            dict(exterior=1),
            dict(exterior=0),
            dict(exterior="true"),
            dict(exterior=None),
            dict(exterior=True, tour=False),
            dict(exterior=True, assembly=True),
            dict(exterior=True, plan=second, floor=1),
            dict(exterior=True, view="iso"),
            dict(exterior=True, quality="cinema"),
            dict(exterior=True, plan=bad_path),
            dict(assembly=True),
            dict(assembly=0),
            dict(floor=False),
            dict(plan=second, floor=1),
            dict(view="iso"),
            dict(quality="cinema"),
            dict(plan=bad_path),
            dict(plan=invalid),
        ):
            with self.subTest(options=options):
                self.assertEqual(self.request("/api/motion", dict(self.body, **options))[0], 400)
        self.assertEqual(self.request("/api/render", self.body)[0], 400)
        outside = dict(self.body, exterior=True, plan=dict(self.plan, name="Changed"))
        self.assertEqual(self.request("/api/render", outside)[0], 400)
        del outside["tour"]
        self.assertEqual(self.request("/api/motion", outside)[0], 400)
        self.assertFalse(self.ws.busy)
        self.assertFalse(self.ws.state_file.exists())
        self.assertEqual(self.ws.data["plan"], self.plan)
        self.tour.assert_not_called()
        self.render.assert_not_called()

    def test_exterior_and_indoor_movies_remain_independent(self):
        shared = dict(floor=0, view="interior", revision=digest(self.plan), movie=True)
        # A previous version saved tours without an exterior flag.
        self.ws.data["outputs"] = [
            dict(shared, file="legacy", quality="final", tour=True),
            dict(shared, file="camera", quality="final"),
        ]

        def make_tour(plan, folder, quality, *, blender, onstage, exterior=False):
            name = ("garden" if exterior else "home") + f"-{quality}.mp4"
            (folder / name).write_bytes(b"0123456789")
            return dict(
                file=name, quality=quality, revision=digest(plan), frames=120 if exterior else 360
            )

        self.tour.side_effect = make_tour
        state = self.submit(exterior=True)
        self.assertIsNone(state["error"])
        self.assertIs(self.tour.call_args.kwargs["exterior"], True)
        self.render.assert_not_called()
        (first,) = state["outputs"]
        self.assertEqual(first["exterior"], "/files/garden-draft.mp4")
        self.assertEqual(first["exteriorQuality"], "draft")
        self.assertEqual(first["tour"], "/files/legacy.mp4")
        self.assertEqual(first["tourQuality"], "final")
        self.assertEqual(first["movie"], "/files/camera.mp4")
        self.assertEqual(self.request(first["exterior"], Range="bytes=2-5"), (206, b"2345"))
        (self.ws.root / "garden-draft.blend").write_bytes(b"unrelated")
        self.assertEqual(self.request("/files/garden-draft.blend")[0], 404)

        (full,) = self.submit(exterior=False)["outputs"]
        self.assertNotIn("exterior", self.tour.call_args.kwargs)
        self.assertEqual(full["tour"], "/files/home-draft.mp4")
        self.assertEqual(full["exterior"], first["exterior"])
        self.assertEqual(len(self.ws.data["outputs"]), 3)
        self.render.return_value = dict(shared, file="new", quality="draft")
        (clip,) = self.submit(tour=False)["outputs"]
        self.assertEqual(clip["movie"], "/files/new.mp4")
        self.assertEqual(clip["exterior"], first["exterior"])
        self.assertEqual(clip["tour"], full["tour"])
        (final,) = self.submit(exterior=True, quality="final")["outputs"]
        self.assertEqual(final["exteriorQuality"], "final")
        self.assertEqual(final["exterior"], "/files/garden-final.mp4")
        self.assertEqual(final["tour"], full["tour"])
        self.assertEqual(final["movie"], clip["movie"])
        self.assertEqual(self.request(first["exterior"])[0], 404)
        self.assertEqual(Workspace(self.ws.root).state()["outputs"], [final])
        self.tour.side_effect = ValueError("Bad preview")
        self.assertEqual(self.submit(exterior=True)["outputs"], [final])
        self.ws.save(dict(self.plan, name="Changed"))
        self.assertEqual(self.request(final["exterior"])[0], 404)

    def test_tour_and_ordinary_media_survive_independent_rerenders(self):
        shared = dict(floor=0, view="interior", revision=digest(self.plan))
        self.ws.data["outputs"] = [
            dict(shared, file="room", quality="cinema"),
            dict(shared, file="camera", movie=True, quality="final"),
            dict(shared, file="build", view="iso", movie=True, assembly=True, quality="final"),
        ]

        def make_tour(plan, folder, quality, *, blender, onstage):
            self.assertEqual((plan, folder, blender), (self.plan, self.ws.root, self.ws.exe))
            onstage("qa")
            self.assertEqual(self.ws.stage, "qa")
            name = f"kat-1-tour-{quality}.mp4"
            (folder / name).write_bytes(b"0123456789")
            return dict(file=name, quality=quality, revision=digest(plan), frames=360, fps=24)

        self.tour.side_effect = make_tour
        state = self.submit()
        self.assertIsNone(state["error"])
        self.render.assert_not_called()
        room, iso = state["outputs"]
        self.assertEqual(room["tour"], "/files/kat-1-tour-draft.mp4")
        self.assertEqual(room["tourQuality"], "draft")
        self.assertEqual(room["movie"], "/files/camera.mp4")
        self.assertEqual(room["motionBlend"], "/files/camera.blend")
        self.assertEqual(room["stillQuality"], "cinema")
        self.assertEqual(iso["assembly"], "/files/build.mp4")
        self.assertEqual(self.request(room["tour"], Range="bytes=2-5"), (206, b"2345"))
        (self.ws.root / "kat-1-tour-draft.blend").write_bytes(b"unrelated")
        self.assertEqual(self.request("/files/kat-1-tour-draft.blend")[0], 404)
        self.render.return_value = dict(shared, file="new", quality="draft", movie=True)
        updated = self.submit(tour=False)["outputs"][0]
        self.assertEqual(updated["tour"], room["tour"])
        self.assertEqual(updated["movie"], "/files/new.mp4")
        final = self.submit(quality="final")["outputs"][0]
        self.assertEqual(final["tourQuality"], "final")
        self.assertEqual(final["clipQuality"], "draft")
        self.assertEqual(self.request(room["tour"])[0], 404)
        self.assertEqual(Workspace(self.ws.root).state()["outputs"][0], final)
        self.tour.side_effect = ValueError("Invalid clip")
        failed = self.submit()
        self.assertEqual(failed["error"], "Invalid clip")
        self.assertEqual(failed["outputs"][0], final)
        self.ws.save(dict(self.plan, name="Changed"))
        self.assertEqual(self.request(final["tour"])[0], 404)
