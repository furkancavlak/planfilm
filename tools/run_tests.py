"""Run every test file, several at a time: about a minute instead of several.

    python tools/run_tests.py              # all of tests/
    python tools/run_tests.py packs edit   # only the files whose name holds one of these

Each file runs in a Python of its own, so files cannot disturb each other. The output of a
file is shown only when it fails. GitHub runs the tests the same way; one after another they
are ``python -m unittest discover -s tests``.
"""

import argparse
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def files(words=()):
    found = sorted(p.stem for p in (ROOT / "tests").glob("test_*.py"))
    return [name for name in found if not words or any(w in name for w in words)]


def run(name):
    """(name, passed, number of tests, output) of one test file."""
    paths = os.pathsep.join([str(ROOT), str(ROOT / "tests")])
    done = subprocess.run(
        [sys.executable, "-m", "unittest", name], cwd=ROOT, capture_output=True,
        env=dict(os.environ, PYTHONPATH=paths, PYTHONUTF8="1", PYTHONIOENCODING="utf-8"),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    text = (done.stdout + done.stderr).decode("utf-8", "replace")
    count = re.search(r"^Ran (\d+) test", text, re.M)
    return name, done.returncode == 0 and count is not None, int(count[1]) if count else 0, text


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("words", nargs="*", help="part of a file name, e.g. packs")
    parser.add_argument("--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    names, total, failed, started = files(args.words), 0, [], time.monotonic()
    if not names:
        sys.exit("No test file has that name.")
    with ThreadPoolExecutor(args.jobs) as pool:
        for job in as_completed([pool.submit(run, name) for name in names]):
            name, passed, count, text = job.result()
            total += count
            if not passed:
                failed.append(name)
                print(f"--- {name}\n{text}", flush=True)
    print(f"{len(names)} files, {total} tests, {time.monotonic() - started:.0f} s:",
          "FAILED " + ", ".join(sorted(failed)) if failed else "all passed")
    sys.exit(bool(failed))


if __name__ == "__main__":
    main()
