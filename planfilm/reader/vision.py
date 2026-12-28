"""Local axis-aligned tracing with overlays reported in source pixels."""

import re
from pathlib import Path

import cv2
import numpy as np

from planfilm.agents.contract import number, require, validate
from planfilm.shared import orient
from planfilm.shared.image import read_image as _read_image

from . import boards, cad_openings, cut_corners, double_lines, hatched_walls, ink_rescue, page, wing
from .apertures import detect_openings
from .compact_rooms import refine
from .overhead import settle
from .room_reader import name_kitchen, read_rooms, reuse_windows_ocr
from .structure import Line as _Line
from .structure import balconies, detail, expanded
from .symbols import cues
from .threshold_lines import clean_thresholds

PRINTED = 45  # pixels per metre at which a small printed plan is read well
DOORWAY = 2.0  # widest gap in a wall that still parts two rooms, in metres
CUT_CORNER = (
    "Eğik duvarla kesilen köşe düz köşe olarak okundu. Eğik duvardaki pencere ve kapı alınmadı; "
    "köşeyi çizimle karşılaştırın."
)


def _load(path):
    image, scale = _read_image(path, 3200)
    gray = np.asarray(image.convert("L"))
    if np.median(gray) < 128:
        gray = 255 - gray
    return 255 - gray, scale


def _mostly_diagonal(ink):
    """A rotated outline can otherwise produce small spurious corner panels."""
    step = max(1, max(ink.shape) // 1000)
    preview = ink[::step, ::step]
    span = max(12, round(max(preview.shape) * 0.14))
    lines = cv2.HoughLinesP(
        cv2.Canny(preview, 60, 130), 1, np.pi / 180, span // 2, minLineLength=span, maxLineGap=3
    )
    if lines is None or len(lines) < 2:
        return False
    lines = lines.reshape(-1, 4)
    dx, dy = np.abs(lines[:, :2] - lines[:, 2:]).T
    return np.mean(np.minimum(dx, dy) > 0.04 * np.maximum(dx, dy)) > 0.65


def _odd(n):
    return max(1, int(n) | 1)


def _strips(ink, vertical, unit, fine=False):
    """Seed long straight ink runs, then grow across their hatched interiors."""
    field = ink.T.copy() if vertical else ink
    width = _odd(unit * 0.007)
    height = 1 if fine else _odd(unit * 0.004)
    length = _odd(unit * (0.095 if fine else 0.041))
    minimum = 1 if fine else max(2, round(unit * 0.0047))

    def bands(h, threshold, span):
        binary = (cv2.blur(field, (width, h)) >= threshold).astype(np.uint8)
        joined = cv2.morphologyEx(
            binary, cv2.MORPH_CLOSE, np.ones((1, _odd(unit * 0.005)), np.uint8)
        )
        return cv2.morphologyEx(joined, cv2.MORPH_OPEN, np.ones((1, _odd(span)), np.uint8))

    seeds = bands(height, 92, length)
    support = bands(min(height, 3), 57, length // 2)
    changes = np.diff(seeds.astype(np.int8), axis=1, prepend=np.int8(0), append=np.int8(0))
    rows, starts = np.where(changes == 1)
    _, ends = np.where(changes == -1)
    radius = max(12, round(unit * (0.08 if fine else 0.035)))
    for idx in np.argsort(starts - ends, kind="stable")[:20000]:
        row, start, end = int(rows[idx]), int(starts[idx]), int(ends[idx])
        size = end - start
        if seeds[row, start:end].sum() < size * 0.7:
            continue
        lo = hi = row
        while lo and row - lo < radius and support[lo - 1, start:end].sum() > size * 0.67:
            lo -= 1
        while (
            hi + 1 < len(field)
            and hi - row < radius
            and support[hi + 1, start:end].sum() > size * 0.67
        ):
            hi += 1
        seeds[max(0, lo - 3) : hi + 4, max(0, start - 6) : end + 6] = 0
        thick = hi - lo + 1
        if not minimum <= thick <= min(radius, size * 0.38):
            continue
        # Stair treads and hatch patterns also make long runs. A wall must
        # contrast with the neighbouring paper on at least one side.
        before = field[max(0, lo - width) : max(0, lo - 2), start:end]
        after = field[hi + 3 : hi + width + 1, start:end]
        a = before.mean() if before.size else 0
        b = after.mean() if after.size else 0
        if min(a, b) < 68 and field[lo : hi + 1, start:end].mean() > (a + b) / 2 + 27:
            yield _Line(vertical, round((lo + hi) / 2), start, end - 1, thick)


def _joins(line, other, gap):
    gap = max(gap, (max(line.thickness, other.thickness) + 1) // 2)
    return (
        line.vertical != other.vertical
        and line.start - gap <= other.axis <= line.end + gap
        and other.start - gap <= line.axis <= other.end + gap
    )


def _panels(ink, fine=False):
    """Keep intersecting linework and separate disjoint plans by whitespace."""
    unit = min(ink.shape)
    gap = max(3, round(unit * 0.016))
    candidates = []
    for direction in (False, True):
        for line in _strips(ink, direction, unit, fine):
            if any(
                old.vertical == direction
                and abs(old.axis - line.axis) <= gap * 0.65
                and old.start - gap <= line.start
                and old.end + gap >= line.end
                for old in candidates
            ):
                continue
            candidates.append(line)
            if len(candidates) > 450:
                raise ValueError("Çok fazla çizgi var. Planı kırpıp yeniden deneyin.")
    # Align near-collinear runs on opposite sides of a doorway. Keep the
    # original runs separate so the wall geometry retains visible gaps.
    for i, line in enumerate(candidates):
        for old in candidates[:i]:
            distance = max(old.start - line.end, line.start - old.end)
            if (
                old.vertical == line.vertical
                and abs(old.axis - line.axis) <= gap / 3
                and distance < unit * 0.1
            ):
                line.axis = old.axis
                break
    connected = []
    for line in candidates:
        crosses = [o for o in candidates if _joins(line, o, gap)]
        if not crosses:
            continue
        left = min(crosses, key=lambda x: abs(x.axis - line.start))
        right = min(crosses, key=lambda x: abs(x.axis - line.end))
        if abs(left.axis - line.start) <= max(gap, (left.thickness + 1) // 2):
            line.start = left.axis
        if abs(right.axis - line.end) <= max(gap, (right.thickness + 1) // 2):
            line.end = right.axis
        if line.length > gap and (len(crosses) > 1 or line.length > unit * 0.07):
            connected.append(line)

    def groups(lines, axis):
        spans = []
        for line in sorted(lines, key=lambda line: line.coords()[axis]):
            begin, finish = line.coords()[axis::2]
            if not spans or begin > spans[-1][0] + 2 * gap:
                spans.append([finish, []])
            spans[-1][0] = max(spans[-1][0], finish)
            spans[-1][1].append(line)
        return [group for _, group in spans]

    for row in groups(connected, 1):
        for panel in groups(row, 0):
            if min(sum(line.vertical == v for line in panel) for v in (True, False)) < 2:
                continue
            x0, y0, x1, y1 = zip(*(line.coords() for line in panel))
            bounds = min(x0), min(y0), max(x1), max(y1)
            if min(bounds[2] - bounds[0], bounds[3] - bounds[1]) > unit * 0.105:
                yield bounds, panel


def _doorways(lines, ppm):
    """Lines across door-wide gaps in walls, to tell the rooms on both sides apart."""

    def crossing(line, at):
        return any(
            other.vertical != line.vertical
            and abs(other.axis - at) <= 0.15 * ppm
            and other.start - 0.1 * ppm <= line.axis <= other.end + 0.1 * ppm
            for other in lines
        )

    closed = []
    for line in lines:
        for end, sign in ((line.end, 1), (line.start, -1)):
            if crossing(line, end):
                continue
            stops = [
                sign * (at - end)
                for other in lines
                for at in (
                    [other.start if sign > 0 else other.end]
                    if other.vertical == line.vertical
                    and abs(other.axis - line.axis) <= 0.05 * ppm
                    else [other.axis]
                    if other.vertical != line.vertical
                    and other.start - 0.1 * ppm <= line.axis <= other.end + 0.1 * ppm
                    else []
                )
                if 0.5 * ppm <= sign * (at - end) <= DOORWAY * ppm
            ]
            if stops:
                low, high = sorted((end, end + sign * min(stops)))
                closed.append(_Line(line.vertical, line.axis, low, high, 1))
    return closed


def _rooms(lines, bounds):
    """Flood the arrangement of wall axes, then tile each enclosed component."""
    x0, y0, x1, y1 = bounds
    axes = [[x0, x1], [y0, y1]]
    for line in lines:
        axes[0 if line.vertical else 1].append(line.axis)
    xs, ys = [sorted(set(a)) for a in axes]
    rows, cols = len(ys) - 1, len(xs) - 1
    # Cell centres lie on even indices. Edges are open by default, including
    # those leading into the padded exterior of the drawing.
    grid = np.ones((rows * 2 + 3, cols * 2 + 3), np.uint8)
    grid[1::2, 1::2] = 0
    bridge = max(x1 - x0, y1 - y0) * 0.055
    for vertical, across, along in ((True, xs, ys), (False, ys, xs)):
        for i, pos in enumerate(across):
            # Close doorway-sized gaps for room detection only. The actual
            # wall segments and their exposed ends remain editable.
            intervals = []
            for line in lines:
                if line.vertical != vertical or line.axis != pos:
                    continue
                joints = [other.axis for other in lines if _joins(line, other, bridge)]
                start = max((x for x in joints if x <= line.start), default=line.start)
                end = min((x for x in joints if x >= line.end), default=line.end)
                if line.start - start > bridge:
                    start = line.start
                if end - line.end > bridge:
                    end = line.end
                intervals.append((start, end))
            for j, (low, high) in enumerate(zip(along, along[1:])):
                coverage = sum(max(0, min(high, b) - max(low, a)) for a, b in intervals)
                if coverage >= (high - low) * 0.65:
                    (grid if vertical else grid.T)[2 * j + 2, 2 * i + 1] = 0
    _, labels = cv2.connectedComponents(grid, connectivity=4)
    outside = labels[0, 0]
    pieces, last_strip = [], {}
    for j in range(rows):
        i = 0
        while i < cols:
            label = labels[j * 2 + 2, i * 2 + 2]
            start = i
            while i < cols and labels[j * 2 + 2, i * 2 + 2] == label:
                i += 1
            if label == outside:
                continue
            key = (label, xs[start], xs[i])
            previous = last_strip.get(key)
            if previous and previous[4] == ys[j]:
                previous[4] = ys[j + 1]
            else:
                last_strip[key] = [*key, ys[j], ys[j + 1]]
                pieces.append(last_strip[key])
    area = sum((b - a) * (d - c) for _, a, b, c, d in pieces)
    # A narrow L-shaped building can occupy little of its bounding box.
    # Preserve it if enclosed cells still span both axes.
    covers_extent = (
        pieces
        and (
            min(r[1] for r in pieces),
            min(r[3] for r in pieces),
            max(r[2] for r in pieces),
            max(r[4] for r in pieces),
        )
        == bounds
    )
    if not covers_extent and area < (x1 - x0) * (y1 - y0) * 0.42:
        return [[1, x0, x1, y0, y1]], True
    return pieces, False


def _incomplete_outline(lines, pieces, ppm):
    """Check how much of the wall network lies outside every enclosed cell.

    An enclosed bathroom or a few bedrooms can pass the area test even when
    the entire hall is open to the exterior. Measure wall support rather than
    rectangular area so a fully enclosed L plan is not penalised for its void.
    """
    total = covered = 0
    for line in lines:
        pad = max(line.thickness, 0.20 * ppm)
        spans = []
        for _, left, right, top, bottom in pieces:
            if line.vertical:
                left, right, top, bottom = top, bottom, left, right
            if top - pad <= line.axis <= bottom + pad:
                spans.append((left - pad, right + pad))
        cursor = line.start
        for a, b in sorted(spans):
            start, end = max(cursor, a), min(b, line.end)
            if end > start:
                covered += end - start
                cursor = end
        total += line.length
    # Allow short returns, porch posts and dimension strokes outside rooms.
    return total - covered > max(2 * ppm, 0.15 * total)


def _close_wings(ink, bounds, lines, virtual, zones, pieces, ppm):
    """Add a wing's missing outer side only when the drawing shows it.

    Each proposal from ``wing.candidates`` is kept only if the flood fill then
    encloses exactly that wing. A wall closure becomes a real wall (openings
    are detected on it later); an open deck gets a room-only divider and a
    separate terrace zone. Returns updated ``lines, virtual, pieces, closed``.
    """
    closed = []
    for item in wing.candidates(ink, lines, pieces, ppm):
        real = [*lines, item.line] if item.wall else lines
        extra = virtual if item.wall else [*virtual, item.line]
        trial, fallback = _rooms(real + extra, bounds)
        if fallback or not wing.accepts(item, pieces, trial, ppm):
            continue
        lines, virtual, pieces = real, extra, trial
        if not item.wall:
            x0, y0, x1, y1 = item.zone
            pad = max(1, round(0.05 * ppm))
            zones[(x0 - pad, y0 - pad, x1 + pad, y1 + pad)] = ("Balkon", "terrace")
        closed.append(item)
    return lines, virtual, pieces, closed


def _compact(pieces):
    """Retile stepped rooms around their full-height core, without changing area."""
    by_label = {}
    for piece in pieces:
        by_label.setdefault(piece[0], []).append(piece)
    result = []
    for label, parts in by_label.items():
        if len(parts) < 2 or any(a[4] != b[3] for a, b in zip(parts, parts[1:])):
            result.extend(parts)
            continue
        left = max(r[1] for r in parts)
        right = min(r[2] for r in parts)
        top, bottom = parts[0][3], parts[-1][4]
        if (right - left) * (bottom - top) <= max((b - a) * (d - c) for _, a, b, c, d in parts):
            result.extend(parts)
            continue
        result.append([label, left, right, top, bottom])
        for _, a, b, c, d in parts:
            if a < left:
                result.append([label, a, left, c, d])
            if right < b:
                result.append([label, right, b, c, d])
    return result


def _origin(bounds, panels):
    """Keep setbacks visible where plans share a row or column on paper."""
    offsets = []
    for axis in (0, 1):
        start, end = bounds[axis::2]
        offset = start
        for other, _ in panels:
            a, b = other[axis::2]
            overlap = min(end, b) - max(start, a)
            if overlap >= 0.8 * min(end - start, b - a):
                offset = min(offset, a)
        offsets.append(offset)
    return offsets


class _NoPanel(ValueError):
    """No connected wall group. A sparse double-line drawing may still be readable."""


def _sheet(ink, width_m):
    panels = list(_panels(ink)) or list(_panels(ink, fine=True))
    if not panels:
        raise _NoPanel("Duvarlar ayırt edilemedi. Net ve düz bir kat planı seçin.")
    if len(panels) > 12:
        raise ValueError("Projede en fazla 12 kat olabilir.")
    fine = list(_strips(ink, True, min(ink.shape), True))
    decks = balconies(ink, panels, fine)
    panels = [(expanded(box, deck), lines) for (box, lines), deck in zip(panels, decks)]
    ppm = max(box[2] - _origin(box, panels)[0] for box, _ in panels) / width_m
    return panels, decks, ppm


def _working_scale(ink, scale, width_m):
    """Give small symbols a consistent stroke width on dense technical sheets."""
    sheet = panels, decks, ppm = _sheet(ink, width_m)
    if 23 <= ppm < 37 and any(decks) and max(len(lines) for _, lines in panels) >= 10:
        factor = min(41 / ppm, 3200 / max(ink.shape))
        if factor >= 1.1:
            enlarged = cv2.resize(ink, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
            if ppm < 32:
                blur = cv2.GaussianBlur(enlarged, (3, 3), 0.95)
                enlarged = cv2.addWeighted(enlarged, 1.55, blur, -0.55, 0)
            try:
                retry = _sheet(enlarged, width_m)
            except ValueError:
                return ink, scale, sheet
            # Reject a split, lost balcony or changed crop on any floor.
            if len(retry[0]) == len(panels) and all(
                set(old).issubset(new)
                and all(abs(x - y / factor) <= 0.25 * ppm for x, y in zip(a, b))
                for (a, _), (b, _), old, new in zip(panels, retry[0], decks, retry[1])
            ):
                return enlarged, scale * factor, retry
    return ink, scale, sheet


def _prefer_pairs(bounds, lines, ppm):
    """Keep existing closed plans with substantial wall strokes."""
    if len(lines) < 4:
        return True
    # A sheet scale dominated by single hairlines often picked dimensions
    # or stairs instead of the walls. Otherwise preserve closed room outlines.
    if np.median([line.thickness for line in lines]) < max(2.5, 0.055 * ppm):
        return True
    _, approximate = _rooms(lines, bounds)
    return approximate


def _rescue(native, width_m, panels, decks, ppm, factor):
    """Read a fragmented hairline CAD outline as one building, only with evidence.

    Solid tracing can split one fine outline into several panels at its door
    gaps. The paired envelope replaces them only when it encloses every
    fragment, adds little beyond them and closes at least two rooms, so
    disjoint storeys, balconies and good solid tracings stay as they were.
    ``factor`` converts panel pixels to ``native`` pixels.
    """
    # A single panel keeps the existing guard; several panels must nest below.
    if len(panels) == 1 and (any(decks) or not _prefer_pairs(*panels[0], ppm)):
        return None
    found = double_lines.trace_outline(native, width_m)
    if found is None:
        return None
    bounds, lines, gaps = found
    pieces, approximate = _rooms(lines, bounds)
    if approximate or len({piece[0] for piece in pieces}) < 2:
        return None
    if panels:
        pad = 0.5 * (bounds[2] - bounds[0]) / width_m
        x0, y0, x1, y1 = bounds[0] - pad, bounds[1] - pad, bounds[2] + pad, bounds[3] + pad
        total = inside = 0.0
        extent = []
        for _, panel in panels:
            for line in panel:
                a, b, c, d = (v / factor for v in line.coords())
                extent.append((a, b, c, d))
                length = max(c - a, d - b, 1)
                total += length
                inside += length * (x0 <= a and c <= x1 and y0 <= b and d <= y1)
        if not total or inside < 0.9 * total:
            return None
        ux0, uy0 = min(e[0] for e in extent), min(e[1] for e in extent)
        ux1, uy1 = max(e[2] for e in extent), max(e[3] for e in extent)
        # A sheet border around separate storeys is far larger than its contents.
        area = (bounds[2] - bounds[0]) * (bounds[3] - bounds[1])
        if area > 1.6 * max(1.0, (ux1 - ux0) * (uy1 - uy0)):
            return None
    return bounds, lines, gaps


def _recover_fills(ink, width_m, panels, decks, ppm):
    """Retry broken enclosures without replacing a good floor or changing its scale."""
    failed = {i for i, (box, lines) in enumerate(panels) if not decks[i] and _rooms(lines, box)[1]}
    if panels and not failed:
        return None
    retry = ink_rescue.rescue(ink, width_m)
    if not retry:
        return None
    mask, traced, edges, density = retry
    if len(traced) != (len(panels) or 1):
        return None
    if len(traced) == 1:
        return traced, edges, density, {0: mask}
    # A different number/order or scale of panels could shift an already
    # accepted floor. Match in source pixels, using the original common scale.
    if abs(density - ppm) > 0.03 * ppm:
        return None
    recovered = {}
    updated, balconies = list(panels), list(decks)
    for index in failed:
        old = panels[index][0]
        box, lines = traced[index]
        if any(abs(x - y) > 0.25 * ppm for x, y in zip(old, box)):
            continue
        if _rooms(lines + ink_rescue.bridges(mask, lines, ppm), box)[1]:
            continue
        updated[index], balconies[index] = traced[index], edges[index]
        recovered[index] = mask
    return updated, balconies, ppm, recovered


@reuse_windows_ocr()
def analyze(path: str | Path, width_m: float = 12.0) -> dict:
    """Trace a drawing, scaling every storey by the widest plan's span."""
    plan = number_twins(_analyze(path, width_m))
    settle(plan["floors"])
    if not any(room["kind"] == "kitchen" for floor in plan["floors"] for room in floor["rooms"]):
        ink, scale = _load(path)
        name_kitchen(255 - ink, plan["floors"][0], scale)
    return plan


def number_twins(plan):
    """Give separate rooms that share one printed title their own names.

    The Studio and the contract treat cells with the same name as one room. Three
    walled bedrooms all read as "Yatak odası" must not become one 39 m² zone, so
    the second and later rooms in reading order become "Yatak odası 2", "… 3".
    Cells of one room tiled into several rectangles (not separated by a wall)
    keep their shared name, and so do slivers cut off by inclined walls: only a
    group of at least 1 m² and a quarter of the largest one counts as a room.
    """
    from planfilm.agents.autolayout import _room_groups

    for level in plan["floors"]:
        rooms = level["rooms"]
        found = {}
        for group in _room_groups(level):
            found.setdefault(rooms[group[0]]["name"], []).append(group)
        used = {room["name"] for room in rooms}
        for name, groups in found.items():
            if len(groups) < 2 or _UNREAD.fullmatch(name):
                continue
            area = {id(g): sum(rooms[i]["rect"][2] * rooms[i]["rect"][3] for i in g) for g in groups}
            floor_area = max(1.0, 0.25 * max(area.values()))
            groups = [g for g in groups if area[id(g)] >= floor_area]
            groups.sort(
                key=lambda g: min((round(rooms[i]["rect"][1], 1), rooms[i]["rect"][0]) for i in g)
            )
            n = 2
            for group in groups[1:]:
                while f"{name} {n}" in used:
                    n += 1
                used.add(f"{name} {n}")
                for i in group:
                    rooms[i]["name"] = f"{name} {n}"
    return plan


LOST = "Odaların arasında duvarları olan boş bir yer kaldı. Eksik odayı çizimle karşılaştırın."
MARGIN = 0.03  # empty paper kept round a drawing, as a share of its longer side
_UNREAD = re.compile(r"Oda \d+")


def _drawn(ink):
    """(left, top, right, bottom) of the drawing with a narrow margin.

    Many steps measure in shares of the picture, so wide empty paper round a
    small drawing would make its thin lines look like nothing.
    """
    paper = np.percentile(ink[::4, ::4], 20)
    dark = ink > paper + 40
    if np.mean(np.abs(ink[::4, ::4] - paper) < 3) > 0.7:
        # Clean paper, no photo: pale walls, only a little darker but broad, stand out from it.
        pale = (ink > paper + 14) & (cv2.blur(ink, (7, 7)) > paper + 10)
        names = cv2.connectedComponents(pale.astype(np.uint8))[1]
        edges = np.concatenate([names[0], names[-1], names[:, 0], names[:, -1]])
        dark |= pale & ~np.isin(names, edges)  # what runs off the picture is no wall
    columns, rows = np.flatnonzero(dark.sum(0) > 2), np.flatnonzero(dark.sum(1) > 2)
    h, w = ink.shape
    if not len(columns) or not len(rows):
        return 0, 0, w, h
    left, top, right, bottom = columns[0], rows[0], columns[-1] + 1, rows[-1] + 1
    edge = round(MARGIN * max(right - left, bottom - top))
    return max(0, left - edge), max(0, top - edge), min(w, right + edge), min(h, bottom + edge)


def _abreast(ink):
    """How many times wider the drawings are together than the widest of them."""
    marked = np.pad((ink > 90).any(axis=0), 1)
    edges = np.flatnonzero(np.diff(marked.astype(np.int8)))
    widest = (edges[1::2] - edges[::2]).max() if len(edges) else ink.shape[1]
    return ink.shape[1] / widest


def _same_size(plan):
    """Give the ground floor of a printed house the size of the storey over it.

    Each plan on a page is drawn to fit its place. An upper storey that is wider and
    deeper by the same share is the same house drawn larger, not one that overhangs.
    """
    if len(plan["floors"]) != 2:
        return

    def box(floor):
        xs, ys = ([v for wall in floor["walls"] for v in wall[k:4:2]] for k in (0, 1))
        return min(xs), min(ys), max(xs), max(ys)

    ground, upper = plan["floors"]
    a, b = box(ground), box(upper)
    wide, deep = ((b[k + 2] - b[k]) / max(0.1, a[k + 2] - a[k]) for k in (0, 1))
    if not (1.05 < min(wide, deep) and max(wide, deep) < min(1.4, 1.12 * min(wide, deep))):
        return
    _rescale(ground, ground["px_per_m"] / wide)
    dx, dy = (b[k] - a[k] * wide for k in (0, 1))
    for wall in ground["walls"]:
        wall[:4] = [round(v + d, 6) for v, d in zip(wall[:4], (dx, dy, dx, dy))]
    for room in ground["rooms"]:
        room["rect"][:2] = round(room["rect"][0] + dx, 6), round(room["rect"][1] + dy, 6)
    x, y, *size = ground["source_box"]
    ppm = ground["px_per_m"]
    ground["source_box"] = [round(x - dx * ppm, 3), round(y - dy * ppm, 3), *size]


def _without_boards(ink, scale, width_m):
    """Read a plan with its floor boards taken out, or None when that gives no rooms."""
    bare = boards.sand(ink, width_m)
    if bare is None:
        return None
    try:
        plan = _analyze_ink(
            bare, scale, width_m, lambda: cv2.cvtColor(255 - bare, cv2.COLOR_GRAY2RGB)
        )
    except ValueError:
        return None
    return None if any(floor.get("approximate") for floor in plan["floors"]) else plan


def _analyze(path, width_m):
    if type(width_m) not in (int, float) or not 1 <= width_m <= 100:
        raise ValueError("Plan genişliği 1 ile 100 metre arasında olmalı.")
    ink, scale = _load(path)
    printed = page.plans(ink)
    if printed is not None:
        ink = printed
    left, top, right, bottom = map(int, _drawn(ink))
    ink = ink[top:bottom, left:right]
    grown = 1.0
    if printed is not None:
        # A plan is small on its page. Letters and panes are read better in a larger one.
        grown = min(PRINTED * width_m / max(1, right - left) * _abreast(ink), 3200 / max(ink.shape))
        grown = float(max(1.0, grown))
        ink = cv2.resize(ink, None, fx=grown, fy=grown, interpolation=cv2.INTER_CUBIC)

    def colours():
        if printed is not None:
            return cv2.cvtColor(255 - ink, cv2.COLOR_GRAY2RGB)
        return _colours(path)[top:bottom, left:right]

    plan = _without_boards(ink, scale, width_m) if printed is None else None
    plan = plan or _analyze_ink(ink, scale * grown, width_m, colours)
    if printed is not None:
        _same_size(plan)
    for floor in plan["floors"]:
        x, y, w, h = floor["source_box"]
        floor["source_box"] = [round(x + left / scale, 3), round(y + top / scale, 3), w, h]
    return plan


def _analyze_ink(ink, scale, width_m, colours):
    plan = error = None
    try:
        plan = _trace(ink, scale, width_m, colours)
    except ValueError as exc:
        error = exc
    squared = None if plan and _slants(plan) else cut_corners.square(ink, width_m)
    if squared is not None:
        try:
            whole = _trace(
                squared, scale, width_m, lambda: cv2.cvtColor(255 - squared, cv2.COLOR_GRAY2RGB)
            )
        except ValueError:
            whole = None
        if whole and (plan is None or _clearer(whole, plan)):
            whole["notes"].append(CUT_CORNER)
            return whole
    if plan is None:
        raise error
    return plan


def _slants(plan):
    """Whether the plan already has a wall that is neither level nor upright."""
    return any(
        abs(wall[0] - wall[2]) > 0.05 and abs(wall[1] - wall[3]) > 0.05
        for floor in plan["floors"]
        for wall in floor["walls"]
    )


def _trace(ink, scale, width_m, colours):
    """Read the sheet, then read storeys that stayed open or without doors one by one."""
    plan = _trace_sheet(ink, scale, width_m, colours)
    if len(plan["floors"]) > 1 and not all(map(_settled, plan["floors"])):
        return _each_storey(plan, ink, scale, width_m, colours)
    return plan


def _settled(floor):
    """Whether a storey is closed, has a window and enough doors to join its rooms."""
    from planfilm.agents.autolayout import _room_groups

    kinds = [opening["kind"] for opening in floor["openings"]]
    return (
        not floor.get("approximate")
        and "window" in kinds
        and len(kinds) - kinds.count("window") >= len(list(_room_groups(floor))) - 1
    )


def _each_storey(plan, ink, scale, width_m, colours):
    """Read every storey of a sheet as a drawing of its own.

    A hall that runs through the house can split one storey into two plans. Close
    neighbours are therefore read together first, and kept so only when that closes.
    """
    floors = plan["floors"]
    boxes = [[v * scale for v in _extent(floor)] for floor in floors]
    rgb = None

    def around(members):
        a = [min(boxes[i][k] for i in members) for k in (0, 1)]
        return [*a, *(max(boxes[i][k] for i in members) for k in (2, 3))]

    def density(units):
        """Pixels per metre when the widest of these storeys is as wide as the house."""
        return max(box[2] - box[0] for box in map(around, units)) / width_m

    def gap(a, b, k):
        return max(a[k], b[k]) - min(a[k + 2], b[k + 2])

    def halves(i, j):
        """Whether two plans look like the two sides of one hall: close, and as long."""
        a, b = boxes[i], boxes[j]
        ppm = density([[i, j], *([k] for k in range(len(boxes)) if k not in (i, j))])
        return any(
            gap(a, b, k) <= 2.2 * ppm
            and -gap(a, b, 1 - k) >= 0.8 * max(a[3 - k] - a[1 - k], b[3 - k] - b[1 - k])
            for k in (0, 1)
        )

    def alone(members, ppm):
        box = around(members)
        room = 1.2 * ppm
        for i, other in enumerate(boxes):
            if i not in members:
                apart = max(gap(box, other, k) for k in (0, 1))
                room = min(room, max(0.3 * ppm, apart / 2))
        left, top = (max(0, int(v - room)) for v in box[:2])
        right, bottom = (int(v + room) for v in box[2:])
        part = ink[top:bottom, left:right].copy()

        def colour():
            nonlocal rgb
            if rgb is None:
                rgb = colours()
            if rgb.shape[:2] != ink.shape[:2]:
                return cv2.cvtColor(255 - part, cv2.COLOR_GRAY2RGB)
            return rgb[top:bottom, left:right]

        # The order on paper does not tell which storey has the front door.
        best = None
        for ground in (True, False):
            try:
                found = _trace_sheet(part, scale, (box[2] - box[0]) / ppm, colour, ground=ground)
            except ValueError:
                continue
            if len(found["floors"]) != 1 or found["floors"][0].get("approximate"):
                continue
            if best is None or _clearer(found, best):
                best = found
            if _settled(best["floors"][0]):
                break
        if best is None:
            return None
        floor = best["floors"][0]
        floor["source_box"][0] += left / scale
        floor["source_box"][1] += top / scale
        return best

    joined, taken = {}, set()
    for i in range(len(floors)):
        for j in range(i + 1, len(floors)):
            if i in taken or j in taken or not halves(i, j):
                continue
            rest = [[k] for k in range(len(floors)) if k not in (i, j)]
            found = alone([i, j], density([[i, j], *rest]))
            if found and _reachable(found["floors"][0]):
                joined[i] = found, [i, j]
                taken |= {i, j}
    singles = [[i] for i in range(len(floors)) if i not in taken]
    ppm = density([*(members for _, members in joined.values()), *singles])

    result = []
    for i, floor in enumerate(floors):
        if i in joined:
            found = joined[i][0]
        elif i in taken:
            continue
        else:
            found = alone([i], ppm)
            if found and not _clearer(found, {"floors": [floor]}):
                found = None
        if found:
            result.append((_rescale(found["floors"][0], ppm / scale), found["notes"]))
        else:
            own = [note for note in plan["notes"] if note.startswith(f"{floor['name']} ")]
            result.append((_rescale(floor, ppm / scale), own))
    return _stack(plan["notes"][:3], result)


def _rescale(floor, ppm):
    """Measure a floor with the pixels per metre of the whole sheet."""
    ratio = floor["px_per_m"] / ppm
    if abs(ratio - 1) > 0.002:
        for wall in floor["walls"]:
            wall[:4] = [round(v * ratio, 6) for v in wall[:4]]
            wall[4] = round(min(3, max(0.01, wall[4] * ratio)), 6)
        for room in floor["rooms"]:
            room["rect"] = [round(v * ratio, 6) for v in room["rect"]]
        for opening in floor["openings"]:
            opening["offset"] = round(opening["offset"] * ratio, 6)
            opening["width"] = round(opening["width"] * ratio, 6)
        floor["px_per_m"] = round(ppm, 6)
    return floor


def _front_door(floor):
    """Whether a door leads outside from a room that is no bedroom or bathroom."""
    for opening in floor["openings"]:
        side = orient.outward(floor, opening) if opening["kind"] == "door" else None
        if side is None:
            continue
        wall = floor["walls"][opening["wall"]]
        x, y = orient.door_center(wall, opening["offset"])
        nx, ny = orient.NORMALS[side]
        depth = orient.INSIDE + wall[4] / 2
        inside = orient._room(floor, x - depth * nx, y - depth * ny)
        if inside and inside["kind"] not in ("bedroom", "bath"):
            return True
    return False


def _extent(floor):
    """The walls of a floor in source pixels."""
    x, y, ppm = *floor["source_box"][:2], floor["px_per_m"]
    xs = [v for wall in floor["walls"] for v in wall[0:4:2]]
    ys = [v for wall in floor["walls"] for v in wall[1:4:2]]
    return x + min(xs) * ppm, y + min(ys) * ppm, x + max(xs) * ppm, y + max(ys) * ppm


def _stack(notes, read):
    """Name storeys that were read one by one and set them over each other as on paper.

    Of two storeys the one with the only front door is the ground floor.
    """
    if len(read) == 2 and [_front_door(floor) for floor, _ in read] == [False, True]:
        read.reverse()
    bounds = [(_extent(floor), None) for floor, _ in read]
    notes = list(notes)
    for index, (floor, own) in enumerate(read):
        box = bounds[index][0]
        x, y = _origin(box, bounds)
        ppm = floor["px_per_m"]
        dx, dy = (floor["source_box"][0] - x) / ppm, (floor["source_box"][1] - y) / ppm
        for wall in floor["walls"]:
            wall[:4] = [round(v + d, 6) for v, d in zip(wall[:4], (dx, dy, dx, dy))]
        for room in floor["rooms"]:
            room["rect"][:2] = round(room["rect"][0] + dx, 6), round(room["rect"][1] + dy, 6)
        floor["source_box"] = [round(v, 3) for v in (x, y, box[2] - x, box[3] - y)]
        name = f"{index}. Kat" if index else "Zemin"
        for note in own:
            note = re.sub(r"^(Zemin|\d+\. Kat)(?= )", name, note)
            if note not in notes:
                notes.append(note)
        floor["name"] = name
    floors = [floor for floor, _ in read]
    plan = {"version": 1, "name": "Plan taslağı", "floors": floors, "notes": notes}
    validate(plan)
    return plan


def _trace_sheet(ink, scale, width_m, colours, ground=True):
    from . import thick

    # First take the walls for filled bars, then for pairs of outlines.
    barred = []
    for hollow in (False, True):
        found = thick.read(ink, scale, width_m, hollow)
        if found and all(map(_settled, found["floors"])):
            return found
        barred += [found] if found else []
    plan = error = None
    try:
        plan = _read(ink, scale, width_m, colours, ground)
    except ValueError as exc:
        error = exc
    painted = hatched_walls.solid(ink, width_m)
    if painted:
        solid, factor, stages = painted
        try:
            shaded = _read(
                solid,
                scale * factor,
                width_m,
                lambda: cv2.cvtColor(255 - solid, cv2.COLOR_GRAY2RGB),
                ground,
            )
        except ValueError:
            shaded = None
        if shaded:
            for stage in stages:
                _add_windows(shaded, 255 - stage, scale * factor)
            if plan is None:
                plan = shaded
            elif _clearer(shaded, plan):
                _borrow_names(shaded, plan)
                plan = shaded
    for found in barred:
        if plan is None or _clearer(found, plan):
            plan = found
    if plan is None:
        raise error
    return plan


def _colours(path):
    return np.asarray(_read_image(path, 3200)[0].convert("RGB"))


def _clearer(new, old):
    """All floors closed where none of the other's were, or the same number of floors with
    doors to their rooms where the other had none, more known rooms, more of the house
    enclosed, or more openings."""
    if any(floor.get("approximate") for floor in new["floors"]):
        return False
    closed = [not floor.get("approximate") for floor in old["floors"]]
    if len(new["floors"]) != len(old["floors"]):
        return not any(closed)
    if not all(closed):
        return True

    def score(plan):
        names = {
            (index, room["name"])
            for index, floor in enumerate(plan["floors"])
            for room in floor["rooms"]
            if room["kind"] != "other"
        }
        doors = sum(_reachable(floor) for floor in plan["floors"])
        # A room left open to the street is missing from the enclosed part of the house.
        inside = 0
        for floor in plan["floors"]:
            across, down = (v / floor["px_per_m"] for v in floor["source_box"][2:])
            area = sum(room["rect"][2] * room["rect"][3] for room in floor["rooms"])
            inside += round(20 * area / max(1, across * down))
        openings = sum(len(floor["openings"]) for floor in plan["floors"])
        return doors, len(names), inside, openings

    return score(new) > score(old)


def _borrow_names(plan, other):
    """Name rooms whose title only the other reading of the same drawing could make out."""
    if len(plan["floors"]) != len(other["floors"]):
        return
    for floor, twin in zip(plan["floors"], other["floors"]):
        for room in floor["rooms"]:
            if room["kind"] != "other" or not re.fullmatch(r"Oda \d+", room["name"]):
                continue
            x, y, w, d = room["rect"]
            titles = {
                (r["kind"], r["name"])
                for r in twin["rooms"]
                if r["kind"] != "other"
                and x < r["rect"][0] + r["rect"][2] / 2 < x + w
                and y < r["rect"][1] + r["rect"][3] / 2 < y + d
                and r["rect"][2] * r["rect"][3] > 0.6 * w * d
            }
            if len(titles) == 1:
                room["kind"], room["name"] = titles.pop()


def _reachable(floor):
    """Whether there are enough doors and passages to join all rooms and the street."""
    rooms = {room["name"] for room in floor["rooms"] if room["kind"] != "terrace"}
    ways = sum(opening["kind"] != "window" for opening in floor["openings"])
    return ways > 0 and 2 * ways >= len(rooms)


def _add_windows(plan, gray, scale):
    """Panes that the solid walls swallow still show in the drawing as it is."""
    for floor in plan["floors"]:
        drawn = dict(
            floor,
            px_per_m=floor["px_per_m"] * scale,
            source_box=[value * scale for value in floor["source_box"]],
        )
        for found in detect_openings(gray, drawn):
            if found["kind"] == "window" and not any(
                other["wall"] == found["wall"]
                and abs(other["offset"] - found["offset"]) < (other["width"] + found["width"]) / 2
                for other in floor["openings"]
            ):
                floor["openings"].append(found)
        floor["openings"].sort(key=lambda item: (item["wall"], item["offset"]))


def _read(ink, scale, width_m, colours, ground=True):
    from . import recovery

    diagonal = _mostly_diagonal(ink)
    result = None
    error = ValueError("Duvarlar eğik görünüyor. Planı yatay ve dikey eksenlere hizalayın.")
    if not diagonal:
        try:
            result = _primary(ink, scale, width_m)
        except _NoPanel as exc:
            error = exc
        if result:
            _fill_gaps(result, ink, scale, ground)
            floors = result["floors"]
            if len(floors) != 1:
                return result
            if not floors[0].get("approximate"):
                # Gaps between solid walls were kept as gaps. Look for the doors in them.
                grey = cv2.cvtColor(255 - ink, cv2.COLOR_GRAY2RGB)
                doors = recovery.recover(
                    ink, grey, scale, width_m, diagonal=False, ground=ground
                )
                if doors and _clearer(_fill_gaps(doors, ink, scale, ground), result):
                    return doors
                return result

    # Only retry a missing or unsupported footprint, never a working trace.
    if result:
        retraced = _retry_thin_sills(ink, scale, width_m, result["floors"][0])
        if retraced:
            return retraced
    recovered = recovery.recover(
        ink, colours(), scale, width_m, diagonal=diagonal, ground=ground
    )
    if recovered:
        return _fill_gaps(recovered, ink, scale, ground)
    if result:
        return result
    raise error


def _fill_gaps(plan, ink, scale, ground=True):
    """Doors and passages where the drawing leaves a wall blank.

    ``ground`` tells whether the first floor of the plan is the ground floor.
    """
    for index, floor in enumerate(plan["floors"]):
        drawn = dict(
            floor,
            px_per_m=floor["px_per_m"] * scale,
            source_box=[value * scale for value in floor["source_box"]],
        )
        cad_openings.panes(255 - ink, drawn)
        cad_openings.bridge(255 - ink, drawn, ground=ground and index == 0)
        cad_openings.blanks(255 - ink, drawn, ground=ground and index == 0)
    return plan


def _retry_thin_sills(ink, scale, width_m, previous):
    """Resample a broken CAD sill only if the closed trace agrees with the source."""
    from planfilm.shared import orient

    ppm = previous["px_per_m"] * scale
    if (
        max(ink.shape) > 2100
        or ppm < 40
        or len(previous["rooms"]) != 1
        or not any(op["kind"] == "window" for op in previous["openings"])
        or not any(w[4] < 0.05 for w in previous["walls"])
    ):
        return None
    factor = 1.5
    enlarged = cv2.resize(ink, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
    try:
        plan = _primary(enlarged, scale * factor, width_m)
    except ValueError:
        return None
    floor = plan["floors"][0]
    if (
        len(plan["floors"]) != 1
        or floor.get("approximate")
        or len(floor["rooms"]) < 2
        or not any(orient.outward(floor, o) is not None for o in floor["openings"])
    ):
        return None

    def edges(box):
        x, y, w, h = box
        return x, y, x + w, y + h

    if any(
        abs(v - u) * scale > 0.3 * ppm
        for v, u in zip(edges(previous["source_box"]), edges(floor["source_box"]))
    ):
        return None
    plan["notes"].append(
        "İnce eşikler büyütülerek tekrar okundu. Kapı ve bölme çizgilerini denetleyin."
    )
    return plan


def _primary(ink, scale, width_m):
    native, native_scale = ink, scale
    recovered = {}
    try:
        ink, scale, (panels, decks, ppm) = _working_scale(ink, scale, width_m)
    except _NoPanel:
        # Thin parallel outlines may have no connected solid strokes at all.
        paired = double_lines.trace(native, width_m) or _rescue(native, width_m, [], [], 0, 1)
        if paired is None:
            retry = _recover_fills(native, width_m, [], [], 0)
            if retry is None:
                raise
            panels, decks, ppm, recovered = retry
    else:
        paired = None
        if len(panels) == 1 and not any(decks) and _prefer_pairs(*panels[0], ppm):
            paired = double_lines.trace(native, width_m)
        if not paired:
            # Interrupted or stepped fine outlines, possibly split into fragments.
            paired = _rescue(native, width_m, panels, decks, ppm, scale / native_scale)
        if not paired and ink is native:
            retry = _recover_fills(ink, width_m, panels, decks, ppm)
            if retry:
                panels, decks, ppm, recovered = retry
    gaps = []
    if paired:
        ink, scale = native, native_scale
        bounds, lines, *rest = paired
        gaps = rest[0] if rest else []
        ppm = (bounds[2] - bounds[0]) / width_m
        panels = [(bounds, cad_openings.close_returns(255 - ink, lines, ppm))]
    gray = 255 - ink

    def metres(value):
        return round(value / ppm, 6)

    floors = []
    notes = [
        "Ölçek en geniş katın dış sınırlarından hesaplandı. Genişliği ve kat sırasını doğrulayın.",
        "Yalnızca yatay ve dikey duvarlar okundu. Duvarları ve oda sınırlarını çizimle karşılaştırın.",
        "Oda adları, merdiven, teras ve açıklıklar tahminidir. Özellikle giriş kapısını kontrol edin.",
    ]
    for index, (bounds, lines) in enumerate(panels):
        x0, y0 = _origin(bounds, panels)
        x1, y1 = bounds[2:]
        name = f"{index}. Kat" if index else "Zemin"
        if paired:
            virtual, zones, rails = _doorways(lines, ppm), {}, []
        else:
            lines, virtual, zones, rails = detail(ink, bounds, lines, decks[index], ppm)
            if index in recovered:
                virtual.extend(ink_rescue.bridges(recovered[index], lines, ppm))
        pieces, fallback = _rooms(lines + virtual, bounds)
        closed = []
        if not paired and not fallback and _incomplete_outline(lines, pieces, ppm):
            lines, virtual, pieces, closed = _close_wings(
                ink, bounds, lines, virtual, zones, pieces, ppm
            )
            if any(item.wall for item in closed):
                notes.append(
                    f"{name} · Açık kalan kanat, çizimdeki duvar ve pencere izinden kapatıldı. "
                    "Eklenen dış duvarı çizimle karşılaştırın."
                )
            if any(not item.wall for item in closed):
                notes.append(
                    f"{name} · Balkon kenarı çizimden okundu; balkon ayrı alan olarak bırakıldı."
                )
        walls = []
        for line in lines:
            a, b, c, d = line.coords()
            walls.append(
                [
                    metres(a - x0),
                    metres(b - y0),
                    metres(c - x0),
                    metres(d - y0),
                    min(3, max(0.01, metres(line.thickness))),
                ]
            )
        pieces = _compact(pieces)
        if len(pieces) > 300:
            raise ValueError("Çok fazla alan bulundu. Tek bir katı kırpıp yeniden deneyin.")
        approximate = fallback or _incomplete_outline(lines, pieces, ppm)
        if fallback:
            notes.append(f"{name} için kapalı alan bulunamadı. Dikdörtgen zemini düzenleyin.")
        elif approximate:
            notes.append(
                f"{name} · Odaların dışında kalan duvarlar var. Eksik alanları kontrol edin."
            )
        rooms, numbers = [], {}
        for label, a, b, c, d in pieces:
            number = numbers.setdefault(label, len(numbers) + 1)
            zone = next(
                (
                    value
                    for (left_x, t, r, bottom), value in zones.items()
                    if left_x <= a and b <= r and t <= c and d <= bottom
                ),
                (f"Oda {number}", "other"),
            )
            rooms.append(
                {
                    "name": zone[0],
                    "kind": zone[1],
                    "rect": [metres(a - x0), metres(c - y0), metres(b - a), metres(d - c)],
                }
            )
        floors.append(
            {
                "name": name,
                "height": 3.05,
                "walls": walls,
                "rooms": rooms,
                "openings": [],
                "items": [],
                "px_per_m": round(ppm / scale, 6),
                "source_box": [round(v / scale, 3) for v in (x0, y0, x1 - x0, y1 - y0)],
            }
        )
        floor = floors[-1]
        if approximate:
            floor["approximate"] = True
        if rails:
            floor["parapets"] = rails
        scaled = dict(floor, px_per_m=ppm, source_box=[x0, y0, x1 - x0, y1 - y0])
        if len(lines) > 3:
            # Openings also occur on a single rectangular room.
            if paired:
                found = cad_openings.detect(gray, scaled)
                # Bridged entrances and partition gaps, kept only where truly blank.
                found += cad_openings.doorways(gray, scaled, gaps, found)
                found.sort(key=lambda item: (item["wall"], item["offset"]))
            else:
                found = detect_openings(gray, scaled, resampled=native is not ink)
            floor["openings"] = scaled["openings"] = found
            if fallback:
                # OCR over the fallback rectangle can turn the entire floor into one room.
                continue
            if not approximate and not paired and not rails and clean_thresholds(scaled, gray):
                floor["walls"], floor["openings"] = scaled["walls"], scaled["openings"]
            crop = ink[y0:y1, x0:x1]
            # Suppress OCR on bare geometry. Small separated ink marks
            # indicate lettering even on a simple four-wall plan.
            count = cv2.connectedComponents((crop > 120).astype(np.uint8))[0]
            if count > 4 or floor["openings"]:
                if native is ink:
                    recognized = read_rooms(gray, scaled, index, open_plan=bool(paired))
                else:
                    # OCR does its own interpolation. Avoid resampling tiny glyphs twice.
                    original = dict(
                        scaled,
                        px_per_m=ppm * native_scale / scale,
                        source_box=[v * native_scale / scale for v in scaled["source_box"]],
                    )
                    recognized = read_rooms(255 - native, original, index)
                recognized = refine(gray, scaled, recognized)
                floor["rooms"] = scaled["rooms"] = recognized
                # A drawn toilet bowl names a small room the OCR left unread, but
                # only on sheets where a wing was actually recovered. Elsewhere,
                # and on parapet-detailed floors already partitioned by terrace
                # recognition, the read text stays authoritative.
                if closed and not rails:
                    for cell in wing.toilet_rooms(gray, scaled):
                        floor["rooms"][cell].update(name="WC", kind="bath")
                for cell, hint in cues(ink, scaled).items():
                    floor["rooms"][cell]["layout_hint"] = hint
    result = {"version": 1, "name": "Plan taslağı", "floors": floors, "notes": notes}
    validate(result)
    return result


def trace(path, width):
    """Read a drawing whose widest storey is ``width`` metres into a checked plan."""
    require(number(width, 1, 100), "En geniş katın toplam eni 1–100 metre olmalı.")
    result = analyze(path, width)
    validate(result)
    return result
