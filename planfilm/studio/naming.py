"""The user's own answers about a drawing: what each room is and where the front door stands."""

import re
from copy import deepcopy

from planfilm.agents.autolayout import _entrances, _room_groups
from planfilm.agents.contract import require, validate
from planfilm.shared import orient

# What the Studio offers for a room, and the name the room then gets. A garage is a room of
# kind "other", like everything without a kind of its own.
CHOICES = {
    "living": "Salon",
    "dining": "Yemek odası",
    "kitchen": "Mutfak",
    "bedroom": "Yatak odası",
    "bath": "Banyo",
    "hall": "Hol",
    "stairs": "Merdiven",
    "study": "Çalışma odası",
    "play": "Oyun odası",
    "closet": "Dolap / kiler",
    "terrace": "Teras",
    "garage": "Garaj",
    "other": "Diğer alan",
}
UNREAD = re.compile(r"Oda \d+")
DOOR, JAMB = 1.0, 0.2  # metres of a front door, and of wall it keeps on both sides


def _groups(level):
    """Rooms of a level as lists of their pieces' indexes, largest piece first."""
    return sorted(_room_groups(level), key=min)


def _answer(cell):
    """The choice that stands for a room as it is."""
    garage = cell["kind"] == "other" and cell["name"].startswith(CHOICES["garage"])
    return "garage" if garage else cell["kind"]


def _known(cell):
    return cell["kind"] != "other" or UNREAD.fullmatch(cell["name"]) is None


def _bays(level, group):
    """(length, wall, offset) of the free parts of a room's outer walls, longest first."""
    found = []
    for index, wall in enumerate(level["walls"]):
        x0, y0, x1, y1, thickness = wall
        flat = orient.horizontal(wall)
        if index in level.get("parapets", []) or not flat and abs(x1 - x0) >= 0.0001:
            continue
        start, end, edge = (x0, x1, y0) if flat else (y0, y1, x0)
        for piece in group:
            x, y, w, d = level["rooms"][piece]["rect"]
            low, high, sides = (x, x + w, (y, y + d)) if flat else (y, y + d, (x, x + w))
            if min(abs(edge - side) for side in sides) > thickness / 2 + 0.03:
                continue
            taken = [
                (at - o["width"] / 2, at + o["width"] / 2)
                for o in level["openings"]
                if o["wall"] == index
                for at in [start + (o["offset"] if end > start else -o["offset"])]
            ]
            low, high = max(low, min(start, end)), min(high, max(start, end))
            for a, b in sorted(taken) + [(high, high)]:
                length = min(a, high) - low
                if length >= DOOR + 2 * JAMB:
                    offset = round(abs(low + length / 2 - start), 6)
                    door = dict(wall=index, kind="door", offset=offset, width=DOOR)
                    if orient.outward(level, door) is not None:
                        found.append((round(length, 6), index, offset))
                low = max(low, b)
    return sorted(found, reverse=True)


def listing(bare, plan):
    """What the Studio asks about a fresh trace: its rooms, and the front door if none was found."""
    floors = []
    for level, laid in zip(bare["floors"], plan["floors"], strict=True):
        rooms = []
        for group in _groups(level):
            first = group[0]
            sizes = [level["rooms"][i]["rect"][2:] for i in group]
            rooms.append(
                dict(
                    room=min(group),
                    name=laid["rooms"][first]["name"],
                    kind=_answer(laid["rooms"][first]),
                    area=round(sum(w * d for w, d in sizes), 1),
                    known=_known(level["rooms"][first]),
                )
            )
        floors.append(dict(name=level["name"], rooms=rooms))
    ground = bare["floors"][0]
    entrance = None
    if not _entrances(bare):
        entrance = [
            min(group)
            for group in _groups(ground)
            if ground["rooms"][group[0]]["kind"] != "terrace" and _bays(ground, group)
        ]
    return dict(floors=floors, entrance=entrance, choices=dict(CHOICES))


def named(bare, answers):
    """Copies of a trace with the user's rooms, one for each place its front door can take.

    ``answers`` holds ``rooms``, a list of [floor, room, kind], and ``entrance``, the room of
    the ground floor the front door opens into, or None."""
    require(isinstance(answers, dict), "Oda seçimleri okunamadı.")
    rooms, entrance = answers.get("rooms"), answers.get("entrance")
    require(isinstance(rooms, list) and len(rooms) <= 400, "Oda seçimleri okunamadı.")
    result = deepcopy(bare)
    groups = [{min(group): group for group in _groups(level)} for level in bare["floors"]]
    for answer in rooms:
        require(isinstance(answer, list) and len(answer) == 3, "Oda seçimleri okunamadı.")
        floor, room, kind = answer
        require(
            type(floor) is int
            and 0 <= floor < len(groups)
            and type(room) is int
            and room in groups[floor],
            "Seçilen oda bu planda yok.",
        )
        require(isinstance(kind, str) and kind in CHOICES, "Oda türü geçersiz.")
        level, group = result["floors"][floor]["rooms"], groups[floor][room]
        if _known(level[group[0]]) and kind == _answer(level[group[0]]):
            continue  # read from the drawing: it keeps the name it has there
        others = {cell["name"] for i, cell in enumerate(level) if i not in group}
        name, count = CHOICES[kind], 1
        while name in others:
            count += 1
            name = f"{CHOICES[kind]} {count}"
        for i in group:
            level[i].update(name=name, kind="other" if kind == "garage" else kind)
    if entrance is None:
        validate(result)
        return [result]
    there = type(entrance) is int and entrance in groups[0]
    require(there, "Giriş için seçilen oda bu planda yok.")
    require(not _entrances(bare), "Bu planda giriş kapısı zaten var.")
    ground = result["floors"][0]
    plans = []
    for _, wall, offset in _bays(ground, groups[0][entrance])[:4]:
        plan = deepcopy(result)
        door = dict(wall=wall, kind="door", offset=offset, width=DOOR, sill=0, height=2.18)
        plan["floors"][0]["openings"].append(dict(door, origin="concept"))
        validate(plan)
        if _entrances(plan):
            plans.append(plan)
    require(plans, "Bu odanın dış duvarında giriş kapısına yer yok. Başka bir oda seç.")
    return plans
