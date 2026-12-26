"""Synthetic checks for floors traced with a rectangular fallback outline."""

import copy
import unittest

from planfilm.agents import autolayout, brief
from planfilm.reader import vision
from planfilm.agents.contract import approximate_warning, approximate_warnings, inspect, validate
from planfilm.reader.structure import Line


def _box(width, depth, thickness=0.2):
    return [
        [0, 0, width, 0, thickness],
        [width, 0, width, depth, thickness],
        [0, depth, width, depth, thickness],
        [0, 0, 0, depth, thickness],
    ]


def _floor(name, *, door=True, terrace=False):
    rooms = [dict(name="Oda 1", kind="other", rect=[0, 0, 8, 6])]
    if terrace:
        rooms.append(dict(name="Teras", kind="terrace", rect=[0, 6, 8, 2]))
    openings = [dict(wall=2, kind="door", offset=4, width=1)] if door else []
    return dict(name=name, height=3, walls=_box(8, 6), rooms=rooms, openings=openings, items=[])


def _plan(*floors):
    return dict(version=1, name="Deneme", floors=list(floors), notes=[])


class ApproximateFlagTest(unittest.TestCase):
    def test_unsupported_walls_flag_a_missing_wing_but_not_an_l_notch(self):
        lines = [
            Line(False, 0, 0, 600, 10),
            Line(True, 600, 0, 600, 10),
            Line(False, 600, 300, 600, 10),
            Line(True, 300, 300, 600, 10),
            Line(False, 300, 0, 300, 10),
            Line(True, 0, 0, 300, 10),
        ]
        main = [1, 0, 600, 0, 300]
        wing = [2, 300, 600, 300, 600]
        self.assertFalse(vision._incomplete_outline(lines, [main, wing], 50))
        self.assertTrue(vision._incomplete_outline(lines, [main], 50))

    def test_flag_must_be_boolean(self):
        for value in ("evet", 1, 0, None, [True]):
            plan = _plan(_floor("Zemin"))
            plan["floors"][0]["approximate"] = value
            with self.assertRaises(ValueError):
                validate(plan)
        for value in (True, False):
            plan = _plan(_floor("Zemin"))
            plan["floors"][0]["approximate"] = value
            validate(plan)

    def test_exact_floors_have_no_diagnostic(self):
        plan = _plan(_floor("Zemin"), _floor("Üst kat", door=False))
        plan["floors"][1]["approximate"] = False
        report = inspect(plan)
        self.assertEqual(approximate_warnings(plan), [])
        self.assertFalse(any("dikdörtgen" in issue for issue in report["review"]))
        self.assertTrue(all("approximate" not in f for f in report["floors"]))

    def test_inspect_reports_each_uncertain_floor(self):
        plan = _plan(_floor("Zemin"), _floor("Üst kat", door=False))
        plan["floors"][1]["approximate"] = True
        report = inspect(plan)
        message = approximate_warning(plan["floors"][1])
        self.assertIn("Üst kat", message)
        self.assertEqual(report["review"].count(message), 1)
        self.assertNotIn(approximate_warning(plan["floors"][0]), report["review"])
        self.assertTrue(report["floors"][1]["approximate"])
        self.assertNotIn("approximate", report["floors"][0])


class UncertainLayoutTest(unittest.TestCase):
    def test_uncertain_upper_floor_is_left_unchanged(self):
        ground = _floor("Zemin", terrace=True)
        upper = _floor("Üst kat", door=False)
        for level in (ground, upper):
            level["rooms"][0]["rect"] = [0, 0, 5, 6]
            level["rooms"].append(dict(name="Merdiven", kind="stairs", rect=[5, 0, 3, 6]))
        upper["approximate"] = True
        upper["items"].append(dict(kind="plant", rect=[0.5, 0.5, 0.5, 0.5], rotation=0))
        plan = _plan(ground, upper)
        before = copy.deepcopy(plan)
        result = autolayout.suggest_layout(plan)
        validate(result)
        self.assertEqual(plan, before)
        self.assertEqual(result["floors"][1], before["floors"][1])
        self.assertFalse(any(i["kind"] == "stairs" for f in result["floors"] for i in f["items"]))

    def test_uncertain_ground_gets_no_furniture_or_walk(self):
        ground = _floor("Zemin", terrace=True)
        ground["approximate"] = True
        ground["items"].append(dict(kind="sofa", rect=[1, 1, 2, 0.9], rotation=0))
        plan = _plan(ground)
        result = autolayout.suggest_layout(plan)
        self.assertNotIn("tour", result)
        self.assertEqual(result["floors"][0], plan["floors"][0])
        self.assertTrue(result["floors"][0]["approximate"])

    def test_existing_tour_is_not_removed(self):
        ground = _floor("Zemin", terrace=True)
        ground["approximate"] = True
        plan = _plan(ground)
        plan["tour"] = dict(
            entry=0, path=[[4, 8.5, 1.5], [4, 6.3, 1.5], [4, 5.7, 1.5], [4, 4, 1.5]]
        )
        result = autolayout.suggest_layout(plan)
        self.assertEqual(result["tour"], plan["tour"])

    def test_entry_terrace_uses_entrance_path(self):
        level = _floor("Zemin", terrace=True)
        self.assertEqual(autolayout._entry_terraces(level), {1})


class UncertainBriefTest(unittest.TestCase):
    def test_brief_lists_uncertain_floor_first(self):
        upper = _floor("Üst kat", door=False)
        upper["approximate"] = True
        plan = _plan(_floor("Zemin"), upper)
        result = brief.prepare(plan, "İzometrik görsel", {})
        self.assertEqual(result["warnings"][0], approximate_warning(upper))
        self.assertTrue(result["plan"]["floors"][1]["approximate"])

    def test_brief_without_flag_has_no_diagnostic(self):
        result = brief.prepare(_plan(_floor("Zemin")), "İzometrik görsel", {})
        self.assertFalse(any("dikdörtgen" in w for w in result["warnings"]))


if __name__ == "__main__":
    unittest.main()
