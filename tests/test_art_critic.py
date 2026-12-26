"""Offline art critic: plan-versus-drawing evidence and Blender draft frame review."""

import base64
import copy
import json
import math
import unittest
from io import BytesIO
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from planfilm.agents.contract import validate
from planfilm.agents.art_critic import assess, review_frames

REFERENCE = Path(__file__).resolve().parents[1] / "reference"
PPM = 40
ORIGIN = (20, 20)


def house():
    """A consistent furnished 10 x 6 m house with one entry and two inner doors."""
    walls = [
        [0, 0, 10, 0, 0.15],
        [10, 0, 10, 6, 0.15],
        [0, 6, 10, 6, 0.15],
        [0, 0, 0, 6, 0.15],
        [6, 0, 6, 6, 0.15],
        [6, 3.6, 10, 3.6, 0.15],
    ]
    openings = [
        {"wall": 0, "kind": "door", "offset": 2.0, "width": 1.0, "sill": 0, "height": 2.18},
        {"wall": 4, "kind": "door", "offset": 1.8, "width": 0.9, "sill": 0, "height": 2.18},
        {"wall": 4, "kind": "door", "offset": 4.8, "width": 0.8, "sill": 0, "height": 2.18},
        {"wall": 0, "kind": "window", "offset": 8.0, "width": 1.2, "sill": 0.86, "height": 1.38},
        {"wall": 3, "kind": "window", "offset": 2.0, "width": 1.5, "sill": 0.86, "height": 1.38},
    ]
    rooms = [
        {"name": "Salon", "kind": "living", "rect": [0, 0, 6, 4]},
        {"name": "Mutfak", "kind": "kitchen", "rect": [0, 4, 6, 2]},
        {"name": "Yatak odası", "kind": "bedroom", "rect": [6, 0, 4, 3.6]},
        {"name": "Banyo", "kind": "bath", "rect": [6, 3.6, 4, 2.4]},
    ]
    items = [
        {"kind": "sofa", "rotation": 90, "rect": [0.4, 1.2, 0.9, 2.0]},
        {"kind": "rug", "rotation": 0, "rect": [1.4, 1.5, 1.2, 1.5]},
        {"kind": "coffee", "rotation": 0, "rect": [1.7, 1.8, 0.6, 0.9]},
        {"kind": "table", "rotation": 0, "rect": [3.4, 2.4, 1.4, 0.9]},
        {"kind": "chair", "rotation": 0, "rect": [3.85, 1.85, 0.5, 0.5]},
        {"kind": "chair", "rotation": 180, "rect": [3.85, 3.35, 0.5, 0.5]},
        {"kind": "counter", "rotation": 0, "rect": [0.2, 5.2, 3.0, 0.6]},
        {"kind": "bed", "rotation": 0, "rect": [7.4, 0.2, 1.6, 2.0]},
        {"kind": "cabinet", "rotation": 90, "rect": [9.3, 2.4, 0.6, 1.0]},
        {"kind": "toilet", "rotation": 0, "rect": [9.2, 4.0, 0.6, 0.7]},
        {"kind": "sink", "rotation": 0, "rect": [7.0, 5.3, 0.6, 0.5]},
        {"kind": "shower", "rotation": 0, "rect": [9.0, 5.0, 0.9, 0.9]},
    ]
    floor = {
        "name": "Zemin",
        "height": 2.8,
        "walls": walls,
        "rooms": rooms,
        "openings": openings,
        "items": items,
        "source_box": [ORIGIN[0], ORIGIN[1], 10 * PPM, 6 * PPM],
        "px_per_m": PPM,
    }
    return {"version": 1, "name": "Deneme", "floors": [floor], "tour": {"entry": 0}}


def px(x, y):
    return ORIGIN[0] + x * PPM, ORIGIN[1] + y * PPM


def drawing(floor):
    """Black walls with door gaps and thin grey furniture outlines, as in a plan sheet."""
    image = Image.new("RGB", (440, 280), "white")
    draw = ImageDraw.Draw(image)
    walls = floor["walls"]
    for x1, y1, x2, y2, t in walls:
        draw.line([px(x1, y1), px(x2, y2)], fill="black", width=round(t * PPM))
    for o in floor["openings"]:
        if o["kind"] == "window":
            continue
        x1, y1, x2, y2, t = walls[o["wall"]]
        length = math.dist((x1, y1), (x2, y2))
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        a, b = o["offset"] - o["width"] / 2, o["offset"] + o["width"] / 2
        p, q = px(x1 + ux * a, y1 + uy * a), px(x1 + ux * b, y1 + uy * b)
        pad = t * PPM
        draw.rectangle(
            [
                min(p[0], q[0]) - pad * abs(uy),
                min(p[1], q[1]) - pad * abs(ux),
                max(p[0], q[0]) + pad * abs(uy),
                max(p[1], q[1]) + pad * abs(ux),
            ],
            fill="white",
        )
    for item in floor["items"]:
        x, y, w, h = item["rect"]
        draw.rectangle([px(x, y), px(x + w, y + h)], outline=(60, 60, 60), width=1)
    return png(image)


def png(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def data_url(array):
    return "data:image/png;base64," + base64.b64encode(png(Image.fromarray(array))).decode()


def overview(hole=False):
    image = np.full((144, 256, 3), 255, np.uint8)
    image[36:108, 60:196] = (230, 140, 60)
    if hole:
        image[60:84, 110:140] = (150, 150, 150)
    return image


class AssessTests(unittest.TestCase):
    def check_contract(self, result):
        json.dumps(result, allow_nan=False)
        self.assertEqual(set(result), {"score", "issues", "review", "metrics"})
        self.assertIs(type(result["score"]), int)
        self.assertTrue(0 <= result["score"] <= 100)
        self.assertIs(type(result["review"]), bool)
        self.assertTrue(all(isinstance(s, str) for s in result["issues"]))
        self.assertIsInstance(result["metrics"], dict)

    def test_consistent_furnished_house_matches_its_drawing(self):
        plan = house()
        validate(plan)
        result = assess(drawing(plan["floors"][0]), plan)
        self.check_contract(result)
        floor = result["metrics"]["floors"][0]
        self.assertTrue(result["metrics"]["source_checked"])
        self.assertGreater(floor["source_alignment"], 0.8)
        self.assertLess(floor["missing_wall_m"], 0.5)
        self.assertGreaterEqual(result["score"], 85, result["issues"])
        self.assertFalse(result["review"], result["issues"])

    def test_partition_present_in_drawing_but_missing_in_model(self):
        plan = house()
        source = drawing(plan["floors"][0])
        good = assess(source, plan)
        del plan["floors"][0]["walls"][5]
        result = assess(source, plan)
        self.check_contract(result)
        self.assertGreaterEqual(result["metrics"]["floors"][0]["missing_wall_m"], 2.5)
        self.assertTrue(any("kalın bir duvar" in s for s in result["issues"]), result["issues"])
        self.assertTrue(any("duvarsız sınır" in s for s in result["issues"]), result["issues"])
        self.assertTrue(result["review"])
        self.assertLess(result["score"], good["score"])

    def test_furnishing_alternatives_rank_without_changing_architecture(self):
        plan = house()
        good = assess(None, plan)
        crowded = copy.deepcopy(plan)
        crowded["floors"][0]["items"].append(
            {"kind": "sofa", "rotation": 0, "rect": [7.6, 0.6, 1.2, 1.0]}
        )
        worse = assess(None, crowded)
        self.check_contract(worse)
        self.assertEqual(
            worse["metrics"]["architecture_score"], good["metrics"]["architecture_score"]
        )
        self.assertLess(worse["metrics"]["furnishing_score"], good["metrics"]["furnishing_score"])
        self.assertLess(worse["score"], good["score"])
        self.assertTrue(any("üst üste" in s for s in worse["issues"]), worse["issues"])

    def test_disjoint_numbered_room_and_orphan_ensuite(self):
        plan = house()
        floor = plan["floors"][0]
        floor["items"] = []
        floor["rooms"] = [
            {"name": "Salon", "kind": "living", "rect": [0, 0, 6, 6]},
            {"name": "Oda 1", "kind": "other", "rect": [6, 0, 4, 1.5]},
            {"name": "Ebeveyn banyosu", "kind": "bath", "rect": [6, 1.5, 4, 2.1]},
            {"name": "Oda 1", "kind": "other", "rect": [6, 3.6, 4, 2.4]},
        ]
        result = assess(None, plan)
        self.check_contract(result)
        self.assertEqual(result["metrics"]["floors"][0]["disjoint_groups"], 1)
        self.assertTrue(any("Oda 1 birbirinden kopuk 2" in s for s in result["issues"]))
        self.assertTrue(any("Ebeveyn banyosu bitişiğinde" in s for s in result["issues"]))
        self.assertEqual(result["metrics"]["bedrooms"], 0)
        self.assertTrue(result["review"])

    def test_detached_wall_is_reported_by_one_based_index(self):
        plan = house()
        plan["floors"][0]["walls"].append([2.0, 1.0, 3.0, 1.0, 0.1])
        result = assess(None, plan)
        self.assertEqual(result["metrics"]["floors"][0]["detached_walls"], 1)
        self.assertTrue(
            any("Duvar 7" in s and "bağlı değil" in s for s in result["issues"]), result["issues"]
        )

    def test_approximate_and_oblique_floors_always_need_review(self):
        plan = house()
        plan["floors"][0].update(approximate=True, oblique=True)
        result = assess(None, plan)
        self.assertTrue(result["review"])
        self.assertTrue(any("Eğik" in s for s in result["issues"]))
        self.assertTrue(any("yaklaşık okundu" in s for s in result["issues"]))

    def test_malformed_inputs_never_raise(self):
        result = assess(b"this is definitely not an image file", house())
        self.check_contract(result)
        self.assertTrue(any("okunamadı" in s for s in result["issues"]))
        self.assertFalse(result["metrics"]["source_checked"])
        for plan in (None, {}, {"floors": []}, {"floors": [None, {"name": 5, "walls": [["a"]]}]}):
            self.check_contract(assess(None, plan))
        broken = house()
        broken["floors"][0]["rooms"].append({"name": "X", "kind": "bedroom", "rect": [1, 2, -3]})
        broken["floors"][0]["openings"].append(
            {"wall": 99, "kind": "door", "offset": 1, "width": 1}
        )
        self.check_contract(assess(None, broken))


@unittest.skipUnless((REFERENCE / "10-model.json").is_file(), "reference evidence missing")
class ReferenceAssessTests(unittest.TestCase):
    def load(self, stem):
        plan = json.loads((REFERENCE / f"{stem}-model.json").read_text(encoding="utf-8"))
        return plan, (REFERENCE / f"{stem}-drawing.png").read_bytes()

    def test_wing_plan_with_split_rooms_and_missing_bedrooms(self):
        plan, raw = self.load("10")
        result = assess(None, plan)
        floor = result["metrics"]["floors"][0]
        self.assertTrue(result["review"])
        self.assertTrue(floor["oblique"])
        self.assertGreaterEqual(floor["disjoint_groups"], 1)
        self.assertTrue(any("Ebeveyn banyosu" in s for s in result["issues"]), result["issues"])
        self.assertTrue(any("birleşmiş" in s for s in result["issues"]), result["issues"])
        self.assertTrue(any("Garaj" in s and "kapı" in s for s in result["issues"]))
        traced = assess(raw, plan)
        json.dumps(traced, allow_nan=False)
        self.assertTrue(traced["review"])

    def test_cottage_with_furniture_stub_and_counter_strip(self):
        plan, raw = self.load("02")
        for result in (assess(None, plan), assess(raw, plan)):
            json.dumps(result, allow_nan=False)
            self.assertTrue(
                any("Duvar 7" in s and "kalın" in s for s in result["issues"]), result["issues"]
            )
            self.assertTrue(any("Oda 1" in s and "genişliğinde" in s for s in result["issues"]))
            self.assertLess(result["score"], 100)


class FrameTests(unittest.TestCase):
    def test_blank_frame_is_rejected(self):
        result = review_frames(
            [{"frame": 1, "src": data_url(np.full((144, 256, 3), 128, np.uint8))}], {}
        )
        self.assertTrue(result["review"])
        self.assertEqual(result["metrics"]["frames"][0]["shot"], "blank")
        self.assertTrue(any("boş" in s for s in result["issues"]))

    def test_close_wall_blocks_an_interior_shot(self):
        image = np.zeros((144, 256, 3), np.uint8)
        image[:, :140] = (220, 200, 170)
        stripes = np.where((np.arange(116) // 2) % 2 == 0, 40, 200).astype(np.uint8)
        image[:, 140:] = stripes[None, :, None]
        result = review_frames([{"frame": 700, "src": data_url(image)}], house())
        json.dumps(result, allow_nan=False)
        frame = result["metrics"]["frames"][0]
        self.assertEqual(frame["shot"], "interior")
        self.assertGreaterEqual(frame["blocked"], 0.3)
        self.assertTrue(any(s.startswith("Kare 700") and "yakın" in s for s in result["issues"]))
        self.assertTrue(result["review"])

    def test_a_black_hole_is_rejected_unless_the_light_is_meant_to_be_dark(self):
        rng = np.random.default_rng(1)
        image = rng.integers(120, 230, (144, 256, 1), np.uint8).repeat(3, 2)
        image[80:, 60:160] = rng.integers(0, 18, (64, 100, 1), np.uint8)
        frames = [{"frame": 7, "src": data_url(image)}]
        result = review_frames(frames, house())
        self.assertTrue(result["review"])
        self.assertTrue(any("siyah" in s for s in result["issues"]), result["issues"])
        self.assertGreater(result["metrics"]["frames"][0]["brightness"], 0.4)
        image[80:, 60:160], image[:, :40] = 170, rng.integers(0, 18, (144, 40, 1), np.uint8)
        edge = review_frames([{"frame": 7, "src": data_url(image)}], house())
        self.assertGreater(edge["metrics"]["frames"][0]["crushed"], 0.14)
        self.assertFalse(any("dokusu" in s for s in edge["issues"]), edge["issues"])
        evening = review_frames(frames, house() | {"look": {"light": "dusk"}})
        self.assertFalse(any("siyah" in s for s in evening["issues"]), evening["issues"])

    def test_dark_gaps_between_leaves_are_no_black_hole(self):
        rng = np.random.default_rng(1)
        image = rng.integers(120, 230, (144, 256, 1), np.uint8).repeat(3, 2)
        image[np.add.outer(np.arange(144), np.arange(256)) % 6 < 2] = 5
        result = review_frames([{"frame": 7, "src": data_url(image)}], house())
        self.assertLess(result["metrics"]["frames"][0]["crushed"], 0.01)
        self.assertFalse(any("siyah" in s for s in result["issues"]), result["issues"])

    def test_the_film_says_where_its_camera_stands(self):
        rng = np.random.default_rng(1)
        image = rng.integers(60, 230, (144, 256, 1), np.uint8).repeat(3, 2)
        for shot in ("exterior", "interior"):
            result = review_frames([{"frame": 7, "shot": shot, "src": data_url(image)}], house())
            self.assertEqual(result["metrics"]["frames"][0]["shot"], shot)

    def test_overview_is_not_judged_as_an_interior(self):
        clean = review_frames([{"frame": None, "src": data_url(overview())}], {})
        frame = clean["metrics"]["frames"][0]
        self.assertEqual(frame["shot"], "overview")
        self.assertFalse(any("boşluk" in s for s in clean["issues"]), clean["issues"])
        self.assertFalse(any("boş duvar" in s for s in clean["issues"]))
        holed = review_frames([{"frame": None, "src": data_url(overview(hole=True))}], {})
        self.assertTrue(any("Görsel 1" in s and "boşluk" in s for s in holed["issues"]))

    def test_plan_intro_lines_are_recognised(self):
        image = Image.new("RGB", (256, 144), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle([40, 20, 216, 124], outline="black", width=2)
        draw.line([128, 20, 128, 124], fill="black", width=2)
        draw.line([40, 70, 128, 70], fill="black", width=2)
        src = "data:image/png;base64," + base64.b64encode(png(image)).decode()
        result = review_frames([{"frame": 155, "src": src}], {})
        self.assertEqual(result["metrics"]["frames"][0]["shot"], "plan")

    def test_repeated_frames_and_unknown_sources(self):
        src = data_url(overview())
        images = [
            {"frame": 1, "src": src},
            {"frame": 2, "src": src},
            {"frame": 3, "src": "http://example.invalid/frame.png"},
            {"frame": 4, "src": "data:text/html;base64,PGI+"},
            {"frame": 5, "src": "data:image/png;base64,!!!"},
            "not a frame",
        ]
        result = review_frames(images, {})
        json.dumps(result, allow_nan=False)
        self.assertEqual(result["metrics"]["skipped"], 4)
        self.assertEqual(result["metrics"]["repeated"], 1)
        self.assertTrue(any("neredeyse aynı" in s for s in result["issues"]))
        self.assertTrue(result["review"])
        empty = review_frames(None, None)
        self.assertEqual(empty["score"], 0)
        self.assertTrue(empty["review"])


@unittest.skipUnless((REFERENCE / "10-iso0.png").is_file(), "reference renders missing")
class ReferenceFrameTests(unittest.TestCase):
    def test_reference_renders_get_their_shot_type(self):
        names = ("10-iso0", "10-walk1", "02-walk2", "10-walk2")
        images = [
            {
                "frame": n,
                "src": "data:image/png;base64,"
                + base64.b64encode((REFERENCE / f"{name}.png").read_bytes()).decode(),
            }
            for n, name in enumerate(names, 1)
        ]
        plan = json.loads((REFERENCE / "10-model.json").read_text(encoding="utf-8"))
        result = review_frames(images, plan)
        json.dumps(result, allow_nan=False)
        shots = [f["shot"] for f in result["metrics"]["frames"]]
        self.assertEqual(shots, ["overview", "exterior", "interior", "interior"])
        self.assertEqual(result["metrics"]["repeated"], 0)


if __name__ == "__main__":
    unittest.main()
