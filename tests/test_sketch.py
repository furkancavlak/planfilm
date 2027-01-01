"""A plan made from the measures of a front: the front is the one that was read, the rest is a house."""

import random
import unittest

from planfilm.agents import autolayout, contract
from planfilm.building import sketch

FRONT = {
    "front": 12.0, "depth": None,
    "blocks": [dict(width=5.0, forward=1.5, storeys=2), dict(width=7.0, forward=0.0, storeys=2)],
    "openings": [
        dict(storey=0, kind="window", at=2.5, width=1.8, height=1.5, sill=0.8),
        dict(storey=0, kind="door", at=6.2, width=1.0, height=2.1, sill=0.0),
        dict(storey=0, kind="window", at=9.5, width=1.0, height=1.5, sill=0.8),
        dict(storey=1, kind="window", at=2.5, width=1.0, height=1.5, sill=0.8),
        dict(storey=1, kind="window", at=6.4, width=1.0, height=1.5, sill=0.8),
        dict(storey=1, kind="window", at=9.5, width=1.0, height=1.5, sill=0.8),
    ],
}


def shape(seed):
    """A front as a model might read it, odd ones included."""
    r = random.Random(seed)
    storeys, front = r.choice((1, 2, 2, 3)), r.uniform(7, 26)
    blocks = [dict(width=r.uniform(1.5, 8), forward=r.choice((0, 0, 1.2, 2.5)), storeys=max(1, storeys - r.choice((0, 0, 1))))
              for _ in range(r.choice((1, 1, 2, 3)))]
    openings = []
    for f in range(storeys):
        count, width, height, sill = r.randint(1, 8), r.choice((0.9, 1.2, 1.8, 2.6)), r.choice((1.2, 1.5, 2.3)), r.choice((0, 0.5, 0.9))
        door = r.randrange(count + 1) if not f else None  # the last one: no door to be seen
        for i in range(count):
            openings.append(dict(storey=f, kind="door" if i == door else "window", at=front * (i + 0.5) / count,
                                 width=1.1 if i == door else width, height=height, sill=sill))
    return dict(front=front, depth=r.choice((None, 9, 11)), blocks=blocks, openings=openings)


def outer(level):
    """(opening, x, y of its middle) for everything in the walls of 30 cm."""
    for o in level["openings"]:
        a, b, c, d, thick = level["walls"][o["wall"]]
        if thick == sketch.OUT:
            yield (o, a + o["offset"], b) if b == d else (o, a, b + o["offset"])


class Front(unittest.TestCase):
    def test_the_front_is_the_one_that_was_read(self):
        plan = sketch.plan(FRONT, "Ev")
        contract.validate(plan)
        self.assertEqual(len(plan["floors"]), 2)
        for f, level in enumerate(plan["floors"]):
            self.assertEqual(max(r["rect"][0] + r["rect"][2] for r in level["rooms"]), 12.0)
            back = sketch._House(FRONT).depth
            found = sorted((round(x, 2), o["kind"], o["width"]) for o, x, y in outer(level) if y >= back)
            read = sorted((o["at"], o["kind"], o["width"]) for o in FRONT["openings"] if o["storey"] == f)
            self.assertEqual(found, read)
        # The left part stands out by what was read.
        depths = {round(r["rect"][1] + r["rect"][3], 2) for r in plan["floors"][0]["rooms"] if r["rect"][1] > 5}
        self.assertEqual(round(max(depths) - min(depths), 2), 1.5)

    def test_a_front_without_a_door_gets_one(self):
        given = {**FRONT, "openings": [o for o in FRONT["openings"] if o["kind"] == "window"]}
        for openings in (given["openings"], [dict(storey=0, kind="window", at=6, width=11.4, height=2.3, sill=0)]):
            plan = sketch.plan({**given, "openings": openings}, "Ev")
            contract.validate(plan)
            self.assertEqual([o["kind"] for o, *_ in outer(plan["floors"][0])].count("door"), 1)

    def test_a_narrow_upper_storey_keeps_its_window_and_stair(self):
        blocks = [dict(width=w, storeys=n, forward=0) for w, n in ((4, 1), (3, 2), (4, 1))]
        openings = [{**o, "at": 5.5} for o in (FRONT["openings"][1], FRONT["openings"][3])]
        plan = sketch.plan(dict(front=11, blocks=blocks, openings=openings), "Ev")
        contract.validate(plan)
        self.assertEqual(len(plan["floors"]), 2)
        ground, upper = plan["floors"]
        self.assertEqual([(x, o["width"]) for o, x, y in outer(upper) if y == sketch.DEPTHS[0]], [(5.5, 1.0)])
        for level in (ground, upper):
            self.assertGreaterEqual(min(r["rect"][2] for r in level["rooms"]), 1.19)
        furnished = autolayout.suggest_layout(plan)
        contract.validate(furnished)
        self.assertIn("stairs", [i["kind"] for i in furnished["floors"][0]["items"]])

    def test_stairs_do_not_leave_a_centimetre_wide_room(self):
        blocks = [dict(width=5.21, storeys=2, forward=0), dict(width=4, storeys=1, forward=0)]
        door = {**FRONT["openings"][1], "at": 4}
        plan = sketch.plan(dict(front=9.21, blocks=blocks, openings=[door]), "Ev")
        contract.validate(plan)
        upper = plan["floors"][1]
        self.assertGreaterEqual(min(r["rect"][2] for r in upper["rooms"]), 1.19)

    def test_a_door_replacing_narrow_glass_leaves_a_gap_on_both_sides(self):
        def entrance(panes):
            openings = [{**FRONT["openings"][0], "at": x, "width": w} for x, w in panes]
            plan = sketch.plan(dict(front=8, blocks=[dict(width=8, storeys=1, forward=0)], openings=openings), "Ev")
            contract.validate(plan)
            return [(o["kind"], x, o["width"]) for o, x, y in outer(plan["floors"][0]) if y == sketch.DEPTHS[0]]

        front = entrance([(2, 3.2), (4, 0.5), (6, 3.2)])
        self.assertEqual(front, [("window", 1.89, 2.98), ("door", 4, 1), ("window", 6.11, 2.98)])
        # The small pane on the left would have only 23 cm left.
        front = entrance([(1.7, 2.6), (3.375, 0.45), (4, 0.5), (6, 3.2)])
        self.assertEqual(front, [("window", 1.7, 2.6), ("door", 4, 1), ("window", 6.11, 2.98)])

    def test_storey_names_match_the_studio_catalogue(self):
        blocks = [dict(width=12, storeys=3, forward=0)]
        plan = sketch.plan({**FRONT, "blocks": blocks}, "Ev")
        self.assertEqual([f["name"] for f in plan["floors"]], ["Zemin kat", "1. Kat", "2. Kat"])

    def test_what_is_guessed_is_said(self):
        self.assertIn("tahmindir", sketch.plan(FRONT, "Ev")["notes"][0])


class AnyFront(unittest.TestCase):
    def test_every_front_gives_a_plan_that_can_be_walked(self):
        for seed in range(60):
            with self.subTest(seed=seed):
                given = shape(seed)
                plan = sketch.plan(given, "Ev")
                contract.validate(plan)
                self.assertEqual(plan, sketch.plan(given, "Ev"))
                ground = plan["floors"][0]
                self.assertEqual([o["kind"] for o, *_ in outer(ground)].count("door"), 1)
                for level in plan["floors"]:
                    self.assertGreaterEqual(min(min(r["rect"][2:]) for r in level["rooms"]), 1.19)
                    self.assertIn("bath", [r["kind"] for r in level["rooms"]])
                    self.assertEqual([r["kind"] for r in level["rooms"]].count("stairs"), int(len(plan["floors"]) > 1))
                    for o, x, y in outer(level):  # no inner wall ends in a window of the front
                        a, _, c, _, _ = level["walls"][o["wall"]]
                        if a != c:
                            inner = [w[0] for w in level["walls"] if w[4] == sketch.IN and w[0] == w[2] and y in (w[1], w[3])]
                            self.assertFalse([v for v in inner if abs(v - x) < o["width"] / 2])
                self.assertIn("living", [r["kind"] for r in ground["rooms"]])
                self.assertIn("kitchen", [r["kind"] for r in ground["rooms"]])

    def test_the_layout_finds_the_way_and_the_stair(self):
        for seed in range(8):
            with self.subTest(seed=seed):
                plan = autolayout.suggest_layout(sketch.plan(shape(seed), "Ev"))
                contract.validate(plan)
                self.assertIn("path", plan["tour"])
                if len(plan["floors"]) > 1:
                    self.assertIn("stairs", [i["kind"] for i in plan["floors"][0]["items"]])


if __name__ == "__main__":
    unittest.main()
