"""Text encoding across child processes, on any console code page.

GitHub's Windows runners use the cp1252 ANSI code page, which cannot write "ş", "ı",
"İ", "ğ" or "中". Each test here sets a legacy code page on purpose (PYTHONIOENCODING
cp1252, UTF-8 mode off) and sends such characters through a child process, so a child
that writes the code page, or a reader that decodes it, fails on every machine, not
only on the runner.
"""

import ast
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import venv
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import patch

import install

from planfilm.agents.contract import ROOT

NAME = "örnek klasör şıİğ中"
LEGACY = {"PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"}


def legacy_env(**extra):
    env = dict(os.environ, **LEGACY)
    env.update(extra)
    return env


def fake_blender(folder):
    """A file find_blender accepts; running it fails (Windows) or prints a version."""
    folder.mkdir(parents=True)
    if os.name == "nt":
        exe = folder / "blender.exe"
        exe.write_bytes(b"not a program")
    else:
        exe = folder / "blender"
        exe.write_text("#!/bin/sh\necho 'Blender 4.5.18'\n", encoding="utf-8")
        exe.chmod(0o755)
    return exe


class InstallCheckNonAsciiPathTests(unittest.TestCase):
    """install.py --check in a checkout whose path is not ASCII, on a legacy code page."""

    def test_check_reports_the_blender_path_intact(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        root = base / NAME / "planfilm"
        (root / "local").mkdir(parents=True)
        shutil.copy2(ROOT / "install.py", root / "install.py")
        # A real .venv without pip; a .pth lends it this interpreter's packages and the
        # planfilm package, so `python -m planfilm doctor` runs from inside the copy.
        try:
            venv.EnvBuilder(with_pip=False).create(root / ".venv")
        except (OSError, subprocess.CalledProcessError) as error:
            self.skipTest(f"cannot create a venv here: {error}")
        py = install.venv_python(root, os.name)
        site = subprocess.run(
            [str(py), "-c", "import sysconfig; print(sysconfig.get_paths()['purelib'])"],
            capture_output=True, timeout=60, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
        )
        self.assertEqual(site.returncode, 0, site.stderr)
        purelib = Path(site.stdout.decode("utf-8").strip())
        lent = [p for p in sys.path if p.endswith("site-packages")] + [str(ROOT)]
        (purelib / "planfilm-test.pth").write_text("\n".join(lent) + "\n", encoding="utf-8")
        exe = fake_blender(root / "Blender şİğ中")

        result = subprocess.run(
            [sys.executable, "-B", str(root / "install.py"), "--check", "--port", "8872"],
            cwd=str(root), capture_output=True, timeout=300, stdin=subprocess.DEVNULL,
            env=legacy_env(PLANFILM_BLENDER=str(exe)),
        )
        stderr = result.stderr.decode("utf-8", "replace")
        last = result.stdout.strip().splitlines()[-1]
        last.decode("ascii")  # the JSON line is ASCII, whatever the reader's code page
        report = json.loads(last)
        self.assertEqual(result.returncode, 0, stderr)
        self.assertTrue(report["blender"]["found"], report)
        self.assertEqual(report["blender"]["path"], str(exe))
        self.assertIn(NAME, stderr)  # the progress lines on stderr keep the path too


class DoctorJsonTests(unittest.TestCase):
    def test_doctor_line_is_ascii_and_keeps_the_path(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory())) / NAME
        exe = fake_blender(folder)
        for codec in ("cp1252", "ascii"):
            with self.subTest(codec=codec):
                result = subprocess.run(
                    [sys.executable, "-B", "-m", "planfilm", "doctor"],
                    cwd=str(ROOT), capture_output=True, timeout=120, stdin=subprocess.DEVNULL,
                    env=legacy_env(PYTHONIOENCODING=codec, PLANFILM_BLENDER=str(exe)),
                )
                self.assertEqual(result.returncode, 0, result.stderr.decode("utf-8", "replace"))
                line = result.stdout.strip().splitlines()[-1].decode("ascii")
                self.assertEqual(json.loads(line)["blender"], str(exe))

    def test_error_line_survives_an_ascii_stderr(self):
        missing = Path(tempfile.gettempdir()) / (NAME + "-yok.json")
        result = subprocess.run(
            [sys.executable, "-B", "-m", "planfilm", "inspect", str(missing)],
            cwd=str(ROOT), capture_output=True, timeout=120, stdin=subprocess.DEVNULL,
            env=legacy_env(PYTHONIOENCODING="ascii"),
        )
        self.assertEqual(result.returncode, 1)
        error = json.loads(result.stderr.strip().splitlines()[-1].decode("ascii"))["error"]
        self.assertIn(NAME, error)


class QuietLogTests(unittest.TestCase):
    def test_blender_child_writes_utf8_on_a_legacy_code_page(self):
        from planfilm.engine import _blender_run

        script = "print('PlanFilm kare 1')\nprint('Hata: bir şey ı İ ğ 中')\n"
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, LEGACY):
            log = Path(tmp) / "run.log"
            log.write_text("", encoding="utf-8")
            _blender_run([sys.executable, "-c", script], tmp, log, 60)
            self.assertEqual(
                log.read_text(encoding="utf-8").splitlines(),
                ["PlanFilm kare 1", "Hata: bir şey ı İ ğ 中"],
            )

    def test_blender_entry_scripts_set_utf8_streams(self):
        # Blender's Python may ignore PYTHONIOENCODING, so each script Blender runs
        # reconfigures its own streams first thing in main().
        for name in ("blender_scene.py", "blend_tour.py", "editing/blend_join.py"):
            tree = ast.parse((ROOT / "planfilm" / name).read_text(encoding="utf-8"))
            main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main")
            first = ast.unparse(main.body[0])
            self.assertIn("reconfigure(encoding='utf-8', errors='replace')", first, name)


class ExploreEventTests(unittest.TestCase):
    def test_events_json_survives_a_legacy_code_page(self):
        from planfilm.agents.contract import read_plan
        from planfilm.camera.explore import events

        source = ROOT / "examples" / "avlu.json"
        plan = read_plan(source)
        plan["floors"][0]["rooms"][0]["name"] = "Çalışma şıİğ中"
        run = subprocess.run(
            [
                sys.executable,
                "-c",
                "import json,sys; from planfilm.camera import explore; "
                "print(json.dumps(explore.events(json.loads(sys.stdin.buffer.read().decode('utf-8')))))",
            ],
            cwd=ROOT, capture_output=True, check=True, timeout=120,
            input=json.dumps(plan, ensure_ascii=False).encode("utf-8"), env=legacy_env(),
        )
        self.assertEqual(json.loads(run.stdout.decode("ascii")), events(plan))


class StudioMimeTests(unittest.TestCase):
    """Studio's types do not come from the Windows registry (nosniff would refuse them)."""

    def test_types_are_fixed_even_when_the_system_table_is_wrong(self):
        from planfilm.studio.server import make_server

        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("planfilm.studio.server.local_models", return_value=[]))
        self.enterContext(patch("planfilm.studio.server.find_blender", return_value=Path("blender")))
        self.enterContext(patch.object(mimetypes, "guess_type", return_value=("text/plain", None)))
        server = self.enterContext(make_server(folder, 0))
        threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(server.shutdown)
        preview = next(p.name for p in (ROOT / "web" / "catalog").glob("environment-*.webp"))
        for path, expected in (
            ("/catalog/" + preview, "image/webp"),
            ("/flow.js", "text/javascript; charset=utf-8"),
            ("/flow.css", "text/css; charset=utf-8"),
            ("/", "text/html; charset=utf-8"),
        ):
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                conn.request("GET", path)
                reply = conn.getresponse()
                reply.read()
                self.assertEqual((reply.status, reply.getheader("Content-Type")), (200, expected), path)
            finally:
                conn.close()


if __name__ == "__main__":
    unittest.main()
