"""Door leaves for blender_scene.Model.walls. Runs inside Blender.

``doors.hang`` decides the layout (swing, hinge, double, glazed); this file draws the
leaves, open at 90 degrees, in the wall's own frame so that every film shares them.
"""

import math

from mathutils import Matrix

from planfilm import doors

FOOT = 0.012  # gap between the leaf and the floor boards
HEAD = 0.062  # the head rail and its reveal above the leaf


def build(model, wall_frame, layout, top):
    """Draw the leaves of ``layout`` under ``wall_frame`` (the wall's datum matrix).

    ``top`` is the height of the opening's head in metres. Returns the new objects.
    """
    b = model.box
    height = max(0.5, top - FOOT - HEAD)
    made = []
    for leaf in layout["leaves"]:
        d = 1 if leaf["free"] > leaf["hinge"] else -1
        quarter = leaf["swing"] * d * doors.OPEN
        # The pivot sits just inside the jamb post so that the open leaf clears it.
        pivot = Matrix.Translation((leaf["hinge"] + d * 0.021, 0, 0))
        model.datum = wall_frame @ pivot @ Matrix.Rotation(quarter, 4, "Z")
        w = leaf["width"]
        if layout["glazed"]:
            made += _glazed(b, d, w, height)
        else:
            made += _flush(b, d, w, height)
    model.datum = wall_frame
    return [obj for obj in made if obj]


def _flush(b, d, w, h):
    """A flush timber leaf with two shallow panels a side and a lever handle."""
    pieces = [b(d * w / 2, 0, FOOT, w, doors.LEAF_THICK, h, "oak", 0.003)]
    for face in (-1, 1):
        for z, hh in ((0.18, h * 0.4), (h * 0.52, h * 0.38)):
            if w > 0.45:
                pieces.append(
                    b(d * w / 2, face * 0.0215, FOOT + z, w - 0.2, 0.005, hh - 0.06, "ash", 0.002)
                )
        pieces.append(b(d * (w - 0.075), face * 0.043, 1.0, 0.115, 0.026, 0.02, "brass", 0.004))
        pieces.append(b(d * (w - 0.04), face * 0.027, 1.0, 0.04, 0.012, 0.04, "brass", 0.004))
    return pieces


def _glazed(b, d, w, h):
    """Timber stiles and rails round two glass panes, with a lever handle."""
    t = doors.LEAF_THICK
    stile, top, foot, mid = 0.065, 0.08, 0.16, 0.05
    pieces = [
        b(d * stile / 2, 0, FOOT, stile, t, h, "oak", 0.003),
        b(d * (w - stile / 2), 0, FOOT, stile, t, h, "oak", 0.003),
        b(d * w / 2, 0, FOOT + h - top, w - 2 * stile, t, top, "oak", 0.003),
        b(d * w / 2, 0, FOOT, w - 2 * stile, t, foot, "oak", 0.003),
    ]
    split = FOOT + (h + foot - top) * 0.46
    pieces.append(b(d * w / 2, 0, split, w - 2 * stile, t, mid, "oak", 0.003))
    inner = w - 2 * stile
    for lo, hi in ((FOOT + foot, split), (split + mid, FOOT + h - top)):
        pieces.append(b(d * w / 2, 0, lo, inner, 0.008, hi - lo, "glass", 0))
    for face in (-1, 1):
        pieces.append(b(d * (w - 0.075), face * 0.043, 1.0, 0.115, 0.026, 0.02, "brass", 0.004))
    return pieces
