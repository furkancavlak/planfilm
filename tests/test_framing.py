"""Director review: named-room requests use the composer, seating leads, TVs never
show their back, authored cameras survive, and daylight enters only by real glazing."""

import copy
import math
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from planfilm.agents import brief
from planfilm.agents.contract import validate
from planfilm.camera import cinematography
from planfilm.shared import orient

WALLS = [[0, 0, 4, 0, 0.2], [4, 0, 4, 5.5, 0.2], [4, 5.5, 0, 5.5, 0.2], [0, 5.5, 0, 0, 0.2]]


def salon(items=None, camera=None):
    """A living room: sofa on the top wall facing a TV on the bottom wall, glazing at the left."""
    level = dict(
        name="Zemin",
        height=3.0,
        walls=copy.deepcopy(WALLS),
        rooms=[dict(name="Salon", kind="living", rect=[0, 0, 4, 5.5])],
        openings=[
            dict(kind="window", wall=3, offset=3.9, width=1.6),
            dict(kind="door", wall=1, offset=4.5, width=0.9),
        ],
        items=items
        if items is not None
        else [
            dict(kind="rug", rotation=0, rect=[1.0, 1.5, 2.0, 1.6]),
            dict(kind="sofa", rotation=0, rect=[0.9, 0.45, 2.2, 0.9]),
            dict(kind="coffee", rotation=0, rect=[1.5, 1.8, 1.0, 0.5]),
            dict(kind="chair", rotation=90, rect=[3.0, 2.2, 0.75, 0.75]),
            dict(kind="tv", rotation=180, rect=[1.2, 4.85, 1.6, 0.4]),
        ],
    )
    if camera is not None:
        level["camera"] = camera
    plan = dict(version=1, name="Salon", floors=[level])
    validate(plan)
    return plan


def yaw(eye, target):
    return cinematography.bearing(eye, target)


class Composition(unittest.TestCase):
    def setUp(self):
        self.level = salon()["floors"][0]
        self.room = self.level["rooms"][0]

    def test_lead_piece_is_the_sofa_not_the_screen(self):
        index = cinematography.lead_item(self.level, self.room)
        self.assertEqual(self.level["items"][index]["kind"], "sofa")
        self.assertGreater(cinematography.SUBJECT["sofa"], 5 * cinematography.SUBJECT["tv"])

    def test_back_of_a_television_is_penalised(self):
        items = [dict(kind="tv", rotation=0, rect=[1.4, 2.6, 1.2, 0.3])]  # Faces +y.
        level = salon(items)["floors"][0]
        behind = cinematography.assess(level, (2.0, 0.9, 1.42), 180, 21)
        facing = cinematography.assess(level, (2.0, 4.6, 1.42), 0, 21)
        self.assertGreaterEqual(behind["screen"], 0.6)
        self.assertGreater(behind["screen"], facing["screen"] + 0.5)
        self.assertGreater(facing["score"], behind["score"])

    def test_seating_outranks_a_facing_television(self):
        items = [i for i in self.level["items"] if i["kind"] in ("sofa", "tv")]
        level = dict(self.level, items=items)
        eye = (2.0, 2.9, 1.42)
        sofa = cinematography.assess(level, eye, 0, 21, self.room)
        screen = cinematography.assess(level, eye, 180, 21, self.room)
        self.assertGreater(sofa["lead"], 0.5)
        self.assertGreater(screen["screen"], 0)
        self.assertGreater(sofa["score"], screen["score"] + 1)

    def test_still_holds_the_sofa_and_never_the_back_of_the_screen(self):
        shot = cinematography.still(self.level, self.room)
        self.assertIsNotNone(shot)
        metrics = cinematography.assess(
            self.level, shot.eye, yaw(shot.eye, shot.target), shot.lens, self.room
        )
        self.assertGreater(metrics["lead"], 0)
        self.assertLess(metrics["screen"], 0.6)
        self.assertLess(metrics["blank"], 0.45)

    def test_assess_keeps_its_original_signature(self):
        metrics = cinematography.assess(self.level, (2.0, 3.9, 1.42), 0)
        for key in ("blank", "depth", "glazing", "subjects", "clipping", "score"):
            self.assertIn(key, metrics)


class Daylight(unittest.TestCase):
    def setUp(self):
        self.level = salon()["floors"][0]

    def test_only_real_exterior_glazing_is_lit(self):
        found = cinematography.windows(self.level)
        self.assertEqual(len(found), 1)
        (window,) = found
        self.assertAlmostEqual(window["centre"][0], 0)
        self.assertAlmostEqual(window["centre"][1], 1.6)
        self.assertAlmostEqual(window["inward"][0], 1.0)
        self.assertAlmostEqual(window["inward"][1], 0.0)
        self.assertEqual(window["room"], 0)
        shared = copy.deepcopy(self.level)
        shared["rooms"].append(dict(name="Yatak odası", kind="bedroom", rect=[4, 0, 3, 5.5]))
        shared["openings"].append(dict(kind="window", wall=1, offset=1.5, width=0.9))
        # A window between two indoor rooms has no sky side; it is not guessed.
        self.assertEqual(len(cinematography.windows(shared)), 1)
        blind = dict(
            self.level, openings=[o for o in self.level["openings"] if o["kind"] != "window"]
        )
        self.assertEqual(cinematography.windows(blind), [])
        self.assertIsNone(cinematography.sun_ray(blind))

    def test_sun_enters_through_the_glazing_and_turns_with_the_plan(self):
        ray = cinematography.sun_ray(self.level, self.level["rooms"][0])
        self.assertLess(ray[2], 0)
        self.assertAlmostEqual(math.hypot(*ray), 1, places=9)
        px, py = ray[0], -ray[1]  # Back to plan axes.
        size = math.hypot(px, py)
        self.assertAlmostEqual(px / size, math.cos(math.radians(cinematography.SUN_RAKE)), places=6)
        plan = salon()
        for quarter in (1, 2, 3):
            with self.subTest(quarter=quarter):
                level = orient.Frame.of(plan, quarter).plan(plan)["floors"][0]
                turned = cinematography.sun_ray(level, level["rooms"][0])
                tx, ty = turned[0], -turned[1]
                ex, ey = px, py
                for _ in range(quarter):
                    ex, ey = -ey, ex
                self.assertAlmostEqual(tx, ex, places=6)
                self.assertAlmostEqual(ty, ey, places=6)
                self.assertAlmostEqual(turned[2], ray[2], places=9)


class NamedRoomBrief(unittest.TestCase):
    PROMPT = "Salon sinematik iç mekan"

    def test_named_room_uses_the_cinematic_composer(self):
        plan = salon()
        original = copy.deepcopy(plan)
        result = brief.prepare(plan, self.PROMPT, {})
        self.assertEqual(result["settings"]["room"], "Salon")
        self.assertEqual(result["settings"]["quality"], "cinema")
        level = plan["floors"][0]
        shot = cinematography.still(level, level["rooms"][0])
        camera = result["plan"]["floors"][0]["camera"]
        self.assertEqual(camera["eye"], [round(v, 4) for v in shot.eye])
        self.assertEqual(camera["target"], [round(v, 4) for v in shot.target])
        self.assertEqual(camera["lens"], shot.lens)
        self.assertEqual(plan, original)
        validate(result["plan"])

    def test_sound_authored_camera_in_the_room_is_kept(self):
        authored = dict(eye=[2.0, 3.9, 1.42], target=[2.0, 0.9, 1.0], lens=21)
        result = brief.prepare(salon(camera=copy.deepcopy(authored)), self.PROMPT, {})
        self.assertEqual(result["settings"]["room"], "Salon")
        self.assertEqual(result["plan"]["floors"][0]["camera"], authored)

    def test_authored_camera_dominated_by_the_screen_is_recomposed(self):
        authored = dict(eye=[2.0, 3.9, 1.42], target=[2.0, 6.0, 1.3], lens=21)
        result = brief.prepare(salon(camera=copy.deepcopy(authored)), self.PROMPT, {})
        camera = result["plan"]["floors"][0]["camera"]
        self.assertNotEqual(camera, authored)
        x, y, _ = camera["eye"]
        self.assertTrue(0 <= x <= 4 and 0 <= y <= 5.5)
        self.assertEqual(result["settings"]["room"], "Salon")

    def test_unusable_composition_falls_back_to_the_glide(self):
        outside = cinematography.Still((9.0, 9.0, 1.42), (8.0, 8.0, 1.0), 21, 3.0, 1.0)
        glide = SimpleNamespace(start=(2.0, 3.9, 1.4), target=(2.0, 1.0, 1.0), lens=24)
        with (
            patch.object(cinematography, "still", return_value=outside),
            patch("planfilm.camera.explore._glide", return_value=glide),
        ):
            result = brief.prepare(salon(), self.PROMPT, {})
        self.assertEqual(
            result["plan"]["floors"][0]["camera"],
            dict(eye=[2.0, 3.9, 1.4], target=[2.0, 1.0, 1.0], lens=24),
        )
        self.assertEqual(result["settings"]["room"], "Salon")

    def test_no_camera_keeps_the_floor_view_with_a_turkish_notice(self):
        with (
            patch.object(cinematography, "still", return_value=None),
            patch("planfilm.camera.explore._glide", return_value=None),
        ):
            result = brief.prepare(salon(), self.PROMPT, {})
        self.assertIsNone(result["settings"]["room"])
        self.assertNotIn("camera", result["plan"]["floors"][0])
        self.assertTrue(any("uygun kamera bulunamadı" in w for w in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
