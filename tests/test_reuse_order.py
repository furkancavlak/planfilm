"""Newest approval wins even when records share one filesystem timestamp tick."""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from planfilm.engine import write
from planfilm.studio.reuse import approved, register, source_key
from tests.test_reuse import raster, traced_plan

TICK = 1_700_000_000_000_000_000


def same_tick(root):
    for path in (Path(root) / "approved-plans").glob("*.json"):
        os.utime(path, ns=(TICK, TICK))


class ReuseOrderTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.source = self.root / "drawing.png"
        self.source.write_bytes(raster())
        self.key = source_key(raster())

    def add(self, width, name):
        return register(self.root, self.source, dict(traced_plan(), name=name), width)

    def test_newest_wins_within_equal_mtime(self):
        self.add(12, "Eski")
        self.add(14, "Yeni")
        same_tick(self.root)
        self.assertEqual(approved(self.root, self.key)["width"], 14)
        self.assertEqual(approved(self.root, self.key, 12)["plan"]["name"], "Eski")

    def test_newest_wins_for_reversed_widths(self):
        self.add(14, "Eski")
        self.add(12, "Yeni")
        same_tick(self.root)
        self.assertEqual(approved(self.root, self.key)["width"], 12)
        self.assertEqual(approved(self.root, self.key, 14)["plan"]["name"], "Eski")

    def test_order_increases_even_with_frozen_clock(self):
        with patch("planfilm.studio.reuse.time.time_ns", return_value=5):
            self.add(14, "Eski")
            self.add(12, "Yeni")
            self.add(14, "En yeni")
        same_tick(self.root)
        found = approved(self.root, self.key)
        self.assertEqual((found["width"], found["plan"]["name"]), (14, "En yeni"))

    def test_legacy_record_without_order_stays_readable_and_loses_ties(self):
        library = self.root / "approved-plans"
        legacy = {"width": 14.0, "sha256": self.key, "plan": traced_plan()}
        write(library / f"{self.key}-1400.json", legacy)
        self.assertEqual(approved(self.root, self.key)["width"], 14)
        self.add(12, "Yeni")
        same_tick(self.root)
        self.assertEqual(approved(self.root, self.key)["width"], 12)
        self.assertEqual(approved(self.root, self.key, 14)["plan"]["name"], "Plan taslağı")

    def test_newer_mtime_keeps_legacy_priority(self):
        self.add(12, "Eski")
        self.add(14, "Yeni")
        library = self.root / "approved-plans"
        os.utime(library / f"{self.key}-1200.json", ns=(TICK + 10**9, TICK + 10**9))
        os.utime(library / f"{self.key}-1400.json", ns=(TICK, TICK))
        self.assertEqual(approved(self.root, self.key)["width"], 12)

    def test_corrupt_newest_falls_back_to_valid_record(self):
        self.add(12, "Eski")
        self.add(14, "Yeni")
        library = self.root / "approved-plans"
        record = json.loads((library / f"{self.key}-1400.json").read_text(encoding="utf-8"))
        record["plan"] = {"bozuk": True}
        write(library / f"{self.key}-1400.json", record)
        same_tick(self.root)
        self.assertEqual(approved(self.root, self.key)["width"], 12)

    def test_invalid_stored_order_is_treated_as_legacy(self):
        self.add(12, "Yeni")
        library = self.root / "approved-plans"
        bad = {"width": 14.0, "sha256": self.key, "plan": traced_plan(), "approval_order": "9"}
        write(library / f"{self.key}-1400.json", bad)
        same_tick(self.root)
        self.assertEqual(approved(self.root, self.key)["width"], 12)


if __name__ == "__main__":
    unittest.main()
