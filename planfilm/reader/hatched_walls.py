"""Paint walls solid that are drawn as two outlines with hatching or grey between them.

Architects often shade a cut wall with thin slanted strokes. The tracers see the
outlines and the strokes as separate hairlines, lose short pieces of wall and
leave rooms open. Painted solid, the same walls read like any other plan.
"""

import cv2
import numpy as np

PAPER = 100  # ink below this is paper, between crisp strokes
TONE = 30  # ink above this is grey: a fill, or strokes blurred together
BLACK = 150  # ink above this is solid already
DENSITY = 140  # pixels per metre that the tracers read well
STRIP = 0.09  # half the widest strip of paper that can lie inside a wall, in metres
BODY = 0.6  # nothing this thick is a wall, in metres
SLIVERS = 12  # strips of paper side by side that make a hatched wall
WRITING = 0.45  # a separate mark smaller than this is a letter, not a wall, in metres
RUN = 0.8  # shortest hatched wall that counts, in metres


def _open(mask, metres, ppm):
    size = max(2, round(metres * ppm))
    kernel = np.ones((size, size), np.uint8)
    return cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, kernel) > 0


def _strips(ink, ppm):
    """Number the enclosed patches of paper and tell which are narrow."""
    paper = (ink < PAPER).astype(np.uint8)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(paper, connectivity=4)
    depth = cv2.distanceTransform(paper, cv2.DIST_L2, 3)
    deepest = np.zeros(count, np.float32)
    np.maximum.at(deepest, labels.ravel(), depth.ravel())
    narrow = deepest <= STRIP * ppm
    narrow[0] = False
    return labels, stats, narrow


def _hatched(labels, stats, narrow, ppm):
    """Whether slivers of paper lie side by side along at least one wall."""
    sliver = narrow & (stats[:, cv2.CC_STAT_AREA] <= (0.3 * ppm) ** 2)
    size = max(3, round(0.05 * ppm)) | 1
    joined = cv2.morphologyEx(
        sliver[labels].astype(np.uint8), cv2.MORPH_CLOSE, np.ones((size, size), np.uint8)
    )
    _, groups, boxes, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    members = np.zeros(len(boxes), int)
    for index in np.flatnonzero(sliver):
        x, y, w, h = stats[index, :4]
        window = np.s_[y : y + h, x : x + w]
        members[groups[window][labels[window] == index][0]] += 1
    long = boxes[:, 2:4].max(axis=1) >= RUN * ppm
    return bool(np.any((members >= SLIVERS)[1:] & long[1:]))


def _shaded(ink, ppm):
    """Bodies as wide as a wall that are grey all through, or None."""
    toned = ink > TONE
    body = _open(toned, 0.09, ppm) & ~_open(toned, BODY, ppm)
    # Take in the soft edge of the outlines too, or they look like the lines of a pane.
    size = 2 * round(0.05 * ppm) + 1
    body = toned & (cv2.dilate(body.astype(np.uint8), np.ones((size, size), np.uint8)) > 0)
    grey = body & (ink < BLACK)
    return body if grey.sum() > max(0.5 * body.sum(), 0.09 * RUN * ppm**2) else None


def solid(ink, width_m):
    """Return the drawing with solid walls, its enlargement and two stages to find panes in.

    None means that no wall is hatched or grey, so there is nothing to gain. In the
    earlier stages the lines of a pane still show between the solid walls.
    """
    columns = np.flatnonzero((ink > 120).any(axis=0))
    # Dimension lines may reach past the house, so this errs on the large side.
    ppm = float(np.ptp(columns)) / width_m if len(columns) else 0
    if ppm < 20:
        return None
    factor = min(max(1.0, DENSITY / ppm), 3200 / max(ink.shape))
    if factor > 1.05:
        ink = cv2.resize(ink, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
        ppm *= factor
    else:
        factor = 1.0
    shaded = _shaded(ink, ppm)
    if shaded is None and not _hatched(*_strips(ink, ppm), ppm):
        return None
    painted = ink if shaded is None else np.where(shaded, np.uint8(255), ink)
    labels, _, narrow = _strips(painted, ppm)
    # A floor of narrow boards or small tiles would turn into one thick block.
    mask = narrow[labels]
    block = _open(mask | (painted >= PAPER), BODY, ppm)
    narrow[np.unique(labels[block & mask])] = False
    filled = np.where(narrow[labels], np.uint8(255), painted)
    # The paper inside letters is narrow too. Leave writing as it is: it names the rooms.
    _, parts, boxes, _ = cv2.connectedComponentsWithStats(
        (filled >= PAPER).astype(np.uint8), connectivity=8
    )
    small = boxes[:, 2:4].max(axis=1) < WRITING * ppm
    filled = np.where(small[parts], painted, filled)
    # Hairlines of paper left along the strokes would split a wall in two.
    size = 2 * round(0.02 * ppm) + 1
    near = cv2.dilate((filled == 255).astype(np.uint8), np.ones((size, size), np.uint8)) > 0
    whole = cv2.morphologyEx(filled, cv2.MORPH_CLOSE, np.ones((size, size), np.uint8))
    return np.where(near, whole, filled), factor, (painted, filled)
