"""Projects saved by an earlier PlanFilm open, and their film keeps the look they were saved with.

``tests/saved`` holds the sample house as three earlier versions saved it, and
``choices.json``: every facade, garden, furnishing and pack a project can carry, with what the
film made of it when the row was written. A row that fails means that somebody's saved project
would change its look after an update. Add rows for new choices; do not edit old ones.
"""

import json
import unittest
from pathlib import Path

from planfilm import film_style
from planfilm.agents.contract import ENVIRONMENTS, FURNISHINGS, validate
from planfilm.furniture import packs
from planfilm.materials import looks

SAVED = Path(__file__).parent / "saved"
SHIPPED = {p.stem for p in (packs.PACKAGE / "packs").glob("*.json")}


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def seen(plan):
    """The choices that decide how a film looks, after the defaults are filled in."""
    out = film_style.dress(plan)
    return {"facade": out["look"]["facade"], **{k: out.get(k) for k in ("environment", "furnishing", "pack")}}


class SavedPlanTests(unittest.TestCase):
    def setUp(self):
        self.rows = read(SAVED / "choices.json")

    def test_every_earlier_form_opens(self):
        files = sorted(SAVED.glob("avlu-*.json"))
        self.assertEqual(len(files), 3)
        for path in files:
            with self.subTest(file=path.name):
                plan = read(path)
                validate(plan)
                rooms = [r["name"] for r in plan["floors"][0]["rooms"]]
                self.assertEqual([r["name"] for r in film_style.dress(plan)["floors"][0]["rooms"]], rooms)

    def test_a_saved_choice_keeps_its_look(self):
        house = read(SAVED / "avlu-3-walk.json")
        for row in self.rows:
            with self.subTest(saved=row["saved"]):
                plan = {**house, **row["saved"]}
                validate(plan)
                self.assertEqual(seen(plan), row["film"])

    def test_no_choice_is_left_out(self):
        def used(key):
            return {row["saved"][key] for row in self.rows if key in row["saved"]}
        self.assertGreaterEqual(used("environment"), set(ENVIRONMENTS))
        self.assertGreaterEqual(used("furnishing"), set(FURNISHINGS))
        self.assertGreaterEqual(used("pack"), SHIPPED)
        self.assertGreaterEqual({row["saved"]["look"]["facade"] for row in self.rows if "look" in row["saved"]}, set(looks.FACADES))

    def test_a_project_of_a_newer_program_says_so(self):
        plan = {**read(SAVED / "avlu-3-walk.json"), "version": 2}
        with self.assertRaisesRegex(ValueError, "daha yeni bir PlanFilm"):
            validate(plan)


if __name__ == "__main__":
    unittest.main()
