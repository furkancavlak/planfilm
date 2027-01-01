"""A photo of a house gives a checked look: what the model may choose, and what the plan takes."""

import io
import json
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from planfilm import film_style
from planfilm.agents import brief, creative, house_photo
from planfilm.agents.contract import digest, read_plan, validate
from planfilm.building import facades
from planfilm.materials import looks
from planfilm.studio.server import make_server

ROOT = Path(__file__).resolve().parents[1]
AVLU = read_plan(ROOT / "examples" / "avlu.json")
ANSWER = {
    "house": True, "summary": "Tuğla duvarlı,\n dik çatılı ev.", "base": "konak",
    "parts": {"roof": "gable", "slope": "steep", "cover": "clay", "wall": "brick", "feature": "none", "door": None,
              "front": "castle", "tower": "round"},
    "colours": {"frame_colour": "#F4F2EC", "feature_colour": "aabbcc", "door_colour": "green"},
    "missing": ["Kil baca şapkaları", 7],
}

SHAPE = {
    "front_width": 11, "depth": None, "blocks": [{"width": 11, "storeys": 2, "forward": 0}],
    "ground": [{"kind": "window", "at": 0.2, "width": 1.2, "height": 1.5, "sill": 0.8},
               {"kind": "door", "at": 0.5, "width": 1.0, "height": 2.2, "sill": 0},
               {"kind": "window", "at": 0.8, "width": 1.2, "height": 1.5, "sill": 0.8}],
    "first": [{"kind": "window", "at": at, "width": 1.0, "height": 1.4, "sill": 0.9} for at in (0.2, 0.5, 0.8)],
    "second": [],
}


def photo(size=(320, 200)):
    out = io.BytesIO()
    Image.new("RGB", size, "#8899aa").save(out, "JPEG")
    return out.getvalue()


class Answer(unittest.TestCase):
    def test_only_known_choices_come_back(self):
        found = house_photo.checked(ANSWER)
        self.assertEqual(found["look"], {"facade": "konak", "parts": {
            "roof": "gable", "slope": "steep", "cover": "clay", "wall": "brick", "feature": "none",
            "frame_colour": "f4f2ec"}})
        self.assertEqual((found["film"], found["summary"]), ("konak", "Tuğla duvarlı, dik çatılı ev."))
        self.assertEqual(found["missing"], ["Kil baca şapkaları"])
        self.assertIn(dict(label="Duvar", detail="Tuğla", colour=None), found["rows"])
        self.assertIn(dict(label="Doğrama rengi", detail="", colour="f4f2ec"), found["rows"])
        self.assertNotIn("Vurgu duvarı", [row["label"] for row in found["rows"]])

    def test_a_flat_roof_has_no_slope_or_tiles(self):
        parts = {"roof": "flat", "slope": "steep", "cover": "slate", "overhang": "deep"}
        found = house_photo.checked({**ANSWER, "parts": parts, "colours": {"roof_colour": "112233"}})
        self.assertEqual(found["look"]["parts"], {"roof": "flat"})

    def test_the_windows_say_how_far_the_glass_reaches(self):
        size = {"count": 3, "width": 1.0, "height": 1.7, "sill": 0.6}
        answer = {**ANSWER, "parts": {**ANSWER["parts"], "front": "portico", "glass": "tall"},
                  "windows": {"front_width": 12, "ground": size, "upper": None}}
        found = house_photo.checked(answer)
        self.assertEqual(found["look"]["windows"], {"ground": {"every": 3.0, "width": 1.0, "height": 1.7, "sill": 0.6}})
        self.assertNotIn("glass", found["look"]["parts"])
        self.assertEqual(found["rows"][0]["label"], "Giriş kat pencereleri")
        self.assertEqual(house_photo.checked({**answer, "windows": None})["look"]["parts"]["glass"], "tall")

    def test_without_a_plan_the_front_is_measured_and_a_house_drawn(self):
        for name in house_photo.FLOORS:
            self.assertIn(name, house_photo.prompt(whole=True))
        self.assertNotIn("front_width", house_photo.prompt(whole=True).split("ŞEMA")[0])
        found = house_photo.checked({**ANSWER, "shape": SHAPE}, whole=True, language="en")
        plan = found["plan"]
        validate(plan)
        self.assertEqual((plan["name"], plan["film"], len(plan["floors"])), ("House from a photo", "konak", 2))
        self.assertEqual(plan["look"]["parts"], found["look"]["parts"])
        self.assertTrue(plan["floors"][0]["items"])
        self.assertNotIn("plan", house_photo.checked({**ANSWER, "shape": SHAPE}))
        # The Studio shows the house of the photo on its card again.
        self.assertEqual(brief.film_offer(plan)["photo"]["look"]["parts"], found["look"]["parts"])

    def test_front_openings_follow_the_built_width(self):
        for width, at, window_size, door_size in ((50, 0.9, (36, 0.8), (20, 0.9)),
                                                  (5, 0.75, (4.875, 1.3), (3.25, 1.3)),
                                                  (11, 0.9, (9.9, 1), (5.5, 1))):
            with self.subTest(width=width):
                window = {**SHAPE["first"][0], "at": at}
                given = {**SHAPE, "front_width": width, "first": [window]}
                plan = house_photo.checked({**ANSWER, "shape": given}, whole=True)["plan"]
                validate(plan)
                ground, upper = plan["floors"]
                for level, kind, expected in ((ground, "door", door_size), (upper, "window", window_size)):
                    depth = max(w[3] for w in level["walls"])
                    wall = next(i for i, w in enumerate(level["walls"]) if w[1] == w[3] == depth)
                    found = [(o["offset"], o["width"]) for o in level["openings"] if o["wall"] == wall and o["kind"] == kind]
                    self.assertEqual(found, [expected])

    def test_measures_that_make_no_front_are_refused(self):
        read = house_photo.shape({**SHAPE, "blocks": [{"width": "x"}, 3], "first": "none", "depth": True})
        self.assertEqual((read["blocks"], read["depth"]), ([dict(width=11.0, storeys=1, forward=0.0)], None))
        for bad in (None, [], {}, {**SHAPE, "front_width": 0}, {**SHAPE, "front_width": 900}, {**SHAPE, "ground": [], "first": []},
                    {**SHAPE, "ground": [{"at": 4, "width": 1, "height": 1, "sill": 0}], "first": None}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                house_photo.checked({**ANSWER, "shape": bad}, whole=True)

    def test_a_picture_without_a_house_says_so(self):
        for answer in ({**ANSWER, "house": False}, {}, [], None):
            with self.subTest(answer=answer), self.assertRaises(ValueError):
                house_photo.checked(answer)
        with self.assertRaises(ValueError):
            house_photo.checked({**ANSWER, "base": "saray"})
        with self.assertRaises(ValueError):
            house_photo.checked({**ANSWER, "parts": {}, "colours": {}})

    def test_the_request_names_every_house_and_part_and_sends_pixels_only(self):
        text = house_photo.prompt()
        for name in (*film_style.HOUSES, *looks.PARTS, *looks.COLOURS):
            self.assertIn(name, text)
        self.assertIn("Türkçe", text)
        self.assertIn("İngilizce", house_photo.prompt("en"))
        with patch.object(creative, "_ask", return_value=ANSWER) as ask:
            self.assertEqual(house_photo.read("claude", photo(), None)["film"], "konak")
        provider, _, images, _ = ask.call_args.args
        self.assertEqual((provider, len(images)), ("claude", 1))
        self.assertTrue(images[0].startswith(b"\x89PNG"))

    def test_every_part_has_a_name_for_the_studio(self):
        self.assertEqual(set(looks.PART_NAMES), set(looks.PARTS))
        for key, values in looks.PARTS.items():
            for value in values:
                facades.character(looks.clean({"facade": "villa", "parts": {key: value}}))


class Edges(unittest.TestCase):
    def test_columns_and_posts_take_their_own_colour(self):
        def kit(facade, **parts):
            return facades.character(looks.clean({"facade": facade, "parts": parts}))["kit"]

        self.assertIsNone(kit("konak", wall_colour="d9736c")["order"])
        self.assertEqual(kit("konak", wall_colour="d9736c", front_colour="f4f2ec")["order"], "fx_render@f4f2ec")
        porch = kit("ciftlik", front_colour="f7f7f4", roof_colour="b9bdc1")
        self.assertEqual((porch["posts"], porch["lean"]), ("fx_white_frame@f7f7f4", "fx_seam_metal@b9bdc1"))
        self.assertEqual(kit("ciftlik", cover="clay", roof_colour="b06a4a")["lean"], "fx_seam_metal")

    def test_a_black_house_has_no_white_roof_edge(self):
        edge = lambda colour: facades.character(  # noqa: E731
            looks.clean({"facade": "ciftlik", "parts": {"wall_colour": colour}}))["fascia"]
        self.assertEqual((edge("1a1a1c"), edge("f0ede6")), ("fx_dark_metal", "fx_white_frame"))


class OnThePlan(unittest.TestCase):
    look = {"facade": "konak", "parts": {"roof": "gable", "wall": "brick"}}

    def test_the_offer_has_the_house_beside_the_ready_made_ones(self):
        self.assertNotIn("photo", brief.film_offer(AVLU))
        offer = brief.film_offer(AVLU, self.look)
        self.assertEqual((offer["style"], offer["photo"]["style"]), (film_style.USUAL, "konak"))
        self.assertEqual(offer["photo"]["choices"]["look"]["parts"], self.look["parts"])
        self.assertNotIn("parts", offer["offers"]["konak"]["choices"]["look"])
        self.assertEqual(offer["photo"]["look"], self.look)
        for bad in ({"facade": "konak"}, {"facade": "modern", "parts": {"wall": "brick"}}, {"parts": {}}, "konak"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                brief.film_offer(AVLU, bad)

    def test_the_film_takes_the_house_and_the_source_plan_stays(self):
        before = digest(AVLU)
        plan = brief.prepare(AVLU, "", {"kind": "edit", "film": "konak", "look": self.look})["plan"]
        self.assertEqual(digest(AVLU), before)
        validate(plan)
        self.assertEqual((plan["film"], plan["look"]["facade"], plan["look"]["parts"]),
                         ("konak", "konak", self.look["parts"]))
        for key in ("walls", "openings", "rooms"):  # the film lowers its windows, the saved plan keeps them
            self.assertEqual([f[key] for f in plan["floors"]], [f[key] for f in AVLU["floors"]])
        # The saved plan opens on it again.
        again = brief.film_offer(plan)
        self.assertEqual(again["photo"]["look"], self.look)
        self.assertEqual(again["kept"], [])
        # Its card chosen again keeps the parts; the ready-made card of the same house drops them.
        kept = brief.prepare(plan, "", {"kind": "edit", "film": "konak", "look": self.look})["plan"]
        self.assertEqual(kept["look"], plan["look"])
        plain = brief.prepare(plan, "", {"kind": "edit", "film": "konak"})["plan"]
        self.assertNotIn("parts", plain["look"])


class Server(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=None))
        self.server = self.enterContext(make_server(root, 0))
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.home = f"127.0.0.1:{self.server.server_port}"
        self.root = root

    def post(self, path, body, origin=True):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=10)
        try:
            raw = body if isinstance(body, bytes) else json.dumps(body).encode()
            conn.request("POST", path, raw, {"Origin": "http://" + self.home} if origin else {})
            reply = conn.getresponse()
            return reply.status, json.loads(reply.read())
        finally:
            conn.close()

    def wait(self, job):
        for _ in range(200):
            state = self.post("/api/ai/house/poll", {"job": job})[1]
            if state["stage"] != "reading":
                return state
            time.sleep(0.02)
        self.fail("still reading")

    def test_one_photo_is_read_after_consent_and_not_kept(self):
        files = sorted(p.name for p in self.root.rglob("*"))
        url = "/api/ai/house?provider=claude"
        with patch("planfilm.agents.providers.validate"), patch.object(creative, "_ask", return_value=ANSWER) as ask:
            self.assertEqual(self.post(url, photo())[0], 400)
            self.assertEqual(self.post(url + "&consent=1", photo(), origin=False)[0], 403)
            self.assertEqual(self.post(url + "&consent=1", b"not a picture")[0], 400)
            ask.assert_not_called()
            status, reply = self.post(url + "&consent=1", photo())
            self.assertEqual(status, 202)
            state = self.wait(reply["job"])
        self.assertEqual((state["stage"], state["result"]["film"]), ("done", "konak"))
        self.assertNotIn("plan", state["result"])
        with patch("planfilm.agents.providers.validate"), patch.object(creative, "_ask", return_value={**ANSWER, "shape": SHAPE}):
            state = self.wait(self.post(url + "&consent=1&plan=1", photo())[1]["job"])
        self.assertEqual(len(state["result"]["plan"]["floors"]), 2)
        self.assertEqual(sorted(p.name for p in self.root.rglob("*")), files)
        self.assertEqual(self.post("/api/ai/house/poll", {"job": "0" * 48})[0], 400)

    def test_a_new_photo_stops_the_one_before(self):
        seen, go = [], threading.Event()

        def ask(_provider, _prompt, _images, cancel):
            seen.append(cancel)
            go.wait(5)
            return ANSWER

        with patch("planfilm.agents.providers.validate"), patch.object(creative, "_ask", side_effect=ask):
            first = self.post("/api/ai/house?provider=codex&consent=1", photo())[1]["job"]
            while not seen:
                time.sleep(0.01)
            second = self.post("/api/ai/house?provider=codex&consent=1", photo())[1]["job"]
            self.assertTrue(seen[0].is_set())
            self.assertEqual(self.post("/api/ai/house/poll", {"job": first})[0], 400)
            self.assertEqual(self.post("/api/ai/house/cancel", {"job": second})[0], 200)
            go.set()
            self.assertEqual(self.wait(second)["stage"], "cancelled")

    def test_a_failure_tells_the_page_why(self):
        with patch("planfilm.agents.providers.validate", side_effect=ValueError("Claude Code oturumu kapalı.")):
            job = self.post("/api/ai/house?provider=claude&consent=1", photo())[1]["job"]
            self.assertEqual(self.wait(job)["message"], "Claude Code oturumu kapalı.")


if __name__ == "__main__":
    unittest.main()
