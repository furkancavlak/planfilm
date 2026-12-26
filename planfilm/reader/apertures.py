"""Recognize openings along traced wall axes in a local raster plan."""

import math
from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class _Opening:
    kind: str
    start: int
    end: int
    score: float
    swing: int = 0
    hinge_at_start: bool = False


@dataclass(frozen=True)
class _Proposal:
    score: float
    vertical: bool
    axis: int
    start: int
    end: int
    opening: dict
    hinge: tuple | None

    def duplicates(self, other, ppm):
        if self.vertical != other.vertical:
            # A quarter-circle near an inside corner can also fit the
            # adjoining wall, with the leaf and sill interchanged.
            return bool(
                self.hinge
                and other.hinge
                and self.hinge[2:] == other.hinge[2:]
                and math.dist(self.hinge[:2], other.hinge[:2]) <= max(4, 0.21 * ppm)
                and abs(self.opening["width"] - other.opening["width"]) <= 0.18
            )
        if abs(self.axis - other.axis) > max(2, 0.065 * ppm):
            return False
        shared = min(self.end, other.end) - max(self.start, other.start)
        if self.opening["wall"] == other.opening["wall"]:
            return shared > 0
        return shared > 0.40 * min(self.end - self.start, other.end - other.start)


def _runs(mask):
    edges = np.diff(mask.astype(np.int8), prepend=0, append=0)
    return zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1))


def _smooth_mask(mask, gap):
    return cv2.morphologyEx(
        mask.astype(np.uint8)[None, :],
        cv2.MORPH_CLOSE,
        np.ones((1, 2 * gap + 1), np.uint8),
        borderType=cv2.BORDER_CONSTANT,
        borderValue=0,
    )[0]


def _wall_strip(ink, wall, origin, ppm):
    x, y, end_x, end_y, thickness = wall
    vertical = abs(end_y - y) > abs(end_x - x)
    if vertical:
        ink = ink.T
        x, y, end_x, end_y = y, x, end_y, end_x
        origin = origin[::-1]
    low, high = sorted((x, end_x))
    start, end = (round(origin[0] + value * ppm) for value in (low, high))
    axis = round(origin[1] + (y + end_y) * ppm / 2)
    end += 1
    if not (0 <= start < end <= ink.shape[1] and 0 <= axis < ink.shape[0]):
        return None
    half = max(1, round(thickness * ppm / 2))
    reach = max(half + 4, round(min(1.5 * ppm, end - start)) + half + 4)
    top, bottom = max(0, axis - reach), min(ink.shape[0], axis + reach + 1)
    return ink[top:bottom, start:end].copy(), axis - top, half, vertical, start, axis, x > end_x


def _junctions(walls, index, vertical, ppm):
    """Preserve a perpendicular wall's actual thickness at an intersection."""
    x, y, end_x, end_y, thickness = walls[index]
    along = min(y, end_y) if vertical else min(x, end_x)
    axis = (x + end_x) / 2 if vertical else (y + end_y) / 2
    margin = thickness / 2 + 0.025
    for other_index, (a, b, c, d, cross_width) in enumerate(walls):
        if other_index == index or (abs(d - b) > abs(c - a)) == vertical:
            continue
        low, high = sorted((a, c) if vertical else (b, d))
        if low - margin <= axis <= high + margin:
            position = (b + d) / 2 if vertical else (a + c) / 2
            pixel = round((position - along) * ppm)
            clearance = max(2, math.ceil((cross_width / 2 + 0.03) * ppm))
            yield pixel - clearance, pixel + clearance


def _boundary_glazing(rooms, wall, vertical, start, end):
    """Recognize facades where both sides are known, including terrace doorside glass."""
    if not rooms:
        return True
    x, y, end_x, end_y, thickness = wall
    along = min(y, end_y) if vertical else min(x, end_x)
    axis = (x + end_x) / 2 if vertical else (y + end_y) / 2
    outside_wall = thickness / 2 + 0.06

    def kinds(a, b):
        px, py = (b, a) if vertical else (a, b)
        return {
            room["kind"]
            for room in rooms
            for rx, ry, width, depth in (room["rect"],)
            if rx < px < rx + width and ry < py < ry + depth
        }

    for fraction in (0.25, 0.5, 0.75):
        position = along + start + (end - start) * fraction
        left = kinds(position, axis - outside_wall)
        right = kinds(position, axis + outside_wall)
        if "stairs" in left | right or bool(left - {"terrace"}) == bool(right - {"terrace"}):
            return False
    return True


def _move_from_wall(strip, center, half, ppm):
    """Find narrow leaf strokes starting against the wall, on either side."""
    radius = max(9, round(0.41 * ppm))
    soft_ink = cv2.dilate(strip, np.ones((1, 3), np.uint8))
    for side in (-1, 1):
        first = center + side * max(1, half - 1)
        stop = first + side * max(5, round(0.64 * radius))
        if min(first, stop) < 0 or max(first, stop) >= len(strip):
            continue
        leaf = soft_ink[min(first, stop) : max(first, stop) + 1].mean(axis=0) >= 0.76
        for low, high in _runs(leaf):
            if high - low <= max(7, round(0.2 * ppm)):
                yield side, range(max(0, low - 1), min(strip.shape[1], high + 1))
            else:
                # A hinge can share an edge with the perpendicular jamb.
                yield side, range(max(0, low - 2), min(strip.shape[1], low + 2))
                yield side, range(max(0, high - 2), min(strip.shape[1], high + 2))


def _jamb_contrast(wall_density, start, end, trim, span):
    """Find a run that opens at least one row through its neighbouring wall."""
    limit = wall_density.shape[1] - 1

    def density(a, b):
        a, b = np.clip(a, 0, limit), np.clip(b, 0, limit)
        return (wall_density[:, b] - wall_density[:, a]) / np.maximum(1, b - a)

    middle = density(start + trim, end - trim)
    before = density(start - span, start)
    after = density(end, end + span)
    contrast = np.maximum(before, after) - middle
    return np.max(np.where(middle <= 0.30, contrast, 0), axis=0)


def _doors(strip, center, half, ppm):
    """Match a perpendicular door leaf and a quarter-circle centred on its hinge."""
    leaves = list(_move_from_wall(strip, center, half, ppm))
    if not leaves:
        return []
    distance = cv2.distanceTransform(1 - strip, cv2.DIST_L2, 3)
    softened = cv2.GaussianBlur(strip.astype(np.float32), (3, 3), 0.65)
    gradient_x = cv2.Sobel(softened, cv2.CV_32F, 1, 0, ksize=3)
    gradient_y = cv2.Sobel(softened, cv2.CV_32F, 0, 1, ksize=3)
    angles = np.linspace(0.15, math.pi / 2 - 0.13, 19)
    dx, dy = np.cos(angles), np.sin(angles)
    step = max(1, round(0.015 * ppm))
    radii = np.arange(max(9, round(0.41 * ppm)), round(1.52 * ppm) + 1, step)
    tolerance = min(2, max(1.2, 0.024 * ppm))
    flank = max(3, round(0.085 * ppm))
    pad = max(2, round(0.055 * ppm))
    if not len(radii):
        return []
    flank_radii = np.stack((radii - flank, radii + flank), axis=-1)
    leaf_span = np.linspace(0.21, 0.90, 11)
    wall_offsets = sorted({0, -half, half, -half // 2, half // 2}, key=abs)
    core = strip[max(0, center - half) : center + half + 1]
    wall_density = np.pad(np.cumsum(core, axis=1, dtype=np.int32), ((0, 0), (1, 0)))
    possible = []
    for side, hinges in leaves:
        for hinge in hinges:
            for direction in (-1, 1):
                ends = hinge + direction * radii
                start, end = np.minimum(hinge, ends), np.maximum(hinge, ends)
                contrast = _jamb_contrast(wall_density, start, end, pad, max(5, round(0.19 * ppm)))
                eligible = (ends >= -pad) & (ends < strip.shape[1] + pad) & (contrast >= 0.27)
                radii_here = radii[eligible]
                if not len(radii_here):
                    continue
                x = np.rint(hinge + direction * radii_here[:, None] * dx).astype(int)
                x = np.clip(x, 0, strip.shape[1] - 1)
                off_radii = flank_radii[eligible]
                for offset in wall_offsets:
                    pivot = center + offset
                    y = np.rint(pivot + side * radii_here[:, None] * dy).astype(int)
                    in_bounds = (y.min(axis=1) >= 0) & (y.max(axis=1) < strip.shape[0])
                    arc_hits = distance[np.clip(y, 0, strip.shape[0] - 1), x] <= tolerance
                    hits = arc_hits.mean(axis=1)
                    options = in_bounds & (hits >= 0.84) & (arc_hits[:, 5:14].mean(axis=1) >= 0.77)
                    for i in np.flatnonzero(options):
                        radius = int(radii_here[i])
                        near = np.rint(pivot + side * radius * leaf_span).astype(int)
                        if (distance[near, hinge] <= tolerance).mean() < 0.82:
                            continue
                        past = np.rint(pivot + side * radius * np.linspace(1.10, 1.26, 7)).astype(
                            int
                        )
                        if (
                            past.min() >= 0
                            and past.max() < len(strip)
                            and (distance[past, hinge] <= tolerance).mean() > 0.72
                        ):
                            continue
                        sx = np.rint(hinge + direction * off_radii[i, :, None] * dx).astype(int)
                        sy = np.rint(pivot + side * off_radii[i, :, None] * dy).astype(int)
                        coverage = (
                            distance[
                                np.clip(sy, 0, strip.shape[0] - 1),
                                np.clip(sx, 0, strip.shape[1] - 1),
                            ]
                            <= tolerance
                        ).mean()
                        if hits[i] - coverage < 0.26:
                            continue
                        edge_radii = radius + np.arange(-2, 3)[:, None]
                        ex = np.rint(hinge + direction * edge_radii * dx).astype(int)
                        ey = np.rint(pivot + side * edge_radii * dy).astype(int)
                        ex = np.clip(ex, 0, strip.shape[1] - 1)
                        ey = np.clip(ey, 0, strip.shape[0] - 1)
                        gx, gy = gradient_x[ey, ex], gradient_y[ey, ex]
                        magnitude = gx * gx + gy * gy
                        radial = gx * direction * dx + gy * side * dy
                        follows_arc = np.any(
                            (magnitude >= 0.72) & (radial * radial >= 0.88 * magnitude), axis=0
                        )
                        if follows_arc.mean() < 0.74 or follows_arc[4:15].mean() < 0.72:
                            continue
                        low, high = sorted((hinge, hinge + direction * radius))
                        low, high = max(0, low), min(strip.shape[1] - 1, high)
                        score = (
                            3 + float(hits[i] - coverage + follows_arc.mean()) - abs(offset) * 0.002
                        )
                        possible.append(_Opening("door", low, high, score, side, direction > 0))
    unique = []
    for candidate in sorted(possible, key=lambda option: -option.score):
        if not any(
            min(candidate.end, old.end) - max(candidate.start, old.start)
            > 0.35 * min(candidate.end - candidate.start, old.end - old.start)
            for old in unique
        ):
            unique.append(candidate)
    # Leaves meeting at their tips describe a single usable double doorway.
    combined = []
    for candidate in sorted(unique, key=lambda option: option.start):
        if (
            combined
            and candidate.swing == combined[-1].swing
            and combined[-1].hinge_at_start
            and not candidate.hinge_at_start
            and candidate.start - combined[-1].end <= max(pad, 0.15 * ppm)
            and candidate.end - combined[-1].start <= 2.65 * ppm
        ):
            old = combined.pop()
            candidate = _Opening("door", old.start, candidate.end, max(old.score, candidate.score))
        combined.append(candidate)
    return combined


def _hatched(region):
    """Diagonal wall hatch repeats with a row-to-row shift; glass rails do not."""
    # At low resolution the hatch can collapse to an even grey core.
    # Neither pale paper nor a distinct central mullion has this profile.
    middle = len(region) // 2
    core = region[middle - 1 : middle + 2]
    if len(region) >= 7 and np.mean((core > 135) & (core < 213)) > 0.85:
        return True
    rows = region.astype(np.float32)
    rows -= rows.mean(axis=1, keepdims=True)
    if rows.shape[1] < 9:
        return False
    busy = rows.std(axis=1) >= 6
    width = rows.shape[1] - 4

    def match(upper, lower, shift):
        a, b = upper[2 + shift : 2 + shift + width], lower[2 : 2 + width]
        return float((a * b).sum() / (np.linalg.norm(a) * np.linalg.norm(b) + 1e-6))

    votes = [
        max(match(u, v, s) for s in (-2, -1, 1, 2)) > max(0.5, match(u, v, 0) + 0.25)
        for u, v, keep in zip(rows[:-1], rows[1:], busy[:-1] & busy[1:])
        if keep
    ]
    return len(votes) >= 2 and np.mean(votes) >= 0.6


def _straight_openings(shade, strip, glazing, center, half, ppm, junctions):
    """Find framed gaps and glazing between distinguishable solid wall sections."""
    if half < 2:
        return
    border = max(2, round(0.08 * ppm))
    mid = max(1, half - 1)
    core = strip[max(0, center - mid) : center + mid + 1]
    size = core.shape[1]
    density = core.mean(axis=0).astype(np.float32)
    density = cv2.blur(density[None, :], (2 * border + 1, 1))[0]
    flank = max(4, round(0.19 * ppm))

    def solid(a, b):
        slab = core[:, max(a, 0) : min(b, size)]
        return (
            slab.shape[1] >= flank // 2
            and slab.mean() > 0.35
            and np.count_nonzero(slab.mean(axis=1) > 0.27) >= max(2, math.ceil(len(core) * 0.5))
        )

    gaps = _smooth_mask(density < 0.13, round(0.065 * ppm))
    for left, right in junctions:
        if right > 0 and left < size:
            gaps[max(0, left) : min(size, right)] = 0
    for start, end in _runs(gaps):
        if max(8, 0.63 * ppm) <= end - start <= 3.10 * ppm and (
            solid(start - border - flank, start) and solid(end, end + border + flank)
        ):
            yield _Opening(
                "passage",
                max(0, int(start) - border // 2),
                min(size - 1, int(end) + border // 2),
                1,
            )

    top, bottom = max(0, center - half - 1), min(len(strip), center + half + 2)
    rail_region = glazing[top:bottom]
    kernel = np.ones((1, max(5, round(0.30 * ppm))), np.uint8)
    rails = cv2.morphologyEx(
        rail_region, cv2.MORPH_OPEN, kernel, borderType=cv2.BORDER_CONSTANT, borderValue=0
    )
    blank = cv2.morphologyEx(1 - rail_region, cv2.MORPH_OPEN, kernel)
    glass = np.zeros(size, dtype=np.uint8)
    for a in np.flatnonzero(rails.any(axis=1)):
        if a >= len(rails) - 2:
            break
        gap = blank[a + 1].copy()
        for b in range(a + 2, len(rails)):
            if min(abs(top + a - center), abs(top + b - center)) <= max(1, 0.6 * half):
                glass |= rails[a] & rails[b] & gap
            gap |= blank[b]
    glass = _smooth_mask(glass, round(0.105 * ppm))
    for left, right in junctions:
        if right > 0 and left < size:
            glass[max(0, left) : min(size, right)] = 0
    for start, end in _runs(glass):
        if not max(10, 0.46 * ppm) <= end - start <= 6 * ppm:
            continue
        if not (solid(start - border - flank, start) or solid(end, end + border + flank)):
            continue
        trim = (end - start) // 10
        glass_shade = shade[max(0, center - half) : center + half + 1, start + trim : end - trim]
        changes = np.abs(np.diff(glass_shade.astype(np.int16), axis=1))
        roughness = np.median(changes.mean(axis=1))
        if roughness <= 13 and (changes > 26).mean() <= 0.20 and not _hatched(glass_shade):
            yield _Opening("window", int(start), min(size - 1, int(end)), 2)


def _adjacent_glass(shade, strip, center, half, ppm, junctions, openings):
    """Recover short sidelights softened by JPEG, only along an established glass run."""
    if len(openings) != 1 or openings[0].kind != "window":
        return []
    pane = openings[0]
    if pane.end - pane.start < 1.5 * ppm:
        return []
    softened = (shade <= 116).astype(np.uint8)
    result = []
    for extra in _straight_openings(shade, strip, softened, center, half, ppm, junctions):
        if extra.kind != "window" or extra.end - extra.start > 1.5 * ppm:
            continue
        gap = max(pane.start - extra.end, extra.start - pane.end)
        if 0.08 * ppm <= gap <= 1.25 * ppm:
            result.append(extra)
    return result


def _solid_across(shade, center, half, opening):
    """Reject arcs drawn against a continuous solid wall, e.g. shower trays."""
    trim = (opening.end - opening.start) // 8
    core = shade[
        max(0, center - half) : center + half + 1, opening.start + trim : opening.end - trim
    ]
    if not core.size or core.shape[0] < 5:
        return False
    # Thin sill and dimension lines can cross real doors. Require a broad,
    # uninterrupted dark band, not just several thin parallel strokes.
    dense = (core < 135).mean(axis=1) >= 0.90
    return any(end - start > len(dense) / 2 for start, end in _runs(dense))


def detect_openings(gray, floor, *, resampled=False):
    """Return editable v1 openings indexed by each proposal's original wall."""
    if not floor.get("walls") or not floor.get("px_per_m") or "source_box" not in floor:
        return []
    ppm = floor["px_per_m"]
    if np.median(gray) < 128:
        gray = 255 - gray
    threshold, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)
    candidates = []
    rails = set(floor.get("parapets", []))
    for index, wall in enumerate(floor["walls"]):
        if index in rails:
            continue
        sample = _wall_strip(gray, wall, floor["source_box"][:2], ppm)
        if sample is None:
            continue
        shade, center, half, vertical, origin, axis, reverse = sample
        strip = (shade <= min(195, max(100, threshold + 22))).astype(np.uint8)
        glazing = (shade <= max(96, 0.66 * threshold)).astype(np.uint8)
        if strip.shape[1] < max(10, 0.4 * ppm):
            continue
        length = math.dist(wall[:2], wall[2:4])
        junctions = tuple(_junctions(floor["walls"], index, vertical, ppm))
        openings = _doors(strip, center, half, ppm) + list(
            _straight_openings(shade, strip, glazing, center, half, ppm, junctions)
        )
        if resampled:
            openings.extend(_adjacent_glass(shade, strip, center, half, ppm, junctions, openings))
        for opening in openings:
            start = max(0, min(length, opening.start / ppm))
            end = max(0, min(length, opening.end / ppm))
            minimum = 0.55 if opening.kind == "door" else 0.05
            # Short arcs in a cupboard symbol can resemble a door leaf.
            # At this width require a clear quarter circle against the wall.
            if opening.swing and end - start < 0.68 and opening.score < 4.35:
                continue
            if opening.kind == "door" and _solid_across(shade, center, half, opening):
                continue
            if end - start < minimum or any(
                opening.start < left and opening.end > right for left, right in junctions
            ):
                continue
            if opening.kind == "window" and not _boundary_glazing(
                floor.get("rooms", []), wall, vertical, start, end
            ):
                continue
            offset = (start + end) / 2
            if reverse:
                offset = length - offset
            sill = min(0.86, floor["height"] * 0.32) if opening.kind == "window" else 0
            height = min(1.38 if opening.kind == "window" else 2.18, floor["height"] - sill)
            proposal = {
                "wall": index,
                "kind": opening.kind,
                "offset": round(offset, 6),
                "width": round(end - start, 6),
                "sill": round(sill, 6),
                "height": round(height, 6),
            }
            low, high = origin + opening.start, origin + opening.end
            hinge = None
            if opening.swing:
                position = low if opening.hinge_at_start else high
                direction = 1 if opening.hinge_at_start else -1
                hinge = (
                    (axis, position, opening.swing, direction)
                    if vertical
                    else (position, axis, direction, opening.swing)
                )
            candidates.append(_Proposal(opening.score, vertical, axis, low, high, proposal, hinge))
    accepted = []
    for candidate in sorted(candidates, key=lambda entry: -entry.score):
        if any(candidate.duplicates(other, ppm) for other in accepted):
            continue
        accepted.append(candidate)
    return sorted(
        (entry.opening for entry in accepted[:600]), key=lambda item: (item["wall"], item["offset"])
    )
