"""Tour preflight, routing and artifact isolation through the local HTTP service."""

import json
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from planfilm.agents.contract import digest, read_plan
from planfilm.building.showcase import events
from planfilm.camera.walk import events as walk_events
from planfilm.studio.server import EXAMPLE, Workspace, make_server


class StudioTourTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=Path("fake")))
        self.tour = self.enterContext(patch("planfilm.studio.server.render_tour"))
        self.render = self.enterContext(patch("planfilm.studio.server.render"))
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
                payload = body if isinstance(body, bytes) else json.dumps(body)
                conn.request("POST", url, payload, headers=headers)
            r = conn.getresponse()
            return r.status, r.read()
        finally:
            conn.close()

    def submit(self, *, revision=None, **options):
        headers = {"If-Match": f'"{revision}"'} if revision else {}
        status, response = self.request("/api/motion", dict(self.body, **options), **headers)
        self.assertEqual(status, 202, response)
        deadline = time.monotonic() + 4
        while self.ws.busy and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertFalse(self.ws.busy)
        self.assertEqual(self.ws.stage, "idle")
        return json.loads(self.request("/api/state")[1])

    def test_old_tab_cannot_save_replace_render_or_request_advice(self):
        old = {"If-Match": f'"{digest(self.plan)}"'}
        current = dict(self.plan, name="Updated")
        code, raw = self.request("/api/plan", current, **old)
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(raw)["revision"], digest(current))
        self.ws.models = ["local"]
        current_file = self.ws.state_file.read_bytes()
        with patch("planfilm.agents.adviser.propose") as propose, patch("planfilm.studio.server.trace") as trace:
            for url, body in (
                ("/api/plan", self.plan),
                ("/api/plan?reset=1", self.plan),
                ("/api/analyze?width=12", b"stale"),
                ("/api/render", dict(self.body, tour=False)),
                ("/api/motion", dict(self.body, showcase=True)),
                ("/api/motion", dict(self.body, explore=True)),
                ("/api/advise", dict(plan=self.plan, model="local")),
            ):
                with self.subTest(url=url):
                    status, reply = self.request(url, body, **old)
                    self.assertEqual(status, 412)
                    self.assertIn("sürümü", json.loads(reply)["error"])
            # A current header cannot validate an unrelated render input.
            latest = {"If-Match": f'"{digest(current)}"'}
            self.assertEqual(self.request("/api/motion", self.body, **latest)[0], 412)
            propose.assert_not_called()
            trace.assert_not_called()
        for tag in ("", "*", 'W/"old"'):
            self.assertEqual(self.request("/api/plan", self.plan, **{"If-Match": tag})[0], 412)
        self.assertEqual(self.ws.state_file.read_bytes(), current_file)
        self.assertEqual(self.ws.data["plan"], current)
        self.assertFalse(self.ws.busy)
        self.tour.assert_not_called()
        self.render.assert_not_called()

    def test_only_one_concurrent_edit_can_replace_the_same_revision(self):
        headers = {"If-Match": f'"{digest(self.plan)}"'}
        ready = threading.Barrier(2, timeout=3)

        def save(name):
            ready.wait()
            code, _ = self.request("/api/plan", dict(self.plan, name=name), **headers)
            return code, name

        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = dict(pool.map(save, ["A", "B"]))
        self.assertEqual(set(replies), {200, 412})
        self.assertEqual(self.ws.data["plan"]["name"], replies[200])

    def test_upload_rechecks_revision_after_tracing_before_install(self):
        image = BytesIO()
        Image.new("RGB", (96, 96), "white").save(image, format="PNG")
        current = dict(self.plan, name="New plan")

        def trace(path, width):
            self.ws.save(current)
            return self.plan

        headers = {"If-Match": f'"{digest(self.plan)}"'}
        with patch("planfilm.studio.server.trace", side_effect=trace):
            status, _ = self.request("/api/analyze?width=12", image.getvalue(), **headers)
        self.assertEqual(status, 412)
        self.assertEqual(self.ws.data["plan"], current)
        self.assertIsNone(self.ws.data["source"])
        self.assertFalse(list(self.ws.root.glob("plan-*")))

    def test_advice_cannot_be_applied_after_another_edit(self):
        self.ws.models = ["local"]
        headers = {"If-Match": f'"{digest(self.plan)}"'}
        proposal = dict(self.plan, name="Proposed")
        with patch("planfilm.agents.adviser.propose", return_value=proposal):
            body = dict(plan=self.plan, model="local")
            code, raw = self.request("/api/advise", body, **headers)
        self.assertEqual(code, 200)
        result = json.loads(raw)
        self.assertEqual(result["parent"], digest(self.plan))
        self.assertEqual(self.ws.data["plan"], self.plan)
        updated = dict(self.plan, name="New plan")
        self.ws.save(updated)
        guarded = {"If-Match": '"' + result["parent"] + '"'}
        self.assertEqual(self.request("/api/plan", result["proposal"], **guarded)[0], 412)
        self.assertEqual(self.ws.data["plan"], updated)

    def test_guarded_tour_preserves_saved_numeric_representation(self):
        saved = dict(self.plan, name="Browser")
        saved["floors"][0]["walls"][0][0] = 0.0
        self.ws.save(saved)
        client = json.loads(json.dumps(saved))
        client["floors"][0]["walls"][0][0] = 0
        self.assertNotEqual(digest(saved), digest(client))
        rev = digest(saved)
        self.tour.return_value = dict(file="tour.mp4", quality="draft", revision=rev)
        result = self.submit(plan=client, revision=rev, showcase=True)
        self.assertIsNone(result["error"])
        self.assertEqual(result["revision"], rev)
        self.assertEqual(digest(self.tour.call_args.args[0]), rev)

    def test_route_report_tracks_the_saved_plan_and_remains_optional(self):
        def camera(state):
            return [a for a in state["agents"] if a["name"] == "Kamera ve rota"]

        state = self.ws.state()
        self.assertEqual(camera(state)[0]["status"], "done")
        self.assertIsNone(state["routeIssue"])
        bad = dict(self.plan, tour=dict(self.plan["tour"], entry=99))
        state = self.ws.save(bad)
        self.assertEqual(camera(state)[0]["status"], "error")
        self.assertEqual(camera(state)[0]["detail"], state["routeIssue"])
        self.assertIn(state["routeIssue"], state["review"])
        self.assertEqual(state["agents"][1]["status"], "done")
        plan = self.plan.copy()
        del plan["tour"]
        self.assertEqual(camera(self.ws.save(plan)), [])

    def test_preflight_rejects_bad_options_and_paths_before_saving(self):
        second = dict(self.plan, floors=self.plan["floors"] * 2)
        no_tour = self.plan.copy()
        del no_tour["tour"]
        bad_path = dict(self.plan, tour=dict(self.plan["tour"], entry=0))
        floor = self.plan["floors"][0]
        empty = dict(self.plan, floors=[floor, dict(floor, rooms=[])])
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
            dict(showcase=1),
            dict(showcase=0),
            dict(showcase="true"),
            dict(showcase=None),
            dict(showcase=True, tour=False),
            dict(showcase=True, exterior=True),
            dict(showcase=True, assembly=True),
            dict(showcase=True, plan=second, floor=1),
            dict(showcase=True, view="iso"),
            dict(showcase=True, quality="cinema"),
            dict(showcase=True, plan=bad_path),
            dict(showcase=True, plan=empty),
            dict(explore=True, plan=empty),
            dict(explore=1),
            dict(explore=0),
            dict(explore=None),
            dict(explore="true"),
            dict(explore=True, tour=False),
            dict(explore=True, exterior=True),
            dict(explore=True, showcase=True),
            dict(explore=True, assembly=True),
            dict(explore=True, plan=second, floor=1),
            dict(explore=True, view="iso"),
            dict(explore=True, quality="cinema"),
            dict(explore=True, plan=bad_path),
            dict(explore=True, plan=no_tour),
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
        showcase = dict(self.body, showcase=True, plan=dict(self.plan, name="Changed"))
        self.assertEqual(self.request("/api/render", showcase)[0], 400)
        del showcase["tour"]
        self.assertEqual(self.request("/api/motion", showcase)[0], 400)
        explore = dict(self.body, explore=True)
        self.assertEqual(self.request("/api/render", explore)[0], 400)
        del explore["tour"]
        self.assertEqual(self.request("/api/motion", explore)[0], 400)
        self.assertFalse(self.ws.busy)
        self.assertFalse(self.ws.state_file.exists())
        self.assertEqual(self.ws.data["plan"], self.plan)
        self.tour.assert_not_called()
        self.render.assert_not_called()

    def walking_plan(self):
        route = [
            dict(
                frames=72,
                eye=self.plan["tour"]["path"][-1],
                yaw=-58,
                pitch=-4,
                label="Salon",
                floor=0,
                room=1,
            ),
            dict(frames=60, eye=[6.4, 5.8, 1.46], yaw=-65, pitch=-7),
        ]
        return dict(self.plan, tour=dict(self.plan["tour"], walk=route))

    def test_walk_requires_a_directed_route_and_an_exclusive_movie_request(self):
        plan = self.walking_plan()
        no_walk = dict(plan, tour=plan["tour"].copy())
        del no_walk["tour"]["walk"]
        wrong_start = self.walking_plan()
        wrong_start["tour"]["walk"][0]["eye"] = [0, 0, 0]
        body = dict(self.body, walk=True, plan=plan)
        self.assertEqual(self.request("/api/render", body)[0], 400)
        for options in (
            dict(walk=1),
            dict(walk=0),
            dict(walk=None),
            dict(walk="true"),
            dict(tour=False),
            dict(exterior=True),
            dict(showcase=True),
            dict(explore=True),
            dict(assembly=True, view="iso"),
            dict(view="top"),
            dict(floor=1, plan=dict(plan, floors=plan["floors"] * 2)),
            dict(quality="cinema"),
            dict(plan=no_walk),
            dict(plan=wrong_start),
            dict(plan=dict(plan, tour=dict(plan["tour"], walk=[]))),
            dict(plan=dict(plan, tour=dict(plan["tour"], walk="Salon"))),
        ):
            with self.subTest(options=options):
                self.assertEqual(self.request("/api/motion", dict(body, **options))[0], 400)
        del body["tour"]
        self.assertEqual(self.request("/api/motion", body)[0], 400)
        self.assertFalse(self.ws.state_file.exists())
        self.assertEqual(self.ws.data["plan"], self.plan)
        self.assertFalse(self.ws.busy)
        self.tour.assert_not_called()
        self.render.assert_not_called()

    def test_walk_and_explore_preserve_distinct_clips_and_chapter_maps(self):
        plan = self.walking_plan()
        revision = self.ws.save(plan)["revision"]
        body = dict(self.body, walk=True, plan=plan)
        stale = {"If-Match": f'"{digest(self.plan)}"'}
        self.assertEqual(self.request("/api/motion", body, **stale)[0], 412)
        self.tour.assert_not_called()
        walk = walk_events(plan)
        explore = [dict(name="pool", object="shot", start=1, end=72, label="Havuz")]

        def make_tour(source, folder, quality, *, blender, onstage, **options):
            self.assertEqual(digest(source), revision)
            self.assertIn(options, (dict(walk=True), dict(explore=True)))
            mode = next(iter(options))
            shots = walk if mode == "walk" else explore
            name = f"{mode}-{quality}.mp4"
            (folder / name).write_bytes(b"0123456789")
            return dict(
                file=name,
                quality=quality,
                revision=revision,
                fps=24,
                frames=shots[-1]["end"],
                events=shots,
            )

        self.tour.side_effect = make_tour
        (first,) = self.submit(plan=plan, revision=revision, walk=True)["outputs"]
        self.assertEqual(first["walk"], "/files/walk-draft.mp4")
        self.assertEqual(first["walkQuality"], "draft")
        self.assertEqual(first["walkEvents"], walk)
        self.assertEqual(self.request(first["walk"], Range="bytes=2-5"), (206, b"2345"))
        (both,) = self.submit(plan=plan, explore=True, walk=False)["outputs"]
        self.assertEqual(both["walkEvents"], walk)
        self.assertEqual(both["exploreEvents"], explore)
        (final,) = self.submit(plan=plan, walk=True, quality="final")["outputs"]
        self.assertEqual(final["walkQuality"], "final")
        self.assertEqual(final["walk"], "/files/walk-final.mp4")
        self.assertEqual(final["walkEvents"], walk)
        self.assertEqual(final["exploreQuality"], "draft")
        self.assertEqual(final["explore"], both["explore"])
        self.assertEqual(final["exploreEvents"], explore)
        self.assertEqual(self.request(first["walk"])[0], 404)
        self.assertEqual(Workspace(self.ws.root).state()["outputs"], [final])
        self.tour.side_effect = ValueError("Invalid walk clip")
        failed = self.submit(plan=plan, walk=True)
        self.assertEqual(failed["error"], "Invalid walk clip")
        self.assertEqual(failed["outputs"], [final])
        self.ws.save(self.plan)
        self.assertEqual(self.request(final["walk"])[0], 404)
        self.assertEqual(self.request(final["explore"])[0], 404)

    def test_explore_has_independent_dynamic_shots_quality_and_revision(self):
        revision = digest(self.plan)
        shots = [
            dict(name="pool", object="shot", start=1, end=72, label="Havuz"),
            dict(name="room-0-1", object="shot", start=73, end=144, label="Zemin · Salon"),
            dict(name="upper", object="shot", start=145, end=216, label="Üst kat · Teras"),
        ]
        shared = dict(floor=0, view="interior", revision=revision, quality="final", movie=True)
        self.ws.data["outputs"] = [
            dict(shared, file="sunum", tour=True, showcase=True, events=events(self.plan)),
            dict(shared, file="garden", tour=True, exterior=True),
            dict(shared, file="legacy", tour=True),
            dict(shared, file="camera"),
        ]

        def make_tour(plan, folder, quality, *, blender, onstage, **options):
            self.assertEqual(digest(plan), revision)
            explore = options.get("explore")
            name = ("explore" if explore else "showcase") + f"-{quality}.mp4"
            (folder / name).write_bytes(b"0123456789")
            return dict(
                file=name,
                quality=quality,
                revision=revision,
                fps=24,
                frames=shots[-1]["end"] if explore else 600,
                events=shots if explore else events(plan),
            )

        self.tour.side_effect = make_tour
        result = self.submit(revision=revision, explore=True)
        self.assertIsNone(result["error"])
        self.assertIs(self.tour.call_args.kwargs["explore"], True)
        self.assertNotIn("showcase", self.tour.call_args.kwargs)
        self.assertNotIn("exterior", self.tour.call_args.kwargs)
        (first,) = result["outputs"]
        self.assertEqual(first["explore"], "/files/explore-draft.mp4")
        self.assertEqual(first["exploreQuality"], "draft")
        self.assertEqual(first["exploreEvents"], shots)
        self.assertEqual(first["showcaseEvents"], events(self.plan))
        self.assertEqual(first["showcase"], "/files/sunum.mp4")
        self.assertEqual(self.request(first["explore"], Range="bytes=2-5"), (206, b"2345"))
        self.assertEqual(self.ws.data["outputs"][0]["frames"], 216)

        (updated,) = self.submit(showcase=True, explore=False)["outputs"]
        self.assertNotIn("explore", self.tour.call_args.kwargs)
        self.assertEqual(updated["explore"], first["explore"])
        self.assertEqual(updated["exploreEvents"], shots)
        (final,) = self.submit(explore=True, quality="final")["outputs"]
        self.assertEqual(final["exploreQuality"], "final")
        self.assertEqual(final["showcaseQuality"], "draft")
        self.assertEqual(final["showcaseEvents"], events(self.plan))
        self.assertEqual(final["tour"], "/files/legacy.mp4")
        self.assertEqual(final["exterior"], "/files/garden.mp4")
        self.assertEqual(final["movie"], "/files/camera.mp4")
        self.assertEqual(Workspace(self.ws.root).state()["outputs"], [final])
        self.assertEqual(len(self.ws.data["outputs"]), 5)
        self.assertEqual(self.request(first["explore"])[0], 404)
        self.tour.side_effect = ValueError("Invalid explore clip")
        failed = self.submit(explore=True)
        self.assertEqual(failed["outputs"], [final])
        self.assertEqual(failed["error"], "Invalid explore clip")
        self.assertEqual(failed["revision"], revision)
        self.ws.save(dict(self.plan, name="Edited"))
        self.assertEqual(self.request(final["explore"])[0], 404)

    def test_showcase_survives_other_tours_reload_and_failed_replacement(self):
        revision = digest(self.plan)
        shared = dict(floor=0, view="interior", revision=revision, quality="final")
        self.ws.data["outputs"] = [
            dict(shared, file="legacy", movie=True, tour=True),
            dict(shared, file="garden", movie=True, tour=True, exterior=True),
            dict(shared, file="camera", movie=True),
            dict(shared, file="room"),
        ]

        def make_tour(plan, folder, quality, *, blender, onstage, **options):
            self.assertEqual(digest(plan), revision)
            kind = next(iter(options), "tour")
            frames = {"tour": 360, "exterior": 120, "showcase": 600}[kind]
            name = f"{kind}-{quality}.mp4"
            (folder / name).write_bytes(b"0123456789")
            return dict(
                file=name,
                quality=quality,
                revision=revision,
                frames=frames,
                fps=24,
                events=events(plan) if kind == "showcase" else [],
            )

        self.tour.side_effect = make_tour
        state = self.submit(showcase=True)
        self.assertIsNone(state["error"])
        self.assertIs(self.tour.call_args.kwargs["showcase"], True)
        self.assertNotIn("exterior", self.tour.call_args.kwargs)
        self.render.assert_not_called()
        (first,) = state["outputs"]
        self.assertEqual(first["showcase"], "/files/showcase-draft.mp4")
        self.assertEqual(first["showcaseQuality"], "draft")
        self.assertEqual(first["showcaseEvents"], events(self.plan))
        self.assertEqual(first["tour"], "/files/legacy.mp4")
        self.assertEqual(first["exterior"], "/files/garden.mp4")
        self.assertEqual(first["movie"], "/files/camera.mp4")
        self.assertEqual(first["url"], "/files/room.png")
        record = self.ws.data["outputs"][0]
        self.assertEqual((record["frames"], record["fps"]), (600, 24))
        self.assertEqual(self.request(first["showcase"], Range="bytes=3-6"), (206, b"3456"))
        (self.ws.root / "showcase-draft.blend").write_bytes(b"unrelated")
        self.assertEqual(self.request("/files/showcase-draft.blend")[0], 404)

        for options in (dict(showcase=False), dict(exterior=True)):
            (row,) = self.submit(**options)["outputs"]
            self.assertNotIn("showcase", self.tour.call_args.kwargs)
            self.assertEqual(row["showcase"], first["showcase"])
        (final,) = self.submit(showcase=True, quality="final")["outputs"]
        self.assertEqual(final["showcase"], "/files/showcase-final.mp4")
        self.assertEqual(final["showcaseQuality"], "final")
        self.assertEqual(final["tourQuality"], "draft")
        self.assertEqual(final["exteriorQuality"], "draft")
        self.assertEqual(final["clipQuality"], "final")
        self.assertEqual(final["stillQuality"], "final")
        self.assertEqual(len(self.ws.data["outputs"]), 5)
        self.assertEqual(self.request(first["showcase"])[0], 404)
        self.assertEqual(Workspace(self.ws.root).state()["outputs"], [final])
        self.tour.side_effect = ValueError("Invalid showcase")
        failed = self.submit(showcase=True)
        self.assertEqual(failed["error"], "Invalid showcase")
        self.assertEqual(failed["outputs"], [final])
        self.assertEqual(self.ws.data["plan"], self.plan)
        self.ws.save(dict(self.plan, name="Changed"))
        self.assertEqual(self.request(final["showcase"])[0], 404)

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
