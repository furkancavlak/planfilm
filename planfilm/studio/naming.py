"""The user's own answers about a drawing: what each room is and where the front door stands."""

from copy import deepcopy

from planfilm.agents.autolayout import _entrances, _room_groups
from planfilm.agents.contract import require, validate
from planfilm.shared import orient

# What the Studio offers for a room, and the name the room then gets.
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
    "other": "Diğer",
}
DOOR, JAMB = 1.0, 0.2  # metres of a front door, and of wall it keeps on both sides


def _groups(level):
    """Rooms of a level as lists of their pieces' indexes, largest piece first."""
    return sorted(_room_groups(level), key=min)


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
            rooms.append(
                dict(
                    room=min(group),
                    name=laid["rooms"][first]["name"],
                    kind=laid["rooms"][first]["kind"],
                    area=round(sum(w * d for i in group for _, _, w, d in [level["rooms"][i]["rect"]]), 1),
                    known=level["rooms"][first]["kind"] != "other",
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
            type(floor) is int and 0 <= floor < len(groups) and type(room) is int
            and room in groups[floor],
            "Seçilen oda bu planda yok.",
        )
        require(isinstance(kind, str) and kind in CHOICES, "Oda türü geçersiz.")
        cells = [result["floors"][floor]["rooms"][i] for i in groups[floor][room]]
        if kind == cells[0]["kind"]:
            continue
        others = {c["name"] for c in result["floors"][floor]["rooms"] if not any(c is d for d in cells)}
        plain = "Oda" if kind == "other" else CHOICES[kind]
        name, count = plain if kind != "other" else "Oda 1", 1
        while name in others:
            count += 1
            name = f"{plain} {count}"
        for cell in cells:
            cell.update(name=name, kind=kind)
    if entrance is None:
        validate(result)
        return [result]
    require(type(entrance) is int and entrance in groups[0], "Giriş için seçilen oda bu planda yok.")
    require(not _entrances(bare), "Bu planda giriş kapısı zaten var.")
    ground = result["floors"][0]
    plans = []
    for _, wall, offset in _bays(ground, groups[0][entrance])[:4]:
        plan = deepcopy(result)
        plan["floors"][0]["openings"].append(
            dict(wall=wall, kind="door", offset=offset, width=DOOR, sill=0, height=2.18, origin="concept")
        )
        validate(plan)
        if _entrances(plan):
            plans.append(plan)
    require(plans, "Bu odanın dış duvarında giriş kapısına yer yok. Başka bir oda seç.")
    return plans
