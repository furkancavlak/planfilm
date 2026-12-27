"""A drawing that was read wrong is said to be, and a good reading is not."""

import io
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import patch

from PIL import Image

from planfilm.agents.contract import digest
from planfilm.reader import vision
from planfilm.studio import doubts
from planfilm.studio.server import Workspace


def reading(**level):
    """A 12 by 8 m floor of six named rooms on a hall, each with a door."""
    walls = [
        [0, 0, 12, 0],
        [12, 0, 12, 8],
        [12, 8, 0, 8],
        [0, 8, 0, 0],
        [0, 3.4, 12, 3.4],
        [0, 4.6, 12, 4.6],
        [4, 0, 4, 3.4],
        [8, 0, 8, 3.4],
        [4, 4.6, 4, 8],
        [8, 4.6, 8, 8],
    ]
    rooms = [("Hol", "hall", [0, 3.4, 12, 1.2])]
    kinds = [("Salon", "living"), ("Mutfak", "kitchen"), ("Yatak odası", "bedroom")]
    kinds += [("Yatak odası 2", "bedroom"), ("Banyo", "bath"), ("Yemek odası", "dining")]
    openings = [dict(wall=3, kind="door", offset=4.0, width=0.9, sill=0, height=2.18)]
    for n, (name, kind) in enumerate(kinds):
        x, lower = 4 * (n % 3), n < 3
        rooms.append((name, kind, [x, 0 if lower else 4.6, 4, 3.4]))
        door = dict(kind="door", offset=x + 2.0, width=0.9, sill=0, height=2.18)
        openings.append(dict(door, wall=4 if lower else 5))
    floor = dict(
        name="Zemin",
        height=3.05,
        px_per_m=80.0,
        walls=[[*map(float, w), 0.15] for w in walls],
        rooms=[dict(name=n, kind=k, rect=[float(v) for v in r]) for n, k, r in rooms],
        openings=openings,
        items=[],
    )
    return dict(version=1, name="Plan taslağı", floors=[dict(floor, **level)])


class Signs(unittest.TestCase):
    def said(self, plan, *words):
        signs = doubts.signs(plan)
        self.assertEqual(len(signs), len(words), signs)
        for sign, word in zip(signs, words, strict=True):
            self.assertIn(word, sign)

    def test_a_good_reading_is_not_doubted(self):
        plan = reading()
        before = deepcopy(plan)
        self.said(plan)
        self.assertEqual(plan, before)

    def test_a_tiny_drawing(self):
        self.said(reading(px_per_m=27.4), "bir metresi yalnız 27 piksel")
        self.said(reading(px_per_m=35))

    def test_a_lost_room(self):
        self.said(dict(reading(), notes=[f"Zemin · {vision.LOST}"]), "büyük bir oda eksik")
        self.said(dict(reading(), notes=[f"1. Kat · {vision.LOST}"]))

    def test_a_floor_read_as_one_room(self):
        plan = reading()
        level = plan["floors"][0]
        del level["walls"][4:]
        level["rooms"] = [dict(name="Oda 1", kind="other", rect=[0.0, 0.0, 12.0, 8.0])]
        del level["openings"][1:]
        self.said(plan, "%100 kadarı tek oda")

    def test_a_small_house_may_be_one_room(self):
        plan = reading()
        level = plan["floors"][0]
        level["walls"] = [
            [0.0, 0.0, 6.0, 0.0, 0.15],
            [6.0, 0.0, 6.0, 5.0, 0.15],
            [6.0, 5.0, 0.0, 5.0, 0.15],
            [0.0, 5.0, 0.0, 0.0, 0.15],
        ]
        level["rooms"] = [dict(name="Salon", kind="living", rect=[0.0, 0.0, 6.0, 5.0])]
        level["openings"] = [
            dict(wall=3, kind="door", offset=2.0, width=0.9, sill=0, height=2.18)
        ]
        self.said(plan)

    def test_rooms_without_a_door(self):
        plan = reading()
        openings = plan["floors"][0]["openings"]
        del openings[4:]
        self.said(plan, "7 alanın 3 tanesine giren kapı bulunamadı")
        plan = reading()
        # One forgotten door is left to the ordinary check of the plan.
        del plan["floors"][0]["openings"][-1]
        self.said(plan)

    def test_a_bedroom_without_a_wall(self):
        plan = reading()
        level = plan["floors"][0]
        level["walls"][7:8] = []
        self.said(plan, "3,1 metre boyunca duvarı okunamadı")

    def test_the_studio_says_it_once(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        with patch("planfilm.studio.server.local_models", return_value=[]):
            studio = Workspace(folder)
        data = io.BytesIO()
        Image.new("RGB", (60, 40), "white").save(data, "PNG")
        raw, revision = data.getvalue(), digest(studio.data["plan"])
        with patch("planfilm.studio.server.trace", return_value=reading(px_per_m=20.0)):
            first = studio.preview_upload(raw, 12, try_reuse=False, expected=revision)
            self.assertEqual(len(first["doubts"]), 1)
            again = studio.preview_upload(
                raw,
                12,
                try_reuse=False,
                expected=revision,
                token=first["token"],
                answers=dict(rooms=[]),
            )
        self.assertEqual(again["doubts"], [])


if __name__ == "__main__":
    unittest.main()
