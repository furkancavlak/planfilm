"""Metre-based terrain and planting for the spring tour. Positive Y points to the street."""

import math
import random

APRON = 12  # the ground stays level this far before the house


def bounds(levels):
    rooms = [r["rect"] for level in levels for r in level["rooms"]]
    return (
        min(x for x, _, _, _ in rooms),
        min(y for _, y, _, _ in rooms),
        max(x + w for x, _, w, _ in rooms),
        max(y + d for _, y, _, d in rooms),
    )


def rise(site, x, y):
    """Keep the garden level. Raise a forest floor and a distant asymmetric ridgeline."""
    left, rear, right, front = site
    u, v = x - (left + right) / 2, y - (rear + front) / 2
    d = math.hypot(max(0, left - x, x - right), max(0, rear - y, y - front - APRON))
    if d <= 2.5:
        return 0.0
    waves = (
        0.53 * math.sin(0.23 * u - 0.21 * v)
        + 0.36 * math.cos(0.47 * v + 0.08 * u)
        + 0.15 * math.sin(u + 0.7 * v)
    )
    t = min(1, (d - 2.5) / 8)
    slope = t * t * (3 - 2 * t) * (1.23 + waves)
    hill = max(0.0, d - 13) * (
        0.073 + 0.042 * math.cos(0.082 * u + 0.033 * v) + 0.035 * math.sin(0.14 * v)
    )
    return slope + hill


def camera_span(site):
    left, rear, right, front = site
    return max(right - left + 3.4, (front - rear + 3) * 16 / 9)


def garden_camera(site, height, u):
    """Position in plan metres, aim point and lens for a fraction of the exterior arc."""
    left, rear, right, front = site
    # Back up even for a small bungalow so the plantings and pool stay in frame.
    size = max(1.20 * (right - left), 2.65 * height, 0.86 * (front - rear), 19.8)
    depth = min(0.21 * (front - rear), 0.10 * size)
    theta = math.radians(-24 + 44 * u)
    distance = min(19.4, size * (0.754 - 0.068 * u))
    x, y, z = (left + right) / 2, front - depth, height * 0.41 - 0.28 * u
    eye = (
        x + math.sin(theta) * distance,
        y + math.cos(theta) * distance,
        z + height * (1.02 - 1.07 * u),
    )
    return eye, (x, y, z), 24.8 * distance / (size * 0.754) + 1.7 * u


def planting(site):
    """Return root positions, crown sizes and orientations independent of the camera."""
    left, rear, right, front = site
    cx = (left + right) / 2
    rng = random.Random(5291)
    trees = []

    def add(x, y, h, spread):
        trees.append((x, y, h, spread * h, rng.uniform(-math.pi, math.pi), rng.randrange(3)))

    # Broken stands beyond the rear of the house. A gap admits sunlight to the windows.
    for offset, spacing, low, high in (
        (6, 5.4, 6.1, 12.4),
        (13, 5.7, 8.5, 15.7),
        (23, 6.2, 12.8, 20.1),
        (36, 7, 13, 24),
    ):
        reach = min(90, (right - left) / 2 + 7 + 1.15 * offset)
        steps = min(25, math.ceil(2 * reach / spacing))
        for i in range(steps):
            x = cx + reach * ((2 * i + 1) / steps - 1) + rng.uniform(-1.7, 1.7)
            y = rear - offset * rng.uniform(0.8, 1.2)
            h = rng.uniform(low, high)
            if abs(x - (cx - (right - left) * 0.17 + (rear - y) * 0.23)) < 5.0:
                if offset < 16:
                    continue
                h *= 0.47
            add(x, y, h, rng.uniform(0.9, 1.31))
    # Side gardens frame the house. Keep the entire crane path through the front clear.
    for side, edge in ((-1, left), (1, right)):
        for offset, start, stop in ((6, -0.7, 3.6), (14, -6, 12), (25, -9, 24)):
            span = front - rear + stop - start
            steps = min(13, math.ceil(span / 5.8))
            for i in range(steps):
                x = edge + side * (offset + rng.uniform(-1.5, 1.5))
                y = rear + start + (i + rng.uniform(0.12, 0.89)) / steps * span
                if side < 0 and y > front and x > left - 15:
                    continue
                h = rng.uniform(6, 11) + offset * 0.24
                add(x, y, h, rng.uniform(0.85, 1.18))
    # Trees across the lane, visible through the living room glass and in reflections.
    # Larger plots pull the crane back. Leave the camera room for the overhang
    # of a mature crown as it swings across the front of the building.
    overshoot = max(0, 1.04 * camera_span(site) - (front - rear) / 2 - 21)
    extra = overshoot + min(9, overshoot)
    for i in range(16):
        x = cx + (i - 7.5) * 5.4 + rng.uniform(-1.1, 1.1)
        y = front + extra + rng.uniform(24, 34)
        add(x, y, rng.uniform(9.8, 17), rng.uniform(1.03, 1.4))
    # Low, uneven understory breaks up the open space underneath the mature crowns.
    for x, y, h, *_ in list(trees):
        if y > front + 12 or h > 15 or rng.random() < 0.22:
            continue
        for _ in range(rng.randint(1, 3)):
            dx, dy = rng.uniform(-2.8, 2.8), rng.uniform(-2.8, 2.8)
            if left - 3 < x + dx < right + 3 and rear - 3 < y + dy < front + 12:
                continue
            add(x + dx, y + dy, rng.uniform(1.4, 4.8), rng.uniform(1.25, 1.85))
    # Preserve openings between tree groups so light still reaches the side terrace.
    trees = [
        (x, y, h * 0.7, w * 0.81, a, k)
        if x < left and y > rear and y < front + 10 and h > 5
        else (x, y, h, w, a, k)
        for x, y, h, w, a, k in trees
    ]
    for j in range(24):
        x = left - rng.uniform(5.0, 16.5)
        y = front + rng.uniform(6.0, 22.0)
        add(x, y, rng.uniform(1.8, 5.6), rng.uniform(1.08, 1.65))
    for j in range(30):
        x = cx + rng.uniform(-43, 39)
        y = front + extra + rng.uniform(34, 48)
        add(x, y, rng.uniform(5.8, 17.2), rng.uniform(1.01, 1.32))
    for j in range(21):
        x = cx + rng.uniform(-21, 21)
        y = rear - rng.uniform(40, 57)
        add(x, y, rng.uniform(6.5, 12), rng.uniform(1, 1.36))
    return [p for p in trees if p[1] < front + 85 and left - 76 < p[0] < right + 76]
