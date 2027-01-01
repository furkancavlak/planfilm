"""Local OSM 0.6 exports. Only shapes in metres and their drawing choices leave the reader."""

import gzip
import io
import math
import re
import zlib
from collections import defaultdict
from xml.parsers import expat

from . import around, plot, plot_file

LIMIT = 10_000_000
POINTS = 30000
LARGE = "Harita çok büyük. 10 MB altında küçük bir alanı dışa aktar."
BROKEN = "Harita okunamadı. OSM 0.6 biçiminde bir .osm veya .osm.gz dosyası seç."
WIDTHS = {"residential": 5.5, "living_street": 4, "tertiary": 7, "secondary": 8,
          "primary": 10, "unclassified": 5, "service": 3.5, "track": 3, "pedestrian": 5}
ROOFS = {"hipped": "hip", "pyramidal": "hip", "half-hipped": "hip", "gabled": "gable", "flat": "flat"}
COLOURS = {
    "white": "ffffff", "black": "000000", "grey": "808080", "gray": "808080", "red": "ff0000",
    "green": "008000", "blue": "0000ff", "yellow": "ffff00", "orange": "ffa500", "brown": "a52a2a",
    "beige": "f5f5dc", "cream": "fffdd0", "pink": "ffc0cb", "purple": "800080", "silver": "c0c0c0",
    "lightgrey": "d3d3d3", "lightgray": "d3d3d3", "darkgrey": "a9a9a9", "darkgray": "a9a9a9",
}
TAGS = {"type", "building", "building:levels", "height", "roof:shape", "building:colour", "ruins",
        "layer", "location", "highway", "lanes", "width", "sidewalk", "sidewalk:left", "sidewalk:right",
        "sidewalk:both", "sidewalk:width", "sidewalk:both:width", "sidewalk:left:width", "sidewalk:right:width"}


def _coordinate(attrs, prefix=""):
    x, y = float(attrs[prefix + "lon"]), float(attrs[prefix + "lat"])
    if not (-180 <= x <= 180 and -90 <= y <= 90):
        raise ValueError(BROKEN)
    return x, y


def _parse(raw):
    # Keep references only until ways are joined. Ignore names and other free text at the parser.
    nodes, ways, relations = {}, {}, []
    bounds = kind = refs = tags = None
    depth = 0

    def refuse(*_):
        raise ValueError(BROKEN)

    def start(name, attrs):
        nonlocal bounds, depth, kind, refs, tags
        depth += 1
        if depth == 1:
            if name != "osm" or attrs.get("version") != "0.6":
                refuse()
        elif depth == 2:
            kind = name
            if name == "bounds":
                bounds = _coordinate(attrs, "min"), _coordinate(attrs, "max")
                if any(a > b for a, b in zip(*bounds)):
                    refuse()
            elif name == "node":
                nodes[attrs["id"]] = _coordinate(attrs)
            elif name in ("way", "relation"):
                refs, tags = [], {}
                if name == "way":
                    ways[attrs["id"]] = refs, tags
                else:
                    relations.append((refs, tags))
        elif depth == 3 and kind in ("way", "relation"):
            if name == "nd" and kind == "way":
                refs.append(attrs["ref"])
            elif name == "member" and kind == "relation" and attrs.get("type") == "way":
                refs.append((attrs["ref"], attrs.get("role", "")))
            elif name == "tag" and attrs.get("k") in TAGS:
                tags[attrs["k"]] = attrs["v"][:64].strip().lower()
        elif depth > 4:
            refuse()

    def end(_):
        nonlocal depth
        depth -= 1

    parser = expat.ParserCreate()
    parser.StartDoctypeDeclHandler = parser.EntityDeclHandler = parser.ExternalEntityRefHandler = refuse
    parser.StartElementHandler, parser.EndElementHandler = start, end
    parser.Parse(raw, True)
    if not nodes:
        raise ValueError(BROKEN)
    if not bounds:
        bounds = list(zip(*[(min(axis), max(axis)) for axis in zip(*nodes.values())]))
    (x, y), (u, v) = bounds
    east, north = (x + u) / 2, (y + v) / 2
    kx, ky = plot_file.degree_scale(north)
    points = {key: (round((x - east) * kx, 4), round((north - y) * ky, 4))
              for key, (x, y) in nodes.items()}
    return points, ways, relations


def _number(text):
    match = re.fullmatch(r"([+-]?\d+(?:[.,]\d+)?)\s*m?", text or "")
    return float(match[1].replace(",", ".")) if match else 0


def _below(tags):
    return _number(tags.get("layer")) < 0 or tags.get("location") in ("underground", "underwater")


def _house(ring, tags):
    if (_below(tags) or tags.get("building") in ("", "no", "shed", "roof", "ruins", "ruin", "construction",
                                               "demolished", "collapsed", "underground")
            or tags.get("ruins") == "yes" or len(ring) < 4 or ring[0] != ring[-1]):
        return
    ring = ring[:-1]
    if len(set(ring)) < 3 or len(ring) > 2048:
        return
    # Recover the corner behind a short bevel before thinning can lose one of its ends.
    for slack in (0.02, 0.15, 0.29, 0.5, 1, 2, 4):
        corners = plot_file._corners_only(ring, slack, plot.CORNERS)
        if len(corners) <= plot.CORNERS:
            break
    if not 3 <= len(corners) <= plot.CORNERS:
        return
    corners = [(round(x, 4), round(y, 4)) for x, y in plot_file._no_bevels(corners, 0.3)]
    if len(set(corners)) != len(corners) or not around._footprint(corners):
        return
    house = {"corners": [list(p) for p in corners]}
    levels = _number(tags.get("building:levels"))
    if levels <= 0:
        levels = _number(tags.get("height")) / around.STOREY
    if levels > 0:
        house["storeys"] = min(12, max(1, int(levels + 0.5)))
    roof = ROOFS.get(tags.get("roof:shape"))
    if plot_file._size(corners) >= 500 or len(corners) > 8:
        roof = "flat"
    if roof:
        house["roof"] = roof
    tone = tags.get("building:colour", "")
    colour = COLOURS.get(tone, tone.removeprefix("#"))
    if tone.startswith("#") and re.fullmatch("[0-9a-f]{3}", colour):
        colour = "".join(c * 2 for c in colour)
    if around._colour(colour):
        house["wall"] = colour
    return house


def _street(tags):
    kind = tags["highway"].removesuffix("_link")
    if kind not in WIDTHS or _below(tags):
        return
    width = _number(tags.get("width"))
    if width <= 0:
        lanes = _number(tags.get("lanes"))
        width = lanes * 3 if lanes > 0 else WIDTHS[kind]
    sides = [tags.get("sidewalk:" + k, tags.get("sidewalk:both", tags.get("sidewalk"))) for k in ("left", "right")]
    pavement = max((_number(v) for k, v in tags.items() if k.startswith("sidewalk:") and k.endswith(":width")), default=0)
    if all(v in ("no", "none", "separate") for v in sides):
        pavement = 0
    elif pavement <= 0:
        pavement = 1.5 if kind in ("primary", "secondary", "tertiary") else 1.2
        if kind in ("track", "service") and not any(v in ("yes", "both", "left", "right") for v in sides):
            pavement = 0
    return min(30, max(2, width)), min(around.PAVEMENT, pavement)


def _chains(parts):
    """Continue through an unambiguous end, even if the next piece runs backwards."""
    ends = defaultdict(list)
    for i, part in enumerate(parts):
        for p in (part[0], part[-1]):
            ends[p].append(i)
    used = set()
    for i, part in enumerate(parts):
        if i in used:
            continue
        used.add(i)
        line = list(part)
        for _ in range(2):
            while line[0] != line[-1] and len(ends[line[-1]]) == 2:
                a, b = ends[line[-1]]
                j = b if a in used else a
                if j in used:
                    break
                used.add(j)
                tail = parts[j]
                line.extend(tail[1:] if tail[0] == line[-1] else tail[-2::-1])
            line.reverse()
        yield line


def _thin(line):
    # Bound the work even for a long zigzag. Every omitted point is within 15 cm of its chord.
    keep = {0, len(line) - 1}
    stack = [(0, len(line) - 1)]
    while stack:
        lo, hi = stack.pop()
        if hi <= lo + 1:
            continue
        if hi - lo > 512 or line[lo] == line[hi]:
            i = (lo + hi) // 2
        else:
            off, i = max((plot._to_side(*line[k], line[lo], line[hi]), k) for k in range(lo + 1, hi))
            if off <= 0.15:
                continue
        keep.add(i)
        stack.extend(((lo, i), (i, hi)))
    return [list(line[i]) for i in sorted(keep)]


def read(raw):
    """North up, east right, origin at the middle of the export."""
    if len(raw) > LIMIT:
        raise ValueError(LARGE)
    try:
        if raw.startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
                raw = stream.read(LIMIT + 1)
        if len(raw) > LIMIT:
            raise ValueError(LARGE)
        points, ways, relations = _parse(raw)
    except (OSError, EOFError, zlib.error, expat.ExpatError, LookupError, ValueError, OverflowError) as error:
        raise ValueError(LARGE if str(error) == LARGE else BROKEN) from None

    houses, roads, members = [], [], set()
    omitted = {"houses": 0, "roads": 0}
    streets = defaultdict(list)
    budget = 0

    def shape(refs):
        nonlocal budget
        budget += len(refs)
        if budget > POINTS * 4:
            raise ValueError(LARGE)
        return [points[k] for k in refs] if all(k in points for k in refs) else []

    def building(ring, tags):
        house = _house(ring, tags)
        if house:
            houses.append(house)
        else:
            omitted["houses"] += 1

    for refs, tags in relations:
        if tags.get("type") != "multipolygon":
            continue
        outer = [k for k, role in refs if role in ("outer", "") and k in ways]
        if "building" not in tags and not any("building" in ways[k][1] for k in outer):
            continue
        members.update(k for k, _ in refs)
        parts, inherited = [], {}
        for k in outer:
            part = shape(ways[k][0])
            if len(part) >= 2:
                parts.append(part)
                if "building" in ways[k][1]:
                    inherited[part[0]] = ways[k][1]
        for ring in _chains(parts):
            defaults = next((inherited[p] for p in ring if p in inherited), {})
            building(ring, {**defaults, **tags})
        if not parts:
            omitted["houses"] += 1
    for key, (refs, tags) in ways.items():
        if key not in members and "building" in tags:
            building(shape(refs), tags)
        if "highway" in tags:
            style, line = _street(tags), shape(refs)
            if style and len(set(line)) >= 2:
                streets[style].append(line)
            else:
                omitted["roads"] += 1
    for (width, pavement), parts in streets.items():
        for line in _chains(parts):
            roads.append({"line": _thin(line), "width": width, "pavement": pavement})
    if sum(len(h["corners"]) for h in houses) + sum(len(r["line"]) for r in roads) > POINTS:
        raise ValueError(LARGE)
    return {"houses": houses, "roads": roads, "omitted": omitted}
