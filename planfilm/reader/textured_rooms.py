"""Find small printed room titles on wood, tile or rendered (textured) plans.

Rendered sale drawings print 4-8 px capitals over photographic floor finishes.
Whole-sheet OCR then sees grain, plank seams and furniture before letters.
This pass:

1. resamples the floor to a common physical scale (about 150 px per metre),
2. keeps only thin dark strokes relative to the local finish (black-hat),
3. removes long straight seams, then finds compact rows of letter-sized marks
   at a few contrast levels,
4. re-renders only those rows at a cap height Tesseract reads well, and reads
   them in at most ``CALLS`` batched OCR calls.

It never decides a room kind by itself: words are returned in source pixels
for the caller's ordinary vocabulary and strictness rules. The only local
vocabulary is ``LOCAL_TITLES`` (Turkish words that are room names only on
rendered residential drawings), accepted solely as an isolated, confident
word.
"""

import re
import unicodedata
from collections import defaultdict, namedtuple
from math import ceil

import cv2
import numpy as np

Word = namedtuple("Word", "text x y w h confidence")
_Row = namedtuple("_Row", "x0 y0 x1 y1 height uniform count")

# Working resolution and limits. Every bound keeps the pass cheap.
_UNIT = 150.0
_MAX_ZOOM = 6.0
_MAX_SIDE = 3200
_PEN_M = 0.2
_LEVELS = (45, 30, 65, 95)
_MAX_MARKS = 6000
_MAX_ROWS = 180
_CAP = 34
SHEET_SIDE = 2400
_GUTTER = 40
CALLS = 2

# "Sofa" is the central hall of a Turkish home. It is a furniture word in
# English, so it is accepted only here, alone on its row and read confidently.
LOCAL_TITLES = {"sofa": ("hall", "Sofa")}
_LOCAL_CONFIDENCE = 60


def applies(image):
    """True for drawings whose floors are mostly mid-tone finishes rather than paper."""
    if image is None or getattr(image, "ndim", 0) != 2 or image.size == 0:
        return False
    return float(np.mean((image > 100) & (image < 240))) >= 0.25


def _stroke_field(image, ppm):
    """Return dark-stroke strength at a normalized scale, the zoom and px per metre."""
    zoom = max(1.0, min(_MAX_ZOOM, _UNIT / ppm, _MAX_SIDE / max(image.shape)))
    if zoom > 1.01:
        big = cv2.resize(image, None, fx=zoom, fy=zoom, interpolation=cv2.INTER_CUBIC)
    else:
        zoom = 1.0
        big = image
    unit = ppm * zoom
    pen = max(5, round(_PEN_M * unit)) | 1
    # A rectangular pen is separable, so the closing stays fast on large sheets.
    field = cv2.morphologyEx(big, cv2.MORPH_BLACKHAT, np.ones((pen, pen), np.uint8))
    return field, zoom, unit


def _rows(field, unit, level):
    """Yield rows of letter-sized marks whose strokes reach this contrast level."""
    mask = (field >= level).astype(np.uint8)
    span = max(15, round(0.5 * unit))
    seams = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((1, span), np.uint8))
    seams |= cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((span, 1), np.uint8))
    mask[seams.astype(bool)] = 0
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if count <= 1:
        return
    stats = stats[1:].astype(float)
    xs, ys, ws, hs, area = stats.T
    low, high = max(9.0, 0.07 * unit), 0.4 * unit
    keep = (hs >= low) & (hs <= high) & (ws <= 2.5 * unit) & (area >= 0.08 * hs * hs)
    # Solid dark blocks (chairs, wall stubs) are not letters; a thin bar like "I" is.
    keep &= ~((ws >= 0.6 * hs) & (area > 0.82 * ws * hs))
    index = np.flatnonzero(keep)
    if not len(index) or len(index) > _MAX_MARKS:
        return
    order = index[np.argsort(xs[index], kind="stable")]
    xs, ys, ws, hs = xs[order], ys[order], ws[order], hs[order]
    right, bottom = xs + ws, ys + hs
    n = len(order)
    parent = list(range(n))

    def find(k):
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    for a in range(n):
        end = int(np.searchsorted(xs, right[a] + 1.1 * hs[a], side="right"))
        if end <= a + 1:
            continue
        b = np.arange(a + 1, end)
        overlap = np.minimum(bottom[a], bottom[b]) - np.maximum(ys[a], ys[b])
        small, large = np.minimum(hs[a], hs[b]), np.maximum(hs[a], hs[b])
        for j in b[(overlap >= 0.55 * small) & (large <= 2.0 * small)]:
            parent[find(int(j))] = find(a)
    groups = defaultdict(list)
    for k in range(n):
        groups[find(k)].append(k)
    for members in groups.values():
        members = np.asarray(members)
        heights = hs[members]
        height = float(np.median(heights))
        x0, y0 = float(xs[members].min()), float(ys[members].min())
        x1, y1 = float(right[members].max()), float(bottom[members].max())
        width = x1 - x0
        if len(members) == 1 and width < 1.8 * height:
            continue
        if (
            len(members) > 48
            or width < 1.3 * height
            or width > min(6 * unit, 40 * height)
            or y1 - y0 > 1.8 * height
        ):
            continue
        uniform = float(np.mean((heights >= 0.7 * height) & (heights <= 1.35 * height)))
        yield _Row(x0, y0, x1, y1, height, uniform, len(members))


def _iou(rows, kept):
    """Intersection over union of every row against every kept row."""
    a = np.array([r[:4] for r in rows], float)[:, None, :]
    b = np.array([r[:4] for r in kept], float)[None, :, :]
    w = np.clip(np.minimum(a[..., 2], b[..., 2]) - np.maximum(a[..., 0], b[..., 0]), 0, None)
    h = np.clip(np.minimum(a[..., 3], b[..., 3]) - np.maximum(a[..., 1], b[..., 1]), 0, None)
    inter = w * h
    area_a = (a[..., 2] - a[..., 0]) * (a[..., 3] - a[..., 1])
    area_b = (b[..., 2] - b[..., 0]) * (b[..., 3] - b[..., 1])
    return inter / np.maximum(area_a + area_b - inter, 1e-6)


def _candidates(field, unit):
    found = []
    for level in _LEVELS:
        rows = list(_rows(field, unit, level))
        if found and rows:
            rows = [r for r, same in zip(rows, (_iou(rows, found) > 0.5).any(axis=1)) if not same]
        found.extend(rows)
    # Rows of evenly sized marks first; a texture row is rarely uniform.
    found.sort(key=lambda r: (r.uniform < 0.6, -min(r.count, 16), r.y0, r.x0))
    return found[:_MAX_ROWS]


def _render(field, row, zoom):
    """Return a black-on-white tile of one row and its mapping back to source pixels."""
    height, width = field.shape
    a = max(0, int(row.x0 - 0.6 * row.height))
    b = max(0, int(row.y0 - 0.4 * row.height))
    c = min(width, int(ceil(row.x1 + 0.6 * row.height)))
    d = min(height, int(ceil(row.y1 + 0.4 * row.height)))
    if c - a < 4 or d - b < 4:
        return None
    crop = field[b:d, a:c].astype(np.float32)
    level = float(np.percentile(crop, 95))
    if level < 1:
        return None
    # Weak grain below a third of the row's own stroke strength becomes paper.
    ink = np.clip((crop - 0.35 * level) / (0.6 * level), 0, 1)
    tile = (255 * (1 - ink)).astype(np.uint8)
    scale = min(3.0, max(0.5, _CAP / row.height), (SHEET_SIDE - 2 * _GUTTER) / (c - a))
    size = (max(1, round((c - a) * scale)), max(1, round((d - b) * scale)))
    method = cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA
    return cv2.resize(tile, size, interpolation=method), (a, b, scale, zoom)


def _sheet_words(lines, placed):
    """Map sheet words to the single row tile containing them, in source pixels."""
    groups = defaultdict(list)
    for line in lines:
        for word in line:
            for k, (x, y, w, h, _) in enumerate(placed):
                if (
                    x - 2 <= word.x
                    and word.x + word.w <= x + w + 2
                    and y - 2 <= word.y
                    and word.y + word.h <= y + h + 2
                ):
                    groups[k].append(word)
                    break
    result = []
    for k in sorted(groups):
        x, y, _, _, (a, b, scale, zoom) = placed[k]
        result.append(
            [
                Word(
                    str(word.text),
                    (a + (word.x - x) / scale) / zoom,
                    (b + (word.y - y) / scale) / zoom,
                    word.w / (scale * zoom),
                    word.h / (scale * zoom),
                    float(word.confidence),
                )
                for word in sorted(groups[k], key=lambda word: word.x)
            ]
        )
    return result


def _read(tiles, ocr, calls):
    found = []
    sheet = np.full((SHEET_SIDE, SHEET_SIDE), 255, np.uint8)
    placed, used = [], 0
    x = y = _GUTTER
    row = 0

    def flush():
        right = max(p[0] + p[2] for p in placed) + _GUTTER
        bottom = max(p[1] + p[3] for p in placed) + _GUTTER
        found.extend(_sheet_words(ocr(sheet[:bottom, :right], 11), placed))

    for tile, origin in tiles:
        h, w = tile.shape
        if w + 2 * _GUTTER > SHEET_SIDE or h + 2 * _GUTTER > SHEET_SIDE:
            continue
        if x + w + _GUTTER > SHEET_SIDE:
            x, y, row = _GUTTER, y + row + _GUTTER, 0
        if y + h + _GUTTER > SHEET_SIDE:
            flush()
            used += 1
            placed = []
            if used >= calls:
                return found
            sheet[:] = 255
            x = y = _GUTTER
            row = 0
        sheet[y : y + h, x : x + w] = tile
        placed.append((x, y, w, h, origin))
        x += w + _GUTTER
        row = max(row, h)
    if placed:
        flush()
    return found


def text_lines(image, ppm, ocr, *, calls=CALLS):
    """Return OCR word rows (``Word`` tuples in ``image`` pixels) for small printed lettering.

    ``ocr(sheet, psm)`` must return lines of objects with ``text, x, y, w, h,
    confidence``. It is called at most ``calls`` times, never on an empty sheet.
    """
    if (
        image is None
        or getattr(image, "ndim", 0) != 2
        or min(image.shape) < 16
        or not ppm
        or ppm <= 0
        or calls < 1
    ):
        return []
    image = np.ascontiguousarray(image, dtype=np.uint8)
    field, zoom, unit = _stroke_field(image, float(ppm))
    tiles = [tile for tile in (_render(field, r, zoom) for r in _candidates(field, unit)) if tile]
    if not tiles:
        return []
    return _read(tiles, ocr, calls)


def _letters(text):
    plain = unicodedata.normalize("NFKD", str(text).lower().replace("ı", "i"))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    return "".join(re.findall(r"[a-z]+", plain))


def local_titles(lines):
    """Yield (kind, name, confidence, x, y) for isolated, confident ``LOCAL_TITLES`` words."""
    for line in lines:
        words = [word for word in line if len(_letters(word.text)) >= 2]
        if len(words) != 1:
            continue
        (word,) = words
        title = LOCAL_TITLES.get(_letters(word.text))
        if title and word.confidence >= _LOCAL_CONFIDENCE:
            yield (*title, float(word.confidence), word.x + word.w / 2, word.y + word.h / 2)
