"""macOS and Linux behaviour checked on any system with mocked platforms and fake trees.

Nothing here starts Blender, an OCR engine or a model CLI.
"""

import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from planfilm import engine, providers, render_device
from planfilm import room_reader as reader

ROOT = Path(__file__).resolve().parents[1]


class FakeDevice:
    def __init__(self, kind):
        self.type = kind
        self.use = None


class FakeCyclesPrefs:
    """Mimics ``preferences.addons['cycles'].preferences`` of one Blender build."""

    def __init__(self, supported, devices):
        self._supported = supported  # backends this build knows
        self._devices = devices  # backend -> device types listed after a refresh
        self._type = "NONE"
        self.tried = []
        self.devices = []

    @property
    def compute_device_type(self):
        return self._type

    @compute_device_type.setter
    def compute_device_type(self, value):
        self.tried.append(value)
        if value not in self._supported:
            raise TypeError(f"enum {value!r} not found")
        self._type = value

    def refresh_devices(self):
        self.devices = [FakeDevice(t) for t in self._devices.get(self._type, ["CPU"])]


def scene():
    return SimpleNamespace(cycles=SimpleNamespace(device="CPU"))


def quiet(*_):
    pass


class RenderDeviceTests(unittest.TestCase):
    def choose(self, prefs, platform, **environ):
        target = scene()
        chosen = render_device.choose(
            prefs, target, platform=platform, environ=environ, log=quiet
        )
        return chosen, target.cycles.device

    def test_apple_silicon_uses_metal_only(self):
        prefs = FakeCyclesPrefs({"NONE", "METAL"}, {"METAL": ["METAL", "CPU"]})
        self.assertEqual(self.choose(prefs, "darwin"), ("METAL", "GPU"))
        self.assertEqual(prefs.tried, ["METAL"])
        used = [(d.type, d.use) for d in prefs.devices]
        self.assertEqual(used, [("METAL", True), ("CPU", False)])

    def test_mac_without_metal_device_renders_on_cpu(self):
        # An Intel Mac with integrated graphics or a CI runner lists no Metal device.
        prefs = FakeCyclesPrefs({"NONE", "METAL"}, {"METAL": ["CPU"]})
        self.assertEqual(self.choose(prefs, "darwin"), ("CPU", "CPU"))

    def test_mac_build_rejecting_every_backend_still_renders(self):
        prefs = FakeCyclesPrefs({"NONE"}, {})
        self.assertEqual(self.choose(prefs, "darwin"), ("CPU", "CPU"))

    def test_windows_and_linux_keep_nvidia_first_order(self):
        for platform in ("win32", "linux"):
            with self.subTest(platform=platform):
                prefs = FakeCyclesPrefs(
                    {"NONE", "OPTIX", "CUDA", "HIP", "ONEAPI"},
                    {"OPTIX": ["OPTIX", "CPU"], "CUDA": ["CUDA", "CPU"]},
                )
                self.assertEqual(self.choose(prefs, platform), ("OPTIX", "GPU"))
                self.assertEqual(prefs.tried, ["OPTIX"])

    def test_gpu_less_linux_runner_tries_all_then_uses_cpu(self):
        prefs = FakeCyclesPrefs({"NONE", "OPTIX", "CUDA", "HIP", "ONEAPI"}, {})
        self.assertEqual(self.choose(prefs, "linux"), ("CPU", "CPU"))
        self.assertEqual(prefs.tried, list(render_device.BACKENDS))

    def test_amd_card_on_windows_after_missing_nvidia(self):
        prefs = FakeCyclesPrefs({"NONE", "OPTIX", "CUDA", "HIP"}, {"HIP": ["HIP"]})
        self.assertEqual(self.choose(prefs, "win32"), ("HIP", "GPU"))

    def test_refresh_errors_are_skipped(self):
        prefs = FakeCyclesPrefs({"NONE", "METAL"}, {"METAL": ["METAL"]})
        prefs.refresh_devices = lambda: (_ for _ in ()).throw(RuntimeError("no driver"))
        self.assertEqual(self.choose(prefs, "darwin"), ("CPU", "CPU"))

    def test_environment_override(self):
        prefs = FakeCyclesPrefs({"NONE", "METAL"}, {"METAL": ["METAL"]})
        self.assertEqual(self.choose(prefs, "darwin", PLANFILM_DEVICE="cpu"), ("CPU", "CPU"))
        self.assertEqual(prefs.tried, [])
        prefs = FakeCyclesPrefs({"NONE", "OPTIX", "CUDA"}, {"OPTIX": ["OPTIX"], "CUDA": ["CUDA"]})
        self.assertEqual(self.choose(prefs, "linux", PLANFILM_DEVICE="CUDA"), ("CUDA", "GPU"))
        self.assertEqual(prefs.tried, ["CUDA"])
        prefs = FakeCyclesPrefs({"NONE", "OPTIX"}, {"OPTIX": ["OPTIX"]})
        # An unknown value keeps the normal order.
        self.assertEqual(self.choose(prefs, "linux", PLANFILM_DEVICE="Vulkan?"), ("OPTIX", "GPU"))

    def test_blender_scene_style_import_and_call_end_to_end(self):
        """blender_scene.py does `import render_device` from the planfilm folder and calls
        choose(addon.preferences, scene) with the default log and environment; the render log
        line it prints is what CI checks for."""
        import contextlib
        import importlib
        import io
        import sys

        folder = str(ROOT / "planfilm")
        sys.path.insert(0, folder)
        self.addCleanup(sys.path.remove, folder)
        sys.modules.pop("render_device", None)
        self.addCleanup(sys.modules.pop, "render_device", None)
        module = importlib.import_module("render_device")
        self.assertEqual(Path(module.__file__).resolve(), ROOT / "planfilm" / "render_device.py")
        prefs = FakeCyclesPrefs({"NONE", "OPTIX", "CUDA", "METAL"}, {"OPTIX": ["OPTIX"], "METAL": ["METAL"]})
        bpy = SimpleNamespace(context=SimpleNamespace(preferences=SimpleNamespace(
            addons={"cycles": SimpleNamespace(preferences=prefs)})))
        for wanted, device, line in (("CPU", "CPU", "PlanFilm: CPU"), ("", "GPU", "PlanFilm: ")):
            target = scene()
            out = io.StringIO()
            with patch.dict(os.environ, {"PLANFILM_DEVICE": wanted}), contextlib.redirect_stdout(out):
                module.choose(bpy.context.preferences.addons.get("cycles").preferences, target)
            self.assertEqual(target.cycles.device, device)
            self.assertTrue(out.getvalue().startswith(line), out.getvalue())

    def test_scene_script_uses_shared_choice_and_open_denoiser(self):
        source = (ROOT / "planfilm" / "blender_scene.py").read_text(encoding="utf-8")
        self.assertIn("render_device.choose(", source)
        self.assertNotIn('compute_device_type = "', source)
        for script in (ROOT / "planfilm").glob("blend*.py"):
            text = script.read_text(encoding="utf-8")
            with self.subTest(script=script.name):
                # OptiX denoising does not exist on macOS builds.
                self.assertNotIn('denoiser = "OPTIX"', text)
        self.assertNotIn("import bpy", (ROOT / "planfilm" / "render_device.py").read_text("utf-8"))


class BlenderDiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.root = self.base / "proje klasörü İğ"
        (self.root / "local").mkdir(parents=True)
        self.enterContext(patch.object(engine, "ROOT", self.root))
        self.enterContext(patch.dict(os.environ, PLANFILM_BLENDER=""))
        self.which = self.enterContext(patch("shutil.which", return_value=None))
        self.system = self.enterContext(patch.object(engine, "_system_blenders", return_value=[]))

    @staticmethod
    def executable(path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"#!/bin/sh\n")
        path.chmod(0o755)
        return path

    def test_mac_bundle_names_and_capital_program(self):
        program = self.executable(self.base / "Blender.app" / "Contents" / "MacOS" / "Blender")
        os.environ["PLANFILM_BLENDER"] = str(self.base / "Blender.app")
        self.assertEqual(engine.find_blender(), program)
        os.environ["PLANFILM_BLENDER"] = str(program)
        self.assertEqual(engine.find_blender(), program)

    def test_path_file_accepts_bundle_and_project_relative_path(self):
        program = self.executable(self.root / "apps/Blender.app/Contents/MacOS/Blender")
        settings = self.root / "local/blender-path.txt"
        for value in ("apps/Blender.app", str(program), "apps/Blender.app/"):
            with self.subTest(value=value):
                settings.write_text(value + "\n", encoding="utf-8")
                self.assertEqual(engine.find_blender(), program)

    def test_portable_folder_is_scanned_on_every_layout(self):
        folder = self.root / "local" / "blender"
        layouts = {
            "windows": "blender-4.5.3-windows-x64/blender.exe",
            "linux": "blender-4.5.3-linux-x64/blender",
            "mac": "Blender.app/Contents/MacOS/Blender",
            "nested mac": "blender-4.5.3-macos-arm64/Blender.app/Contents/MacOS/Blender",
        }
        for label, relative in layouts.items():
            with self.subTest(layout=label):
                program = self.executable(folder / relative)
                self.assertEqual(engine.find_blender(), program)
                program.unlink()

    def test_portable_folder_prefers_lts(self):
        folder = self.root / "local" / "blender"
        self.executable(folder / "blender-5.0.1-linux-x64" / "blender")
        lts = self.executable(folder / "blender-4.5.3-linux-x64" / "blender")
        self.executable(folder / "blender-4.2.9-linux-x64" / "blender")
        self.assertEqual(engine.find_blender(), lts)

    def test_portable_folder_beats_path_but_not_saved_path(self):
        portable = self.executable(self.root / "local/blender/blender-4.5.3-linux-x64/blender")
        on_path = self.executable(self.base / "bin" / "blender")
        self.which.return_value = str(on_path)
        self.assertEqual(engine.find_blender(), portable)
        saved = self.executable(self.base / "elsewhere" / "blender")
        (self.root / "local/blender-path.txt").write_text(str(saved), encoding="utf-8")
        self.assertEqual(engine.find_blender(), saved)

    def test_launcher_and_folders_are_not_programs(self):
        folder = self.root / "local" / "blender"
        self.executable(folder / "blender-4.5.3-windows-x64" / "blender-launcher.exe")
        (folder / "blender-4.5.3-linux-x64" / "blender").mkdir(parents=True)
        self.assertIsNone(engine.find_blender())

    def test_missing_message_names_the_program(self):
        self.assertIn("PLANFILM_BLENDER", engine.MISSING_BLENDER)


class SystemBlenderTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.fs = self.base / "root"
        self.home = self.base / "home" / "kullanıcı"

    executable = staticmethod(BlenderDiscoveryTests.executable)

    def usable(self, platform):
        found = engine._system_blenders(platform, home=self.home, root=self.fs)
        return [p for p in found if engine._usable_blender(p)]

    def test_macos_applications_folders(self):
        self.assertEqual(self.usable("darwin"), [])
        user = self.executable(self.home / "Applications/Blender.app/Contents/MacOS/Blender")
        self.assertEqual(self.usable("darwin"), [user])
        system = self.executable(self.fs / "Applications/Blender.app/Contents/MacOS/Blender")
        lts = self.executable(self.fs / "Applications/Blender 4.5.app/Contents/MacOS/Blender")
        self.assertEqual(self.usable("darwin"), [lts, system, user])

    def test_linux_standard_places(self):
        snap = self.executable(self.fs / "snap/bin/blender")
        usr = self.executable(self.fs / "usr/bin/blender")
        opt_new = self.executable(self.fs / "opt/blender-5.0.0-linux-x64/blender")
        opt_lts = self.executable(self.fs / "opt/blender-4.5.3-linux-x64/blender")
        mine = self.executable(self.home / "blender-4.5.1-linux-x64/blender")
        self.assertEqual(self.usable("linux"), [snap, usr, opt_lts, opt_new, mine])

    def test_windows_list_ignores_posix_places(self):
        self.executable(self.fs / "usr/bin/blender")
        with patch.dict(os.environ, PROGRAMFILES=str(self.fs), LOCALAPPDATA=str(self.home)):
            self.assertEqual(self.usable("win32"), [])
            installed = self.executable(
                self.fs / "Blender Foundation" / "Blender 4.5" / "blender.exe"
            )
            self.assertEqual(self.usable("win32"), [installed])

    def test_windows_program_files_prefers_lts_over_newer(self):
        with patch.dict(os.environ, PROGRAMFILES=str(self.fs), LOCALAPPDATA=str(self.home)):
            new = self.executable(self.fs / "Blender Foundation" / "Blender 5.0" / "blender.exe")
            old = self.executable(self.fs / "Blender Foundation" / "Blender 4.2" / "blender.exe")
            lts = self.executable(self.fs / "Blender Foundation" / "Blender 4.5" / "blender.exe")
            self.assertEqual(self.usable("win32"), [lts, new, old])

    def test_windows_lts_wins_across_program_files_and_localappdata(self):
        with patch.dict(os.environ, PROGRAMFILES=str(self.fs), LOCALAPPDATA=str(self.home)):
            new = self.executable(self.fs / "Blender Foundation" / "Blender 5.0" / "blender.exe")
            lts = self.executable(self.home / "Programs" / "Blender Foundation" / "Blender 4.5" / "blender.exe")
            self.assertEqual(self.usable("win32"), [lts, new])

    def test_version_parsing(self):
        cases = {
            "blender-4.5.3-linux-x64/blender": (4, 5, 3),
            "Blender 4.5/blender.exe": (4, 5, 0),
            "Blender.app/Contents/MacOS/Blender": None,
            "blender-5.10.0-macos-arm64/Blender.app": (5, 10, 0),
        }
        for text, version in cases.items():
            with self.subTest(text=text):
                self.assertEqual(engine._blender_version(text), version)


class PosixCliTests(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.home = self.base / "home"
        self.system = self.base / "opt homebrew" / "bin"
        self.enterContext(patch.object(providers.Path, "home", return_value=self.home))
        self.enterContext(patch.object(providers, "_POSIX_SYSTEM_DIRS", (str(self.system),)))
        self.enterContext(patch.object(providers.shutil, "which", return_value=None))

    def program(self, path):
        return BlenderDiscoveryTests.executable(path)

    def test_short_path_finds_homebrew_and_native_installs(self):
        self.assertIsNone(providers._posix_fallback("codex"))
        codex = self.program(self.system / "codex")
        self.assertEqual(providers._posix_fallback("codex"), str(codex))
        claude = self.program(self.home / ".claude" / "local" / "claude")
        self.assertEqual(providers._posix_fallback("claude"), str(claude))
        # ~/.claude/local belongs to Claude only.
        self.program(self.home / ".claude" / "local" / "codex")
        self.assertEqual(providers._posix_fallback("codex"), str(codex))
        npm = self.program(self.home / ".npm-global" / "bin" / "codex")
        self.assertEqual(providers._posix_fallback("codex"), str(npm))

    @unittest.skipIf(os.name == "nt", "POSIX file modes")
    def test_non_executable_file_is_ignored(self):
        plain = self.system / "codex"
        plain.parent.mkdir(parents=True)
        plain.touch()
        plain.chmod(0o644)
        self.assertIsNone(providers._posix_fallback("codex"))

    def test_windows_never_uses_posix_fallback(self):
        self.program(self.system / "codex")
        with patch.object(providers.os, "name", "nt"):
            self.assertIsNone(providers._command("codex"))

    @unittest.skipIf(os.name == "nt", "POSIX npm links")
    def test_npm_link_to_script_runs_with_node(self):
        script = self.base / "lib" / "node_modules" / "@openai" / "codex" / "bin" / "codex.js"
        script.parent.mkdir(parents=True)
        script.write_text("#!/usr/bin/env node\n", encoding="utf-8")
        self.system.mkdir(parents=True)
        link = self.system / "codex"
        link.symlink_to(script)
        script.chmod(0o755)
        self.assertEqual(providers._command("codex"), [str(link)])  # no node anywhere
        node = self.program(self.system / "node")
        self.assertEqual(providers._command("codex"), [str(node), str(link)])

    @unittest.skipIf(os.name == "nt", "POSIX lookup (pathlib cannot fake a POSIX system on Windows)")
    def test_node_from_the_fallback_folders_when_path_is_short(self):
        # Finder-launched Studio: PATH has neither the CLI nor node; node lives in Homebrew.
        cli = self.program(self.home / ".npm-global" / "bin" / "codex")
        with patch.object(providers, "_node_script", return_value=True):
            self.assertEqual(providers._command("codex"), [str(cli)])  # no node anywhere
            node = self.program(self.system / "node")
            self.assertEqual(providers._command("codex"), [str(node.absolute()), str(cli)])
            beside = self.program(cli.parent / "node")
            self.assertEqual(providers._command("codex"), [str(beside), str(cli)])

    def test_node_script_detection(self):
        self.assertTrue(providers._node_script(self.base / "cli.js"))
        self.assertFalse(providers._node_script(self.base / "claude"))


class OcrDiscoveryTests(unittest.TestCase):
    def setUp(self):
        reader._tesseract.cache_clear()
        self.addCleanup(reader._tesseract.cache_clear)
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(reader.shutil, "which", return_value=None))

    def test_homebrew_tesseract_without_path(self):
        brew = BlenderDiscoveryTests.executable(self.base / "homebrew" / "bin" / "tesseract")
        seen = []

        def run(command, data=None):
            seen.append(command)
            return "List of available languages (2):\neng\nosd\n"

        with (
            patch.object(reader, "_WINDOWS", False),
            patch.object(reader, "_POSIX_TESSERACT_DIRS", (str(brew.parent),)),
            patch.object(reader, "_run", side_effect=run),
        ):
            self.assertEqual(reader._tesseract(), (str(brew), "eng"))
        self.assertEqual(seen, [[str(brew), "--list-langs"]])

    def test_no_ocr_engine_degrades_to_no_lines(self):
        import numpy as np

        with (
            patch.object(reader, "_WINDOWS", False),
            patch.object(reader, "_POSIX_TESSERACT_DIRS", (str(self.base / "none"),)),
            patch.object(reader, "_run", side_effect=AssertionError("nothing to start")),
        ):
            self.assertIsNone(reader._tesseract())
            # Windows OCR is skipped without looking for PowerShell.
            self.assertEqual(reader._windows_lines(b"png"), [])
            image = np.full((40, 40, 3), 255, np.uint8)
            self.assertEqual(reader._ocr_lines(image), [])


class PortableSourceTests(unittest.TestCase):
    """File names are case sensitive on Linux; every repository reference must match."""

    def test_tracked_names_do_not_collide_by_case(self):
        skip = {".git", ".venv", "local", ".claude", "__pycache__", "node_modules", "output"}
        names = []
        for folder, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in skip]
            here = Path(folder).relative_to(ROOT)
            names += [(here / n).as_posix() for n in dirs + files]
        lowered = {}
        for name in names:
            lowered.setdefault(name.lower(), []).append(name)
        self.assertEqual([v for v in lowered.values() if len(v) > 1], [])

    def test_web_assets_named_in_studio_exist_with_exact_case(self):
        import re

        web = ROOT / "web"
        on_disk = {p.relative_to(web).as_posix() for p in web.rglob("*") if p.is_file()}
        sources = [ROOT / "planfilm" / "studio.py", *web.glob("*.html"), *web.glob("*.css")]
        pattern = re.compile(r"""["'(/]([A-Za-z0-9_./-]+\.(?:js|css|png|webp|svg|html))\b""")
        missing = []
        for source in sources:
            for name in pattern.findall(source.read_text(encoding="utf-8")):
                name = name.lstrip("./")
                if name.startswith("catalog/") or "/" not in name:
                    if name in on_disk or name.lower() not in {n.lower() for n in on_disk}:
                        continue
                    missing.append((source.name, name))
        self.assertEqual(missing, [])


class OcrStatusTests(unittest.TestCase):
    def setUp(self):
        reader._windows_languages.cache_clear()
        self.addCleanup(reader._windows_languages.cache_clear)

    def test_status_reports_turkish_separately_from_fallback(self):
        for discovered, expected in (
            (None, {"available": False, "turkish": False}),
            (("tesseract", "eng"), {"available": True, "turkish": False}),
            (("tesseract", "tur+eng"), {"available": True, "turkish": True}),
        ):
            with patch.object(reader, "_tesseract", return_value=discovered):
                self.assertEqual(reader.tesseract_status(), expected)

    # (Tesseract found, Windows languages, expected ocr_status). Windows languages:
    # None = Windows did not answer, () = no Windows reader (or not Windows at all).
    TABLE = (
        (("tesseract", "tur+eng"), ("en-US",), {"reader": "tesseract", "turkish": True}),
        (("tesseract", "tur"), None, {"reader": "tesseract", "turkish": True}),
        # This PC: an English-only Tesseract beside Windows with Turkish.
        (("tesseract", "eng"), ("en-US", "tr"), {"reader": "windows", "turkish": True}),
        (("tesseract", "eng"), ("tr-TR",), {"reader": "windows", "turkish": True}),
        (("tesseract", "eng"), ("en-US",), {"reader": "tesseract", "turkish": False}),
        (("tesseract", "eng"), None, {"reader": "tesseract", "turkish": False}),
        (("tesseract", "eng"), (), {"reader": "tesseract", "turkish": False}),
        (None, ("en-US", "tr"), {"reader": "windows", "turkish": True}),
        (None, ("en-US", "de-DE"), {"reader": "windows", "turkish": False}),
        (None, ("tra",), {"reader": "windows", "turkish": False}),
        (None, None, {"reader": "windows", "turkish": None}),
        (None, (), {"reader": "none", "turkish": False}),
    )

    def test_reader_prefers_the_one_that_reads_turkish(self):
        for discovered, languages, expected in self.TABLE:
            with self.subTest(discovered=discovered, languages=languages), \
                    patch.object(reader, "_tesseract", return_value=discovered), \
                    patch.object(reader, "_windows_languages", return_value=languages) as asked:
                self.assertEqual(reader.ocr_status(), expected)
                choice = reader._choose_reader()
                self.assertEqual({"reader": choice[0], "turkish": choice[1]}, expected)
                self.assertEqual(reader._tesseract_reads(), expected["reader"] == "tesseract")
                if discovered and "tur" in discovered[1]:
                    asked.assert_not_called()  # Tesseract with Turkish needs no Windows query

    def test_reading_path_uses_the_chosen_reader(self):
        import numpy as np

        image = np.full((8, 8), 255, dtype=np.uint8)
        tsv = "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext\n"
        tsv += "5\t1\t1\t1\t1\t1\t1\t2\t3\t4\t90\tSalon\n"
        word = [[reader._Word("Oda", 1, 2, 3, 4, 60)]]
        for discovered, languages, from_windows, from_tesseract, expected, calls in (
            # The status says windows: Windows reads first, Tesseract is not run.
            (("tesseract", "eng"), ("en-US", "tr"), word, tsv, "Oda", (1, 0)),
            # Windows reads nothing: the English Tesseract still gets its chance.
            (("tesseract", "eng"), ("en-US", "tr"), [], tsv, "Salon", (1, 1)),
            # The status says tesseract: Tesseract first, Windows only as fallback.
            (("tesseract", "eng"), ("en-US",), word, tsv, "Salon", (0, 1)),
            (("tesseract", "eng"), None, word, "", "Oda", (1, 1)),
            (None, ("en-US", "tr"), word, tsv, "Oda", (1, 0)),
            (None, (), [], tsv, None, (1, 0)),
        ):
            with self.subTest(discovered=discovered, languages=languages, windows=bool(from_windows)), \
                    patch.object(reader, "_tesseract", return_value=discovered), \
                    patch.object(reader, "_windows_languages", return_value=languages), \
                    patch.object(reader, "_windows_lines", return_value=from_windows) as windows, \
                    patch.object(reader, "_run", return_value=from_tesseract) as run:
                lines = reader._ocr_lines(image)
                self.assertEqual(lines[0][0].text if lines else None, expected)
                self.assertEqual((windows.call_count, run.call_count), calls)
                if run.called:
                    self.assertIn(discovered[1], run.call_args.args[0])

    def test_windows_languages_are_listed_without_recognizing_anything(self):
        calls = []

        def run(command, **kwargs):
            calls.append(command)
            return SimpleNamespace(returncode=0, stdout="\ufeffen-US\r\ntr\r\n".encode("utf-8"))

        with patch.object(reader, "_WINDOWS", True), \
                patch.object(reader.shutil, "which", return_value="powershell.exe"), \
                patch.object(reader.subprocess, "run", side_effect=run):
            self.assertEqual(reader._windows_languages(), ("en-US", "tr"))
        self.assertEqual(len(calls), 1)
        self.assertIn("-EncodedCommand", calls[0])
        self.assertIn("AvailableRecognizerLanguages", reader._WINDOWS_LANGUAGES)
        self.assertNotIn("Recognize" + "Async", reader._WINDOWS_LANGUAGES)

    def test_windows_languages_unknown_or_absent(self):
        for which, outcome, expected in (
            (None, None, ()),  # no PowerShell: no Windows reader
            ("powershell.exe", SimpleNamespace(returncode=1, stdout=b""), None),
            ("powershell.exe", OSError("boom"), None),
            ("powershell.exe", reader.subprocess.TimeoutExpired("powershell", 8), None),
        ):
            reader._windows_languages.cache_clear()
            effect = outcome if isinstance(outcome, BaseException) else None
            with self.subTest(which=which, outcome=outcome), \
                    patch.object(reader, "_WINDOWS", True), \
                    patch.object(reader.shutil, "which", return_value=which), \
                    patch.object(reader.subprocess, "run", return_value=outcome, side_effect=effect) as run:
                self.assertEqual(reader._windows_languages(), expected)
                if which is None:
                    run.assert_not_called()

    def test_other_systems_have_no_windows_reader(self):
        with patch.object(reader, "_WINDOWS", False), patch.object(reader.subprocess, "run") as run:
            self.assertEqual(reader._windows_languages(), ())
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
