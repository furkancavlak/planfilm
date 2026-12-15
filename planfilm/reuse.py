"""Private, workspace-local library of approved plans for exact image uploads."""

import hashlib
import json
import re
from io import BytesIO
from pathlib import Path
from struct import error as StructError

from PIL import Image

from .agents import number, read_plan, require, validate
from .engine import write

IMAGE_LIMIT = 24 * 1024**2
WIDTH_TOLERANCE = 0.010000001


def check_width(width):
    require(number(width, 1, 100), "Plan genişliği 1 ile 100 metre arasında olmalı.")
    return width


def plan_width(plan):
    widths = [
        level["source_box"][2] / level["px_per_m"]
        for level in plan["floors"]
        if "source_box" in level and level["source_box"][2] > 0
    ]
    require(widths, "Kaynak planın ölçeği eksik. Çizimi genişliğiyle yeniden yükleyin.")
    return check_width(round(max(widths), 2))


def source_key(raw):
    require(isinstance(raw, bytes) and 0 < len(raw) <= IMAGE_LIMIT, "Dosya boyutunu kontrol edin.")
    return hashlib.sha256(raw).hexdigest()


def image_suffix(raw):
    try:
        with Image.open(BytesIO(raw), formats=("PNG", "JPEG")) as image:
            require(
                image.width * image.height <= 40_000_000,
                "Görsel en fazla 40 milyon piksel olabilir.",
            )
            suffix = ".png" if image.format == "PNG" else ".jpg"
            image.verify()
            return suffix
    except (OSError, SyntaxError, EOFError, StructError, Image.DecompressionBombError) as error:
        raise ValueError("Geçerli bir PNG veya JPEG seçin.") from error


def approved(root, key, width=None):
    """Find the nearest requested width, or the most recently approved width."""
    require(isinstance(key, str) and re.fullmatch(r"[0-9a-f]{64}", key), "Kaynak kimliği geçersiz.")
    if width is not None:
        check_width(width)
    library = Path(root) / "approved-plans"
    candidates = []
    for path in library.glob(f"{key}-*.json"):
        try:
            saved_width = int(path.stem.rsplit("-", 1)[1]) / 100
            distance = abs(saved_width - width) if width is not None else 0
            if distance > WIDTH_TOLERANCE or path.is_symlink():
                continue
            candidates.append((distance, -path.stat().st_mtime_ns, path, saved_width))
        except (OSError, ValueError):
            continue
    for _, _, path, saved_width in sorted(candidates):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            plan = record["plan"]
            if record["sha256"] == key and record["width"] == saved_width:
                validate(plan)
                return {"width": saved_width, "plan": plan}
        except (OSError, ValueError, TypeError, KeyError, RecursionError):
            continue
    return None


def summary(record):
    if record is None:
        return {"found": False}
    return {"found": True, "width": record["width"], "name": record["plan"]["name"]}


def register(root, source, plan, width=None):
    """Remember a saved plan or standalone plan JSON using the exact source bytes."""
    if not isinstance(plan, dict):
        plan = read_plan(plan)
    validate(plan)
    cents = round((plan_width(plan) if width is None else check_width(width)) * 100)
    with Path(source).open("rb") as stream:
        raw = stream.read(IMAGE_LIMIT + 1)
    key = source_key(raw)
    image_suffix(raw)
    record = {"width": cents / 100, "sha256": key, "plan": plan}
    write(Path(root) / "approved-plans" / f"{key}-{cents}.json", record)
    return summary(record)
