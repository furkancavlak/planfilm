"""Window sections in metres, x from the centre, z from the sill, y through the wall."""

import math
from dataclasses import dataclass

from . import laying


def section(choice, width, height):
    """None keeps the ordinary rectangular joinery."""
    if choice not in ("arched", "segment") or width > 2.6 or height < 0.7:
        return None
    if choice == "arched" and width <= 1.8 and height - width / 2 >= 0.9 - 1e-8:
        return Head("arched", width, height, width / 2)
    return Head("segment", width, height, min(width * 0.16, height * 0.22))


@dataclass(frozen=True)
class Head:
    kind: str
    width: float
    height: float
    rise: float

    @property
    def spring(self):
        return self.height - self.rise

    def curve(self, extra=0.0):
        """A circular arc with an even number of chords so the two corners meet at the crown."""
        half, rise = self.width / 2 + extra, max(self.rise * 0.35, self.rise + extra)
        radius = (half * half + rise * rise) / (2 * rise)
        angle = 2 * math.atan2(rise, half)
        steps = 24 if self.kind == "arched" else 14
        side = [(radius * math.sin(angle * i / steps),
                 self.height + extra - radius * (1 - math.cos(angle * i / steps))) for i in range(steps)]
        side.append((half, self.spring))
        return [(-x, z) for x, z in side[:0:-1]] + side

    def corners(self):
        arc = self.curve()
        mid = len(arc) // 2
        return [arc[:mid + 1] + [(-self.width / 2, self.height)],
                arc[mid:] + [(self.width / 2, self.height)]]

    def strip(self, inner, outer):
        return self.curve(inner) + self.curve(outer)[::-1]

    def glass(self):
        r = self.width / 2
        return [(-r, 0), (r, 0)] + self.curve()[::-1]

    def joinery(self, panes):
        """Frame and glazing bars as (polygon, depth), all cut against the same chords."""
        from . import windows

        r = self.width / 2
        rim = min(0.04, r * 0.4)
        out = [(self.strip(-rim, 0), 0.064), (rectangle(-r, r, 0, 0.04), 0.064)]
        for x in (-r, r - rim):
            out.append((rectangle(x, x + rim, 0.04, self.spring), 0.064))
        count = math.ceil(self.width / 1.16)
        bars = [(self.width * k / count, 0.04, 0.036, self.height, 0.064) for k in range(1, count)]
        if panes != "plain":
            bars.extend((*bar, 0.03) for bar in windows.bars(panes, self.width, self.height))
        # End at the inner edge of the frame, so two coplanar faces never overlap.
        pane = [(-r + rim, 0.04), (r - rim, 0.04)] + self.curve(-rim)[::-1]
        for middle, z, w, h, depth in bars:
            x = middle - r
            piece = clip(pane, x - w / 2, x + w / 2, z, z + h)
            if piece:
                out.append((piece, depth))
        return out

    def feature(self, material, space, clearance):
        """The projecting dark frame in a villa's slab facing."""
        r = self.width / 2
        w = min(0.05, space, clearance)
        if w < 0.005:
            return []
        shapes = [self.strip(0, w), rectangle(-r - w, -r, 0, self.spring),
                  rectangle(r, r + w, 0, self.spring), rectangle(-r - w, r + w, -w, 0)]
        return [(material, p, -0.02, 0.14) for p in shapes]

    def surround(self, spec, space, clearance, thickness=0.24):
        """(material, section, back, front) and the jamb width, measured from the outer face."""
        style, relief = spec["window"], spec.get("relief", 0)
        material, sill = spec["surround"], spec["sill"]
        jamb, back, front, foot, lip, depth = {
            "liner": (0, -0.118, 0.012 + relief, 0.035, 0.03, 0.11),
            "surround": (0.16, -0.003, 0.027 + relief, 0.075, 0.13, 0.075 + relief),
            "deep": (0.20, -0.01, 0.12, 0.09, 0.18, 0.15),
            "casing": (0.11, -0.002, 0.028 + relief, 0.05, 0.15, 0.08 + relief),
        }[style]
        r = self.width / 2
        jamb = max(0, min(jamb, space, clearance))
        lip = max(0, min(lip, space))
        out = [(sill, rectangle(-r - lip, r + lip, -foot, 0), -0.02, depth)]
        if jamb < 0.01:
            material, inner, outer = spec["frame"], -min(0.024, r * 0.4), 0
            back, front = -0.118, 0.012 + relief
        else:
            inner, outer = 0, jamb
        out.append((material, self.strip(inner, outer), back, front))
        for side in (-1, 1):
            a, b = sorted((side * (r + inner), side * (r + outer)))
            out.append((material, rectangle(a, b, 0, self.spring), back, front))
        if style == "casing" and jamb and clearance >= jamb + 0.03 and space >= jamb + 0.03:
            out.append((material, self.strip(jamb, jamb + 0.03), back, front + 0.04))
        if (spec.get("kit") or {}).get("trim") and clearance > outer + 0.04:
            w = min(0.09, r * 0.28)
            z = self.height
            key = [(-w * 0.7, z), (w * 0.7, z), (w, z + outer + 0.04), (-w, z + outer + 0.04)]
            out.append((spec["surround"], key, 0, front + 0.055))
        # The room side stays flush even on a thin wall with a curtain track.
        return [(mat, shape, max(-thickness, back), front) for mat, shape, back, front in out], jamb


def rectangle(a, b, low, high):
    return [(a, low), (b, low), (b, high), (a, high)]


def clip(polygon, a, b, low, high):
    for axis, at, keep in ((0, a, 1), (0, b, -1), (1, low, 1), (1, high, -1)):
        polygon = laying._cut(polygon, axis, at, keep)
    polygon = laying._tidy(polygon)
    return polygon if len(polygon) >= 3 else []


def prism(polygon, back, front):
    """Counterclockwise in x,z. The first two faces look along -y and +y."""
    n = len(polygon)
    points = [(x, y, z) for y in (back, front) for x, z in polygon]
    faces = [tuple(range(n)), tuple(reversed(range(n, 2 * n)))]
    for i in range(n):
        j = (i + 1) % n
        faces.append((i, i + n, j + n, j))
    return points, faces


def reveals(head, thickness, sign):
    """Split the soffit under the frame. Only the outer half takes the facade finish."""
    for polygon in head.corners():
        points, faces = prism(polygon, -thickness / 2, thickness / 2)
        n = len(polygon)
        points.extend((x, 0, z) for x, z in polygon)
        outside = [int(sign > 0)]
        for i in range(n):
            j = (i + 1) % n
            faces[i + 2] = (i, i + 2 * n, j + 2 * n, j)
            faces.append((i + 2 * n, i + n, j + n, j + 2 * n))
            outside.append(i + 2 + (n if sign > 0 else 0))
        yield points, faces, outside


def near_light(spec, op, openings):
    """A door and a close sidelight share the gap. Keep projecting trim off the glass."""
    if spec.get("head") not in ("arched", "segment"):
        return False
    for other in openings:
        if {op["kind"], other["kind"]} != {"door", "window"}:
            continue
        gap = abs(op["offset"] - other["offset"]) - (op["width"] + other["width"]) / 2
        if gap < 0.45:
            return True
    return False


def at(spec, opening):
    if opening["kind"] == "window":
        return section(spec.get("head"), opening["width"], opening.get("height", 1.38))
    return None
