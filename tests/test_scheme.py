"""Read-only review, in plan metres, without render assets or a model server."""

import io
import json
import math
import sys
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from planfilm import __main__
from planfilm.agents import contract, scheme
from planfilm.furniture import placement
from planfilm.shared import lang


def small():
    return dict(version=1, name="Ev", floors=[dict(
        name="Kat", height=3, items=[],
        walls=[[0, 0, 4, 0, 0.2], [4, 0, 4, 3, 0.2], [4, 3, 0, 3, 0.2], [0, 3, 0, 0, 0.2]],
        openings=[dict(wall=2, kind="door", offset=1, width=0.9)],
        rooms=[dict(kind="closet", name="Giyinme", rect=[0, 0, 4, 3])],
    )])


def reverse(plan):
    result = deepcopy(plan)
    for level in result["floors"]:
        for wall in level["walls"]:
            wall[:4] = wall[2:4] + wall[:2]
        for opening in level["openings"]:
            wall = level["walls"][opening["wall"]]
            opening["offset"] = math.dist(wall[:2], wall[2:4]) - opening["offset"]
    return result


def sample():
    return contract.read_plan(contract.ROOT / "examples" / "avlu.json")


class SchemeTests(unittest.TestCase):
    def test_drawing_and_suggestions_are_separate(self):
        plan = sample()
        before = deepcopy(plan)
        report = scheme.report(plan)
        self.assertEqual(plan, before)
        self.assertEqual(report, scheme.report(reverse(plan)))
        self.assertEqual(report["drawn"]["look"], {})
        self.assertEqual(report["facade"]["source"], "suggestion")
        self.assertEqual(report["facade"]["id"], "ege")
        trim = report["trim"]
        self.assertEqual((trim["opening"], trim["center"], trim["width"]), (4, [7.95, 8], 1.03))
        kitchen, living = report["rooms"][:2]
        for room, width, sill, wall in ((kitchen, 3.60, 0.92, 0), (living, 3.15, 0.10, 2)):
            window = room["drawn"]["window"]
            self.assertEqual((window["width"], window["sill"], window["wall"]), (width, sill, wall))
            self.assertTrue(room["suggestion"]["reason"])
            self.assertIsNone(room["suggestion"]["piece"])
        accent = kitchen["suggestion"]["accent"]
        self.assertEqual(accent["finish"], trim["finish"])
        self.assertEqual(plan["floors"][0]["items"][accent["item"]]["kind"], "island")
        self.assertEqual(report["conflicts"][0]["items"], list(range(23)))
        self.assertTrue(any("alt kotu" in note for note in report["unchecked"]))
        text = scheme.describe(report)
        for word in ("Planda", "Öneri", "1.03", "3.60", "0.92", "3.15", "0.10", "Çakışma"):
            self.assertIn(word, text)

    def test_smaller_plan_keeps_wardrobe_and_trim_in_place(self):
        plan = small()
        report = scheme.report(plan)
        self.assertEqual(report, scheme.report(reverse(plan)))
        self.assertEqual(report["trim"]["center"], [3, 3])
        self.assertEqual(report["conflicts"], [])
        piece = report["rooms"][0]["suggestion"]["piece"]
        self.assertEqual(piece["kind"], "cabinet")
        self.assertGreater(piece["tall"], 2)
        self.assertFalse(placement.faults(plan["floors"][0], [piece]))
        self.assertEqual(report, json.loads(json.dumps(report)))

    def test_tall_piece_moves_then_is_omitted_when_only_glass_remains(self):
        plan = small()
        level = plan["floors"][0]
        for i, length in ((3, 3), (1, 3), (0, 4)):
            level["openings"].append(dict(kind="window", wall=i, width=length - 0.1,
                                           offset=length / 2, sill=0.1))
            if i == 3:
                piece = scheme.report(plan)["rooms"][0]["suggestion"]["piece"]
                self.assertFalse(placement.faults(level, [piece]))
                self.assertGreater(piece["rect"][0], 0.4)
        level["openings"].append(dict(kind="window", wall=2, width=2.4, offset=2.75, sill=0.1))
        idea = scheme.report(plan)["rooms"][0]["suggestion"]
        self.assertIsNone(idea["piece"])
        self.assertIn("Pencere", idea["omitted"]["reason"])

    def test_too_small_and_unknown_access(self):
        plan = small()
        level = plan["floors"][0]
        level["rooms"][0]["rect"] = [2.4, 1.8, 1.2, 1.2]
        idea = scheme.report(plan)["rooms"][0]["suggestion"]
        self.assertIsNone(idea["piece"])
        self.assertIn("yer", idea["omitted"]["reason"])
        for change in (dict(openings=[]), dict(approximate=True)):
            plan = small()
            plan["floors"][0].update(change)
            report = scheme.report(plan)
            self.assertIsNone(report["rooms"][0]["suggestion"]["piece"])
            self.assertTrue(report["rooms"][0]["suggestion"]["omitted"]["reason"])

    def test_tour_and_door_access(self):
        plan = small()
        plan["tour"] = dict(entry=0, path=[[3, 4, 1.5], [3, 2.3, 1.5], [2, 1.5, 1.5], [0.3, 1.5, 1.5]])
        report = scheme.report(plan)
        item = report["rooms"][0]["suggestion"]["piece"]
        self.assertGreater(item["rect"][0], 0.4)
        self.assertFalse(placement.faults(plan["floors"][0], [item]))
        plan["tour"]["entry"] = 42
        idea = scheme.report(plan)["rooms"][0]["suggestion"]
        self.assertIsNone(idea["piece"])
        self.assertIn("rota", idea["omitted"]["reason"])

    def test_a_piece_between_doors_must_leave_a_walkable_route(self):
        plan = small()
        level = plan["floors"][0]
        level["walls"] = [[0, 0, 1.2, 0, 0.2], [1.2, 0, 1.2, 5, 0.2],
                          [1.2, 5, 0, 5, 0.2], [0, 5, 0, 0, 0.2]]
        level["rooms"][0]["rect"] = [0, 0, 1.2, 5]
        level["openings"] = [dict(wall=i, width=0.85, offset=0.6, kind="door") for i in (0, 2)]
        report = scheme.report(plan)
        self.assertIsNone(report["trim"])
        idea = report["rooms"][0]["suggestion"]
        self.assertIsNone(idea["piece"])
        self.assertIn("yürüme", idea["omitted"]["reason"])

    def test_unfurnished_sample_with_saved_walk_and_reversed_walls(self):
        plan = sample()
        level = plan["floors"][0]
        level["items"] = []
        report = scheme.report(plan)
        self.assertEqual(report, scheme.report(reverse(plan)))
        pieces = [r["suggestion"]["piece"] for r in report["rooms"] if r["suggestion"]["piece"]]
        self.assertGreaterEqual(len(pieces), 2)
        records = scheme._records(scheme.packs.load({"pack": "tasev"}))
        self.assertEqual([f for f in placement.faults(level, pieces, records) if f.kind != "empty"], [])

    def test_explicit_choices_take_priority_and_full_pack_conflicts_are_precise(self):
        plan = small()
        level = plan["floors"][0]
        level["items"] = [dict(kind=k, rect=[i, 1, 0.5, 0.5]) for i, k in enumerate(("car", "desk", "stairs"))]
        plan.update(look=dict(facade="japon", floor="walnut", walls="sage",
                              parts=dict(roof="gable", wall="brick")), pack="tasev")
        before = deepcopy(plan)
        report = scheme.report(plan)
        self.assertEqual(plan, before)
        self.assertEqual(report["drawn"]["look"], plan["look"])
        self.assertEqual(report["facade"]["source"], "plan")
        self.assertEqual(report["facade"]["roof"], "gable")
        self.assertEqual(report["facade"]["wall"], "fx_brick")
        self.assertEqual(report["conflicts"][0]["items"], [1])
        self.assertEqual(report["rooms"][0]["suggestion"]["value"], "walnut")
        self.assertIsNone(report["rooms"][0]["suggestion"]["piece"])

    def test_storeys_and_uncertain_openings(self):
        plan = small()
        level = plan["floors"][0]
        level["openings"][0]["origin"] = "concept"
        level["rooms"][0]["kind"] = "other"
        plan["floors"].append(deepcopy(level))
        report = scheme.report(plan)
        self.assertIsNone(report["trim"])
        self.assertEqual(report["facade"]["id"], "villa")
        self.assertIn("2", report["facade"]["reason"])
        self.assertEqual([r["drawn"]["kind"] for r in report["rooms"]], ["other", "other"])
        self.assertTrue(all(r["suggestion"]["piece"] is None for r in report["rooms"]))

    def test_cli_local_modes_are_read_only_and_legacy_mode_stays_separate(self):
        with TemporaryDirectory() as folder, patch("planfilm.agents.adviser.propose") as propose:
            path = Path(folder) / "plan.json"
            raw = json.dumps(small())
            path.write_text(raw, encoding="utf-8")

            def run(*args):
                with patch.object(sys, "argv", ["planfilm", "advise", str(path), *args]):
                    return __main__.cli()

            text = io.StringIO()
            with redirect_stdout(text):
                self.assertIsNone(run())
            report = run("--json")
            self.assertEqual(text.getvalue().strip(), scheme.describe(report))
            self.assertEqual(report, run("--json"))
            with self.assertRaises(ValueError):
                run("--json", "--model", "local", "--out", str(path.with_name("proposal.json")))
            propose.assert_not_called()
            self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(path.read_text(encoding="utf-8"), raw)
            propose.return_value = small()
            result = run("--model", "local", "--out", str(path.with_name("proposal.json")))
            self.assertIn("parent", result)
            propose.assert_called_once_with(small(), None, model="local", rounds=2)
            path.write_text("{}", encoding="utf-8")
            with self.assertRaises(ValueError):
                run("--json")

    def test_report_messages_have_translations(self):
        for plan in (sample(), small()):
            data = scheme.report(plan)
            messages = [data["facade"]["reason"], data["trim"]["reason"]]
            for row in data["rooms"]:
                messages.append(row["suggestion"]["reason"])
            for message in messages:
                self.assertNotEqual(message, lang.translate(message, "en"))
