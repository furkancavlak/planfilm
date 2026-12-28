"""Visible bulbs and the ceiling fill they replace in a finished film."""

from typing import NamedTuple

from planfilm.furniture import arrange, placement


class Bulb(NamedTuple):
    power: float  # relative to the pack pendant
    height: float  # fraction of the model height, measured from its base
    radius: float  # metres
    fade: tuple  # heights where the shade goes from dark to fully lit
    glow: float  # emission of the lit shade; a woven one stays a basket, not a white bowl


# Linear RGB, about 2900 K.
WARM = (1.0, 0.45, 0.14)
PENDANT = Bulb(1.0, 0.30, 0.09, (0.86, 0.52), 0.12)
FIXTURES = {
    "pendant": PENDANT,
    "island_pendant": PENDANT,
    "living_ceiling": PENDANT,
    "floor_lamp": Bulb(0.70, 0.86, 0.08, (0.73, 0.83), 0.6),
    "table_lamp": Bulb(0.35, 0.78, 0.05, (0.53, 0.69), 0.6),
}


def evening(time):
    return time in ("dusk", "night")


def bulbs(pack, pendant_power):
    """One bulb and its watts per model even if the pack offers it in several slots."""
    out = {}
    for kind, bulb in FIXTURES.items():
        for name in pack["slots"].get(kind, ()):
            watts = pendant_power * 2.2 * bulb.power * pack["assets"][name].get("light", 1.0)
            if watts > 0:
                out[name] = bulb, watts
    return out


def _room(floors, position):
    """A bulb in an open arm of an L lights the main room on that storey."""
    x, y, z = position
    ceiling = 0
    for floor, (level, arms) in enumerate(floors):
        ceiling += level["height"]
        if z < ceiling:
            index = placement.room_at(level, x, -y)
            if index is not None:
                return floor, arms.get(index, index)
            break
    return None


def panels(plan, lights):
    """Evening factors for large panels only. Positions are settled world coordinates."""
    floors = [(level, arrange.arms(level)) for level in plan["floors"]]
    lit, rooms = set(), {}
    for name, size, watts, position in lights:
        if name.startswith("Softbox") and size > 0.5:
            rooms[name] = _room(floors, position)
        elif watts > 0 and name.startswith(("Softbox", "Explore | Downlight", "Pack lamp")):
            lit.add(_room(floors, position))
    return {name: 0.0 if room and room in lit else 0.2 for name, room in rooms.items()}
