"""The house taken apart in the air: the roof goes up, then every storey above the ground floor.

One shot of the finished film looks down into the furnished rooms while the lids are away and
sees them come down again. ``blend_opened`` finds the objects of every lid and moves them.
Pure standard library; frames of the shot, metres."""

AWAY = 17.0  # so high that a lid is out of the picture and its shadow out of the house
FIRST = 8  # frames before the roof moves
UP, DOWN = 32, 26
LOOK = 36  # frames a storey is seen before the next lid goes
TURN = 14  # frames between two lids on their way back
REST = 10
MOST = 2  # storeys; a taller house stays closed


def frames(storeys):
    """Length of the shot, or 0 for a house that stays closed."""
    if not 1 <= storeys <= MOST:
        return 0
    return FIRST + storeys * (UP + LOOK) + (storeys - 1) * TURN + DOWN + REST


def _ease(u):
    u = max(0.0, min(1.0, u))
    return u * u * u * (u * (6 * u - 15) + 10)


def heights(i, storeys):
    """How far every lid is above its place at frame ``i``: ``[storey 1, .., roof]``.

    The highest lid leaves first and comes back last, so none passes through another."""
    out = []
    for k in range(1, storeys + 1):
        before = storeys - k  # lids above this one
        up = FIRST + before * (UP + LOOK)
        down = FIRST + storeys * (UP + LOOK) + (k - 1) * TURN
        away = _ease((i - up) / UP) - _ease((i - down) / DOWN)
        out.append(AWAY * max(0.0, away))
    return out


def lid(bottom, top, tops, wall=False, hanging=False):
    """Number of the lid a thing belongs to, 0 for the ground floor.

    ``tops`` are the heights at which the walls of every storey end. What lies on them goes
    with the lid above, and so does a lamp ``hanging`` from the ceiling. ``wall`` keeps the
    short pieces over doors and windows where they are."""
    number = 0
    for k, end in enumerate(tops, 1):
        if bottom >= end - 0.34 and not (wall and top <= end + 0.02):
            number = k
        elif hanging and not wall and end - 0.4 <= top <= end + 0.05 and bottom > end - 1.7:
            number = k
    return number
