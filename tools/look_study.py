"""Render the PlanFilm look matrix and measure the saved RGB PNGs."""

import argparse
import html
import json
import struct
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from planfilm.engine import find_blender


MATRIX = {
    "legacy": {},
    **{name: {"floor": "oak", "light": name} for name in ("morning", "day", "golden", "dusk", "night")},
    "walnut-golden": {"floor": "walnut", "light": "golden"},
    "walnut-dusk": {"floor": "walnut", "light": "dusk"},
    "ash-day": {"floor": "ash", "light": "day"},
    "sage-day": {"walls": "sage", "light": "day"},
    "clay-golden": {"walls": "clay", "light": "golden"},
}
KORU_ROWS = ("legacy", "golden", "dusk")


def paeth(left, above, corner):
    estimate = left + above - corner
    return min((left, above, corner), key=lambda value: abs(value - estimate))


def png_rows(path):
    """Decode Blender's 8-bit RGB, non-interlaced output without dependencies."""
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ValueError(f"Invalid PNG: {path}")
    offset = 8
    compressed = []
    while offset < len(data):
        size, kind = struct.unpack_from(">I4s", data, offset)
        chunk = data[offset + 8 : offset + 8 + size]
        if kind == b"IHDR":
            width, height, *format_fields = struct.unpack(">IIBBBBB", chunk)
            if format_fields != [8, 2, 0, 0, 0]:
                raise ValueError(f"Expected 8-bit RGB PNG: {path}")
        elif kind == b"IDAT":
            compressed.append(chunk)
        offset += size + 12
    stride = width * 3
    raw = zlib.decompress(b"".join(compressed))
    rows = []
    above = bytes(stride)
    for offset in range(0, len(raw), stride + 1):
        mode = raw[offset]
        row = bytearray(raw[offset + 1 : offset + 1 + stride])
        if mode:
            for i in range(stride):
                left = row[i - 3] if i >= 3 else 0
                corner = above[i - 3] if i >= 3 else 0
                predictors = (None, left, above[i], (left + above[i]) // 2)
                predictor = predictors[mode] if mode < 4 else paeth(left, above[i], corner)
                row[i] = (row[i] + predictor) & 255
        rows.append(row)
        above = row
    return width, height, rows


def measure(path):
    try:
        from PIL import Image
    except ImportError:
        width, height, rows = png_rows(path)
    else:
        with Image.open(path) as image:
            width, height = image.size
            data = image.convert("RGB").tobytes()
        stride = width * 3
        rows = [data[i : i + stride] for i in range(0, len(data), stride)]

    def averages(region):
        count = len(region) * width * 255
        return [sum(sum(row[channel::3]) for row in region) / count for channel in range(3)]

    def luminance(rgb):
        return sum(a * b for a, b in zip(rgb, (0.2126, 0.7152, 0.0722)))

    rgb = averages(rows)
    return {
        "mean_luminance": luminance(rgb),
        "warmth": rgb[0] / rgb[2] if rgb[2] else None,
        "floor_luminance": luminance(averages(rows[height * 2 // 3 :])),
    }


def render(blender, plan, out, label):
    plan_path = out / f"{label}.json"
    image_path = out / f"{label}.png"
    plan_path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    command = [
        blender, "-b", "--factory-startup", "--python-exit-code", "1",
        "--python", str(ROOT / "planfilm" / "blender_scene.py"), "--",
        "--plan", str(plan_path), "--out", str(image_path), "--floor", "0",
        "--view", "interior", "--width", "768", "--samples", "16", "--cinema",
    ]
    log_path = out / f"{label}.log"
    with log_path.open("wb") as log:
        result = subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    if result.returncode or not image_path.is_file():
        raise RuntimeError(f"Blender failed for {label}. See {log_path}")
    return image_path


FLOOR_PAIRS = {"walnut-golden": "golden", "walnut-dusk": "dusk", "ash-day": "day"}


def floor_pairs(out):
    """Compare two woods on the pixels where the boards themselves differ.

    The lower third of the study frame is mostly rug and sofa. This mask keeps the
    pixels whose luminance changes by more than 0.04 between the two renders, which
    is the visible flooring and its reflections. Needs Pillow and numpy.
    """
    try:
        import numpy as np
        from PIL import Image
    except ImportError:
        return {}

    def lum(path):
        with Image.open(path) as image:
            rgb = np.asarray(image.convert("RGB"), dtype=np.float64) / 255
        return rgb @ np.array([0.2126, 0.7152, 0.0722])

    pairs = {}
    for wood, light in FLOOR_PAIRS.items():
        a, b = out / f"hdr-{light}.png", out / f"hdr-{wood}.png"
        if not (a.is_file() and b.is_file()):
            continue
        oak, other = lum(a), lum(b)
        mask = np.abs(oak - other) > 0.04
        if not mask.any():
            continue
        pairs[f"{wood} vs oak-{light}"] = {
            "board_pixels": float(mask.mean()),
            "oak_boards": float(oak[mask].mean()),
            "other_boards": float(other[mask].mean()),
            "ratio": float(other[mask].mean() / oak[mask].mean()),
        }
    return pairs


def contact_sheet(out, stats, pairs=None):
    cards = []
    for filename, values in stats.items():
        safe = html.escape(filename)
        cards.append(
            f'<figure><a href="{safe}"><img src="{safe}" alt="{safe}"></a>'
            f'<figcaption>{html.escape(Path(filename).stem)}<br>'
            f'Luminance {values["mean_luminance"]:.3f} · '
            f'Warmth {values["warmth"] or 0:.3f} · Floor {values["floor_luminance"]:.3f}'
            '</figcaption></figure>'
        )
    rows = "".join(
        f"<li>{html.escape(name)}: boards {v['other_boards']:.3f} vs oak {v['oak_boards']:.3f} "
        f"(ratio {v['ratio']:.2f}, {v['board_pixels']:.0%} of frame)</li>"
        for name, v in (pairs or {}).items()
    )
    (out / "index.html").write_text(
        '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
        'content="width=device-width, initial-scale=1"><title>PlanFilm look study</title>'
        '<style>body{font:16px system-ui;background:#161616;color:#f2f2f2;margin:1.5rem}'
        'main{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,280px),1fr));gap:1rem}'
        'figure{margin:0}img{width:100%;display:block}figcaption{padding:.5rem 0}</style>'
        '<h1>PlanFilm look study</h1>'
        + (f"<p>Floor boards only (pixels that change between woods):</p><ul>{rows}</ul>" if rows else "")
        + '<main>' + "\n".join(cards) + "</main></html>",
        encoding="utf-8",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    blender = find_blender()
    base = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    base.pop("environment", None)
    base.pop("look", None)
    out = args.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    stats = {}
    for label, look in MATRIX.items():
        plan = dict(base, look=look) if look else base
        image = render(blender, plan, out, f"hdr-{label}")
        stats[image.name] = measure(image)
        if label in KORU_ROWS:
            image = render(blender, dict(plan, environment="koru"), out, f"koru-{label}")
            stats[image.name] = measure(image)
    (out / "stats.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    pairs = floor_pairs(out)
    (out / "floor_pairs.json").write_text(json.dumps(pairs, indent=2) + "\n", encoding="utf-8")
    contact_sheet(out, stats, pairs)


if __name__ == "__main__":
    main()
