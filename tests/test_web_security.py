"""The web UI's own checks, run in Node: the shared URL validator (web/plan.js mediaURL,
pngData) and draw() on a hostile plan. The script is tests/web_security.mjs."""

import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")


@unittest.skipUnless(NODE, "node is not on PATH; the web checks need Node.js (CI runners have it)")
class WebSecurityTests(unittest.TestCase):
    def test_url_validator_and_draw_on_a_hostile_plan(self):
        # Paths go as arguments and the script reads them as UTF-8: no code page is involved.
        run = subprocess.run(
            [NODE, str(ROOT / "tests" / "web_security.mjs"), str(ROOT / "web" / "plan.js"),
             str(ROOT / "examples" / "avlu.json")],
            capture_output=True, timeout=120, cwd=ROOT,
        )
        out = run.stdout.decode("utf-8", "replace")
        # A failure prints the module as a data: URL in the stack; keep only the readable lines.
        err = "\n".join(
            line for line in run.stderr.decode("utf-8", "replace").splitlines()
            if "base64," not in line
        )[-4000:]
        self.assertEqual(run.returncode, 0, err)
        self.assertEqual(out.strip(), "ok", err)


if __name__ == "__main__":
    unittest.main()
