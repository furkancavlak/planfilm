"""Exact-source plan reuse and guarded, reversible upload previews."""

import json
import threading
import unittest
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageDraw

from planfilm.agents.contract import digest
from planfilm.engine import write
from planfilm.studio.reuse import approved, register, source_key
from planfilm.studio.server import make_server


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


class ReuseLibraryTests(unittest.TestCase):
    def test_register_standalone_plan_and_read_by_exact_bytes_and_width(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "drawing.png"
            source.write_bytes(raster())
            plan_file = root / "plan.json"
            write(plan_file, traced_plan())
            result = register(root, source, plan_file)
            self.assertEqual(result, {"found": True, "width": 12, "name": "Plan taslağı"})
            key = source_key(raster())
            self.assertEqual(approved(root, key, 12.01)["plan"], traced_plan())
            self.assertIsNone(approved(root, key, 12.02))
            self.assertIsNone(approved(root, source_key(raster("blue"))))
            register(root, source, dict(traced_plan(), name="Daha geniş çizim"), 14)
            self.assertEqual(approved(root, key)["width"], 14)
            self.assertEqual(approved(root, key, 12)["plan"]["name"], "Plan taslağı")
            self.assertIsNone(approved(root / "other-workspace", key))

    def test_invalid_registration_does_not_create_library_entry(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "drawing.png"
            source.write_bytes(b"not an image")
            with self.assertRaisesRegex(ValueError, "PNG veya JPEG"):
                register(root, source, traced_plan())
            self.assertFalse((root / "approved-plans").exists())


class StudioReuseTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=None))
        self.server = self.enterContext(make_server(directory, 0))
        self.ws = self.server.workspace
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.raw = raster()
        self.base = traced_plan()
        self.furnished = traced_plan()
        self.furnished["floors"][0]["items"] = [{"kind": "desk", "rect": [1, 1, 1.2, 0.6]}]

    def request(self, url, body=None, revision=None):
        connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=8)
        headers = {"If-Match": f'"{revision}"'} if revision else {}
        try:
            connection.request("GET" if body is None else "POST", url, body=body, headers=headers)
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def preview(self, *, try_reuse=0):
        with (
            patch("planfilm.studio.server.trace", return_value=self.base) as traced,
            patch("planfilm.agents.autolayout.suggest_layout", return_value=self.furnished) as suggested,
        ):
            status, body = self.request(f"/api/preview?width=12&reuse={try_reuse}", self.raw)
        self.assertEqual(status, 200, body)
        self.assertEqual(traced.call_count, not body["reused"])
        self.assertEqual(suggested.call_count, not body["reused"])
        return body

    def test_preview_is_temporary_and_applies_suggestions_only_on_approval(self):
        baseline = self.ws.state()["revision"]
        preview = self.preview()
        self.assertEqual(preview["plan"], self.furnished)
        self.assertFalse(preview["reused"])
        self.assertTrue(preview["suggested"])
        self.assertEqual(self.ws.state()["revision"], baseline)
        self.assertIsNone(self.ws.data["source"])
        self.assertFalse(self.ws.state_file.exists())
        self.assertFalse(list(self.ws.root.glob("plan-*")))
        url = f"/api/analyze?width=12&token={preview['token']}&bare=0"
        status, body = self.request(url, self.raw, baseline)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["plan"], self.furnished)
        self.assertEqual((self.ws.root / self.ws.data["source"]).read_bytes(), self.raw)
        self.assertEqual(self.request(url, self.raw)[0], 400)

    def test_bare_approval_and_cached_preview_cannot_be_retargeted(self):
        preview = self.preview()
        url = f"/api/analyze?width=12&token={preview['token']}&bare=1"
        self.assertEqual(self.request(url, raster("blue"))[0], 400)
        self.assertEqual(self.request(url.replace("width=12", "width=12.01"), self.raw)[0], 400)
        self.assertEqual(self.request("/api/analyze?width=12&token=", self.raw)[0], 400)
        self.assertIsNone(self.ws.data["source"])
        status, body = self.request(url, self.raw)
        self.assertEqual(status, 200, body)
        self.assertEqual(body["plan"], self.base)
        old_preview = self.preview()
        edit = dict(self.base, name="Başka sekme")
        self.assertEqual(self.request("/api/plan", json.dumps(edit))[0], 200)
        status, body = self.request(f"/api/analyze?width=12&token={old_preview['token']}", self.raw)
        self.assertEqual(status, 412, body)
        self.assertEqual(self.ws.data["plan"], edit)

    def test_concept_glazing_needs_separate_approval(self):
        for plan in (self.base, self.furnished):
            plan["floors"][0]["rooms"][0]["kind"] = "living"
        preview = self.preview()
        self.assertFalse(preview["plan"]["floors"][0]["openings"])
        self.assertEqual(len(preview["windowProposals"][0]), 1)
        url = f"/api/analyze?width=12&token={preview['token']}"
        status, result = self.request(url, self.raw)
        self.assertEqual(status, 200)
        self.assertFalse(result["plan"]["floors"][0]["openings"])
        preview = self.preview()
        url = f"/api/analyze?width=12&token={preview['token']}&bare=1&windows=1"
        status, result = self.request(url, self.raw)
        self.assertEqual(status, 200)
        level = result["plan"]["floors"][0]
        self.assertEqual(level["items"], [])
        self.assertEqual(level["openings"], preview["windowProposals"][0])

    def test_access_is_independent_and_applies_only_the_reviewed_split(self):
        for plan in (self.base, self.furnished):
            level = plan["floors"][0]
            level["rooms"] = [
                dict(kind="living", name="Salon", rect=[0, 0, 12, 6]),
                dict(kind="terrace", name="Teras", rect=[0, 6, 12, 4]),
            ]
            level["walls"].append([12, 6, 0, 6, 0.2])
            level["openings"] = [dict(kind="window", wall=1, offset=5, width=3)]
        preview = self.preview()
        (change,) = preview["accessProposals"][0]
        self.assertEqual(change["replace"], 0)
        self.assertEqual(change["parts"][0]["kind"], "door")
        self.assertTrue(all(o["origin"] == "concept" for o in change["parts"]))
        self.assertAlmostEqual(sum(o["width"] for o in change["parts"]), 3)
        url = f"/api/analyze?width=12&token={preview['token']}"
        self.assertEqual(self.request(url + "&access=1&access=0", self.raw)[0], 400)
        self.assertEqual(self.request(url, self.raw)[1]["plan"], self.furnished)
        preview = self.preview()
        url = f"/api/analyze?width=12&token={preview['token']}&access=1&windows=1&bare=1"
        status, state = self.request(url, self.raw)
        self.assertEqual(status, 200, state)
        floor = state["plan"]["floors"][0]
        self.assertEqual(floor["items"], [])
        self.assertEqual(floor["openings"], change["parts"] + preview["windowProposals"][0])

    def test_reused_current_plan_keeps_outputs_and_bypasses_tracing(self):
        self.assertEqual(self.request("/api/remember", "{}")[0], 400)
        source = self.ws.root / "same-source.png"
        source.write_bytes(self.raw)
        self.ws.save(self.furnished, source.name, source_width=12)
        self.ws.data["outputs"] = [dict(file="finished", floor=0, view="interior", quality="final")]
        write(self.ws.state_file, self.ws.data)
        output = self.ws.root / "finished.png"
        output.write_bytes(self.raw)
        revision = digest(self.furnished)
        self.assertEqual(self.request("/api/match", self.raw), (200, {"found": False}))
        self.assertEqual(self.request("/api/straight", self.raw), (200, {"image": None}))
        self.assertEqual(
            self.request("/api/remember", "{}", revision),
            (200, {"found": True, "width": 12, "name": "Plan taslağı"}),
        )
        self.assertEqual(self.request("/api/match", self.raw)[1]["name"], self.furnished["name"])
        # A drawing with an approved plan is never straightened: the plan belongs to it as it is.
        with patch("planfilm.studio.server.straight.photo", side_effect=AssertionError):
            self.assertEqual(self.request("/api/straight", self.raw), (200, {"image": None}))
        self.assertEqual(self.request("/api/match?width=13", self.raw), (200, {"found": False}))
        self.assertFalse(self.preview(try_reuse=0)["reused"])
        preview = self.preview(try_reuse=1)
        self.assertTrue(preview["reused"])
        self.assertFalse(preview["suggested"])
        snapshot = self.ws.state_file.read_bytes()
        status, result = self.request(
            f"/api/analyze?width=12&token={preview['token']}&bare=1", self.raw, revision
        )
        self.assertEqual(status, 200, result)
        self.assertEqual(result["outputs"][0]["url"], "/files/finished.png")
        self.assertEqual(result["source"], "/files/same-source.png")
        self.assertEqual(result["revision"], revision)
        self.assertEqual(self.ws.state_file.read_bytes(), snapshot)
        self.assertEqual(output.read_bytes(), self.raw)
