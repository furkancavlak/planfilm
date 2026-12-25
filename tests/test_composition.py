"""Director revision of automatic stills: large furnished rooms always get a
composed view, seating and a dining set share the frame, a lens may look over
a low seat but never touches anything, and the search cost stays bounded."""

import math
import unittest
from unittest.mock import patch

from planfilm.camera import cinematography


def box(w, d, t=0.2):
    return [[0, 0, w, 0, t], [w, 0, w, d, t], [w, d, 0, d, t], [0, d, 0, 0, t]]


def open_living():
    """Seating at one end of a long living room, a dining set at the other."""
    return dict(
        name="Zemin",
        height=3.0,
        walls=box(5, 9),
        rooms=[dict(name="Salon", kind="living", rect=[0, 0, 5, 9])],
        openings=[
            dict(kind="window", wall=3, offset=2.5, width=1.6),  # West wall, beside the sofa.
            dict(kind="window", wall=0, offset=2.5, width=2.0),  # North wall, beyond the table.
            dict(kind="door", wall=2, offset=1.0, width=0.9),
        ],
        items=[
            dict(kind="rug", rotation=270, rect=[1.4, 5.2, 2.2, 2.6]),
            dict(kind="sofa", rotation=270, rect=[0.3, 5.4, 0.9, 2.2]),
            dict(kind="coffee", rotation=270, rect=[1.7, 5.9, 0.6, 1.2]),
            dict(kind="chair", rotation=90, rect=[3.3, 5.6, 0.8, 0.8]),
            dict(kind="chair", rotation=90, rect=[3.3, 6.7, 0.8, 0.8]),
            dict(kind="tv", rotation=90, rect=[4.55, 5.7, 0.35, 1.5]),
            dict(kind="table", rotation=0, rect=[1.6, 1.4, 1.8, 0.9]),
            dict(kind="chair", rotation=0, rect=[1.8, 0.85, 0.46, 0.5]),
            dict(kind="chair", rotation=0, rect=[2.7, 0.85, 0.46, 0.5]),
            dict(kind="chair", rotation=180, rect=[1.8, 2.4, 0.46, 0.5]),
            dict(kind="chair", rotation=180, rect=[2.7, 2.4, 0.46, 0.5]),
        ],
    )


def snug():
    """A narrow lounge with no free standing spot, only an armchair facing the sofa."""
    return dict(
        name="Zemin",
        height=3.0,
        walls=box(2.4, 4),
        rooms=[dict(name="Salon", kind="living", rect=[0, 0, 2.4, 4])],
        openings=[dict(kind="window", wall=0, offset=1.2, width=1.2)],
        items=[
            dict(kind="sofa", rotation=0, rect=[0.3, 0.2, 1.8, 0.85]),
            dict(kind="coffee", rotation=0, rect=[0.7, 1.4, 1.0, 0.5]),
            dict(kind="chair", rotation=180, rect=[0.7, 2.5, 1.0, 0.8]),
        ],
    )


def yaw_of(shot):
    return cinematography.bearing(shot.eye, shot.target)


def gap(item, x, y):
    a, b, w, d = item["rect"]
    return math.hypot(max(a - x, 0, x - a - w), max(b - y, 0, y - b - d))


def wall_gap(level, x, y):
    best = math.inf
    for x1, y1, x2, y2, t in level["walls"]:
        length = math.hypot(x2 - x1, y2 - y1)
        u = max(0.0, min(length, ((x - x1) * (x2 - x1) + (y - y1) * (y2 - y1)) / length))
        px, py = x1 + (x2 - x1) * u / length, y1 + (y2 - y1) * u / length
        best = min(best, math.hypot(x - px, y - py) - t / 2)
    return best


class StillComposition(unittest.TestCase):
    def assertSafeEye(self, level, room, shot):
        x, y, z = shot.eye
        rx, ry, w, d = room["rect"]
        self.assertTrue(rx <= x <= rx + w and ry <= y <= ry + d)
        self.assertGreaterEqual(wall_gap(level, x, y), 0.25 - 1e-9)
        for item in level["items"]:
            if item["kind"] == "rug":
                continue
            height = cinematography.HEIGHT[item["kind"]]
            if gap(item, x, y) < 0.3:
                # Only a low seat may sit under the lens, well below it.
                self.assertIn(item["kind"], cinematography.PERCH)
                self.assertLessEqual(height, z - 0.45)
            elif height > z - 0.45:
                self.assertGreaterEqual(gap(item, x, y), 0.45 - 1e-9)

    def test_large_furnished_room_frames_seating_and_dining_in_depth(self):
        level = open_living()
        room = level["rooms"][0]
        shot = cinematography.still(level, room)
        self.assertIsNotNone(shot)
        self.assertSafeEye(level, room, shot)
        yaw = yaw_of(shot)
        metrics = cinematography.assess(level, shot.eye, yaw, shot.lens, room)
        self.assertGreater(metrics["lead"], 0)
        self.assertLess(metrics["blank"], 0.35)
        self.assertLess(metrics["screen"], 0.6)
        half = math.degrees(math.atan(cinematography.SENSOR / 2 / shot.lens))
        table = cinematography.bearing(shot.eye, (2.5, 1.85))
        self.assertLess(abs(math.remainder(table - yaw, 360)), half)
        self.assertLess(shot.target[2], shot.eye[2])
        self.assertEqual(shot, cinematography.still(level, room))

    def test_lens_may_look_over_a_low_seat_when_no_floor_is_free(self):
        level = snug()
        room = level["rooms"][0]
        shot = cinematography.still(level, room)
        self.assertIsNotNone(shot)
        self.assertSafeEye(level, room, shot)
        x, y, z = shot.eye
        chair = level["items"][2]
        self.assertLess(gap(chair, x, y), 1e-9)
        self.assertGreater(y, 2.9)  # Over the back half, behind the seat.
        self.assertLess(abs(math.remainder(yaw_of(shot), 360)), 40)  # Across it, at the sofa.
        metrics = cinematography.assess(level, shot.eye, yaw_of(shot), shot.lens, room)
        self.assertGreater(metrics["lead"], 0)

    def test_the_lead_seat_and_tall_pieces_are_never_perched_on(self):
        level = snug()
        level["items"][2]["kind"] = "cabinet"  # Too tall to look over.
        shot = cinematography.still(level, level["rooms"][0])
        if shot is not None:
            self.assertSafeEye(level, level["rooms"][0], shot)
            sofa = level["items"][0]
            self.assertGreaterEqual(gap(sofa, shot.eye[0], shot.eye[1]), 0.3)

    def test_walk_composition_is_unchanged_by_still_positions(self):
        level = open_living()
        eye = (4.2, 8.3, 1.5)
        first = cinematography.final_shot(level, eye, -45, -45, 120)
        cinematography.still(level)
        self.assertEqual(first, cinematography.final_shot(level, eye, -45, -45, 120))
        self.assertIn(first.lens, cinematography.WALK_LENSES)

    def test_search_cost_is_bounded_in_rich_plans(self):
        level = open_living()
        level["walls"] = box(14, 14)
        level["rooms"] = [dict(name="Salon", kind="living", rect=[0, 0, 14, 14])]
        level["openings"] = [dict(kind="window", wall=0, offset=7, width=3.0)]
        items = []
        for i in range(12):
            for j in range(12):
                kind = ("chair", "plant", "coffee", "sofa")[(i + j) % 4]
                rect = [0.5 + i * 1.1, 0.5 + j * 1.1, 0.5, 0.5]
                items.append(dict(kind=kind, rotation=90 * ((i * j) % 4), rect=rect))
        level["items"] = items
        with patch.object(cinematography, "_cast", wraps=cinematography._cast) as cast:
            shot = cinematography.still(level)
        eyes = cinematography.EYES + cinematography.PERCHES + 4
        self.assertLessEqual(cast.call_count, eyes * (cinematography.TURN + len(items)))
        if shot is not None:
            self.assertSafeEye(level, level["rooms"][0], shot)

    def test_rooms_too_small_for_a_still_fall_back(self):
        level = snug()
        self.assertIsNone(
            cinematography.still(level, dict(name="WC", kind="bath", rect=[0, 0, 1.0, 3.0]))
        )


if __name__ == "__main__":
    unittest.main()
