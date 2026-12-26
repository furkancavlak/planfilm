"""Find the floor plans on a printed page and leave out what is round them.

Catalogues and brochures print a plan between paragraphs, headings, a picture of
the house and an ornamental frame. The tracers take rows of letters for walls and
a frame for one more storey, so only the plans are kept.
"""

import cv2
import numpy as np

INK = 110  # ink above this is a mark on the paper
LETTER = 0.03  # largest letter of a paragraph, as a share of the shorter side of the page
ROWS = 4  # lines of writing that make a paragraph
LETTERS = 70  # letters that make a paragraph
PLAN = 0.13  # shortest side of a plan, as a share of the shorter side of the page
DENSE = 0.5  # more ink than this is a picture
STROKE = 0.3  # a wall that parts rooms is at least this long, as a share of the plan
NEAR = 0.04  # a mark this close to a plan belongs to it, as a share of the plan


def _paragraphs(marks, stats, labels, side):
    """Mask of the blocks of small, evenly printed writing, or None."""
    height = stats[:, cv2.CC_STAT_HEIGHT]
    size = np.maximum(stats[:, cv2.CC_STAT_WIDTH], height)
    letter = (size <= LETTER * side) & (size >= 4) & (stats[:, cv2.CC_STAT_AREA] >= 6)
    letter[0] = False
    if letter.sum() < LETTERS:
        return None
    tall = float(np.median(height[letter]))
    field = letter[labels].astype(np.uint8)
    # Join the letters of a line, then the lines of a paragraph.
    for reach in ((1, round(1.6 * tall) | 1), (round(1.6 * tall) | 1, 1)):
        field = cv2.morphologyEx(field, cv2.MORPH_CLOSE, np.ones(reach, np.uint8))
    count, blocks, boxes, _ = cv2.connectedComponentsWithStats(field, connectivity=4)
    owner = np.zeros(len(stats), int)
    owner[labels[marks > 0]] = blocks[marks > 0]
    letters = np.bincount(owner[letter], minlength=count)
    _, _, wide, high, area = boxes.T
    keep = (letters >= LETTERS) & (high >= ROWS * tall) & (area > 0.35 * wide * high)
    keep[0] = False
    return (keep[owner] & letter)[labels] if keep.any() else None


def _parted(part):
    """In how many directions these joined strokes part a rectangle into rooms, as walls do."""
    if part.mean() > DENSE:
        return 0
    ways = 0
    for field in (part, part.T.copy()):
        high, wide = field.shape
        run = np.ones((1, max(3, round(STROKE * wide))), np.uint8)
        long = cv2.morphologyEx(field, cv2.MORPH_OPEN, run).any(axis=1)
        edge, inner = round(0.2 * high), round(0.12 * high)
        if not (long[:edge].any() and long[-edge:].any()):
            return 0
        ways += bool(long[inner:-inner].any())
    return ways


def _grown(box, others):
    """The box with the marks that touch it or nearly do, such as a porch."""
    x0, y0, x1, y1 = box
    pad = NEAR * min(x1 - x0, y1 - y0)
    for a, b, c, d in others:
        small = max(c - a, d - b) < 0.6 * max(box[2] - box[0], box[3] - box[1])
        level = a < box[2] + pad and c > box[0] - pad
        if small and level and b < box[3] + pad and d > box[1] - pad:
            x0, y0, x1, y1 = min(x0, a), min(y0, b), max(x1, c), max(y1, d)
    return x0, y0, x1, y1


def plans(ink):
    """Return the page with nothing but its plans, or None when it has no paragraphs."""
    side = min(ink.shape)
    marks = (ink > INK).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(marks, connectivity=8)
    written = _paragraphs(marks, stats, labels, side) if count < 60000 else None
    if written is None:
        return None
    lettered = cv2.dilate(written.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    rest = np.where(written, np.uint8(0), marks)
    joined = cv2.morphologyEx(rest, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
    _, names, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    boxes = [(x, y, x + w, y + h) for x, y, w, h in stats[1:, :4].tolist()]
    found, simple = [], []
    for name, (x0, y0, x1, y1) in enumerate(boxes, 1):
        short, long = sorted((x1 - x0, y1 - y0))
        window = np.s_[y0:y1, x0:x1]
        sized = short >= PLAN * side and long <= 4 * short
        ways = _parted((names[window] == name).astype(np.uint8)) if sized else 0
        if ways:
            (found if ways == 2 else simple).append((x0, y0, x1, y1))
    # What encloses a plan is the frame of the page.
    found = [
        a
        for a in found
        if not any(
            a != b and a[0] <= b[0] and a[1] <= b[1] and a[2] >= b[2] and a[3] >= b[3]
            for b in found
        )
    ]
    if not found:
        return None
    # A storey whose rooms lie in a single row counts when it stands beside another plan.
    size = min(max(x1 - x0, y1 - y0) for x0, y0, x1, y1 in found)
    for a in simple:
        apart = all(a[0] >= b[2] or a[2] <= b[0] or a[1] >= b[3] or a[3] <= b[1] for b in found)
        if apart and max(a[2] - a[0], a[3] - a[1]) >= 0.5 * size:
            found.append(a)
    # A single letter nearby is no part of the house, so it does not widen the plan.
    parts = [b for b in boxes if b not in found and max(b[2] - b[0], b[3] - b[1]) > LETTER * side]
    result = np.zeros_like(ink)
    for x0, y0, x1, y1 in found:
        a, b, c, d = _grown((x0, y0, x1, y1), parts)
        result[b:d, a:c] = np.where(lettered[b:d, a:c], np.uint8(0), ink[b:d, a:c])
    return result
