"""Blender discovery in an isolated project, without starting any executable."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from planfilm import engine


class BlenderPathTests(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(engine, "ROOT", root))
        self.enterContext(patch.dict(os.environ, PLANFILM_BLENDER=""))
        self.settings = root / "local/blender-path.txt"
        self.settings.parent.mkdir()
        self.local = self.executable(root / "Blender 4.5" / "blender.exe")
        self.system = self.executable(root / "bin" / "blender")
        self.which = self.enterContext(patch("shutil.which", return_value=str(self.system)))

    @staticmethod
    def executable(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
        path.chmod(0o755)
        return path

    def test_override_then_saved_path_then_path_search(self):
        self.settings.write_text(str(self.local) + "\n", encoding="utf-8-sig")
        override = self.executable(self.local.parent / "custom" / "blender.exe")
        os.environ["PLANFILM_BLENDER"] = str(override)
        self.assertEqual(engine.find_blender(), override)
        os.environ["PLANFILM_BLENDER"] = str(override.parent / "missing" / "blender.exe")
        self.assertEqual(engine.find_blender(), self.local)
        self.which.assert_not_called()

    def test_bad_settings_fall_back_to_path(self):
        self.assertEqual(engine.find_blender(), self.system)
        directory = self.local.parent / "blender"
        directory.mkdir()
        unrelated = self.executable(self.local.parent / "other.exe")
        for value in ("", "blender", str(directory), str(unrelated), str(self.local) + "\nextra"):
            with self.subTest(value=value):
                self.settings.write_text(value, encoding="utf-8")
                self.assertEqual(engine.find_blender(), self.system)
        self.settings.write_bytes(b"\xff")
        self.assertEqual(engine.find_blender(), self.system)

    def test_non_executable_file_falls_back_to_path(self):
        self.settings.write_text(str(self.local), encoding="utf-8")
        with patch("os.access", side_effect=lambda path, mode: path == self.system):
            self.assertEqual(engine.find_blender(), self.system)

    def test_relative_path_search_result_survives_render_directory_change(self):
        self.which.return_value = str(Path("bin") / "blender")
        with patch("os.getcwd", return_value=str(self.system.parent.parent)):
            self.assertEqual(engine.find_blender(), self.system)

    @unittest.skipUnless(os.name == "nt", "Windows installation directories")
    def test_missing_path_uses_standard_installation(self):
        self.which.return_value = None
        base = self.local.parent
        os.environ["PROGRAMFILES"] = str(base)
        installed = self.executable(base / "Blender Foundation" / "Blender 4.5" / "blender.exe")
        self.assertEqual(engine.find_blender(), installed)
