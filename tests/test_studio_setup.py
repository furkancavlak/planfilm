"""Exercise Studio's setup API with fake installers and no external downloads."""

import hashlib
import json
import threading
import time
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from planfilm.studio import server
from tests.test_fetch_blender import entry, fake_zip
from tools import fetch_blender, fetch_materials


class SetupTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.exe = Path(folder) / "blender"
        self.materials_ready = False
        self.film_ready = False
        self.release = threading.Event()
        self.enterContext(patch.object(server, "local_models", return_value=[]))
        self.enterContext(patch.object(
            server, "find_blender", side_effect=lambda: self.exe if self.exe.exists() else None
        ))
        self.enterContext(patch.object(server, "blender_version", return_value="4.5.18"))
        self.enterContext(patch.object(
            server.fetch_blender, "detect_platform", return_value="windows-x64"
        ))
        self.enterContext(patch.object(
            server.fetch_materials, "pack_status",
            side_effect=lambda: dict(ready=self.materials_ready, bytes=71_000_000),
        ))
        self.enterContext(patch.object(
            server.film_pack, "status", side_effect=lambda: dict(ready=self.film_ready, bytes=100)
        ))
        self.blender = self.enterContext(patch.object(server.fetch_blender, "install"))
        self.materials = self.enterContext(patch.object(server.fetch_materials, "install_pack"))
        self.film = self.enterContext(patch.object(server.film_pack, "install"))
        self.ws = server.Workspace(folder)
        self.host = "127.0.0.1:8080"
        self.origin = "http://" + self.host
        self.addCleanup(self.release.set)
        self.token = self.get_setup()["token"]

    def request(self, method, path, body=None, headers=None):
        request = server.Handler.__new__(server.Handler)
        request.server = SimpleNamespace(workspace=self.ws, server_port=8080)
        request.path = "/api/" + path
        raw = body.encode() if body is not None else b""
        request.headers = {"Host": self.host, "Content-Length": str(len(raw)), **(headers or {})}
        request.rfile = BytesIO(raw)
        with patch.object(request, "reply") as reply:
            request.route(method == "POST")
        self.assertEqual(reply.call_count, 1)
        return reply.call_args.args

    def get_setup(self):
        status, payload = self.request("GET", "setup")
        self.assertEqual(status, 200)
        return payload

    def start(self, name, *, path="setup", origin=True, **fields):
        headers = {"Origin": self.origin if origin is True else origin} if origin else {}
        payload = {"package": name, "token": self.token, **fields}
        return self.request("POST", path, json.dumps(payload), headers)

    def wait_for(self, predicate):
        limit = time.monotonic() + 5
        while time.monotonic() < limit:
            data = self.get_setup()
            if predicate(data):
                return data
            time.sleep(0.02)
        self.fail("Expected setup state was not reached")

    def test_status_is_passive_and_blender_is_detected_after_install(self):
        start = self.get_setup()
        self.assertIsNone(start["active"])
        self.assertFalse(start["materials"]["ready"])
        self.assertFalse(start["blender"]["ready"])
        entry = server.fetch_blender.MANIFEST["windows-x64"]
        self.assertEqual(start["blender"]["bytes"], entry["size"])
        self.assertEqual(start["blender"]["disk"], server.fetch_blender.required_space(entry))
        self.blender.assert_not_called()
        self.materials.assert_not_called()
        self.film.assert_not_called()

        def install(*args, progress):
            progress(50, 100)
            self.release.wait(5)
            self.exe.touch()

        self.blender.side_effect = install
        self.assertEqual(self.start("blender")[0], 202)
        running = self.wait_for(lambda data: data["blender"]["done"] == 50)
        self.assertEqual(running["active"], "blender")
        self.assertEqual(running["blender"]["total"], 100)
        self.assertFalse(running["blender"]["ready"])
        self.assertEqual(self.start("blender")[0], 409)
        self.assertEqual(self.start("materials")[0], 409)
        self.assertEqual(self.start("film-pack", path="film-pack")[0], 409)
        self.release.set()
        blender = self.wait_for(lambda data: not data["active"])["blender"]
        self.assertTrue(blender["ready"])
        self.assertTrue(blender["success"])
        self.assertEqual(blender["version"], "4.5.18")
        self.assertEqual(blender["path"], str(self.exe))
        self.assertEqual(self.ws.blender(), self.exe)
        self.assertEqual(self.start("blender")[0], 202)
        self.blender.assert_called_once()

    def test_failed_material_install_can_be_retried(self):
        def install(progress):
            progress(10, 100)
            if self.materials.call_count == 1:
                raise OSError("fake interrupted download")
            progress(100, 100)
            self.materials_ready = True

        self.materials.side_effect = install
        self.assertEqual(self.start("materials")[0], 202)
        failed = self.wait_for(lambda data: not data["active"])["materials"]
        self.assertFalse(failed["ready"])
        self.assertIn("yeniden dene", failed["error"])
        self.assertEqual(self.start("materials")[0], 202)
        ready = self.wait_for(lambda data: not data["active"])["materials"]
        self.assertTrue(ready["ready"])
        self.assertTrue(ready["success"])
        self.assertIsNone(ready["error"])

    def test_downloads_and_render_exclude_each_other(self):
        self.ws.busy, self.ws.stage = True, "render"
        self.assertEqual(self.start("blender")[0], 409)
        self.assertEqual(self.start("film-pack", path="film-pack")[0], 409)
        self.blender.assert_not_called()
        self.film.assert_not_called()
        self.ws.busy, self.ws.stage = False, "idle"

        def install(progress):
            self.release.wait(5)

        self.film.side_effect = install
        self.assertEqual(self.start("film-pack", path="film-pack")[0], 202)
        self.assertEqual(self.get_setup()["active"], "film-pack")
        self.assertEqual(self.start("materials")[0], 409)
        self.assertEqual(self.start("blender")[0], 409)
        with self.assertRaisesRegex(server.DownloadConflict, "İndirme sürüyor"):
            self.ws.submit(dict(plan=self.ws.data["plan"], floor=0, view="iso", quality="draft"))
        self.assertFalse(self.ws.state_file.exists())
        self.release.set()
        self.wait_for(lambda data: not data["active"])

    def test_a_version_that_could_not_be_read_is_asked_again_without_the_lock(self):
        self.exe.touch()

        def slow(_):
            self.assertFalse(self.ws.lock._is_owned())
            return versions.pop(0)

        versions = [None, "4.5.18"]
        with patch.object(server, "blender_version", side_effect=slow):
            self.assertIsNone(self.get_setup()["blender"]["version"])
            self.assertEqual(self.get_setup()["blender"]["version"], "4.5.18")
            self.assertEqual(self.get_setup()["blender"]["version"], "4.5.18")
        self.assertEqual(versions, [])

    def test_an_interrupted_material_write_can_be_tried_again(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "oak" / "color.jpg"
            with patch.object(Path, "replace", side_effect=OSError("stopped")):
                with self.assertRaises(OSError):
                    fetch_materials.write_new(path, b"whole")
            self.assertFalse(path.exists())
            fetch_materials.write_new(path, b"whole")
            self.assertEqual([p.name for p in path.parent.iterdir()], ["color.jpg"])
            with self.assertRaises(FileExistsError):
                fetch_materials.write_new(path, b"other")
            self.assertEqual(path.read_bytes(), b"whole")

    def test_origin_token_json_and_package_are_checked(self):
        for kwargs in (
            {"origin": False}, {"origin": "http://elsewhere.invalid"}, {"token": "wrong"},
        ):
            self.assertEqual(self.start("blender", **kwargs)[0], 403)
        self.assertEqual(self.start("../blender")[0], 400)
        self.assertEqual(self.start("blender", url="https://elsewhere.invalid")[0], 400)
        self.assertEqual(self.start("blender", path="setup?path=outside")[0], 400)
        for body in ("{", "[]"):
            self.assertEqual(self.request("POST", "setup", body, {"Origin": self.origin})[0], 400)
        self.blender.assert_not_called()
        self.materials.assert_not_called()


class DownloaderProgressTests(unittest.TestCase):
    def test_blender_callbacks_report_resumed_bytes_before_verified_extraction(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        raw = fake_zip()
        name = "windows-x64"
        pin = entry(f"blender-{fetch_blender.VERSION}-{name}.zip", raw)
        part = root / "blender" / (pin["file"] + ".part")
        part.parent.mkdir()
        part.write_bytes(raw[:25])
        reply = BytesIO(raw[25:])
        reply.status = 206
        reply.headers = {"Content-Range": f"bytes 25-{len(raw) - 1}/{len(raw)}"}
        updates = []
        with patch.object(fetch_blender, "_open", return_value=reply):
            result = fetch_blender.install(
                root, name, pin, fetch_blender.DOWNLOADS,
                progress=lambda done, total: updates.append((done, total)),
            )
        self.assertEqual(updates, [(25, len(raw)), (len(raw), len(raw))])
        self.assertTrue(Path(result["executable"]).is_file())

    def test_material_callbacks_share_the_manifest_with_status(self):
        root = Path(self.enterContext(TemporaryDirectory())).resolve()
        raw = b"fake map"
        pin = (len(raw), hashlib.sha256(raw).hexdigest())
        texture = ("https://polyhaven.com/a/oak", "1k", 1, {"color": pin})
        updates = []
        with (
            patch.object(fetch_materials, "ROOT", root),
            patch.dict(fetch_materials.TEXTURES, oak=texture, clear=True),
            patch.dict(fetch_materials.PANORAMAS, clear=True),
            patch.object(fetch_materials, "urlopen", return_value=BytesIO(raw)),
        ):
            self.assertEqual(
                fetch_materials.pack_status(), dict(ready=False, bytes=len(raw), missing=len(raw))
            )
            fetch_materials.install_pack(lambda done, total: updates.append((done, total)))
            self.assertEqual(updates, [(len(raw), len(raw))])
            self.assertEqual(
                fetch_materials.pack_status(), dict(ready=True, bytes=len(raw), missing=0)
            )


if __name__ == "__main__":
    unittest.main()
