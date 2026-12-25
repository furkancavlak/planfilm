"""Find the fabric of a downloaded model whose wood and fabric share one picture.

A model record says what its fabric looks like and what it must not be mistaken for::

    "fabric": {"key": "velvet", "like": ["a89c92"], "unlike": ["26100a"]}

Every connected piece of the surface (a cushion, a leg) is judged whole by its average
colour, so a shadow or a scratch on a cushion does not turn into wood. Where a leg runs
on from the cushion in one piece, the pixels that are clearly the other thing stay undyed;
a crease does not, because a shadow loses colour and wood has more of it than the cloth.
Pure numpy: the renderer hands over plain arrays, and the tests need no Blender.
"""

import numpy as np

# Four places in a triangle where its colour is read, as weights of its corners.
# A colour is clearly one thing when it is this many times nearer to it than to the other.
CLEARLY = 2.0
# A piece with this share of clear cloth is dyed where it is cloth.
PARTLY = 0.2
PLACES = np.array([(1, 1, 1), (1.8, 0.6, 0.6), (0.6, 1.8, 0.6), (0.6, 0.6, 1.8)]) / 3


def lab(rgb):
    """Encoded sRGB (0 to 1) as CIE Lab, where distance follows the eye."""
    rgb = np.asarray(rgb, float)
    linear = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
    xyz = linear @ np.array(
        [[0.4124, 0.2126, 0.0193], [0.3576, 0.7152, 0.1192], [0.1805, 0.0722, 0.9505]]
    ) / (0.9505, 1.0, 1.089)
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.stack((116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])), -1)


def _reference(codes):
    return lab([[int(c[i : i + 2], 16) / 255 for i in (0, 2, 4)] for c in codes])


def pieces(triangles, count):
    """The connected piece of each triangle, named by its lowest vertex."""
    root = np.arange(count)
    while True:
        low = root[triangles].min(1)
        after = root.copy()
        for corner in range(3):
            np.minimum.at(after, triangles[:, corner], low)
        after = after[after]
        if (after == root).all():
            return root[triangles[:, 0]]
        root = after


def read(picture, uv):
    """Average encoded colour of each triangle. ``picture`` is rows from the bottom up."""
    height, width = picture.shape[:2]
    total = 0
    for place in PLACES:
        at = (uv * place[None, :, None]).sum(1) % 1
        total = total + picture[
            np.minimum((at[:, 1] * height).astype(int), height - 1),
            np.minimum((at[:, 0] * width).astype(int), width - 1),
            :3,
        ]
    return total / len(PLACES)


def _nearest(points, codes):
    return np.stack([np.linalg.norm(points - code, axis=-1) for code in _reference(codes)]).min(0)


def _other(seen, spec):
    """Where colours clearly belong to the wood: much nearer to it, and no mere shadow."""
    colourful = np.hypot(*_reference(spec["like"]).mean(0)[1:])
    return (_nearest(seen, spec["unlike"]) * CLEARLY < _nearest(seen, spec["like"])) & (
        np.hypot(seen[..., 1], seen[..., 2]) > colourful
    )


def fabric(triangles, count, areas, colours, spec):
    """True for each triangle of the pieces that are the record's fabric, or partly so."""
    _, piece = np.unique(pieces(triangles, count), return_inverse=True)
    weight = np.maximum(areas, 1e-12)
    whole = np.bincount(piece, weight)
    seen = lab(colours)
    mean = np.stack([np.bincount(piece, weight * seen[:, i]) / whole for i in range(3)], -1)
    cloth = _nearest(seen, spec["like"]) * CLEARLY < _nearest(seen, spec["unlike"])
    share = np.bincount(piece, weight * cloth) / whole
    return ((_nearest(mean, spec["like"]) < _nearest(mean, spec["unlike"])) | (share > PARTLY))[piece]


def mask(picture, spec):
    """The dye's strength at every pixel: 0 on the wood that shares a piece with the cloth."""
    soft = picture[..., :3].astype(float)
    for axis in (0, 1):  # single noisy pixels must not decide
        soft = (np.roll(soft, 1, axis) + soft + np.roll(soft, -1, axis)) / 3
    out = 1.0 - _other(lab(soft), spec)
    for axis in (0, 1):
        out = (np.roll(out, 1, axis) + out + np.roll(out, -1, axis)) / 3
    return out
