"""Clear ground, actual opening cameras and final keys, without Blender."""

import json
import math
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

from planfilm import worksite
from planfilm.building import flight, showcase, site_pieces, staging
from planfilm.camera import edit, film_shots, tour
from planfilm.landscape import explore_site, plot, site_layout, yard
from tests import houses

AVLU = json.loads((Path(__file__).resolve().parents[1] / "examples/avlu.json").read_text(encoding="utf-8"))
HOUSE = dict(AVLU, opening="staged", look={"facade": "ege"})
TREES = [(10.95, 10.3, 1), (1.08, 10.7, 1), (13.5, -1, 1)]


def distance(rect, other):
    x, y, w, d = rect
    u, v, a, b = other
    return math.hypot(max(x - u - a, u - x - w, 0), max(y - v - b, v - y - d, 0))


class GroundTests(unittest.TestCase):
    def check_site(self, plan, entry, views, trees=(), garden=None):
        pallets, box = worksite.stands(plan)
        ring = plot.corners(plan)
        if not ring:
            self.assertEqual(pallets, flight.stands(box))
        args = plan, entry, pallets, views, trees, garden
        places = worksite.layout(*args)
        self.assertEqual(places, worksite.layout(*args))
        self.assertEqual(len(places), len({p.kind for p in places}))
        levels = plan["floors"]
        left, rear, right, front = site_layout.bounds(levels)
        points = [(left + (right - left) * i / 6, rear + (front - rear) * j / 3, 0.4)
                  for i in range(7) for j in range(4)]
        taken = []
        for x, y, turn in pallets:
            w, d = (1.05, 1.5) if turn else (1.5, 1.05)
            taken.append((x - w / 2, -y - d / 2, w, d))
        if garden:
            taken.extend(yard.taken(garden))
            taken.extend((x - 0.25, y - 0.25, 0.5, 0.5) for x, y, _ in garden["palms"])
        else:
            court = explore_site.forecourt(levels, entry)
            taken.append((court.path_x - court.path_width / 2, court.step_start, court.path_width, 12))
            water = explore_site.pool_bounds(levels, entry, explore_site.wants_pool(plan), explore_site.ahead(plan))
            if water:
                x, y, u, v = water
                taken.append((x, y, u - x, v - y))
        woods = [(x, y, 0.4) for x, y, *_ in plot.woods(plan)]
        for p in places:
            for level in levels:
                for room in level["rooms"]:
                    self.assertGreaterEqual(distance(p.rect, room["rect"]), 0.8)
                for x, y, u, v, t in level["walls"]:
                    for k in range(21):
                        point = (x + (u - x) * k / 20, y + (v - y) * k / 20, 0, 0)
                        self.assertGreaterEqual(distance(p.rect, point), 0.8 + t / 2)
            if ring:
                self.assertTrue(plot.holds(ring, plot.box(*p.rect), plot.THICK))
            for rect in taken:
                self.assertGreater(distance(p.rect, rect), 0)
            taken.append(p.rect)
            for x, y, radius in [*trees, *woods]:
                self.assertGreaterEqual(distance(p.rect, (x, y, 0, 0)), radius)
            for eye in views:
                self.assertFalse(film_shots.blocks(eye, points, p.x, p.y, p.height, math.hypot(p.width, p.depth) / 2))
            if p.kind == "scaffold":
                self.assertTrue(any(math.dist((x, y), (u, v)) >= 3.2 and
                                    abs((u - x) * math.sin(p.angle) - (v - y) * math.cos(p.angle)) < 1e-6
                                    and distance(p.rect, (min(x, u), min(y, v), abs(u - x), abs(v - y))) < 3.2
                                    for x, y, u, v, _ in levels[0]["walls"]))
        return {p.kind for p in places}

    def test_every_build_view_and_the_edit(self):
        entry = tour.validate_tour(HOUSE)
        for camera in ("auto", "corner", "entrance", "overhead", "facade", "edit"):
            with self.subTest(camera=camera):
                plan = HOUSE if camera == "edit" else dict(HOUSE, opening={"camera": camera})
                cuts = edit.setups(plan) if camera == "edit" else None
                views = worksite.eyes(plan, entry, cuts)
                self.assertGreater(len(views), 100)
                kinds = self.check_site(plan, entry, views, TREES)
                self.assertEqual(kinds, {"tiles", "timber", "sand", "scaffold"})

    def test_upper_floor_pool_and_planned_garden(self):
        plan = dict(HOUSE, floors=HOUSE["floors"] * 2, site={"pool": True})
        entry = tour.validate_tour(plan)
        views = worksite.eyes(plan, entry, None)
        self.assertIsNotNone(explore_site.pool_bounds(plan["floors"], entry, True))
        garden = yard.lay(plan, {})
        self.assertTrue(garden)
        for laid in (None, garden):
            kinds = self.check_site(plan, entry, views, TREES, laid)
            self.assertIn("scaffold", kinds)

    def test_random_outlines_with_a_plot_and_cut_corners(self):
        cut = False
        for seed in range(12):
            plan = houses.with_entrance(houses.house(seed), seed)
            if seed % 2:
                houses.cut(plan, seed)
            cut |= bool(plan["floors"][0].get("oblique"))
            x, y, w = yard.entrance(plan)
            entry = x, y, w, 2.18
            plan["tour"]["path"] = [[x, y + 3, 1.5], [x, y - 0.5, 1.5]]
            a, b, u, v = site_layout.bounds(plan["floors"])
            ring = [(a - 4, b - 4), (u + 4, b - 4), (u + 4, v + 1), (u, v + 5), (a - 4, v + 5)]
            plan.update(opening="staged", site=dict(pool=True, plot=dict(corners=ring)), look=HOUSE["look"])
            before = deepcopy(plan)
            with self.subTest(seed=seed):
                views = worksite.eyes(plan, entry, None)
                kinds = self.check_site(plan, entry, views, [(u + 1.7, v - 1, 1)])
                self.assertTrue(kinds)
                self.assertEqual(plan, before)
        self.assertTrue(cut)

    def test_tight_plot_classic_and_roof_choices(self):
        entry = tour.validate_tour(HOUSE)

        def kinds(plan):
            return {p.kind for p in worksite.layout(plan, entry, worksite.stands(plan)[0], [])}

        self.assertFalse(kinds(AVLU))
        self.assertFalse(kinds(dict(HOUSE, opening="classic")))
        self.assertFalse(kinds(dict(HOUSE, site={"plot": {"corners": plot.box(-1, -1, 14, 10)}})))
        self.assertNotIn("tiles", kinds(dict(AVLU, opening="staged")))
        for parts, expected in (({"roof": "flat"}, False), ({"cover": "slate"}, True), ({"cover": "metal"}, False)):
            self.assertEqual("tiles" in kinds(dict(HOUSE, look=dict(facade="ege", parts=parts))), expected)


class GeometryTests(unittest.TestCase):
    def test_the_loads_fit_their_reserved_ground(self):
        for floors in (1, 2, 12):
            scaffold, timber, pallet = Mock(), Mock(), Mock()
            site_pieces.scaffold(scaffold, floors, "steel", "wood", "rubber")
            site_pieces.timber(timber, "wood", "spacer")
            site_pieces.pallet(pallet, "wood")
            self.assertEqual(sum(call.args[2] == "rubber" for call in scaffold.tube.call_args_list), 4)
            self.assertEqual(sum(call.args[-1] == "spacer" for call in timber.box.call_args_list), 24)
            for kind, shape in (("scaffold", scaffold), ("timber", timber), ("tiles", pallet)):
                w, d, h = site_pieces.size(kind, floors)
                for call in shape.box.call_args_list:
                    x, u, y, v, z, top, _ = call.args
                    self.assertTrue(-w / 2 <= x < u <= w / 2 and -d / 2 <= y < v <= d / 2 and 0 <= z < top <= h)
            w, d, h = site_pieces.size("scaffold", floors)
            self.assertLessEqual(h, 4.8)
            for call in scaffold.tube.call_args_list:
                path, radius = call.args[:2]
                for x, y, z in path:
                    self.assertTrue(abs(x) + radius <= w / 2 and abs(y) <= d / 2 and z + radius <= h)
        for slate in (False, True):
            tiers = [list(site_pieces.tiles(i, slate)) for i in range(4)]
            for lower, upper in zip(tiers, tiers[1:]):
                self.assertLess(max(z for x, y, z in lower), min(z for x, y, z in upper))
            for tier in tiers:
                for x, y, z in tier:
                    self.assertTrue(-0.49 <= x <= 0.49 if slate else -0.51 <= x <= 0.4)
                    self.assertTrue(-0.47 <= y <= 0.05 and 0.12 < z < 0.86)

    def test_heap_dwindles_but_keeps_the_shovel_planted(self):
        shovel = Mock()
        site_pieces.shovel(shovel, "metal", "wood")
        blade = shovel.add.call_args.args[0]
        previous = 1
        for stage in range(3):
            heap = Mock()
            site_pieces.heap(heap, stage, "sand")
            points = heap.add.call_args.args[0]
            self.assertLess(max(math.hypot(x, y) for x, y, z in points), 0.98)
            height = max(z for x, y, z in points)
            self.assertLess(height, previous)
            self.assertGreater(height, min(z for x, y, z in blade))
            previous = height


class TimingTests(unittest.TestCase):
    def test_stock_changes_only_during_its_beat_and_everything_leaves(self):
        for n in range(1, 13):
            clock = staging.timeline(n)
            windows = site_pieces.windows(clock)
            start, end = windows["whole"]
            self.assertEqual(start, staging.deliveries(clock["levels"])[0][0])
            self.assertTrue(clock["roof"][1] < end <= showcase.ROOF_END)
            for (_, a), (b, _) in zip(windows["sand"], windows["sand"][1:]):
                self.assertEqual(a, b)
                self.assertTrue(any(level["start"] < b < level["bricks"] for level in clock["levels"]))
            departures = [b for a, b in windows["tiles"]]
            self.assertEqual(departures, sorted(set(departures), reverse=True))
            self.assertTrue(all(clock["roof"][0] < t <= clock["roof"][1] for t in departures))
            for a, b in [windows["whole"], *windows["sand"], *windows["tiles"]]:
                self.assertTrue(start <= a < b <= end)
                self.assertEqual(site_pieces.visibility(a, b), ((a - 1, True), (a, False), (b, True)))

    def test_shutters_open_outwards_and_finish_at_the_original_transform(self):
        self.assertEqual(list(staging.shutter_leaves(2, 1.5, (1.3, 0.8), 0.16)), [(-1, 1, 1), (1, 0.5, 2)])
        self.assertFalse(list(staging.shutter_leaves(2, 1.5, (0.5, 0.5), 0.16)))
        for floors, count in ((1, 6), (2, 12), (12, 150)):
            clock = staging.timeline(floors)
            last = clock["joinery"][1]
            for n in range(count):
                left, right = [staging.shutter_keys(clock, n, count, side) for side in (-1, 1)]
                self.assertEqual(left, tuple((t, hide, z, -angle) for t, hide, z, angle in right))
                self.assertTrue(right[0][1])
                self.assertGreater(right[1][0], max(last, clock["levels"][-1]["bricks"]))
                last = right[1][0]
                self.assertTrue(all(a[0] < b[0] for a, b in zip(right, right[1:])))
                self.assertGreater(right[1][2], right[2][2])
                self.assertGreater(right[2][3], math.pi / 2)
                self.assertEqual(right[-3][3], 0)
                self.assertTrue(0 < right[-2][3] < 0.1)
                self.assertEqual(right[-1][1:], (False, 0, 0))
                self.assertLess(right[-1][0], showcase.ROOF_END)


if __name__ == "__main__":
    unittest.main()
