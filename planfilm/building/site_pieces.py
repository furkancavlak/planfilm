"""Temporary building supplies. Local metres, with the ground at zero."""

import math
import random

from . import laying, staging

# Width along the wall, depth and height, including the handle and guard rails.
SIZES = {"scaffold": (1.96, 0.9, 3.0), "tiles": (1.2, 0.94, 1.0),
         "sand": (1.96, 1.96, 1.4), "timber": (3.0, 0.84, 0.73)}
FRAME = 1.8


def size(kind, count):
    w, d, h = SIZES[kind]
    if kind == "scaffold" and count > 1:
        h += FRAME
    return w, d, h


def visibility(start, end):
    """Pallets change at the cut, with no fade."""
    return ((start - 1, True), (start, False), (end, True))


def windows(clock):
    """Half-open visibility intervals. Sand heaps replace one another, tile tiers come off the top."""
    levels = clock["levels"]
    deliveries = staging.deliveries(levels)
    start, end = deliveries[0][0], staging.VIEWS[-1]
    # Don't use sand while an intermediate slab is coming down.
    courses = [t for level, (first, _) in zip(levels, deliveries)
               for t in range(max(first, level["start"]) + 1, level["bricks"])]
    a, b = clock["roof"]
    sand = [start, courses[len(courses) // 3], courses[2 * len(courses) // 3], end]
    return {
        "whole": (start, end),
        "sand": list(zip(sand, sand[1:])),
        "tiles": [(start, round(a + (b - a) * share)) for share in (0.96, 0.82, 0.68, 0.54)],
    }


def pallet(shape, wood):
    for x in (-0.42, 0, 0.42):
        shape.box(x - 0.05, x + 0.05, -0.46, 0.46, 0, 0.1, wood)
    for i in range(6):
        y = -0.4 + i * 0.16
        shape.box(-0.56, 0.56, y - 0.055, y + 0.055, 0.1, 0.122, wood)


def tiles(tier, slate):
    """Origins for instances of the roof's own tile. Flat slates pack much closer."""
    layers, step = (16, 0.011) if slate else (3, 0.065)
    for k in range(layers):
        for i in range(5):
            for j in range(2):
                x = (i - 2) * (laying.TILE_WIDTH + 0.005)
                yield (x if slate else x - 0.055, j * (laying.TILE_LENGTH + 0.01) - 0.425,
                       0.122 + (tier * layers + k) * step)


def timber(shape, wood, spacer):
    for i in range(8):
        z = i * 0.09
        for x in (-1.1, 0, 1.1):
            shape.box(x - 0.036, x + 0.036, -0.42, 0.42, z, z + 0.03, spacer)
        for j in range(5):
            y = -0.405 + j * 0.165
            shape.box(-1.5, 1.5, y, y + 0.15, z + 0.03, z + 0.09, wood)


def scaffold(shape, count, steel, wood, rubber):
    frames = min(count, 2)
    deck = 0.16 + frames * FRAME
    top = deck + 1
    for x in (-0.89, 0.89):
        for y in (-0.38, 0.38):
            shape.tube([(x, y - 0.036, 0.09), (x, y + 0.036, 0.09)], 0.09, rubber, 14)
            shape.tube([(x, y - 0.055, 0.09), (x, y + 0.055, 0.09)], 0.036, steel)
            shape.tube([(x, y, 0.09), (x, y, top)], 0.025, steel)
        for i in range(6 * frames + 1):
            z = 0.16 + 0.3 * i
            shape.tube([(x, -0.38, z), (x, 0.38, z)], 0.021, steel)
        for z in (deck + 0.5, top):
            shape.tube([(x, -0.38, z), (x, 0.38, z)], 0.021, steel)
    for y in (-0.38, 0.38):
        for i in range(frames):
            z = 0.16 + i * FRAME
            for x in (-0.89, 0.89):
                shape.tube([(x, y, z), (-x, y, z + FRAME)], 0.018, steel)
        for z in (0.16, deck, deck + 0.5, top):
            shape.tube([(-0.89, y, z), (0.89, y, z)], 0.022, steel)
    for i in range(4):
        y = -0.34 + i * 0.175
        shape.box(-0.97, 0.97, y, y + 0.16, deck + 0.022, deck + 0.065, wood)


def heap(shape, stage, sand):
    rng = random.Random(157)
    points, faces, n = [], [], 24
    scale = (1, 0.8, 0.59)[stage]
    for k, (r, h) in enumerate(((0.91, -0.016), (0.72, 0.09), (0.37, 0.34), (0.12, 0.48))):
        for i in range(n):
            t = math.tau * i / n
            radius = r * rng.uniform(0.93, 1.07)
            points.append((scale * radius * math.cos(t), scale * radius * math.sin(t),
                           scale * (h + rng.uniform(-0.012, 0.012))))
            if k:
                a, b = (k - 1) * n + i, (k - 1) * n + (i + 1) % n
                faces.append((a, b, b + n, a + n))
    faces.append(tuple(range(3 * n, 4 * n)))
    shape.add(points, faces, sand)


def shovel(shape, steel, wood):
    # A blade buried even in the last heap, a leaning shaft and a D grip.
    blade = [(-0.09, 0.025), (0.09, 0.025), (0.18, 0.31), (-0.05, 0.31)]
    points = [(x, y, z) for y in (-0.11, -0.095) for x, z in blade]
    shape.add(points, [(0, 1, 2, 3), (7, 6, 5, 4),
                       *((i, i + 4, (i + 1) % 4 + 4, (i + 1) % 4) for i in range(4))], steel, smooth=False)
    shape.tube([(0.055, -0.1, 0.25), (0.31, -0.1, 1.2)], 0.022, wood)
    shape.tube([(0.055, -0.1, 0.25), (0.11, -0.1, 0.46)], 0.028, steel)
    shape.tube([(0.25, -0.1, 1.34), (0.31, -0.1, 1.17), (0.44, -0.1, 1.29)], 0.014, steel)
    shape.tube([(0.25, -0.1, 1.34), (0.44, -0.1, 1.29)], 0.021, wood)
