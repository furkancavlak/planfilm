"""Studio over real HTTP: other origins are refused, only listed files are served, and a
served file's type never comes from the system table (so nothing becomes text/html)."""

import json
import mimetypes
import socket
import threading
import time
import unittest
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from planfilm.studio.server import Handler, make_server


class StudioSecurityTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=Path("fake")))
        self.enterContext(patch("planfilm.reader.room_reader.ocr_status",
                                return_value={"reader": "windows", "turkish": True}))
        self.server = self.enterContext(make_server(self.root, 0))  # ephemeral port
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        # One listed render: x.png, x.glb and x.blend are addressable, nothing else.
        for name in ("x.png", "x.glb", "x.blend", "secret.txt", "plan-old.weird"):
            (self.root / name).write_bytes(b"\x89PNG\r\n\x1a\n" if name.endswith(".png") else b"data")
        self.server.workspace.data["outputs"] = [
            dict(file="x", floor=0, view="iso", quality="draft", revision="r")
        ]
        # A source drawing whose suffix no table knows (an old or hand-edited session.json).
        self.server.workspace.data["source"] = "plan-old.weird"

    def request(self, method, path, headers=None, body=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            headers = {"Host": f"127.0.0.1:{self.port}", **(headers or {})}
            if body is not None:
                headers["Content-Length"] = str(len(body))
            for key, value in headers.items():
                if value is not None:
                    conn.putheader(key, value)
            conn.endheaders(body)
            reply = conn.getresponse()
            return reply.status, dict(reply.getheaders()), reply.read()
        finally:
            conn.close()

    def slow_post(self, path, size, origin):
        """Send the headers, give the server time to refuse, then send the body."""
        with socket.create_connection(("127.0.0.1", self.port), timeout=10) as link:
            link.sendall(f"POST {path} HTTP/1.1\r\nHost: 127.0.0.1:{self.port}\r\nOrigin: {origin}\r\n"
                         f"Content-Length: {size}\r\n\r\n".encode())
            time.sleep(0.05)
            link.sendall(b" " * size)
            reply = b""
            while block := link.recv(4096):
                reply += block
        return reply.decode("utf-8")

    def test_the_reason_for_a_refusal_arrives(self):
        local = f"http://127.0.0.1:{self.port}"
        foreign = self.slow_post("/api/plan?reset=1", 2, "http://evil.example")
        self.assertIn(" 403 ", foreign)
        self.assertIn("Yalnızca yerel", foreign)
        large = self.slow_post("/api/plan", 3_500_000, local)
        self.assertIn(" 400 ", large)
        self.assertIn("Dosya boyutunu kontrol edin", large)

    def test_a_body_that_never_comes_does_not_hold_the_server(self):
        with patch.object(Handler.discard_body, "__defaults__", (0.2, 1000)):
            with socket.create_connection(("127.0.0.1", self.port), timeout=10) as link:
                link.sendall(b"POST /api/plan HTTP/1.1\r\nHost: evil.example\r\nContent-Length: 500\r\n\r\n")
                start, reply = time.monotonic(), b""
                while block := link.recv(4096):
                    reply += block
        self.assertIn(b" 403 ", reply)
        self.assertLess(time.monotonic() - start, 3)

    def test_other_origins_and_hosts_are_refused_for_every_route(self):
        local = f"http://127.0.0.1:{self.port}"
        refused = [
            ("GET", "/api/state", {"Host": "evil.example"}),  # DNS rebinding
            ("GET", "/api/state", {"Host": f"evil.example:{self.port}"}),
            ("GET", "/api/state", {"Origin": "http://evil.example"}),
            ("GET", "/api/state", {"Origin": "null"}),
            ("GET", "/files/x.png", {"Sec-Fetch-Site": "cross-site"}),
            ("GET", "/", {"Sec-Fetch-Site": "cross-site"}),
            ("POST", "/api/plan?reset=1", {"Origin": "http://localhost:3000"}),
            ("POST", "/api/plan?reset=1", {"Origin": "http://evil.example", "Content-Type": "text/plain"}),
            ("POST", "/api/connection", {"Origin": "null"}),
        ]
        for method, path, headers in refused:
            with self.subTest(method=method, path=path, headers=headers):
                body = b"{}" if method == "POST" else None
                status, _, data = self.request(method, path, headers, body)
                self.assertEqual(status, 403)
                self.assertIn("Yalnızca yerel", json.loads(data)["error"])
        for headers in ({}, {"Origin": local}, {"Sec-Fetch-Site": "same-origin"},
                        {"Host": f"localhost:{self.port}", "Origin": f"http://localhost:{self.port}"}):
            with self.subTest(allowed=headers):
                self.assertEqual(self.request("GET", "/api/state", headers)[0], 200)

    def test_only_listed_files_are_served(self):
        self.assertEqual(self.request("GET", "/files/x.png")[0], 200)
        for path in (
            "/files/secret.txt", "/files/session.json", "/files/../session.json",
            "/files/%2e%2e/session.json", "/files/..%5csecret.txt", "/files/x.png/",
            "/files/./x.png", "/files//x.png", "/files/X.PNG",
            "/catalog/../planfilm/studio/server.py", "/catalog/preview/../../../planfilm/studio.webp",
            "/catalog/environment-../../x.webp", "/../planfilm/studio/server.py",
        ):
            with self.subTest(path=path):
                self.assertEqual(self.request("GET", path)[0], 404)

    def test_types_come_from_the_fixed_table_or_download_as_bytes(self):
        # A system table that calls everything HTML changes nothing.
        with patch.object(mimetypes, "guess_type", return_value=("text/html", None)):
            for path, expected in (
                ("/files/x.png", "image/png"),
                ("/files/x.glb", "model/gltf-binary"),
                ("/files/x.blend", "application/octet-stream"),
                ("/files/plan-old.weird", "application/octet-stream"),
                ("/api/state", "application/json; charset=utf-8"),
            ):
                with self.subTest(path=path):
                    status, headers, _ = self.request("GET", path)
                    self.assertEqual((status, headers["Content-Type"]), (200, expected))
                    self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
                    self.assertIn("default-src 'self'", headers["Content-Security-Policy"])


if __name__ == "__main__":
    unittest.main()
