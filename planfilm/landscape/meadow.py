"""Where the grass of the finished film stands: a mown lawn at the house, a meadow beyond.

Pure data, no Blender. Plan metres, positive y points to the street. Every result is a list
of ``(x, y, turn, scale, pick)``; ``pick`` numbers the tuft the renderer places there.
"""

import math
import random

from . import site_layout

# Side of one mown patch, and of one tall tuft before scaling, in metres.
PATCH = 0.5
TUFT = 0.7
KINDS = 4
# How far the meadow reaches past the house: sides, rear and street.
REACH = (26, 22, 36)


def away(site, x, y):
    """Distance from the level garden's box, the one ``site_layout.rise`` keeps flat."""
    left, rear, right, front = site
    return math.hypot(max(0, left - x, x - right), max(0, rear - y, y - front - 12))


def lawn(site, free=lambda x, y, reach: True, cover=1.0):
    """Mown patches over the level garden. ``free`` refuses paths, beds, water and walls."""
    left, rear, right, front = site
    rng = random.Random(3107)
    out = []
    for i in range(math.ceil((right - left + 6) / PATCH)):
        for j in range(math.ceil((front - rear + 18) / PATCH)):
            x, y = left - 3 + (i + 0.5) * PATCH, rear - 3 + (j + 0.5) * PATCH
            turn, scale, keep = rng.randrange(4) * math.pi / 2, rng.uniform(0.8, 1.25), rng.random()
            if away(site, x, y) > 2.9 or keep >= cover:
                continue
            if free(x, y, 0.29):
                out.append((x, y, turn, scale, rng.randrange(KINDS)))
                continue
            # A quarter patch each where an edge crosses: the grass follows the path.
            for dx, dy in ((-0.125, -0.125), (0.125, -0.125), (-0.125, 0.125), (0.125, 0.125)):
                if free(x + dx, y + dy, 0.13):
                    out.append((x + dx, y + dy, turn, scale, KINDS + rng.randrange(KINDS)))
    return out


def tall(site, cover=1.0):
    """Tufts of long grass from the garden's edge to the trees, thinner with distance."""
    left, rear, right, front = site
    side, back, street = REACH
    width, depth = right - left + 2 * side, front - rear + back + street
    rng = random.Random(3109)
    out = []
    for _ in range(round(4.2 * width * depth * min(1.0, cover))):
        x, y = left - side + rng.random() * width, rear - back + rng.random() * depth
        turn, scale, keep, pick = rng.uniform(0, math.tau), rng.uniform(0.7, 1.35), rng.random(), rng.randrange(KINDS)
        d = away(site, x, y)
        if d < 2.3 or keep > max(0.3, 1.15 - d / 22):
            continue
        # Lower at the mown edge, so the lawn runs into the meadow without a step.
        out.append((x, y, turn, scale * min(1.0, 0.45 + 0.22 * (d - 2.3)), pick))
    return out


def flowers(site, cover=1.0):
    """Drifts of field flowers in the meadow; ``pick`` tells the two sorts apart."""
    left, rear, right, front = site
    side, back, street = REACH
    rng = random.Random(3119)
    out = []
    for drift in range(54):
        cx = rng.uniform(left - side * 0.7, right + side * 0.7)
        cy = rng.uniform(rear - back * 0.6, front + street * 0.8)
        for _ in range(26):
            x, y = rng.gauss(cx, 1.5), rng.gauss(cy, 1.2)
            turn, scale, keep = rng.uniform(0, math.tau), rng.uniform(0.8, 1.3), rng.random()
            if away(site, x, y) > 2.6 and keep < cover:
                out.append((x, y, turn, scale, 2 * (drift % 2) + rng.randrange(2)))
    return out


def ground(site, slope, x, y, level):
    """Height of the ground: the flat lawn, or the forest floor where that is higher."""
    return max(level, level - 0.034 + slope * site_layout.rise(site, x, y))
