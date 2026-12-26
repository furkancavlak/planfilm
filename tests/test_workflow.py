"""End-to-end contracts without a GPU, internet or a model."""

import json
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

from planfilm.agents.contract import digest, inspect, read_plan, validate
from planfilm.engine import check_motion, render_options
from planfilm.studio.server import EXAMPLE, make_server, preserve_comparison


class PlanTests(unittest.TestCase):
    def test_example(self):
        p = read_plan(EXAMPLE)
        self.assertEqual(inspect(p)["review"], [])
        self.assertEqual(len(inspect(p)["revision"]), 64)
        self.assertEqual(digest(p), digest(dict(reversed(list(p.items())))))
        for field, values in [
            ("walls", [[1, 1, 5, 5, 0.2]]),
            ("walls", [[1, 1, 1, 5, float("inf")]]),
            ("openings", [{"kind": "door", "wall": 7, "width": 1, "offset": 2}]),
            ("openings", [{"kind": "door", "wall": 0, "width": 2, "offset": 0.3}]),
            ("openings", [{"kind": "door", "wall": 0, "width": 2, "offset": 2}] * 2),
            ("rooms", [{"kind": "bath", "name": "Bath", "rect": [1, 1, -2, 2]}]),
            ("camera", {"eye": [0, 0, 0], "target": [0, 0, 0]}),
            ("parapets", [-1]),
        ]:
            with self.subTest(field=field):
                item = read_plan(EXAMPLE)
                item["floors"][0][field] = values
                with self.assertRaises(ValueError):
                    validate(item)

    def test_comparison_without_hard_links(self):
        with tempfile.TemporaryDirectory() as td:
            src, dest = Path(td) / "old.png", Path(td) / "new-before.png"
            src.write_bytes(b"first")
            with patch("planfilm.studio.server.os.link", side_effect=OSError):
                preserve_comparison(src, dest)
                self.assertEqual(dest.read_bytes(), b"first")
                src.write_bytes(b"another")
                preserve_comparison(src, dest)
                self.assertEqual(dest.read_bytes(), b"first")

    def test_motion_checks_between_keyframes(self):
        import numpy as np

        frame = np.zeros((90, 160, 3), dtype=np.uint8)
        frame[:, :80] = 250
        end = 255 - frame
        with patch("cv2.VideoCapture") as opened:
            clip = opened.return_value
            clip.get.side_effect = [144, 24] * 3
            clip.read.side_effect = [(True, frame)] * 143 + [(True, end)]
            self.assertEqual(check_motion("good.mp4", 160), [160, 90])
            clip.read.side_effect = [(True, frame)] * 11 + [(True, np.zeros_like(frame))]
            with self.assertRaisesRegex(ValueError, "12. kare"):
                check_motion("blank.mp4")
            clip.read.side_effect = [(True, frame)]
            with self.assertRaisesRegex(ValueError, "boyutu"):
                check_motion("small.mp4", 1280)
            self.assertEqual(clip.release.call_count, 3)

    def test_cinema_sampling(self):
        plan = read_plan(EXAMPLE)
        for quality, still, motion in (
            ("draft", (1000, 8), (768, 4)),
            ("final", (1920, 48), (1280, 8)),
            ("cinema", (2304, 128), (1280, 32)),
        ):
            self.assertEqual(render_options(plan, 0, "interior", quality), still)
            self.assertEqual(render_options(plan, 0, "interior", quality, movie=True), motion)
        with self.assertRaises(ValueError):
            render_options(plan, 0, "top", "draft", movie=True)

    def test_bad_views(self):
        p = read_plan(EXAMPLE)
        for args in [
            (True, "top", "final"),
            (-1, "top", "draft"),
            (0, "test", "final"),
            (0, "iso", "unchecked"),
            (0, "iso", "cinema"),
            (0, "top", "cinema"),
        ]:
            with self.assertRaises(ValueError):
                render_options(p, *args)


class LocalHost(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        with patch("planfilm.studio.server.local_models", return_value=[]):
            self.server = make_server(td.name, 0)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def call(self, path, data=None, headers=None):
        c = HTTPConnection("127.0.0.1", self.server.server_port, timeout=4)
        try:
            c.request("GET" if data is None else "POST", path, body=data, headers=headers or {})
            r = c.getresponse()
            return r.status, r.read()
        finally:
            c.close()

    def test_busy_port_is_not_shared(self):
        with self.assertRaises(OSError):
            with make_server(self.server.workspace.root, self.server.server_port):
                self.fail("The existing workspace owns this port")

    def test_request_boundary(self):
        self.assertEqual(self.call("/")[0], 200)
        self.assertEqual(self.call("/api/state", headers={"Host": "example.invalid"})[0], 403)
        self.assertEqual(
            self.call("/api/plan", b"{}", {"Origin": "https://example.invalid"})[0], 403
        )

    def test_guided_studio_and_editor_are_separate(self):
        self.assertIn(b"flow.js", self.call("/")[1])
        self.assertIn(b"app.js", self.call("/editor")[1])
        for asset in ("/flow.js", "/flow.css", "/overlay.js", "/example-iso.png"):
            self.assertEqual(self.call(asset)[0], 200)
        payload = json.dumps({"source": "example", "prompt": "Japandi izometrik"}).encode()
        self.assertEqual(self.call("/api/flow/preview", payload)[0], 400)
        headers = {"If-Match": '"' + self.server.workspace.state()["revision"] + '"'}
        code, body = self.call("/api/flow/preview", payload, headers)
        self.assertEqual(code, 200)
        ticket = json.loads(body)["ticket"]
        self.assertFalse(self.server.workspace.state_file.exists())
        url = "/api/flow/finish?ticket=" + ticket + "&edit=1"
        code, body = self.call(url, b"{}", headers)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body)["plan"]["furnishing"], "japandi")
        self.assertFalse(self.server.workspace.busy)
        self.assertEqual(self.call("/files/../session.json")[0], 404)
        self.assertEqual(self.call("/local/")[0], 404)
        self.assertEqual(self.call("/api/analyze?width=9", b"jpg")[0], 400)
        self.assertEqual(self.call("/api/plan", b"not-a-plan")[0], 400)
        self.assertEqual(self.call("/api/state")[0], 200)

    def test_trace_persist_and_render(self):
        p = read_plan(EXAMPLE)
        p["name"] = "Kontrol"

        def post():
            return self.call("/api/plan", json.dumps(p).encode())

        self.assertEqual(post()[0], 200)
        ws = self.server.workspace
        self.assertEqual(json.loads(ws.state_file.read_text(encoding="utf8"))["plan"], p)
        ws.exe = Path("mock")

        def simulate(plan, folder, floor, view, quality, **kwargs):
            name = "build" if kwargs["assembly"] else "motion" if kwargs["movie"] else "still"
            return dict(
                movie=kwargs["movie"],
                assembly=kwargs["assembly"],
                floor=floor,
                view=view,
                quality=quality,
                file=name,
            )

        with patch("planfilm.studio.server.render", side_effect=simulate):
            for job, build in (("render", False), ("motion", False), ("motion", True)):
                params = {
                    "plan": p,
                    "floor": 0,
                    "view": "iso",
                    "quality": "draft",
                    "assembly": build,
                }
                self.assertEqual(self.call("/api/" + job, json.dumps(params).encode())[0], 202)
                for _ in range(100):
                    if not ws.busy:
                        break
                    time.sleep(0.01)
        out = json.loads(post()[1])["outputs"]
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["assembly"], "/files/build.mp4")
        self.assertEqual(out[0]["motionBlend"], "/files/motion.blend")
        self.assertEqual(out[0]["assemblyBlend"], "/files/build.blend")
        params.update(assembly=True, view="interior")
        self.assertEqual(self.call("/api/motion", json.dumps(params).encode())[0], 400)
        self.assertEqual(out[0]["movie"], "/files/motion.mp4")
        self.assertEqual(out[0]["url"], "/files/still.png")
        p["floors"][0]["height"] = 3.4
        self.assertEqual(json.loads(post()[1])["outputs"], [])

    def test_comparison_tracks_one_plan_and_independent_quality(self):
        ws = self.server.workspace
        plan = ws.data["plan"]
        rev = digest(plan)
        old = dict(floor=0, view="interior", file="first", quality="final", revision=rev)
        clip = dict(old, file="motion", quality="draft", movie=True)
        ws.data["outputs"] = [clip, old]
        (ws.root / "first.png").write_bytes(b"old render")
        (ws.root / "motion-before.png").write_bytes(b"unrelated")
        (ws.root / "first-photo.png").write_bytes(b"unrelated")
        result = dict(old, file="second", quality="cinema")
        with patch("planfilm.studio.server.render", return_value=result):
            ws._work(plan, (0, "interior", "cinema"), False, False)
        self.assertIsNone(ws.error)
        (row,) = ws.state()["outputs"]
        self.assertEqual(row["stillQuality"], "cinema")
        self.assertEqual(row["clipQuality"], "draft")
        self.assertNotIn("photo", row)
        self.assertEqual(self.call(row["before"]), (200, b"old render"))
        self.assertEqual(self.call("/files/motion-before.png")[0], 404)
        self.assertEqual(self.call("/files/first.png")[0], 404)
        ws.save(dict(plan, name="Yeni"))
        self.assertEqual(self.call(row["before"])[0], 404)

    def test_preview_and_seeking(self):
        ws = self.server.workspace
        ws.data["outputs"] = [
            {"floor": 0, "view": "interior", "file": "room", "quality": "draft"},
            {"floor": 0, "view": "iso", "file": "pan", "quality": "final", "movie": True},
        ]
        (ws.root / "room-photo.png").write_bytes(b"preview")
        (ws.root / "room-detail.png").write_bytes(b"close-up")
        (ws.root / "pan-detail.png").write_bytes(b"unrelated")
        self.assertEqual(self.call(ws.state()["outputs"][0]["detail"]), (200, b"close-up"))
        self.assertEqual(self.call("/files/pan-detail.png")[0], 404)
        (ws.root / "pan.mp4").write_bytes(b"0123456789")
        self.assertEqual(ws.state()["outputs"][0]["photo"], "/files/room-photo.png")
        self.assertEqual(self.call("/files/room-photo.png"), (200, b"preview"))
        for value, expected in [("2-5", b"2345"), ("8-", b"89"), ("-3", b"789"), ("9-99", b"9")]:
            self.assertEqual(
                self.call("/files/pan.mp4", headers={"Range": "bytes=" + value}), (206, expected)
            )
        for value in ("4-1", "9-10,12-18", "-0", "11-", "-"):
            self.assertEqual(
                self.call("/files/pan.mp4", headers={"Range": "bytes=" + value}), (416, b"")
            )
        ws.data["outputs"] = []
        self.assertEqual(self.call("/files/room-photo.png")[0], 404)
        self.assertEqual(self.call("/files/room-detail.png")[0], 404)
