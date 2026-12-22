"""tools/fetch_blender.py against tiny fake archives on a local HTTP server.

No test touches the real local/ folder, the real network or a real Blender.
"""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import threading
import unittest
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import fetch_blender as fb

V = fb.VERSION


def zip_member(name, mode):
    """A member that looks as if it was written on Unix, so it carries its mode bits."""
    info = zipfile.ZipInfo(name, date_time=(2026, 12, 1, 0, 0, 0))
    info.create_system = 3
    info.external_attr = (0o100000 | mode) << 16
    return info


def fake_zip(top=f"blender-{V}-windows-x64", extra=(), exe_mode=0o755):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as bundle:
        bundle.writestr(zip_member(f"{top}/blender.exe", exe_mode), b"MZ fake blender")
        bundle.writestr(zip_member(f"{top}/4.5/scripts/startup/readme.txt", 0o644), b"x" * 200)
        for name in extra:
            bundle.writestr(zip_member(name, 0o644), b"evil")
    return buf.getvalue()


def make_executable(path):
    path = Path(path)
    path.chmod(path.stat().st_mode | 0o755)
    return path


def fake_tar(extra=()):
    """A tiny Linux tarball; `extra` holds TarInfo members (links, devices) to add."""
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:xz") as bundle:
        top = f"blender-{V}-linux-x64"
        for name, raw, mode in [(f"{top}/blender", b"#!/bin/sh\n", 0o755),
                                (f"{top}/blender.desktop", b"[Desktop Entry]\n", 0o644)]:
            info = tarfile.TarInfo(name)
            info.size, info.mode = len(raw), mode
            bundle.addfile(info, io.BytesIO(raw))
        for info in extra:
            bundle.addfile(info)
    return buf.getvalue()


def tar_link(name, target, kind=tarfile.SYMTYPE):
    info = tarfile.TarInfo(f"blender-{V}-linux-x64/{name}")
    info.type, info.linkname = kind, target
    return info


def entry(name, raw, sha=None):
    return {"file": name, "size": len(raw), "sha256": sha or hashlib.sha256(raw).hexdigest(),
            "unpacked": 4096}


class Server:
    """Serves files from a folder; optionally honours Range; records each request."""

    def __init__(self, folder, honour_range=True, redirects=None):
        self.folder, self.honour_range, self.requests = Path(folder), honour_range, []
        self.redirects = redirects or {}
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                # Only files directly in the served folder, looked up by name.
                path = {p.name: p for p in owner.folder.iterdir()}.get(self.path.lstrip("/"))
                rng = self.headers.get("Range")
                owner.requests.append((self.path, rng))
                if self.path in owner.redirects:
                    self.send_response(302)
                    self.send_header("Location", owner.redirects[self.path].format(owner.url))
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                if path is None or not path.is_file():
                    self.send_error(404)
                    return
                raw = path.read_bytes()
                match = re.fullmatch(r"bytes=(\d+)-", rng or "")
                if match and owner.honour_range:
                    start = int(match.group(1))
                    body = raw[start:]
                    self.send_response(206)
                    self.send_header("Content-Range", f"bytes {start}-{len(raw) - 1}/{len(raw)}")
                else:
                    body = raw
                    self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.httpd.shutdown()
        self.httpd.server_close()


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.local = self.base / "local"
        self.local.mkdir()
        self.served = self.base / "served"
        self.served.mkdir()

    def run_tool(self, *argv, manifest=None):
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = fb.main(list(argv), local=self.local, manifest=manifest)
        lines = out.getvalue().strip().splitlines()
        return code, json.loads(lines[-1]), out.getvalue(), err.getvalue()

    def serve(self, name, raw):
        (self.served / name).write_bytes(raw)


class PureHelpers(unittest.TestCase):
    def test_platform_table(self):
        table = [
            (("win32", "AMD64"), "windows-x64"),
            (("win32", "ARM64"), "windows-arm64"),
            (("darwin", "arm64"), "macos-arm64"),
            (("darwin", "x86_64"), "macos-x64"),
            (("linux", "x86_64"), "linux-x64"),
            (("linux", "aarch64"), None),
            (("freebsd14", "amd64"), None),
            (("win32", "x86"), None),
        ]
        for args, expected in table:
            self.assertEqual(fb.detect_platform(*args), expected, args)

    def test_unsupported_lookup_names_download_page(self):
        with self.assertRaises(fb.Failure) as caught:
            fb.lookup(None)
        self.assertEqual(caught.exception.code, 3)
        self.assertIn(fb.DOWNLOAD_PAGE, str(caught.exception))

    def test_manifest_sanity(self):
        self.assertTrue(re.fullmatch(r"4\.5\.\d+", V))
        self.assertEqual(set(fb.MANIFEST) >= {"windows-x64", "macos-arm64", "macos-x64",
                                               "linux-x64"}, True)
        for name, item in fb.MANIFEST.items():
            url = fb.archive_url(item)
            self.assertTrue(url.startswith("https://download.blender.org/release/Blender4.5/"))
            self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
            self.assertGreater(item["size"], 100_000_000)
            self.assertGreater(item["unpacked"], item["size"])
            self.assertIn(f"blender-{V}-{name}.", item["file"])
        self.assertEqual(len({i["sha256"] for i in fb.MANIFEST.values()}), len(fb.MANIFEST))

    def test_required_space(self):
        item = {"size": 1000, "unpacked": 3000}
        self.assertEqual(fb.required_space(item), 4400)
        self.assertEqual(fb.required_space(item, already=1000), 3300)

    def test_safe_members(self):
        for good in ["blender-4.5/blender.exe", "a/b/c.txt", "a/./b"]:
            self.assertTrue(fb.is_safe_member(good), good)
        for bad in ["../evil", "a/../../evil", "/etc/passwd", "C:/Windows/x", "a\\..\\..\\x", ""]:
            self.assertFalse(fb.is_safe_member(bad), bad)

    def test_find_executable(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(fb.find_executable(root, "windows-x64"))
            (root / "x/deep/deeper").mkdir(parents=True)
            (root / "x/deep/deeper/blender.exe").write_bytes(b"")
            make_executable(root / "x/deep/deeper/blender.exe")
            (root / "x/blender.exe").write_bytes(b"")
            make_executable(root / "x/blender.exe")
            self.assertEqual(fb.find_executable(root, "windows-x64"), root / "x/blender.exe")
            mac = root / "m/Blender.app/Contents/MacOS"
            mac.mkdir(parents=True)
            (mac / "Blender").write_bytes(b"")
            make_executable(mac / "Blender")
            self.assertEqual(fb.find_executable(root, "macos-arm64"), mac / "Blender")

    @unittest.skipIf(os.name == "nt", "Windows has no execute bit")
    def test_installed_needs_execute_bit_on_posix(self):
        with TemporaryDirectory() as tmp:
            exe = Path(tmp, "b/blender")
            exe.parent.mkdir()
            exe.write_bytes(b"")
            exe.chmod(0o644)
            self.assertIsNone(fb.find_executable(tmp, "linux-x64"))
            self.assertFalse(fb.usable(exe))
            exe.chmod(0o755)
            self.assertEqual(fb.find_executable(tmp, "linux-x64"), exe)
            self.assertTrue(fb.usable(exe))

    def test_check_url(self):
        fb.check_url("https://download.blender.org/x")
        fb.check_url("http://127.0.0.1:9/x", allow_local_http=True)
        for url, allow in [("http://127.0.0.1:9/x", False), ("http://example.org/x", True),
                           ("ftp://download.blender.org/x", True)]:
            with self.assertRaises(fb.Failure, msg=url) as caught:
                fb.check_url(url, allow_local_http=allow)
            self.assertEqual(caught.exception.code, 4)

    def test_default_base_never_allows_http(self):
        with TemporaryDirectory() as tmp, self.assertRaises(fb.Failure) as caught:
            fb.download("http://127.0.0.1:9/x.zip", Path(tmp, "x.part"), 10)
        self.assertEqual(caught.exception.code, 4)
        self.assertFalse(Path(tmp, "x.part").exists())

    def test_path_file_decision(self):
        ours = Path("/p/local/blender").absolute()
        target = ours / "blender-x/blender"
        other = Path("/elsewhere/blender").absolute()
        self.assertEqual(fb.path_file_decision(None, False, ours, target), "write")
        self.assertEqual(fb.path_file_decision(str(other), False, ours, target), "write")
        self.assertEqual(fb.path_file_decision(str(target), True, ours, target), "same")
        self.assertEqual(fb.path_file_decision(str(other), True, ours, target), "keep")
        self.assertEqual(fb.path_file_decision(str(other), True, ours, target, True), "overwrite")
        old = ours / "blender-old/blender"
        self.assertEqual(fb.path_file_decision(str(old), True, ours, target), "overwrite")


class InstallRoundTrip(Case):
    def test_zip_install_then_noop(self):
        raw = fake_zip()
        name = f"blender-{V}-windows-x64.zip"
        self.serve(name, raw)
        manifest = {"windows-x64": entry(name, raw)}
        with Server(self.served) as server:
            code, report, _, err = self.run_tool("--install", "--platform", "windows-x64",
                                                 "--url-base", server.url, manifest=manifest)
            self.assertEqual(code, 0, err)
            self.assertEqual(report["action"], "installed")
            exe = Path(report["executable"])
            self.assertEqual(exe, self.local / f"blender/blender-{V}-windows-x64"
                             / f"blender-{V}-windows-x64/blender.exe")
            self.assertEqual(exe.read_bytes(), b"MZ fake blender")
            if os.name == "posix":  # Unix mode bits from the zip are restored
                self.assertTrue(exe.stat().st_mode & 0o100)
            self.assertEqual((self.local / "blender-path.txt").read_text("utf-8").strip(),
                             str(exe))
            self.assertFalse(list((self.local / "blender").glob("*.part")))
            self.assertFalse(list((self.local / "blender").glob(".*tmp*")))
            self.assertIn("download 100%", err)
            count = len(server.requests)
            code, report, _, _ = self.run_tool("--install", "--platform", "windows-x64",
                                               "--url-base", server.url, manifest=manifest)
            self.assertEqual((code, report["action"]), (0, "already-installed"))
            self.assertEqual(len(server.requests), count)
            code, report, _, _ = self.run_tool("--check", "--platform", "windows-x64",
                                               manifest=manifest)
            self.assertTrue(report["installed"] and report["path_file_is_ours"])

    def test_tar_install(self):
        raw = fake_tar()
        name = f"blender-{V}-linux-x64.tar.xz"
        self.serve(name, raw)
        manifest = {"linux-x64": entry(name, raw)}
        with Server(self.served) as server:
            code, report, _, err = self.run_tool("--install", "--platform", "linux-x64",
                                                 "--url-base", server.url, "--keep-archive",
                                                 manifest=manifest)
        self.assertEqual(code, 0, err)
        exe = Path(report["executable"])
        self.assertEqual(exe.name, "blender")
        self.assertEqual(exe.parent.name, f"blender-{V}-linux-x64")
        self.assertTrue((self.local / "blender" / name).is_file())
        if os.name == "posix":
            self.assertTrue(exe.stat().st_mode & 0o100)

    def test_hash_mismatch(self):
        raw = fake_zip()
        name = f"blender-{V}-windows-x64.zip"
        self.serve(name, raw)
        manifest = {"windows-x64": entry(name, raw, sha="0" * 64)}
        with Server(self.served) as server:
            code, report, _, _ = self.run_tool("--install", "--platform", "windows-x64",
                                               "--url-base", server.url, manifest=manifest)
        self.assertEqual(code, 6)
        self.assertFalse(report["ok"])
        self.assertEqual(list((self.local / "blender").iterdir()), [])
        self.assertFalse((self.local / "blender-path.txt").exists())

    def resume(self, honour):
        raw = fake_zip()
        name = f"blender-{V}-windows-x64.zip"
        self.serve(name, raw)
        (self.local / "blender").mkdir()
        (self.local / "blender" / (name + ".part")).write_bytes(raw[:100])
        manifest = {"windows-x64": entry(name, raw)}
        with Server(self.served, honour_range=honour) as server:
            code, report, _, err = self.run_tool("--install", "--platform", "windows-x64",
                                                 "--url-base", server.url, manifest=manifest)
        self.assertEqual(code, 0, err)
        self.assertEqual(server.requests, [("/" + name, "bytes=100-")])
        self.assertTrue(Path(report["executable"]).is_file())
        return err

    def test_resume_from_part(self):
        self.assertNotIn("ignored the resume", self.resume(True))

    def test_resume_ignored_restarts(self):
        self.assertIn("ignored the resume", self.resume(False))

    def test_traversal_member_rejected(self):
        raw = fake_zip(extra=["../escaped.txt"])
        name = f"blender-{V}-windows-x64.zip"
        self.serve(name, raw)
        manifest = {"windows-x64": entry(name, raw)}
        with Server(self.served) as server:
            code, report, _, _ = self.run_tool("--install", "--platform", "windows-x64",
                                               "--url-base", server.url, manifest=manifest)
        self.assertEqual(code, 7)
        self.assertIn("Unsafe path", report["error"])
        self.assertFalse((self.local / "escaped.txt").exists())
        self.assertFalse((self.local / "blender/escaped.txt").exists())
        left = [p.name for p in (self.local / "blender").iterdir()]
        self.assertEqual(left, [name + ".part"])  # verified archive kept for a retry

    def test_not_enough_space(self):
        raw = fake_zip()
        manifest = {"windows-x64": entry("b.zip", raw)}
        usage = shutil._ntuple_diskusage(10, 10, 5)
        with Server(self.served) as server, patch.object(fb.shutil, "disk_usage",
                                                         return_value=usage):
            code, report, _, _ = self.run_tool("--install", "--platform", "windows-x64",
                                               "--url-base", server.url, manifest=manifest)
            self.assertEqual(server.requests, [])
        self.assertEqual(code, 5)
        self.assertIn("Not enough disk space", report["error"])

    def test_foreign_path_file_kept(self):
        other = self.base / "mine" / "blender.exe"
        other.parent.mkdir()
        other.write_bytes(b"")
        make_executable(other)
        (self.local / "blender-path.txt").write_text(str(other) + "\n", encoding="utf-8")
        raw = fake_zip()
        manifest = {"windows-x64": entry(f"blender-{V}-windows-x64.zip", raw)}
        with Server(self.served) as server:
            code, report, _, _ = self.run_tool("--install", "--platform", "windows-x64",
                                               "--url-base", server.url, manifest=manifest)
            self.assertEqual(server.requests, [])
        self.assertEqual((code, report["action"]), (0, "kept-user-blender"))
        self.assertEqual((self.local / "blender-path.txt").read_text("utf-8").strip(),
                         str(other))

    def test_dry_run_writes_nothing(self):
        raw = fake_zip()
        manifest = {"windows-x64": entry(f"blender-{V}-windows-x64.zip", raw)}
        with Server(self.served) as server:
            code, report, out, _ = self.run_tool("--install", "--dry-run", "--platform",
                                                 "windows-x64", "--url-base", server.url,
                                                 manifest=manifest)
            self.assertEqual(server.requests, [])
        self.assertEqual((code, report["action"]), (0, "dry-run"))
        self.assertIn("Required free space", out)
        self.assertEqual(report["required_bytes"], fb.required_space(manifest["windows-x64"]))
        self.assertEqual(list(self.local.iterdir()), [])

    def test_non_https_remote_refused(self):
        raw = fake_zip()
        manifest = {"windows-x64": entry("b.zip", raw)}
        code, report, _, _ = self.run_tool("--install", "--platform", "windows-x64",
                                           "--url-base", "http://example.invalid",
                                           manifest=manifest)
        self.assertEqual(code, 4)
        self.assertIn("non-HTTPS", report["error"])

    def test_unsupported_platform_exit_3(self):
        code, report, _, _ = self.run_tool("--check", "--platform", "linux-arm64")
        self.assertEqual(code, 3)
        self.assertIn(fb.DOWNLOAD_PAGE, report["error"])

    def test_list_marks_platform(self):
        code, report, out, _ = self.run_tool("--list", "--platform", "macos-arm64")
        self.assertEqual(code, 0)
        self.assertIn("* macos-arm64", out)
        self.assertEqual(report["platform"], "macos-arm64")


class Hardening(Case):
    zip_name = f"blender-{V}-windows-x64.zip"

    def install_zip(self, server, path=None):
        raw = fake_zip()
        manifest = {"windows-x64": entry(self.zip_name, raw)}
        base = server.url + (path or "")
        return self.run_tool("--install", "--platform", "windows-x64", "--url-base", base,
                             manifest=manifest)

    def test_redirect_to_plain_http_elsewhere_refused(self):
        self.serve(self.zip_name, fake_zip())
        moved = {"/r/" + self.zip_name: "http://example.invalid/" + self.zip_name}
        with Server(self.served, redirects=moved) as server:
            code, report, _, _ = self.install_zip(server, "/r")
            self.assertEqual([p for p, _ in server.requests], ["/r/" + self.zip_name])
        self.assertEqual(code, 4)
        self.assertIn("non-HTTPS", report["error"])
        self.assertFalse((self.local / "blender-path.txt").exists())

    def test_redirect_within_test_server_followed(self):
        self.serve(self.zip_name, fake_zip())
        moved = {"/r/" + self.zip_name: "{}/" + self.zip_name}
        with Server(self.served, redirects=moved) as server:
            code, report, _, err = self.install_zip(server, "/r")
        self.assertEqual(code, 0, err)
        self.assertEqual(report["action"], "installed")

    def test_redirect_handler_checks_target(self):
        handler = fb.SafeRedirect(allow_local_http=False)
        with self.assertRaises(fb.Failure):
            handler.redirect_request(None, None, 302, "Found", {}, "http://127.0.0.1/x")

    def corrupt_partial(self, served_raw, pinned_raw):
        self.serve(self.zip_name, served_raw)
        (self.local / "blender").mkdir()
        (self.local / "blender" / (self.zip_name + ".part")).write_bytes(b"\0" * 100)
        manifest = {"windows-x64": entry(self.zip_name, pinned_raw)}
        with Server(self.served) as server:
            result = self.run_tool("--install", "--platform", "windows-x64",
                                   "--url-base", server.url, manifest=manifest)
        return result, server.requests

    def test_corrupt_partial_retried_once_from_zero(self):
        raw = fake_zip()
        (code, report, _, err), requests = self.corrupt_partial(raw, raw)
        self.assertEqual(code, 0, err)
        self.assertEqual(requests, [("/" + self.zip_name, "bytes=100-"),
                                    ("/" + self.zip_name, None)])
        self.assertIn("again from the start", err)
        self.assertTrue(Path(report["executable"]).is_file())

    def test_second_failure_gives_exit_6(self):
        raw = fake_zip()
        wrong = raw[:-1] + bytes([raw[-1] ^ 1])
        (code, report, _, _), requests = self.corrupt_partial(wrong, raw)
        self.assertEqual(code, 6)
        self.assertEqual(len(requests), 2)
        self.assertEqual(list((self.local / "blender").iterdir()), [])

    def test_partial_named_after_pinned_file(self):
        part_names = set()
        roomy = shutil._ntuple_diskusage(1 << 40, 0, 1 << 40)
        with patch.object(fb, "download", side_effect=fb.Failure(4, "stop")) as fake, \
                patch.object(fb.shutil, "disk_usage", return_value=roomy):
            for name in ("windows-x64", "linux-x64", "macos-arm64"):
                self.run_tool("--install", "--platform", name)
                part_names.add(fake.call_args.args[1].name)
        self.assertEqual(part_names, {fb.MANIFEST[n]["file"] + ".part"
                                      for n in ("windows-x64", "linux-x64", "macos-arm64")})
        self.assertTrue(all(f"-{V}-" in n for n in part_names))

    def test_space_error_says_estimate(self):
        usage = shutil._ntuple_diskusage(10, 10, 5)
        with patch.object(fb.shutil, "disk_usage", return_value=usage):
            _, linux, _, _ = self.run_tool("--install", "--platform", "linux-x64")
            _, win, _, _ = self.run_tool("--install", "--platform", "windows-x64")
        self.assertIn("estimate", linux["error"])
        self.assertNotIn("estimate", win["error"])


class Completion(Case):
    zip_name = f"blender-{V}-windows-x64.zip"

    def setUp(self):
        super().setUp()
        self.raw = fake_zip()
        self.serve(self.zip_name, self.raw)
        self.manifest = {"windows-x64": entry(self.zip_name, self.raw)}
        self.folder = self.local / f"blender/blender-{V}-windows-x64"

    def run_cmd(self, *argv, server=None):
        extra = ("--url-base", server.url) if server else ()
        return self.run_tool(*argv, "--platform", "windows-x64", *extra, manifest=self.manifest)

    def half_folder(self, marker=None):
        exe = self.folder / f"blender-{V}-windows-x64/blender.exe"
        exe.parent.mkdir(parents=True)
        exe.write_bytes(b"old")
        make_executable(exe)
        (self.folder / "user-notes.txt").write_text("mine", encoding="utf-8")
        if marker is not None:
            (self.folder / fb.MARKER).write_text(json.dumps(marker), encoding="utf-8")
        return exe

    def test_check_three_states(self):
        _, report, out, _ = self.run_cmd("--check")
        self.assertEqual((report["state"], report["installed"]), ("absent", False))
        self.assertIn(": absent", out)
        self.half_folder()
        _, report, out, _ = self.run_cmd("--check")
        self.assertEqual((report["state"], report["installed"]), ("incomplete", False))
        self.assertIsNone(report["executable"])
        self.assertIn("incomplete", out)
        shutil.rmtree(self.folder)
        with Server(self.served) as server:
            self.run_cmd("--install", server=server)
        _, report, out, _ = self.run_cmd("--check")
        self.assertEqual((report["state"], report["installed"]), ("installed", True))
        self.assertTrue(report["path_file_is_ours"])

    def test_marker_contents(self):
        with Server(self.served) as server:
            code, report, _, err = self.run_cmd("--install", server=server)
        self.assertEqual(code, 0, err)
        data = json.loads((self.folder / fb.MARKER).read_text("utf-8"))
        self.assertEqual({k: data[k] for k in ("version", "platform", "archive", "sha256")},
                         {"version": V, "platform": "windows-x64", "archive": self.zip_name,
                          "sha256": self.manifest["windows-x64"]["sha256"]})
        self.assertRegex(data["installed_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def assert_replaced(self, marker):
        self.half_folder(marker)
        _, report, _, _ = self.run_cmd("--install", "--dry-run")
        self.assertEqual(report["state"], "incomplete")
        with Server(self.served) as server:
            code, report, out, err = self.run_cmd("--install", server=server)
        self.assertEqual(code, 0, err)
        self.assertEqual(report["action"], "installed")
        aside = Path(report["moved_aside"])
        self.assertEqual(aside.parent, self.folder.parent)
        self.assertRegex(aside.name, rf"^blender-{re.escape(V)}-windows-x64\.old-[0-9a-f]{{8}}$")
        self.assertEqual((aside / "user-notes.txt").read_text("utf-8"), "mine")  # kept
        self.assertIn("Moved the incomplete folder aside", out)
        self.assertEqual(Path(report["executable"]).read_bytes(), b"MZ fake blender")
        _, report, _, _ = self.run_cmd("--check")
        self.assertEqual(report["state"], "installed")

    def test_folder_without_marker_is_replaced_not_deleted(self):
        self.assert_replaced(None)

    def test_marker_for_other_build_is_incomplete(self):
        self.assert_replaced({"version": V, "platform": "windows-x64",
                              "archive": self.zip_name, "sha256": "0" * 64})

    def test_broken_marker_is_incomplete(self):
        self.half_folder()
        (self.folder / fb.MARKER).write_text("{not json", encoding="utf-8")
        _, report, _, _ = self.run_cmd("--check")
        self.assertEqual(report["state"], "incomplete")

    def test_failed_install_leaves_half_folder_untouched(self):
        exe = self.half_folder()
        bad = {"windows-x64": entry(self.zip_name, self.raw, sha="0" * 64)}
        with Server(self.served) as server:
            code, _, _, _ = self.run_tool("--install", "--platform", "windows-x64",
                                          "--url-base", server.url, manifest=bad)
        self.assertEqual(code, 6)
        self.assertEqual(exe.read_bytes(), b"old")
        self.assertEqual(sorted(p.name for p in self.folder.parent.iterdir()),
                         [self.folder.name])


class KeepArchive(Case):
    zip_name = f"blender-{V}-windows-x64.zip"

    def install_keeping(self, existing):
        raw = fake_zip()
        self.serve(self.zip_name, raw)
        (self.local / "blender").mkdir()
        dest = self.local / "blender" / self.zip_name
        dest.write_bytes(existing if existing is not None else raw)
        manifest = {"windows-x64": entry(self.zip_name, raw)}
        with Server(self.served) as server:
            code, report, out, err = self.run_tool(
                "--install", "--keep-archive", "--platform", "windows-x64",
                "--url-base", server.url, manifest=manifest)
        self.assertEqual(code, 0, err)
        archives = sorted(p.name for p in (self.local / "blender").iterdir() if p.is_file())
        return report, out, dest, raw, archives

    def test_identical_archive_kept_ours_dropped(self):
        report, out, dest, raw, archives = self.install_keeping(None)
        self.assertEqual(report["archive_action"], "existing-identical")
        self.assertEqual(archives, [self.zip_name])
        self.assertEqual(dest.read_bytes(), raw)
        self.assertIn("identical archive", out)

    def test_different_file_never_overwritten(self):
        report, out, dest, raw, archives = self.install_keeping(b"someone else's file")
        self.assertEqual(report["archive_action"], "kept-under-new-name")
        self.assertEqual(dest.read_bytes(), b"someone else's file")
        kept = Path(report["archive"])
        self.assertEqual(kept.read_bytes(), raw)
        self.assertRegex(kept.name, rf"^blender-{re.escape(V)}-windows-x64\.[0-9a-f]{{8}}\.zip$")
        self.assertEqual(len(archives), 2)
        self.assertIn("left it untouched", out)


class TarSafety(Case):
    name = f"blender-{V}-linux-x64.tar.xz"

    def install(self, extra, filter_available):
        raw = fake_tar(extra)
        self.serve(self.name, raw)
        manifest = {"linux-x64": entry(self.name, raw)}
        present = tarfile.data_filter if filter_available else None
        with Server(self.served) as server, patch.object(tarfile, "data_filter", present):
            return self.run_tool("--install", "--platform", "linux-x64",
                                 "--url-base", server.url, manifest=manifest)

    def both(self, extra):
        for available in (True, False):
            with self.subTest(data_filter=available):
                shutil.rmtree(self.local)
                self.local.mkdir()
                code, report, _, _ = self.install(extra, available)
                self.assertEqual(code, 7, report)
                self.assertFalse((self.local / f"blender/blender-{V}-linux-x64").exists())
                self.assertFalse((self.local / "blender-path.txt").exists())
                self.assertFalse((self.base / "outside").exists())

    def test_escaping_symlink(self):
        self.both([tar_link("lib/evil", "../../../outside")])

    def test_absolute_symlink(self):
        self.both([tar_link("evil", "/etc/passwd")])

    def test_escaping_hardlink(self):
        self.both([tar_link("evil", "../outside", tarfile.LNKTYPE)])

    def test_device_and_fifo(self):
        for kind in (tarfile.CHRTYPE, tarfile.BLKTYPE, tarfile.FIFOTYPE):
            with self.subTest(kind=kind):
                info = tarfile.TarInfo(f"blender-{V}-linux-x64/dev")
                info.type = kind
                self.both([info])

    def test_fallback_member_checks(self):
        with TemporaryDirectory() as tmp:
            top = f"blender-{V}-linux-x64"
            ok = [tar_link("lib/libx.so", "libx.so.1"),
                  tar_link("lib/hard", f"{top}/blender", tarfile.LNKTYPE)]
            for member in ok:
                fb.check_tar_member(member, tmp)
            for member in [tar_link("a", "../../x"), tar_link("a", "/x"),
                           tar_link("a", "../../x", tarfile.LNKTYPE), tar_link("a", "C:/x")]:
                with self.assertRaises(fb.Failure, msg=member.linkname):
                    fb.check_tar_member(member, tmp)

    @unittest.skipIf(os.name == "nt", "needs real symlinks")
    def test_fallback_symlink_chain(self):
        # b -> "." is inside, but "b/.." through it would leave the folder.
        code, report, _, _ = self.install([tar_link("b", "."), tar_link("b/c", "../..")], False)
        self.assertEqual(code, 7, report)

    @unittest.skipIf(os.name == "nt", "needs real symlinks")
    def test_inside_symlink_installs_in_both_modes(self):
        for available in (True, False):
            with self.subTest(data_filter=available):
                shutil.rmtree(self.local)
                self.local.mkdir()
                code, report, _, err = self.install([tar_link("blender-link", "blender")],
                                                    available)
                self.assertEqual(code, 0, err)
                exe = Path(report["executable"])
                self.assertTrue((exe.parent / "blender-link").is_symlink())
                self.assertTrue(exe.stat().st_mode & 0o100)


class DmgInstall(Case):
    def setUp(self):
        super().setUp()
        self.raw = b"fake dmg bytes"
        self.name = f"blender-{V}-macos-arm64.dmg"
        self.serve(self.name, self.raw)
        self.manifest = {"macos-arm64": entry(self.name, self.raw)}
        self.calls = []

    def fake_run(self, copy_fails=False, detach_fails=False, detach_raises=0):
        """detach_raises: how many detach calls raise OSError before the others run."""
        raised = []

        def run(cmd, **kwargs):
            verb = Path(cmd[0]).name if Path(cmd[0]).name == "ditto" else cmd[1]
            self.calls.append(verb)
            if verb == "attach":
                mount = Path(cmd[cmd.index("-mountpoint") + 1])
                exe = mount / "Blender.app/Contents/MacOS"
                exe.mkdir(parents=True)
                (exe / "Blender").write_bytes(b"macho")
                make_executable(exe / "Blender")
                self.mount = mount
            elif verb == "ditto":
                if copy_fails:
                    raise subprocess.CalledProcessError(1, cmd)
                shutil.copytree(cmd[1], cmd[2])
            elif verb == "detach":
                if len(raised) < detach_raises:
                    raised.append(cmd)
                    raise FileNotFoundError(2, "No such file", cmd[0])
                if detach_fails:
                    return subprocess.CompletedProcess(cmd, 1, b"", b"busy")
                shutil.rmtree(Path(cmd[-1]) / "Blender.app", ignore_errors=True)
            return subprocess.CompletedProcess(cmd, 0, b"", b"")
        return run

    def install(self, copy_fails=False, detach_fails=False, detach_raises=0):
        tools = {"hdiutil": "/usr/bin/hdiutil", "ditto": "/usr/bin/ditto"}
        run = self.fake_run(copy_fails, detach_fails, detach_raises)
        with Server(self.served) as server, \
                patch.object(fb, "_tool", side_effect=tools.get), \
                patch.object(fb.subprocess, "run", side_effect=run):
            return self.run_tool("--install", "--platform", "macos-arm64",
                                 "--url-base", server.url, manifest=self.manifest)

    def test_attach_copy_detach(self):
        code, report, _, err = self.install()
        self.assertEqual(code, 0, err)
        self.assertEqual(self.calls, ["attach", "ditto", "detach"])
        exe = Path(report["executable"])
        self.assertEqual(exe, self.local / f"blender/blender-{V}-macos-arm64"
                         / "Blender.app/Contents/MacOS/Blender")
        self.assertTrue(exe.is_file())
        self.assertFalse(self.mount.exists())

    def test_detach_runs_when_copy_fails(self):
        code, report, _, _ = self.install(copy_fails=True)
        self.assertEqual(code, 7)
        self.assertEqual(self.calls, ["attach", "ditto", "detach"])
        self.assertFalse((self.local / f"blender/blender-{V}-macos-arm64").exists())
        self.assertFalse((self.local / "blender-path.txt").exists())

    def test_stuck_mount_is_reported_not_removed(self):
        code, report, out, _ = self.install(detach_fails=True)
        self.addCleanup(shutil.rmtree, self.mount, True)
        self.assertEqual(code, 0)
        self.assertEqual(report["action"], "installed")
        self.assertEqual(self.calls, ["attach", "ditto", "detach", "detach"])
        self.assertTrue((self.mount / "Blender.app").is_dir())  # mount folder left alone
        self.assertEqual(len(report["warnings"]), 1)
        warning = report["warnings"][0]
        self.assertIn(str(self.mount), warning)
        self.assertIn("hdiutil detach -force", warning)
        self.assertIn("WARNING: ", out)

    def assert_stuck_warning(self, report, out):
        self.assertTrue((self.mount / "Blender.app").is_dir())  # mount folder left alone
        self.assertEqual(len(report["warnings"]), 1)
        self.assertIn(str(self.mount), report["warnings"][0])
        self.assertIn(f'hdiutil detach -force "{self.mount}"', report["warnings"][0])
        self.assertIn("WARNING: ", out)

    def test_detach_oserror_then_forced_detach_works(self):
        code, report, out, _ = self.install(detach_raises=1)
        self.assertEqual(code, 0)
        self.assertEqual(self.calls, ["attach", "ditto", "detach", "detach"])
        self.assertEqual(report["warnings"], [])
        self.assertNotIn("WARNING", out)
        self.assertFalse(self.mount.exists())

    def test_detach_oserror_twice_warns_and_keeps_mount(self):
        code, report, out, err = self.install(detach_raises=2)
        self.addCleanup(shutil.rmtree, self.mount, True)
        self.assertEqual(code, 0, err)
        self.assertEqual(report["action"], "installed")
        self.assertIn("could not run", err)
        self.assert_stuck_warning(report, out)

    def test_copy_failure_then_stuck_detach(self):
        for raises, fails in ((0, True), (2, False)):
            with self.subTest(oserror=bool(raises)):
                self.calls = []
                shutil.rmtree(self.local)
                self.local.mkdir()
                code, report, out, _ = self.install(copy_fails=True, detach_fails=fails,
                                                    detach_raises=raises)
                self.addCleanup(shutil.rmtree, self.mount, True)
                self.assertEqual(code, 7)
                self.assertFalse(report["ok"])
                self.assert_stuck_warning(report, out)
                self.assertFalse((self.local / f"blender/blender-{V}-macos-arm64").exists())
                self.assertFalse((self.local / "blender-path.txt").exists())

    def test_dmg_needs_macos(self):
        with Server(self.served) as server, patch.object(fb, "_tool", return_value=None):
            code, report, _, _ = self.run_tool("--install", "--platform", "macos-arm64",
                                               "--url-base", server.url, manifest=self.manifest)
        self.assertEqual(code, 7)
        self.assertIn("macOS", report["error"])


class FakeServerConfinement(Case):
    def test_serves_only_files_directly_in_its_folder(self):
        from http.client import HTTPConnection

        self.serve("a.bin", b"ok")
        (self.base / "secret.txt").write_bytes(b"secret")
        with Server(self.served) as server:
            for path, status in (("/a.bin", 200), ("/../secret.txt", 404), ("/%2e%2e/secret.txt", 404),
                                 ("/..\\secret.txt", 404), ("/" + str(self.base / "secret.txt"), 404)):
                conn = HTTPConnection("127.0.0.1", server.httpd.server_address[1], timeout=10)
                try:
                    conn.request("GET", path)
                    reply = conn.getresponse()
                    body = reply.read()
                finally:
                    conn.close()
                with self.subTest(path=path):
                    self.assertEqual(reply.status, status)
                    self.assertNotIn(b"secret", body)


if __name__ == "__main__":
    unittest.main()
