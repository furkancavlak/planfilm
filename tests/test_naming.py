"""What a user answers about a drawing: the rooms, and a front door the drawing does not show."""

import io
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

from PIL import Image

from planfilm.agents.autolayout import suggest_layout
from planfilm.agents.contract import digest
from planfilm.camera import tour
from planfilm.studio import naming
from planfilm.studio.server import Workspace


def trace(door=False):
    """Three rooms side by side; the middle one is read in two pieces. No name was read."""
    openings = [
        dict(wall=4, kind="passage", offset=2.0, width=0.9, sill=0, height=2.18),
        dict(wall=5, kind="passage", offset=2.0, width=0.9, sill=0, height=2.18),
        dict(wall=2, kind="window", offset=6.0, width=1.4, sill=0.9, height=1.3),
    ]
    if door:
        openings.append(dict(wall=2, kind="door", offset=2.0, width=1.0, sill=0, height=2.18))
    walls = [[0, 0, 12, 0], [12, 0, 12, 6], [12, 6, 0, 6], [0, 6, 0, 0], [4, 0, 4, 6], [8, 0, 8, 6]]
    rooms = [
        ("Oda 1", [0, 0, 4, 6]),
        ("Oda 2", [4, 0, 4, 1]),
        ("Oda 2", [4, 1, 4, 5]),
        ("Oda 3", [8, 0, 4, 6]),
    ]
    return dict(
        version=1,
        name="Plan taslağı",
        floors=[
            dict(
                name="Zemin",
                height=3.05,
                walls=[[*map(float, w), 0.2] for w in walls],
                rooms=[dict(name=n, kind="other", rect=[float(v) for v in r]) for n, r in rooms],
                openings=openings,
                items=[],
            )
        ],
    )


def names(plan):
    return [(r["name"], r["kind"]) for r in plan["floors"][0]["rooms"]]


class Answers(unittest.TestCase):
    def test_pieces_of_a_room_are_one_question(self):
        bare = trace()
        asked = naming.listing(bare, suggest_layout(bare))
        rooms = asked["floors"][0]["rooms"]
        self.assertEqual(
            [(r["room"], r["area"], r["known"]) for r in rooms],
            [(0, 24.0, False), (1, 24.0, False), (3, 24.0, False)],
        )
        self.assertLessEqual({r["kind"] for r in rooms}, set(asked["choices"]))
        self.assertEqual(asked["entrance"], [0, 1, 3])

    def test_a_drawn_front_door_is_not_asked_for(self):
        bare = trace(door=True)
        self.assertIsNone(naming.listing(bare, suggest_layout(bare))["entrance"])
        with self.assertRaisesRegex(ValueError, "zaten var"):
            naming.named(bare, dict(rooms=[], entrance=1))

    def test_rooms_get_the_name_of_their_answer(self):
        bare = trace(door=True)
        before = deepcopy(bare)
        answers = [[0, 0, "bedroom"], [0, 1, "living"], [0, 3, "bedroom"]]
        (plan,) = naming.named(bare, dict(rooms=answers))
        self.assertEqual(
            names(plan),
            [
                ("Yatak odası", "bedroom"),
                ("Salon", "living"),
                ("Salon", "living"),
                ("Yatak odası 2", "bedroom"),
            ],
        )
        self.assertEqual(bare, before)
        # A name that was read stays when the answer agrees with it.
        plan["floors"][0]["rooms"][0]["name"] = "Çocuk odası"
        (again,) = naming.named(plan, dict(rooms=[[0, 0, "bedroom"], [0, 3, "kitchen"]]))
        found = [name for name, _ in names(again)]
        self.assertEqual(found, ["Çocuk odası", "Salon", "Salon", "Mutfak"])

    def test_other_and_garage_are_not_guessed_again(self):
        answers = [[0, 0, "garage"], [0, 1, "other"], [0, 3, "other"]]
        (plan,) = naming.named(trace(door=True), dict(rooms=answers))
        laid = suggest_layout(plan)
        self.assertEqual({kind for _, kind in names(laid)}, {"other"})
        self.assertEqual(
            [name for name, _ in names(laid)],
            ["Garaj", "Diğer alan", "Diğer alan", "Diğer alan 2"],
        )
        rooms = naming.listing(plan, laid)["floors"][0]["rooms"]
        self.assertEqual(
            [(r["kind"], r["known"]) for r in rooms],
            [("garage", True), ("other", True), ("other", True)],
        )

    def test_front_door_stands_in_a_free_part_of_the_chosen_room(self):
        for room in (0, 1, 3):
            with self.subTest(room=room):
                for plan in naming.named(trace(), dict(rooms=[[0, 1, "living"]], entrance=room)):
                    level, door = plan["floors"][0], plan["floors"][0]["openings"][-1]
                    self.assertEqual((door["kind"], door["origin"]), ("door", "concept"))
                    for other in level["openings"][:-1]:
                        if other["wall"] == door["wall"]:
                            apart = abs(other["offset"] - door["offset"])
                            self.assertGreater(apart, (other["width"] + door["width"]) / 2)
                laid = suggest_layout(naming.named(trace(), dict(rooms=[], entrance=room))[0])
                tour.validate_tour(laid)

    def test_front_door_may_open_into_the_stair_hall(self):
        answers = [[0, 0, "living"], [0, 1, "stairs"], [0, 3, "kitchen"]]
        laid = suggest_layout(naming.named(trace(), dict(rooms=answers, entrance=1))[0])
        tour.validate_tour(laid)
        self.assertTrue(laid["tour"]["walk"])
        self.assertIsNone(naming.listing(laid, laid)["entrance"])

    def test_wrong_answers_are_refused(self):
        for answers in (
            None,
            {},
            dict(rooms=[[0, 2, "living"]]),
            dict(rooms=[[1, 0, "living"]]),
            dict(rooms=[[0, 0, "castle"]]),
            dict(rooms=[[0, True, "living"]]),
            dict(rooms=[[0, 0, ["living"]]]),
            dict(rooms=[], entrance=2),
        ):
            with self.subTest(answers=answers), self.assertRaises(ValueError):
                naming.named(trace(), answers)


class Studio(unittest.TestCase):
    def test_answers_furnish_the_same_reading_again(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        with patch("planfilm.studio.server.local_models", return_value=[]):
            studio = Workspace(folder)
        revision = digest(studio.data["plan"])
        data = io.BytesIO()
        Image.new("RGB", (60, 30), "white").save(data, "PNG")
        raw = data.getvalue()
        with patch("planfilm.studio.server.trace", return_value=trace()) as read:
            first = studio.preview_upload(raw, 12, try_reuse=False, expected=revision)
            self.assertNotIn("tour", first["plan"])
            rooms = [[0, 0, "kitchen"], [0, 1, "living"], [0, 3, "bedroom"]]
            answers = dict(rooms=rooms, entrance=1)
            again = dict(try_reuse=False, expected=revision, answers=answers)
            second = studio.preview_upload(raw, 12, token=first["token"], **again)
            self.assertEqual(read.call_count, 1)
            for width, token in ((11, first["token"]), (12, "0" * 48)):
                with self.assertRaisesRegex(ValueError, "Önizleme oturumu"):
                    studio.preview_upload(raw, width, token=token, **again)
        found = [name for name, _ in names(second["plan"])]
        self.assertEqual(found, ["Mutfak", "Salon", "Salon", "Yatak odası"])
        self.assertIn("tour", second["plan"])
        self.assertIsNone(second["rooms"]["entrance"])
        self.assertNotEqual(second["token"], first["token"])
        # Nothing is saved before the user approves the preview.
        self.assertEqual(digest(studio.data["plan"]), revision)


if __name__ == "__main__":
    unittest.main()
