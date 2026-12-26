"""Straighten a photographed or crookedly scanned drawing before it is read.

The reader looks for walls along the rows and columns of the picture. A sheet that lies one
degree askew, was photographed a little from the side or has a shadow across it, is therefore
read badly. ``photo`` returns such a picture straightened and evenly lit; a picture that is
already straight and evenly lit comes back as the very same bytes.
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
    light = _light(grey)
    if light is not None:
        pixels = np.clip(pixels / light[..., None], 0, 255).astype(np.uint8)
        grey = cv2.cvtColor(pixels, cv2.COLOR_RGB2GRAY)
    turn = _turn(grey)
    if turn is not None:
        matrix, size = turn
        paper = tuple(int(v) for v in np.percentile(pixels[::8, ::8].reshape(-1, 3), 90, axis=0))
        pixels = cv2.warpPerspective(pixels, matrix, size, flags=cv2.INTER_CUBIC, borderValue=paper)
    if light is None and turn is None:
        return raw
    out = io.BytesIO()
    Image.fromarray(pixels).save(out, "PNG", compress_level=4)
    return out.getvalue()


def _light(grey):
    """How bright the paper is at every pixel (1 = white), or None when it is even."""
    rows, cols = 24, 24
    h, w = grey.shape
    ys, xs = np.linspace(0, h, rows + 1).astype(int), np.linspace(0, w, cols + 1).astype(int)
    paper = np.array([[np.percentile(grey[a:b:2, c:d:2], 90) for c, d in zip(xs, xs[1:])] for a, b in zip(ys, ys[1:])])
    v, u = np.meshgrid(np.linspace(-1, 1, rows), np.linspace(-1, 1, cols), indexing="ij")

    def terms(u, v):
        return np.stack([np.ones_like(u), u, v, u * u, u * v, v * v], -1)

    a, b = terms(u, v).reshape(-1, 6), paper.ravel()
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
