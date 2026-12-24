"""/api/state over real HTTP: every key the web app reads is still there, plus app and instance."""

import json
import os
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from planfilm.studio.server import make_server

# Top-level keys of Workspace.state() before install.py needed `app` and `instance`.
EXISTING = {
    "agents", "blender", "busy", "connection", "error", "models", "outputs", "plan", "progress",
    "review", "revision", "routeIssue", "saved", "source", "textures", "walkIssue",
}


class StateApiTests(unittest.TestCase):
    def setUp(self):
        root = self.enterContext(TemporaryDirectory())
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=Path("fake")))
        # No real OCR query: the reader status is covered by test_platforms.OcrStatusTests.
        self.enterContext(patch("planfilm.reader.room_reader.ocr_status",
                                return_value={"reader": "windows", "turkish": True}))
        self.enterContext(patch.dict(os.environ, PLANFILM_INSTANCE="tok123"))
        self.server = self.enterContext(make_server(root, 0))  # ephemeral port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def test_state_keeps_every_key_and_names_the_app(self):
        conn = HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        self.addCleanup(conn.close)
        conn.request("GET", "/api/state", headers={"Host": "127.0.0.1:%d" % self.server.server_port})
        response = conn.getresponse()
        self.assertEqual(response.status, 200)
        state = json.loads(response.read())
        self.assertLessEqual(EXISTING, set(state), EXISTING - set(state))
        self.assertEqual(set(state) - EXISTING, {"app", "instance", "tesseract", "ocr"})
        self.assertEqual(state["app"], "planfilm")
        self.assertEqual(state["instance"], "tok123")
        self.assertTrue(state["blender"])
        self.assertEqual(state["ocr"], {"reader": "windows", "turkish": True})


if __name__ == "__main__":
    unittest.main()
