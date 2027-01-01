"""One local review of the drawing. Never dress a plan or consult the model cache."""

import math

from planfilm import film_style
from planfilm.building import facades
from planfilm.camera import edit, tour, walk
from planfilm.furniture import arrange, packs, placement
from planfilm.materials import looks
from planfilm.shared import orient

from . import autolayout, contract, rooms
from .adviser import _overlap

# The stone house supplies dimensions only. A single piece never opts into a whole set.
PIECES = {
    "living": ("sofa", "sofa", "Kanepe"),
    "kitchen": ("drawer_unit", "counter", "Çekmeceli tezgâh"),
    "bedroom": ("double_bed", "bed", "Çift kişilik yatak"),
    "closet": ("wardrobe", "cabinet", "Gardırop"),
    "study": ("desk", "desk", "Çalışma masası"),
    "bath": ("vanity", "sink", "Lavabo dolabı"),
    "play": ("toy_shelf", "cabinet", "Oyuncak rafı"),
    "dining": ("dining_table", "table", "Yemek masası"),
    "hall": ("console", "cabinet", "Dar konsol"),
}
NO_WAY = "Mevcut planda kapılar arasındaki geçiş doğrulanamadı."
NO_DOOR = "Kapı veya geçit çizilmediği için erişim denetlenemedi."
NO_ROUTE = "Kayıtlı rota doğrulanamadığı için yeni eşya önerilmedi."
CONFLICT = "Tam takım bu eşyaların yerini alır. Çizimdeki eşyaları koruyun."


def _level(level):
    # Give the placement grid identical inputs even at a rounding boundary.
    walls, reverse = [], {}
    for i, (a, b, c, d, t) in enumerate(level["walls"]):
        if (a, b) > (c, d):
            reverse[i] = math.hypot(c - a, d - b)
            a, b, c, d = c, d, a, b
        walls.append([a, b, c, d, t])
    holes = []
    for o in level["openings"]:
        at = o["offset"]
        if o["wall"] in reverse:
            at = reverse[o["wall"]] - at
        hole = dict(o, offset=round(at, 8))
        if o["kind"] == "window":
            hole.setdefault("sill", 0)  # keep the whole opening clear when uncertain
        holes.append(hole)
    # Only the fields validated for drawn furniture are placement inputs.
    items = [dict(kind=i["kind"], rect=i["rect"], rotation=i.get("rotation", 0)) for i in level["items"]]
    return dict(level, walls=walls, openings=holes, items=items)


def _facade(plan, look):
    count = len(plan["floors"])
    if "facade" in look:
        name = look["facade"]
        reason = "Plandaki cephe ve seçili parçaları korunuyor."
    elif plan.get("film") in film_style.PRESETS:
        name = film_style.PRESETS[plan["film"]]["look"]["facade"]
        reason = "Planda seçilen hazır evin cephesiyle uyumlu."
    elif count > 1:
        name = "villa"
        reason = f"{count} kat var. Derin çerçeve üst katı vurgular."
    else:
        name = "ege"
        reason = "Tek katlı kütleyi alçak kiremit çatı ve taş duvarla tamamlayın."
    spec = facades.character(dict(look, facade=name))
    return dict(id=name, source="plan" if "facade" in look else "suggestion",
                wall=spec["wall"], roof=spec["roof"], reason=reason)


def _exterior(plan):
    ground = plan["floors"][0]
    doors = [i for i, o in enumerate(ground["openings"])
             if o.get("origin") != "concept" and orient.outward(ground, o) is not None]
    data = plan.get("tour")
    entry = data.get("entry") if isinstance(data, dict) else None
    if type(entry) is not int or entry not in doors:
        if len(doors) != 1:
            return None
        entry = doors[0]
    o = ground["openings"][entry]
    center = orient.door_center(ground["walls"][o["wall"]], o["offset"])
    return dict(opening=entry, wall=o["wall"], center=[round(v, 6) for v in center], width=o["width"])


def _windows(level):
    found = {}
    for i, (o, hole) in enumerate(zip(level["openings"], placement.openings(level))):
        if hole.kind != "window" or o.get("origin") == "concept":
            continue
        for sign in (-1, 1):
            r = placement.room_at(level, *hole.off(sign * (hole.thick / 2 + 0.05)))
            if r is not None and (r not in found or found[r]["width"] < o["width"]):
                found[r] = dict(opening=i, wall=hole.wall, center=[round(v, 6) for v in hole.off(0)],
                                width=o["width"], sill=o.get("sill"))
    return found


def _reason(kind, window, items):
    if window and window["sill"] is not None:
        if window["sill"] < 0.6:
            if kind == "living":
                return "Alçak camın önünü açık tutun. Oturma grubunu yan duvarlarda tutun."
            return "Alçak pencerenin önünü yüksek eşyayla kapatmayın."
        if kind == "kitchen" and 0.9 <= window["sill"] <= 1.05:
            return "Pencere altı tezgâh hizasında. Depolamayı aşağıda, boy dolabını camdan uzakta tutun."
    if items:
        return "Mevcut yerleşimi koruyup yüzeyi evin renkleriyle eşleştirin."
    return {
        "hall": "Girişte geçişi daraltmamak için sığ bir parça seçin.",
        "kitchen": "Hazırlık alanı ve depolamayı tek tezgâhta birleştirin.",
        "living": "Oturma alanını duvar kenarında tutarak ortayı açık bırakın.",
        "bedroom": "Yatak başını duvara dayayıp ayak ucunu geçişe ayırın.",
        "closet": "Zeminde az yer kaplamak için depolamayı duvar boyunca yükseltin.",
        "study": "Masanın arkasını duvara vererek çalışma alanını geçişten ayırın.",
        "dining": "Yemek alanını duvar kenarında toplayarak geçişe yer bırakın.",
        "bath": "Lavabo altında depolama ile ayrı bir dolaba gerek kalmaz.",
        "play": "Alçak raf oyuncaklara erişimi kolaylaştırır.",
    }.get(kind, "Alanı serbest bırakıp evin renklerini sürdürün.")


def _place(desk, room, segments, doors, suggestions, floor):
    slot, kind, label = PIECES[room["kind"]]
    desk.room = room
    level = desk.level
    blocked = set()

    def score(side, c, item, width):
        if item["tall"] > level["height"]:
            blocked.add("height")
        elif any(_overlap(item["rect"], zone) for zone in doors):
            blocked.add("door")
        elif rooms._blocks_route([item], segments, level["height"]):
            blocked.add("route")
        elif fault := next(desk.floor.alone(item), None):
            blocked.add(fault[0])
        else:
            # Prefer a centred run, under glazing only for a low kitchen unit.
            glass = side.windowed(c - width / 2, c + width / 2)
            preferred = glass if kind == "counter" else not glass
            return int(preferred) - abs(c - (side.low + side.high) / 2) / 100
        return -100

    taken = desk.taken.copy()
    item = desk.against(room, slot, kind, score=score, small=1)
    if item:
        piece = dict(item, label=label)
        if why := suggestions.add(floor, piece):
            # Release the position reserved by against for later rooms.
            desk.items.pop()
            desk.taken = taken
            return None, why
        return piece, None
    if "height" in blocked:
        why = "Kat yüksekliği yetersiz."
    elif "window" in blocked:
        why = "Pencereyi kapatmadan geçişi koruyan yer bulunamadı."
    elif "route" in blocked:
        why = "Kayıtlı rotayı açık tutan yer bulunamadı."
    else:
        why = "Duvar boyunca kapı önü ve yürüme yolu açık kalacak kadar yer bulunamadı."
    return None, why


def _records(pack):
    records = {}
    for slot, _, _ in PIECES.values():
        name = pack["slots"][slot][0]
        records[name] = dict(pack["assets"][name], id=name, types=[slot], rank={}, use=True)
    return records


def _route_issue(plan, *, check_walk=True):
    if "tour" in plan:
        try:
            tour.validate_tour(plan)
            if check_walk and "walk" in plan["tour"]:
                walk.validate_walk(plan)
        except ValueError:
            return NO_ROUTE


def _with_piece(plan, floor, piece):
    floors = plan["floors"].copy()
    level = floors[floor]
    floors[floor] = dict(level, items=[*level["items"], piece])
    return dict(plan, floors=floors)


def _shot_issues(plan):
    # Use the full list behind validate_edit so an old fault cannot mask a new one.
    try:
        cuts = edit.setups(plan)
        turned, _ = orient.canonical(plan)
        return set(edit.problems(turned, cuts))
    except ValueError:
        return None


class _Suggestions:
    def __init__(self, plan, unchecked):
        self.original = self.staged = plan
        self.shot_floors = {s["floor"] for s in plan.get("edit", {}).get("setups", []) if "floor" in s}
        self.issues = _shot_issues(plan) if self.shot_floors else set()
        if self.issues is None or self.issues:
            unchecked.append("Kayıtlı çekimler mevcut planda doğrulanamadı.")
        # _place checks fixed walks. A composed turn can change the camera sway.
        self.auto_walk = walk.automatic_final(plan.get("tour", {}).get("walk", []))

    def add(self, floor, piece):
        trial = _with_piece(self.staged, floor, piece)
        # Counts, areas and file size only grow as suggestions accumulate.
        try:
            contract.validate(trial)
        except ValueError:
            return "Bu eşya plan sınırlarını aşıyor."

        # A new subject can change an automatically composed view. Check it
        # both alone and with the other suggestions, only at the chosen spot.
        check_shots = floor in self.shot_floors and self.issues is not None
        candidates = [trial]
        if self.staged is not self.original and (check_shots or self.auto_walk):
            candidates.append(_with_piece(self.original, floor, piece))
        for candidate in candidates:
            if _route_issue(candidate, check_walk=self.auto_walk):
                return "Kayıtlı rotayı açık tutan yer bulunamadı."
            if check_shots:
                issues = _shot_issues(candidate)
                if issues is None or issues - self.issues:
                    return "Bu konum kayıtlı çekimlere uygun değil."
        self.staged = trial


def _workspace(level, records, route_issue):
    if contract.approximate(level):
        return None, "Kat sınırı yaklaşık. Yerleşim denetlenemedi."
    if not level["rooms"]:
        return None, "Oda sınırları eksik."
    if route_issue:
        return None, route_issue
    # Reserve proposed doors too, but never rely on one for access.
    holes = [o for o in level["openings"] if o["kind"] == "window" or o.get("origin") != "concept"]
    if not any(o["kind"] != "window" for o in holes):
        return None, NO_DOOR
    if not any(r["kind"] in PIECES for r in level["rooms"]):
        return None, None
    desk = arrange.Arranger(dict(level, openings=holes), records, level["items"])
    if desk.broken:
        return None, NO_WAY
    if not desk.floor.ways_found:
        return None, "Kapıdan odaya erişim doğrulanamadı."
    return desk, None


@packs.model_reads()
def report(plan):
    """Review a validated plan in its own coordinates, with zero-based source indices."""
    contract.validate(plan)
    look = looks.clean(plan.get("look"))
    drawn = {key: plan[key] for key in ("film", "pack", "furnishing") if key in plan}
    drawn.update(storeys=len(plan["floors"]), floors=[f["name"] for f in plan["floors"]], look=look)
    facade = _facade(plan, look)
    preset = film_style.PRESETS[film_style.HOUSES.get(facade["id"], "tasev")]
    wood = look.get("floor", preset["look"]["floor"])
    paint = look.get("walls", preset["look"]["walls"])
    exterior = _exterior(plan)
    trim = None
    unchecked = ["Kapı kanatlarının açılış yönü ve çekmece payı çizimden doğrulanamaz."]
    if exterior:
        drawn["exterior"] = exterior
        trim = dict(exterior, finish=wood,
                    reason="Dış açıklığı daraltmadan iç mekândaki ahşap tonuyla vurgulayın.")
        unchecked.append("Giriş çerçevesinin kalınlığı için yan boşlukları yerinde ölçün.")
    else:
        unchecked.append("Dış giriş kesinleşmedi. Giriş çevresine kaplama önerilmedi.")
    pack = packs.load({"pack": preset["full"]})
    chosen = packs.load(plan)
    full = chosen if chosen and chosen.get("rooms") == "full" else pack
    records = _records(pack)
    roles = arrange.roles(plan["floors"])
    rows, conflicts = [], []
    route_issue = _route_issue(plan)
    suggestions = _Suggestions(plan, unchecked) if not route_issue else None
    for f, source in enumerate(plan["floors"]):
        level = _level(source)
        owners = [placement.room_at(level, *placement.middle(item)) for item in level["items"]]
        replaced = [i for i, r in enumerate(owners)
                    if (f, r) in roles and level["items"][i]["kind"] not in ("stairs", "car")]
        if replaced:
            conflicts.append(dict(floor=f, pack=full["id"], items=replaced, reason=CONFLICT))
        if any(o["kind"] == "window" and "sill" not in o for o in source["openings"]):
            unchecked.append(source["name"] + " · Pencere alt kotu eksik. Bu camların önüne yeni eşya önerilmedi.")
        desk, issue = _workspace(level, records, route_issue)
        if issue:
            unchecked.append(source["name"] + " · " + issue)
        windows = _windows(source)
        doors = list(rooms._door_clearances(level))
        for group in autolayout._room_groups(level):
            r = group[0]
            room = level["rooms"][r]
            kind = room["kind"]
            items = [dict(index=i, kind=level["items"][i]["kind"], rect=level["items"][i]["rect"])
                     for i, owner in enumerate(owners) if owner in group]
            window = max((windows[i] for i in group if i in windows), key=lambda w: w["width"], default=None)
            facts = dict(name=room["name"], kind=kind, items=items, window=window)
            finish = "walls" if kind in ("bath", "stairs", "terrace", "other") else "floor"
            suggestion = dict(finish=finish, value=paint if finish == "walls" else wood,
                              source="plan" if finish in look else "suggestion",
                              reason=_reason(kind, window, items), piece=None)
            island = next((i for i in items if i["kind"] == "island"), None)
            if kind == "kitchen" and island and trim:
                suggestion["accent"] = dict(item=island["index"], finish=wood,
                                            reason="Ada yüzeyinde giriş çerçevesinin ahşap tonunu tekrarlayın.")
            if kind in PIECES and not items:
                why = issue
                if not why:
                    segments = rooms._route_segments(plan, f, room["rect"], "walk" in plan.get("tour", {}))
                    suggestion["piece"], why = _place(desk, room, segments, doors, suggestions, f)
                if why:
                    suggestion["omitted"] = dict(label=PIECES[kind][2], reason=why)
                    suggestion["reason"] = "Geçiş alanını korumak için yüzeyle yetinin."
            rows.append(dict(floor=f, room=r, cells=group, drawn=facts, suggestion=suggestion))
    return dict(version=1, drawn=drawn, facade=facade, trim=trim, rooms=rows,
                conflicts=conflicts, unchecked=unchecked)


def describe(report):
    """Plain text and JSON share every choice and its reason."""
    drawn, facade = report["drawn"], report["facade"]
    labels = {"plan": "Planda", "suggestion": "Öneri"}
    name, detail = looks.FACADES[facade["id"]]
    lines = [f"Planda · {drawn['storeys']} kat",
             f"{labels[facade['source']]} · {name} · {facade['reason']}"]
    if facade["source"] == "plan":
        lines += [f"  {row['label']} · {row['detail']} {row['colour'] or ''}".rstrip()
                  for row in looks.part_rows(drawn["look"])]
    else:
        lines.append(detail)
    for key, title in (("pack", "Mobilya paketi"), ("furnishing", "Mobilya tarzı")):
        if key in drawn:
            lines.append(f"Planda · {title} · {drawn[key]}")
    trim = report["trim"]
    if trim:
        opening = drawn["exterior"]
        lines += [f"Planda · Dış açıklık {opening['width']:.2f} m · {opening['center']}",
                  f"Öneri · Giriş çerçevesi · {looks.FLOORS[trim['finish']][0]} · {trim['reason']}"]
    for row in report["rooms"]:
        facts, idea = row["drawn"], row["suggestion"]
        lines.append(f"\n{drawn['floors'][row['floor']]} · {facts['name']}")
        lines.append(f"  Planda · {len(facts['items'])} eşya")
        window = facts["window"]
        if window:
            sill = "?" if window["sill"] is None else f"{window['sill']:.2f}"
            lines.append(f"  Pencere {window['width']:.2f} m · Alt kot {sill} m · {window['center']}")
        surface = "Zemin" if idea["finish"] == "floor" else "Duvar"
        value = looks.KEYS[idea["finish"]][idea["value"]][0]
        lines.append(f"  {labels[idea['source']]} · {surface} · {value}")
        lines.append("  Öneri · " + idea["reason"])
        if "accent" in idea:
            lines.append("  " + idea["accent"]["reason"])
        if piece := idea["piece"]:
            lines.append(f"  Öneri · {piece['label']} · {piece['rect']} m · {piece['rotation']}°")
        if omitted := idea.get("omitted"):
            lines.append(f"  Önerilmedi · {omitted['label']} · {omitted['reason']}")
    for conflict in report["conflicts"]:
        lines.append(f"\nÇakışma · {conflict['pack']} · {drawn['floors'][conflict['floor']]} · "
                     f"{len(conflict['items'])} eşya · {conflict['reason']}")
    lines += ["Kontrol · " + note for note in report["unchecked"]]
    return "\n".join(lines)
