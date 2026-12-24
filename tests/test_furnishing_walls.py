"""Fixtures, TV units and beds in a compact open-plan house (synthetic geometry)."""

import unittest

from planfilm.agents import art_critic
from planfilm.agents.autolayout import suggest_layout
from planfilm.agents.interior_agent import proposals


def _wall_gap(rect, level):
    """Distance from a rectangle to the nearest drawn wall face."""
    x, y, w, d = rect
    best = 9.0
    for x1, y1, x2, y2, t in level["walls"]:
        wx0, wx1 = min(x1, x2) - t / 2, max(x1, x2) + t / 2
        wy0, wy1 = min(y1, y2) - t / 2, max(y1, y2) + t / 2
        dx = max(wx0 - (x + w), x - wx1, 0)
        dy = max(wy0 - (y + d), y - wy1, 0)
        best = min(best, max(dx, dy))
    return best


def house(scale=1.0):
    """Three bedrooms, a shallow bath (2.3 x 1.4 m) and a living room open to a hall.

    ``scale`` stretches every length except the wall thickness (1.0 = 12.4 m wide).
    """
    walls = [
        [0, 0, 12.4, 0, 0.083],
        [0, 2.9, 7.04, 2.9, 0.069],
        [1.55, 3.7, 4.93, 3.7, 0.083],
        [0, 5.15, 12.4, 5.15, 0.055],
        [0, 0, 0, 5.15, 0.083],
        [2.4, 0, 2.4, 2.9, 0.069],
        [2.6, 3.7, 2.6, 5.15, 0.083],
        [4.72, 0, 4.72, 2.9, 0.069],
        [4.93, 3.7, 4.93, 5.15, 0.083],
        [7.04, 0, 7.04, 2.9, 0.083],
        [12.4, 0, 12.4, 5.15, 0.083],
        [1.55, 2.9, 1.55, 3.7, 0.083],
    ]
    door = lambda wall, offset, width=0.62: dict(  # noqa: E731
        wall=wall, kind="door", offset=offset, width=width, sill=0, height=2.18
    )
    openings = [
        door(0, 8.2, 1.2),
        door(1, 2.0),
        door(1, 4.34),
        door(1, 5.12),
        door(2, 2.33),
        door(3, 6.2, 0.7),
        door(4, 3.45),
        door(11, 0.4),
        dict(wall=0, kind="window", offset=1.27, width=0.64, sill=0.86, height=1.38),
        dict(wall=0, kind="window", offset=3.55, width=0.64, sill=0.86, height=1.38),
        dict(wall=0, kind="window", offset=5.94, width=0.64, sill=0.86, height=1.38),
        dict(wall=0, kind="window", offset=10.9, width=1.5, sill=0.86, height=1.38),
        dict(wall=3, kind="window", offset=1.59, width=0.61, sill=0.86, height=1.38),
        dict(wall=3, kind="window", offset=3.87, width=0.61, sill=0.86, height=1.38),
        dict(wall=3, kind="window", offset=8.55, width=0.61, sill=0.86, height=1.38),
        dict(wall=3, kind="window", offset=10.83, width=0.61, sill=0.86, height=1.38),
        dict(wall=4, kind="window", offset=1.46, width=0.65, sill=0.86, height=1.38),
        dict(wall=10, kind="window", offset=1.46, width=0.64, sill=0.86, height=1.38),
    ]
    cells = [
        ("bedroom", "Yatak odası", [0, 0, 2.4, 2.9]),
        ("bedroom", "Yatak odası 2", [2.4, 0, 2.32, 2.9]),
        ("bedroom", "Yatak odası 3", [4.72, 0, 2.32, 2.9]),
        ("kitchen", "Mutfak", [7.04, 0, 2.52, 2.72]),
        ("dining", "Yemek odası", [9.56, 0, 2.84, 2.72]),
        ("living", "Salon", [7.04, 2.72, 5.36, 2.43]),
        ("hall", "Hol", [1.55, 2.9, 5.49, 0.8]),
        ("hall", "Hol", [4.93, 3.7, 2.11, 1.45]),
        ("hall", "Servis girişi", [0, 2.9, 1.55, 0.8]),
        ("hall", "Servis girişi", [0, 3.7, 2.6, 1.45]),
        ("bath", "Banyo", [2.6, 3.7, 2.33, 1.45]),
    ]
    walls = [[v * scale for v in w[:4]] + w[4:] for w in walls]
    for o in openings:
        o["offset"] *= scale
        o["width"] = o["width"] * scale if o["width"] > 0.7 or o["kind"] == "window" else o["width"]
    cells = [(k, n, [v * scale for v in r]) for k, n, r in cells]
    hints = {"Yatak odası 2", "Yatak odası 3"}
    return {
        "version": 1,
        "name": "Dar banyolu ev",
        "floors": [
            {
                "name": "Zemin",
                "height": 3.05,
                "walls": walls,
                "openings": openings,
                "rooms": [
                    dict(kind=k, name=n, rect=r, **({"layout_hint": "paired_beds"} if n in hints else {}))
                    for k, n, r in cells
                ],
                "items": [],
            }
        ],
    }


def bedroom_house():
    """One 3.2 x 4.0 m children's room whose paired-bed template is shallower than the room."""
    return {
        "version": 1,
        "name": "Çocuk odası",
        "floors": [
            {
                "name": "Zemin",
                "height": 2.8,
                "walls": [
                    [0, 0, 3.2, 0, 0.1],
                    [3.2, 0, 3.2, 5.1, 0.1],
                    [3.2, 5.1, 0, 5.1, 0.1],
                    [0, 5.1, 0, 0, 0.1],
                    [0, 4, 3.2, 4, 0.1],
                ],
                "openings": [{"wall": 4, "kind": "door", "offset": 1.6, "width": 0.9}],
                "rooms": [
                    {
                        "kind": "bedroom",
                        "name": "Yatak odası",
                        "rect": [0, 0, 3.2, 4],
                        "layout_hint": "paired_beds",
                    },
                    {"kind": "hall", "name": "Hol", "rect": [0, 4, 3.2, 1.1]},
                ],
                "items": [],
            }
        ],
    }


def kinds_in(level, name):
    cell = next(c for c in level["rooms"] if c["name"] == name)
    x, y, w, d = cell["rect"]
    return [
        item
        for item in level["items"]
        if x <= item["rect"][0] + item["rect"][2] / 2 <= x + w
        and y <= item["rect"][1] + item["rect"][3] / 2 <= y + d
    ]


class FurnishingWallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.variants = {}
        for scale in (1.0, 14 / 12.4, 17.2 / 12.4):
            bare = house(scale)
            baseline = suggest_layout(bare)
            # The camera walk is not under test and is slow to rebuild per variant.
            baseline.pop("tour", None)
            cls.variants[f"temel {scale:.2f}"] = baseline
            for entry in proposals(bare, baseline):
                cls.variants[f"{entry['id']} {scale:.2f}"] = entry["plan"]

    def test_variants_were_offered(self):
        self.assertIn("acik 1.00", self.variants)

    def test_shallow_bath_gets_all_fixtures(self):
        for name, plan in self.variants.items():
            with self.subTest(name):
                kinds = {i["kind"] for i in kinds_in(plan["floors"][0], "Banyo")}
                self.assertTrue({"toilet", "sink", "shower"} <= kinds, kinds)

    def test_tv_stands_against_a_drawn_wall(self):
        for name, plan in self.variants.items():
            level = plan["floors"][0]
            for tv in [i for i in level["items"] if i["kind"] == "tv"]:
                with self.subTest(name):
                    self.assertLessEqual(_wall_gap(tv["rect"], level), 0.3)

    def test_critic_has_no_fixture_tv_or_unusable_counter_findings(self):
        for name, plan in self.variants.items():
            issues = art_critic.assess(None, plan)["issues"]
            with self.subTest(name):
                for text in issues:
                    self.assertNotIn("vitrifiye", text)
                    self.assertNotIn("TV ünitesi odanın ortasında", text)
                    self.assertFalse("tezgâh" in text and "kullanılamıyor" in text, text)

    def test_no_piece_is_left_without_a_walkway(self):
        for name, plan in self.variants.items():
            issues = art_critic.assess(None, plan)["issues"]
            with self.subTest(name):
                self.assertEqual([i for i in issues if "kullanılamıyor" in i], [])

    def test_bed_heads_touch_the_wall(self):
        plans = dict(self.variants, kamera=suggest_layout(bedroom_house()))
        for name, plan in plans.items():
            level = plan["floors"][0]
            beds = [i for i in level["items"] if i["kind"] in ("bed", "single")]
            self.assertTrue(beds, name)
            for bed in beds:
                x, y, w, d = bed["rect"]
                head = {
                    0: (x, y, w, 0.01),
                    90: (x + w - 0.01, y, 0.01, d),
                    180: (x, y + d - 0.01, w, 0.01),
                    270: (x, y, 0.01, d),
                }[bed["rotation"]]
                with self.subTest(name):
                    self.assertLessEqual(_wall_gap(head, level), 0.2, bed)


if __name__ == "__main__":
    unittest.main()
