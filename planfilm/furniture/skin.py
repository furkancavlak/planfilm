"""What a furniture model is made of, found by colour in its own picture.

A downloaded or generated model often has one picture and one even shine for its cloth, its
wood and its metal. A record says what the piece is made of, in the order to look for it::

    "surface": ["wood", "paint", "metal",
                {"kind": "fabric", "scan": "boucle", "tile_m": 0.3, "sat": [0, 0.1]}]

Each part takes the pixels it matches that no part before it took. A name alone uses the
values below; an entry may change any of them. ``hue`` runs from 0 to 1 round the colour
circle and may cross 0 (``[0.95, 0.05]``); ``metal`` asks for the model's own metal map.

* ``roughness``: the dullest and the shiniest place, spread by the picture's own detail
* ``relief``: how far that detail stands out, 1 is about a millimetre and a half
* ``grain``: fine relief, waves per metre and height in metres
* ``coat``: a clear glaze or lacquer; ``through``: daylight through a leaf or a shade;
  ``inside``: light that wanders in the flesh of a fruit; ``sheen``: the bloom of a cloth
* ``scan`` and ``tile_m``: a scanned cloth or wood of the pack, and its real width
* ``along`` and ``legs``: which way the grain of a timber runs, and the height in metres below
  which it runs upwards instead

``cloth`` and ``timber`` go further: the light painted into the model's picture is evened
out and the scan gives the colour as well. Numbers only: this file needs no Blender.
"""

import numpy as np

SIDE = 1024  # pixels along a mask; the model's own picture keeps its size

ANY, SOLID = {}, {"metal": False}
WOOD = {"hue": [0, 0.14], "sat": [0.22, 1], **SOLID}
GREEN = {"hue": [0.17, 0.48], "sat": [0.14, 1], **SOLID}
WHITE = {"sat": [0, 0.22], "val": [0.5, 1], **SOLID}
SHADE = {"sat": [0, 0.34], "val": [0.55, 1]}
KINDS = {
    "wood": {**WOOD, "roughness": [0.38, 0.68], "relief": 1, "grain": [60, 0.0004]},
    "bark": {**WOOD, "roughness": [0.7, 0.95], "relief": 1.6, "grain": [80, 0.002]},
    "paint": {**GREEN, "roughness": [0.27, 0.5], "relief": 0.6, "grain": [70, 0.0011], "coat": 0.15},
    "leaf": {**GREEN, "roughness": [0.22, 0.42], "relief": 1.3, "grain": [45, 0.0016], "coat": 0.7, "through": 0.3},
    "glaze": {**WHITE, "roughness": [0.1, 0.28], "relief": 0.25, "grain": [9, 0.0015], "coat": 0.6},
    "enamel": {**WHITE, "roughness": [0.1, 0.28], "relief": 0.25, "grain": [9, 0.0015], "coat": 0.6},
    "clay": {**WHITE, "roughness": [0.3, 0.6], "relief": 0.6, "grain": [30, 0.001], "coat": 0.25},
    "metal": {"metal": True, "roughness": [0.16, 0.4], "relief": 0.3, "grain": [300, 0.0001]},
    "dark": {"val": [0, 0.22], **SOLID, "roughness": [0.3, 0.6], "relief": 0.6, "grain": [200, 0.0002]},
    "wicker": {**ANY, "roughness": [0.5, 0.85], "relief": 1.3, "grain": [140, 0.0005]},
    "shade": {**SHADE, "roughness": [0.85, 1], "relief": 1.6, "grain": [420, 0.001], "through": 0.38},
    "fruit": {"sat": [0.42, 1], "roughness": [0.26, 0.5], "relief": 0.5, "grain": [190, 0.0007], "coat": 0.15,
              "inside": 0.12},
    "fabric": {**ANY, "roughness": [0.82, 1], "relief": 0.8, "depth": 0.0016, "tones": [0.8, 1.2], "sheen": 0.12},
    "cloth": {**ANY, "roughness": [0.7, 0.95], "depth": 0.0011, "sheen": 0.3, "crease": 0.004, "contrast": 1.5,
              "colourful": 1, "specular": 0.1, "nap": 0},
    "timber": {**ANY, "roughness": [0.38, 0.72], "depth": 0.0004, "contrast": 0.8, "along": "longest", "legs": 0},
}


def parts(surface):
    """The record's ``surface`` as full descriptions, in order."""
    rows = [{"kind": p} if isinstance(p, str) else p for p in surface]
    return [{**KINDS[row["kind"]], **row} for row in rows]


def clean(rows):
    """Enamel is wiped: a white appliance must not get the uneven shine of a used table."""
    return any(row["kind"] == "enamel" for row in rows)


def shrink(picture, side=SIDE):
    """The picture averaged down to at most ``side`` pixels, rows from the bottom up."""
    height, width = picture.shape[:2]
    step = max(1, min(height, width) // side)
    if step == 1:
        return picture
    cut = picture[: height // step * step, : width // step * step]
    total = np.zeros((height // step, width // step, picture.shape[2]), np.float32)
    for y in range(step):
        for x in range(step):
            total += cut[y::step, x::step]
    return total / step**2


def hsv(rgb):
    """Hue, saturation and value of encoded colours, each 0 to 1."""
    high, low = rgb.max(-1), rgb.min(-1)
    span = high - low + 1e-6
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    hue = np.where(high == r, ((g - b) / span) % 6, np.where(high == g, (b - r) / span + 2, (r - g) / span + 4)) / 6
    return hue, span / (high + 1e-6), high


def blur(values, reach, rounds=2):
    """A box blur that wraps round the edges, as a repeating texture does."""
    if reach < 1:
        return values
    for axis in (0, 1):
        if reach < 4:  # a few whole-picture sums are quicker than a running total
            for _ in range(rounds):
                values = sum((np.roll(values, k, axis) for k in range(-reach, reach + 1) if k), values) / (2 * reach + 1)
            continue
        size = values.shape[axis]
        for _ in range(rounds):
            before, after = np.arange(-reach - 1, 0) % size, np.arange(reach) % size
            line = np.concatenate([values.take(before, axis), values, values.take(after, axis)], axis)
            total = np.cumsum(line, axis, dtype=np.float64)
            span = 2 * reach + 1
            ends, starts = np.arange(span, span + size), np.arange(size)
            values = ((total.take(ends, axis) - total.take(starts, axis)) / span).astype(np.float32)
    return values


def _match(part, hue, sat, val, metal):
    found = np.ones(hue.shape, bool)
    for key, values in (("hue", hue), ("sat", sat), ("val", val)):
        if key in part:
            low, high = part[key]
            if low <= high:
                found &= (values >= low) & (values <= high)
            else:
                found &= (values >= low) | (values <= high)
    if "metal" in part:
        found &= (metal >= 0.5) == part["metal"]
    return found


def masks(rgb, metal, rows):
    """How strongly each pixel belongs to each part (0 to 1); every pixel to one part at most."""
    hue, sat, val = hsv(rgb)
    free, out = np.ones(hue.shape, bool), []
    for row in rows:
        found = _match(row, hue, sat, val, metal) & free
        free &= ~found
        out.append(blur(found.astype(np.float32), 1))
    return out


def detail(rgb):
    """The picture's fine light and dark, -1 to 1, without its broad shading."""
    light = rgb @ np.array([0.3, 0.59, 0.11], np.float32)
    fine = light - blur(light, max(2, light.shape[1] // 256))
    return np.clip(fine / max(1e-4, float(np.percentile(np.abs(fine[::3, ::3]), 97))), -1, 1)


def maps(rgb, metal, rows):
    """{name: array}: the shine and relief of the whole piece and one mask for each part."""
    own, fine = masks(rgb, metal, rows), detail(rgb)
    rough, height = np.full(fine.shape, 0.55, np.float32), np.zeros(fine.shape, np.float32)
    out = {k: np.zeros(fine.shape, np.float32) for k in ("coat", "through", "inside", "sheen")}
    for row, here in zip(rows, own):
        low, high = row["roughness"]
        rough = rough * (1 - here) + here * ((low + high) / 2 - fine * (high - low) / 2)
        height += here * fine * row.get("relief", 0)
        for key in out:
            out[key] += here * row.get(key, 0)
    return dict(out, roughness=rough, height=np.clip(0.5 + height / 4, 0, 1), parts=own)


def solid(mask):
    """A mask without specks: what is mostly cloth is cloth, with a soft edge."""
    grow = max(1, mask.shape[0] // 290)
    return blur((blur(mask, grow) > 0.5).astype(np.float32), max(1, grow // 2))


def even(points, loops, edges, colours, cloth, reach=0.045):
    """A factor for each vertex that takes the painted-in light out of the cloth.

    Measured over the surface, not over the picture, where neighbours on the sofa lie far
    apart. ``colours`` (linear) and ``cloth`` (0 or 1) are read at each face corner, ``loops``
    names the vertex of each corner. ``reach`` is how far the light is averaged, in metres.
    """
    _, group = np.unique(np.round(points / 2e-4).astype(np.int64), axis=0, return_inverse=True)
    group = group.ravel()
    count = group.max() + 1
    corner = group[loops]
    corners = np.maximum(np.bincount(corner, minlength=count), 1)
    total = np.stack([np.bincount(corner, colours[:, i] * cloth, count) for i in range(3)] +
                     [np.bincount(corner, cloth, count)], 1) / corners[:, None]
    if total[:, 3].sum() <= 0:
        return np.ones((len(points), 3), np.float32)
    aim = total[:, :3].sum(0) / total[:, 3].sum()
    links = group[edges]
    links = links[links[:, 0] != links[:, 1]]
    if len(links):
        place = np.zeros((count, 3))
        place[group] = points
        step = np.median(np.linalg.norm(place[links[:, 0]] - place[links[:, 1]], axis=1))
        rounds = int(np.clip((reach / step) ** 2, 20, 600))
        degree = (np.bincount(links.ravel(), minlength=count) + 1)[:, None]
        a, b = links.T
        for _ in range(rounds):
            total = (total + np.stack([
                np.bincount(a, total[b, i], count) + np.bincount(b, total[a, i], count) for i in range(4)
            ], 1)) / degree
    share = total[:, 3:]
    mean = np.maximum(total[:, :3] / np.maximum(share, 0.05), 1e-3)
    factor = np.where(share > 0.05, np.clip((aim / mean) ** 0.8, 0.35, 3), 1)
    return factor[group].astype(np.float32)


def linear(encoded):
    return np.where(encoded <= 0.04045, encoded / 12.92, ((encoded + 0.055) / 1.055) ** 2.4)


def spread(values):
    """The 3 to 97 percent range of a scan, so its real contrast fills the range asked for."""
    low, high = np.percentile(values, [3, 97])
    return float(low), float(max(high, low + 0.01))


def centred(values):
    """A range round a scan's middle height: threads get lighter and darker, the colour stays."""
    middle, (low, high) = float(np.median(values)), np.percentile(values, [5, 95])
    half = max(0.02, float(high - low) / 2)
    return middle - half, middle + half
