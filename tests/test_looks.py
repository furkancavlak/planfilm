import json
import unittest
from copy import deepcopy
from pathlib import Path

from planfilm.agents.contract import validate
from planfilm.materials import looks


class LookTests(unittest.TestCase):
    def setUp(self):
        example = Path(__file__).resolve().parents[1] / "examples" / "avlu.json"
        self.plan = json.loads(example.read_text(encoding="utf-8-sig"))

    def test_clean_accepts_all_catalog_entries_and_partial_looks(self):
        for key, catalog in looks.KEYS.items():
            for value in catalog:
                with self.subTest(key=key, value=value):
                    self.assertEqual(looks.clean({key: value, "future": 1}), {key: value})
        self.assertEqual(looks.clean({}), {})
        self.assertEqual(looks.clean(None), {})

    def test_clean_rejects_bad_shapes_and_known_values(self):
        for invalid in ([], "oak", {"floor": "cherry"}, {"walls": 3}, {"light": ["day"]}):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                looks.clean(invalid)

    def test_validate_accepts_look_with_extra_keys(self):
        self.plan["look"] = {"floor": "walnut", "walls": "warm", "light": "golden", "future": True}
        original = deepcopy(self.plan)
        validate(self.plan)
        self.assertEqual(self.plan, original)

    def test_validate_rejects_invalid_look(self):
        for invalid in ([], {"light": "late"}):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "Görünüş seçimi"):
                validate(dict(self.plan, look=invalid))

    def test_validate_accepts_legacy_plan(self):
        self.plan.pop("look", None)
        validate(self.plan)
        self.assertNotIn("look", self.plan)
