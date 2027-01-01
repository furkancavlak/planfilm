"""Closed outlines from a KML, GeoJSON or DXF file, as shapes in metres.

Pure data, nothing is downloaded. Map coordinates are turned into metres round the outline's
own middle and forgotten: what comes out holds no place, address or plot number. x points
right and y down the sheet, like the plan, so north in the file is up. A DXF may also hold the
heights of the corners; they are passed on as they are written, in metres.
"""

import json
import math
import re
from xml.etree.ElementTree import TreeBuilder
from xml.parsers import expat

from . import plot

MOST = 200  # outlines listed, largest first
SLACK = 0.02, 0.05, 0.1, 0.2  # m a left out corner may lie off its side; more only for round outlines
SHARED = 1.0  # m: how far the corner behind a short bevel may lie from it
DEGREES = 0.05  # degrees: a longer outline is in metres, not longitude and latitude
UNITS = {"m": 1.0, "cm": 0.01, "mm": 0.001, "ft": 0.3048, "in": 0.0254}
HEADER = {1: "in", 2: "ft", 4: "mm", 5: "cm", 6: "m"}  # $INSUNITS of a DXF
ARC = math.radians(15)
NEAR = 0.3  # m: a height this close to a corner is the corner's


def read(raw, unit=None):
    """{"outlines": [{"corners", "area", "layer"}], "more", "unit"}, largest first.

    An outline of a DXF that gives the height of every corner also has ``heights``.

    ``more`` counts outlines beyond the list. ``unit`` is what the lengths of a DXF were taken
    for, None for the other files; pass one of ``UNITS`` to read the DXF in that unit."""
    text, height = _text(raw), None
    start = text.lstrip()[:1]
    if start == "<":
        found, unit = _kml(text), None
    elif start in ("{", "["):
        found, unit = _geojson(text), None
    elif _starts_dxf(text):
        found, unit, height = _dxf(text, unit)
    else:
        raise ValueError("Bu dosya okunamadı. KML, GeoJSON ya da metin biçiminde DXF yükle.")
    out, seen, refused = [], set(), None
    for number, (ring, layer) in sorted(enumerate(found), key=lambda entry: -_size(entry[1][0])):
        if not plot.AREA[0] * 0.9 <= _size(ring) <= plot.AREA[1] * 1.1:
            continue
        ring, middle = _tidy(ring)
        key = tuple(ring), layer
        if key in seen:
            continue
        seen.add(key)
        entry = {"corners": [list(p) for p in ring], "area": round(_size(ring), 2), "layer": layer[:60]}
        try:
            # Only what can be saved is offered.
            plot.check({"site": {"plot": {"corners": entry["corners"]}}})
        except ValueError as why:
            refused = refused or why
            continue
        high = height and _heights(ring, middle, lambda x, y, n=number: height(n, x, y))
        if high:
            entry["heights"] = high
        out.append(entry)
    if not out and refused:
        raise refused
    if not out and unit:
        raise ValueError("Çizimde arsa olabilecek kapalı bir sınır yok. Sınırı tek kapalı çizgi yap, blok içindeyse patlat.")
    if not out:
        raise ValueError("Dosyada arsa olabilecek kapalı bir sınır yok. Sınır 30–10.000 m² ve en çok 40 köşeli olmalı.")
    out.sort(key=lambda entry: -entry["area"])
    return {"outlines": out[:MOST], "more": max(0, len(out) - MOST), "unit": unit}


def _text(raw):
    if raw[:2] == b"PK":
        raise ValueError("Bu dosya sıkıştırılmış. İçindeki KML, GeoJSON ya da DXF dosyasını çıkarıp yükle.")
    if raw[:18] == b"AutoCAD Binary DXF" or raw[:4] == b"AC10":
        raise ValueError("Bu çizim ikili biçimde. Metin biçiminde DXF olarak kaydedip yükle.")
    codes = ("utf-16",) if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ("utf-8-sig", "cp1254")
    for code in (*codes, "latin-1"):
        try:
            return raw.decode(code)
        except UnicodeDecodeError:
            continue


def _size(ring):
    if len(ring) < 3:
        return 0.0
    x, y = ring[0]  # near zero, where the products keep their digits
    return abs(plot.area([(p[0] - x, p[1] - y) for p in ring]))


def _heights(ring, middle, height):
    """The height written next to each corner, or None when one has none or all are the same."""
    out = [height(x + middle[0], y + middle[1]) for x, y in ring]
    if any(v is None for v in out) or max(out) - min(out) < 0.01:
        return None
    return [round(v, 3) + 0.0 for v in out]


def tidy(ring):
    """The outline round its own middle with the corners that matter, or []."""
    return _tidy(ring)[0]


def _tidy(ring):
    """``tidy`` and the middle that was taken off."""
    apart = []
    for p in ring:
        if not apart or math.dist(p, apart[-1]) > 0.01:
            apart.append(p)
    if len(apart) > 1 and math.dist(apart[0], apart[-1]) <= 0.01:
        apart.pop()
    ring, none = apart, ([], (0.0, 0.0))
    if len(ring) < 3:
        return none
    for slack in SLACK:
        out = _corners_only(ring, slack)
        if len(out) <= plot.CORNERS:
            break
    out = _no_bevels(out)
    if len(out) < 3:
        return none
    x = (min(p[0] for p in out) + max(p[0] for p in out)) / 2
    y = (min(p[1] for p in out) + max(p[1] for p in out)) / 2
    return [(round(px - x, 3), round(py - y, 3)) for px, py in out], (x, y)


def _corners_only(ring, slack, limit=None):
    """Without the points that lie on a side (Douglas-Peucker from two far corners)."""
    first = max(range(len(ring)), key=lambda i: math.dist(ring[0], ring[i]))
    ring = ring[first:] + ring[:first]
    far = max(range(len(ring)), key=lambda i: math.dist(ring[0], ring[i]))
    ring.append(ring[0])
    keep, stack = {0, far}, [(0, far), (far, len(ring) - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi - lo < 2:
            continue
        off, i = max((plot._to_side(*ring[i], ring[lo], ring[hi]), i) for i in range(lo + 1, hi))
        if off >= slack:
            keep.add(i)
            if limit and len(keep) > limit:
                return ring[:-1]
            stack += [(lo, i), (i, hi)]
    return [ring[i] for i in sorted(keep)]


def _no_bevels(ring, shortest=plot.SIDE):
    """Sides too short for a plot become the corner they cut off."""
    ring = list(ring)
    while len(ring) > 3:
        i = min(range(len(ring)), key=lambda i: math.dist(ring[i - 1], ring[i]))
        a, b = ring[i - 1], ring[i]
        if math.dist(a, b) >= shortest + 0.002:
            break
        p, q = ring[i - 2], ring[(i + 1) % len(ring)]
        corner = middle = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        ux, uy, vx, vy = a[0] - p[0], a[1] - p[1], b[0] - q[0], b[1] - q[1]
        turn = ux * vy - uy * vx
        if abs(turn) > 1e-9:
            t = ((q[0] - p[0]) * vy - (q[1] - p[1]) * vx) / turn
            met = p[0] + ux * t, p[1] + uy * t
            if math.dist(met, middle) <= SHARED:
                corner = met
        ring[i] = corner
        del ring[i - 1]
    return ring


def _metres(points, mercator=False):
    """Points as (x right, y down) in metres; longitude and latitude are told by their size."""
    points = [(float(p[0]), float(p[1])) for p in points]
    if mercator:  # the web map's metres grow towards the poles, so back to degrees
        points = [(math.degrees(x / 6378137.0), math.degrees(math.atan(math.sinh(y / 6378137.0)))) for x, y in points]
    if len(points) < 3 or not all(math.isfinite(v) for p in points for v in p):
        return []
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    east, north = xs[0], ys[0]
    wide = max(max(xs) - min(xs), max(ys) - min(ys))
    kx = ky = 1.0
    if wide < DEGREES and max(map(abs, xs)) <= 180 and max(map(abs, ys)) < 89:
        kx, ky = degree_scale(north)
    return [((x - east) * kx, (north - y) * ky) for x, y in points]


def degree_scale(north):
    """Metres per degree on the WGS 84 ellipsoid at this latitude."""
    s, e2 = math.sin(math.radians(north)), 0.00669437999014
    n = 6378137.0 / math.sqrt(1 - e2 * s * s)
    return math.radians(n * math.cos(math.radians(north))), math.radians(n * (1 - e2) / (1 - e2 * s * s))


def _starts_dxf(text):
    """Whether the first pair of lines after the comments (999) opens a section."""
    lines = iter(text.lstrip().splitlines())
    for code in lines:
        value = next(lines, "")
        if code.strip() != "999":
            return code.strip() == "0" and value.strip() == "SECTION"
    return False


def _tree(text):
    """The root of an XML text. The parser stops at a document type, so that no entity in it
    can grow."""
    def refuse(*_):
        raise ValueError("Bu KML dosyası okunamadı.")

    builder = TreeBuilder()
    parser = expat.ParserCreate(namespace_separator="}")
    parser.buffer_text = True
    parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = refuse
    parser.StartElementHandler = builder.start
    parser.EndElementHandler = builder.end
    parser.CharacterDataHandler = builder.data
    parser.Parse(text, True)
    return builder.close()


def _kml(text):
    try:
        root = _tree(text.lstrip())
    except (expat.ExpatError, ValueError):
        raise ValueError("Bu KML dosyası okunamadı.") from None

    def kind(node):
        return node.tag.rsplit("}", 1)[-1] if isinstance(node.tag, str) else ""

    out = []

    def walk(root):
        stack = [root]
        while stack:
            node = stack.pop()
            name = kind(node)
            if name == "innerBoundaryIs":
                continue
            if name in ("LinearRing", "LineString"):
                found = next((c.text or "" for c in node if kind(c) == "coordinates"), "")
                points = [p.split(",") for p in ",".join(part.strip() for part in found.split(",")).split()]
                if name == "LinearRing" or len(points) > 3 and points[0][:2] == points[-1][:2]:
                    out.append((_metres(points), ""))
            stack.extend(reversed(node))

    try:
        walk(root)
    except (ValueError, IndexError):
        raise ValueError("Bu KML dosyası okunamadı.") from None
    return out


def _geojson(text):
    out = []
    try:
        stack = [json.loads(text)]
        # Old files may name a coordinate system; the one of web maps is not in true metres.
        web = isinstance(stack[0], dict) and re.search(r"\b(3857|900913|102100)\b", json.dumps(stack[0].get("crs")))
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(reversed(node))
                continue
            if not isinstance(node, dict):
                continue
            kind, at = node.get("type"), node.get("coordinates")
            if kind == "Polygon":
                out.append((_metres(at[0], web), ""))
            elif kind == "MultiPolygon":
                out.extend((_metres(part[0], web), "") for part in at)
            elif kind == "LineString" and len(at) > 3 and at[0][:2] == at[-1][:2]:
                out.append((_metres(at, web), ""))
            stack.extend(node[k] for k in ("geometries", "geometry", "features") if node.get(k))
    except (ValueError, TypeError, IndexError, KeyError, OverflowError, RecursionError):
        raise ValueError("Bu GeoJSON dosyası okunamadı.") from None
    return out


def _bulged(a, b, bulge):
    """The points of an arc between two DXF corners, without the last one."""
    out = [a]
    if abs(bulge) > 1e-6 and a != b:
        turn = 4 * math.atan(bulge)
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        k = (1 / bulge - bulge) / 4
        cx, cy = mx - (b[1] - a[1]) * k, my + (b[0] - a[0]) * k
        for i in range(1, count := max(2, math.ceil(abs(turn) / ARC))):
            c, s = math.cos(turn * i / count), math.sin(turn * i / count)
            dx, dy = a[0] - cx, a[1] - cy
            out.append((cx + dx * c - dy * s, cy + dx * s + dy * c))
    return out


def _dxf(text, unit=None):
    lines = text.splitlines()
    try:
        pairs = [(int(lines[i]), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
        header, rings, loose, section, spots = None, [], {}, "", []
        i = 0
        while i < len(pairs):
            code, value = pairs[i]
            i += 1
            if code == 9 and value == "$INSUNITS" and i < len(pairs):
                header = HEADER.get(int(pairs[i][1]))
            if code != 0:
                continue
            if value == "SECTION" and i < len(pairs):
                section = pairs[i][1]
            if section != "ENTITIES" or value not in ("LWPOLYLINE", "POLYLINE", "LINE", "POINT"):
                continue
            end = i
            while end < len(pairs) and pairs[end][0] != 0:
                end += 1
            own = pairs[i:end]
            first = {}
            for c, v in own:
                first.setdefault(c, v)
            layer = first.get(8, "")
            if value in ("POINT", "LINE") and int(first.get(67, 0)) != 1:
                for c in (10, 11) if value == "LINE" else (10,):
                    if float(first.get(c + 20, 0)):
                        spots.append(tuple(float(first[k]) for k in (c, c + 10, c + 20)))
            if value == "POINT":
                i = end
                continue
            points = []
            if value == "LWPOLYLINE":
                _corners(own, points)
            elif value == "POLYLINE":
                while end < len(pairs) and pairs[end][1] == "VERTEX":
                    start = end = end + 1
                    while end < len(pairs) and pairs[end][0] != 0:
                        end += 1
                    _corners(pairs[start:end], points)
                    corner = dict(pairs[start:end][::-1])
                    if int(first.get(67, 0)) != 1 and float(corner.get(30, 0)):
                        spots.append(tuple(float(corner[k]) for k in (10, 20, 30)))
            i = end
            if int(first.get(67, 0)) == 1:  # the frame and the texts of the printed sheet
                continue
            if value == "LINE":
                a, b = ((float(first[c]), float(first[c + 10])) for c in (10, 11))
                loose.setdefault(layer, []).append((a, b))
                continue
            closed = int(first.get(70, 0)) & 1
            long = sum(math.dist(a[:2], b[:2]) for a, b in zip(points, points[1:]))
            if len(points) > 3 and math.dist(points[0][:2], points[-1][:2]) <= long * 1e-4:
                closed = True
                points.pop()
            if len(points) < 2:
                continue
            around = list(zip(points, points[1:] + points[:1]))
            shape = [p for a, b in around[: None if closed else -1] for p in _bulged(tuple(a[:2]), tuple(b[:2]), a[2])]
            if not closed:
                shape.append(tuple(points[-1][:2]))
            if float(first.get(230, 1)) < 0:  # drawn from below: its own x runs the other way
                shape = [(-x, y) for x, y in shape]
            if closed:
                rings.append((shape, layer))
            else:
                loose.setdefault(layer, []).extend(zip(shape, shape[1:]))
        for layer, sides in loose.items():
            rings += [(ring, layer) for ring in _joined(sides)]
    except (ValueError, IndexError, KeyError, OverflowError):
        raise ValueError("Bu DXF dosyası okunamadı.") from None
    unit = unit or _unit(rings, header)
    k = UNITS[unit]
    if not all(math.isfinite(v) for p in spots for v in p):
        raise ValueError("Bu DXF dosyası okunamadı.")
    # The heights by place, so that a large drawing is still read at once.
    cells = {}
    for x, y, z in spots:
        cells.setdefault((x * k // NEAR, y * k // NEAR), []).append((x * k, y * k, z * k))

    def height(number, x, y):
        """Height next to a point of an outline as given out here, or None."""
        first = rings[number][0][0]
        x, y = x + first[0] * k, first[1] * k - y
        u, v = x // NEAR, y // NEAR
        near = [(math.dist((x, y), p[:2]), p[2]) for a in (-1, 0, 1) for b in (-1, 0, 1) for p in cells.get((u + a, v + b), ())]
        far, high = min(near, default=(NEAR + 1, 0.0))
        return high if far <= NEAR else None

    return [([((x - r[0][0]) * k, (r[0][1] - y) * k) for x, y in r], layer) for r, layer in rings], unit, height if cells else None


def _joined(sides):
    """Closed outlines drawn as single lines that meet end to end."""
    ends = [p for side in sides for p in side]
    if not all(math.isfinite(v) for p in ends for v in p):
        raise ValueError
    grain = max(max(p[k] for p in ends) - min(p[k] for p in ends) for k in (0, 1)) * 1e-5 or 1.0
    meet, at = {}, {}
    for a, b in sides:
        u, v = ((round(p[0] / grain), round(p[1] / grain)) for p in (a, b))
        if u != v:
            at.setdefault(u, a)
            at.setdefault(v, b)
            meet.setdefault(u, set()).add(v)
            meet.setdefault(v, set()).add(u)
    out, done = [], set()
    for start in meet:
        if start in done:
            continue
        group, stack = {start}, [start]
        while stack:
            for near in meet[stack.pop()] - group:
                group.add(near)
                stack.append(near)
        done |= group
        if len(group) < 3 or any(len(meet[p]) != 2 for p in group):
            continue
        ring, before = [start], None
        while len(ring) < len(group):
            after = next(p for p in meet[ring[-1]] if p != before)
            before = ring[-1]
            ring.append(after)
        out.append([at[p] for p in ring])
    return out


def _unit(rings, header):
    """The unit of a DXF. Its header is often left at the default, so sizes decide with it."""
    if not rings:
        return header or "m"
    x, y = rings[0][0][0]
    if 1e5 <= abs(x) < 1e8 and 1e6 <= abs(y) < 1e7:
        return "m"  # the eastings and northings of a survey
    sizes = [_size(ring) for ring, _ in rings]
    order = dict.fromkeys(([header] if header else []) + ["m", "cm", "mm"])

    def fits(size, name):
        return plot.AREA[0] <= size * UNITS[name] ** 2 <= plot.AREA[1]

    # The plot is mostly the largest outline; else a frame round the drawing is.
    return next((u for u in order if fits(max(sizes), u)), None) or next(
        (u for u in order if any(fits(size, u) for size in sizes)), header or "m")


def _corners(pairs, points):
    for code, value in pairs:
        if code == 10:
            points.append([float(value), 0.0, 0.0])
        elif code == 20 and points:
            points[-1][1] = float(value)
        elif code == 42 and points:
            points[-1][2] = float(value)
    if not all(math.isfinite(v) for p in points for v in p):
        raise ValueError
