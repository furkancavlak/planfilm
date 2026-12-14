"""PlanFilm command line. Each non-interactive command emits one JSON object."""

import argparse
import json
import sys
import webbrowser
from pathlib import Path

from .agents import ROOT, VIEWS, digest, inspect, read_plan, require, trace
from .engine import QUALITIES, TOUR_QUALITIES, find_blender, render, render_tour, write


def cli():
    p = argparse.ArgumentParser(description="PlanFilm · Furkan Cavlak · youtube.com/@furkancavlak")
    sub = p.add_subparsers(dest="command", required=True)
    live = sub.add_parser("studio", help="Yerel düzenleyiciyi başlat")
    live.add_argument("--port", type=int, default=8848)
    live.add_argument("--workspace", type=Path, default=ROOT / "local" / "studio")
    live.add_argument("--open", action="store_true")
    sub.add_parser("doctor", help="Blender ve yerel model kontrolü")
    scan = sub.add_parser("trace", help="PNG/JPEG planı oku")
    scan.add_argument("image", type=Path)
    scan.add_argument(
        "--width", type=float, required=True, help="En geniş katın metre cinsinden eni"
    )
    scan.add_argument("--out", type=Path, required=True)
    tour = sub.add_parser("tour", help="Plandan mimari sunum veya keşif turu üret")
    tour.add_argument("plan", type=Path)
    tour.add_argument("--out", type=Path, required=True)
    tour.add_argument("--quality", choices=TOUR_QUALITIES, default="draft")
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
    for name in ("inspect", "advise", "render", "motion"):
        op = sub.add_parser(name)
        op.add_argument("plan", type=Path)
        if name == "advise":
            op.add_argument("--model", required=True)
            op.add_argument("--image", type=Path)
            op.add_argument("--out", type=Path, required=True)
            op.add_argument("--rounds", type=int, default=2)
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
    a = p.parse_args()
    if a.command == "studio":
        from .studio import make_server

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
        from .studio import local_models

        exe = find_blender()
        return dict(blender=str(exe) if exe else None, models=local_models())
    if a.command == "trace":
        require(
            a.out.suffix.lower() == ".json" and a.image.resolve() != a.out.resolve(),
            "Çıktı için ayrı bir JSON dosyası seçin.",
        )
        plan = trace(a.image, a.width)
        write(a.out, plan)
        return inspect(plan)
    plan = read_plan(a.plan)
    if a.command == "inspect":
        return inspect(plan)
    if a.command == "tour":
        require(
            a.revision is None or digest(plan) == a.revision,
            "Plan değişti. Yeni sürümü kontrol edin.",
        )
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
        from .adviser import propose

        require(
            a.out.suffix.lower() == ".json" and a.out.resolve() != a.plan.resolve(),
            "Öneri için ayrı bir JSON dosyası seçin.",
        )
        proposal = propose(plan, a.image, model=a.model, rounds=a.rounds)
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


if __name__ == "__main__":
    try:
        data = cli()
        if data is not None:
            print(json.dumps(data, ensure_ascii=False, allow_nan=False))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError) as e:
        print(json.dumps({"error": str(e)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)
