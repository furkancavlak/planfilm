"""A Blender installed after Studio started is picked up without a restart."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from planfilm.studio.server import Workspace


class LateBlenderTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.find = self.enterContext(patch("planfilm.studio.server.find_blender", return_value=None))
        self.ws = Workspace(root)

    def test_state_looks_again_until_blender_is_found(self):
        self.assertIsNone(self.ws.exe)
        self.assertFalse(self.ws.state()["blender"])
        self.find.return_value = Path("late/blender")
        self.assertTrue(self.ws.state()["blender"])
        self.assertEqual(self.ws.exe, Path("late/blender"))
        calls = self.find.call_count
        self.ws.state()
        self.ws.state()
        self.assertEqual(self.find.call_count, calls, "a known Blender must not be searched again")

    def test_render_request_looks_again(self):
        self.find.return_value = Path("late/blender")
        self.assertEqual(self.ws.blender(), Path("late/blender"))
        self.find.return_value = None
        self.assertEqual(self.ws.blender(), Path("late/blender"))


if __name__ == "__main__":
    unittest.main()
