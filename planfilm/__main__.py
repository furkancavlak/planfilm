"""PlanFilm command line."""

import argparse
import json
import os
import sys
import webbrowser
from pathlib import Path

from planfilm.agents.contract import ROOT, VIEWS, digest, inspect, read_plan, require
from planfilm.reader import straight
from planfilm.reader.vision import trace
from .engine import EDIT_QUALITIES, QUALITIES, find_blender, render, render_tour, write
from .film_style import CHOICES as FILM_STYLES


def cli():
    p = argparse.ArgumentParser(description="PlanFilm · Furkan Cavlak · youtube.com/@furkancavlak")
    sub = p.add_subparsers(dest="command", required=True)
    live = sub.add_parser("studio", help="Yerel düzenleyiciyi başlat")
    live.add_argument("--port", type=int, default=8848)
    live.add_argument("--workspace", type=Path, default=ROOT / "local" / "studio")
    live.add_argument("--open", action="store_true")
    # Set by install.py so `--stop` can prove from the command line which Studio it started.
    live.add_argument("--instance", default="", help=argparse.SUPPRESS)
    sub.add_parser("doctor", help="Blender ve yerel model kontrolü")
    scan = sub.add_parser("trace", help="PNG/JPEG planı oku")
    scan.add_argument("image", type=Path)
    scan.add_argument(
        "--width", type=float, required=True, help="En geniş katın metre cinsinden eni"
    )
    scan.add_argument("--out", type=Path, required=True)
    osm = sub.add_parser("osm", help="Çevreyi yerel bir harita dosyasından al")
    osm.add_argument("plan", type=Path)
    osm.add_argument("map", type=Path)
    osm.add_argument("--at", type=float, nargs=2, metavar=("X", "Y"), default=(0, 0))
    osm.add_argument("--turn", type=float, default=0)
    osm.add_argument("--out", type=Path, required=True)
    tour = sub.add_parser("tour", help="Plandan mimari sunum veya keşif turu üret")
    tour.add_argument("plan", type=Path)
    tour.add_argument("--out", type=Path, required=True)
    tour.add_argument("--quality", choices=EDIT_QUALITIES, default="draft",
                      help="draft veya final; kurgu filminde ayrıca 360p, 720p, 1080p ve 4k")
    tour.add_argument("--revision", help="Yalnızca gözden geçirilen SHA-256 sürümünü üret")
    mode = tour.add_mutually_exclusive_group()
    mode.add_argument("--exterior", action="store_true", help="Bitmiş evin çevresinde 5 sn çekim")
    mode.add_argument("--showcase", action="store_true", help="Plandan salona 25 sn sunum turu")
    mode.add_argument(
        "--explore", action="store_true", help="Bahçe, teraslar ve katlar arasında keşif turu"
    )
    mode.add_argument(
        "--walk", action="store_true", help="Plandan binaya ve odalara kesintisiz yürüyüş"
    )
    mode.add_argument(
        "--edit", action="store_true", help="Kurgu filmi: ayrı çekimler, düz kesmelerle"
    )
    tour.add_argument(
        "--film",
        choices=FILM_STYLES,
        help="Kurgu filmi: tasev taş evi hazır seçer, sade eski görünümü verir",
    )
    tour.add_argument("--work", type=Path, help="Kurgu filmi: çekim karelerinin klasörü")
    tour.add_argument(
        "--setup",
        type=int,
        action="append",
        help="Kurgu filmi: yalnız bu çekimi yeniden çiz (tekrarlanabilir, --work gerekir)",
    )
    for name in ("inspect", "advise", "render", "motion"):
        op = sub.add_parser(name)
        op.add_argument("plan", type=Path)
        if name == "advise":
            op.add_argument("--json", action="store_true", help="Yerel öneri raporunu JSON olarak göster")
            op.add_argument("--model")
            op.add_argument("--image", type=Path)
            op.add_argument("--out", type=Path)
            op.add_argument("--rounds", type=int)
        elif name in ("render", "motion"):
            if name == "motion":
                op.add_argument(
                    "--assembly", action="store_true", help="İzometrik kurulum animasyonu"
                )
            op.add_argument("--floor", type=int, default=0)
            op.add_argument(
                "--view", choices=VIEWS if name == "render" else ("iso", "interior"), default="iso"
            )
            op.add_argument(
                "--quality",
                choices=QUALITIES,
                default="draft",
                help="cinema yalnızca --view interior ile kullanılır",
            )
            op.add_argument("--out", type=Path, default=ROOT / "local" / "renders")
            op.add_argument("--revision", help="Yalnızca gözden geçirilen SHA-256 sürümünü üret")
    from planfilm.agents import providers

    direct = sub.add_parser("direct", help="Model ile bir Blender taslağını yönet ve incele")
    direct.add_argument("plan", type=Path)
    direct.add_argument("--prompt", required=True)
    direct.add_argument("--provider", choices=providers.MODELS, default="claude")
    direct.add_argument("--source", type=Path)
    direct.add_argument("--out", type=Path, default=ROOT / "local" / "direct")
    direct.add_argument("--rounds", type=int, choices=range(3), default=2)
    from planfilm.landscape.environments import ENVIRONMENTS
    from planfilm.furniture.furnishings import FURNISHINGS

    direct.add_argument("--furnishing", choices=FURNISHINGS)
    direct.add_argument("--environment", choices=ENVIRONMENTS)
    direct.add_argument("--quality", choices=("draft", "final", "cinema"), default="cinema")
    from planfilm.agents.brief import CLIPS, STILLS, TOURS

    direct.add_argument("--kind", choices=sorted(TOURS | CLIPS | STILLS))
    a = p.parse_args()
    if a.command == "studio":
        from planfilm.studio.server import make_server

        if a.instance:
            os.environ["PLANFILM_INSTANCE"] = a.instance
        with make_server(a.workspace, a.port) as s:
            url = f"http://127.0.0.1:{s.server_port}/"
            print(f"PlanFilm · Furkan Cavlak · {url}", flush=True)
            if a.open:
                webbrowser.open(url)
            try:
                s.serve_forever()
            except KeyboardInterrupt:
                pass
        return
    if a.command == "doctor":
        from planfilm.reader.room_reader import ocr_status, tesseract_status
        from planfilm.studio.server import local_models

        exe = find_blender()
        return dict(blender=str(exe) if exe else None, models=local_models(), tesseract=tesseract_status(), ocr=ocr_status())
    if a.command == "trace":
        require(
            a.out.suffix.lower() == ".json" and a.image.resolve() != a.out.resolve(),
            "Çıktı için ayrı bir JSON dosyası seçin.",
        )
        raw = a.image.read_bytes() if a.image.is_file() else b""
        better = straight.photo(raw)
        source = a.image
        if better is not raw:  # the plan's places belong to the straightened picture
            source = a.out.with_name(a.out.stem + "-duz.png")
            require(source.resolve() != a.image.resolve(), "Çıktı için başka bir ad seçin.")
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_bytes(better)
        plan = trace(source, a.width)
        write(a.out, plan)
        return inspect(plan) if source is a.image else dict(inspect(plan), straightened=str(source))
    plan = read_plan(a.plan)
    if a.command == "osm":
        from planfilm.agents.contract import validate
        from planfilm.landscape import osm_file, osm_place

        require(a.out.suffix.lower() == ".json" and a.out.resolve() not in (a.plan.resolve(), a.map.resolve()),
                "Çıktı için ayrı bir JSON dosyası seçin.")
        try:
            with a.map.open("rb") as stream:
                data = osm_file.read(stream.read(osm_file.LIMIT + 1))
        except OSError:
            raise ValueError(osm_file.BROKEN) from None
        site = plan.get("site", {})
        result = osm_place.place(data, site.get("plot"), a.at, a.turn)
        near = result["around"]
        if "view" in site.get("around", {}):
            near["view"] = site["around"]["view"]
        site["around"] = near
        validate(plan)
        write(a.out, plan)
        return dict(houses=len(near["houses"]), roads=len(near["roads"]), omitted=result["omitted"])
    if a.command == "inspect":
        return inspect(plan)
    if a.command == "direct":
        import base64
        from threading import Event

        from planfilm.agents.director import film_frames, run

        providers.validate(a.provider)
        inputs = {a.plan.resolve()}
        if a.source is not None:
            inputs.add(a.source.resolve())
        targets = ["plan.json", "report.json", "round-1.png", "round-2.png", "round-3.png"]
        require(
            all((a.out / name).resolve() not in inputs for name in targets),
            "Çıktı klasörü kaynak planın veya çizimin üzerine yazmamalı.",
        )
        options = {
            key: getattr(a, key) for key in ("furnishing", "environment", "quality", "kind")
            if getattr(a, key) is not None
        }
        source = a.source.read_bytes() if a.source is not None else None
        a.out.mkdir(parents=True, exist_ok=True)

        exe = find_blender()
        decided = {"kind": a.kind}
        renders = []  # every film-frame set, in call order

        def frames(candidate):
            shot = sampler(candidate)
            renders.append(shot)
            return shot

        sampler = film_frames(exe, a.out, lambda: decided["kind"], a.quality)

        def save(row):  # Each round's frame is written as soon as that round is finished.
            if row["n"] == 1:
                decided["kind"] = row.get("output")
            if row.get("image"):
                frame = a.out / f"round-{row['n']}.png"
                frame.write_bytes(base64.b64decode(row["image"].split(",", 1)[1]))
            if row["stage"] == "film":
                looked = renders[-2] if row.get("final") and len(renders) > 1 else renders[-1]
                sets = [(f"film-{row['n']}", looked)]
                if row.get("final"):
                    sets.append((f"film-{row['n']}-final", renders[-1]))
                    sheet = row["final"]["image"].split(",", 1)[1]
                    (a.out / f"round-{row['n']}-final.png").write_bytes(base64.b64decode(sheet))
                for prefix, shot in sets:
                    for index, entry in enumerate(shot, 1):
                        (a.out / f"{prefix}-{index}.png").write_bytes(entry["png"])

        result = run(
            a.provider, plan, a.prompt, options, source, exe, a.out, Event(),
            lambda stage: print(f"· {stage}", file=sys.stderr, flush=True),
            rounds=a.rounds, on_round=save, frames=frames,
        )
        for row in result["rounds"]:
            row.pop("image", None)
            if isinstance(row.get("final"), dict):
                row["final"].pop("image", None)
        write(a.out / "plan.json", result["plan"])
        write(a.out / "report.json", result)
        print(result["summary"])
        return
    if a.command == "tour":
        require(
            a.revision is None or digest(plan) == a.revision,
            "Plan değişti. Yeni sürümü kontrol edin.",
        )
        if a.film:
            from . import film_style

            require(a.edit, "--film yalnız --edit ile kullanılır.")
            plan = film_style.apply(plan, a.film)
        if a.edit or a.work or a.setup:
            from .engine import render_edit

            require(a.edit, "--work ve --setup yalnız --edit ile kullanılır.")
            require(not a.setup or a.work, "Tek çekimi yeniden çizmek için --work verin.")
            return render_edit(plan, a.out, a.quality, work=a.work, setups=a.setup)
        return render_tour(
            plan,
            a.out,
            a.quality,
            exterior=a.exterior,
            showcase=a.showcase,
            explore=a.explore,
            walk=a.walk,
        )
    if a.command == "advise":
        if all(v is None for v in (a.model, a.out, a.image, a.rounds)):
            from planfilm.agents import scheme

            report = scheme.report(plan)
            if a.json:
                return report
            print(scheme.describe(report))
            return
        require(
            a.model and a.out and not a.json,
            "Model önerisi için --model ve --out birlikte gerekir. --json yalnız yerel rapor içindir.",
        )
        from planfilm.agents.adviser import propose

        require(
            a.out.suffix.lower() == ".json" and a.out.resolve() != a.plan.resolve(),
            "Öneri için ayrı bir JSON dosyası seçin.",
        )
        proposal = propose(plan, a.image, model=a.model, rounds=2 if a.rounds is None else a.rounds)
        write(a.out, proposal)
        return dict(parent=digest(plan), proposal=inspect(proposal))
    require(not a.revision or digest(plan) == a.revision, "Plan değişti. Yeni sürümü kontrol edin.")
    return render(
        plan,
        a.out,
        a.floor,
        a.view,
        a.quality,
        movie=a.command == "motion",
        assembly=getattr(a, "assembly", False),
    )


def utf8_streams():
    """Pipes get UTF-8 whatever the code page (cp1252 on GitHub's Windows runners), and
    a character the stream still cannot carry is replaced instead of raising."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


if __name__ == "__main__":
    utf8_streams()
    try:
        data = cli()
        if data is not None:
            # ASCII JSON: a path such as "örnek klasör" survives any reader's decoding.
            print(json.dumps(data, allow_nan=False))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)
