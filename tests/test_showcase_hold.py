"""The closing living shot stands in the living room; the first draft frame shows furniture."""

import json
import math
import unittest
from copy import deepcopy
from pathlib import Path

from planfilm.agents import drafts
from planfilm.building import showcase, staging
from planfilm.camera import showcase_hold
from planfilm.camera.showcase_camera import camera_path
from planfilm.camera.tour import _check_walls, validate_tour

AVLU = Path(__file__).resolve().parents[1] / "examples" / "avlu.json"


def hall_and_living():
    """Hall on the left, open to a living room on the right; the door looks at a hall wall."""
    walls = [
        [0, 6, 12, 6, 0.2],
        [12, 6, 12, 0, 0.2],
        [12, 0, 0, 0, 0.2],
        [0, 0, 0, 6, 0.2],
        [3, 0, 3, 2.2, 0.15],  # the hall and the living room are open below 2.2 m
    ]
    ground = dict(
        name="Zemin",
        height=3.0,
        walls=walls,
        rooms=[
            dict(name="Hol", kind="hall", rect=[0, 0, 3, 6]),
            dict(name="Salon", kind="living", rect=[3, 0, 9, 6]),
        ],
        items=[
            dict(kind="sofa", rect=[6.0, 0.4, 2.0, 0.9], rotation=0),
            dict(kind="coffee", rect=[6.4, 2.0, 1.0, 0.6]),
            dict(kind="tv", rect=[6.2, 5.3, 1.6, 0.4], rotation=180),
            dict(kind="rug", rect=[5.5, 1.6, 3.0, 2.0]),
        ],
        openings=[dict(kind="door", wall=0, offset=1.5, width=1.0)],
    )
    tour = dict(
        entry=0,
        path=[[1.5, 8.6, 1.5], [1.5, 6.16, 1.5], [1.5, 5.8, 1.5], [1.5, 5.45, 1.5]],
        target=[1.5, 2.45, 1.25],
    )
    return dict(version=1, name="Hol ve salon", floors=[ground], tour=tour)


def narrow_hall():
    """A 1.6 m deep hall behind the front door, a wall straight ahead, living room beside."""
    walls = [
        [0, 5.1, 9, 5.1, 0.2],
        [9, 5.1, 9, 0, 0.2],
        [9, 0, 0, 0, 0.2],
        [0, 0, 0, 5.1, 0.2],
        [0, 3.5, 2.4, 3.5, 0.15],
        [2.4, 0, 2.4, 3.5, 0.15],
    ]
    ground = dict(
        name="Zemin",
        height=3.0,
        walls=walls,
        rooms=[
            dict(name="Hol", kind="hall", rect=[0, 3.5, 2.4, 1.6]),
            dict(name="Yatak", kind="bedroom", rect=[0, 0, 2.4, 3.5]),
            dict(name="Mutfak", kind="kitchen", rect=[2.4, 0, 6.6, 2.0]),
            dict(name="Salon", kind="living", rect=[2.4, 2.0, 6.6, 3.1]),
        ],
        items=[
            dict(kind="sofa", rect=[6.0, 4.0, 2.0, 0.9], rotation=0),
            dict(kind="coffee", rect=[5.6, 3.0, 1.0, 0.6]),
            dict(kind="tv", rect=[3.4, 2.1, 1.6, 0.4], rotation=0),
            dict(kind="rug", rect=[5.2, 2.8, 3.0, 1.6]),
        ],
        openings=[dict(kind="door", wall=0, offset=1.2, width=1.0)],
    )
    tour = dict(
        entry=0,
        path=[[1.2, 7.7, 1.5], [1.2, 5.26, 1.5], [1.2, 4.9, 1.5], [1.2, 4.55, 1.5]],
        target=[1.2, 1.55, 1.25],
    )
    return dict(version=1, name="Dar hol", floors=[ground], tour=tour)


def shots(plan, living=True):
    entry = validate_tour(plan)
    height = sum(level["height"] for level in plan["floors"])
    return dict(enumerate(camera_path(plan, entry, height, living=living), 1))


class LivingHoldTests(unittest.TestCase):
    def test_hall_end_continues_into_the_living_room(self):
        plan = hall_and_living()
        old = plan["tour"]
        path, target, lens = showcase_hold.living_hold(plan, old["path"], old["target"])
        self.assertGreater(len(path), len(old["path"]))
        self.assertEqual(path[: len(old["path"])], old["path"])
        x, y, _ = path[-1]
        u, v, w, d = plan["floors"][0]["rooms"][1]["rect"]
        # Standing inside the room, away from its walls, aiming into the room.
        self.assertTrue(u + 0.25 <= x <= u + w - 0.25 and v + 0.25 <= y <= v + d - 0.25)
        self.assertTrue(u < target[0] < u + w and v < target[1] < v + d)
        self.assertTrue(16 <= lens <= 26)
        # The extended walk never touches a wall, doorway jambs included.
        _check_walls(plan["floors"][0], path)
        self.assertFalse(showcase_hold._wall_ahead(plan["floors"][0], path[-1], target))

    def test_final_frames_look_into_the_living_room(self):
        plan = hall_and_living()
        frames = shots(plan)
        last = frames[600]
        level = plan["floors"][0]
        self.assertTrue(showcase_hold._inside(level["rooms"][1], *last.eye[:2]))
        self.assertTrue(math.isfinite(last.focus) and last.focus > 1.2)
        # Same hold from the first held frame to the last; lens settled by then.
        self.assertEqual(len({frames[i] for i in range(529, 601)}), 1)
        self.assertNotEqual(last.lens, 23)
        # The approach still looks straight at the door; inside, the camera turns early.
        before, after = frames[390], frames[432]
        self.assertLess(abs(math.remainder(before.yaw - 0, math.tau)), 0.2)
        self.assertGreater(abs(after.yaw), 0.0)

    def test_walk_and_explore_keep_the_entrance_walk(self):
        plan = hall_and_living()
        end = tuple(plan["tour"]["path"][-1])
        self.assertEqual(shots(plan, living=False)[600].eye, end)
        self.assertNotEqual(shots(plan)[600].eye, end)

    def test_tour_that_already_ends_in_the_living_room_is_kept(self):
        plan = json.loads(AVLU.read_text(encoding="utf-8-sig"))
        tour = plan["tour"]
        path, target, lens = showcase_hold.living_hold(plan, tour["path"], tour["target"])
        self.assertIs(path, tour["path"])
        self.assertEqual((target, lens), (tour["target"], None))

    def test_no_living_room_or_no_walkable_view_keeps_the_tour(self):
        plan = hall_and_living()
        tour = plan["tour"]
        plan["floors"][0]["rooms"][1]["kind"] = "dining"
        self.assertEqual(showcase_hold.living_hold(plan, tour["path"], tour["target"])[2], None)
        plan = hall_and_living()
        # A solid full-height wall between the rooms leaves no route: the tour is kept.
        plan["floors"][0]["walls"][-1] = [3, 0, 3, 6, 0.15]
        self.assertIs(
            showcase_hold.living_hold(plan, tour["path"], tour["target"])[0], tour["path"]
        )

    def test_wall_close_ahead_inside_the_living_room_also_moves_the_view(self):
        plan = hall_and_living()
        tour = plan["tour"]
        # The walk ends inside the living room, 0.9 m from the south wall, looking at it.
        end = [9.0, 5.1, 1.5]
        path = tour["path"] + [[3.4, 5.45, 1.5], end]
        self.assertTrue(showcase_hold._wall_ahead(plan["floors"][0], end, [9.0, 8.0, 1.2]))
        moved, _, lens = showcase_hold.living_hold(plan, path, [9.0, 8.0, 1.2])
        self.assertIsNotNone(lens)
        self.assertGreater(len(moved), len(path))


def _wall_share(level, shot, reach=2.0, rays=15):
    """Share of the frame's width, as rays, whose first wall is nearer than ``reach``."""
    half = math.degrees(math.atan(18 / shot.lens))
    near = 0
    for i in range(rays):
        bearing = math.radians(-math.degrees(shot.yaw) - half + 2 * half * i / (rays - 1))
        end = (
            shot.eye[0] + math.sin(bearing) * reach,
            shot.eye[1] - math.cos(bearing) * reach,
            shot.eye[2],
        )
        try:
            _check_walls(level, [tuple(shot.eye), end])
        except ValueError:
            near += 1
    return near / rays


class EntranceWalkTests(unittest.TestCase):
    """After the front door the camera must not face the hall wall it walks along."""

    def setUp(self):
        self.plan = narrow_hall()
        self.level = self.plan["floors"][0]
        self.shots = shots(self.plan)

    def test_hold_extends_the_walk_along_the_hall(self):
        old = self.plan["tour"]
        path, _, _ = showcase_hold.living_hold(self.plan, old["path"], old["target"])
        self.assertGreater(len(path), len(old["path"]))

    def test_no_frame_inside_is_mostly_wall_close_ahead(self):
        inside = [n for n in range(showcase.APPROACH_END + 1, showcase.HOLD_START)
                  if self.shots[n].eye[1] < 4.8]
        self.assertGreater(len(inside), 40)
        shares = {n: _wall_share(self.level, self.shots[n]) for n in inside}
        # The straight-on walk filled the whole frame for a dozen frames.
        self.assertLess(max(shares.values()), 0.7, max(shares, key=shares.get))
        self.assertEqual([n for n, v in shares.items() if v > 0.5][4:], [])

    def test_the_turn_into_the_house_is_not_a_whip_pan(self):
        limit = math.radians(5.6)
        for n in range(showcase.APPROACH_END + 1, showcase.HOLD_START):
            turn = abs(math.remainder(self.shots[n + 1].yaw - self.shots[n].yaw, math.tau))
            self.assertLessEqual(turn, limit + 1e-9, n)

    def test_walk_that_already_ends_in_the_living_room_is_untouched(self):
        # The entrance walk without a hold extension keeps its own timing.
        plan = json.loads(AVLU.read_text(encoding="utf-8-sig"))
        shot = shots(plan)
        self.assertAlmostEqual(shot[showcase.APPROACH_END + 20].yaw, shots(plan, living=False)[
            showcase.APPROACH_END + 20].yaw, places=6)


class FurnishedDraftTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads(AVLU.read_text(encoding="utf-8-sig"))

    def test_storey_walls_end_matches_the_build(self):
        self.assertEqual(showcase.walls_end(0, 1), 132)
        self.assertEqual(showcase.walls_end(0, 2), 84)
        self.assertEqual(showcase.walls_end(1, 2), 132)

    def test_single_storey_furniture_shows_before_the_roof_closes(self):
        self.assertEqual(staging.reveal(self.plan), 133)
        self.assertLess(staging.reveal(self.plan), showcase.FLOORS_END + 1)
        tall = deepcopy(self.plan)
        tall["floors"].append(deepcopy(tall["floors"][0]))
        self.assertEqual(staging.reveal(tall), 97)

    def test_classic_first_sample_is_the_frame_with_most_furniture_under_open_sky(self):
        plan = dict(self.plan, opening="classic")
        frame = staging.furnished_frame(plan)
        seen = staging.arrivals(plan)
        count = lambda t: sum(a <= t < b for a, b in seen.values())
        best = max(count(t) for t in range(showcase.PLAN_END + 1, showcase.ROOF_END - 5))
        self.assertGreaterEqual(best, 8)
        self.assertEqual(count(frame), best)
        self.assertTrue(staging.reveal(plan) <= frame < showcase.ROOF_END - 6)
        settings = dict(kind="showcase", frames=showcase.FRAMES)
        first, second, last = drafts.samples(settings, plan)
        self.assertEqual(first, frame)
        self.assertEqual((second, last), (332, 530))

    def test_staged_first_sample_is_never_a_low_outside_frame(self):
        # The staged camera stays outside at about two metres while the furniture
        # arrives: that frame shows a half-built house, not the rooms.
        plan = dict(self.plan, opening="staged")
        frame = staging.furnished_frame(plan)
        settings = dict(kind="showcase", frames=showcase.FRAMES)
        first, second, last = drafts.samples(settings, plan)
        self.assertNotEqual(first, frame)
        self.assertEqual((second, last), (332, 530))
        shot = shots(plan)[first]
        height = sum(level["height"] for level in plan["floors"])
        # Either over the walls looking down into them, or inside the house.
        above = shot.eye[2] >= height + drafts.ABOVE and shot.pitch <= drafts.STEEP
        rows = {r["name"]: r for r in showcase.events(plan) if r["object"] == "shot"}
        placing = rows["placement"]["start"] <= first <= rows["placement"]["end"]
        self.assertTrue(above or placing, (first, shot))

    def test_staged_first_sample_uses_an_overhead_frame_when_one_exists(self):
        plan = dict(self.plan, opening="staged")
        seen = staging.arrivals(plan)
        wanted = min(a for a, _ in seen.values()) + 1
        original = drafts._from_above
        drafts._from_above = lambda plan: (lambda frame: frame == wanted)
        try:
            self.assertEqual(drafts._furnished(plan), wanted)
        finally:
            drafts._from_above = original

    def test_staged_pieces_land_inside_the_furniture_window(self):
        plan = dict(self.plan, opening="staged")
        first, final = staging.timeline(1)["furniture"]
        for start, covered in staging.arrivals(plan).values():
            self.assertTrue(first <= start <= final)
            self.assertLessEqual(covered, showcase.ROOF_END - 6)

    def test_multi_storey_uses_the_top_storey(self):
        plan = deepcopy(self.plan)
        plan["floors"].append(deepcopy(plan["floors"][0]))
        frame = staging.furnished_frame(plan)
        self.assertTrue(showcase.floor_end(1, 2) <= frame < showcase.ROOF_END - 6)

    def test_plan_without_furniture_keeps_the_structure_frame(self):
        plan = deepcopy(self.plan)
        plan["floors"][0]["items"] = []
        self.assertIsNone(staging.furnished_frame(plan))
        settings = dict(kind="showcase", frames=showcase.FRAMES)
        self.assertEqual(drafts.samples(settings, plan), [92, 332, 530])


if __name__ == "__main__":
    unittest.main()
