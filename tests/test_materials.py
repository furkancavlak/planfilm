"""Offline regression tests for the opt-in CC0 material installer."""

import hashlib
import json
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from tools import fetch_materials as materials


class MaterialTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(TemporaryDirectory())
        self.root = Path(folder).resolve() / "materials"
        self.enterContext(patch.object(materials, "ROOT", self.root))
        self.http = self.enterContext(patch.object(materials, "urlopen"))
        self.http.side_effect = AssertionError("Unexpected network request")

    def cli(self, *args):
        out, err = StringIO(), StringIO()
        with (
            patch.object(sys, "argv", ["fetch_materials.py", *args]),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            status = materials.main()
        return status, out.getvalue(), err.getvalue()

    def test_public_manifest(self):
        self.assertEqual(
            set(materials.TEXTURES), {"oak", "veneer", "plaster", "linen", "rug", "stone"}
        )
        tags = {
            "color.jpg": "diff",
            "roughness.jpg": "rough",
            "height.jpg": "disp",
            "normal.jpg": "nor_gl",
        }
        base = "https://dl.polyhaven.org/file/ph-assets"
        hashes = set()
        total = 0
        for key in [*materials.TEXTURES, "daylight", "cinema"]:
            rows = list(materials.entries(key))
            if key == "daylight":
                self.assertEqual({row[0] for row in rows}, {"park.hdr", "sunrise.hdr"})
            elif key == "cinema":
                self.assertEqual([row[0] for row in rows], ["autumn_forest_04.hdr"])
                self.assertEqual(rows[0][3], 30_215_494)
            else:
                self.assertEqual({row[0] for row in rows}, set(tags))
                _, resolution, width, _ = materials.TEXTURES[key]
                self.assertIn(resolution, {"1k", "2k"})
                self.assertGreater(width, 0)
            for name, page, url, size, digest in rows:
                with self.subTest(key=key, name=name):
                    self.assertRegex(page, r"^https://polyhaven\.com/a/[a-z0-9_]+$")
                    asset = page.rsplit("/", 1)[1]
                    if key == "daylight":
                        expected = f"{base}/HDRIs/hdr/2k/{asset}_2k.hdr"
                    elif key == "cinema":
                        expected = f"{base}/HDRIs/hdr/4k/autumn_forest_04_4k.hdr"
                    else:
                        expected = f"{base}/Textures/jpg/{resolution}/{asset}/{asset}_{tags[name]}_{resolution}.jpg"
                    self.assertEqual(url, expected)
                    self.assertGreater(size, 0)
                    self.assertRegex(digest, r"^[a-f0-9]{64}$")
                    self.assertNotIn(digest, hashes)
                    hashes.add(digest)
                    total += size
        self.assertEqual(len(hashes), 27)
        self.assertLess(total, 150_000_000)

    def test_listing_and_checking_an_empty_install_do_not_write_or_download(self):
        status, output, _ = self.cli("--list")
        self.assertEqual(status, 0)
        self.assertIn("CC0-1.0", output)
        self.assertIn("https://polyhaven.com/a/spruit_sunrise", output)
        self.assertIn("https://polyhaven.com/a/autumn_forest_04", output)
        self.assertIn("https://polyhaven.com/a/oak_wood_planks", output)
        status, _, error = self.cli("--check")
        self.assertEqual(status, 1)
        self.assertIn("--install", error)
        self.http.assert_not_called()
        self.assertFalse(self.root.exists())

    def test_cinema_can_be_installed_alone_in_the_shared_daylight_directory(self):
        raw = b"cinema-fixture"
        page = "https://polyhaven.com/a/autumn_forest_04"
        pin = (page, len(raw), hashlib.sha256(raw).hexdigest())
        self.http.side_effect = [BytesIO(raw)]
        with patch.dict(materials.CINEMA, {"autumn_forest_04": pin}):
            status, output, _ = self.cli("--install", "cinema")
            self.assertEqual(status, 0)
            self.assertIn("daylight/autumn_forest_04.hdr", output)
            target = self.root / "daylight" / "autumn_forest_04.hdr"
            self.assertEqual(target.read_bytes(), raw)
            self.assertEqual(list(self.root.rglob("*.*")), [target])
            self.assertEqual(self.cli("--check", "cinema")[0], 0)
            self.assertEqual(self.cli("--install", "cinema")[0], 0)
            self.assertEqual(self.http.call_count, 1)

    def test_cinema_is_checked_and_installed_by_default(self):
        target = self.root / "daylight" / "autumn_forest_04.hdr"
        for mode in ("--check", "--install"):
            with (
                patch.object(materials, "ensure_file") as ensure,
                patch.object(materials, "ensure_scale"),
            ):
                self.assertEqual(self.cli(mode)[0], 0)
                hits = [call.args for call in ensure.call_args_list if call.args[0] == target]
                self.assertEqual(len(hits), 1)
                self.assertEqual(hits[0][-1], mode == "--install")
        self.http.assert_not_called()

    def test_requires_explicit_mode_and_known_groups(self):
        for args in [(), ("--install", "--list"), ("--install", "oak", "../unknown")]:
            with self.subTest(args=args), self.assertRaises(SystemExit) as result:
                self.cli(*args)
            self.assertEqual(result.exception.code, 2)
        self.http.assert_not_called()
        self.assertFalse(self.root.exists())

    def mock_texture(self):
        # Replace only sizes and digests. Exercise real URL and filename mapping.
        page, resolution, width, maps = materials.TEXTURES["oak"]
        data = {role: f"fixture-{role}".encode() for role in maps}
        hashes = {role: (len(raw), hashlib.sha256(raw).hexdigest()) for role, raw in data.items()}
        self.enterContext(
            patch.dict(materials.TEXTURES, {"oak": (page, resolution, width, hashes)})
        )
        files = {url: data[Path(name).stem] for name, _, url, _, _ in materials.entries("oak")}
        self.http.side_effect = lambda request, timeout: BytesIO(files[request.full_url])
        return data

    def test_install_selected_group_and_reuse_verified_files_offline(self):
        data = self.mock_texture()
        self.assertEqual(self.cli("--install", "oak", "oak")[0], 0)
        self.assertEqual(self.http.call_count, 4)
        self.assertEqual(list(self.root.iterdir()), [self.root / "oak"])
        for role, raw in data.items():
            self.assertEqual((self.root / "oak" / f"{role}.jpg").read_bytes(), raw)
        meta = json.loads((self.root / "oak" / "meta.json").read_text(encoding="utf-8"))
        self.assertEqual(
            meta,
            {
                "size_m": 1.2,
                "source": "https://polyhaven.com/a/oak_wood_planks",
                "license": "CC0-1.0",
            },
        )
        self.http.reset_mock()
        self.assertEqual(self.cli("--check", "oak")[0], 0)
        self.assertEqual(self.cli("--install", "oak")[0], 0)
        self.http.assert_not_called()

    def test_wrong_size_or_digest_never_saved(self):
        raw = self.mock_texture()["color"]
        for response in (raw[:-1], raw + b"extra", b"x" * len(raw)):
            with self.subTest(size=len(response)):
                self.http.side_effect = [BytesIO(response)]
                status, _, error = self.cli("--install", "oak")
                self.assertEqual(status, 1)
                self.assertIn("SHA-256", error)
                self.assertFalse((self.root / "oak" / "color.jpg").exists())
                self.assertFalse((self.root / "oak" / "meta.json").exists())

    def test_existing_modified_maps_and_scale_are_preserved(self):
        data = self.mock_texture()
        self.assertEqual(self.cli("--install", "oak")[0], 0)
        self.http.reset_mock()
        for filename, changed in (
            ("color.jpg", b"x" * len(data["color"])),
            ("meta.json", b'{"size_m": 4.0}'),
        ):
            with self.subTest(filename=filename):
                path = self.root / "oak" / filename
                original = path.read_bytes()
                path.write_bytes(changed)
                self.assertEqual(self.cli("--check", "oak")[0], 1)
                self.assertEqual(self.cli("--install", "oak")[0], 1)
                self.assertEqual(path.read_bytes(), changed)
                path.write_bytes(original)
        self.http.assert_not_called()
