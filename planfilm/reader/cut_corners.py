"""Square off corners of a house that a short slanted wall cuts away.

The tracers read level and upright walls. One slanted corner leaves the outline
open, and with it every room, door and window is lost. With the corner drawn
square the rest of the plan reads as usual.
"""

import math

import cv2
import numpy as np

SOLID = 150  # ink above this is a wall drawn solid
LINE = 90  # ink above this is at least a line, such as an edge of a pane
STRAIGHT = 0.55  # shortest level or upright wall beside the corner, in metres
THICK = (0.07, 0.6)  # thinnest and thickest wall, in metres
CUT = (0.7, 4.5)  # shortest and longest slanted wall, in metres
SLANT = (25, 65)  # degrees from level


def _bars(solid, ppm):
    """Level walls as ``(left, top, right, bottom)``; transpose for upright ones."""
    run = np.ones((1, max(3, round(STRAIGHT * ppm))), np.uint8)
    level = cv2.morphologyEx(solid, cv2.MORPH_OPEN, run)
    _, _, boxes, _ = cv2.connectedComponentsWithStats(level, connectivity=4)
    return [
        (x, y, x + w, y + h)
        for x, y, w, h, _ in boxes[1:].tolist()
        if THICK[0] * ppm <= h <= THICK[1] * ppm and w > h
    ]


def _slanted(ink, start, end, half):
    """The middle line of a wall between two points, or None.

    There must be ink all along, a pane included, and solid wall at both ends.
    """
    length = math.dist(start, end)
    along = np.arange(0, length)
    ux, uy = (end[0] - start[0]) / length, (end[1] - start[1]) / length
    best = None
    # The level and upright ends are only known to about a wall's thickness.
    reach = round(1.5 * half)
    for shift in range(-reach, reach + 1):
        across = np.arange(-half, half + 1)[:, None] + shift
        x = np.rint(start[0] + ux * along - uy * across).astype(int).clip(0, ink.shape[1] - 1)
        y = np.rint(start[1] + uy * along + ux * across).astype(int).clip(0, ink.shape[0] - 1)
        band = ink[y, x]
        full = (band > SOLID).mean(axis=0)
        third = max(1, len(along) // 3)
        ends = min((full[:third] > 0.8).mean(), (full[-third:] > 0.8).mean())
        if (band > LINE).any(axis=0).mean() > 0.95 and ends > 0.4:
            if best is None or full.sum() > best[0]:
                move = np.array([-uy, ux]) * shift
                best = full.sum(), np.rint([start + move, end + move]).astype(int).tolist()
    return best and best[1]


def _outside(ink):
    """Paper that can be reached from the edge of the sheet."""
    paper = np.pad((ink <= LINE).astype(np.uint8), 1, constant_values=1)
    _, labels = cv2.connectedComponents(paper, connectivity=4)
    return (labels == labels[0, 0])[1:-1, 1:-1]


def square(ink, width_m):
    """Return the drawing with its cut corners squared, or None when there are none."""
    columns = np.flatnonzero((ink > 120).any(axis=0))
    ppm = float(np.ptp(columns)) / width_m if len(columns) else 0
    if ppm < 20:
        return None
    size = max(2, round(THICK[0] * ppm))
    solid = cv2.morphologyEx(
        (ink > SOLID).astype(np.uint8), cv2.MORPH_OPEN, np.ones((size, size), np.uint8)
    )
    level = _bars(solid, ppm)
    upright = [(x0, y0, x1, y1) for y0, x0, y1, x1 in _bars(solid.T.copy(), ppm)]
    if not level or not upright or len(level) * len(upright) > 40000:
        return None
    outside, result = None, None
    for left, top, right, bottom in level:
        row = (top + bottom) // 2
        for a, b, c, d in upright:
            column = (a + c) // 2
            if left <= column <= right or b <= row <= d:
                continue
            start = (left if column < left else right, row)
            end = (column, b if row < b else d)
            wide, high = abs(start[0] - end[0]), abs(start[1] - end[1])
            if not (
                CUT[0] * ppm <= math.hypot(wide, high) <= CUT[1] * ppm
                and SLANT[0] <= math.degrees(math.atan2(high, wide)) <= SLANT[1]
            ):
                continue
            half = max(1, min(bottom - top, c - a) // 2)
            wall = _slanted(ink, start, end, half)
            if wall is None:
                continue
            if outside is None:
                outside = _outside(ink)
            # What the wall cuts off must be empty ground, not part of a room.
            ground = np.zeros_like(ink)
            corner = np.array([start, (column, row), end], np.int32)
            cv2.fillPoly(ground, [corner], 1)
            pad = 2 * half
            cv2.line(ground, *wall, 0, 2 * pad)
            if not ground.any() or outside[ground > 0].mean() < 0.9:
                continue
            if result is None:
                result = ink.copy()
            cv2.fillPoly(result, [corner], 0)
            cv2.line(result, *wall, 0, 2 * pad)
            if start[0] == left:
                x0, x1 = a, min(right, left + pad)
            else:
                x0, x1 = max(left, right - pad), c
            if end[1] == b:
                y0, y1 = top, min(d, b + pad)
            else:
                y0, y1 = max(b, d - pad), bottom
            result[top:bottom, x0:x1] = 255
            result[y0:y1, a:c] = 255
    return result
