"""The garden pool is built only when the user asks for it (site.pool, wizard "Havuz ekle")."""

import re
import tempfile
import unittest
from unittest.mock import patch

from planfilm.agents import brief
from planfilm.agents.contract import ROOT, digest, read_plan, validate
from planfilm.camera.explore import shots
from planfilm.camera.tour import validate_tour
from planfilm.landscape import explore_site
from planfilm.studio.server import EXAMPLE, Workspace

WEB = ROOT / "web"


def avlu():
    return read_plan(EXAMPLE)


class PoolOptionTests(unittest.TestCase):
    def test_default_plan_builds_no_pool(self):
        plan = avlu()
        self.assertNotIn("site", plan)
        self.assertFalse(explore_site.wants_pool(plan))
        site = explore_site.forecourt(plan["floors"], validate_tour(plan), False)
        self.assertIsNone(site.pool)
        self.assertNotIn("pool", [m.name for m in shots(plan)])
        prepared = brief.prepare(plan, "", {"kind": "walk"})
        self.assertNotIn("site", prepared["plan"])
        self.assertIs(prepared["settings"]["pool"], False)

    def test_opt_in_builds_the_pool(self):
        prepared = brief.prepare(avlu(), "", {"kind": "explore", "pool": True})
        plan = prepared["plan"]
        self.assertEqual(plan["site"], {"pool": True})
        self.assertIs(prepared["settings"]["pool"], True)
        self.assertTrue(explore_site.wants_pool(plan))
        entry = validate_tour(plan)
        pool = explore_site.forecourt(plan["floors"], entry, explore_site.wants_pool(plan)).pool
        self.assertIsNotNone(pool)
        self.assertIn("pool", [m.name for m in shots(plan)])

    def test_explicit_no_removes_a_pool_the_plan_carried(self):
        plan = avlu()
        plan["site"] = {"pool": True}
        kept = brief.prepare(plan, "", {"kind": "walk"})
        self.assertEqual(kept["plan"]["site"], {"pool": True})
        removed = brief.prepare(plan, "", {"kind": "walk", "pool": False})
        self.assertEqual(removed["plan"]["site"], {"pool": False})
        self.assertFalse(explore_site.wants_pool(removed["plan"]))
        self.assertIs(removed["settings"]["pool"], False)

    def test_invalid_pool_values_are_rejected(self):
        with self.assertRaises(ValueError):
            brief.prepare(avlu(), "", {"kind": "walk", "pool": "true"})
        for site in ({"pool": 1}, {"pool": "yes"}, {"pond": True}, [], "pool"):
            plan = avlu()
            plan["site"] = site
            with self.subTest(site=site), self.assertRaises(ValueError):
                validate(plan)
        plan = avlu()
        plan["site"] = {"pool": False}
        validate(plan)

    def test_havuz_in_free_text_only_warns(self):
        prepared = brief.prepare(avlu(), "Bahçeye havuz koy, yürüyüş yap", {})
        self.assertNotIn("site", prepared["plan"])
        self.assertIs(prepared["settings"]["pool"], False)
        self.assertTrue(any("yeni yapı" in w for w in prepared["warnings"]))

    def test_studio_preview_carries_the_choice_into_the_saved_plan(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        with patch("planfilm.studio.server.local_models", return_value=[]):
            ws = Workspace(folder)
        rev = digest(ws.data["plan"])
        for choice in (True, False):
            body = {"source": "example", "prompt": "", "options": {"kind": "walk", "pool": choice}}
            preview = ws.flow.preview(body, rev)
            with self.subTest(pool=choice):
                self.assertIs(preview["settings"]["pool"], choice)
                self.assertIs(explore_site.wants_pool(preview["plan"]), choice)


class WizardPoolQuestionTests(unittest.TestCase):
    def test_cevre_step_asks_and_sends_the_pool_choice(self):
        html = (WEB / "flow.html").read_text(encoding="utf-8")
        step = re.search(r'data-wiz="5".*?</div>\s*<div class="wiz-step"', html, re.S)[0]
        self.assertIn("Çizimde havuz yok. Havuz ekleyelim mi?", step)
        self.assertIn('id="lookPool"', step)
        scene = (WEB / "scene.js").read_text(encoding="utf-8")
        self.assertIn("let pool=false", scene)
        self.assertIn("[true,'Havuz ekle',", scene)
        self.assertIn("[false,'Havuz olmasın',", scene)
        self.assertIn("values.pool=pool", scene)
        self.assertIn("pool=plan?.site?.pool===true", scene)
        flow = (WEB / "flow.js").read_text(encoding="utf-8")
        self.assertIn("[5,'Havuz',pool?'Havuz ekle':'Havuz olmasın']", flow)
        self.assertIn("['look','opening','pack','pool','film','garden','without']", flow)


if __name__ == "__main__":
    unittest.main()
