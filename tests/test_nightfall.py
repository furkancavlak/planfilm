"""The closing view in which day turns into evening (lighting/nightfall.py)."""

import json
import unittest
from pathlib import Path

from planfilm import film_style
from planfilm.camera import edit, film_shots
from planfilm.lighting import nightfall, settings

PLAN = json.loads((Path(__file__).resolve().parents[1] / "examples" / "avlu.json").read_text(encoding="utf-8"))


def plan(**changes):
    return film_style.dress(film_style.apply({**PLAN, "film": "villa", **changes}))


def lit(time):
    out = plan()
    out["look"]["light"] = time
    return out


class NightfallTests(unittest.TestCase):
    def test_only_films_by_day_end_in_the_evening(self):
        for time, evening in (("day", True), ("golden", True), ("morning", False), ("dusk", False), ("night", False)):
            with self.subTest(time=time):
                p = lit(time)
                cuts = edit.setups(p)
                self.assertEqual(cuts[-1].frames, film_shots.EVENING if evening else film_shots.CLOSING)
                self.assertEqual(nightfall.shot(p, cuts), cuts[-1] if evening else None)

    def test_the_plain_film_and_an_owners_list_keep_the_day(self):
        self.assertFalse(film_style.nightfall({**PLAN, "film": "sade"}))
        self.assertFalse(film_style.nightfall({**PLAN, "edit": [{"subject": "exterior"}]}))
        self.assertFalse(film_style.nightfall({**PLAN, "look": {"light": "dusk"}}))
        self.assertTrue(film_style.nightfall(PLAN))

    def test_the_shot_is_as_long_as_the_evening(self):
        self.assertEqual(film_shots.EVENING, nightfall.FRAMES)
        self.assertLess(max(nightfall.END, nightfall.ROOMS[1], nightfall.GARDEN, nightfall.BULBS + 58), nightfall.FRAMES - 11)

    def test_it_starts_with_the_light_of_the_day(self):
        for time in ("day", "golden"):
            p = lit(time)
            day, first = settings.scene_light(p, False), nightfall.light(p, 0)
            for key, value in day.items():
                if key == "power":
                    self.assertAlmostEqual(first[key], value, delta=0.02 * value)
                else:
                    self.assertEqual(first[key], value, key)

    def test_the_sun_sinks_and_goes_out_without_a_jump(self):
        for time in ("day", "golden"):
            p = lit(time)
            ways = [nightfall.light(p, i) for i in range(nightfall.FRAMES)]
            for a, b in zip(ways, ways[1:]):
                self.assertLessEqual(b["elevation"], a["elevation"])
                self.assertLessEqual(b["power"], a["power"] + 1e-9)
                self.assertLess(a["power"] - b["power"], 0.6)
                self.assertLess(abs(a["exposure"] - b["exposure"]), 0.08)
                self.assertLess(max(abs(x - y) for x, y in zip(a["tint"], b["tint"])), 0.05)
            self.assertEqual(ways[-1]["power"], 0)
            self.assertLess(ways[-1]["elevation"], 0)
            self.assertLess(ways[-1]["sky"] * ways[-1]["exposure"], ways[0]["sky"] * ways[0]["exposure"])

    def test_the_sun_is_down_before_the_garden_is_lit(self):
        p = lit("day")
        self.assertEqual(nightfall.light(p, nightfall.GARDEN)["power"], 0)
        self.assertGreater(nightfall.dark(nightfall.ROOMS[0]), 0.75)

    def test_rooms_are_lit_one_after_another(self):
        for count in range(1, 14):
            rooms = [(i // 5, i % 5) for i in range(count)]
            when = nightfall.moments(rooms * 2)
            self.assertEqual(set(when), set(rooms))
            self.assertEqual(len(set(when.values())), count)
            self.assertTrue(all(nightfall.ROOMS[0] <= t <= nightfall.ROOMS[1] for t in when.values()))
        self.assertEqual(nightfall.moments([]), {})

    def test_a_lamp_stays_on(self):
        self.assertEqual(nightfall.on(100, 100), 0)
        self.assertEqual(nightfall.on(100, 100 + nightfall.FADE), 1)
        self.assertEqual(nightfall.on(100, nightfall.FRAMES), 1)


if __name__ == "__main__":
    unittest.main()
