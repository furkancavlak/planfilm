"""Shrink a folder of heavy GLB models for a furniture set, several at a time.

    python tools/shrink_models.py list.json out_folder [--shots folder] [--jobs 2]

``list.json`` is a list of {"id", "in", "scale"?, "yaw"?, "triangles"?, "picture"?}. Each model
is written to ``out_folder/<id>.glb`` with the front towards -Y and the same real size; the
measured sizes go to ``out_folder/sizes.json``. The heavy files are only read. With
``--shots`` every model is drawn from close by before and after, for a look side by side.
"""

import argparse
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from planfilm import engine  # noqa: E402

TRIANGLES, PICTURE = 60000, 2048


def run(exe, jobs, folder, number):
    """Shrink one share of the models in one Blender; returns the measured rows."""
    source = Path(folder) / f"jobs-{number}.json"
    source.write_text(json.dumps({"jobs": jobs}), encoding="utf-8")
    done = subprocess.run(
        [str(exe), "--background", "--factory-startup", "--python-exit-code", "1",
         "--python", str(ROOT / "tools/blend_shrink.py"), "--", str(source)],
        capture_output=True, text=True, encoding="utf-8", errors="replace", env=engine.child_env(),
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    rows = [json.loads(line[7:]) for line in done.stdout.splitlines() if line.startswith("SHRUNK ")]
    if done.returncode or len(rows) != len(jobs):
        raise RuntimeError((done.stdout + done.stderr)[-3000:])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("list", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--shots", type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    args = parser.parse_args()
    exe = engine.find_blender()
    if not exe:
        sys.exit("Blender not found.")
    models = json.loads(args.list.read_text(encoding="utf-8"))
    for m in models:
        target = args.out / f"{m['id']}.glb"
        if target.exists() and any(target.samefile(n["in"]) for n in models if Path(n["in"]).exists()):
            sys.exit(f"{target} is one of the heavy files. Choose another output folder.")
    args.out.mkdir(parents=True, exist_ok=True)
    if args.shots:
        args.shots.mkdir(parents=True, exist_ok=True)
    jobs = [
        {"triangles": TRIANGLES, "picture": PICTURE, **m, "out": str((args.out / f"{m['id']}.glb").resolve()),
         "shots": args.shots.resolve().as_posix() if args.shots else None}
        for m in models
    ]
    shares = [jobs[i::args.jobs] for i in range(args.jobs) if jobs[i::args.jobs]]
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(len(shares)) as pool:
        rows = [r for part in pool.map(lambda a: run(exe, a[1], folder, a[0]), enumerate(shares)) for r in part]
    record = args.out / "sizes.json"
    known = json.loads(record.read_text("utf-8")) if record.is_file() else {}
    known.update({r["id"]: r for r in rows})
    record.write_text(json.dumps(known, indent=1), encoding="utf-8")
    print(f"{len(rows)} models: {sum(r['heavy'] for r in rows) / 1e6:.0f} MB -> {sum(r['bytes'] for r in rows) / 1e6:.0f} MB, "
          f"{sum(r['before'] for r in rows) / 1e6:.1f} -> {sum(r['after'] for r in rows) / 1e6:.1f} million triangles")


if __name__ == "__main__":
    main()
