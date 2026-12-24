"""Axis-aligned rectangles on the plan, as (x, y, width, depth) in metres."""


def subtract(rect, holes):
    """Split a rectangle around a set of axis-aligned voids."""
    pieces = [rect]
    for u, v, a, b in holes:
        next_pieces = []
        for x, y, w, d in pieces:
            p, q = max(x, u), max(y, v)
            r, s = min(x + w, u + a), min(y + d, v + b)
            if p >= r or q >= s:
                next_pieces.append((x, y, w, d))
                continue
            next_pieces.extend(
                t
                for t in [
                    (x, y, p - x, d),
                    (r, y, x + w - r, d),
                    (p, y, r - p, q - y),
                    (p, s, r - p, y + d - s),
                ]
                if min(t[2:]) > 0.001
            )
        pieces = next_pieces
    return pieces
