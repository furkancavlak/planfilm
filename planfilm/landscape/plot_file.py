"""Closed outlines from a KML, GeoJSON or DXF file, as shapes in metres.

Pure data, nothing is downloaded. Map coordinates are turned into metres round the outline's
own middle and forgotten: what comes out holds no place, address or plot number. x points
right and y down the sheet, like the plan, so north in the file is up.
"""

import json
import math
import re
from xml.etree import ElementTree

from . import plot

MOST = 40  # outlines listed, largest first
STRAIGHT = 0.02  # m a corner may lie off a straight side before it counts
DEGREES = 0.05  # degrees: a longer outline is in metres, not longitude and latitude
UNITS = {1: 0.0254, 2: 0.3048, 4: 0.001, 5: 0.01, 6: 1.0}  # $INSUNITS of a DXF
ARC = math.radians(15)


def read(raw):
    """{"outlines": [{"corners", "area", "layer"}]}, largest first."""
    text = _text(raw)
    start = text.lstrip()[:1]
    if start == "<":
        found = _kml(text)
    elif start in ("{", "["):
        found = _geojson(text)
    elif re.match(r"\s*(999\r?\n.*\r?\n\s*)*0\r?\n\s*SECTION", text):
        found = _dxf(text)
    else:
        raise ValueError("Bu dosya okunamadı. KML, GeoJSON ya da metin biçiminde DXF yükle.")
    out = []
    for ring, layer in found:
        ring = tidy(ring)
        if 3 <= len(ring) <= plot.CORNERS and plot.AREA[0] <= abs(plot.area(ring)) <= plot.AREA[1]:
            entry = {"corners": [list(p) for p in ring], "area": round(abs(plot.area(ring)), 1), "layer": layer[:60]}
            if entry not in out:
                out.append(entry)
    if not out:
        raise ValueError("Dosyada arsa olabilecek kapalı bir sınır yok. Sınır 30–10.000 m² ve en çok 40 köşeli olmalı.")
    out.sort(key=lambda entry: -entry["area"])
    return {"outlines": out[:MOST]}


def _text(raw):
    if raw[:2] == b"PK":
        raise ValueError("Bu dosya sıkıştırılmış. İçindeki KML, GeoJSON ya da DXF dosyasını çıkarıp yükle.")
    if raw[:18] == b"AutoCAD Binary DXF" or raw[:4] == b"AC10":
        raise ValueError("Bu çizim ikili biçimde. Metin biçiminde DXF olarak kaydedip yükle.")
    for code in ("utf-8-sig", "cp1254", "latin-1"):
        try:
            return raw.decode(code)
        except UnicodeDecodeError:
            continue


def tidy(ring):
    """The outline round its own middle, without repeated corners and those on a straight side."""
    ring = [p for i, p in enumerate(ring) if math.dist(p, ring[i - 1]) > 0.01 or len(ring) == 1]
    changed = True
    while changed and len(ring) > 3:
        changed = False
        for i, p in enumerate(ring):
            a, b = ring[i - 1], ring[(i + 1) % len(ring)]
            if a != b and plot._to_side(*p, a, b) < STRAIGHT:
                del ring[i]
                changed = True
                break
    if len(ring) < 3:
        return []
    x = (min(p[0] for p in ring) + max(p[0] for p in ring)) / 2
    y = (min(p[1] for p in ring) + max(p[1] for p in ring)) / 2
    return [(round(px - x, 3), round(py - y, 3)) for px, py in ring]


def _metres(points):
    """Points as (x right, y down) in metres; longitude and latitude are told by their size."""
    points = [(float(p[0]), float(p[1])) for p in points]
    if len(points) < 3 or not all(math.isfinite(v) for p in points for v in p):
        return []
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    east, north = xs[0], ys[0]
    wide = max(max(xs) - min(xs), max(ys) - min(ys))
    kx = ky = 1.0
    if wide < DEGREES and max(map(abs, xs)) <= 180 and max(map(abs, ys)) < 89:
        # Radii of the WGS 84 ellipsoid at this latitude; exact to millimetres over a plot.
        s, e2 = math.sin(math.radians(north)), 0.00669437999014
        n = 6378137.0 / math.sqrt(1 - e2 * s * s)
        kx = math.radians(n * math.cos(math.radians(north)))
        ky = math.radians(n * (1 - e2) / (1 - e2 * s * s))
    return [((x - east) * kx, (north - y) * ky) for x, y in points]


def _kml(text):
    if re.search(r"<!(DOCTYPE|ENTITY)", text, re.I):
        raise ValueError("Bu KML dosyası okunamadı.")
    try:
        root = ElementTree.fromstring(text.lstrip())
    except (ElementTree.ParseError, ValueError):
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
                points = [p.split(",") for p in found.split()]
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
        while stack:
            node = stack.pop()
            if isinstance(node, list):
                stack.extend(reversed(node))
                continue
            if not isinstance(node, dict):
                continue
            kind, at = node.get("type"), node.get("coordinates")
            if kind == "Polygon":
                out.append((_metres(at[0]), ""))
            elif kind == "MultiPolygon":
                out.extend((_metres(part[0]), "") for part in at)
            elif kind == "LineString" and len(at) > 3 and at[0][:2] == at[-1][:2]:
                out.append((_metres(at), ""))
            stack.extend(node[k] for k in ("geometries", "geometry", "features") if node.get(k))
    except (ValueError, TypeError, IndexError, KeyError, RecursionError):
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


def _dxf(text):
    lines = text.splitlines()
    try:
        pairs = [(int(lines[i]), lines[i + 1].strip()) for i in range(0, len(lines) - 1, 2)]
        unit, rings, section = 0, [], ""
        i = 0
        while i < len(pairs):
            code, value = pairs[i]
            i += 1
            if code == 9 and value == "$INSUNITS" and i < len(pairs):
                unit = int(pairs[i][1])
            if code != 0:
                continue
            if value == "SECTION" and i < len(pairs):
                section = pairs[i][1]
            if section != "ENTITIES" or value not in ("LWPOLYLINE", "POLYLINE"):
                continue
            end = i
            while end < len(pairs) and pairs[end][0] != 0:
                end += 1
            own = pairs[i:end]
            flags = next((int(v) for c, v in own if c == 70), 0)
            layer = next((v for c, v in own if c == 8), "")
            points = []
            if value == "LWPOLYLINE":
                _corners(own, points)
            else:
                while end < len(pairs) and pairs[end][1] == "VERTEX":
                    start = end = end + 1
                    while end < len(pairs) and pairs[end][0] != 0:
                        end += 1
                    _corners(pairs[start:end], points)
            i = end
            closed = flags & 1 or len(points) > 3 and math.dist(points[0][:2], points[-1][:2]) < 1e-6
            if closed and len(points) >= 3:
                around = zip(points, points[1:] + points[:1])
                rings.append(([p for a, b in around for p in _bulged(tuple(a[:2]), tuple(b[:2]), a[2])], layer))
    except (ValueError, IndexError):
        raise ValueError("Bu DXF dosyası okunamadı.") from None
    # The unit in the header is often left at its default, so it counts only when a plot fits.
    for scale in dict.fromkeys((UNITS.get(unit, 1.0), 1.0, 0.01, 0.001)):
        sized = [([((x - r[0][0]) * scale, (r[0][1] - y) * scale) for x, y in r], layer) for r, layer in rings]
        if any(plot.AREA[0] <= abs(plot.area(r)) <= plot.AREA[1] for r, _ in sized):
            return sized
    return []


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
