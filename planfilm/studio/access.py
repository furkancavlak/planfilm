"""Opt-in access studies. Never report an unmarked door as raster evidence."""

from copy import deepcopy

from planfilm.agents.adviser import _overlap
from planfilm.agents.contract import validate
from planfilm.agents.autolayout import _opening_sides, _shared_edge
from planfilm.agents.rooms import _door_clearances, _wall_footprints
from planfilm.agents.route import _room


def _passages(level, cell, other, windows, obstacles):
    """Try clear bays in shared walls. Keep the opening index of a split window."""
    for axis, edge, low, high, _ in _shared_edge(cell["rect"], other["rect"]):
        for index, wall in enumerate(level["walls"]):
            if index in level.get("parapets", []) or abs(wall[axis] - edge) > 0.025:
                continue
            if abs(wall[axis] - wall[axis + 2]) > 0.001:
                continue
            start, end = wall[1 - axis], wall[3 - axis]
            lo, hi = max(min(start, end), low), min(max(start, end), high)
            if hi - lo < 1.19:
                continue
            left, right = sorted((abs(start - lo), abs(start - hi)))
            bays = [(None, left, right)]
            for i, op in enumerate(level["openings"]):
                if op["wall"] != index:
                    continue
                a, b = op["offset"] - op["width"] / 2, op["offset"] + op["width"] / 2
                if a >= right or b <= left:
                    continue
                if windows and op["kind"] == "window" and left - 0.03 <= a and b <= right + 0.03:
                    bays.append((i, a, b))
                elif not windows:
                    bays = []
                    break
            for i, a, b in bays:
                if windows != (i is not None):
                    continue
                width, margin = (1.0, 0.32) if windows else (0.85, 0.17)
                free = (b - a - width) / 2 - margin
                if free < 0:
                    continue
                for fraction in (0, -0.5, 0.5, -1, 1):
                    pos = round((a + b) / 2 + free * fraction, 6)
                    door = dict(
                        wall=index,
                        kind="door" if windows else "passage",
                        width=width,
                        offset=pos,
                        height=2.18,
                        sill=0,
                        origin="concept",
                    )
                    approach = next(_door_clearances(dict(level, openings=[door])))
                    if any(_overlap(approach, rect) for rect in obstacles):
                        continue
                    if any(
                        _overlap(approach, rect)
                        for j, rect in enumerate(_wall_footprints(level["walls"]))
                        if j != index
                    ):
                        continue
                    parts = [door]
                    if windows:
                        for begin, finish in ((a, pos - width / 2), (pos + width / 2, b)):
                            parts.append(
                                dict(
                                    level["openings"][i],
                                    offset=round((begin + finish) / 2, 6),
                                    width=round(finish - begin, 6),
                                    origin="concept",
                                )
                            )
                    yield dict(replace=i, parts=parts, room=cell["name"]), approach


def _suggest(level, additions):
    connected = {_room(level, *point) for pair in _opening_sides(level) for point in pair}
    obstacles = [item["rect"] for item in level["items"] if item["kind"] != "rug"]
    obstacles.extend(_door_clearances(level))
    available = 600 - len(level["openings"]) - len(additions)
    for index, cell in enumerate(level["rooms"]):
        if index in connected or cell["kind"] not in ("terrace", "closet"):
            continue
        terrace = cell["kind"] == "terrace"
        if min(cell["rect"][2:]) < 2 or available < (2 if terrace else 1):
            continue
        for other in level["rooms"]:
            if other["kind"] not in (("living", "bedroom", "dining") if terrace else ("bedroom",)):
                continue
            match = next(_passages(level, cell, other, terrace, obstacles), None)
            if match:
                change, approach = match
                doorway = change["parts"][0]
                if any(
                    w["wall"] == doorway["wall"]
                    and abs(w["offset"] - doorway["offset"]) < (w["width"] + doorway["width"]) / 2
                    for w in additions
                ):
                    continue
                available -= 2 if terrace else 1
                obstacles.append(approach)
                yield change
                break


def suggest_access(plan, windows):
    return [
        list(_suggest(level, additions)) if level["height"] >= 2.4 else []
        for level, additions in zip(plan["floors"], windows, strict=True)
    ]


def with_access(plan, changes):
    result = deepcopy(plan)
    for level, edits in zip(result["floors"], changes, strict=True):
        for edit in edits:
            index = edit["replace"]
            first, *rest = deepcopy(edit["parts"])
            if index is None:
                level["openings"].append(first)
            else:
                level["openings"][index] = first
                level["openings"].extend(rest)
    validate(result)
    return result
