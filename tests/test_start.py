"""Exercise the real Windows launchers offline, with a stand-in install.py.

start.cmd only finds Python 3.11+ and hands over to install.py, so the test keeps
the interpreter real (a throwaway venv on PATH) and records what install.py got.
"""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
import venv
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
FAKE_INSTALL = (
    "import json, os, sys\n"
    "from pathlib import Path\n"
    "sys.stdout.reconfigure(encoding='utf-8', errors='replace')  # as the real install.py does\n"
    "Path('argv.json').write_text(json.dumps({'argv': sys.argv[1:], 'pythonpath': os.environ.get('PYTHONPATH')}))\n"
    "print('fake-install ' + ' '.join(sys.argv[1:]))\n"
    "sys.exit(int(os.environ.get('FAKE_EXIT', '0')))\n"
)


@unittest.skipUnless(os.name == "nt", "start.cmd requires Windows")
class WindowsLauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.tools = Path(cls.tmp.name).resolve() / "tools"
        venv.EnvBuilder().create(cls.tools)  # a real Python 3.11+ reachable only as python.exe

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "Plan Film & demo!"
        self.root.mkdir()
        for name in ("start.cmd", "avlu.cmd", "setup-mcp.cmd"):
            shutil.copy(REPO / name, self.root)
        (self.root / "install.py").write_text(FAKE_INSTALL, encoding="utf-8")

    def launch(self, launcher="start.cmd", *args, path=None, **env):
        full = {**os.environ, "PATH": str(self.tools / "Scripts") if path is None else path,
                "NoDefaultCurrentDirectoryInExePath": "1", **env}
        full.pop("FAKE_EXIT", None)
        full.update(env)
        return subprocess.run(
            [os.environ["COMSPEC"], "/d", "/c", ".\\" + launcher, *args],
            cwd=self.root, env=full, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=120,
        )

    def received(self):
        return json.loads((self.root / "argv.json").read_text(encoding="utf-8"))

    def test_double_click_runs_installer_in_human_mode(self):
        result = self.launch(PYTHONPATH="C:\\elsewhere")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.received(), {"argv": ["--ask", "--foreground"], "pythonpath": None})
        self.assertNotIn(b"tamamlanamadi", result.stdout)

    def test_extra_arguments_pass_through(self):
        result = self.launch("start.cmd", "--port", "8871", "--no-open")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.received()["argv"], ["--ask", "--foreground", "--port", "8871", "--no-open"])

    def test_avlu_launcher_opens_the_example_workspace(self):
        result = self.launch("avlu.cmd")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.received()["argv"],
                         ["--ask", "--foreground", "--workspace", "local/avlu-studio", "--port", "8858"])

    def test_setup_mcp_launcher_installs_without_starting(self):
        result = self.launch("setup-mcp.cmd")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.received()["argv"], ["--mcp", "--no-start"])

    def test_launcher_switch_is_consumed_and_the_rest_passes_through(self):
        result = self.launch("start.cmd", "--avlu", "--no-open", "--port", "8871", "--workspace", "C:\\a b\\ç")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.received()["argv"],
                         ["--ask", "--foreground", "--workspace", "local/avlu-studio", "--port", "8858",
                          "--no-open", "--port", "8871", "--workspace", "C:\\a b\\ç"])

    def test_helper_launchers_forward_their_own_arguments(self):
        result = self.launch("avlu.cmd", "--no-open", "--no-start")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.received()["argv"][-2:], ["--no-open", "--no-start"])
        result = self.launch("setup-mcp.cmd", "--materials")
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.received()["argv"], ["--mcp", "--no-start", "--materials"])

    def test_failure_keeps_exit_code_and_explains(self):
        result = self.launch(FAKE_EXIT="4")
        self.assertEqual(result.returncode, 4, result.stdout)
        self.assertIn(b"PlanFilm tamamlanamadi (cikis kodu 4)", result.stdout)

    def test_missing_python_reports_supported_version(self):
        result = self.launch(path="")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"Python 3.11", result.stdout)
        self.assertIn(b"https://www.python.org/downloads/windows/", result.stdout)
        self.assertFalse((self.root / "argv.json").exists())
        self.assertFalse((self.root / ".venv").exists())


if __name__ == "__main__":
    unittest.main()
