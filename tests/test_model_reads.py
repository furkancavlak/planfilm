"""Model records are checked once per operation and stay editable between requests."""

import json
import os
import tempfile
import unittest
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from planfilm import film_style
from planfilm.agents import brief
from planfilm.furniture import film_pack, packs

ROOT = Path(__file__).resolve().parents[1]


class ModelReads(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, PLANFILM_FURNITURE=str(folder),
                                     PLANFILM_ASSETS=str(folder / "assets")))
        self.own = folder / "models" / "my_sofa.json"
        self.own.parent.mkdir()
        self.record = dict(id="my_sofa", name="First", types=["sofa"], packs=["klasik"],
                           file="sofa.glb", size_m=[2, 1, 1], source="own", licence="own")
        self.own.write_text(json.dumps(self.record), encoding="utf-8")

    def test_every_record_is_read_once_per_operation(self):
        plan = json.loads((ROOT / "examples/avlu.json").read_text(encoding="utf-8"))
        expected = Counter([*packs.MODELS.glob("*.json"), self.own])
        read = Path.read_text

        def counted(path, *args, **kwargs):
            if path in expected:
                reads[path] += 1
            return read(path, *args, **kwargs)

        for operation, args in (
            (brief.prepare, (plan, "", {"film": "tasev"})),
            (brief.film_offer, (plan,)),
            (brief.pack_catalog, ()),
            (film_pack.status, ()),
            (film_pack.listing, ()),
            (film_style.dress, (plan,)),
            (film_style.settled, (plan,)),
            (film_style.pack, ("tasev",)),
        ):
            with self.subTest(operation=operation.__name__), patch.object(Path, "read_text", counted):
                reads = Counter()
                operation(*args)
                self.assertEqual(reads, expected)

    def test_mutating_an_asset_cannot_change_later_lookups_in_the_same_request(self):
        with packs.model_reads():
            pack = packs.load({"pack": "klasik"})
            pack["assets"]["my_sofa"]["size_m"][0] = 3
            known = packs.models()
            self.assertEqual(known["my_sofa"], self.record)
            known["my_sofa"]["types"].clear()
            self.assertEqual(packs.load({"pack": "klasik"})["assets"]["my_sofa"], self.record)

    def test_concurrent_request_sees_edits_without_changing_a_running_request(self):
        def name():
            with packs.model_reads():
                return packs.load({"pack": "klasik"})["assets"]["my_sofa"]["name"]

        with ThreadPoolExecutor(max_workers=1) as worker:
            self.assertEqual(worker.submit(name).result(), "First")
            with packs.model_reads():
                self.assertEqual(name(), "First")
                self.record["name"] = "Other"
                self.own.write_text(json.dumps(self.record), encoding="utf-8")
                self.assertEqual(worker.submit(name).result(), "Other")
                self.assertEqual(name(), "First")
        self.assertEqual(name(), "Other")

    def test_one_broken_record_does_not_restart_the_scan_for_every_pack(self):
        self.own.write_text("{", encoding="utf-8")
        with patch.object(packs, "_read_models", wraps=packs._read_models) as scan:
            self.assertEqual(brief.pack_catalog(), {})
            self.assertEqual(scan.call_count, 1)
            self.own.write_text(json.dumps(self.record), encoding="utf-8")
            self.assertIn("klasik", brief.pack_catalog())
            self.assertEqual(scan.call_count, 2)

    def test_broken_record_is_reported_and_repair_is_visible_on_the_next_call(self):
        before = film_pack.listing(pack="klasik")
        for text in ("{", json.dumps(dict(self.record, file="../unsafe.glb"))):
            self.own.write_text(text, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "my_sofa"):
                film_pack.listing(pack="klasik")
            self.own.write_text(json.dumps(self.record), encoding="utf-8")
            self.assertEqual(film_pack.listing(pack="klasik"), before)
