"""Shape of the finished film's broadleaved trees: limbs that grow towards the light, then leaves.

Pure data with NumPy, no Blender. A crown is a cluster of rounded masses of foliage. Points
scattered in them pull the branches (space colonisation), so limbs divide the way real ones
do and the crown keeps gaps where the sky shows. Metres, z up, the root flare at the origin.
"""

import math
from dataclasses import dataclass

import numpy as np

from .environments import CROWNS

STEP = 0.17
REACH, TAKEN = 2.6, 0.36  # a point pulls branches from this far and is used up this near
THIN = 1.9  # wood up to this many twig radii carries leaves
TWIG = 0.006
SPREAD = 1.92  # exponent by which the wood of two branches adds up in the one below


@dataclass(frozen=True)
class Habit:
    """Dimensions in metres, normally for a ten-metre tree."""

    fork: float = 2.6  # clear trunk
    radius: float = 3.9  # of the crown
    lobes: int = 21
    lobe: float = 1.3  # radius of one mass of foliage
    points: int = 3600
    leaf: float = 0.095
    droop: float = 0.18
    grain: float = 1.0  # coarser wood and sprays, for a bush that is drawn small
    leaders: int = 0  # an old olive grows from a low scaffold of permanent limbs


OLIVE = Habit(fork=1.16, radius=2.85, lobes=24, lobe=0.85, points=2600,
              leaf=0.06, droop=0.09, grain=0.68, leaders=4)


@dataclass
class Tree:
    nodes: np.ndarray
    parent: np.ndarray
    radius: np.ndarray
    lobes: np.ndarray
    sprays: np.ndarray | None = None


def _unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


def _lobes(habit, height, rng):
    """Centres of the foliage masses, most of them near the outside of an egg-shaped crown."""
    low, high = habit.fork * 0.75, height + 0.4
    middle, half = low + (high - low) * 0.46, (high - low) / 2
    out = []
    while len(out) < habit.lobes:
        way = _unit(rng.normal(size=3))
        share = rng.uniform(0.35, 1.0) ** 0.45
        flat = habit.radius - habit.lobe * 0.8
        # Wider below the middle, narrower towards the top.
        flat *= 1.0 - 0.25 * max(0.0, way[2])
        at = way * share * (flat, flat, half - habit.lobe * 0.6)
        at[2] += middle
        if all(np.linalg.norm(at - o) > habit.lobe * 1.05 for o in out):
            out.append(at)
        elif rng.random() < 0.02:
            out.append(at)
    return np.array(out)


def _squared(a, b):
    # Keep the same xyz sum without building a 3-vector for every pair.
    x, y, z = a.T
    u, v, w = b.T
    return (x[:, None] - u) ** 2 + (y[:, None] - v) ** 2 + (z[:, None] - w) ** 2


def _scaffold(nodes, parent, habit, rng):
    """A winding bole and crooked elbows. Only their tips compete for light."""
    angle = rng.uniform(0, math.tau)
    u = np.linspace(0, 1, 10)
    nodes[:10] = np.stack((0.09 * u * np.cos(angle + 5 * u),
                           0.12 * u * np.sin(angle + 5 * u), habit.fork * u), 1)
    parent[:10] = np.arange(-1, 9)
    tips = []
    n = 10
    for i in range(habit.leaders):
        a = angle + i * math.tau / habit.leaders + rng.uniform(-0.25, 0.25)
        turn = a + np.array([0, 0.45, 0.22, -0.08, 0.06]) * rng.choice([-1, 1])
        reach = np.array([0.16, 0.35, 0.62, 0.8, 1.04]) * rng.uniform(0.85, 1.15)
        rise = np.array([0.17, 0.46, 0.54, 0.78, 0.96]) * rng.uniform(0.85, 1.3)
        nodes[n:n + 5] = nodes[9] + np.stack((reach * np.cos(turn), reach * np.sin(turn), rise), 1)
        parent[n:n + 5] = [9, *range(n, n + 4)]
        tips.append(n + 4)
        n += 5
    return n, np.array(tips)


def grow(seed, habit=Habit(), height=None):
    if height is None:
        height = 4.8 if habit.leaders else 10.0
    rng = np.random.default_rng(seed)
    step, taken, reach = STEP * habit.grain, TAKEN * habit.grain, REACH * max(1.0, habit.grain / 2)
    lobes = _lobes(habit, height, rng)
    size = habit.lobe * rng.uniform(0.7, 1.25, len(lobes))
    pick = rng.integers(0, len(lobes), habit.points)
    pull = lobes[pick] + _unit(rng.normal(size=(habit.points, 3))) * (
        size[pick] * rng.random(habit.points) ** (1 / 2.4)
    )[:, None] * (1, 1, 0.8)
    pull = pull[(pull[:, 2] > habit.fork * 0.8) & (pull[:, 2] < height)]

    nodes = np.empty((40000, 3))
    parent = np.empty(len(nodes), np.int64)
    if habit.leaders:
        n, tips = _scaffold(nodes, parent, habit, rng)
        start = n
        pull = pull[(np.hypot(*pull[:, :2].T) < habit.radius - 0.38)
                    & (pull[:, 2] > habit.fork + 0.72) & (pull[:, 2] < height - 0.34)]
        gaps = np.sqrt(_squared(pull, nodes[tips]))
        near, best = gaps.min(1), tips[gaps.argmin(1)]
    else:
        # The trunk leans a little and wanders; it ends inside the crown.
        lean, turn = rng.uniform(0.03, 0.12), rng.uniform(0, math.tau)
        count = int((habit.fork + (height - habit.fork) * 0.1) / step)
        t = np.arange(count + 1) * step
        bend = 0.16 * np.sin(t * 1.1 + turn)
        n = count + 1
        nodes[:n] = np.stack(
            [np.cos(turn) * (lean * t + bend), np.sin(turn) * (lean * t) - 0.6 * bend + 0.6 * bend[0], t], 1
        )
        nodes[:n, 0] -= nodes[0, 0]
        parent[:n] = np.arange(-1, count)
        start = int(habit.fork / step)
        gaps = np.sqrt(_squared(pull, nodes[start:n]))
        near, best = gaps.min(1), gaps.argmin(1) + start
    for turn in range(150):
        # The first shoots cross the empty space between the trunk and the crown.
        live = near < (reach if turn > 14 else 9.0)
        if not live.any():
            break
        ways = np.zeros((n, 3))
        np.add.at(ways, best[live], _unit(pull[live] - nodes[best[live]]))
        tips = np.flatnonzero(np.abs(ways).sum(1) > 1e-6)
        forward = _unit(nodes[tips] - nodes[np.maximum(parent[tips], 0)])
        way = _unit(_unit(ways[tips]) + 0.35 * forward + rng.normal(0, 0.16, (len(tips), 3)))
        fresh = nodes[tips] + way * step
        # A new piece of wood needs room of its own.
        # Limit the temporary distance tables even on a very dense crown.
        room = np.empty(len(fresh), bool)
        for i in range(0, len(fresh), 32):
            room[i:i + 32] = _squared(fresh[i:i + 32], nodes[:n]).min(1) > (0.62 * step) ** 2
        fresh, tips = fresh[room], tips[room]
        if not len(fresh) or n + len(fresh) > len(nodes):
            break
        nodes[n : n + len(fresh)], parent[n : n + len(fresh)] = fresh, tips
        gaps = np.sqrt(_squared(pull, fresh))
        distance = gaps.min(1)
        closer = distance < near
        best[closer], near[closer] = gaps.argmin(1)[closer] + n, distance[closer]
        n += len(fresh)
        keep = near > taken
        pull, near, best = pull[keep], near[keep], best[keep]
        if not len(pull):
            break
    nodes, parent = nodes[:n].copy(), parent[:n]

    # Wood adds up from the twigs down; every node comes after its parent.
    load = np.zeros(n)
    for i in range(n - 1, 0, -1):
        load[i] = load[i] or (TWIG * habit.grain) ** SPREAD
        load[parent[i]] += load[i]
    radius = load ** (1 / SPREAD)
    for _ in range(3):  # straighten the zigzag of the growth, limbs more than twigs
        inner = parent > 0
        if habit.leaders:
            inner[:start] = False
        middle = np.zeros_like(nodes)
        kids = np.zeros(n)
        np.add.at(middle, parent[1:], nodes[1:] * load[1:, None])
        np.add.at(kids, parent[1:], load[1:])
        inner &= kids > 0
        target = (nodes[parent[inner]] + middle[inner] / kids[inner, None]) / 2
        nodes[inner] += 0.6 * (target - nodes[inner])
    # Outer branches hang under their leaves.
    out = np.hypot(nodes[:, 0], nodes[:, 1]) / habit.radius
    nodes[:, 2] -= habit.droop * out**2 * (radius < 0.05 * habit.grain)
    if habit.leaders:
        radius[:10] = [0.22, 0.193, 0.17, 0.156, 0.15, 0.147, 0.15, 0.152, 0.16, 0.175]
        radius[10:start] = np.maximum(radius[10:start], np.tile([0.112, 0.097, 0.082, 0.069, 0.056], habit.leaders))
        # Leave room for the tips and their blades within the measured crown.
        nodes[:, :2] *= min(1, (habit.radius - 0.39) / np.hypot(*nodes[:, :2].T).max())
        nodes[start:, 2] = np.clip(nodes[start:, 2], habit.fork + 0.5, height - 0.39)
        thin = np.flatnonzero(radius <= THIN * TWIG * habit.grain)
        root = np.repeat(thin, 7)
        along = nodes[root] - nodes[parent[root]]
        foot = nodes[parent[root]] + along * rng.random((len(root), 1))
        way = _unit(_unit(along) + rng.normal(0, 0.72, foot.shape))
        tip = foot + way * rng.uniform(0.18, 0.31, (len(root), 1))
        return Tree(nodes, parent, radius, lobes, np.stack((foot, tip), 1))
    flare = np.clip(1 - nodes[:, 2] / 0.7, 0, 1) * (np.arange(n) <= count)
    return Tree(nodes, parent, radius * (1 + 0.6 * flare**2), lobes)


def _tube(line, radii, sides, points, faces, twisted=False):
    """Add a bent tube to ``points`` and ``faces``."""
    ways = _unit(np.gradient(line, axis=0))
    side = _unit(np.cross(ways[0], (0.31, 0.93, 0.17)))
    ring = np.arange(sides) * math.tau / sides
    base = len(points)
    # Only the orientation depends on the previous ring.
    across = np.empty_like(ways)
    for k, way in enumerate(ways):
        side = _unit(side - way * side.dot(way))
        across[k] = side
        if k:
            low, high = base + (k - 1) * sides, base + k * sides
            faces.extend((low + j, low + (j + 1) % sides, high + (j + 1) % sides, high + j) for j in range(sides))
    other = np.cross(ways, across)
    if twisted:
        ring = ring + 0.075 * np.arange(len(line))[:, None]
    offsets = np.cos(ring)[..., None] * across[:, None] + np.sin(ring)[..., None] * other[:, None]
    if twisted:
        # Raised ribs spiral round the old wood, fading into the branches.
        ribs = np.sin(5 * ring - 0.55 * line[:, 2, None]) + 0.5 * np.sin(9 * ring)
        offsets *= 1 + 0.09 * ribs[..., None] * np.minimum(1, radii[:, None, None] / 0.1)
    points.extend((line[:, None] + np.asarray(radii)[:, None, None] * offsets).reshape(-1, 3))


def wood(tree):
    """Tubes along the limbs: points and quads."""
    nodes, parent, radius = tree.nodes, tree.parent, tree.radius
    heir = np.full(len(nodes), -1)
    for i in range(1, len(nodes)):
        p = parent[i]
        if heir[p] < 0 or radius[i] > radius[heir[p]]:
            heir[p] = i
    points, faces = [], []
    for first in range(len(nodes)):
        if first and heir[parent[first]] == first:
            continue
        # A side branch starts inside its limb.
        path, i = ([parent[first]] if first else []), first
        while i >= 0:
            path.append(i)
            i = heir[i]
        if len(path) < 2:
            continue
        r = radius[path].copy()
        if first:
            r[0] = r[1]
        r[-1] *= 0.4
        thick = r.max()
        sides = 14 if thick > 0.12 else 8 if thick > 0.04 else 5 if thick > 0.015 else 3
        twisted = tree.sprays is not None and thick > 0.08
        _tube(nodes[path], r, 24 if twisted else sides, points, faces, twisted)
    if tree.sprays is not None:
        # Three-sided fine twigs, sharing a stem with each opposite pair.
        along = _unit(tree.sprays[:, 1] - tree.sprays[:, 0])
        side = _unit(np.cross(along, (0, 0, 1)))
        other = np.cross(along, side)
        ring = np.stack((side, -0.5 * side + 0.866 * other, -0.5 * side - 0.866 * other), 1)
        base = len(points) + np.arange(len(ring))[:, None, None] * 6
        faces.extend((base + [[0, 1, 4, 3], [1, 2, 5, 4], [2, 0, 3, 5]]).reshape(-1, 4))
        tips = tree.sprays[:, :, None] + ring[:, None] * np.array([0.0017, 0.0006])[:, None, None]
        points.extend(tips.reshape(-1, 3))
    return np.array(points), faces


def _opposite(sprays, rng, length):
    """Successive pairs turn a quarter turn around a fine stem."""
    foot, tip = sprays[:, 0], sprays[:, 1]
    along = _unit(tip - foot)
    side = _unit(np.cross(along, rng.normal(size=along.shape)))
    other = np.cross(along, side)
    pairs = 8
    k = np.repeat(np.arange(len(foot)), pairs)
    j = np.tile(np.arange(pairs), len(foot))
    u = (j + rng.uniform(0.55, 1, len(k))) / pairs
    base = np.repeat(foot[k] + (tip[k] - foot[k]) * u[:, None], 2, 0)
    across = np.where((j % 2)[:, None], side[k], other[k])
    axis = np.stack((across, -across), 1) + along[k, None] * rng.uniform(0.4, 1.2, (len(k), 1, 1))
    axis = _unit(axis.reshape(-1, 3))
    up = (0, 0, 1) + rng.normal(0, 0.45, base.shape)
    edge = _unit(np.cross(axis, up))
    face = np.cross(edge, axis)
    wide = edge * rng.uniform(0.005, 0.007, (len(base), 1))
    blade = axis * rng.uniform(length - 0.01, length + 0.01, (len(base), 1))
    fold = face * 0.0016
    points = np.stack((base, base + blade * 0.4 + wide + fold, base + blade,
                       base + blade * 0.4 - wide + fold), 1).reshape(-1, 3)
    return points, np.arange(len(points)).reshape(-1, 4), np.repeat(face, 4, 0)


def leaves(tree, seed, habit=Habit(), twigs=7, each=11, fine=False):
    """Leaves in flat, slightly hanging sprays: points, quads and the way each one faces out.

    The third result points away from the middle of the leaf's own mass of foliage; the
    renderer shades with it, so a crown reads as soft volumes instead of loose chips."""
    rng = np.random.default_rng(seed + 1)
    if tree.sprays is not None:
        return _opposite(tree.sprays, rng, habit.leaf if habit.leaders else OLIVE.leaf)
    nodes = tree.nodes
    thin = np.flatnonzero((tree.radius <= THIN * TWIG * habit.grain) & (tree.parent > 0))
    root = np.repeat(thin, twigs)
    n = len(root)
    along = _unit(nodes[root] - nodes[tree.parent[root]])
    away = _unit(along * 0.7 + rng.normal(0, 0.75, (n, 3)) * (1, 1, 0.5))
    length = rng.uniform(0.18, 0.44, n) * habit.grain
    start = nodes[tree.parent[root]] + (nodes[root] - nodes[tree.parent[root]]) * rng.random((n, 1))

    twig = np.repeat(np.arange(n), each)
    u = (np.tile(np.arange(each), n) + rng.uniform(0.1, 1.0, n * each)) / each
    hang = np.zeros((n * each, 3))
    hang[:, 2] = -0.35 * u**2 * length[twig]
    base = start[twig] + away[twig] * (u * length[twig])[:, None] + hang
    up = _unit(np.array((0, 0, 1.0)) + rng.normal(0, 0.32, (n, 3)))
    across = _unit(np.cross(away, up))[twig]
    flip = np.where(np.arange(n * each) % 2, 1.0, -1.0)[:, None]
    axis = _unit(across * flip + away[twig] * rng.uniform(0.35, 1.1, (n * each, 1)) + rng.normal(0, 0.22, (n * each, 3)) - (0, 0, 0.22))
    face = _unit(up[twig] + rng.normal(0, 0.34, (n * each, 3)))
    side = _unit(np.cross(axis, face))
    face = np.cross(side, axis)
    size = habit.leaf * rng.uniform(0.65, 1.2, n * each) * (1.1 - 0.3 * u)
    wide = side * (size * rng.uniform(0.25, 0.33, n * each))[:, None]
    long, fold = axis * size[:, None], face * (size * 0.1)[:, None]
    if fine:
        corners = (base, base + 0.3 * long + wide + fold, base + 0.68 * long + 0.74 * wide + fold, base + long - fold,
                   base + 0.68 * long - 0.74 * wide + fold, base + 0.3 * long - wide + fold)
        quads = ((0, 1, 2, 3), (0, 3, 4, 5))
    else:
        corners = (base, base + 0.44 * long + wide + fold, base + long, base + 0.44 * long - wide + fold)
        quads = ((0, 1, 2, 3),)
    points = np.stack(corners, 1)
    count = points.shape[1]
    first = np.arange(len(points))[:, None, None] * count
    faces = (first + np.array(quads)[None]).reshape(-1, 4)
    # Every spray on a node belongs to the same lobe.
    nearest = _squared(nodes[thin], tree.lobes).argmin(1)
    own = np.repeat(nearest, twigs * each)
    middle = np.array((0, 0, tree.lobes[:, 2].mean() - 0.6))
    puff = _unit(_unit(base - tree.lobes[own]) + 0.8 * _unit(base - middle))
    return points.reshape(-1, 3), faces, np.repeat(puff, count, 0)


def accent(shape, seed, height):
    """Near trees in metres, with the same five outputs as the woodland conifers."""
    if shape == "olive":
        form = grow(seed, OLIVE, height)
        return *wood(form), *leaves(form, seed, OLIVE)
    if shape == "broadleaf":
        form = grow(seed)
        trunk, bark = wood(form)
        blades, faces, puff = leaves(form, seed, fine=True)
    else:
        trunk, bark, blades, faces, puff = (cypress if shape == "cypress" else spruce)(seed)
    # Narrow the woodland cypress to a garden column. Keep even the outermost tips
    # inside the space reserved by the planner.
    radius = 0.58 if shape == "cypress" else CROWNS[shape][0] * height
    reach = max(np.hypot(*p[:, :2].T).max() for p in (trunk, blades))
    scale = (radius / reach, radius / reach, height / blades[:, 2].max())
    return trunk * scale, bark, blades * scale, faces, puff


def _sprigs(base, axis, face, size, slim, rng):
    """Narrow pointed blades: a sprig of needles or of cypress scales each."""
    axis = _unit(axis)
    side = _unit(np.cross(axis, face + rng.normal(0, 0.25, face.shape)))
    long, wide = axis * size[:, None], side * (size * slim)[:, None]
    points = np.stack((base, base + 0.4 * long + wide, base + long, base + 0.4 * long - wide), 1)
    return points.reshape(-1, 3), np.arange(len(points) * 4).reshape(-1, 4)


def cypress(seed, height=10.0, radius=0.95, shoots=15000, each=6):
    """A dense dark flame of upright shoots: wood points and quads, blades, blade quads, facing."""
    rng = np.random.default_rng(seed)
    t = rng.random(shoots) ** 0.85
    turn = rng.uniform(0, math.tau, shoots)
    a, b, c = rng.uniform(0, math.tau, 3)
    # The outline swells low, tapers to a soft tip and is ragged by whole tufts.
    outline = np.clip(t / 0.10, 0, 1) ** 0.5 * (1 - t**2.3) ** 0.75
    tufts = (
        1 + 0.11 * np.sin(3 * turn + 9 * t + a) + 0.08 * np.sin(5 * turn - 23 * t + b)
        + 0.07 * np.sin(2 * turn + 41 * t + c)
    )
    out = np.stack((np.cos(turn), np.sin(turn), np.zeros(shoots)), 1)
    r = radius * outline * tufts * rng.uniform(0.55, 1.0, shoots) ** 0.5
    root = out * r[:, None]
    root[:, 2] = 0.035 * height + t * 0.93 * height
    way = _unit((0, 0, 1.0) + out * rng.uniform(0.1, 0.75, (shoots, 1)) + rng.normal(0, 0.16, (shoots, 3)))
    k = np.repeat(np.arange(shoots), each)
    along = rng.uniform(0, 0.24, shoots * each)
    base = root[k] + way[k] * along[:, None]
    axis = way[k] + rng.normal(0, 0.36, (shoots * each, 3))
    points, faces = _sprigs(base, axis, out[k], rng.uniform(0.09, 0.19, shoots * each), 0.13, rng)
    trunk, quads = [], []
    _tube(np.array([(0, 0, height * s) for s in (0, 0.05, 0.4, 0.85)]), (0.19, 0.14, 0.09, 0.02), 9, trunk, quads)
    puff = _unit(out[k] + (0, 0, 0.35))
    return np.array(trunk), quads, points, faces, np.repeat(puff, 4, 0)


def spruce(seed, height=10.0, radius=2.7, tiers=30):
    """Whorls of hanging boughs with turned-up tips, in the same five parts as ``cypress``."""
    rng = np.random.default_rng(seed)
    trunk, quads, bases, axes, faces_up, sizes, puffs = [], [], [], [], [], [], []
    stem = np.array([(0, 0, height * s) for s in np.linspace(0, 0.99, 12)])
    _tube(stem, 0.012 + 0.2 * (1 - np.linspace(0, 1, 12)), 10, trunk, quads)
    for tier in range(tiers):
        t = (tier + rng.uniform(-0.25, 0.25)) / tiers
        level = height * (0.12 + 0.855 * t)
        for bough in range(8 if t < 0.8 else 6):
            turn = 2.39996 * tier + bough * math.tau / 8 + rng.uniform(-0.3, 0.3)
            reach = radius * (1 - t) ** 0.88 * rng.uniform(0.66, 1.1) + 0.12
            out = np.array((math.cos(turn), math.sin(turn), 0.0))
            u = np.linspace(0, 1, 7)
            drop = (0.10 + 0.42 * (1 - t)) * rng.uniform(0.75, 1.25)
            line = out * (u * reach)[:, None]
            line[:, 2] = level + rng.uniform(-0.12, 0.12) + reach * drop * (0.55 * u**3 - u)
            _tube(line, 0.004 + 0.02 * reach / radius * (1 - u), 4, trunk, quads)
            across = np.array((-out[1], out[0], 0.0))
            count = max(5, int(reach / 0.105))
            for j in range(count):
                s = (j + rng.random()) / count * 0.96 + 0.04
                at = np.array([np.interp(s, u, line[:, q]) for q in range(3)])
                long = min(0.85, 0.42 * reach) * (1 - 0.72 * s) * rng.uniform(0.7, 1.15) + 0.1
                for sign in (-1, 1):
                    way = _unit(across * sign + out * 0.85 + rng.normal(0, 0.12, 3) - (0, 0, 0.42))
                    n = max(3, int(long / 0.028))
                    v = (np.arange(n) + rng.random(n)) / n
                    hang = np.outer(v**2, (0, 0, -0.22 * long))
                    bases.append(at + np.outer(v * long, way) + hang)
                    lean = np.where(np.arange(n) % 2, 1.0, -1.0)[:, None] * np.cross(way, (0, 0, 1.0))
                    axes.append(way * 1.1 + lean * 0.75 + rng.normal(0, 0.2, (n, 3)))
                    faces_up.append(np.tile((0, 0, 1.0), (n, 1)))
                    sizes.append(rng.uniform(0.075, 0.13, n) * (1.15 - 0.3 * v))
                    puffs.append(np.tile(_unit(out * 0.7 + (0, 0, 0.75)), (n, 1)))
    points, faces = _sprigs(*(np.concatenate(x) for x in (bases, axes, faces_up, sizes)), 0.12, rng)
    return np.array(trunk), quads, points, faces, np.repeat(np.concatenate(puffs), 4, 0)
