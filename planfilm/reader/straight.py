"""Straighten a photographed or crookedly scanned drawing before it is read.

The reader looks for walls along the rows and columns of the picture. A sheet that lies one
degree askew, was photographed a little from the side or has a shadow across it, is therefore
read badly. ``photo`` returns such a picture straightened and evenly lit; a picture that is
already straight and evenly lit comes back as the very same bytes. When the sheet was
photographed on a table, the table round it is painted over with the colour of the paper.
"""

import io

import cv2
import numpy as np
from PIL import Image

from planfilm.shared.image import read_image

SIDE = 3200  # the reader looks at no more pixels than this
LEAN = 12.0  # degrees a sheet may lie askew
SLANT = 3.0  # degrees rows and columns may be off the right angle; more is a slanted house
STRAIGHT = 0.12  # degrees a line may still lean afterwards to count as straight
WORTH = 0.0012  # share of the picture's side a corner must move before anything is changed
UNEVEN = 24  # grey levels between the lightest and the darkest paper that count as a shadow


def photo(raw):
    """The bytes of a drawing, straightened and evenly lit (as a PNG) when it needs that."""
    try:
        return _photo(raw)
    except (cv2.error, np.linalg.LinAlgError):
        return raw  # the reader then says what it thinks of the picture as it is


def _photo(raw):
    image, _ = read_image(io.BytesIO(raw), SIDE)
    pixels = np.asarray(image.convert("RGB"))
    grey = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    if np.median(grey) < 128:  # white lines on a dark sheet come from a program, not a camera
        return raw
    sheet = _sheet(grey)
    light = _light(grey, sheet)
    if light is not None:
        pixels = np.clip(pixels / light[..., None], 0, 255).astype(np.uint8)
        if sheet is None:  # a light table only shows once the shadow is gone
            sheet = _sheet(cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY))
    if sheet is not None:
        pixels = pixels.copy()
        pixels[~sheet] = np.percentile(pixels[sheet][::97], 75, axis=0)  # the table turns to paper
    if light is not None or sheet is not None:
        grey = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    turn = _turn(grey)
    if turn is not None:
        matrix, size = turn
        paper = tuple(int(v) for v in np.percentile(pixels[::8, ::8].reshape(-1, 3), 90, axis=0))
        pixels = cv2.warpPerspective(pixels, matrix, size, flags=cv2.INTER_CUBIC, borderValue=paper)
    if sheet is None and light is None and turn is None:
        return raw
    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "PNG", compress_level=4)
    return out.getvalue()


def _sheet(grey):
    """Which pixels belong to the sheet of paper when it was photographed on a table.

    None when no sheet lies on something darker: the paper has to be a light four-sided
    patch with a margin of its own, and what is darker has to run along half the picture's edge.
    """
    h, w = grey.shape
    view = cv2.resize(grey, None, fx=480 / max(h, w), fy=480 / max(h, w), interpolation=cv2.INTER_AREA)

    def shrink(mask, by):
        return cv2.erode(mask, np.ones((by, by), np.uint8), borderType=cv2.BORDER_CONSTANT, borderValue=0)

    # Walls and letters close up, the paper and the table stay.
    calm = cv2.morphologyEx(view, cv2.MORPH_CLOSE, np.ones((13, 13), np.uint8), borderType=cv2.BORDER_REPLICATE)
    calm = cv2.medianBlur(calm, 5)
    mask = cv2.threshold(calm, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
    edge = np.concatenate([mask[0], mask[-1], mask[:, 0], mask[:, -1]])
    if np.mean(edge == 0) < 0.5:
        return None
    outlines = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0]
    if not outlines:
        return None
    outline, *others = sorted(outlines, key=cv2.contourArea, reverse=True)
    if others and cv2.contourArea(others[0]) > 0.05 * cv2.contourArea(outline):
        return None  # a second storey lies beside it
    hull = cv2.convexHull(outline)
    area = cv2.contourArea(outline)
    sides = cv2.approxPolyDP(hull, 0.03 * cv2.arcLength(hull, True), True)
    if area < 0.25 * mask.size or area < 0.95 * cv2.contourArea(hull) or len(sides) != 4:
        return None
    whole = cv2.drawContours(np.zeros_like(mask), [hull], -1, 255, -1)
    ground = view[whole == 0]
    fine = grey[cv2.resize(whole, (w, h), interpolation=cv2.INTER_NEAREST) == 0].astype(int)
    if np.mean(np.abs(fine - np.median(fine)) <= 1) > 0.6:
        return None  # one even colour: a page or a frame from a program, no table before a camera
    # Thin lines fade in the small view, so the darkest pixel of every spot is looked at.
    size = int(np.ceil(max(h, w) / 480)) | 1
    ink = cv2.resize(cv2.erode(grey, np.ones((size, size), np.uint8)), view.shape[::-1], interpolation=cv2.INTER_NEAREST)
    around = (cv2.dilate(whole, np.ones((15, 15), np.uint8)) > 0) & (shrink(whole, 5) == 0)
    if np.mean(ink[around] < np.median(ground) - 40) > 0.12:
        return None  # a line darker than the ground runs round it: the walls of a house
    inner = shrink(whole, 9)
    margin = (inner > 0) & (shrink(inner, 7) == 0)
    light, dark = np.median(calm[margin]), np.median(calm[whole == 0])
    if light - dark < 25 or np.mean(ink[margin] < (light + dark) / 2) > 0.02:
        return None  # walls along the rim: a house on a coloured ground, not a sheet
    rim = cv2.findContours(whole, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0][0].reshape(-1, 2)
    way = rim - rim.mean(0)
    way = 6 * way / np.maximum(np.hypot(*way.T), 1)[:, None]
    out, into = np.rint(rim + way).astype(int), np.rint(rim - way).astype(int)
    seen = np.all((out >= 0) & (out < view.shape[::-1]), 1)
    if np.mean(seen) < 0.5:
        return None
    step = calm[into[seen, 1], into[seen, 0]].astype(int) - calm[out[seen, 1], out[seen, 0]]
    if np.percentile(step, 20) < 15:
        return None  # the light fades slowly: a shadow, not the edge of a sheet
    return cv2.resize(inner, (w, h)) > 127


def _light(grey, sheet):
    """How bright the paper is at every pixel (1 = white), or None when it is even."""
    rows, cols = 24, 24
    h, w = grey.shape
    ys, xs = np.linspace(0, h, rows + 1).astype(int), np.linspace(0, w, cols + 1).astype(int)
    paper = np.array([[np.percentile(grey[a:b:2, c:d:2], 90) for c, d in zip(xs, xs[1:])] for a, b in zip(ys, ys[1:])])
    v, u = np.meshgrid(np.linspace(-1, 1, rows), np.linspace(-1, 1, cols), indexing="ij")

    def terms(u, v):
        return np.stack([np.ones_like(u), u, v, u * u, u * v, v * v], -1)

    a, b = terms(u, v).reshape(-1, 6), paper.ravel()
    if sheet is not None:
        whole = np.array([[sheet[p:q, r:s].all() for r, s in zip(xs, xs[1:])] for p, q in zip(ys, ys[1:])])
        if whole.sum() < 40:
            return None
        a, b = a[whole.ravel()], b[whole.ravel()]
    weight = np.ones_like(b)
    for _ in range(20):  # walls and coloured rooms are darker than the paper: they count less
        fit = np.linalg.lstsq(a * weight[:, None], b * weight, rcond=None)[0]
        rest = b - a @ fit
        weight = np.where(rest < -4, 4 / np.maximum(-rest, 4), 1.0) ** 2
    level = a @ fit
    if np.ptp(level) < UNEVEN or np.mean(np.abs(rest) < 8) < 0.6 or level.min() < 40:
        return None
    y, x = np.mgrid[-1 : 1 : h * 1j, -1 : 1 : w * 1j].astype(np.float32)
    return np.maximum(terms(x, y) @ fit.astype(np.float32), 40) / 250


def _segments(grey):
    """[x0, y0, x1, y1] of the long straight lines, in halves of the longer side from the middle."""
    h, w = grey.shape
    small = min(1.0, 1800 / max(h, w))
    view = cv2.resize(grey, None, fx=small, fy=small, interpolation=cv2.INTER_AREA) if small < 1 else grey
    lines = cv2.createLineSegmentDetector().detect(view)[0]
    if lines is None:
        return np.zeros((0, 4))
    lines = lines.reshape(-1, 4) / small
    lines = lines[np.hypot(lines[:, 2] - lines[:, 0], lines[:, 3] - lines[:, 1]) > 0.03 * max(h, w)]
    return (lines - np.array([w, h, w, h]) / 2) / (max(h, w) / 2)


def _moved(p, points):
    """Points after the plane has been turned, sheared and tipped by the four numbers ``p``."""
    x, y = points[..., 0], points[..., 1]
    deep = 1 + p[2] * x + p[3] * y
    return np.stack([(x + p[0] * y) / deep, (p[1] * x + y) / deep], -1)


def _lean(p, lines, flat):
    """How far each line leans from its row or column, as a slope."""
    ends = _moved(p, lines.reshape(-1, 2, 2))
    d = ends[:, 1] - ends[:, 0]
    return np.where(flat, d[:, 1] / np.where(flat, d[:, 0], 1), d[:, 0] / np.where(flat, 1, d[:, 1]))


def _turn(grey):
    """(matrix, size) that makes the walls run along rows and columns, or None."""
    lines = _segments(grey)
    if len(lines) < 8:
        return None
    dx, dy = np.abs(lines[:, 2] - lines[:, 0]), np.abs(lines[:, 3] - lines[:, 1])
    flat = dx > dy
    near = np.minimum(dx, dy) < np.tan(np.radians(LEAN)) * np.maximum(dx, dy)
    if min(np.sum(near & flat), np.sum(near & ~flat)) < 4:
        return None
    lines, flat = lines[near], flat[near]
    long = np.hypot(lines[:, 2] - lines[:, 0], lines[:, 3] - lines[:, 1])

    def straight(p):
        return long[np.abs(_lean(p, lines, flat)) < np.tan(np.radians(STRAIGHT))].sum() / long.sum()

    # Start from the turn most of the length agrees on, then let the sheet tip as well.
    turns = np.tan(np.radians(np.arange(-LEAN, LEAN + 0.01, 0.1)))
    slopes = _lean(np.zeros(4), lines, flat) * np.where(flat, 1, -1)
    votes = [(long * np.exp(-(((slopes - t) / 0.01) ** 2))).sum() for t in turns]
    t = turns[int(np.argmax(votes))]
    p = np.array([t, -t, 0.0, 0.0])
    for reach in (0.03, 0.02, 0.01, 0.006, 0.004, 0.003, 0.003, 0.003):
        lean = _lean(p, lines, flat)
        weight = np.sqrt(long) / (1 + (lean / reach) ** 2)
        slope = np.stack([(_lean(p + step, lines, flat) - lean) / 1e-5 for step in np.eye(4) * 1e-5], -1)
        # A small pull towards "not tipped" keeps a drawing with few lines calm.
        calm = np.diag([0, 0, 0.05, 0.05])
        p = p - np.linalg.lstsq(np.vstack([slope * weight[:, None], calm]), np.append(lean * weight, calm @ p), rcond=None)[0]
        if not np.all(np.isfinite(p)) or np.abs(p[:2]).max() > 0.3 or np.abs(p[2:]).max() > 0.25:
            return None
    if abs(p[0] + p[1]) > np.tan(np.radians(SLANT)):
        return None
    h, w = grey.shape
    half = max(h, w) / 2
    corners = np.array([[-w, -h], [w, -h], [w, h], [-w, h]]) / 2 / half
    after = _moved(p, corners)
    if np.abs(after - after.mean(0) - corners).max() < 2 * WORTH or straight(p) < max(0.5, straight(np.zeros(4)) + 0.1):
        return None
    low, high = after.min(0) * half, after.max(0) * half
    size = np.ceil(high - low).astype(int)
    into = np.array([[1, 0, -w / 2], [0, 1, -h / 2], [0, 0, half]])
    tip = np.array([[1, p[0], 0], [p[1], 1, 0], [p[2], p[3], 1]])
    back = np.array([[half, 0, -low[0]], [0, half, -low[1]], [0, 0, 1]])
    return back @ tip @ into, (int(size[0]), int(size[1]))
