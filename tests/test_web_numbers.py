"""Metres typed with a comma ("17,20") work in every browser language."""

import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


class WebNumberTests(unittest.TestCase):
    @unittest.skipUnless(NODE, "node is not on PATH; the web checks need Node.js (CI runners have it)")
    def test_typed_metres(self):
        run = subprocess.run(
            [NODE, str(ROOT / "tests" / "web_numbers.mjs"), str(ROOT / "web" / "plan.js")],
            capture_output=True, timeout=120, cwd=ROOT,
        )
        err = "\n".join(
            line for line in run.stderr.decode("utf-8", "replace").splitlines()
            if "base64," not in line
        )[-4000:]
        self.assertEqual(run.returncode, 0, err)
        self.assertEqual(run.stdout.decode("utf-8", "replace").strip(), "ok", err)

    def test_no_number_inputs(self):
        # An English browser drops the comma in a type="number" field: 17,20 became 1720.
        for path in sorted((ROOT / "web").glob("*.*")):
            if path.suffix in (".html", ".js"):
                text = re.sub(r"(?m)^\s*//.*$", "", path.read_text(encoding="utf-8"))
                found = re.search(r'<input[^>]*type="(number|\$\{)|valueAsNumber', text)
                self.assertIsNone(found, path.name)


if __name__ == "__main__":
    unittest.main()
