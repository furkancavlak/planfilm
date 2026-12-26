"""Take the boards of a wooden floor out of a line drawing.

Survey drawings cover whole rooms with thin, evenly spaced lines. Each looks like
a hairline wall, so a room of twenty boards turns into twenty rooms.
"""

import cv2
import numpy as np

INK = 60  # ink above this is a line; a hairline between two pixels is pale
RUN = 1.1  # shortest piece of a board line, in metres
LONG = 1.5  # boards reach at least this far; the treads of a stair do not, in metres
PITCH = (0.04, 0.34)  # narrowest and widest board, in metres
THIN = 0.045  # thickest line between two boards, in metres
BOARDS = 9  # evenly spaced lines that make a floor
EDGE = 4  # most lines that a window and a wall add beside a floor
LETTER = 0.45  # largest letter, in metres
SOLID = 0.07  # a drawing with a square metre of wall this thick has solid walls
HEAVY = 1.4  # the face of a wall is at least this much thicker than the boards beside it


def _lines(ink, ppm):
    """Thin level lines, the picture of their names and what crosses them.

    A line is a row of ``(y, start, end, thickness, name)``.
    """
    marks = (ink > INK).astype(np.uint8)
    # A wall, a letter or a door leaf that crosses the boards is no part of them.
    tall = np.ones((max(4, round(0.09 * ppm)), 1), np.uint8)
    crossing = cv2.morphologyEx(marks, cv2.MORPH_OPEN, tall) > 0
    marks[crossing] = 0
    joined = cv2.morphologyEx(marks, cv2.MORPH_CLOSE, np.ones((1, round(0.12 * ppm) | 1), np.uint8))
    # A scan leans a little, so a line may leave its row after a metre or two.
    wide = cv2.dilate(joined, np.ones((3, 1), np.uint8))
    run = np.ones((1, round(RUN * ppm)), np.uint8)
    level = joined & cv2.morphologyEx(wide, cv2.MORPH_OPEN, run)
    _, names, stats, _ = cv2.connectedComponentsWithStats(level, connectivity=8)
    x, y, w, h, area = stats[1:].T
    # A line that leans a little fills only part of its box.
    thick = area / np.maximum(w, 1)
    keep = (thick <= max(2.5, THIN * ppm)) & (h <= max(4, 2 * THIN * ppm))
    found = np.stack([y + h / 2, x, x + w, thick, np.arange(1, len(stats))], axis=1)[keep]
    return found[np.argsort(found[:, 0])], names, crossing


def _letters(crossing, ppm):
    """Surroundings of small marks: boards run along some strokes of a letter."""
    _, names, stats, _ = cv2.connectedComponentsWithStats(crossing.astype(np.uint8))
    small = stats[:, 2:4].max(axis=1) <= LETTER * ppm
    small[0] = False
    reach = 2 * round(0.05 * ppm) + 1
    return cv2.dilate(small[names].astype(np.uint8), np.ones((reach, reach), np.uint8)) > 0


def _floors(lines, ppm):
    """Groups of lines that lie evenly under each other."""
    low, high = PITCH[0] * ppm, PITCH[1] * ppm
    above = np.full(len(lines), -1)
    for i, (y, start, end, *_) in enumerate(lines):
        for j in range(i - 1, -1, -1):
            if y - lines[j, 0] > high:
                break
            shared = min(end, lines[j, 2]) - max(start, lines[j, 1])
            shorter = min(end - start, lines[j, 2] - lines[j, 1])
            if y - lines[j, 0] >= low and shared > 0.6 * shorter:
                above[i] = j
                break
    group = np.arange(len(lines))
    for i, j in enumerate(above):
        if j >= 0:
            group[i] = group[j]
    for name in np.unique(group):
        members = np.flatnonzero(group == name)
        if np.sum(lines[members, 2] - lines[members, 1] >= LONG * ppm) < BOARDS:
            continue
        # Two rooms side by side can share a line, so measure to the line above in the same room.
        below = members[above[members] >= 0]
        steps = lines[below, 0] - lines[above[below], 0]
        pitch = np.median(steps)
        near = np.abs(steps - pitch) <= max(1.5, 0.3 * pitch)
        if np.mean(near) < 0.6:
            continue
        even = set(below[near]) | set(above[below[near]])
        members = [k for k in members if k in even]
        length = {k: lines[k, 2] - lines[k, 1] for k in members}
        short, long = np.percentile(list(length.values()), (25, 75)) if length else (0, 0)
        # At the edge of the floor lie the panes of a window, shorter, and the wall, longer.
        # More such lines are the boards of the next room.
        fits = [0.8 * short <= length[k] <= 1.25 * long for k in members]
        if any(fits):
            first, last = fits.index(True), fits[::-1].index(True)
            first, last = (n if n <= EDGE else 0 for n in (first, last))
            members = members[first : len(members) - last]
        if len(members) >= BOARDS:
            yield members


def sand(ink, width_m):
    """Return the drawing without its floor boards, or None when it has none."""
    columns = np.flatnonzero((ink > 120).any(axis=0))
    ppm = float(np.ptp(columns)) / width_m if len(columns) else 0
    if ppm < 20:
        return None
    # Solid walls stand out from the boards by themselves.
    block = np.ones((max(3, round(SOLID * ppm)),) * 2, np.uint8)
    walls = cv2.morphologyEx((ink > INK).astype(np.uint8), cv2.MORPH_OPEN, block)
    if walls.sum() > ppm * ppm:
        return None
    result, found = ink.copy(), False
    for turned in (False, True):
        field = (ink.T if turned else ink).copy()
        target = result.T if turned else result
        lines, names, crossing = _lines(field, ppm)
        if len(lines) < BOARDS:
            continue
        boards = np.zeros(names.max() + 1, bool)
        for members in _floors(lines, ppm):
            usual = np.median(lines[members, 3])
            # The first and the last line may be the face of a wall, drawn more heavily.
            for k in members:
                boards[int(lines[k, 4])] = lines[k, 3] <= HEAVY * max(1.0, usual)
            found = True
        # Take the pale rim of the lines along, but nothing that crosses them.
        mask = cv2.dilate(boards[names].astype(np.uint8), np.ones((3, 1), np.uint8)) > 0
        target[mask & ~crossing & ~_letters(crossing, ppm)] = 0
    return result if found else None
