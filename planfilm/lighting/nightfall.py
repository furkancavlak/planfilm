"""The last view of a finished film: the sun goes down and the lamps come on.

A film by day or in golden light ends at the blue hour. ``light`` gives the sun, the sky and
the exposure of every frame, ``on`` how far a lamp is lit. ``blend_nightfall`` sets them.
Pure standard library; frames of the shot.
"""

import math

from planfilm import film_style

from . import settings

FRAMES = 192
START, END = 14, 126  # the sun moves between these
GOLD = 0.56  # share of that way at which the light is at its warmest
ROOMS = 92, 134  # the first and the last room is lit
GARDEN, FIRE, BULBS = 118, 108, 122  # lamps of the garden, flames, first bulb of the string
FADE = 7
DRIFT = 16  # degrees the sun moves on along the horizon
SET = -3.0  # its elevation at the end

WARM = dict(color=(1.0, 0.46, 0.17), sky=0.62, tint=(1.34, 0.94, 0.72), depth=1.25, exposure=1.25)
BLUE = dict(color=(1.0, 0.36, 0.12), sky=0.30, tint=(0.57, 0.78, 1.20), depth=1.3, exposure=2.9)


def shot(plan, cuts):
    """The setup in which the evening comes, or None."""
    last = cuts[-1] if cuts else None
    fits = last and last.subject == "exterior" and last.frames >= FRAMES
    return last if fits and film_style.nightfall(plan) else None


def _smooth(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def _mix(a, b, u):
    if isinstance(a, tuple):
        return tuple(_mix(x, y, u) for x, y in zip(a, b))
    return a + (b - a) * u


def dark(i):
    """0 while the sun is up, 1 once it is dark; the light in the rooms' windows follows it."""
    return _smooth((i - START) / (END - START))


def light(plan, i):
    """The outside light of frame ``i``, with the keys of ``settings.scene_light``."""
    day = settings.scene_light(plan, False)
    u = (max(START, min(END, i)) - START) / (END - START)
    way = _smooth(u)
    out = dict(day)
    if way < GOLD:
        for key, value in WARM.items():
            out[key] = _mix(day[key], value, _smooth(way / GOLD))
    else:
        for key, value in WARM.items():
            out[key] = _mix(value, BLUE[key], _smooth((way - GOLD) / (1 - GOLD)))
    out["elevation"] = _mix(day["elevation"], SET, way)
    out["bearing"] = day["bearing"] + DRIFT * way
    # The last degrees above the horizon take the power of the sun.
    out["power"] = day["power"] * _smooth((out["elevation"] + 1.0) / 9.0)
    return out


def exposure(first, last, i):
    """Stops between the measured first and last picture. The eye follows the light."""
    return _mix(first, last, dark(i))


def on(moment, i):
    """How far a lamp that is switched on at ``moment`` is lit."""
    return _smooth((i - moment) / FADE)


def moments(rooms):
    """The frame at which each room is lit: one after another, never in the order of the plan."""
    rooms = sorted(set(rooms))
    count = len(rooms)
    if not count:
        return {}
    # A step that shares no divisor with the count visits every room once.
    step = next(k for k in range(max(1, round(count * 0.382)), count + 2) if math.gcd(k, count) == 1)
    first, last = ROOMS
    return {
        rooms[(n * step) % count]: round(first + (last - first) * n / max(1, count - 1))
        for n in range(count)
    }
