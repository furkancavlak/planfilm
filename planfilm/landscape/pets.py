"""A lying dog that breathes and looks round: where the points of its model go.

One model without bones. The head is what stands highest at one end; the rest of the body
rises and widens a little with every breath. Plain arrays; ``blend_yard`` makes shape keys of them."""

import math

import numpy as np

BREATH, DEPTH = 2.8, 0.016  # seconds of a breath, and how far the back rises, of its height
TURN = 17.0  # degrees of a look to the side
# Seconds of a round in which the head turns: away, back, to the other side and a little, back.
ROUND = 15.0
LOOKS = ((1.4, 1.0), (4.6, 0.0), (8.0, -0.6), (10.6, 0.0))
SWING = 0.7  # seconds of one turn


def _smooth(u):
    u = np.clip(u, 0.0, 1.0)
    return u * u * (3 - 2 * u)


def head(points):
    """0..1 for every point (x, y, z up): how far it moves with the head; and the axis (x, y) it turns about."""
    low, high = points.min(0), points.max(0)
    size = high - low
    along = int(size[1] > size[0])  # the axis the animal lies along
    top = points[points[:, 2] > high[2] - 0.12 * size[2]].mean(0)
    far = np.abs(points[:, along] - top[along]) / size[along]
    share = _smooth(((points[:, 2] - low[2]) / size[2] - 0.56) / 0.2) * (1 - _smooth((far - 0.17) / 0.12))
    return share, top[:2]


def breathing(points):
    """The points with the lungs full. What touches the ground stays, and the head hardly moves."""
    low, high = points.min(0), points.max(0)
    share, _ = head(points)
    up = (points[:, 2] - low[2]) / (high[2] - low[2])
    gain = DEPTH * _smooth(up / 0.6) * (1 - 0.7 * share)
    middle = (low + high) / 2
    out = points.copy()
    out[:, 2] += gain * (high[2] - low[2])
    across = int(not high[1] - low[1] > high[0] - low[0])
    out[:, across] += gain * (points[:, across] - middle[across])
    return out


def turned(points):
    """The points with the head turned by ``TURN`` degrees."""
    share, (x, y) = head(points)
    a = math.radians(TURN) * share
    u, v = points[:, 0] - x, points[:, 1] - y
    out = points.copy()
    out[:, 0], out[:, 1] = x + u * np.cos(a) - v * np.sin(a), y + u * np.sin(a) + v * np.cos(a)
    return out


def pose(second):
    """(breath 0..1, turn -1..1) at a second of the film."""
    breath = 0.5 - 0.5 * math.cos(math.tau * second / BREATH)
    at, turn = second % ROUND, 0.0
    for start, aim in LOOKS:
        turn += (aim - turn) * float(_smooth((at - start) / SWING))
    return breath, turn
