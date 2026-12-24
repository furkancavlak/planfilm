"""Private, workspace-local library of approved plans for exact image uploads."""

import hashlib
import json
import re
import time
from io import BytesIO
from pathlib import Path
from struct import error as StructError

from PIL import Image

from planfilm.agents.contract import number, read_plan, require, validate
from planfilm.engine import write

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


def approval_order(record):
    """Stored approval sequence; legacy records without one rank lowest."""
    order = record.get("approval_order") if isinstance(record, dict) else None
    if isinstance(order, int) and not isinstance(order, bool) and order >= 0:
        return order
    return 0


def _entries(root, key):
    library = Path(root) / "approved-plans"
    for path in library.glob(f"{key}-*.json"):
        try:
            saved_width = int(path.stem.rsplit("-", 1)[1]) / 100
            if path.is_symlink():
                continue
            yield path, saved_width
        except (OSError, ValueError):
            continue


def _load(path, key, saved_width):
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
        plan = record["plan"]
        if record["sha256"] == key and record["width"] == saved_width:
            validate(plan)
            return record
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        pass
    return None


def approved(root, key, width=None):
    """Find the nearest requested width, or the most recently approved width.

    Ranking: width distance, then newest file mtime (legacy behaviour), then the
    stored approval order so records written within one filesystem timestamp
    tick still resolve to the latest approval.
    """
    require(isinstance(key, str) and re.fullmatch(r"[0-9a-f]{64}", key), "Kaynak kimliği geçersiz.")
    if width is not None:
        check_width(width)
    candidates = []
    for path, saved_width in _entries(root, key):
        distance = abs(saved_width - width) if width is not None else 0
        if distance > WIDTH_TOLERANCE:
            continue
        try:
            mtime = path.stat().st_mtime_ns
        except OSError:
            continue
        candidates.append((distance, -mtime, path.name, path, saved_width))
    candidates.sort(key=lambda item: item[:3])
    index = 0
    while index < len(candidates):
        tie = (candidates[index][0], candidates[index][1])
        best = None
        while index < len(candidates) and candidates[index][:2] == tie:
            _, _, _, path, saved_width = candidates[index]
            index += 1
            record = _load(path, key, saved_width)
            if record is None:
                continue
            order = approval_order(record)
            if best is None or order > best[0]:
                best = (order, saved_width, record["plan"])
        if best is not None:
            return {"width": best[1], "plan": best[2]}
    return None


def _next_order(root, key):
    latest = 0
    for path, _ in _entries(root, key):
        try:
            latest = max(latest, approval_order(json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, ValueError, RecursionError):
            continue
    return max(time.time_ns(), latest + 1)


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
    write(
        Path(root) / "approved-plans" / f"{key}-{cents}.json",
        dict(record, approval_order=_next_order(root, key)),
    )
    return summary(record)
