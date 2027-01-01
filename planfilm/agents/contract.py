"""Contracts shared between the vision, layout, rendering and QA agents.

No executable content crosses the plan boundary. The source image is kept
outside the JSON, and model proposals are never allowed to change walls.
"""

import hashlib
import json
import math
from pathlib import Path

from planfilm.building import footprint
from planfilm.camera.tour import validate_tour
from planfilm.landscape.environments import ENVIRONMENTS, REGIONS

from planfilm.furniture.furnishings import FURNISHINGS

ROOMS = set(
    "living dining kitchen bedroom bath hall terrace study play closet stairs other".split()
)
ITEMS = set(
    "sofa chair table coffee bed single desk cabinet counter island sink toilet shower tub plant rug stairs car tv".split()
)
VIEWS = ("iso", "top", "interior")
ROOT = Path(__file__).resolve().parents[2]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def number(value, low=-150, high=150):
    return type(value) in (float, int) and low <= value <= high and math.isfinite(value)


def vector(values, size, low=-150, high=150):
    return (
        isinstance(values, list)
        and len(values) == size
        and all(number(v, low, high) for v in values)
    )


def short(s):
    return isinstance(s, str) and 0 < len(s.strip()) <= 160 and not any(ord(c) < 32 for c in s)


def approximate(floor):
    """The tracer explicitly flagged a missing or incomplete outline."""
    return isinstance(floor, dict) and floor.get("approximate") is True


def approximate_warning(floor):
    return (
        floor["name"] + " · Kat sınırı tam okunamadı. Zemin eksik veya yaklaşık olabilir. "
        "Bu kat için otomatik yerleşim ve rota kapalı. "
        "Duvarları ve odaları kontrol edip elle düzenleyin."
    )


def approximate_warnings(plan):
    """Localized per-floor diagnostics for incomplete outlines."""
    return [approximate_warning(f) for f in plan.get("floors", []) if approximate(f)]


def check_region(value):
    require(isinstance(value, str) and value in REGIONS,
            "Bahçe bölgesi geçersiz. site.region için aegean, mediterranean, marmara, black-sea, "
            "central-anatolia veya east seçin.")


def validate(plan):
    if isinstance(plan, dict) and isinstance(plan.get("version"), int) and plan["version"] > 1:
        require(False, "Bu plan daha yeni bir PlanFilm ile kaydedilmiş. Açmak için PlanFilm'i güncelleyin.")
    require(
        isinstance(plan, dict) and plan.get("version") == 1 and short(plan.get("name")),
        "Geçerli bir PlanFilm v1 projesi ve proje adı gerekli.",
    )
    for key, catalog in (("environment", ENVIRONMENTS), ("furnishing", FURNISHINGS)):
        value = plan.get(key, "avlu")
        require(isinstance(value, str) and value in catalog, "Mobilya veya çevre seçimi geçersiz.")
    if "look" in plan:
        from planfilm.materials.looks import clean

        try:
            clean(plan["look"])
        except ValueError as exc:
            require(False, str(exc))
    if "opening" in plan:
        from planfilm.building.staging import settings

        require(plan["opening"] is not None, "Açılış seçimi classic veya staged olmalı.")
        try:
            settings(plan)
        except ValueError as exc:
            require(False, str(exc))
    if "edit" in plan:
        from planfilm.camera.edit import check_key

        try:
            check_key(plan)
        except ValueError as exc:
            require(False, str(exc))
    if "film" in plan:
        from planfilm.film_style import clean as clean_film

        require(plan["film"] is not None, "Film seçimi boş olamaz.")
        try:
            clean_film(plan["film"])
        except ValueError as exc:
            require(False, str(exc))
    if "pack" in plan:
        from planfilm.furniture.packs import validate_choice

        try:
            validate_choice(plan)
        except ValueError as exc:
            require(False, str(exc))
    if "site" in plan:
        from planfilm.landscape import around, plot, yard

        site = plan["site"]
        require(
            isinstance(site, dict)
            and set(site) <= {"pool", "garden", "without", "region", "plot", "around"}
            and isinstance(site.get("pool", False), bool)
            and isinstance(site.get("garden", True), bool)
            and isinstance(site.get("without", []), list)
            and all(isinstance(v, str) and v in yard.PARTS for v in site.get("without", [])),
            "Arsa seçimi geçersiz. site yalnız pool ve garden (true veya false), without "
            "(bahçede istenmeyen parçalar), region (bölge), plot (arsa sınırı) ve around (komşu evler ve yollar) içerebilir.",
        )
        if "region" in site:
            check_region(site["region"])
        if "plot" in site:
            try:
                plot.check(plan)
            except ValueError as exc:
                require(False, str(exc))
        if "around" in site:
            try:
                around.check(plan)
            except ValueError as exc:
                require(False, str(exc))
    floors = plan.get("floors")
    require(isinstance(floors, list) and 1 <= len(floors) <= 12, "Projede 1–12 kat olmalı.")
    notes = plan.get("notes", [])
    require(
        isinstance(notes, list)
        and len(notes) <= 100
        and all(isinstance(n, str) and len(n) <= 1024 for n in notes),
        "Proje notları metin olmalı.",
    )
    for i, f in enumerate(floors):
        require(isinstance(f, dict) and short(f.get("name")), f"{i + 1}. kat adı eksik.")
        label = f["name"] + " · "
        require(number(f.get("height"), 1.5, 12), label + "Kat yüksekliği 1,5–12 m olmalı.")
        for key, limit in (("walls", 500), ("rooms", 300), ("openings", 600), ("items", 400)):
            require(
                isinstance(f.get(key), list) and len(f[key]) <= limit,
                label + key + " dizisi yok veya sınır aşıldı.",
            )
        require(f["rooms"] or f["walls"], label + "En az bir duvar veya oda ekleyin.")
        require(
            type(f.get("approximate", False)) is bool,
            label + "Yaklaşık zemin işareti true veya false olmalı.",
        )
        if "source_box" in f:
            require(
                vector(f["source_box"], 4, -50000, 50000)
                and number(f.get("px_per_m"), 0.001, 50000),
                label + "Kaynak ölçeği geçersiz.",
            )
        if "camera" in f:
            camera = f["camera"]
            require(
                isinstance(camera, dict)
                and vector(camera.get("eye"), 3)
                and vector(camera.get("target"), 3)
                and math.dist(camera["eye"], camera["target"]) > 0.01
                and number(camera.get("lens", 23), 8, 200),
                label + "Kamera konumunu denetleyin.",
            )
        require(type(f.get("oblique", False)) is bool, label + "Eğik duvar işareti geçersiz.")
        slanted = set()
        for wi, wall in enumerate(f["walls"]):
            msg = label + f"Duvar {wi + 1} · "
            require(vector(wall, 5) and 0.01 <= wall[4] <= 3, msg + "Kalınlık 1–300 cm olmalı.")
            dx, dy = abs(wall[2] - wall[0]), abs(wall[3] - wall[1])
            require(
                (min(dx, dy) < 0.0001 or f.get("oblique")) and max(dx, dy) >= 0.009,
                msg + "Duvar yatay veya düşey olmalı.",
            )
            if min(dx, dy) >= 0.0001:
                slanted.add(wi)
        rail = f.get("parapets", [])
        require(
            isinstance(rail, list)
            and all(type(i) is int and 0 <= i < len(f["walls"]) for i in rail),
            label + "Korkuluk duvarı bulunamadı.",
        )
        require(slanted.isdisjoint(rail), label + "Eğik duvarda korkuluk desteklenmiyor.")
        intervals = {}
        for j, o in enumerate(f["openings"]):
            msg = label + f"Açıklık {j + 1} · "
            require(
                isinstance(o, dict) and o.get("kind") in ("door", "window", "passage"),
                msg + "Geçersiz tür.",
            )
            ix = o.get("wall")
            require(type(ix) is int and 0 <= ix < len(f["walls"]), msg + "Duvar bulunamadı.")
            require(
                ix not in slanted or o["kind"] == "window",
                msg + "Eğik duvarda yalnız pencere destekleniyor.",
            )
            wall = f["walls"][ix]
            require(
                number(o.get("width"), 0.05, 100) and number(o.get("offset"), 0, 150),
                msg + "Konum veya genişlik hatalı.",
            )
            a, b = o["offset"] - o["width"] / 2, o["offset"] + o["width"] / 2
            require(
                a >= -0.001 and b <= math.dist(wall[0:2], wall[2:4]) + 0.001,
                msg + "Duvar sınırı dışında.",
            )
            require(
                all(b <= x + 0.001 or a >= y - 0.001 for x, y in intervals.setdefault(ix, [])),
                msg + "Açıklıklar üst üste geldi.",
            )
            intervals[ix].append((a, b))
            sill = o.get("sill", 0.86 if o["kind"] == "window" else 0)
            h = o.get("height", 1.38 if o["kind"] == "window" else 2.18)
            require(
                number(sill, 0, 12) and number(h, 0.05, 12) and sill + h <= f["height"] + 0.001,
                msg + "Yükseklik katı aşıyor.",
            )
        for kind, types in (("rooms", ROOMS), ("items", ITEMS)):
            area = 0
            for j, item in enumerate(f[kind]):
                msg = label + f"{kind} {j + 1} · "
                require(
                    isinstance(item, dict)
                    and isinstance(item.get("kind"), str)
                    and item["kind"] in types,
                    msg + "Geçersiz tür.",
                )
                rect = item.get("rect")
                require(
                    vector(rect, 4) and min(rect[2:]) >= 0.001, msg + "Geçersiz konum veya boyut."
                )
                area += rect[2] * rect[3]
                if kind == "rooms":
                    require(short(item.get("name")), msg + "İsim gerekli.")
                else:
                    require(
                        item.get("rotation", 0) in (0, 90, 180, 270),
                        msg + "90 derecelik dönüşler gerekli.",
                    )
                    require(max(rect[2:]) <= 30, msg + "Eşya 30 metreyi aşıyor.")
                    climb = item.get("climb", [0, 1])
                    require(
                        vector(climb, 2) and 0 <= climb[0] < climb[1] <= 1,
                        msg + "Merdiven kolunun başı ve sonu 0 ile 1 arasında olmalı.",
                    )
            require(area <= 15000, label + "Toplam alan sınırı aşıldı.")
    # Reject exotic JSON numbers in extensions as well.
    require(len(json.dumps(plan, allow_nan=False)) <= 3_000_000, "Proje dosyası çok büyük.")


def digest(plan):
    validate(plan)
    raw = json.dumps(
        plan, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    return hashlib.sha256(raw.encode()).hexdigest()


def read_plan(path):
    plan = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    validate(plan)
    return plan


# Smallest room, shared by both storeys, that takes the two flights of a stair (metres).
STAIR_ROOM = (2.07, 3.52)


def _shared_stairwell(lower, upper):
    """Width and length of the best stairs room that both storeys share, or None."""
    best = None
    for a in (r["rect"] for r in lower["rooms"] if r["kind"] == "stairs"):
        for b in (r["rect"] for r in upper["rooms"] if r["kind"] == "stairs"):
            w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
            d = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
            if min(w, d) > 0:
                size = min(w, d), max(w, d)
                fit = min(size[0] / STAIR_ROOM[0], size[1] / STAIR_ROOM[1])
                if best is None or fit > best[0]:
                    best = fit, size
    return best and best[1]


def takes_two_flights(lower, upper):
    """Whether both storeys share a stairs room that is large enough for two flights."""
    size = _shared_stairwell(lower, upper)
    return bool(size and size[0] >= STAIR_ROOM[0] and size[1] >= STAIR_ROOM[1])


def _narrow_stair_fits(lower, upper):
    """Whether a proposal for this bare pair of storeys would hold a narrow stair."""
    from . import stairs  # it needs the rules of this file

    return stairs.fits(json.dumps([lower, upper], sort_keys=True))


def stair_warnings(plan):
    """One line per pair of storeys whose stair cannot be drawn, with the reason."""
    out = []
    floors = plan["floors"]
    for lower, upper in zip(floors, floors[1:]):
        if any(i["kind"] == "stairs" for i in lower["items"]):
            continue
        pair = f"{lower['name']} ile {upper['name']} arasında merdiven çizilmiyor: "
        if approximate(lower) or approximate(upper):
            out.append(pair + "kat sınırı yaklaşık okunduğu için yeri kesin değil.")
            continue
        bare = not (lower["items"] or upper["items"])
        if takes_two_flights(lower, upper):
            if not bare:
                # Furnished, large enough and still without a stair: its foot has no way in.
                out.append(pair + "merdiven odasının girişi iki katta da merdivenin başına denk gelmiyor.")
            continue
        if bare and _narrow_stair_fits(lower, upper):
            continue
        missing = [f["name"] for f in (lower, upper) if not any(r["kind"] == "stairs" for r in f["rooms"])]
        size = _shared_stairwell(lower, upper)
        if missing:
            narrow = "; çizimdeki yerine dar merdiven de sığmıyor" if len(missing) == 1 else ""
            out.append(pair + "merdiven odası yok (" + ", ".join(missing) + ")" + narrow + ".")
        elif size is None:
            out.append(pair + "iki katın merdiven odaları üst üste gelmiyor.")
        else:
            size, need = (
                " x ".join(f"{v:.2f}".replace(".", ",") for v in s) + " m" for s in (size, STAIR_ROOM)
            )
            out.append(pair + f"merdiven odası {size}, en az {need} olmalı; dar merdiven de sığmıyor.")
    return out


def inspect(plan):
    """Summarize evidence, and make unresolved decisions explicit."""
    validate(plan)
    floors, issues = [], []
    route_issue = None
    if "tour" in plan:
        try:
            validate_tour(plan)
        except ValueError as error:
            # Keep the plan editable even if its tour can no longer be rendered.
            route_issue = str(error)
            issues.append(route_issue)
    if (plan.get("site") or {}).get("plot"):
        from planfilm.landscape import plot

        issues += [
            f"Ev arsanın {side}. kenarını {f'{deep:.2f}'.replace('.', ',')} m aşıyor." for side, deep in plot.outside(plan)
        ]
        if plot.heights(plan) and plot.shut(plan):
            issues.append("Evle yol arasında merdivene yer yok, bu yüzden bahçe kapısı yapılmadı. Evi yoldan uzaklaştır ya da köşe yüksekliklerini denetle.")
    for f in plan["floors"]:
        if approximate(f):
            issues.append(approximate_warning(f))
        if not f["rooms"]:
            issues.append(f["name"] + " için zemin sınırı eksik.")
        if not f["openings"]:
            issues.append(f["name"] + " kapı ve pencereleri doğrulanmadı.")
        if f is not plan["floors"][0] and footprint.unnamed(f):
            issues.append(f["name"] + " · Duvarla çevrili bir alanın oda adı yok; filmde kapalı alan sayılır.")
        if any(r["kind"] == "other" for r in f["rooms"]):
            issues.append(f["name"] + " işlevi belirtilmemiş odalar içeriyor.")
        for item in f["items"]:
            x, y, w, h = item["rect"]
            if not any(
                a <= x + w / 2 <= a + c and b <= y + h / 2 <= b + d
                for a, b, c, d in (r["rect"] for r in f["rooms"])
            ):
                issues.append(f["name"] + " · Bir eşyanın merkezi odaların dışında.")
                break
        summary = dict(
            name=f["name"],
            walls=len(f["walls"]),
            openings=len(f["openings"]),
            rooms=len(set(r["name"] for r in f["rooms"])),
            items=len(f["items"]),
        )
        if approximate(f):
            summary["approximate"] = True
        floors.append(summary)
    issues += stair_warnings(plan)
    return dict(
        revision=digest(plan),
        floors=floors,
        review=issues,
        routeIssue=route_issue,
        notes=plan.get("notes", []),
    )
