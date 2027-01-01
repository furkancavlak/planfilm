"""The garden that fits itself to the house: tried on many plans, never rendered."""

import json
import math
import unittest
from pathlib import Path
from unittest import mock

import full_set
import houses

from planfilm import film_style
from planfilm.agents import brief, contract, route
from planfilm.camera import edit, film_shots
from planfilm.furniture import packs, placement
from planfilm.landscape import environments, plot, yard
from planfilm.shared import orient

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "avlu.json"
SIZES = {
    "garden_lounger": [0.72, 2.0, 0.88], "garden_swing": [1.05, 1.1, 1.95], "garden_dog": [0.57, 1.08, 0.55],
    "garden_bicycle": [1.75, 0.58, 1.08], "garden_float": [1.12, 1.35, 1.1], "garden_oven": [1.2, 1.2, 2.05],
    "garden_boots": [0.76, 0.36, 0.52], "garden_barrow": [0.64, 1.45, 0.88], "garden_chair": [0.57, 0.66, 0.86],
    "garden_lantern": [0.22, 0.24, 0.53], "garden_pot": [0.7, 0.66, 0.84], "garden_bottle": [0.08, 0.08, 0.3],
}
RECORDS = full_set.RECORDS | {k: {"id": k, "types": [k], "rank": {k: 0}, "size_m": v} for k, v in SIZES.items()}


def street(seed):
    return houses.with_entrance(houses.house(seed), seed)


def kinds(garden):
    return [i["kind"] for i in garden["items"]]


class Yard(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(EXAMPLE.read_text(encoding="utf-8"))

    def test_avlu_keeps_its_palms_and_lavender(self):
        for seed in range(32):
            garden = yard.lay(dict(street(seed), environment="avlu"), RECORDS)
            self.assertEqual(list(yard.accents(garden)), [])
            self.assertEqual(garden.get("flowers", ("lavender",)), ("lavender",))

    def test_style_and_switches_choose_the_accents(self):
        for style in ("ege", "lavanta"):
            plan = dict(self.plan, environment=style)
            garden = yard.lay(plan, RECORDS)
            self.assertIn("garden_cypress", kinds(garden))
            self.assertEqual("garden_olive" in kinds(garden), style == "ege")
            self.assertFalse(garden["palms"])
            self.assertIn("lavender", environments.planting(plan)[1])
            self.assertEqual(len(garden["lamps"]["trees"]), len(list(yard.accents(garden))))
            off = yard.lay(dict(plan, site={"without": ["flowers", "palms"], "region": "east"}), RECORDS)
            self.assertFalse(off["beds"] or off["lamps"]["trees"] or list(yard.accents(off)))
            self.assertIsNone(yard.lay(dict(plan, site={"garden": False}), RECORDS))

    def test_no_woodland_tree_grows_through_a_garden_tree(self):
        met = 0
        for style in ("ege", "lavanta"):
            plan = dict(self.plan, environment=style, pack="tasev", film="tasev")
            plan["yard"] = yard.lay(plan, RECORDS)
            hidden = set(film_shots.hidden_trees(plan, []))
            for x, y, _, wide in yard.accents(plan["yard"]):
                for u, v, _, w, *_ in edit.Site(plan).trees:
                    if math.dist((x, y), (u, v)) < 0.4 * (wide + w):
                        met += 1
                        self.assertIn((u, v), hidden)
        self.assertGreater(met, 0)

    def test_region_survives_studio_and_rotation_and_can_be_cleared(self):
        plan = dict(self.plan, environment="ege", site={"without": ["palms"]})
        saved = brief.prepare(plan, "", {"kind": "walk", "region": "east"})["plan"]
        self.assertEqual(saved["site"], {"without": ["palms"], "region": "east"})
        self.assertEqual(saved["environment"], "ege")
        for region in ("aegean", "mediterranean", "marmara", "black-sea", "central-anatolia", "east"):
            site = {"region": region, "without": ["dog"], "pool": False}
            plan = dict(self.plan, site=site)
            contract.validate(plan)
            self.assertEqual(orient.Frame.of(plan, 1).plan(plan)["site"], site)
            self.assertEqual(brief._site(plan, {}, False), site)
            self.assertEqual(brief._site(self.plan, {"region": region}, False), {"region": region})
            self.assertEqual(brief._site(plan, {"region": ""}, False), {"without": ["dog"], "pool": False})
            if region in ("black-sea", "central-anatolia", "east"):
                for style in environments.PLANTING:
                    garden = yard.lay(dict(plan, environment=style), RECORDS)
                    self.assertFalse({"garden_olive", "garden_palm"} & set(kinds(garden)))
                    self.assertTrue({"garden_spruce", "garden_broadleaf"} & set(kinds(garden)))
        for bad in ("", None, "other", 1, [], {}):
            with self.assertRaisesRegex(ValueError, "site.region"):
                contract.validate(dict(self.plan, site={"region": bad}))
            if bad != "":
                with self.assertRaisesRegex(ValueError, "site.region"):
                    brief._site(self.plan, {"region": bad}, True)

    def test_whole_crowns_fit_the_plot_and_clear_the_terraces(self):
        tight = [[-4, -5], [16, -5], [16, 19], [-4, 19]]
        small = dict(self.plan, environment="ege", site={"plot": {"corners": tight}})
        self.assertNotIn("garden_olive", kinds(yard.lay(small, RECORDS)))
        for seed in range(18):
            plan = dict(street(seed), environment="ege", look={"facade": "villa" if seed % 2 else "ege"})
            ground = yard.Yard(plan, RECORDS, yard.entrance(plan))
            a, b = ground.left - 9, ground.right + 9
            y, z = ground.rear - 6, ground.front + 11
            ring = [[a, y], [b, y], [b + 0.4, z], [a - 0.5, z]]
            plan["site"] = {"plot": {"corners": ring}}
            garden = yard.lay(plan, RECORDS)
            self.assertIn("garden_olive", kinds(garden))
            self.assertEqual(yard.faults(plan, garden), [])
            for x, y, h, w in yard.accents(garden):
                self.assertGreater(plot.room(ring, x, y), w / 2 + plot.THICK)
                self.assertGreater(ground.low(x - w / 2, y - w / 2, x + w / 2, y + w / 2), h)
                for u, v, a, b in yard.taken(garden):
                    self.assertGreaterEqual(math.hypot(max(u - x, x - u - a, 0), max(v - y, y - v - b, 0)), w / 2)

    def test_camera_keeps_the_olive_clear_or_leaves_it_out(self):
        plan = dict(self.plan, environment="ege", opening="staged")
        plan["yard"] = yard.lay(plan, RECORDS)
        cuts = edit.setups(plan)
        place = film_shots.tree_place(plan, cuts)
        self.assertFalse(place.hidden)
        trees = list(yard.accents(plan["yard"]))
        for x, y, h, w in trees:
            self.assertGreaterEqual(math.dist(place, (x, y)), w / 2 + 4.6 * 1.12 * environments.CROWNS["cypress"][0])
        x, y, _, width = trees[0]
        eye = (x + width / 2 - 0.1, y, 2)
        view = next(s for s in cuts if s.subject == "exterior")._replace(eye0=eye, eye1=eye)
        self.assertIn(0, film_shots.tree_place(plan, [view]).hidden)
        self.assertIn("camera", [k for k, _ in yard.faults(plan, plan["yard"], [eye[:2]])])
        slide = view._replace(eye0=(x, y - 5, 2), eye1=(x, y + 15, 2))
        self.assertIn(0, film_shots.blockers(trees, [], [slide], every_frame=True))

    def test_every_house_gets_a_full_garden_without_a_fault(self):
        for seed in range(60):
            with self.subTest(seed=seed):
                plan = street(seed)
                garden = yard.lay(plan, RECORDS)
                self.assertEqual(yard.faults(plan, garden), [])
                self.assertTrue(garden["pool"])
                self.assertTrue(garden["pergola"])
                self.assertGreaterEqual(len({*kinds(garden)}), 12)
                for kind in ("garden_float", "garden_dog", "garden_palm", "garden_table", "garden_chair"):
                    self.assertIn(kind, kinds(garden))
                self.assertEqual(kinds(garden).count("garden_lounger"), 2)

    def test_the_paving_meets_the_front_path(self):
        for seed in range(40):
            garden = yard.lay(street(seed), RECORDS)
            x, _, w, _ = garden["path"]
            rects = [p["rect"] for p in garden["paving"]]
            for gaps in ([x - a - b for a, _, b, _ in rects if a < x], [a - x - w for a, _, _, _ in rects if a > x]):
                near = min(gaps, default=9)
                self.assertTrue(abs(near - yard.JOINT) < 0.001 or near > yard.STRIP, (seed, near))

    def test_the_open_parasol_stays_out_of_the_wall(self):
        for seed in range(20):
            plan = street(seed)
            garden = yard.lay(plan, RECORDS)
            for item in (i for i in garden["items"] if i["kind"] == "garden_parasol"):
                x, y = item["rect"][0] + item["rect"][2] / 2, item["rect"][1] + item["rect"][3] / 2
                for u, v, w, d in (r["rect"] for r in plan["floors"][0]["rooms"]):
                    away = max(u - x, 0, x - u - w) ** 2 + max(v - y, 0, y - v - d) ** 2
                    self.assertGreater(away ** 0.5, yard.CANOPY + 0.2)
        item["rect"][1] -= 0.8
        self.assertIn("house", [kind for kind, _ in yard.faults(plan, garden)])

    def test_no_pergola_post_hides_the_front_door(self):
        seen = 0
        for seed in range(12):
            plan = street(seed)
            plan["tour"] = route._entrance(plan["floors"][0], plan["tour"]["entry"])
            plan["yard"] = yard.lay(plan, RECORDS)
            try:
                site = edit.Site(plan)
            except ValueError:  # this door leads against an inner wall
                continue
            shot = edit._exterior(site, 0, 60, "Ön cephe", "street", (400, 460))
            seen += 1
            self.assertLess(edit._before_door(shot, site.entry[:2], plan["yard"]["pergola"]["posts"]), 0.1)
        self.assertGreater(seen, 8)

    def test_the_same_house_gets_the_same_garden(self):
        self.assertEqual(yard.lay(self.plan, RECORDS), yard.lay(self.plan, RECORDS))

    def test_owner_switches_parts_or_everything_off(self):
        def of(**site):
            return yard.lay({**self.plan, "site": site}, RECORDS)

        self.assertIsNone(of(garden=False))
        for part, kind in (("dog", "garden_dog"), ("oven", "garden_oven"), ("palms", "garden_palm"), ("dining", "garden_table"), ("loungers", "garden_lounger")):
            with self.subTest(part=part):
                self.assertIn(kind, kinds(of()))
                without = of(without=[part])
                self.assertNotIn(kind, kinds(without))
                self.assertEqual(yard.faults(self.plan, without), [])
        dry = of(pool=False)
        self.assertIsNone(dry["pool"])
        self.assertNotIn("garden_float", kinds(dry))
        self.assertEqual(of(without=["lights"])["strings"], [])
        self.assertEqual(of(without=["lights"])["lamps"], {"pool": [], "trees": []})
        self.assertEqual(dry["lamps"]["pool"], [])
        self.assertEqual(of(without=["palms"])["lamps"]["trees"], [])

    def test_the_float_moves_slowly_and_never_touches_the_edge(self):
        pools = set()
        for seed in range(40):
            garden = yard.lay(street(seed), RECORDS)
            item = next(i for i in garden["items"] if i["kind"] == "garden_float")
            x, y, w, d = garden["pool"]
            pools.add((w, d))
            before, far = None, 0.0
            for frame in range(0, 24 * 60, 6):
                dx, dy, dz, turn = yard.drift(garden, frame / 24)
                a, b, c, e = placement.box(placement.corners({**item, "rect": [item["rect"][0] + dx, item["rect"][1] + dy, *item["rect"][2:]], "yaw": item["yaw"] + turn}))
                self.assertTrue(a > x and b > y and c < x + w and e < y + d, (seed, frame))
                self.assertLess(abs(dz), 0.02)
                if before:
                    self.assertLess(math.hypot(dx - before[0], dy - before[1]), 0.06)  # metres in a quarter of a second
                    self.assertLess(abs(turn - before[2]), 1.5)
                before, far = (dx, dy, turn), max(far, math.hypot(dx, dy))
            self.assertGreater(far, 0.02, seed)
        self.assertGreater(len(pools), 1)

    def test_a_float_that_hardly_fits_lies_still(self):
        garden = yard.lay(self.plan, RECORDS)
        item = next(i for i in garden["items"] if i["kind"] == "garden_float")
        a, b, c, e = placement.box(placement.corners(item))
        tight = {**garden, "pool": [a - 0.01, b - 0.01, c - a + 0.02, e - b + 0.02]}
        self.assertEqual([yard.drift(tight, 3.0)[k] for k in (0, 1, 3)], [0.0, 0.0, 0.0])
        self.assertIsNone(yard.drift({**garden, "pool": None}, 3.0))

    def test_the_film_goes_in_through_the_open_front_door(self):
        ways = 0
        for seed in range(12):
            plan = {**street(seed), "opening": "staged"}
            try:
                plan["tour"] = route._entrance(plan["floors"][0], plan["tour"]["entry"])
                site = edit.Site(plan)
            except ValueError:
                continue
            plan["yard"] = yard.lay(plan, RECORDS)
            shot = film_shots.entry(plan, (1001, 1001 + film_shots.ENTRY))
            if not shot:
                continue
            ways += 1
            x, line, width, _ = site.entry
            self.assertTrue(edit.enters(plan, shot), seed)
            self.assertGreater(shot.eye0[1], line + 2)
            self.assertLess(shot.eye1[1], line - 0.8)
            self.assertEqual(edit.door_open(shot, 0), 0)
            self.assertEqual(edit.door_open(shot, shot.frames - 1), 1)
            # Aside by half the door it would go through the frame; with the door shut, through the leaf.
            aside = shot._replace(**{k: (v[0] + width / 2, *v[1:]) for k, v in shot._asdict().items() if k in ("eye0", "eye1")})
            self.assertFalse(edit.enters(plan, aside), seed)
            with mock.patch.object(edit, "door_open", return_value=0.0):
                self.assertFalse(edit.enters(plan, shot), seed)
        self.assertGreater(ways, 2)

    def test_the_hidden_lamps_are_in_the_water_and_at_the_palms(self):
        for seed in range(20):
            garden = yard.lay(street(seed), RECORDS)
            x, y, w, d = garden["pool"]
            self.assertGreaterEqual(len(garden["lamps"]["pool"]), 2)
            for u, v, z, _ in garden["lamps"]["pool"]:
                self.assertTrue(x < u < x + w and y < v < y + d and z < yard.WATER - 0.3, seed)
            self.assertEqual(len(garden["lamps"]["trees"]), len(garden["palms"]))
            for u, v, _, _ in garden["lamps"]["trees"]:
                self.assertLess(min(math.dist((u, v), p[:2]) for p in garden["palms"]), 0.8)

    def test_every_bulb_burns_before_the_exposure_is_measured(self):
        for frames in (48, 96, 144):
            middle = frames // 2 / 24
            steps = [yard.burning(37, i / 24, middle) for i in range(frames)]
            self.assertEqual(steps[0], 0)
            self.assertEqual(steps, sorted(steps))
            self.assertEqual(steps[frames // 2:], [37] * (frames - frames // 2))
            self.assertLess(max(b - a for a, b in zip(steps, steps[1:])), 37 / 8)  # never all at once

    def test_plan_check_knows_the_switches(self):
        for site, good in (({"garden": False}, True), ({"without": ["dog", "pool"]}, True), ({"without": ["fil"]}, False), ({"garden": 1}, False), ({"without": "dog"}, False)):
            with self.subTest(site=site):
                if good:
                    contract.validate({**self.plan, "site": site})
                else:
                    with self.assertRaises(ValueError):
                        contract.validate({**self.plan, "site": site})

    def test_a_house_without_a_front_door_keeps_the_usual_garden(self):
        self.assertIsNone(yard.lay({**self.plan, "tour": {}}, RECORDS))

    def test_the_front_door_may_be_on_any_side_of_the_drawing(self):
        """The house is built with its door to the street: the garden and what hangs on the
        walls have to follow it there."""
        with mock.patch.object(packs, "full", return_value=RECORDS):
            styled = film_style.apply(street(4))
            x, y, _ = yard.entrance(styled)
            styled["tour"]["path"] = [[x, y + 2, 1.5], [x, y - 1, 1.5]]
            usual = film_style.dress(styled)
            self.assertTrue(usual["yard"]["boxes"])
            for quarter in range(1, 4):
                with self.subTest(quarter=quarter):
                    drawn = orient.Frame.of(styled, quarter).plan(styled)
                    self.assertEqual(orient.entry_quarter(drawn), 4 - quarter)
                    film = film_style.dress(drawn)
                    self.assertEqual(orient.entry_quarter(film), 0)
                    self.assertEqual(kinds(film["yard"]), kinds(usual["yard"]))
                    self.assertEqual(len(film["yard"]["boxes"]), len(usual["yard"]["boxes"]))
                    panes = [o for o in placement.openings(film["floors"][0]) if o.kind == "window" and o.flat]
                    for x, y, _, _ in film["yard"]["boxes"]:
                        self.assertTrue(any(o.low < x < o.high and abs(o.line + o.thick / 2 - y) < 0.01 for o in panes))
                    for level, same in zip(film["floors"], usual["floors"]):
                        self.assertEqual([d["type"] for d in level["dressing"]], [d["type"] for d in same["dressing"]])

    def test_own_shots_turn_with_the_house(self):
        styled = film_style.apply(self.plan)
        turned = orient.Frame.of(styled, 2)
        eye, target = [1.0, 14.0, 1.6], [5.0, 4.0, 1.4]
        plan = {**styled, "edit": {"setups": [{"subject": "exterior", "seconds": 4, "eye": eye, "target": target}]}}
        shot = turned.plan(plan)["edit"]["setups"][0]
        self.assertEqual(shot["eye"], [*turned.point(eye), 1.6])
        self.assertEqual(shot["target"], [*turned.point(target), 1.4])
        self.assertEqual(plan["edit"]["setups"][0]["eye"], eye)

    def test_check_finds_each_fault(self):
        garden = yard.lay(self.plan, RECORDS)
        x, y, w, d = garden["path"]
        rooms = self.plan["floors"][0]["rooms"][0]["rect"]
        for kind, spot in (("path", (x + w / 2, y + 2)), ("house", (rooms[0] + 1, rooms[1] + 1)), ("pool", (garden["pool"][0] + 1, garden["pool"][1] + 1))):
            with self.subTest(kind=kind):
                moved = {**garden, "items": [{"kind": "garden_dog", "rect": [spot[0] - 0.3, spot[1] - 0.3, 0.6, 0.6], "z": 0}]}
                self.assertIn(kind, [k for k, _ in yard.faults(self.plan, moved)])
        dog = next(i for i in garden["items"] if i["kind"] == "garden_dog")
        self.assertIn("overlap", [k for k, _ in yard.faults(self.plan, {**garden, "items": [dog, dict(dog)]})])
        eye = (dog["rect"][0], dog["rect"][1])
        self.assertIn("camera", [k for k, _ in yard.faults(self.plan, garden, [eye])])

    def test_film_shows_the_garden_and_no_lens_stands_in_it(self):
        seen = 0
        for seed in range(20):
            plan = {**street(seed), "opening": "staged"}
            try:
                plan["tour"] = route._entrance(plan["floors"][0], plan["tour"]["entry"])
                edit.Site(plan)
            except ValueError:
                continue  # its door opens beside an inner wall: no film with or without a garden
            seen += 1
            with self.subTest(seed=seed):
                plan["yard"] = yard.lay(plan, RECORDS)
                shots = film_shots.garden(plan, (edit.FINISHED, edit.FINISHED + film_shots.GARDEN_SHOT))
                self.assertEqual([s.title for s in shots], ["Havuz başı", "Bahçe sofrası"])
                eyes = [edit.pose(s, i).eye[:2] for s in shots for i in range(0, s.frames, 12)]
                self.assertNotIn("camera", [k for k, _ in yard.faults(plan, plan["yard"], eyes)])
                # The climber on the pergola's corner post, up to the height of the lens, hangs not right before it.
                corner = [p[:2] for p in plan["yard"]["vines"][-3][0]]
                self.assertGreater(min(math.dist(e, p) for e in eyes[8:] for p in corner), 1.2)
                # No post of the pergola stands between the lens and the table.
                table = next(i["rect"] for i in plan["yard"]["items"] if i["kind"] == "garden_table")
                for i in range(0, shots[1].frames, 12):
                    pose = edit.pose(shots[1], i)
                    for post in (plan["yard"]["pergola"] or {"posts": []})["posts"]:
                        way = math.atan2(post[0] - pose.eye[0], pose.eye[1] - post[1]) - math.radians(pose.yaw)
                        if math.dist(pose.eye[:2], post) < math.dist(pose.eye[:2], (table[0] + table[2] / 2, table[1] + table[3] / 2)):
                            self.assertGreater(abs(math.remainder(way, 2 * math.pi)), 0.7)
        self.assertGreater(seen, 12)


if __name__ == "__main__":
    unittest.main()
