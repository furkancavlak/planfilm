"""Second pass for single-storey marketing drawings with textured floors."""

from dataclasses import replace

import cv2
import numpy as np

from planfilm.shared import orient

from . import entry_evidence, painted_floor, solid_trace, vision


def _with_jambs(ink, lines, ppm):
    """The walls with the short jamb that some have beyond a corner, up to a doorway."""
    result = []
    for line in lines:
        field = ink.T if line.vertical else ink
        half = max(1, round(line.thickness / 4))
        band = field[max(0, line.axis - half) : line.axis + half + 1]
        solid = (band > 110).mean(axis=0) > 0.7
        start, end = line.start, line.end
        while start > 0 and solid[start - 1] and line.start - start < 0.6 * ppm:
            start -= 1
        while end + 1 < len(solid) and solid[end + 1] and end - line.end < 0.6 * ppm:
            end += 1
        result.append(replace(line, start=start, end=end))
    return result


def _candidates(ink, rgb, width, diagonal=False):
    """Bounds, walls, rooms and slanted walls of each trace; and whether doorways were shut."""
    ppm = ink.shape[1] * 0.9 / width
    if not 8 <= ppm <= 300:
        return
    if not diagonal:
        traces = list(solid_trace.trace(ink, width))
        # Rooms that only a doorway keeps apart run together: try again with those closed.
        for (bounds, lines), shut in [(t, s) for s in (False, True) for t in traces]:
            closed = []
            if shut:
                scale = (bounds[2] - bounds[0]) / width
                closed = vision._doorways(_with_jambs(ink, lines, scale), scale)
            pieces, fallback = vision._rooms(lines + closed, bounds)
            # A missing lobby can expose an interior door as a false entry.
            # Require the closed regions to reach all four extents.
            if (
                not fallback
                and pieces
                and max(
                    abs(a - b)
                    for a, b in zip(
                        bounds,
                        (
                            min(p[1] for p in pieces),
                            min(p[3] for p in pieces),
                            max(p[2] for p in pieces),
                            max(p[4] for p in pieces),
                        ),
                    )
                )
                <= 0.45 * ppm
            ):
                yield bounds, lines, vision._compact(pieces), [], shut
    if np.mean(np.ptp(rgb[::4, ::4], axis=2) > 25) > 0.08:
        trace = painted_floor.trace(rgb, width)
        if trace and trace[3]:
            yield *trace, False


def _level(bounds, lines, pieces, ppm):
    x, y, a, b = bounds

    def m(v):
        return round(float(v) / ppm, 6)

    walls = [
        [m(u - x), m(v - y), m(r - x), m(t - y), m(line.thickness)]
        for line in lines
        for u, v, r, t in [line.coords()]
    ]
    names = {}
    rooms = [
        dict(
            name=names.setdefault(k, f"Oda {len(names) + 1}"),
            kind="other",
            rect=[m(left - x), m(t - y), m(r - left), m(btm - t)],
        )
        for k, left, r, t, btm in pieces
    ]
    return dict(
        name="Zemin",
        height=3.05,
        walls=walls,
        rooms=rooms,
        openings=[],
        items=[],
        source_box=[x, y, a - x, b - y],
        px_per_m=ppm,
    )


def _breaks(ink, floor, lines):
    """Bracket an internal passage or glazing between two solid jambs.

    The normal symbol detector has priority. Textured fills can be darker
    than door leaves, so compare the core to this wall, not the whole sheet.
    """
    ppm = floor["px_per_m"]
    radius = max(1, round(0.04 * ppm))
    kernel = np.ones((1, 2 * radius + 1), np.uint8)
    for index, line in enumerate(lines):
        field = ink.T if line.vertical else ink
        k = max(1, round(0.35 * line.thickness))
        band = field[max(0, line.axis - k) : line.axis + k + 1, line.start : line.end]
        if line.length < 0.75 * ppm or not band.size:
            continue
        level = np.percentile(band, 85)
        if level < 120:
            continue
        low = (band > level * 0.73).mean(0) < 0.48
        gaps = cv2.morphologyEx(low.astype(np.uint8)[None], cv2.MORPH_CLOSE, kernel)[0]
        for left, right in entry_evidence._runs(gaps):
            if (
                not 0.5 * ppm <= right - left <= 2.6 * ppm
                or min(left, line.length - right) < 0.03 * ppm
            ):
                continue
            if any(
                cross.vertical != line.vertical
                and cross.start <= line.axis <= cross.end
                and line.start + left + radius < cross.axis < line.start + right - radius
                for cross in lines
            ):
                continue
            width = float(right - left) / ppm
            offset = float(left + right) / 2 / ppm
            wall = floor["walls"][index]
            x, y = orient.door_center(wall, offset)
            nx, ny = (1, 0) if line.vertical else (0, 1)
            inside = [orient._room(floor, x + nx * s, y + ny * s) for s in (-0.32, 0.32)]
            if not any(inside):
                continue
            core = band[:, left:right]
            if not all(inside):
                # Never promote a missing exterior stroke to a door. Look
                # for a thinner drawn sill, and skip blank or wide vehicle gaps.
                if core.mean() < 28 or core.mean() > 0.65 * level or width > 2.5:
                    continue
                kind = "window"
            elif (
                inside[0] is not inside[1]
                and 0.6 <= width <= 2.55
                and core.mean() < 0.60 * level
                and np.max(core.mean(1)) < 0.91 * level
            ):
                kind = "passage"
            else:
                continue
            yield dict(
                wall=index,
                kind=kind,
                offset=round(offset, 6),
                width=round(width, 6),
                sill=0.86 if kind == "window" else 0,
                height=1.38 if kind == "window" else 2.18,
            )


def _entries(floor, doors):
    """Retain the second entrance of a mirrored pair of separate dwellings."""
    first = doors[0]
    side = orient.outward(floor, first)
    if side not in (1, 3):
        return [first]

    def centre(op):
        return orient.door_center(floor["walls"][op["wall"]], op["offset"])

    x, y = centre(first)
    middle = floor["source_box"][2] / (2 * floor["px_per_m"])
    party = any(
        abs(a - middle) < 0.2 and a == c and min(b, d) < y - 2 and max(b, d) > y + 2
        for a, b, c, d, _ in floor["walls"]
    )
    if party:
        for op in doors[1:]:
            u, v = centre(op)
            if (
                orient.outward(floor, op) == 4 - side
                and abs(u + x - 2 * middle) < 0.2
                and abs(v - y) < 0.15
                and abs(op["width"] - first["width"]) < 0.15
            ):
                return [first, op]
    return [first]


def _fits(floor, op):
    """Whether an opening lies within its wall, not partly past the end of it."""
    a, b, c, d, _ = floor["walls"][op["wall"]]
    return op["width"] / 2 <= op["offset"] <= abs(c - a) + abs(d - b) - op["width"] / 2


def _filled(ink, floor, op):
    """How much of an opening the clearest line along its wall covers, such as a pane."""
    ppm = floor["px_per_m"]
    a, b, c, d, thickness = floor["walls"][op["wall"]]
    x, y = orient.door_center((a, b, c, d, thickness), op["offset"])
    along, across = 0.3 * op["width"], 0.3 * thickness
    upright = abs(c - a) < abs(d - b)
    w, h = (across, along) if upright else (along, across)
    left, top = floor["source_box"][:2]
    box = [(x - w) * ppm + left, (y - h) * ppm + top, (x + w) * ppm + left, (y + h) * ppm + top]
    x0, y0, x1, y1 = (max(0, round(v)) for v in box)
    patch = ink[y0 : y1 + 1, x0 : x1 + 1] > 40
    return float(patch.mean(axis=0 if upright else 1).max()) if patch.size else 1.0


def _blank_door(ink, floor, doors):
    """A clean gap in an outer wall is the front door when the found one is drawn over.

    Furniture beside a window can look like the leaf of a door. The panes fill the gap.
    """
    crossed = [door for door in doors if _filled(ink, floor, door) >= 0.8]
    if not doors or doors[0] not in crossed:
        return doors
    if len(crossed) < len(doors):
        return [door for door in doors if door not in crossed] + crossed
    gaps = [
        op
        for op in vision.detect_openings(255 - ink, floor)
        if op["kind"] == "passage"
        and 0.65 <= op["width"] <= 1.4
        and orient.outward(floor, op) is not None
        and _filled(ink, floor, op) < 0.3
    ]
    return [dict(gaps[0], kind="door")] if len(gaps) == 1 else doors


def _openings(ink, floor, entries, lines):
    # A door symbol at a threshold overrides a conflicting window hypothesis.
    found = entries.copy()
    for op in vision.detect_openings(255 - ink, floor):
        if orient.outward(floor, op) is not None:
            continue
        if any(
            entry["wall"] == op["wall"]
            and abs(entry["offset"] - op["offset"]) < (entry["width"] + op["width"]) / 2
            for entry in entries
        ):
            continue
        found.append(op)
    for op in _breaks(ink, floor, lines):
        if len(found) >= 600:
            break
        if not any(
            prev["wall"] == op["wall"]
            and abs(prev["offset"] - op["offset"]) < (prev["width"] + op["width"]) / 2 + 0.04
            for prev in found
        ):
            found.append(op)
    return sorted(found, key=lambda item: (item["wall"], item["offset"]))


def _slant_windows(ink, edge, ppm, wall_index):
    """Integrate stroke mass perpendicular to a facade to isolate thin glazing."""
    x, y, a, b, _ = edge
    length = float(np.hypot(a - x, b - y))
    if length < 1.75 * ppm:
        return
    n = round(length)
    along = np.linspace(0, 1, n + 1)
    band = round(0.24 * ppm)
    cross = np.arange(-band, band + 1)[:, None] / length
    u = x + (a - x) * along + (b - y) * cross
    v = y + (b - y) * along - (a - x) * cross
    strip = cv2.remap(ink, u.astype(np.float32), v.astype(np.float32), cv2.INTER_LINEAR)
    mass = strip.sum(axis=0)
    solid = np.percentile(mass, 85)
    if solid < ppm * 28:
        return
    thin = (mass > 0.32 * solid) & (mass < 0.81 * solid)
    kernel = np.ones((1, max(3, round(0.1 * ppm) | 1)), np.uint8)
    glass = cv2.morphologyEx(thin.astype(np.uint8)[None], cv2.MORPH_CLOSE, kernel)[0]
    for left, right in entry_evidence._runs(glass):
        if not 0.6 * ppm <= right - left <= 2.8 * ppm or min(left, n - right) < 0.09 * ppm:
            continue
        if np.median(mass[left:right]) > 0.74 * solid:
            continue
        yield dict(
            wall=wall_index,
            kind="window",
            offset=round(float(left + right) / 2 / ppm, 6),
            width=round(float(right - left) / ppm, 6),
            height=1.38,
            sill=0.86,
        )


def _run_together(areas, rooms):
    """Whether a bedroom or bathroom was read in one enclosed area with another room."""
    held = {}
    for area in areas:
        x, y, w, h = area["rect"]
        for room in rooms:
            a, b, c, d = room["rect"]
            if x <= a + c / 2 <= x + w and y <= b + d / 2 <= y + h and room["kind"] != "other":
                held.setdefault(area["name"], set()).add((room["kind"], room["name"]))
    return any(
        len(names) > 1 and any(kind in ("bedroom", "bath") for kind, _ in names)
        for names in held.values()
    )


def recover(ink, rgb, scale, width_m, *, diagonal, ground=True):
    """A plan of one storey; the ground floor only when its front door is found."""
    gray = 255 - ink
    spare, areas = None, 0
    for bounds, lines, pieces, slants, shut in _candidates(ink, rgb, width_m, diagonal):
        x, y, a, b = bounds
        ppm = float(a - x) / width_m
        if (
            a - x < 0.55 * ink.shape[1]
            or b - y < 0.25 * ink.shape[0]
            or ppm < 8
            or not 2 <= len(pieces) <= 300
            or len({p[0] for p in pieces}) < 2
            or vision._incomplete_outline(lines, pieces, ppm)
        ):
            continue
        if spare and not (shut and len({p[0] for p in pieces}) > areas):
            continue
        floor = _level(bounds, lines, pieces, ppm)
        found = entry_evidence.detect(ink, floor, rgb=rgb)
        doors = _blank_door(ink, floor, [door for door in found if _fits(floor, door)])
        if ground and not doors:
            continue
        entries = _entries(floor, doors) if doors else []
        floor["openings"] = _openings(ink, floor, entries, [] if slants else lines)
        enclosed = floor["rooms"]
        floor["rooms"] = vision.read_rooms(gray, floor, 0, open_plan=True, textured=not slants)
        if any(orient.outward(floor, op) is None for op in entries):
            continue
        for entry in entries:
            quarter = orient.outward(floor, entry)
            wall = floor["walls"][entry["wall"]]
            x0, y0 = orient.door_center(wall, entry["offset"])
            nx, ny = orient.NORMALS[quarter]
            depth = orient.INSIDE + wall[4] / 2
            lobby = orient._room(floor, x0 - depth * nx, y0 - depth * ny)
            if (
                lobby
                and lobby["kind"] == "other"
                and lobby["name"].startswith("Oda ")
                and (lobby["rect"][2] * lobby["rect"][3] <= 19 and len(floor["openings"]) >= 3)
            ):
                lobby.update(kind="hall", name="Antre")
        notes = [
            "Renkli veya dokulu çizimden tahmin edilen duvarları, giriş kapısını ve oda adlarını kontrol edin.",
            "Ölçek algılanan dış duvarlar arasındaki genişliğe göre hesaplandı. Balkon ve veranda ölçülerini doğrulayın.",
        ]
        if slants:
            floor["oblique"] = True
            for edge in painted_floor.partitions(ink, slants, ppm, pieces, lines):
                u, v, r, t, d = edge
                floor["walls"].append(
                    [round(float(n) / ppm, 6) for n in (u - x, v - y, r - x, t - y, d)]
                )
            for edge in slants:
                u, v, r, t, d = edge
                floor["openings"].extend(_slant_windows(ink, edge, ppm, len(floor["walls"])))
                floor["walls"].append(
                    [round(float(n) / ppm, 6) for n in (u - x, v - y, r - x, t - y, d)]
                )
            notes.append(
                "Eğik cephelerde odalar küçük dikdörtgenlerle yaklaştırıldı; Blender zemini duvarlardan çıkarılan dış hatta kesilir. Eğik duvarlarda pencereleri ve iç bölmeleri kontrol edin. Bu duvarlara kapı eklenemiyor."
            )
        floor["px_per_m"] = round(ppm / scale, 6)
        floor["source_box"] = [round(float(t) / scale, 3) for t in floor["source_box"]]
        result = dict(version=1, name="Plan taslağı", floors=[floor], notes=notes)
        try:
            vision.validate(result)
        except ValueError:
            continue
        if slants or not _run_together(enclosed, floor["rooms"]):
            return result
        # With the doorways shut they may come apart.
        spare = spare or result
        areas = len({p[0] for p in pieces})
    return spare
