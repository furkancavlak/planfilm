"""The finished film's evening lights, without Blender or installed models."""

import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import scene_stubs

from planfilm.furniture import packs
from planfilm.lighting import lamps


class Bulbs(unittest.TestCase):
    def test_only_evening_uses_the_lamps_and_panel_rules(self):
        times = ("morning", "day", "golden", "dusk", "night")
        self.assertEqual([t for t in times if lamps.evening(t)], ["dusk", "night"])

    def test_stone_house_bulbs_sit_inside_the_lit_end_of_each_model(self):
        pack = packs.load({"pack": "tasev"})
        bulbs = lamps.bulbs(pack, 5)
        table, floor, pendant = (bulbs[name][1] for name in ("abajur", "lamba", "sarkit"))
        self.assertTrue(0 < table < floor < pendant)
        self.assertAlmostEqual(pendant, 11)
        for name in ("abajur", "lamba", "sarkit"):
            bulb, watts = bulbs[name]
            start, end = bulb.fade
            with self.subTest(name=name):
                self.assertTrue(0 < bulb.height < 1)
                self.assertTrue(0 < bulb.radius < min(pack["assets"][name]["size_m"]) / 2)
                if name == "sarkit":
                    self.assertLessEqual(bulb.height, end)
                    self.assertLess(end, start)
                else:
                    self.assertGreaterEqual(bulb.height, end)
                    self.assertGreater(end, start)
                self.assertAlmostEqual(lamps.bulbs(pack, 6)[name][1], watts * 6 / 5)

    def test_multiple_slots_share_one_bulb_and_respect_the_record(self):
        pack = {
            "slots": {
                "island_pendant": ["a", "b"], "pendant": ["a"], "living_ceiling": ["c"], "chair": ["d"]
            },
            "assets": {"a": {"light": 1.5}, "b": {"light": 0}, "c": {}, "d": {}},
        }
        bulbs = lamps.bulbs(pack, 5)
        self.assertEqual(set(bulbs), {"a", "c"})
        self.assertAlmostEqual(bulbs["a"][1], 1.5 * bulbs["c"][1])
        self.assertEqual(lamps.bulbs(pack, 0), {})


class Film(unittest.TestCase):
    def test_only_a_placed_film_lamp_gets_a_light_and_its_own_material(self):
        class Piece(dict):
            type = "MESH"
            hide_render = False
            bound_box = [(0, 0, 0.5)]

        scene_stubs.isolate(self, "furniture.blend_soft")
        furniture = scene_stubs.load("furniture.blend_packs")
        lighting = scene_stubs.load("lighting.blend_lamps")
        plan = {"pack": "tasev", "floors": []}
        model = SimpleNamespace(pack=packs.load(plan), item_id=1, materials={}, group=MagicMock())
        self.enterContext(patch.object(furniture, "template", return_value=dict(mesh=None, triangles=1)))
        scene = MagicMock()
        scene.objects = []
        shared = MagicMock()
        for film in (False, True):
            model.film = film
            obj = Piece()
            obj.material_slots = [SimpleNamespace(material=shared, link="DATA")]
            furniture.bpy.data.objects.new.return_value = obj
            scene.objects.append(furniture.exact(model, dict(model="abajur", rect=[0, 0, 0.34, 0.34])))

        data = lighting.bpy.data
        data.objects.new.return_value = MagicMock()
        for time in ("morning", "day", "golden"):
            self.assertEqual(lighting.setup(scene, plan, time), {})
        data.lights.new.assert_not_called()
        shared.copy.assert_not_called()
        lighting.setup(scene, plan, "night")
        data.lights.new.assert_called_once_with("Pack lamp", "POINT")
        dark, lit = scene.objects
        self.assertIs(data.objects.new.return_value.parent, lit)
        self.assertAlmostEqual(data.objects.new.return_value.location[2], 0.39)
        self.assertIs(dark.material_slots[0].material, shared)
        self.assertEqual(lit.material_slots[0].link, "OBJECT")
        self.assertIs(lit.material_slots[0].material, shared.copy.return_value)


class Panels(unittest.TestCase):
    def setUp(self):
        level = dict(height=3, walls=[], rooms=[
            dict(name="A", kind="living", rect=[0, 0, 4, 4]),
            dict(name="A", kind="living", rect=[4, 0, 2, 2]),
            dict(name="B", kind="living", rect=[0, 4, 4, 4]),
        ])
        self.plan = {"floors": [level, level]}
        self.panel = ("Softbox", 2.4, 4, (2, -2, 2.9))

    def test_one_lamp_reaches_both_rectangles_but_no_other_room_or_floor(self):
        factors = lamps.panels(self.plan, [
            self.panel,
            ("Softbox.001", 1.6, 4, (5, -1, 2.9)),
            ("Softbox.002", 2.4, 4, (2, -6, 2.9)),
            ("Softbox.003", 2.4, 4, (2, -2, 5.9)),
            ("Pack lamp.001", 0, 6, (5, -1, 1.5)),
        ])
        self.assertEqual(factors, {"Softbox": 0, "Softbox.001": 0, "Softbox.002": 0.2, "Softbox.003": 0.2})

    def test_a_small_softbox_is_a_light_and_never_a_panel(self):
        for size in (0.115, 0.19, 0.5):
            with self.subTest(size=size):
                lamp = ("Softbox.042", size, 5, (1, -1, 2.8))
                self.assertEqual(lamps.panels(self.plan, [lamp, self.panel]), {"Softbox": 0})

    def test_a_wall_between_rooms_with_the_same_name_keeps_their_lights_separate(self):
        self.plan["floors"][0]["walls"].append([4, 0, 4, 2, 0.1])
        other = ("Pack lamp", 0, 5, (5, -1, 1.2))
        self.assertEqual(lamps.panels(self.plan, [other, self.panel]), {"Softbox": 0.2})

    def test_upper_spot_only_turns_off_its_own_panel(self):
        lights = [
            self.panel,
            ("Softbox.001", 0.51, 5, (2, -2, 5.8)),
            ("Explore | Downlight.001", 0, 5, (1, -1, 5.85)),
        ]
        self.assertEqual(lamps.panels(self.plan, lights), {"Softbox": 0.2, "Softbox.001": 0})

    def test_unlit_fixtures_and_window_fill_leave_a_weak_panel(self):
        lights = [
            self.panel,
            ("Softbox.002", 0.115, 0, (1, -1, 2.8)),
            ("Pack lamp", 0, 0, (2, -2, 1.5)),
            ("Window sky", 1.2, 90, (2, -1, 1.5)),
        ]
        self.assertEqual(lamps.panels(self.plan, lights), {"Softbox": 0.2})
