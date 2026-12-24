"""Variants of the public sample plan that the film must also handle."""

import copy


def two_storeys(plan):
    """The sample with a second storey; the upper front door becomes a window."""
    out = copy.deepcopy(plan)
    out["name"] = "İki katlı örnek"
    upper = copy.deepcopy(out["floors"][0])
    upper["name"] = "Üst kat"
    for opening in upper["openings"]:
        if opening["wall"] == 2 and opening["kind"] == "door":
            opening.update(kind="window", sill=0.9, height=1.3)
    for room in upper["rooms"]:
        room["name"] = "Üst " + room["name"].lower()
    out["floors"].append(upper)
    out["tour"].pop("walk", None)
    return out


def cut_corner(plan):
    """The sample with its rear right corner cut at 45 degrees."""
    out = copy.deepcopy(plan)
    out["name"] = "Köşesi kesik örnek"
    level = out["floors"][0]
    level["oblique"] = True
    walls = level["walls"]
    walls[0][2] = 11
    walls[1][1] = 1
    walls.append([11, 0, 12, 1, 0.22])
    for opening in level["openings"]:
        if opening["wall"] == 1:
            opening["offset"] -= 1
    out["tour"].pop("walk", None)
    return out
