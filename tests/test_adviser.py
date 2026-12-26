import base64
import copy
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from planfilm.agents.adviser import propose
from planfilm.agents.contract import validate


def answer(*ops):
    return json.dumps({"operations": list(ops)})


ROOM = {"op": "room", "floor": 0, "room": 0, "kind": "living", "name": "Salon"}
ITEM = {"op": "item", "floor": 0, "room": 0, "kind": "sofa", "rect": [1, 1, 2, 0.85]}
CAMERA = {"op": "camera", "floor": 0, "room": 0, "reason": "Genel görünüm"}


class AdviserTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "version": 1,
            "name": "Deneme",
            "floors": [
                {
                    "name": "Zemin",
                    "height": 3.0,
                    "items": [],
                    "openings": [],
                    "walls": [[0, 0, 6, 0, 0.2], [0, 0, 0, 4, 0.2]],
                    "rooms": [{"kind": "other", "name": "Oda 1", "rect": [0, 0, 6, 4]}],
                }
            ],
        }
        self.original = copy.deepcopy(self.plan)
        # All tests remain offline even if an unexpected code path reaches HTTP.
        mock = patch("planfilm.agents.adviser.HTTPConnection")
        self.client = mock.start()
        self.addCleanup(mock.stop)

    def tearDown(self):
        self.assertEqual(self.plan, self.original)

    @patch("planfilm.agents.adviser._chat")
    def test_feedback_applies_only_the_corrected_proposal(self, chat):
        chat.side_effect = [
            answer(ITEM, {**ITEM, "rect": [5, 1, 2, 1]}),
            answer(ROOM, ITEM, CAMERA),
        ]
        result = propose(self.plan, model="local:small")
        validate(result)
        self.assertEqual(chat.call_count, 2)
        self.assertIn("sınır", chat.call_args.args[1]["messages"][-1]["content"])
        floor = result["floors"][0]
        self.assertEqual(floor["walls"], self.original["floors"][0]["walls"])
        self.assertEqual(floor["rooms"][0]["name"], "Salon")
        self.assertEqual(floor["rooms"][0]["kind"], "living")
        self.assertEqual(len(floor["items"]), 1)
        self.assertEqual(floor["camera"]["lens"], 23)
        self.assertEqual(result["camera_suggestions"][0]["room"], 0)
        for key in ("eye", "target"):
            x, y, z = floor["camera"][key]
            self.assertTrue(0 < x < 6 and 0 < y < 4 and 0 < z < 3)

    @patch("planfilm.agents.adviser._chat")
    def test_reject_illegal_changes(self, chat):
        bad = [
            "garbage",
            '{"operations": [], "walls": []}',
            answer({**ROOM, "op": "wall"}),
            answer({**ROOM, "height": 10}),
            answer({**ROOM, "name": "<script>"}),
            answer({**ROOM, "floor": -1}),
            answer({**ROOM, "room": False}),
            answer({**ITEM, "kind": "made_up"}),
            answer({**ITEM, "rotation": 20}),
            answer({**ITEM, "rect": [0, 0, 1, 1]}),
            answer({**ITEM, "rect": [1, 1, 2, float("nan")]}),
            answer(ITEM, ITEM),
            answer(CAMERA, CAMERA),
            answer(ROOM, ROOM, ROOM, ROOM),
        ]
        for content in bad:
            with self.subTest(content=content):
                chat.return_value = content
                with self.assertRaisesRegex(ValueError, "doğrulanamadı"):
                    propose(self.plan, model="test", rounds=1)

    def test_blocks_remote_hosts_cloud_models_and_bad_inputs_before_io(self):
        for url in [
            "https://127.0.0.1",
            "http://127.0.0.1:11434@invalid.example",
            "http://localhost.invalid",
            "http://[::1]/path",
            "http://0.0.0.0",
            "http://localhost:0",
            "http://localhost:65536",
            "file:///test",
        ]:
            with self.subTest(url=url), self.assertRaises(ValueError):
                propose(self.plan, endpoint=url, model="local")
        for name in ["remote:cloud", "demo-cloud", "host/user/model", "", "a b"]:
            with self.assertRaises(ValueError):
                propose(self.plan, model=name)
        with self.assertRaises(ValueError):
            propose(self.plan, model="test", rounds=100)
        with self.assertRaises(ValueError):
            propose({"version": 2}, model="test")
        self.client.assert_not_called()

    def test_direct_loopback_request_with_optional_image(self):
        connection = self.client.return_value
        reply = connection.getresponse.return_value
        reply.status = 200
        reply.read.return_value = json.dumps({"message": {"content": answer(ROOM)}}).encode()
        with TemporaryDirectory() as folder:
            path = Path(folder) / "sample.png"
            Image.new("RGB", (300, 150), "white").save(path)
            propose(self.plan, image=path, model="local", endpoint="http://localhost:11434/")
        self.client.assert_called_once_with("127.0.0.1", 11434, timeout=180)
        method, route, raw, _ = connection.request.call_args.args
        self.assertEqual((method, route), ("POST", "/api/chat"))
        self.assertNotIn(path.name.encode(), raw)
        request = json.loads(raw)
        self.assertFalse(request["think"])
        self.assertEqual(request["options"]["num_ctx"], 8192)
        operations = request["format"]["properties"]["operations"]
        self.assertEqual(operations["maxItems"], 3)
        self.assertEqual(
            {o["properties"]["op"]["const"] for o in operations["items"]["oneOf"]},
            {"item", "room", "camera"},
        )
        (image,) = request["messages"][1]["images"]
        with Image.open(io.BytesIO(base64.b64decode(image))) as checked:
            self.assertEqual(checked.size, (300, 150))
        connection.close.assert_called_once()

    def test_no_redirect_or_retry_on_connection_failure(self):
        connection = self.client.return_value
        connection.getresponse.return_value.status = 307
        with self.assertRaisesRegex(ValueError, "307"):
            propose(self.plan, model="local")
        connection.request.assert_called_once()
        connection.request.side_effect = TimeoutError
        with self.assertRaisesRegex(ValueError, "yanıt vermedi"):
            propose(self.plan, model="local")
        self.assertEqual(connection.close.call_count, 2)

    @patch("planfilm.agents.adviser._chat")
    def test_schema_feedback(self, chat):
        self.plan["floors"][0]["rooms"][0]["rect"] = [0, 0, 50, 4]
        self.original = copy.deepcopy(self.plan)
        chat.side_effect = [answer({**ITEM, "rect": [1, 1, 31, 1]}), answer(ROOM)]
        result = propose(self.plan, model="local")
        self.assertEqual(result["floors"][0]["items"], [])
        self.assertEqual(chat.call_count, 2)
