"""Studio review, catalogue and single-use approval over real loopback HTTP."""

import json
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from planfilm import film_style
from planfilm.agents.contract import validate
from planfilm.studio.server import make_server


class StudioChoicesTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=Path("blender")))
        server = self.enterContext(make_server(folder, 0))
        self.ws = server.workspace
        self.rev = self.ws.state()["revision"]
        self.port = server.server_port
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.shutdown)

    def request(self, path, body=None, *, status=200, rev=True, origin=True):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        headers = {}
        if rev:
            headers["If-Match"] = f'"{self.rev}"'
        if origin:
            headers["Origin"] = f"http://127.0.0.1:{self.port}"
        try:
            if body is None:
                conn.request("GET", path, headers=headers)
            else:
                conn.request("POST", path, json.dumps(body), headers)
            reply = conn.getresponse()
            data = reply.read()
            self.assertEqual(reply.status, status, data[:150])
            return (
                data if reply.getheader("Content-Type").startswith("image/") else json.loads(data)
            )
        finally:
            conn.close()

    def test_catalogue_matches_packaged_images_and_validated_keys(self):
        catalog = self.request("/api/catalog")
        self.assertEqual(
            set(catalog),
            {
                "groups", "environment", "furnishing", "look", "lookSwatches", "opening", "pack",
                "film", "garden", "previews",
            },
        )
        for name, options in catalog.items():
            # Covered in test_director_job and test_flow.
            if name in ("look", "lookSwatches", "opening", "pack", "film", "garden", "previews"):
                continue
            self.assertEqual(len(options), 10)
            if name == "groups":
                continue
            for key, item in options.items():
                self.assertEqual(len(item["colors"]), 3)
                validate({**self.ws.data["plan"], name: key})
                data = self.request(f"/catalog/{name}-{key}.webp")
                self.assertEqual(data[8:12], b"WEBP")
            for invalid in (None, {}, 1, "../../local", "unknown"):
                with self.assertRaises(ValueError):
                    validate({**self.ws.data["plan"], name: invalid})
        self.request("/catalog/../local/session.json", status=404)

    def test_wizard_sample_photos_are_served_from_a_closed_list(self):
        import sys

        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
        from render_wizard_previews import OUT, jobs

        names = self.request("/api/catalog")["previews"]
        planned = [name for name, *_ in jobs()] + [f"film-{k}" for k in film_style.PRESETS]
        # Every answer of the wizard has its photo; nothing outside the render matrix is listed.
        self.assertEqual(sorted(planned), names)
        manifest = json.loads((OUT / "manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(manifest), names)
        self.assertLess(sum((OUT / (n + ".webp")).stat().st_size for n in names), 8 * 1024 * 1024)
        # Every garden of the Çevre step also exists with the pool ("Havuz ekle").
        gardens = [n for n in names if n.startswith("env-") and not n.endswith("-pool")]
        self.assertEqual(sorted(n + "-pool" for n in gardens), [n for n in names if n.endswith("-pool")])
        self.assertEqual(self.request("/catalog/preview/room-walnut-sage.webp")[8:12], b"WEBP")
        for bad in ("manifest.json", "room-teak-sage.webp", "../flow.html", "../model-avlu.webp", "pack-base.webp"):
            self.request("/catalog/preview/" + bad, status=404)

    def test_visual_picker_cards_are_distinct_decodable_renders(self):
        from io import BytesIO

        from PIL import Image

        from tools.render_scene_cards import cards

        rendered = list(cards(self.ws.data["plan"]))
        self.assertEqual(len(rendered), 40)
        samples = set()
        for name, scene, cinema in rendered:
            self.assertTrue(name.endswith("-" + scene["furnishing"]))
            self.assertEqual(cinema, not name.startswith("light-day-"))
            raw = self.request("/catalog/" + name + ".webp")
            with Image.open(BytesIO(raw)) as frame:
                frame.load()
                self.assertEqual(frame.size, (864, 540))
                self.assertGreater(len(set(frame.convert("L").resize((24, 24)).tobytes())), 24)
            samples.add(raw)
        self.assertEqual(len(samples), 40)
        self.request("/catalog/detail-fake.webp", status=404)

    def test_live_picker_is_read_only(self):
        payload = dict(prompt="Sinematik salon, Japandi", defaults={"environment": "ege"})
        choice = self.request("/api/flow/suggest", payload)
        self.assertEqual(
            choice,
            dict(
                kind="interior",
                quality="cinema",
                furnishing="japandi",
                environment="ege",
                gardenActive=True,
            ),
        )
        self.assertEqual(self.rev, self.ws.state()["revision"])
        self.assertFalse(self.ws.state_file.exists())
        self.assertFalse(self.ws.flow.previews)
        self.assertFalse(self.ws.busy)
        for invalid in (
            {"prompt": 12},
            {"options": {"furnishing": "unknown"}},
            {"defaults": {"environment": "bad"}},
        ):
            self.request("/api/flow/suggest", invalid, status=400)

    def test_previews_are_read_only_and_protected_by_revision(self):
        before = self.ws.state()
        route = dict(entry=4, points=[[7.95, 6.45], [6.42, 6.45]])
        self.request("/api/route", route, rev=False, status=400)
        preview = self.request("/api/route", route)
        self.assertEqual(preview["parent"], self.rev)
        self.assertEqual(preview["events"][-1]["end"], preview["frames"])
        self.assertEqual(self.ws.state(), before)
        self.assertFalse(self.ws.state_file.exists())
        empty = dict(before["plan"])
        empty.pop("tour")
        empty["floors"] = [dict(empty["floors"][0], items=[])]
        result = self.request("/api/plan", empty)
        self.request("/api/route", route, status=412)
        self.request("/api/plan", preview["proposal"], status=412)
        self.rev = result["revision"]
        proposal = self.request("/api/room", dict(room=1, floor=0, group="salon"))
        self.assertEqual(proposal["parent"], self.rev)
        self.assertTrue(proposal["proposal"]["floors"][0]["items"])
        self.assertFalse(self.ws.state()["plan"]["floors"][0]["items"])
        self.assertEqual(self.ws.state()["revision"], self.rev)

    def test_walk_status_is_invalidated_after_geometry_changes(self):
        state = self.ws.state()
        self.assertIsNone(state["walkIssue"])
        plan = state["plan"]
        invalid = dict(plan, tour=dict(plan["tour"], walk=[]))
        state = self.request("/api/plan", invalid)
        self.assertIn(state["walkIssue"], state["review"])
        self.assertIsNone(state["routeIssue"])
        self.rev = state["revision"]
        self.assertIsNone(self.request("/api/plan", plan)["walkIssue"])

    def test_agent_cannot_authorize_itself_and_access_stops_on_upload(self):
        self.request("/api/connection", dict(action="enable"), origin=False, status=403)
        self.request("/api/connection", dict(action="enable"))
        self.request("/api/connection", dict(action="approve"))
        self.assertTrue(self.request("/api/agent")["approved"])
        self.request("/api/agent/render", dict(kind="still", plan={}), status=400)
        edited = dict(self.ws.state()["plan"], environment="koru")
        state = self.request("/api/plan", edited)
        self.assertFalse(state["connection"]["approved"])
        self.rev = state["revision"]
        self.request("/api/agent/render", dict(kind="still"), status=403)
        self.request("/api/agent/route", dict(entry=4, points=[[7.95, 6.45]]))
        self.assertTrue(self.request("/api/connection")["pending"])
        self.request("/api/connection", dict(action="approve"), status=400)
        self.request("/api/connection", dict(action="reject"))
        self.assertFalse(self.request("/api/connection")["pending"])
        self.request("/api/plan?reset=1", edited)
        self.request("/api/agent", status=403)
