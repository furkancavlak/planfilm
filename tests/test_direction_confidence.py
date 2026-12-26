"""Room-role evidence: guessed bedrooms, kitchens, baths and living rooms never read as ready."""

import copy
import json
import pathlib
import unittest

from planfilm.agents import art_direction as ad

REFERENCE = pathlib.Path(__file__).resolve().parent.parent / "reference"


def plan(rooms, items=()):
    width = max(r[2][0] + r[2][2] for r in rooms)
    depth = max(r[2][1] + r[2][3] for r in rooms)
    return {
        "version": 1,
        "name": "Güven testi",
        "floors": [
            {
                "name": "Zemin",
                "height": 3.0,
                "walls": [
                    [0, 0, width, 0, 0.2],
                    [width, 0, width, depth, 0.2],
                    [width, depth, 0, depth, 0.2],
                    [0, depth, 0, 0, 0.2],
                ],
                "openings": [{"kind": "door", "wall": 0, "offset": 1.0, "width": 0.9}],
                "rooms": [{"name": n, "kind": k, "rect": list(r)} for n, k, r in rooms],
                "items": [copy.deepcopy(i) for i in items],
            }
        ],
    }


# Generic small flat: names carry no role, the trace only read the kitchen.
RECTS = [
    ("Oda 1", [0, 0, 5, 4]),
    ("Oda 2", [5, 0, 5, 4]),
    ("Oda 3", [0, 4, 3, 2.5]),
    ("Oda 4", [3, 4, 7, 4]),
    ("Mutfak", [0, 6.5, 3, 3.5]),
    ("Oda 5", [3, 8, 7, 2]),
]
TRACED = dict(Mutfak="kitchen")
GUESSED = {
    "Oda 1": "bedroom",
    "Oda 2": "bedroom",
    "Oda 3": "bedroom",
    "Oda 4": "living",
    "Mutfak": "kitchen",
    "Oda 5": "bedroom",
}
SOFA = {"kind": "sofa", "rect": [4, 5, 2, 0.9]}
TABLE = {"kind": "table", "rect": [7, 5, 1.2, 0.8]}


def rooms(kinds):
    return [(n, kinds.get(n, "other"), r) for n, r in RECTS]


def scored(raw, p):
    n = sum(len(f["items"]) for f in p["floors"])
    return {"score": 80 + 5 * n, "issues": [], "review": False, "metrics": {}}


class Confidence(unittest.TestCase):
    def test_mostly_inferred_roles_block_every_variant(self):
        bare = plan(rooms(TRACED))
        baseline = plan(rooms(GUESSED), [SOFA])
        proposal = plan(rooms(GUESSED), [SOFA, TABLE])
        report, plans = ad.direct(
            b"x", bare, baseline, assess=scored, proposals=lambda b, s: [proposal]
        )
        trust = report["confidence"]
        self.assertTrue(trust["blocking"])
        self.assertEqual(trust["status"], "unsafe")
        self.assertEqual(len(trust["inferred"]), 5)
        self.assertEqual([e["room"] for e in trust["confirmed"]], ["Mutfak"])
        self.assertEqual(trust["bedrooms"], {"total": 4, "inferred": 4})
        self.assertEqual(report["status"], "review")
        text = " ".join(report["reasons"])
        self.assertIn("Oda 1 → yatak odası (20,0 m²)", text)
        self.assertIn("Oda 4 → salon", text)
        self.assertIn("elle doğrula", text)
        # The better-scored suggestion stays available, but never as ready.
        self.assertEqual(report["selected"], "oneri-1")
        self.assertIn("oneri-1", plans)
        self.assertIn("tahmin", report["summary"])
        for variant in list(plans) + [ad.BARE]:
            with self.subTest(variant=variant):
                out = ad.for_variant(report, variant)
                self.assertTrue(out["review"])
                self.assertEqual(out["status"], "review")
                self.assertTrue(any("Oda 1 → yatak odası" in r for r in out["reasons"]))
        architect = report["steps"][0]
        self.assertEqual(architect["status"], "review")
        self.assertEqual(architect["metrics"]["inferredBedrooms"], 4)
        json.dumps(report, allow_nan=False)

    def test_swapped_roles_are_conflicts(self):
        traced = {"Oda 1": "bedroom", "Oda 4": "living", "Mutfak": "kitchen"}
        swapped = dict(traced, **{"Oda 1": "living", "Oda 4": "bedroom"})
        trust = ad.confidence(plan(rooms(traced)), plan(rooms(swapped)))
        self.assertTrue(trust["blocking"])
        self.assertEqual(sorted(e["room"] for e in trust["conflicts"]), ["Oda 1", "Oda 4"])
        self.assertTrue(any("çizimde yatak odası, atanan salon" in r for r in trust["reasons"]))

    def test_erased_traced_role_is_not_hidden(self):
        traced = {"Oda 1": "bedroom", "Oda 4": "living", "Mutfak": "kitchen", "Oda 3": "bath"}
        dropped = dict(traced, **{"Oda 3": "hall"})
        trust = ad.confidence(plan(rooms(traced)), plan(rooms(dropped)))
        self.assertTrue(trust["blocking"])
        self.assertEqual([e["room"] for e in trust["conflicts"]], ["Oda 3"])

    def test_confirmed_roles_stay_ready(self):
        kinds = dict(GUESSED)
        bare, baseline = plan(rooms(kinds)), plan(rooms(kinds), [SOFA])
        report, _ = ad.direct(b"x", bare, baseline, assess=scored, proposals=lambda b, s: [])
        self.assertEqual(report["confidence"]["status"], "confirmed")
        self.assertEqual(report["status"], "ready")
        self.assertFalse(any("Oda işlev" in i for i in report["issues"]))

    def test_small_inferred_fragment_does_not_block(self):
        kinds = dict(GUESSED)
        base_rooms = rooms(kinds) + [("Oda 9", "bath", [8, 10, 1.4, 1.4])]
        bare_rooms = rooms(kinds) + [("Oda 9", "other", [8, 10, 1.4, 1.4])]
        report, _ = ad.direct(
            b"x",
            plan(bare_rooms),
            plan(base_rooms, [SOFA]),
            assess=scored,
            proposals=lambda b, s: [],
        )
        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["confidence"]["fragments"], 1)
        self.assertFalse(report["confidence"]["inferred"])

    def test_single_guess_among_confirmed_is_a_visible_low_confidence_note(self):
        traced = dict(GUESSED)
        traced.pop("Oda 5")  # one bedroom of four is a guess
        report, _ = ad.direct(
            b"x",
            plan(rooms(traced)),
            plan(rooms(GUESSED), [SOFA]),
            assess=scored,
            proposals=lambda b, s: [],
        )
        self.assertEqual(report["confidence"]["status"], "partial")
        self.assertEqual(report["status"], "ready")
        self.assertTrue(any("Oda 5 → yatak odası" in i for i in report["issues"]))
        self.assertTrue(any("düşük güvenli" in i for i in report["issues"]))

    def test_half_guessed_bedrooms_block(self):
        traced = {"Oda 1": "bedroom", "Oda 3": "bath", "Oda 4": "living", "Mutfak": "kitchen"}
        guessed = dict(traced, **{"Oda 2": "bedroom", "Oda 5": "bedroom"})
        trust = ad.confidence(plan(rooms(traced)), plan(rooms(guessed)))
        self.assertEqual(trust["bedrooms"], {"total": 3, "inferred": 2})
        self.assertTrue(trust["blocking"])

    def test_large_unknown_room_dominating_blocks(self):
        layout = [("Mutfak", "kitchen", [0, 0, 3, 2]), ("Oda 1", "other", [3, 0, 8, 6])]
        trust = ad.confidence(plan(layout), plan(layout))
        self.assertTrue(trust["blocking"])
        self.assertEqual([e["room"] for e in trust["open"]], ["Oda 1"])
        self.assertTrue(any("Oda 1 (48,0 m², işlevi belirsiz)" in r for r in trust["reasons"]))

    def test_zoned_room_with_one_traced_part_is_confirmed(self):
        bare = plan(
            [
                ("Salon", "living", [0, 0, 6, 5]),
                ("Salon", "other", [0, 5, 3, 2]),
                ("Yatak", "bedroom", [6, 0, 4, 5]),
            ]
        )
        base = plan(
            [
                ("Salon", "living", [0, 0, 6, 5]),
                ("Salon", "living", [0, 5, 3, 2]),
                ("Yatak", "bedroom", [6, 0, 4, 5]),
            ]
        )
        trust = ad.confidence(bare, base)
        self.assertEqual(trust["status"], "confirmed")
        self.assertEqual(len(trust["confirmed"]), 2)

    def test_renamed_room_names_both_labels(self):
        bare = plan([("Salon", "living", [0, 0, 6, 5]), ("Oda 3", "other", [6, 0, 4, 5])])
        base = plan([("Salon", "living", [0, 0, 6, 5]), ("Yatak odası", "bedroom", [6, 0, 4, 5])])
        trust = ad.confidence(bare, base)
        self.assertTrue(trust["blocking"])
        self.assertTrue(any('Oda 3 ("Yatak odası") → yatak odası' in r for r in trust["reasons"]))

    def test_uncertain_floor_is_left_to_floor_protection(self):
        bare = plan(rooms(TRACED))
        bare["floors"][0]["approximate"] = True
        base = plan(rooms(GUESSED))
        base["floors"][0]["approximate"] = True
        self.assertEqual(ad.confidence(bare, base)["status"], "confirmed")

    def test_protected_and_failed_reports_are_unchanged(self):
        self.assertNotIn("confidence", ad.protected(plan(rooms(GUESSED)), "Onaylı plan."))
        self.assertNotIn("confidence", ad.failed(RuntimeError("x")))


@unittest.skipUnless((REFERENCE / "extra-west-result.json").exists(), "reference uploads missing")
class ReferenceUploads(unittest.TestCase):
    def test_public_uploads_with_guessed_roles_are_not_ready(self):
        for path in sorted(REFERENCE.glob("extra-*-result.json")):
            with self.subTest(path=path.name):
                data = json.loads(path.read_text(encoding="utf-8"))
                bare, baseline = data["barePlan"], copy.deepcopy(data["plan"])
                baseline.pop("tour", None)
                report, plans = ad.direct(
                    b"x", bare, baseline, assess=scored, proposals=lambda b, s: []
                )
                self.assertTrue(report["confidence"]["blocking"])
                self.assertGreaterEqual(len(report["confidence"]["inferred"]), 3)
                for variant in list(plans) + [ad.BARE]:
                    self.assertEqual(ad.for_variant(report, variant)["status"], "review")


if __name__ == "__main__":
    unittest.main()
