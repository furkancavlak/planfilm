"""Sample the real camera track without saving a project or publishing an output."""

import base64
import subprocess
import tempfile
from pathlib import Path

from .agents import ROOT, require
from .brief import CLIPS, TOURS
from .engine import write
from .walk import JOIN


def samples(settings):
    kind = settings["kind"]
    end = settings["frames"]
    if kind == "walk":
        return [155, 362, round(JOIN + 0.55 * (end - JOIN))]
    if kind == "showcase":
        return [92, 332, 530]
    if end:
        return [round(end * f) for f in (0.17, 0.52, 0.86)]
    return []


def render(exe, root, result):
    settings = result["settings"]
    kind = settings["kind"]
    frames = samples(settings)
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp)
        source = folder / "plan.json"
        target = folder / "draft.png"
        write(source, result["plan"])
        script = "blend_tour.py" if kind in TOURS else "blender_scene.py"
        args = [
            str(exe),
            "--background",
            "--quiet",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            str(ROOT / "planfilm" / script),
            "--",
            "--plan",
            str(source),
            "--out",
            str(target),
            "--width",
            "768",
            "--samples",
            "5",
        ]
        if kind in TOURS:
            if kind != "tour":
                args.append("--" + kind)
        else:
            args.extend(["--view", settings["view"], "--floor", str(settings["floor"])])
            if settings["quality"] == "cinema":
                args.append("--cinema")
            if kind in CLIPS:
                args.extend(["--motion", str(target.with_suffix(".mp4"))])
                if kind == "assembly":
                    args.append("--assembly")
        if frames:
            args.extend(["--frames", ",".join(map(str, frames))])
        try:
            proc = subprocess.run(
                args,
                cwd=tmp,
                timeout=300,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Taslak kareler 5 dakikada hazırlanamadı.") from exc
        require(proc.returncode == 0, "Blender taslak kareleri oluşturamadı.")
        images = []
        for n in frames or [None]:
            file = target if n is None else target.with_suffix(f".{n:03}.png")
            require(file.is_file() and file.stat().st_size > 100, "Taslak kare eksik.")
            images.append(
                dict(
                    frame=n,
                    src="data:image/png;base64,"
                    + base64.b64encode(file.read_bytes()).decode("ascii"),
                )
            )
        return {"images": images}
