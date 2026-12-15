"""Exercise the actual Windows launcher offline, without starting a browser."""

import os
import shutil
import subprocess
import tempfile
import unittest
import venv
from pathlib import Path


@unittest.skipUnless(os.name == "nt", "start.cmd requires Windows")
class WindowsLauncherTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "Plan Film & demo!"
        self.root.mkdir()
        shutil.copy(Path(__file__).resolve().parents[1] / "start.cmd", self.root)
        shutil.copy(Path(__file__).resolve().parents[1] / "avlu.cmd", self.root)
        self.requirements = self.root / "requirements.txt"
        self.requirements.touch()
        # Keep the Python and pip calls real. Stand in for native packages and Studio.
        for name in ("cv2.py", "numpy.py", "PIL.py"):
            (self.root / name).touch()
        (self.root / "planfilm.py").write_text(
            "import sys\n"
            "from pathlib import Path\n"
            "assert sys.prefix != sys.base_prefix\n"
            "assert Path(sys.prefix).samefile('.venv')\n"
            "demo=['studio', '--workspace', 'local/avlu-studio', '--port', '8858', '--open']\n"
            "assert sys.argv[1:] in (['studio', '--open'], demo)\n"
            "if sys.argv[1:] == demo: print('independent-example')\n"
            "print('studio-started')\n",
            encoding="utf-8",
        )

    def launch(self, path="", launcher="start.cmd"):
        return subprocess.run(
            [os.environ["COMSPEC"], "/d", "/c", launcher],
            cwd=self.root,
            env={**os.environ, "PATH": path, "PIP_NO_INDEX": "1", "PIP_CONFIG_FILE": os.devnull},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=60,
        )

    def test_python_without_launcher_then_changed_requirements(self):
        tools = self.root.parent / "tools"
        venv.EnvBuilder().create(tools)
        result = self.launch(str(tools / "Scripts"))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn(b"studio-started", result.stdout)
        self.assertNotIn(b"independent-example", result.stdout)
        demo = self.launch(launcher="avlu.cmd")
        self.assertEqual(demo.returncode, 0, demo.stdout)
        self.assertIn(b"independent-example", demo.stdout)

        # An old ready marker should not mask missing dependencies on a later run.
        (self.root / ".venv/planfilm-ready").touch()
        self.requirements.write_text("planfilm-missing-fixture==0.0.1\n", encoding="ascii")
        result = self.launch()
        self.assertNotEqual(result.returncode, 0, result.stdout)
        self.assertIn(b"planfilm-missing-fixture", result.stdout)
        self.assertNotIn(b"studio-started", result.stdout)

    def test_missing_python_reports_supported_version(self):
        result = self.launch()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Python 3.11", result.stdout)
        self.assertFalse((self.root / ".venv").exists())
