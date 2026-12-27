"""Plans whose walls are bars, filled or drawn as two outlines, heavier than every other line.

Only the bars are walls here. What the drawing puts between the ends of two bars says
what the gap is: panes make a window, the arc of a leaf a door, nothing a passage.
"""

from dataclasses import dataclass, field, replace

import cv2
import numpy as np

from planfilm.shared import orient

from . import cad_openings, solid_trace, wing
from .compact_rooms import refine
from .room_reader import read_rooms
from .structure import Line
from .symbols import cues

WIDEST_WINDOW = 5.5
WIDEST_PASSAGE = 2.3
WIDEST_BLANK = 1.7
WIDEST_LEAF = 1.3
UNEXPLAINED = 0.12


@dataclass
class _Sheet:
    """A drawing with what is known of its walls."""

    ink: np.ndarray
    solid: np.ndarray
    walls: np.ndarray
    ppm: float
    level: float
    slack: float


@dataclass
class _Bar:
    """A wall in one line, with the gaps that were closed in it."""

    line: Line
    gaps: list = field(default_factory=list)


def _levels(ink):
    """The darkness from which a pixel belongs to a filled wall, black walls first, then grey."""
    dark = ink[ink > np.percentile(ink[::4, ::4], 30) + 60]
    if not dark.size:
        return []
    return sorted({max(70.0, 0.62 * float(np.percentile(dark, share))) for share in (90, 50)})[::-1]


def _weight(solid, ppm):
    """The usual thickness of the walls and that of the heaviest, or None without heavy lines."""
    across = solid_trace._runlen(np.ascontiguousarray(solid))
    down = solid_trace._runlen(np.ascontiguousarray(solid.T)).T
    thin, long = np.minimum(across, down), np.maximum(across, down)
    size = int(0.6 * ppm) + 2
    lengths = np.zeros(size + 1)
    for width in range(1, size):
        lengths[width] = np.count_nonzero((thin == width) & (long >= 0.6 * ppm)) / width
    least = max(4, 0.06 * ppm)
    for width in range(int(0.5 * ppm), int(least) - 1, -1):
        window = slice(int(0.75 * width), int(1.3 * width) + 1)
        if lengths[window].sum() >= 6 * ppm:
            return int(window.start + np.argmax(lengths[window])), width
    return None


def _bars(solid, weight):
    """Every straight stroke of about the thickness of a wall."""
    lines = []
    least = 0.4 * weight
    for vertical in (False, True):
        grid = np.ascontiguousarray(solid.T if vertical else solid)
        span = max(3, round(1.5 * weight))
        run = cv2.morphologyEx(grid, cv2.MORPH_OPEN, np.ones((1, span), np.uint8))
        depth = solid_trace._runlen(np.ascontiguousarray(run.T)).T
        keep = ((run > 0) & (depth >= least) & (depth <= 1.6 * weight)).astype(np.uint8)
        keep = cv2.morphologyEx(keep, cv2.MORPH_OPEN, np.ones((1, max(3, round(weight))), np.uint8))
        _, _, stats, centres = cv2.connectedComponentsWithStats(keep, connectivity=4)
        for (x, _, w, h, area), (_, y) in zip(stats[1:].tolist(), centres[1:].tolist()):
            thick = area / w
            if w >= 1.5 * thick and h <= 2 * weight:
                lines.append(Line(vertical, round(y), x, x + w - 1, max(1, round(thick))))
    return lines


def _piers(solid, walls, weight):
    """Square pieces of wall between two windows, once in each direction."""
    lines = []
    # The panes run from one pier to the next.
    core = np.ones((max(3, round(0.6 * weight)),) * 2, np.uint8)
    solid = cv2.morphologyEx(solid, cv2.MORPH_OPEN, core)
    _, _, stats, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    for x, y, w, h, area in stats[1:].tolist():
        if 0.6 * weight <= min(w, h) and max(w, h) <= 1.8 * weight and area > 0.75 * w * h:
            if walls[y + h // 2, x + w // 2]:
                continue
            lines.append(Line(False, y + h // 2, x, x + w - 1, h))
            lines.append(Line(True, x + w // 2, y, y + h - 1, w))
    return lines


def _meets(line, tip, other, slack):
    """Whether a crossing wall stands at this end of a wall."""
    return (
        other.vertical != line.vertical
        and abs(other.axis - tip) <= slack + other.thickness / 2
        and other.start - slack <= line.axis <= other.end + slack
    )


def _settle(lines, slack):
    """Put wall ends on the axis of the wall they touch."""
    for line in lines:
        for side in ("start", "end"):
            tip = getattr(line, side)
            near = [o.axis for o in lines if _meets(line, tip, o, slack)]
            if near:
                setattr(line, side, min(near, key=lambda axis: abs(axis - tip)))
    return [line for line in lines if line.end > line.start]


def _held(sheet, lines, piers=()):
    """The bars that belong to a house. Heavy letters touch nothing and line up with no wall."""

    ppm, slack = sheet.ppm, sheet.slack

    def touch(a, b):
        return (
            a.vertical != b.vertical
            and a.start - slack <= b.axis <= a.end + slack
            and b.start - slack <= a.axis <= b.end + slack
        )

    def beside(line, wall):
        low, high = (line.end, wall.start) if wall.start > line.end else (wall.end, line.start)
        if high - low > WIDEST_WINDOW * ppm:
            return False
        if abs(wall.axis - line.axis) > near:
            # A wall drifts sideways on a sheet that lay a little askew. Only panes prove it.
            return _between(sheet, line, low + 1, high) == "window"
        if high - low <= WIDEST_BLANK * ppm:
            return True
        return _between(sheet, line, low + 1, high) in ("window", "sill")

    def aligned(line, wall):
        return (
            wall.vertical == line.vertical
            and abs(wall.axis - line.axis) <= slack
            and beside(line, wall)
        )

    near = max(2, slack / 3)
    sizes = [line.length + sum(o.length for o in lines if touch(line, o)) for line in lines]
    walls = [line for line, size in zip(lines, sizes) if size >= 1.5 * ppm]
    rest = [line for line, size in zip(lines, sizes) if size < 1.5 * ppm] + list(piers)
    fresh = walls
    while fresh:
        # Piers between windows hold on to each other, from the wall outwards.
        # The pier at a corner also begins the wall round the corner.
        fresh = [line for line in rest if any(aligned(line, o) for o in fresh)] or [
            line
            for line in rest
            if any(touch(line, wall) for wall in walls)
            and any(aligned(line, o) for o in rest if o is not line)
        ]
        walls = walls + fresh
        rest = [line for line in rest if line not in fresh]
    return walls


def _leaves(near, start, end, axis):
    """Whether two leaves, not always as wide, open from the two ends of a gap."""
    width = end - start
    shifts = range(-3, max(4, round(0.09 * width)), 2)

    def leaf(hinge, way, radius, side):
        return any(
            cad_openings._leaf(near, hinge + way * shift, axis, radius * grown, side, 0) >= 0.7
            and cad_openings._arc_fraction(
                near, hinge + way * shift, axis, radius * grown, way, side, 0
            )
            >= 0.7
            for shift in shifts
            for grown in (0.9, 0.95, 1.0, 1.05)
        )

    return any(
        leaf(start, 1, share * width, side) and leaf(end - 1, -1, (1 - share) * width, side)
        for side in (-1, 1)
        for share in (0.3, 0.35, 0.4, 0.45, 0.5, 0.55, 0.6, 0.65, 0.7)
    )


def _between(sheet, line, low, high, sure=False, strict=False):
    """What is drawn between two places on the axis of a wall.

    "leaf" is something like a door above a line that could be a pane as well. Old or shaded
    paper is grey itself and passes for a faint line, which helps to find a gap between walls.
    ``strict`` tells what stands in a gap that is known: only what is darker than the paper
    counts, and as a pane only what lies in the wall.
    """
    ppm, level = sheet.ppm, sheet.level
    plane = sheet.ink.T if line.vertical else sheet.ink
    half = max(2, round(0.75 * line.thickness))
    band = plane[max(0, line.axis - half) : line.axis + half + 1, low:high]
    if band.shape[1] < 3:
        return None
    paper = 0.0
    if strict:
        around = plane[max(0, line.axis - 2 * half) : line.axis + 2 * half + 1, low:high]
        paper = float(np.percentile(around, 20))
    marked = band > paper + max(45, 0.3 * level)
    rows = np.flatnonzero(marked.mean(axis=1) > 0.85)
    if strict:
        # A line further out is a step, or the edge of a floor.
        reach = 0.5 * line.thickness + max(2, 0.1 * line.thickness)
        rows = rows[np.abs(rows - min(line.axis, half)) <= reach]
    panes = 1 + int((np.diff(rows) > 1).sum()) if len(rows) else 0
    swing = None
    if 0.5 * ppm <= high - low <= 2.6 * ppm:
        reach = round(1.25 * (high - low)) + half
        top = max(0, line.axis - reach)
        left = max(0, low - half)
        faint = paper + max(60, 0.4 * level)
        near = plane[top : line.axis + reach + 1, left : high + half] > faint
        # The face of a wall beside the gap is no leaf.
        walls = sheet.walls.T if line.vertical else sheet.walls
        near &= walls[top : line.axis + reach + 1, left : high + half] == 0
        fill = max(3, round(0.12 * ppm))
        near &= cv2.morphologyEx(near.astype(np.uint8), cv2.MORPH_OPEN, np.ones((fill, fill))) == 0
        near = cv2.dilate(near.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        for face in (0, half // 2, half):
            leaf = cad_openings._swing(near, low - left, high - left, line.axis - top, face)
            # Letters pass for a leaf now and then, and no single leaf is as wide as a room.
            if leaf and (leaf[3] or high - low <= WIDEST_LEAF * ppm):
                swing = max(swing, leaf) if swing else leaf
        if not swing and _leaves(near, low - left, high - left, line.axis - top):
            return "door"
    if swing and swing[0] >= (1.9 if sure else 1.8 if panes else 1.2):
        return "door"
    if panes >= 2:
        return "window"
    if panes and swing and not sure:
        return "leaf"
    return "sill" if panes else "blank"


def _open(sheet, line, low, high):
    """The part of a gap that is not wall. A short jamb often stands before a door."""
    plane = sheet.solid.T if line.vertical else sheet.solid
    across = max(1, line.thickness // 4)
    strip = plane[line.axis - across : line.axis + across + 1, low:high]
    clear = np.flatnonzero(strip.min(axis=0) == 0) if strip.size else []
    return (low + int(clear[0]), low + int(clear[-1]) + 1) if len(clear) else (low, low)


def _next(sheet, bars, bar, way):
    """The gap from an end of a wall to what comes next: its size, the wall and whether
    that runs in the same line."""
    slack = sheet.slack
    line = bar.line
    tip = line.end if way > 0 else line.start
    across, along = [], []
    for o in bars:
        other = o.line
        if o is bar:
            continue
        if other.vertical != line.vertical:
            if other.start - slack <= line.axis <= other.end + slack:
                across.append((way * (other.axis - tip) - other.thickness / 2, o))
        elif abs(other.axis - line.axis) <= slack:
            along.append((way * ((other.start if way > 0 else other.end) - tip), o))
    across, along = ([x for x in found if x[0] > 0] for found in (across, along))
    wall = min(across, key=lambda x: x[0], default=None)
    piece = min(along, key=lambda x: x[0], default=None)
    # A piece in line may end on the axis of the wall that crosses it there.
    if piece and (not wall or piece[0] <= wall[0] + slack + wall[1].line.thickness):
        return *piece, True
    return (*wall, False) if wall else None


def _close(sheet, lines):
    """Carry every wall on to the next one where the drawing shows an opening."""
    ppm, slack = sheet.ppm, sheet.slack
    bars = [_Bar(replace(line)) for line in lines]

    def junction(line, tip):
        """A wall that crosses here once its own openings are closed."""
        return any(
            o.line.vertical != line.vertical
            and abs(o.line.axis - tip) <= slack
            and max(o.line.start - line.axis, line.axis - o.line.end) <= WIDEST_PASSAGE * ppm
            for o in bars
        )

    def step(patient):
        nonlocal bars
        for bar in bars:
            for side, way in (("start", -1), ("end", 1)):
                line = bar.line
                tip = getattr(line, side)
                if any(_meets(line, tip, o.line, slack) for o in bars if o is not bar):
                    continue
                ahead = _next(sheet, bars, bar, way)
                if not ahead or ahead[0] > WIDEST_WINDOW * ppm:
                    continue
                gap, o, same = ahead
                far = round(tip + way * gap)
                low, high = _open(sheet, line, min(tip, far) + 1, max(tip, far))
                if high - low < 0.35 * ppm:
                    kind = "wall"
                else:
                    kind = _between(sheet, line, low, high)
                    if kind is None or kind != "window" and high - low > WIDEST_PASSAGE * ppm:
                        continue
                    if kind == "blank" and not same:
                        # Nothing drawn up to a wall across: a passage, or the end of this wall.
                        if patient or junction(line, tip) or high - low > WIDEST_BLANK * ppm:
                            continue
                    if high - low <= 1.9 * ppm:
                        kind = _between(sheet, line, low, high, strict=True)
                    bar.gaps.append((kind, low, high))
                if same:
                    line.start = min(line.start, o.line.start)
                    line.end = max(line.end, o.line.end)
                    if o.line.length > line.length / 2:
                        line.axis = o.line.axis
                    line.thickness = max(line.thickness, o.line.thickness)
                    bar.gaps += o.gaps
                    bars = [item for item in bars if item is not o]
                else:
                    setattr(line, side, o.line.axis)
                return True
        return False

    for patient in (True, False):
        while step(patient):
            pass
    bars += _jogs(sheet, bars)
    return bars + _last_openings(sheet, bars)


def _jogs(sheet, bars):
    """The short pieces that join two walls end to end where a wall steps aside."""
    slack, reach = sheet.slack, 0.45 * sheet.ppm
    lines = [bar.line for bar in bars]
    found = []
    for i, one in enumerate(lines):
        for two in lines[:i]:
            aside = abs(one.axis - two.axis)
            if one.vertical != two.vertical or not slack < aside <= reach:
                continue
            for tip, other in ((one.end, two.start), (one.start, two.end)):
                if abs(tip - other) > reach:
                    continue
                tips = (one, tip), (two, other)
                if any(_meets(a, t, b, slack) for a, t in tips for b in lines):
                    continue
                low, high = sorted((one.axis, two.axis))
                middle = (tip + other) // 2
                thickness = min(one.thickness, two.thickness)
                found.append(_Bar(Line(not one.vertical, middle, low, high, thickness)))
                for line, end in ((one, tip), (two, other)):
                    setattr(line, "end" if end == line.end else "start", middle)
    return found


def _faces(one, two, left, right):
    """From the outer face of the wall on the left to the outer face of the one on the right."""
    low, high = sorted((one, two))
    return max(0, low - left.thickness // 2), high + right.thickness // 2 + 1


def _last_openings(sheet, bars):
    """Openings that fill the whole width between two crossing walls, in line with a wall."""
    ppm, slack = sheet.ppm, sheet.slack
    found = []
    for bar in bars:
        line = bar.line
        for tip, way in ((line.start, -1), (line.end, 1)):
            crossing = [
                o.line
                for o in bars
                if o.line.vertical != line.vertical
                and o.line.start - slack <= line.axis <= o.line.end + slack
            ]
            if any(
                o.line is not line
                and o.line.vertical == line.vertical
                and abs(o.line.axis - line.axis) <= slack
                and min(way * (o.line.start - tip), way * (o.line.end - tip)) < slack
                and max(way * (o.line.start - tip), way * (o.line.end - tip)) > slack
                for o in [*bars, *found]
            ):
                continue
            here = [o for o in crossing if _meets(line, tip, o, slack)]
            ahead = [o for o in crossing if way * (o.axis - tip) > slack and o not in here]
            if not here or not ahead:
                continue
            other = min(ahead, key=lambda o: way * (o.axis - tip))
            low, high = sorted((tip, other.axis))
            left, right = (here[0], other) if way > 0 else (other, here[0])
            low, high = low + left.thickness // 2 + 1, high - right.thickness // 2
            if not 0.5 * ppm <= high - low <= 1.2 * WIDEST_PASSAGE * ppm:
                continue
            jambs = low, high
            low, high = _open(sheet, line, low, high)
            if high - low < 0.5 * ppm:
                continue
            # At the edge of the house even a faint leaf counts: a hall is not open to the street.
            edge = any(
                not any(
                    o.line.vertical == line.vertical
                    and side * (o.line.axis - line.axis) > slack
                    and o.line.start < high
                    and o.line.end > low
                    for o in bars
                )
                for side in (-1, 1)
            )
            kind = _between(sheet, line, low, high, sure=not edge)
            if kind not in ("door", "leaf", "window"):
                # A door right at a corner takes the end of the wall that crosses there.
                wide = _open(sheet, line, *_faces(tip, other.axis, left, right))
                if wide != (low, high) and _between(sheet, line, *wide, sure=True) == "door":
                    kind, (low, high) = "door", wide
            # Without a leaf, a piece of wall on both sides shows that this is no corridor.
            stubs = min(low - jambs[0], jambs[1] - high) > 0.03 * ppm
            if kind in ("door", "leaf", "window") or kind and stubs:
                a, b = sorted((tip, other.axis))
                piece = Line(line.vertical, line.axis, a, b, line.thickness)
                if kind != "door" and high - low <= 1.9 * ppm:
                    kind = _between(sheet, line, low, high, sure=not edge, strict=True)
                found.append(_Bar(piece, [(kind, low, high)]))
    return found


def _houses(bars, slack):
    """Groups of walls that touch, the largest first."""
    names = list(range(len(bars)))
    for i, a in enumerate(bars):
        for j, b in enumerate(bars[:i]):
            one, two = a.line, b.line
            if one.vertical != two.vertical and (
                one.start - slack <= two.axis <= one.end + slack
                and two.start - slack <= one.axis <= two.end + slack
            ):
                old, new = names[i], names[j]
                names = [new if name == old else name for name in names]
    groups = [[bar for bar, n in zip(bars, names) if n == name] for name in set(names)]
    return sorted(groups, key=lambda group: -sum(bar.line.length for bar in group))


def _apart(ink, ppm):
    """The boxes of the separate drawings on a sheet, split where the paper is empty."""

    def cut(box, along):
        left, top, right, bottom = box
        part = ink[top:bottom, left:right] > 90
        marked = part.any(axis=0 if along else 1)
        empty = np.flatnonzero(np.diff(np.pad(~marked, 1).astype(np.int8)))
        edges = [0]
        for a, b in zip(empty[::2], empty[1::2]):
            if a > 0 and b < len(marked) and b - a >= 0.15 * ppm:
                edges.append(int(a + b) // 2)
        edges.append(len(marked))
        for a, b in zip(edges, edges[1:]):
            yield (left + a, top, left + b, bottom) if along else (left, top + a, right, top + b)

    h, w = ink.shape
    for column in cut((0, 0, w, h), True):
        yield from cut(column, False)


def _hollow(ink, ppm, faint):
    """The strips of paper between the two outlines of a wall, or None without any."""
    line = (ink > faint).astype(np.uint8)
    # The end of a wall at a door is often drawn as two ticks with paper between them.
    tick, gap = max(4, round(0.025 * ppm)), max(5, round(0.15 * ppm))
    ends = np.zeros_like(line)
    for a, b in (((1, tick), (1, gap)), ((tick, 1), (gap, 1))):
        strokes = cv2.morphologyEx(line, cv2.MORPH_OPEN, np.ones(a, np.uint8))
        ends |= cv2.morphologyEx(strokes, cv2.MORPH_CLOSE, np.ones(b, np.uint8))
    line |= ends
    paper = 1 - line
    count, names, stats, _ = cv2.connectedComponentsWithStats(paper, connectivity=4)
    depth = cv2.distanceTransform(paper, cv2.DIST_L2, 3)
    deepest = np.zeros(count, np.float32)
    np.maximum.at(deepest, names.ravel(), depth.ravel())
    length = stats[:, cv2.CC_STAT_AREA] / np.maximum(1, 2 * deepest)
    strip = (deepest <= 0.2 * ppm) & (deepest >= max(1.5, 0.012 * ppm)) & (length > 1.2 * deepest)
    strip[0] = False
    if not strip.any():
        return None
    # Two strips side by side are the panes of a window or the treads of a stair, not walls.
    panes = np.zeros(count, bool)
    long, short = stats[:, cv2.CC_STAT_WIDTH], stats[:, cv2.CC_STAT_HEIGHT]
    for grid, along, over in ((names, long, short), (names.T, short, long)):
        reach = max(4, round(0.03 * ppm))
        edge = grid[:-reach] * (grid[1 : 1 - reach] == 0)
        beyond = np.zeros_like(edge)
        for step in range(2, reach + 1):
            ahead = grid[step : len(grid) - reach + step]
            beyond = np.where(beyond == 0, ahead, beyond)
        pair = strip[edge] & strip[beyond]
        for side in (edge, beyond):
            shared = np.bincount(side[pair], minlength=count)
            panes |= (shared > 0.5 * along) & (along > 1.5 * over)
    strip &= ~panes
    solid = strip[names].astype(np.uint8)
    # Take the outlines in as well.
    grown = cv2.dilate(solid, np.ones((3, 3), np.uint8))
    for _ in range(max(1, round(0.02 * ppm))):
        grown = cv2.dilate(grown, np.ones((3, 3), np.uint8)) & (line | grown)
    return grown


def trace(ink, ppm, hollow=False):
    """Walls with their gaps, the largest house of a drawing; None without such walls."""
    if hollow:
        for faint in (60, 20):
            solid = _hollow(ink, ppm, faint)
            bars = None if solid is None else _traced(ink, ppm, 120.0, solid)
            if bars:
                return bars
        return None
    for level in _levels(ink):
        bars = _traced(ink, ppm, level, (ink >= level).astype(np.uint8))
        if bars:
            return bars
    return None


def _traced(ink, ppm, level, solid):
    found = _weight(solid, ppm)
    if found is None:
        return None
    weight, heavy = found
    slack = max(2, 0.6 * heavy)
    lines = _bars(solid, weight)
    if not 4 <= len(lines) <= 1500:
        return None
    sheet = _Sheet(ink, solid, _painted(solid.shape, lines), ppm, level, slack)
    lines = solid_trace._merge(solid_trace._snap_axes(lines, slack), 2)
    lines = _held(sheet, _settle(lines, slack), _piers(solid, sheet.walls, weight))
    if not 4 <= len(lines) <= 300:
        return None
    bars = _houses(_close(sheet, lines), slack)[0]
    return bars if _explained(solid, weight, [bar.line for bar in bars]) else None


def _painted(shape, lines, extra=2):
    walls = np.zeros(shape, np.uint8)
    for line in lines:
        half = line.thickness // 2 + extra
        plane = walls.T if line.vertical else walls
        plane[
            max(0, line.axis - half) : line.axis + half + 1,
            max(0, line.start - half) : line.end + half + 1,
        ] = 1
    return walls


def _explained(solid, weight, lines):
    """Whether nearly everything heavy in the house is one of its walls.

    Slanted and round walls are heavy too, and would be missing without a word.
    """
    xs0, ys0, xs1, ys1 = zip(*(line.coords() for line in lines))
    house = np.s_[min(ys0) : max(ys1) + 1, min(xs0) : max(xs1) + 1]
    size = max(2, round(0.6 * weight))
    heavy = cv2.morphologyEx(solid[house], cv2.MORPH_OPEN, np.ones((size, size), np.uint8)) > 0
    walls = _painted(solid.shape, lines, weight // 2 + 1)[house] > 0
    # A chimney is a block, far wider than any wall.
    block = np.ones((max(3, round(1.7 * weight)),) * 2, np.uint8)
    chimneys = cv2.morphologyEx(solid[house], cv2.MORPH_OPEN, block)
    walls |= cv2.dilate(chimneys, np.ones((2 * weight + 1,) * 2, np.uint8)) > 0
    return np.count_nonzero(heavy & ~walls) <= UNEXPLAINED * np.count_nonzero(heavy)


def storeys(ink, width_m, hollow=False):
    """The traced storeys of a sheet with their corner on it."""
    from . import vision

    ppm = 0.9 * ink.shape[1] / width_m / vision._abreast(ink)
    if not 12 <= ppm <= 400:
        return []
    found = []
    for left, top, right, bottom in _apart(ink, ppm):
        if min(right - left, bottom - top) > 2 * ppm:
            bars = trace(ink[top:bottom, left:right], ppm, hollow)
            if bars:
                found.append((left, top, bars))
    most = max((sum(b.line.length for b in bars) for _, _, bars in found), default=0)
    return [item for item in found if sum(b.line.length for b in item[2]) > 0.4 * most]


def _trimmed(bars, pieces, slack):
    """The walls without the parts that stand outside, such as the sides of an open porch."""
    result = []
    for bar in bars:
        line = bar.line
        spans = []
        for _, left, right, top, bottom in pieces:
            if line.vertical:
                left, right, top, bottom = top, bottom, left, right
            if top - 1 <= line.axis <= bottom + 1:
                spans.append((max(left, line.start), min(right, line.end)))
        spans = sorted(span for span in spans if span[1] - span[0] > 1)
        joined = []
        for a, b in spans:
            if joined and a <= joined[-1][1] + slack:
                joined[-1][1] = max(joined[-1][1], b)
            else:
                joined.append([a, b])
        for a, b in joined:
            gaps = [gap for gap in bar.gaps if a <= (gap[1] + gap[2]) / 2 <= b]
            result.append(_Bar(replace(line, start=a, end=b), gaps))
    return result


def _openings(floor, bars, ppm):
    """What each gap is, now that the rooms on both sides of it are known."""
    found, entry = [], False
    for index, bar in enumerate(bars):
        length = bar.line.length
        last = 0.0
        for kind, low, high in sorted(bar.gaps, key=lambda gap: gap[1]):
            low = max(last, low - bar.line.start)
            high = min(length, high - bar.line.start)
            width = (high - low) / ppm
            if width < 0.3:
                continue
            last = high
            offset = (low + high) / 2 / ppm
            x, y = orient.door_center(floor["walls"][index], offset)
            nx, ny = (0.35, 0) if bar.line.vertical else (0, 0.35)
            sides = [orient._room(floor, x + s * nx, y + s * ny) is not None for s in (-1, 1)]
            if all(sides):
                kind = "door" if kind in ("door", "leaf") else "passage"
            elif kind not in ("door", "leaf"):
                kind = kind if kind in ("window", "sill") else "window" if width > 1.6 else "blank"
            entry |= kind == "door" and not all(sides)
            found.append([index, kind, offset, width])
    openings, sills, leaves = [], [], entry
    for index, kind, offset, width in found:
        if kind in ("blank", "leaf"):
            # Where no door is drawn with a leaf, every way out of the house is a door.
            way = "passage" if leaves or width > 1.3 else "door"
            kind = ("window" if kind == "leaf" else way) if entry else "door"
            entry = True
        if kind == "sill":
            sills.append(len(openings))
            kind = "window"
        window = kind == "window"
        openings.append(
            dict(
                wall=index,
                kind=kind,
                offset=round(offset, 6),
                width=round(width, 6),
                sill=0.86 if window else 0,
                height=1.38 if window else 2.18,
            )
        )
    return openings, [] if entry else sills


def _treads(ink, floor, room):
    """Whether the lines in a room are the treads of a stair: evenly apart and one way only."""
    ppm = floor["px_per_m"]
    left, top = floor["source_box"][:2]
    x, y, w, h = (round(v * ppm) for v in room["rect"])
    inset = max(2, round(0.12 * ppm))
    part = ink[top + y + inset : top + y + h - inset, left + x + inset : left + x + w - inset]
    if min(part.shape) < 0.7 * ppm:
        return False
    ways = []
    for field in (part, part.T):
        marks = (field > 70).astype(np.uint8)
        run = cv2.morphologyEx(marks, cv2.MORPH_OPEN, np.ones((1, round(0.6 * ppm)), np.uint8))
        rows = np.flatnonzero(run.any(axis=1))
        starts = rows[np.diff(rows, prepend=-9) > 2]
        steps = np.diff(starts) / ppm
        best = count = 0
        for i, step in enumerate(steps):
            even = i and abs(step - steps[i - 1]) <= 0.15 * step
            count = (count + 1 if even else 1) if 0.18 <= step <= 0.36 else 0
            best = max(best, count)
        ways.append(best >= 4)
    return ways[0] != ways[1]


def _flights(ink, floor):
    """Where stairs are drawn: four or more treads one above the other, evenly apart.

    A stair in a hall has no room of its own; its treads still show where it stands."""
    ppm = floor["px_per_m"]
    left, top, wide, deep = (round(v) for v in floor["source_box"])
    part = (ink[top : top + deep, left : left + wide] > 70).astype(np.uint8)
    # Below 15 pixels a metre the treads of a stair run into one another.
    if ppm < 15 or min(part.shape) < ppm:
        return []
    found = []
    for turned, field in ((False, part), (True, part.T)):
        run = cv2.morphologyEx(field, cv2.MORPH_OPEN, np.ones((1, round(0.6 * ppm)), np.uint8))
        count, _, stats, _ = cv2.connectedComponentsWithStats(run, connectivity=8)
        lines = sorted(
            (y + h / 2, x, x + w) for x, y, w, h, _ in stats[1:count]
            if h <= max(3, 0.09 * ppm) and 0.6 * ppm <= w + 1 and w <= 1.8 * ppm
        )
        used = set()
        for first in range(len(lines)):
            if first in used:
                continue
            chain = [first]
            for n in range(first + 1, len(lines)):
                y, a, b = lines[n]
                last, c, d = lines[chain[-1]]
                step = (y - last) / ppm
                if step > 0.36:
                    break
                shared = min(b, d) - max(a, c)
                if step < 0.17 or n in used or shared < 0.75 * max(b - a, d - c):
                    continue
                if len(chain) > 1:
                    before = (last - lines[chain[-2]][0]) / ppm
                    if abs(step - before) > 0.25 * before:
                        continue
                chain.append(n)
            if len(chain) < 4:
                continue
            used.update(chain)
            low, high = (np.median([lines[n][k] for n in chain]) for k in (1, 2))
            y, end = lines[chain[0]][0], lines[chain[-1]][0]
            rect = (y, low, end - y, high - low) if turned else (low, y, high - low, end - y)
            found.append([round(float(v) / ppm, 3) for v in rect])
    return found


def _by_drawing(ink, floor):
    """Name the rooms without a title that hold a stair or a toilet."""
    rooms = floor["rooms"]
    for cell in wing.toilet_rooms(255 - ink, floor):
        # In a larger room round letters pass for a bowl.
        if rooms[cell]["rect"][2] * rooms[cell]["rect"][3] <= 2.5:
            rooms[cell].update(name="WC", kind="bath")
    for room in rooms:
        small = room["rect"][2] * room["rect"][3] <= 14
        if room["kind"] == "other" and small and _treads(ink, floor, room):
            room.update(name="Merdiven", kind="stairs")


def _living(rooms):
    """The one large room of a house is its living room, also when only DINING could be read."""
    sizes = {}
    for room in rooms:
        key = room["kind"], room["name"]
        sizes[key] = sizes.get(key, 0) + room["rect"][2] * room["rect"][3]
    unread = max((size for (kind, _), size in sizes.items() if kind == "other"), default=0)
    dining = max((key for key in sizes if key[0] == "dining"), key=sizes.get, default=None)
    if not dining or sizes[dining] < 20 or unread > 10 or any(k == "living" for k, _ in sizes):
        return
    for room in rooms:
        if (room["kind"], room["name"]) == dining:
            room.update(kind="living", name="Salon")


def _entrance(floor, sills):
    """A house has a way in. Without a leaf it is the gap with a single line across, a doorstep."""
    best = None
    for index in sills:
        opening = floor["openings"][index]
        if not 0.7 <= opening["width"] <= 2.0:
            continue
        x, y = orient.door_center(floor["walls"][opening["wall"]], opening["offset"])
        beside = ((0.35, 0), (-0.35, 0), (0, 0.35), (0, -0.35))
        rooms = filter(None, (orient._room(floor, x + dx, y + dy) for dx, dy in beside))
        likely = ("hall", "stairs", "living", "other", "kitchen")
        ranks = [likely.index(room["kind"]) for room in rooms if room["kind"] in likely]
        order = min(ranks, default=len(likely)), abs(opening["width"] - 0.95)
        if best is None or order < best[0]:
            best = order, opening
    if best:
        best[1].update(kind="door", sill=0, height=2.18)


def _cells(bars):
    """The walls, their bounds and the closed pieces of floor between them."""
    from . import vision

    lines = [bar.line for bar in bars]
    xs0, ys0, xs1, ys1 = zip(*(line.coords() for line in lines))
    bounds = (min(xs0), min(ys0), max(xs1), max(ys1))
    return lines, bounds, *vision._rooms(lines, bounds)


def _flues(bars, pieces, bounds, width_m):
    """The walls that only go round a flue, a closed cell far too small for a room, and the
    pieces of floor without it."""
    ppm = (bounds[2] - bounds[0]) / width_m
    cells = {}
    for label, left, right, top, bottom in pieces:
        cells.setdefault(label, []).append((left, right, top, bottom))
    found, tiny = [], set()
    for label, parts in cells.items():
        if sum((r - l) * (b - t) for l, r, t, b in parts) >= 0.45 * ppm * ppm:
            continue
        tiny.add(label)
        left, right = min(p[0] for p in parts), max(p[1] for p in parts)
        top, bottom = min(p[2] for p in parts), max(p[3] for p in parts)
        for bar in bars:
            u, v, r, t = bar.line.coords()
            slack = bar.line.thickness
            within = left - slack <= u and r <= right + slack
            within = within and top - slack <= v and t <= bottom + slack
            if within and not bar.gaps:
                found.append(bar)
    return found, [piece for piece in pieces if piece[0] not in tiny]


def _without_guesses(bars, pieces, ppm):
    """The walls without the wide gaps inside the house that are no openings.

    The side of a chimney or closet points across the room, and the walls on both sides of
    a hall may lie in one line. Between them letters, treads and dashed furniture pass for
    a door or for panes.
    """

    def bare(line, low, high):
        """Whether a gap runs from one crossing wall to the next, with no piece of wall."""
        reach = 0.12 * ppm
        return all(
            any(
                o.line.vertical != line.vertical
                and abs(o.line.axis - tip) <= reach + o.line.thickness / 2
                and o.line.start - reach <= line.axis <= o.line.end + reach
                for o in bars
            )
            for tip in (low, high)
        )

    def guessed(line, solid, kind, low, high):
        width = high - low
        if width <= WIDEST_LEAF * ppm:
            return False
        if width > 2 * solid:
            return True
        wide = kind == "door" and width > 1.9 * ppm
        return (wide or kind in ("window", "leaf")) and bare(line, low, high)

    def indoors(line, middle):
        spots = [(line.axis + side * 0.35 * ppm, middle) for side in (-1, 1)]
        if not line.vertical:
            spots = [spot[::-1] for spot in spots]
        return all(
            any(l <= x <= r and t <= y <= b for _, l, r, t, b in pieces) for x, y in spots
        )

    result = []
    for bar in bars:
        line = bar.line
        solid = line.length - sum(high - low for _, low, high in bar.gaps)
        wrong = sorted(
            (low, high)
            for kind, low, high in bar.gaps
            if guessed(line, solid, kind, low, high) and indoors(line, (low + high) / 2)
        )
        if not wrong:
            result.append(bar)
            continue
        start = line.start
        for low, high in [*wrong, (line.end, line.end)]:
            if low - start > 2:
                gaps = [gap for gap in bar.gaps if start <= gap[1] and gap[2] <= low]
                result.append(_Bar(replace(line, start=start, end=low), gaps))
            start = high
    return result


def _slits(pieces, ppm):
    """Whether the outlines of the walls were taken for walls: many cells no wider than one."""
    wide = {}
    for label, left, right, top, bottom in pieces:
        wide[label] = max(wide.get(label, 0), min(right - left, bottom - top))
    return 3 * sum(size < 0.35 * ppm for size in wide.values()) > len(wide)


def _hole(pieces, ppm):
    """Square metres of the largest place that lies between rooms and is none itself."""
    if not pieces:
        return 0
    cell = 0.1 * ppm
    edges = np.array([piece[1:] for piece in pieces]) / cell
    edges = np.rint(edges - edges.min(axis=0)[[0, 0, 2, 2]]).astype(int)
    rooms = np.zeros((edges[:, 3].max(), edges[:, 1].max()), bool)
    for left, right, top, bottom in edges:
        rooms[top:bottom, left:right] = True

    def between(grid):
        after = np.maximum.accumulate(grid[:, ::-1], axis=1)[:, ::-1]
        return np.maximum.accumulate(grid, axis=1) & after

    empty = ~rooms & (between(rooms) | between(rooms.T).T)
    stats = cv2.connectedComponentsWithStats(empty.astype(np.uint8), connectivity=4)[2]
    return 0.01 * max(stats[1:, cv2.CC_STAT_AREA], default=0)


def _area(pieces):
    return sum((right - left) * (bottom - top) for _, left, right, top, bottom in pieces)


def read(ink, scale, width_m, hollow=False):
    """A plan of the sheet from its filled walls, or None when they close no rooms."""
    from . import vision

    traced = []
    for left, top, bars in storeys(ink, width_m, hollow):
        lines, bounds, pieces, fallback = _cells(bars)
        if fallback:
            return None
        fewer = _without_guesses(bars, pieces, (bounds[2] - bounds[0]) / width_m)
        if len(fewer) >= 4:
            plain = _cells(fewer)
            if not plain[3] and plain[1] == bounds and _area(plain[2]) >= 0.99 * _area(pieces):
                bars, (lines, bounds, pieces, _) = fewer, plain
        flues, others = _flues(bars, pieces, bounds, width_m)
        if len(others) < len(pieces):
            left_over = [bar for bar in bars if not any(bar is flue for flue in flues)]
            alone = _cells(left_over)
            if not alone[3] and _area(alone[2]) >= _area(others):
                bars, (lines, bounds, pieces, _) = left_over, alone
            else:
                # The flue stands in an outer wall, which needs its sides.
                pieces = others
        if _slits(pieces, (bounds[2] - bounds[0]) / width_m):
            return None
        # Walls that close no room show that one is missing.
        inside = sum(bar.line.length for bar in _trimmed(bars, pieces, 2))
        total = sum(line.length for line in lines)
        ppm = (bounds[2] - bounds[0]) / width_m
        # So does an empty place between the rooms with walls of its own. A courtyard has none.
        lost = total - inside > 4 * ppm and _hole(pieces, ppm) >= 8
        open_ = inside < (1 - UNEXPLAINED) * total
        traced.append((left, top, bars, bounds, vision._compact(pieces), open_, lost))
    if not traced:
        return None
    ppm = max(bounds[2] - bounds[0] for _, _, _, bounds, *_ in traced) / width_m
    stacked = []
    for index, (left, top, bars, (x, y, a, b), pieces, open_, lost) in enumerate(traced):
        bars = _trimmed(bars, pieces, 2)
        names = {}

        def metres(value):
            return round(float(value) / ppm, 6)

        floor = dict(
            name=f"{index}. Kat" if index else "Zemin",
            height=3.05,
            walls=[
                [metres(u - x), metres(v - y), metres(r - x), metres(t - y), thick]
                for bar in bars
                for u, v, r, t in [bar.line.coords()]
                for thick in [min(3, max(0.01, metres(bar.line.thickness)))]
            ],
            rooms=[
                dict(
                    name=names.setdefault(label, f"Oda {len(names) + 1}"),
                    kind="other",
                    rect=[metres(l - x), metres(t - y), metres(r - l), metres(d - t)],
                )
                for label, l, r, t, d in pieces
            ],
            openings=[],
            items=[],
            px_per_m=ppm,
            source_box=[left + x, top + y, a - x, b - y],
        )
        if open_:
            floor["approximate"] = True
        floor["openings"], sills = _openings(floor, bars, ppm)
        floor["rooms"] = refine(255 - ink, floor, read_rooms(255 - ink, floor, index))
        _by_drawing(ink, floor)
        flights = _flights(ink, floor)
        if flights:
            floor["treads"] = flights
        if not index:
            _living(floor["rooms"])
            _entrance(floor, sills)
        for cell, hint in cues(ink, floor).items():
            floor["rooms"][cell]["layout_hint"] = hint
        floor["px_per_m"] = round(ppm / scale, 6)
        floor["source_box"] = [round(float(v) / scale, 3) for v in floor["source_box"]]
        stacked.append((floor, [f"{floor['name']} · {vision.LOST}"] if lost else []))
    notes = [
        "Ölçek en geniş katın dış sınırlarından hesaplandı. Genişliği ve kat sırasını doğrulayın.",
        "Yalnızca yatay ve dikey duvarlar okundu. Duvarları ve oda sınırlarını çizimle karşılaştırın.",
        "Oda adları, merdiven, teras ve açıklıklar tahminidir. Özellikle giriş kapısını kontrol edin.",
    ]
    try:
        return vision._stack(notes, stacked)
    except ValueError:
        return None
