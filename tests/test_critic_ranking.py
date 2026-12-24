"""Furnishing alternatives must be ranked by measurable design quality.

Synthetic plans only: an 11 x 6 m ground floor with an open living room and
kitchen. Architecture is identical across alternatives, so every score
difference comes from furnishing.
"""

import copy
import io
import unittest

from PIL import Image, ImageDraw

from planfilm.agents import art_critic

ARCH_KEYS = {k for k, v in art_critic._RULES.items() if v[0] == "arch"}


def item(kind, x, y, w, h):
    return {"kind": kind, "rect": [x, y, w, h]}


def house(items=()):
    floor = {
        "name": "Zemin",
        "walls": [
            [0, 0, 11, 0, 0.2],
            [11, 0, 11, 6, 0.2],
            [11, 6, 0, 6, 0.2],
            [0, 6, 0, 0, 0.2],
        ],
        "rooms": [
            {"name": "Salon", "kind": "living", "rect": [0, 0, 7, 6]},
            {"name": "Mutfak", "kind": "kitchen", "rect": [7, 0, 4, 6]},
        ],
        # Entrance door at x 3.0..4.0 on the bottom wall.
        "openings": [{"kind": "door", "wall": 2, "width": 1.0, "offset": 7.5}],
        "items": [copy.deepcopy(i) for i in items],
    }
    return {"floors": [floor]}


KITCHEN = [
    item("counter", 10.3, 0.5, 0.55, 4.0),
    item("sink", 10.35, 1.0, 0.45, 0.5),
]
DINING = [
    item("table", 8.0, 2.0, 1.6, 0.9),
    item("chair", 8.1, 1.4, 0.5, 0.5),
    item("chair", 9.0, 1.4, 0.5, 0.5),
    item("chair", 8.1, 3.0, 0.5, 0.5),
    item("chair", 9.0, 3.0, 0.5, 0.5),
]
GOOD_LIVING = [
    item("cabinet", 2.0, 0.1, 2.0, 0.45),
    item("tv", 2.4, 0.15, 1.2, 0.2),
    item("sofa", 2.1, 3.6, 2.8, 0.9),
    item("coffee", 2.9, 2.5, 1.2, 0.6),
    item("rug", 1.9, 1.9, 3.2, 2.2),
    item("chair", 1.0, 2.3, 0.8, 0.8),
    item("chair", 5.2, 2.3, 0.8, 0.8),
]
GOOD = GOOD_LIVING + DINING + KITCHEN
POOR = [
    item("tv", 3.0, 2.8, 1.2, 0.2),  # floating in the middle of the room
    item("sofa", 2.1, 4.0, 2.2, 0.9),  # three seats for a 42 m² room, no sofa table
    item("table", 3.0, 5.1, 1.2, 0.7),  # in front of the entrance, no chairs
] + KITCHEN


def run(plan, raw=None):
    return art_critic.assess(raw, plan)


def arch_penalties(result):
    return {k: v for k, v in result["metrics"]["penalties"].items() if k in ARCH_KEYS}


class RankingTest(unittest.TestCase):
    def test_professional_layout_beats_poor_baseline_by_margin(self):
        good, poor = run(house(GOOD)), run(house(POOR))
        self.assertEqual(
            good["metrics"]["architecture_score"], poor["metrics"]["architecture_score"]
        )
        self.assertGreaterEqual(good["score"], poor["score"] + 3)
        self.assertGreater(
            good["metrics"]["furnishing_score"], poor["metrics"]["furnishing_score"] + 10
        )
        penalties = poor["metrics"]["penalties"]
        for key in ("seating", "placement", "door_zone", "dining_set", "focal"):
            self.assertIn(key, penalties)
        text = " ".join(poor["issues"])
        self.assertIn("TV ünitesi odanın ortasında", text)
        self.assertIn("kapısının önünde", text)
        quality = poor["metrics"]["arrangement"]
        self.assertGreaterEqual(quality["floating_items"], 1)
        self.assertGreaterEqual(quality["door_obstructions"], 1)
        self.assertLess(quality["seats_facing"], quality["seats_needed"])

    def test_good_layout_has_no_quality_findings(self):
        result = run(house(GOOD))
        penalties = result["metrics"]["penalties"]
        for key in (
            "seating",
            "placement",
            "door_zone",
            "dining_set",
            "focal",
            "balance",
            "overfill",
        ):
            self.assertNotIn(key, penalties)
        quality = result["metrics"]["arrangement"]
        self.assertEqual(quality["seats_facing"], quality["seats_needed"])

    def test_raw_density_is_not_rewarded(self):
        good = run(house(GOOD))
        padded = run(
            house(
                GOOD
                + [
                    item("chair", 1.0, 3.4, 0.7, 0.7),
                    item("chair", 5.3, 3.4, 0.7, 0.7),
                    item("plant", 0.2, 0.2, 0.4, 0.4),
                    item("plant", 6.4, 0.2, 0.4, 0.4),
                    item("plant", 0.2, 5.4, 0.4, 0.4),
                    item("plant", 6.4, 5.4, 0.4, 0.4),
                ]
            )
        )
        self.assertLessEqual(padded["score"], good["score"])
        self.assertLessEqual(
            padded["metrics"]["furnishing_score"], good["metrics"]["furnishing_score"]
        )

    def test_missing_dining_place_and_incomplete_table_set(self):
        good = run(house(GOOD))
        no_dining = run(house(GOOD_LIVING + KITCHEN))
        self.assertIn("dining_set", no_dining["metrics"]["penalties"])
        self.assertIn("yemek masası yok", " ".join(no_dining["issues"]))
        self.assertGreaterEqual(no_dining["metrics"]["arrangement"]["dining_missing"], 1)
        self.assertLess(no_dining["score"], good["score"])
        bare_table = run(house(GOOD_LIVING + DINING[:1] + KITCHEN))
        self.assertIn("sandalye var", " ".join(bare_table["issues"]))
        self.assertEqual(bare_table["metrics"]["arrangement"]["incomplete_tables"], 1)

    def test_tv_against_wall_beats_floating_tv(self):
        floating = [i for i in GOOD if i["kind"] not in ("tv", "cabinet")]
        floating.append(item("tv", 2.9, 1.2, 1.2, 0.2))
        a, b = run(house(GOOD)), run(house(floating))
        self.assertIn("placement", b["metrics"]["penalties"])
        self.assertNotIn("placement", a["metrics"]["penalties"])
        self.assertGreater(a["metrics"]["furnishing_score"], b["metrics"]["furnishing_score"])

    def test_architecture_stable_across_alternatives(self):
        bare, good, poor = run(house()), run(house(GOOD)), run(house(POOR))
        self.assertEqual(arch_penalties(bare), arch_penalties(good))
        self.assertEqual(arch_penalties(bare), arch_penalties(poor))
        self.assertIn("unfurnished", bare["metrics"]["penalties"])


def source_png(ppm=40):
    image = Image.new("RGB", (11 * ppm + 1, 6 * ppm + 1), "white")
    draw = ImageDraw.Draw(image)
    t = int(0.2 * ppm)
    draw.line([(0, 0), (11 * ppm, 0)], fill="black", width=t)
    draw.line([(11 * ppm, 0), (11 * ppm, 6 * ppm)], fill="black", width=t)
    draw.line([(11 * ppm, 6 * ppm), (4 * ppm, 6 * ppm)], fill="black", width=t)
    draw.line([(3 * ppm, 6 * ppm), (0, 6 * ppm)], fill="black", width=t)
    draw.line([(0, 6 * ppm), (0, 0)], fill="black", width=t)
    # A thick stroke under the sofa position: a wall the model lacks.
    draw.line(
        [(int(1.5 * ppm), int(4.0 * ppm)), (int(5.5 * ppm), int(4.0 * ppm))], fill="black", width=t
    )
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class SourceStabilityTest(unittest.TestCase):
    def test_source_findings_do_not_depend_on_suggested_items(self):
        raw = source_png()

        def plan(items):
            p = house(items)
            p["floors"][0].update(source_box=[0, 0, 441, 241], px_per_m=40)
            return p

        bare, good, poor = run(plan([]), raw), run(plan(GOOD), raw), run(plan(POOR), raw)
        floors = [r["metrics"]["floors"][0] for r in (bare, good, poor)]
        self.assertEqual(
            {f.get("missing_wall_m") for f in floors}, {floors[0].get("missing_wall_m")}
        )
        self.assertEqual(arch_penalties(bare), arch_penalties(good))
        self.assertEqual(arch_penalties(bare), arch_penalties(poor))
        self.assertEqual(
            good["metrics"]["architecture_score"], bare["metrics"]["architecture_score"]
        )


def duplex(party_wall=True):
    walls = [
        [0, 0, 12, 0, 0.2],
        [12, 0, 12, 6, 0.2],
        [12, 6, 0, 6, 0.2],
        [0, 6, 0, 0, 0.2],
    ]
    rooms = [
        {"name": "Mutfak", "kind": "kitchen", "rect": [3.0, 0.1, 2.9, 2.9]},
        {"name": "Mutfak", "kind": "kitchen", "rect": [6.1, 0.1, 2.9, 2.9]},
        {"name": "Salon", "kind": "living", "rect": [0.1, 3.1, 5.8, 2.8]},
        {"name": "Oturma", "kind": "living", "rect": [6.1, 3.1, 5.8, 2.8]},
    ]
    if party_wall:
        walls.append([6, 0, 6, 6, 0.2])
    else:
        rooms.append({"name": "Geçiş", "kind": "hall", "rect": [5.9, 0.1, 0.2, 5.8]})
    openings = [
        {"kind": "door", "wall": 2, "width": 1.0, "offset": 3.0},
        {"kind": "door", "wall": 2, "width": 1.0, "offset": 9.0},
    ]
    return {
        "floors": [
            {"name": "Zemin", "walls": walls, "rooms": rooms, "openings": openings, "items": []}
        ]
    }


class UnitTest(unittest.TestCase):
    def test_mirrored_duplex_kitchens_are_not_disjoint(self):
        result = run(duplex(True))
        self.assertNotIn("disjoint", result["metrics"]["penalties"])
        self.assertEqual(result["metrics"]["floors"][0]["separate_units"], 1)
        self.assertEqual(result["metrics"]["kitchens"], 2)

    def test_kitchen_split_by_open_sliver_is_still_reported(self):
        result = run(duplex(False))
        self.assertIn("disjoint", result["metrics"]["penalties"])
        self.assertIn("kopuk", " ".join(result["issues"]))


def entry_plan(path=None):
    floor = {
        "name": "Zemin",
        "walls": [[0, 0, 6, 0, 0.2], [6, 0, 6, 5, 0.2], [6, 5, 0, 5, 0.2], [0, 5, 0, 0, 0.2]],
        # The room stops 1.1 m short of the entrance wall, so the door has no room side.
        "rooms": [{"name": "Salon", "kind": "living", "rect": [0.1, 0.1, 5.8, 3.8]}],
        "openings": [{"kind": "door", "wall": 2, "width": 1.0, "offset": 3.0}],
        "items": [],
    }
    plan = {"floors": [floor]}
    if path is not None:
        plan["tour"] = {"entry": 0, "path": path}
    return plan


class WalkEntranceTest(unittest.TestCase):
    def test_no_entry_without_walk_evidence(self):
        result = run(entry_plan())
        self.assertIn("no_entry", result["metrics"]["penalties"])

    def test_near_real_walk_entrance_counts_as_entry(self):
        result = run(entry_plan([[3.0, 7.0, 1.6], [3.0, 3.5, 1.6]]))
        self.assertNotIn("no_entry", result["metrics"]["penalties"])
        self.assertEqual(result["metrics"]["floors"][0]["entry_evidence"], "walk")

    def test_far_walk_point_is_not_evidence(self):
        result = run(entry_plan([[3.0, 7.0, 1.6], [3.0, 0.5, 1.6]]))
        self.assertIn("no_entry", result["metrics"]["penalties"])


if __name__ == "__main__":
    unittest.main()
