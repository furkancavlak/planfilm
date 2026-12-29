"""Quarter-turn plan frames that bring an exterior entrance to the front facade (+Y).

World coordinates are x to the right and y down the sheet. The tour, the camera
and the Blender facade were written for an entrance on the bottom facade. Other
facades are handled by turning a deep copy of the plan, never the plan itself.
"""

import math
from copy import deepcopy

# Outward normal of the entrance. The index is the number of clockwise quarter
# turns (on the sheet) that bring that facade to the front.
NORMALS = ((0, 1), (1, 0), (0, -1), (-1, 0))
INSIDE = 0.55
OUTSIDE = 0.05


def _room(level, x, y):
    for room in level["rooms"]:
        a, b, w, d = room["rect"]
        if a < x < a + w and b < y < b + d:
            return room
    return None


def horizontal(wall):
    return abs(wall[3] - wall[1]) < 0.0001


def door_center(wall, offset):
    """Centre of an opening on its wall axis, exact for axis-aligned walls."""
    x0, y0, x1, y1 = wall[:4]
    if horizontal(wall):
        return x0 + math.copysign(offset, x1 - x0), y0
    return x0, y0 + math.copysign(offset, y1 - y0)


def outward(level, opening):
    """Quarter turns for an exterior door or passage, or None when it is not one.

    The inside must be a room other than a terrace, and the outside must be open
    ground or a terrace. Interior doors, parapets and windows are rejected.
    """
    if not isinstance(opening, dict) or opening.get("kind") not in ("door", "passage"):
        return None
    walls = level.get("walls", [])
    index = opening.get("wall")
    if type(index) is not int or not 0 <= index < len(walls):
        return None
    if index in level.get("parapets", []):
        return None
    wall = walls[index]
    if not horizontal(wall) and abs(wall[2] - wall[0]) >= 0.0001:
        return None
    x, y = door_center(wall, opening["offset"])
    half = wall[4] / 2
    flat = horizontal(wall)
    for quarter, (nx, ny) in enumerate(NORMALS):
        if (nx == 0) != flat:
            continue
        inner = _room(level, x - nx * half - nx * INSIDE, y - ny * half - ny * INSIDE)
        outer = _room(level, x + nx * half + nx * OUTSIDE, y + ny * half + ny * OUTSIDE)
        if (
            inner is not None
            and inner["kind"] != "terrace"
            and (outer is None or outer["kind"] == "terrace")
        ):
            return quarter
    return None


def entry_quarter(plan):
    """Quarter turns that bring the tour entrance to the front, 0 if unknown.

    Malformed tours return 0, so the regular validation reports their errors.
    A top entrance additionally requires the camera to start above the wall;
    a valid bottom-facade tour is therefore never turned.
    """
    try:
        tour = plan["tour"]
        level = plan["floors"][0]
        entry = tour["entry"]
        if type(entry) is not int or not 0 <= entry < len(level["openings"]):
            return 0
        opening = level["openings"][entry]
        quarter = outward(level, opening)
        if quarter == 2:
            start = tour["path"][0][1]
            if type(start) not in (int, float) or not start < level["walls"][opening["wall"]][1]:
                return 0
    except (KeyError, TypeError, IndexError, AttributeError):
        return 0
    return quarter or 0


def _bounds(plan):
    xs, ys = [], []
    for level in plan["floors"]:
        for x0, y0, x1, y1, _ in level["walls"]:
            xs += (x0, x1)
            ys += (y0, y1)
        for room in level["rooms"]:
            x, y, w, d = room["rect"]
            xs += (x, x + w)
            ys += (y, y + d)
    if not xs:
        return 0, 0, 0, 0
    return min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)


def _coordinate(value):
    return type(value) in (int, float) and math.isfinite(value)


class Frame:
    """Clockwise quarter turns that keep the top-left corner of the plan bounds."""

    def __init__(self, quarter, left=0, top=0, width=0, height=0):
        self.quarter = quarter % 4
        self.left, self.top, self.width, self.height = left, top, width, height

    @classmethod
    def of(cls, plan, quarter):
        return cls(quarter, *_bounds(plan))

    @property
    def turn(self):
        """Degrees added to a walk yaw (0 = looking towards -Y, +90 = towards +X)."""
        return 90 * self.quarter

    def inverse(self):
        width, height = (self.height, self.width) if self.quarter % 2 else (self.width, self.height)
        return Frame(-self.quarter, self.left, self.top, width, height)

    def point(self, p):
        x, y = p[0], p[1]
        if not self.quarter:
            return x, y
        u, v = x - self.left, y - self.top
        if self.quarter == 1:
            u, v = self.height - v, u
        elif self.quarter == 2:
            u, v = self.width - u, self.height - v
        else:
            u, v = v, self.width - u
        return self.left + u, self.top + v

    def _list(self, p):
        """Map [x, y, ...] lists, leaving malformed values to the validators."""
        if isinstance(p, list) and len(p) >= 2 and all(_coordinate(v) for v in p[:2]):
            return [*self.point(p), *p[2:]]
        return p

    def rect(self, rect):
        x, y, w, d = rect
        a, b = self.point((x, y))
        c, e = self.point((x + w, y + d))
        size = (d, w) if self.quarter % 2 else (w, d)
        return [min(a, c), min(b, e), *size]

    def plan(self, plan):
        """Return a turned deep copy. Indices of walls, openings and items are kept."""
        result = deepcopy(plan)
        for level in result["floors"]:
            level["walls"] = [
                [*self.point(w[:2]), *self.point(w[2:4]), w[4]] for w in level["walls"]
            ]
            for room in level["rooms"]:
                room["rect"] = self.rect(room["rect"])
            for item in level.get("items", []):
                item["rect"] = self.rect(item["rect"])
                angle = item.get("rotation", 0)
                if angle in (0, 90, 180, 270):
                    item["rotation"] = (angle + self.turn) % 360
            camera = level.get("camera")
            if isinstance(camera, dict):
                for key in ("eye", "target"):
                    if key in camera:
                        camera[key] = self._list(camera[key])
        site = result.get("site")
        own = site.get("plot") if isinstance(site, dict) else None
        if isinstance(own, dict) and isinstance(own.get("corners"), list):
            own["corners"] = [self._list(p) for p in own["corners"]]
        near = site.get("around") if isinstance(site, dict) else None
        for group, key in (("houses", "corners"), ("roads", "line")):
            for thing in (near.get(group) or []) if isinstance(near, dict) else []:
                thing[key] = [self._list(p) for p in thing[key]]
        for view in (near.get("view") or []) if isinstance(near, dict) else []:
            for key in ("from", "to"):
                view[key] = (view[key] + self.turn) % 360
        shots = result.get("edit")
        for shot in (shots.get("setups") or []) if isinstance(shots, dict) else []:
            for key in ("eye", "target"):
                if isinstance(shot, dict) and key in shot:
                    shot[key] = self._list(shot[key])
        tour = result.get("tour")
        if isinstance(tour, dict):
            if isinstance(tour.get("path"), list):
                tour["path"] = [self._list(p) for p in tour["path"]]
            if "target" in tour:
                tour["target"] = self._list(tour["target"])
            stops = tour.get("walk")
            if not isinstance(stops, list):
                return result
            for stop in stops:
                if not isinstance(stop, dict):
                    continue
                if "eye" in stop:
                    stop["eye"] = self._list(stop["eye"])
                yaw = stop.get("yaw")
                if _coordinate(yaw):
                    yaw += self.turn
                    stop["yaw"] = yaw - 360 if yaw > 3600 else yaw
        return result


def canonical(plan):
    """Return (plan, None) for a front entrance, else (turned copy, frame).

    frame.point maps plan coordinates into the copy; frame.inverse() maps back.
    """
    quarter = entry_quarter(plan)
    if not quarter:
        return plan, None
    frame = Frame.of(plan, quarter)
    return frame.plan(plan), frame
