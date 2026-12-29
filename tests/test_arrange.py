"""The arranger fills any house without a fault, and the checker sees a fault when there is one."""

import copy
import functools
import json
import math
import unittest
from pathlib import Path

from planfilm.furniture import arrange, placement, trim
from tests.full_set import RECORDS
from planfilm.camera import cinematography
from planfilm.landscape import yard
from tests.houses import bitten, cut, house

AVLU = json.loads((Path(__file__).parents[1] / "examples/avlu.json").read_text(encoding="utf-8"))
NEEDED = {
    "living": ("sofa", "tv_unit"), "kitchen": ("range", "sink_unit", "fridge"), "dining": ("dining_table",),
    "master": ("double_bed", "wardrobe"), "children": ("child_bed",), "guest": ("single_bed",),
    "bath": ("vanity", "toilet"), "study": ("desk",), "play": ("toy_shelf",), "laundry": ("washer",),
}


@functools.cache
def laid_house(seed):
    """A random house with its rooms laid; several tests look at the same ones."""
    return arrange.dress(house(seed), RECORDS)


def room():
    """One 5 x 4 m living room: a door at the left of the south wall, a window in the north one."""
    return {
        "name": "Kat", "height": 2.8,
        "walls": [[0, 0, 5, 0, 0.2], [0, 4, 5, 4, 0.2], [0, 0, 0, 4, 0.2], [5, 0, 5, 4, 0.2]],
        "openings": [dict(wall=1, offset=0.8, width=0.9, kind="door"), dict(wall=0, offset=2.5, width=1.4, kind="window")],
        "rooms": [{"name": "Salon", "kind": "living", "rect": [0, 0, 5, 4]}], "items": [],
    }


def piece(name, x, y, turn=0, **more):
    """A record's piece with its middle at x, y."""
    w, d, h = RECORDS[name]["size_m"]
    if turn % 180:
        w, d = d, w
    kind = {"sofa": "sofa", "side_table": "coffee", "armchair": "chair", "dining_table": "table"}.get(name, "cabinet")
    return dict(kind=kind, model=name, rotation=turn, tall=h, rect=[x - w / 2, y - d / 2, w, d], **more)


def kinds(*items):
    level = room()
    level["items"] = list(items)
    return {f.kind for f in placement.faults(level, records=RECORDS)}


class CheckerTests(unittest.TestCase):
    def setUp(self):
        d = RECORDS["bookcase"]["size_m"][1]
        self.good = piece("bookcase", 4.89 - d / 2, 2.0, 90)

    def test_a_piece_in_its_place_has_no_fault(self):
        self.assertEqual(kinds(self.good), set())

    def test_an_empty_living_room(self):
        self.assertEqual(kinds(), {"empty"})

    def test_two_pieces_in_each_other(self):
        self.assertIn("overlap", kinds(self.good, piece("side_table", 4.6, 2.0)))

    def test_a_cat_on_the_arm_or_the_back_of_the_sofa(self):
        for turn in (0, 90, 180, 270):
            fx, fy = placement.FRONT[turn]
            for right, front, wrong in ((0.5, 0.14, False), (1.0, 0.14, True), (0.5, -0.2, True)):
                sofa = piece("sofa", 2.5, 2.0, turn)
                cat = piece("cat", 2.5 + fy * right + fx * front, 2.0 - fx * right + fy * front, turn, z=RECORDS["sofa"]["top"])
                with self.subTest(turn=turn, right=right, front=front):
                    self.assertEqual("overlap" in kinds(sofa, cat), wrong)

    def test_a_small_turned_piece_in_another(self):
        self.assertIn("overlap", kinds(piece("sofa", 2.5, 2.4), piece("armchair", 3.7, 2.4, 0, yaw=30)))

    def test_a_turned_piece_that_only_its_box_touches(self):
        a, b = piece("side_table", 2.0, 2.0, 0, yaw=45), piece("side_table", 2.45, 2.45, 0, yaw=45)
        self.assertNotIn("overlap", kinds(a, b))

    def test_a_piece_in_the_wall(self):
        self.assertIn("wall", kinds(piece("sofa", 2.5, 0.3)))

    def test_a_rug_across_the_threshold(self):
        def rug(y):
            return dict(kind="rug", rotation=0, placed=True, rect=[0.4, y, 0.8, 1.2])
        self.assertIn("wall", kinds(self.good, rug(3.2)))
        self.assertEqual(kinds(self.good, rug(2.6)), set())

    def test_a_piece_outside_the_house(self):
        self.assertIn("outside", kinds(self.good, piece("side_table", 7, 2)))

    def test_a_piece_before_the_door(self):
        self.assertIn("door", kinds(piece("side_table", 0.8, 3.4)))

    def test_a_tall_piece_before_the_window(self):
        d = RECORDS["bookcase"]["size_m"][1]
        self.assertIn("window", kinds(piece("bookcase", 2.5, 0.11 + d / 2)))

    def test_a_low_piece_may_stand_under_the_window(self):
        d = RECORDS["tv_unit"]["size_m"][1]
        self.assertEqual(kinds(piece("tv_unit", 2.5, 0.11 + d / 2)), set())

    def test_a_piece_in_the_air(self):
        self.assertIn("float", kinds(self.good, piece("bowl", 2.5, 2.5, z=0.8)))

    def test_a_bowl_on_the_table_is_not_in_the_air(self):
        table = piece("dining_table", 2.8, 2.0)
        self.assertNotIn("float", kinds(table, piece("bowl", 2.8, 2.0, z=RECORDS["dining_table"]["top"])))

    def test_a_bookcase_away_from_its_wall(self):
        self.assertIn("back", kinds(piece("bookcase", 3.5, 2.0, 90)))

    def test_a_bookcase_that_looks_at_the_wall(self):
        d = RECORDS["bookcase"]["size_m"][1]
        self.assertLessEqual({"front", "back"}, kinds(piece("bookcase", 4.89 - d / 2, 2.0, 270)))

    def test_an_armchair_with_its_back_to_the_group(self):
        self.assertIn("front", kinds(piece("armchair", 2.5, 2.0, 0, faces=[2.5, 0.5])))

    def test_a_way_that_is_too_narrow(self):
        level = room()
        level["walls"].append([2.5, 0, 2.5, 4, 0.1])
        level["openings"].append(dict(wall=4, offset=0.7, width=0.9, kind="passage"))
        level["rooms"] = [{"name": "Salon", "kind": "living", "rect": [0, 0, 2.5, 4]}, {"name": "Hol", "kind": "hall", "rect": [2.5, 0, 2.5, 4]}]
        level["openings"][1]["offset"] = 4.0
        level["items"] = [piece("sofa", 1.3, 2.0)]
        self.assertIn("way", {f.kind for f in placement.faults(level, records=RECORDS)})
        level["items"] = [piece("tv_unit", 0.33, 1.9, 270)]
        self.assertNotIn("way", {f.kind for f in placement.faults(level, records=RECORDS)})

    def test_a_wardrobe_nobody_gets_to(self):
        d, s = RECORDS["wardrobe"]["size_m"][1], RECORDS["sofa"]["size_m"][1]
        wardrobe = piece("wardrobe", 3.0, 0.11 + d / 2)
        self.assertIn("reach", kinds(wardrobe, piece("sofa", 3.0, 0.11 + d + 0.1 + s / 2)))


class ArrangeTests(unittest.TestCase):
    def check(self, plan, laid=None):
        laid = laid or arrange.dress(plan, RECORDS)
        what = arrange.roles(plan["floors"])
        for f, level in enumerate(laid["floors"]):
            self.assertEqual(placement.faults(level, records=RECORDS), [], (plan["name"], f))
            for r, place in enumerate(level["rooms"]):
                inside = [i for i in level["items"] if placement.room_at(level, *placement.middle(i)) == r]
                have = {t for i in inside for t in RECORDS.get(i.get("model"), {}).get("types", ())}
                w, d = place["rect"][2:]
                if w * d < 5 or min(w, d) < 2:
                    continue
                for need in NEEDED.get(what.get((f, r)), ()):
                    self.assertIn(need, have, (plan["name"], f, place))
            for item in level["items"]:  # nothing is drawn by code but rugs, showers and stairs
                self.assertTrue(item.get("model") or item.get("placed") or item["kind"] == "stairs", item)
        return laid

    def test_random_houses_are_full_and_without_a_fault(self):
        for seed in range(12):
            with self.subTest(seed=seed):
                self.check(house(seed), laid_house(seed))

    def test_the_example(self):
        self.check(AVLU)

    def test_the_cat_lies_on_the_sofa_between_its_arms(self):
        for seed in range(6):
            for level in laid_house(seed)["floors"]:
                for sofa in [i for i in level["items"] if i.get("model") == "sofa"]:
                    n = level["items"].index(sofa)
                    cats = [i for i in level["items"] if i.get("model") == "cat" and i.get("on") == n]
                    self.assertEqual(len(cats), 1, seed)
                    seat = placement.Floor(level, RECORDS).seat(sofa)
                    for x, y in placement.corners(cats[0]):
                        self.assertLess(placement.distance(x, y, seat), placement.TOUCH)

    def test_no_sideboard_is_bare(self):
        seen = 0
        for seed in range(12):
            for level in laid_house(seed)["floors"]:
                for n, item in enumerate(level["items"]):
                    if item.get("model") == "sideboard":
                        seen += 1
                        self.assertTrue(any(i.get("on") == n for i in level["items"]), seed)
        self.assertTrue(seen)

    def test_the_owners_plan_is_not_changed(self):
        plan = copy.deepcopy(AVLU)
        arrange.dress(plan, RECORDS)
        self.assertEqual(plan, AVLU)

    def test_the_same_plan_gives_the_same_rooms(self):
        self.assertEqual(arrange.dress(AVLU, RECORDS), arrange.dress(AVLU, RECORDS))

    def test_pieces_keep_their_real_size(self):
        for level in arrange.furnish(house(3), RECORDS)["floors"]:
            for item in level["items"]:
                if item.get("model"):
                    w, d, _ = RECORDS[item["model"]]["size_m"]
                    self.assertGreaterEqual(item.get("scale", 1), 0.69)
                    self.assertLessEqual(item.get("scale", 1), 1)
                    if "scale" not in item and "stretch" not in item:
                        self.assertAlmostEqual(math.prod(item["rect"][2:]), w * d, places=3)

    def test_a_house_too_small_for_the_sofa_still_gets_seats(self):
        level = room()
        level["walls"] = [[0, 0, 2.4, 0, 0.2], [0, 2.6, 2.4, 2.6, 0.2], [0, 0, 0, 2.6, 0.2], [2.4, 0, 2.4, 2.6, 0.2]]
        level["openings"] = [dict(wall=1, offset=0.7, width=0.8, kind="door")]
        level["rooms"][0]["rect"] = [0, 0, 2.4, 2.6]
        out = arrange.dress({"name": "Küçük", "floors": [level]}, RECORDS)["floors"][0]
        self.assertEqual(placement.faults(out, records=RECORDS), [])
        self.assertTrue(any(i["kind"] in ("chair", "sofa") for i in out["items"]))


class BuiltTests(unittest.TestCase):
    """A piece in the scene against its place in the plan."""

    @staticmethod
    def corners(item, w, d, h, dx=0.0, dz=0.0):
        """The box of a w x d x h model that stands where the item says, turned like it."""
        turn = math.radians(item.get("yaw", item["rotation"]))
        cx, cy = placement.middle(item)
        return [(cx + dx + a * math.cos(turn) - b * math.sin(turn), cy + a * math.sin(turn) + b * math.cos(turn), c + dz)
                for a in (-w / 2, w / 2) for b in (-d / 2, d / 2) for c in (0, h)]

    def test_a_piece_as_planned(self):
        for lean in (0, 25):
            for turn in (0, 90, 180, 270):
                with self.subTest(turn=turn, lean=lean):
                    item = piece("sofa", 2, 2, turn, yaw=turn + lean)
                    self.assertIsNone(placement.astray(item, self.corners(item, *RECORDS["sofa"]["size_m"])))

    def test_a_piece_moved_lifted_or_of_another_size(self):
        item = piece("sofa", 2, 2, 90)
        w, d, h = RECORDS["sofa"]["size_m"]
        for corners in (self.corners(item, w, d, h, dx=0.03), self.corners(item, w, d, h, dz=0.03),
                        self.corners(item, w + 0.1, d, h), self.corners(item, d, w, h)):
            self.assertIn("cm farklı", placement.astray(item, corners))


class FoundInHousesTests(unittest.TestCase):
    """Faults that once came out of a whole house, each in the smallest room that shows it."""

    @staticmethod
    def small(kind, w, d, *openings):
        return {
            "name": "Kat", "height": 2.8, "items": [],
            "walls": [[0, 0, w, 0, 0.2], [0, d, w, d, 0.2], [0, 0, 0, d, 0.2], [w, 0, w, d, 0.2]],
            "openings": list(openings), "rooms": [{"name": "Oda", "kind": kind, "rect": [0, 0, w, d]}],
        }

    def laid(self, level):
        out = arrange.furnish({"floors": [level]}, RECORDS)["floors"][0]
        self.assertEqual(placement.faults(out, records=RECORDS), [])
        return out

    def test_a_lamp_over_a_table_beside_a_door_does_not_hang_in_the_way(self):
        plan = arrange.furnish(house(1013), RECORDS)
        self.assertEqual([f for level in plan["floors"] for f in placement.faults(level, records=RECORDS)], [])
        self.assertTrue(any(i.get("model") == "pendant" for i in plan["floors"][0]["items"]))

    def test_a_toilet_has_room_for_the_elbows(self):
        for w, d in ((2.0, 2.4), (2.4, 1.9), (3.0, 2.2)):
            with self.subTest(room=(w, d)):
                level = self.laid(self.small("bath", w, d, dict(wall=1, offset=0.6, width=0.8, kind="door")))
                bowl = next(i for i in level["items"] if i["kind"] == "toilet")
                desk = arrange.Arranger(level, RECORDS)
                self.assertGreaterEqual(desk.elbow(bowl, level["items"]), arrange.ELBOW[0])

    def test_of_two_equal_places_the_one_with_the_wider_way_wins(self):
        level = self.small("hall", 3.0, 1.5, dict(wall=2, offset=0.75, width=0.8, kind="door"), dict(wall=3, offset=0.75, width=0.8, kind="door"))
        desk = arrange.Arranger(level, RECORDS)
        d = 0.35
        piece = dict(kind="cabinet", rotation=0, placed=True, tall=0.8, rect=[1.2, 0.112, 0.6, d])
        self.assertTrue(desk.roomy(piece))
        self.assertFalse(desk.roomy({**piece, "rect": [1.2, 0.112, 0.6, 0.62]}))
        self.assertEqual(list(desk.floor.ways(desk.floor.blocks({**piece, "rect": [1.2, 0.112, 0.6, 0.62]}))), [])

    def test_one_can_stand_between_the_units_and_the_table(self):
        seen = 0
        for seed in range(12):
            for level in laid_house(seed)["floors"]:
                hot = [i for i in level["items"] if i.get("unit") or i.get("model") == "stove"]
                for near in (i for i in level["items"] if i["kind"] in ("chair", "table")):
                    room = placement.room_at(level, *placement.middle(near))
                    for unit in (u for u in hot if placement.room_at(level, *placement.middle(u)) == room):
                        seen += 1
                        a, b = placement.box(placement.corners(unit)), placement.box(placement.corners(near))
                        wide = max(b[0] - a[2], a[0] - b[2], b[1] - a[3], a[1] - b[3])
                        self.assertGreater(wide, arrange.STAND - 0.001, (seed, unit["model"], near["model"]))
        self.assertGreater(seen, 20)

    def test_a_range_behind_the_wall_does_not_keep_an_armchair_away(self):
        level = self.small("kitchen", 6.0, 4.0)
        level["walls"].append([3, 0, 3, 4, 0.2])
        level["rooms"] = [{"name": "Mutfak", "kind": "kitchen", "rect": [0, 0, 3, 4]}, {"name": "Oda", "kind": "study", "rect": [3, 0, 3, 4]}]
        desk = arrange.Arranger(level, RECORDS)
        desk.items = [{**piece("range", 2.55, 1.5, 90), "unit": "range"}]
        for room, x, fine in ((1, 3.6, True), (0, 1.5, False)):
            desk.room = level["rooms"][room]
            self.assertEqual(desk.fits(piece("armchair", x, 1.5), ways=False), fine)

    def test_an_armchair_in_a_bare_corner_gets_a_picture(self):
        level = self.small("study", 3.0, 4.0, dict(wall=1, offset=0.7, width=0.9, kind="door"))
        level["items"] = [piece("armchair", 2.4, 0.6)]
        walls = trim.Walls(level, RECORDS)
        for _ in range(2):  # the second time the corner has its picture
            trim._corners(walls, {0: {"armchair"}}, ["t9", "t10"])
            self.assertEqual([s["type"] for s in walls.out], ["art"])
        x, y = walls.out[0]["at"]
        self.assertLess(math.dist((x, y), (2.4, 0.6)), 1.5)

    def test_the_report_names_what_was_left_out_and_why(self):
        level = self.small("living", 3.2, 2.6, dict(wall=1, offset=0.7, width=0.9, kind="door"))
        few = {k: v for k, v in RECORDS.items() if k != "sofa"}
        for records, why in ((RECORDS, "yer yok"), (few, "modeli yok")):
            with self.subTest(why=why):
                self.assertIn(f"konmadı: Oda, sofa, {why}", arrange.furnish({"floors": [level]}, records)["floors"][0]["laid"])


class OddRoomTests(unittest.TestCase):
    """Rooms that are not one rectangle between four straight walls."""

    def test_houses_with_cut_corners_are_laid_without_a_fault(self):
        slanted = 0
        for seed in range(10):
            plan = cut(house(seed), seed)
            slanted += any(placement.askew(w) for level in plan["floors"] for w in level["walls"])
            with self.subTest(seed=seed):
                out = arrange.furnish(plan, RECORDS)
                self.assertEqual([f for level in out["floors"] for f in placement.faults(level, records=RECORDS)], [])
        self.assertGreater(slanted, 4)

    def test_a_piece_in_or_behind_a_slanted_wall_is_a_fault(self):
        level = FoundInHousesTests.small("study", 4, 4)
        level["walls"].append([0, 2, 2, 0, 0.2])
        for at, kind in (((1.15, 1.15), "wall"), ((0.3, 0.3), "outside")):
            item = dict(kind="cabinet", rotation=0, rect=[at[0] - 0.15, at[1] - 0.15, 0.3, 0.3], placed=True)
            with self.subTest(at=at):
                self.assertIn(kind, {f.kind for f in placement.faults({**level, "items": [item]}, records=RECORDS)})

    def test_the_arm_of_an_l_shaped_room_is_no_second_room(self):
        arms = 0
        for seed in range(6):
            plan = arrange.furnish(bitten(house(seed), seed), RECORDS)
            for level in plan["floors"]:
                self.assertEqual(placement.faults(level, records=RECORDS), [])
                for arm in arrange.arms(level):
                    arms += 1
                    x, y, w, d = level["rooms"][arm]["rect"]
                    here = {i["kind"] for i in level["items"]
                            if x <= i["rect"][0] + i["rect"][2] / 2 <= x + w and y <= i["rect"][1] + i["rect"][3] / 2 <= y + d}
                    self.assertFalse(here & {"bed", "single", "sofa", "tv"}, (seed, here))
        self.assertGreater(arms, 5)

    def test_two_rooms_with_a_wall_between_stay_two(self):
        level = FoundInHousesTests.small("bedroom", 6, 4)
        level["rooms"] = [{"name": "Oda", "kind": "bedroom", "rect": [0, 0, 3, 4]}, {"name": "Oda", "kind": "bedroom", "rect": [3, 0, 3, 4]}]
        self.assertEqual(arrange.arms(level), {1: 0})
        level["walls"].append([3, 0, 3, 4, 0.1])
        self.assertEqual(arrange.arms(level), {})


class SeenTests(unittest.TestCase):
    """What the film shows of a laid house."""

    def test_the_worktops_of_one_run_are_level_and_meet(self):
        pairs = turns = 0
        for seed in range(20):
            for level in laid_house(seed)["floors"]:
                units = [i for i in level["items"] if RECORDS.get(i.get("model"), {}).get("counter")]
                ends = []
                for i in units:
                    high, left, right = RECORDS[i["model"]]["counter"]
                    self.assertAlmostEqual(high * i.get("stretch", [1, 1, 1])[2], 0.912, delta=0.001)
                    x, y, w, d = i["rect"]
                    low, wide = (x, w) if i["rotation"] % 180 == 0 else (y, d)
                    if i["rotation"] in (180, 270):
                        left, right = right, left
                    ends.append((i["rotation"], low + left, low + wide - right))
                for turn, _, high in ends:
                    for other, low, _ in ends:
                        if turn == other and abs(low - high) < 0.06:
                            pairs, turns = pairs + 1, turns | 1 << turn // 90
                            self.assertLess(abs(low - high), 0.008)
        self.assertGreater(pairs, 8)
        self.assertEqual(turns, 15)  # along each of the four walls

    def test_a_seat_keeps_elbow_room_from_another_group(self):
        desk = arrange.Arranger(room(), RECORDS)
        desk.room = desk.level["rooms"][0]
        desk.put(piece("armchair", 2.5, 2.0, group=1))
        half = sum(RECORDS[n]["size_m"][0] for n in ("armchair", "dining_chair")) / 2
        chair = {"kind": "chair", **{k: v for k, v in piece("dining_chair", 2.5 + half + 0.1, 2.0, group=2).items() if k != "kind"}}
        self.assertFalse(desk.fits(chair))
        self.assertTrue(desk.fits({**chair, "group": 1}))
        chair["rect"][0] += 0.2
        self.assertTrue(desk.fits(chair))

    def test_the_kitchen_is_photographed_with_its_range_in_view(self):
        seen = total = 0
        for seed in range(6):
            for level in arrange.furnish(house(seed), RECORDS)["floors"]:
                for room in (r for r in level["rooms"] if r["kind"] == "kitchen"):
                    shot = cinematography.still(level, room)
                    x, y, w, d = room["rect"]
                    for i in level["items"]:
                        a, b = i["rect"][0] + i["rect"][2] / 2, i["rect"][1] + i["rect"][3] / 2
                        if shot and i.get("unit") == "range" and x <= a <= x + w and y <= b <= y + d:
                            turn = math.atan2(b - shot.eye[1], a - shot.eye[0]) - math.atan2(shot.target[1] - shot.eye[1], shot.target[0] - shot.eye[0])
                            total += 1
                            seen += abs(math.remainder(math.degrees(turn), 360)) < math.degrees(math.atan(18 / shot.lens))
        self.assertGreater(total, 4)
        self.assertGreaterEqual(seen, total - 1)

    def test_no_camera_looks_through_an_open_door_leaf(self):
        from planfilm.building import doors

        level = FoundInHousesTests.small("living", 5, 4, dict(wall=0, offset=2.5, width=1.8, kind="door"))
        plan = arrange.dress({"floors": [level]}, RECORDS)
        level = plan["floors"][0]
        [level["leaves"]] = doors.standing(plan)
        self.assertEqual(len(level["leaves"]), 2)
        shot = cinematography.still(level, level["rooms"][0])
        yaw = math.atan2(shot.target[1] - shot.eye[1], shot.target[0] - shot.eye[0])
        for x1, y1, x2, y2 in level["leaves"]:
            self.assertGreater(cinematography.off(*shot.eye[:2], x1, y1, x2, y2), 0.34)
            ahead = [math.dist(shot.eye[:2], p) for p in ((x1, y1), (x2, y2))
                     if abs(math.remainder(math.atan2(p[1] - shot.eye[1], p[0] - shot.eye[0]) - yaw, 2 * math.pi)) < 0.5]
            self.assertFalse([a for a in ahead if a < 0.9])

    def test_the_plaster_is_filmed_on_the_side_the_sun_reaches(self):
        from planfilm.camera import edit
        from planfilm.agents import route
        from planfilm.lighting import settings

        self.assertEqual(edit.SUN, settings.OUTSIDE["bearing"])
        self.assertEqual([edit._sunny(n) for n in ((0, 1), (-1, 0), (1, 0), (0, -1))], [True, True, False, False])
        # A film that looks from the other corner has its sun on the other side.
        self.assertEqual([edit._sunny(n, -1) for n in ((0, 1), (-1, 0), (1, 0), (0, -1))], [True, False, True, False])
        level = {
            "name": "Zemin", "height": 2.7, "stairs": [], "items": [],
            "rooms": [{"name": "Salon", "kind": "living", "rect": [0, 0, 8, 6]}],
            "walls": [[0, 0, 8, 0, 0.2], [8, 0, 8, 6, 0.2], [8, 6, 0, 6, 0.2], [0, 6, 0, 0, 0.2]],
            "openings": [
                {"wall": 1, "kind": "window", "offset": 3, "width": 1.5, "sill": 0.8, "height": 1.3},
                {"wall": 2, "kind": "door", "offset": 4, "width": 1, "sill": 0, "height": 2.1},
                {"wall": 3, "kind": "window", "offset": 3, "width": 1.5, "sill": 0.8, "height": 1.3},
            ],
        }
        plan = {"version": 1, "name": "Ev", "floors": [level], "opening": "staged",
                "tour": route._entrance(level, 1)}
        site, slices = edit.Site(plan), [(96, (62, 122)), (72, (122, 146)), (84, (146, 190)), (96, (190, 289))]
        for sunward, left in ((1, True), (-1, False)):
            shots = edit._build_setups(plan, site, 2, slices, True, sunward)
            plaster = next(s for s in shots if s.title == "Sıva ve boya")
            self.assertEqual(plaster.eye0[0] < 0, left)
        # Narrow windows in front, or none but at the back: the front is still the bright side.
        small = [dict(level["openings"][1], offset=6), dict(level["openings"][0], wall=2, offset=1.5, width=0.7)]
        back = dict(level["openings"][0], wall=0)
        for openings in ([*small, back], [small[0], back]):
            level["openings"] = openings
            plan["tour"] = route._entrance(level, 0)
            shots = edit._build_setups(plan, edit.Site(plan), 2, slices, True)
            plaster = next(s for s in shots if s.title == "Sıva ve boya")
            self.assertGreater(plaster.eye0[1], 6)

    def test_the_close_view_looks_at_the_front_of_the_sofa(self):
        from planfilm.camera import film_shots

        def shot(sofa_y, turn):
            level = {
                "name": "Zemin", "height": 2.7, "openings": [], "stairs": [],
                "rooms": [{"name": "Salon", "kind": "living", "rect": [0, 0, 6, 7]}],
                "walls": [[0, 0, 6, 0, 0.2], [6, 0, 6, 7, 0.2], [6, 7, 0, 7, 0.2], [0, 7, 0, 0, 0.2]],
                "items": [
                    {"kind": "sofa", "rect": [1.9, sofa_y, 2.2, 0.9], "rotation": turn},
                    {"kind": "coffee", "rect": [2.5, 3.0, 1.0, 1.0], "rotation": 0},
                    {"kind": "coffee", "rect": [0.6, 6.0, 0.45, 0.45], "rotation": 0},  # a side table
                ],
            }
            return film_shots.close_up({"floors": [level]}, 72, (0, 72), [])

        # The sofa stands behind the table as the camera sees it, on whichever side it is.
        self.assertGreater(shot(1.6, 0).eye0[1], 4)
        self.assertLess(shot(4.5, 180).eye0[1], 3)

    def test_no_bush_stands_before_a_door_or_a_deep_window(self):
        import random

        level = FoundInHousesTests.small("living", 8, 6, dict(wall=0, offset=4, width=1.8, kind="door"), dict(wall=2, offset=3, width=1.0, kind="window"))
        bushes = yard.hedge(level, random.Random(1))
        self.assertGreater(len(bushes), 20)
        self.assertFalse([p for p in bushes if 2.7 < p[0] < 5.3 and -5 < p[1] < 0])
        self.assertTrue([p for p in bushes if p[0] < 0 and 2.5 < p[1] < 3.5])  # a window with a sill keeps its hedge


if __name__ == "__main__":
    unittest.main()
