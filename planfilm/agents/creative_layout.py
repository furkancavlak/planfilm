"""Bounded, validated furniture refinements and plan schematics for model agents.

A model may only nudge or turn existing loose furniture inside its own room. Walls,
rooms, openings, cameras, settings and fixed pieces (stairs, plumbing, counters, cars)
never change. Every move is checked on its own and the whole result is re-checked by
``art_direction.check``; anything doubtful falls back to the unmodified variant.
"""

import copy
import io
import math
import re

from PIL import Image, ImageDraw

from . import art_direction
from .contract import approximate

_UNSAFE = re.compile(r"[\x00-\x1f\x7f<>`​-‏‪-‮⁦-⁩]")
_TAG = re.compile(r"</?[A-Za-z!?][^<>]{0,400}>")


def clean(value, limit):
    """Single-line, capped, markup-free text for model prompts and UI reports.

    Whole tags (``<b>``, ``</script>``, ``<img ...>``) are removed first, then any stray
    angle bracket, backtick, control or bidi character becomes a space.
    """
    if not isinstance(value, str):
        return ""
    text = " ".join(_UNSAFE.sub(" ", _TAG.sub(" ", value)).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


MOVES = 4  # item moves per proposal
STEP = 1.0  # metres an item may travel on each axis
TURNS = (0, 90, 180, 270)
FIXED = frozenset("stairs car sink toilet shower tub counter".split())
DOOR_DEPTH = 0.9  # clear depth kept on both sides of doors and passages
LISTED = 40  # items per variant shown to a model
SIDE = 1600

COLORS = dict(
    living=(238, 226, 205),
    dining=(236, 220, 196),
    kitchen=(214, 228, 214),
    bedroom=(214, 222, 238),
    bath=(208, 232, 236),
    hall=(232, 232, 232),
    terrace=(222, 236, 210),
    study=(230, 220, 236),
    play=(240, 226, 230),
    closet=(226, 222, 214),
    stairs=(220, 220, 220),
)


def _inside(rect, room, eps=1e-6):
    x, y, w, h = rect
    a, b, c, d = room
    return x >= a - eps and y >= b - eps and x + w <= a + c + eps and y + h <= b + d + eps


def _holder(level, item):
    x, y, w, h = item["rect"]
    cx, cy = x + w / 2, y + h / 2
    for room in level["rooms"]:
        a, b, c, d = room["rect"]
        if a <= cx <= a + c and b <= cy <= b + d:
            return room
    return None


def _door_zones(level):
    """Clear rectangles in front of and behind doors and passages on straight walls."""
    zones = []
    for o in level["openings"]:
        if o["kind"] not in ("door", "passage"):
            continue
        x1, y1, x2, y2, _ = level["walls"][o["wall"]]
        length = math.dist((x1, y1), (x2, y2))
        if length < 1e-9:
            continue
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        if min(abs(ux), abs(uy)) > 1e-4:
            continue  # oblique walls carry windows only
        a, b = o["offset"] - o["width"] / 2, o["offset"] + o["width"] / 2
        px, py = x1 + ux * a, y1 + uy * a
        qx, qy = x1 + ux * b, y1 + uy * b
        if abs(uy) < 1e-4:  # horizontal wall
            zones.append([min(px, qx), y1 - DOOR_DEPTH, abs(qx - px), 2 * DOOR_DEPTH])
        else:
            zones.append([x1 - DOOR_DEPTH, min(py, qy), 2 * DOOR_DEPTH, abs(qy - py)])
    return zones


def _rect(item, dx, dy, turn):
    x, y, w, h = item["rect"]
    cx, cy = x + w / 2 + dx, y + h / 2 + dy
    if turn in (90, 270):
        w, h = h, w
    return [round(cx - w / 2, 3), round(cy - h / 2, 3), round(w, 3), round(h, 3)]


def _number(value, limit):
    return type(value) in (int, float) and math.isfinite(value) and abs(value) <= limit


def _move(level, index, dx, dy, turn):
    """Return (rect, problem). ``problem`` is a short Turkish reason or None."""
    item = level["items"][index]
    if item["kind"] in FIXED:
        return None, "sabit eşya taşınamaz"
    room = _holder(level, item)
    if room is None:
        return None, "eşya bir odanın içinde değil"
    rect = _rect(item, dx, dy, turn)
    if not _inside(rect, room["rect"]):
        return None, "eşya odasının dışına taşar"
    if item["kind"] != "rug" and any(
        art_direction._overlap(rect, zone) > 1e-4 for zone in _door_zones(level)
    ):
        return None, "kapı veya geçiş önünü kapatır"
    if item["kind"] in art_direction.SOLID:
        for j, other in enumerate(level["items"]):
            if j != index and other["kind"] in art_direction.SOLID:
                if art_direction._overlap(rect, other["rect"]) > 0.01:
                    return None, "başka büyük bir eşyayla çakışır"
    return rect, None


def apply_moves(plan, moves, baseline, base_walk):
    """Return (plan, applied, dropped). Never mutates ``plan``.

    ``moves`` items are ``{"floor", "item", "dx", "dy", "turn"}``. Invalid moves are
    dropped with a reason; if the result fails the shared safety check, all are dropped.
    """
    if not isinstance(moves, list):
        raise ValueError("Model eşya hamlelerini liste olarak vermedi.")
    out = copy.deepcopy(plan)
    applied, dropped, touched = [], [], set()
    for n, move in enumerate(moves[:MOVES], 1):
        label = f"Hamle {n}"
        if not isinstance(move, dict):
            dropped.append(f"{label}: geçersiz biçim.")
            continue
        fi, ii = move.get("floor"), move.get("item")
        dx, dy, turn = move.get("dx", 0), move.get("dy", 0), move.get("turn", 0)
        if (
            type(fi) is not int
            or type(ii) is not int
            or not 0 <= fi < len(out["floors"])
            or not _number(dx, STEP)
            or not _number(dy, STEP)
            or turn not in TURNS
            or type(turn) is bool
        ):
            dropped.append(
                f"{label}: kat, eşya, yer değiştirme (en fazla {STEP:g} m) veya dönüş geçersiz."
            )
            continue
        level = out["floors"][fi]
        if approximate(level) or not 0 <= ii < len(level["items"]) or ii >= LISTED:
            dropped.append(f"{label}: eşya bulunamadı veya bu katta düzenleme kapalı.")
            continue
        if (fi, ii) in touched:
            dropped.append(f"{label}: aynı eşya ikinci kez taşınamaz.")
            continue
        if not (dx or dy or turn):
            dropped.append(f"{label}: değişiklik yok.")
            continue
        rect, problem = _move(level, ii, dx, dy, turn)
        if problem:
            dropped.append(f"{label}: {problem}.")
            continue
        item = level["items"][ii]
        item["rect"] = rect
        if turn:
            item["rotation"] = (item.get("rotation", 0) + turn) % 360
        touched.add((fi, ii))
        applied.append(
            f"{level['name']} · {item['kind']} #{ii}: "
            f"{dx:+.2f} m, {dy:+.2f} m" + (f", {turn}° dönüş" if turn else "")
        )
    if len(moves) > MOVES:
        dropped.append(f"En fazla {MOVES} hamle uygulanır; {len(moves) - MOVES} hamle yok sayıldı.")
    if not applied:
        return copy.deepcopy(plan), [], dropped
    before, _, _ = art_direction.check(plan, baseline, base_walk)
    after, structural, _ = art_direction.check(out, baseline, base_walk)
    fresh = [line for line in after if line not in before]
    if structural or fresh:
        reason = fresh[0] if fresh else "yapı değişti"
        dropped.append("Hamleler güvenlik denetimini geçmedi (" + reason[:160] + "); seçim korundu.")
        return copy.deepcopy(plan), [], dropped
    return out, applied, dropped


def rooms(plan, limit=40):
    """Compact room list shared by every variant (structure is identical)."""
    out = []
    for fi, level in enumerate(plan["floors"]):
        for room in level["rooms"]:
            if len(out) >= limit:
                return out
            x, y, w, h = room["rect"]
            out.append(
                dict(
                    floor=fi,
                    name=clean(room["name"], 40),
                    role=room["kind"],
                    rect=[round(v, 2) for v in (x, y, w, h)],
                )
            )
    return out


def items(plan, limit=LISTED):
    """Movable-item listing per floor. Indices match ``apply_moves``."""
    out = []
    for fi, level in enumerate(plan["floors"]):
        if approximate(level):
            continue
        for ii, item in enumerate(level["items"][:limit]):
            room = _holder(level, item)
            out.append(
                dict(
                    floor=fi,
                    item=ii,
                    kind=item["kind"],
                    rect=[round(v, 2) for v in item["rect"]],
                    turn=item.get("rotation", 0),
                    room=clean(room["name"], 40) if room else None,
                    fixed=item["kind"] in FIXED,
                )
            )
    return out


def _bounds(level):
    xs, ys = [], []
    for x, y, w, h in (r["rect"] for r in level["rooms"]):
        xs += [x, x + w]
        ys += [y, y + h]
    for x1, y1, x2, y2, _ in level["walls"]:
        xs += [x1, x2]
        ys += [y1, y2]
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def schematic(plan):
    """Top-down PNG: rooms by role, walls, door zones and numbered items. No source data."""
    floors = [(fi, level, _bounds(level)) for fi, level in enumerate(plan["floors"])]
    floors = [f for f in floors if f[2] is not None][:3]
    pad = 24
    if not floors:
        image = Image.new("RGB", (64, 64), "white")
    else:
        total = sum(b[2] - b[0] for _, _, b in floors) or 1.0
        tall = max(b[3] - b[1] for _, _, b in floors) or 1.0
        scale = min((SIDE - pad * (len(floors) + 1)) / total, (SIDE - 2 * pad - 16) / tall, 120)
        width = int(total * scale + pad * (len(floors) + 1))
        height = int(tall * scale + 2 * pad + 16)
        image = Image.new("RGB", (max(64, width), max(64, height)), "white")
        draw = ImageDraw.Draw(image)
        left = pad
        for fi, level, (x0, y0, x1, _) in floors:

            def at(x, y, left=left, x0=x0, y0=y0):
                return left + (x - x0) * scale, pad + 16 + (y - y0) * scale

            draw.text((left, 4), f"Kat {fi}", fill=(0, 0, 0))
            for room in level["rooms"]:
                x, y, w, h = room["rect"]
                fill = COLORS.get(room["kind"], (245, 245, 245))
                draw.rectangle([at(x, y), at(x + w, y + h)], fill=fill, outline=(160, 160, 160))
            for x, y, w, h in _door_zones(level):
                draw.rectangle([at(x, y), at(x + w, y + h)], outline=(220, 60, 60))
            for xa, ya, xb, yb, t in level["walls"]:
                draw.line([at(xa, ya), at(xb, yb)], fill=(0, 0, 0), width=max(1, int(t * scale)))
            if not approximate(level):
                for ii, item in enumerate(level["items"][:LISTED]):
                    x, y, w, h = item["rect"]
                    color = (120, 120, 120) if item["kind"] in FIXED else (30, 90, 200)
                    draw.rectangle([at(x, y), at(x + w, y + h)], outline=color, width=2)
                    draw.text(at(x + 0.05, y + 0.05), str(ii), fill=color)
            left += (x1 - x0) * scale + pad
    stream = io.BytesIO()
    image.save(stream, format="PNG")
    return stream.getvalue()
