"""Random detached houses for tests: one or two storeys, a hall with rooms on both sides.

``house(seed)`` always gives the same plan. Rooms, doors and windows are of ordinary
sizes and stand where a draughtsman could have put them; nothing is tuned to the arranger.
"""

import random

OUT, IN = 0.24, 0.1


def house(seed):
    rng = random.Random(seed)
    w, d = round(rng.uniform(8.5, 17), 2), round(rng.uniform(7.2, 11.5), 2)
    floors = rng.choice((1, 1, 2))
    levels = [_floor(rng, w, d, f, floors) for f in range(floors)]
    plan = {"version": 1, "name": f"Ev {seed}", "floors": levels, "notes": []}
    return _mirrored(plan, w, d) if rng.random() < 0.5 else plan


def _floor(rng, w, d, f, floors):
    hall = round(rng.uniform(1.15, 1.9), 2)
    top = round((d - hall) * rng.uniform(0.42, 0.58), 2)
    walls = [[0, 0, w, 0, OUT], [0, d, w, d, OUT], [0, 0, 0, d, OUT], [w, 0, w, d, OUT],
             [0, top, w, top, IN], [0, top + hall, w, top + hall, IN]]
    rooms = [{"name": "Hol", "kind": "hall", "rect": [0, top, w, hall]}]
    openings, names = [], {"bedroom": 0}
    upper = f > 0
    stairs = floors > 1
    if upper:
        want = ["bedroom", "bedroom", "bedroom", "bath", rng.choice(("study", "bedroom", "play"))]
    else:
        want = ["living", "kitchen", "bath", "bedroom"] + rng.sample(["dining", "bedroom", "study", "bedroom", "laundry"], 3 if w > 12 else 1)
    big = {"living": 2.0, "bedroom": 1.35, "kitchen": 1.15, "dining": 1.2, "bath": 0.75, "study": 1.0, "play": 1.1, "laundry": 0.7}
    sides, load = ([], []), [0.0, 0.0]
    for kind in sorted(want, key=lambda k: -big[k]):
        k = load.index(min(load))
        sides[k].append(kind)
        load[k] += big[kind]
    for k, kinds in enumerate(sides):
        rng.shuffle(kinds)
        x0 = 2.3 if stairs and k == 0 else 0.0
        y, high = (0, top) if k == 0 else (top + hall, d - top - hall)
        if x0:
            rooms.append({"name": "Merdiven", "kind": "stairs", "rect": [0, 0, x0, top]})
            walls.append([x0, 0, x0, top, IN])
            openings.append(dict(wall=4, offset=1.15, width=1.0, kind="passage"))
        share = [big[k_] * rng.uniform(0.85, 1.15) for k_ in kinds]
        x = x0
        for i, (kind, part) in enumerate(zip(kinds, share)):
            end = w if i == len(kinds) - 1 else round(x + (w - x0) * part / sum(share), 2)
            label = {"living": "Salon", "kitchen": "Mutfak", "bath": "Banyo", "dining": "Yemek odası", "study": "Çalışma odası",
                     "play": "Oyun odası", "laundry": "Çamaşır odası", "bedroom": "Yatak odası"}[kind]
            rooms.append({"name": label, "kind": "hall" if kind == "laundry" else kind, "rect": [round(x, 2), y, round(end - x, 2), high]})
            if end < w:
                walls.append([end, y, end, y + high, IN])
            wide = end - x
            door = rng.choice((0.8, 0.85, 0.9)) if kind not in ("living", "kitchen", "dining") else rng.choice((0.9, 1.2, 1.5))
            door = min(door, wide - 0.5)
            spot = rng.choice((0.2 + door / 2, wide - 0.2 - door / 2, rng.uniform(0.2 + door / 2, wide - 0.2 - door / 2)))
            openings.append(dict(wall=4 + k, offset=round(x + spot, 2), width=round(door, 2), kind="passage" if door > 1 else "door"))
            glass = min(wide - 0.6, rng.choice((0.6, 0.9)) if kind in ("bath", "laundry") else rng.choice((1.0, 1.4, 1.8, 2.4)))
            window = dict(wall=k, offset=round(x + wide * rng.uniform(0.42, 0.58), 2), width=round(glass, 2), kind="window")
            if kind in ("bath", "laundry"):
                window.update(sill=1.3, height=0.8)
            openings.append(window)
            if kind == "living" and not upper and rng.random() < 0.5:
                window.update(kind="door", width=round(min(wide - 0.8, 1.8), 2))
            for wall, edge in ((2, x == 0), (3, end == w)):
                if edge and high > 2.4 and kind in ("living", "bedroom", "dining", "kitchen") and rng.random() < 0.6:
                    openings.append(dict(wall=wall, offset=round(y + high * rng.uniform(0.4, 0.6), 2), width=round(min(1.4, high - 1.2), 2), kind="window"))
            x = end
    if not upper:
        openings.append(dict(wall=rng.choice((2, 3)), offset=round(top + hall / 2, 2), width=min(0.95, hall - 0.25), kind="door"))
    items = [dict(kind="stairs", rect=[0.2, 0.2, 1.0, round(top - 1.3, 2)], rotation=0)] if stairs else []
    return {"name": f"Kat {f}", "height": 2.8, "walls": walls, "openings": openings, "rooms": rooms, "items": items}


def _mirrored(plan, w, d):
    """The same house on its side: x and y change places."""
    for level in plan["floors"]:
        level["walls"] = [[b, a, y, x, t] for a, b, x, y, t in level["walls"]]
        for row in level["rooms"] + level["items"]:
            x, y, p, q = row["rect"]
            row["rect"] = [y, x, q, p]
        for item in level["items"]:
            item["rotation"] = 90
    return plan


def with_entrance(plan, seed):
    """The house with a front door to the street and, now and then, a porch before it."""
    rng = random.Random(seed)
    level = plan["floors"][0]
    front = max(y for _, y, _, _, _ in level["walls"])
    wall = next(i for i, (a, y, b, v, _) in enumerate(level["walls"]) if y == v == front)
    wide = level["walls"][wall][2]
    taken = [(o["offset"] - o["width"] / 2, o["offset"] + o["width"] / 2) for o in level["openings"] if o["wall"] == wall]
    spots = [x / 10 for x in range(8, int(wide * 10) - 8) if all(x / 10 + 0.55 < a or x / 10 - 0.55 > b for a, b in taken)]
    door = rng.choice(spots)
    level["openings"].append(dict(wall=wall, offset=door, width=0.95, kind="door"))
    if rng.random() < 0.3:
        long = min(wide - 0.2, rng.uniform(2.2, 6))
        x = max(0.0, min(wide - long, door - long / 2))
        level["rooms"].append({"name": "Veranda", "kind": "terrace", "rect": [round(x, 2), front, round(long, 2), round(rng.uniform(1.2, 2.4), 2)]})
    plan["tour"] = {"entry": len(level["openings"]) - 1}
    return plan
