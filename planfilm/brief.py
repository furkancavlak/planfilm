"""Offline, inspectable Turkish brief mapping for the guided Studio workflow."""

import copy
import math
import re
import unicodedata

from . import (
    cinematography,
    edit,
    explore,
    explore_site,
    film_style,
    looks,
    packs,
    showcase,
    staging,
    walk,
)
from .agents import approximate_warnings, require, validate
from .engine import render_options, tour_options
from .environments import ENVIRONMENTS
from .furnishings import FURNISHINGS

TOURS = {"showcase", "explore", "walk", "edit", "exterior", "tour"}
CLIPS = {"orbit", "clip", "assembly"}
STILLS = {"iso", "interior", "top"}
ROOMS = {
    "living": "salon|oturma oda",
    "kitchen": "mutfak|mutfag",
    "bedroom": "yatak oda",
    "bath": "banyo",
    "study": "calisma oda",
    "terrace": "teras",
    "balcony": "balkon",
    "play": "oyun oda",
}
TIME = {
    "showcase": showcase.FRAMES,
    "exterior": 120,
    "tour": 360,
    "orbit": 144,
    "clip": 144,
    "assembly": 144,
}
# Films whose opening the plan-level "opening" key changes (staging.py).
OPENING_FILMS = frozenset({"showcase", "explore", "walk", "edit"})
# The edited film replaces the opening camera with its own setups: only the build applies.
OPENING_CAMERA_FILMS = frozenset({"showcase", "explore", "walk"})
OPENING_BUILDS = {
    "classic": ("Klasik", staging.CHOICES["classic"]),
    "staged": ("Kademeli inşa", staging.CHOICES["staged"]),
}
OPENING_CAMERAS = {
    "auto": ("Otomatik", "Kamera sırasını evin duvarlarına ve odalarına göre seçer."),
    "facade": ("Cephe", "Ön cephe boyunca alçaktan kayar, sonra bir pencereye yaklaşır."),
    "entrance": ("Giriş", "Yoldan girişe yürür, kapı aralığından içeri uzun bakar."),
    "corner": ("Köşe", "Tuğlalar yükselirken bir dış köşenin çevresinde yavaşça döner."),
    "overhead": ("Kuşbakışı", "Önün üstünde yüksekte süzülür, döşenen odalara yukarıdan bakar."),
}


# Furniture packs (packs.py): Turkish label and one-line detail for the Studio row.
PACKS = {
    "iskandinav": ("Sıcak modern", "Açık meşe, keten ve sade hatlar; gerçek koltuk, sehpa ve lambalar."),
    "klasik": ("Klasik takım", "Koyu ceviz, kadife ve pirinç; gerçek kanepe, yemek takımı ve büfe."),
    "endustriyel": ("Endüstriyel loft", "Koyu ahşap, deri ve metal; gerçek kanepe, raf ve sarkıt lambalar."),
    "akdeniz": ("Akdeniz yazlık", "Beyaz badana, açık ahşap ve hasır; gerçek yemek masası ve bitkiler."),
}


def pack_catalog():
    """Studio rows for the furniture packs shipped with the program.

    ``models`` and ``downloaded`` say how many of a pack's model files are in the
    asset cache on this machine; a pack without them renders code-built pieces.
    """
    root = packs.asset_root()
    out = {}
    shipped = packs.available()
    for key in [k for k in PACKS if k in shipped] + [k for k in shipped if k not in PACKS]:
        try:
            pack = packs.load({"pack": key})
        except (ValueError, OSError):
            continue
        files = [spec["file"] for spec in pack.get("assets", {}).values()]
        present = sum((root / f).is_file() for f in files)
        label, detail = PACKS.get(key, (pack.get("name") or key, ""))
        out[key] = dict(label=label, detail=detail, models=len(files), present=present,
                        downloaded=bool(files) and present == len(files))
    return out


def pack_value(value):
    """Validate a pack id with the plan rule (``packs.validate_choice``)."""
    packs.validate_choice({"pack": value})
    return value


def pack_label(value):
    return PACKS.get(value, (value,))[0]


def opening_catalog():
    """Studio labels for the opening row: builds, cameras and the films it applies to."""
    return dict(
        films=sorted(OPENING_FILMS),
        cameraFilms=sorted(OPENING_CAMERA_FILMS),
        builds={k: dict(label=v[0], detail=v[1]) for k, v in OPENING_BUILDS.items()},
        cameras={k: dict(label=v[0], detail=v[1]) for k, v in OPENING_CAMERAS.items()},
    )


def opening_value(value):
    """Validate an opening value with staging's rules; return its compact form.

    ``"classic"``, ``"staged"`` or ``{"build": "staged", "camera": ..., "seed"?}``.
    Raises ValueError like the plan validator.
    """
    if value is None:
        raise ValueError("Açılış seçimi classic veya staged olmalı.")
    chosen = staging.settings({staging.KEY: value})
    if chosen["build"] == "classic":
        return "classic"
    if chosen["camera"] == "auto" and chosen["seed"] is None:
        return "staged"
    out = dict(build="staged", camera=chosen["camera"])
    if chosen["seed"] is not None:
        out["seed"] = chosen["seed"]
    return out


def opening_label(value):
    """Turkish summary line, e.g. "Kademeli inşa · Köşe kamerası"."""
    chosen = staging.settings({staging.KEY: value})
    text = OPENING_BUILDS[chosen["build"]][0]
    if chosen["build"] == "staged" and chosen["camera"] != "auto":
        text += " · " + OPENING_CAMERAS[chosen["camera"]][0] + " kamerası"
    return text


def film_length(plan, kind):
    """Running length in frames of a tour film, read from the film's own timeline.

    Showcase, explore and walk ask their storyboard ``events(plan)`` (the timeline the
    server already returns), so a longer staged opening is counted; the other kinds
    have a fixed length.
    """
    if kind == "showcase":
        return max(row["end"] for row in showcase.events(plan))
    if kind in ("walk", "explore", "edit"):
        return {"walk": walk, "explore": explore, "edit": edit}[kind].events(plan)[-1]["end"]
    return TIME.get(kind)


ALIASES = {
    "kir": "kir bahce",
    "modern": "modern bahce",
    "alpin": "alpin|dag evi",
    "koru": "koru|orman",
    "japon": "japon bahce",
}


def fold(text):
    return " ".join(
        re.findall(
            r"[a-z0-9]+",
            unicodedata.normalize("NFKD", text.lower().replace("ı", "i"))
            .encode("ascii", "ignore")
            .decode(),
        )
    )


def mentions(text, pattern):
    return bool(re.search(r"\b(?:" + pattern + ")", text))


def style(text, catalog, default, warnings):
    choices = []
    for key in catalog:
        pattern = ALIASES.get(key, fold(key))
        if key == "avlu":
            pattern = "avlu mobilya" if catalog is FURNISHINGS else "avlu bahce|avlu cevre"
        if match := re.search(r"\b(?:" + pattern + ")", text):
            choices.append((match.start(), key))
    if len(choices) > 1:
        warnings.append("Birden fazla tarz yazdın. İlk eşleşmeyi seçtik, istersen değiştir.")
    return min(choices)[1] if choices else default


def output_kind(text):
    if mentions(text, "kurgu|kesmeli|parca parca|ayri cekim|cekim cekim"):
        return "edit"
    if mentions(text, "kesif|tum oda|oda oda|butun oda"):
        return "explore"
    if mentions(text, "yuru|gezdir|gezelim|dolas|evin icinde gez"):
        return "walk"
    if mentions(text, "tanitim|reklam|sunum|25 sn|25 saniye"):
        return "showcase"
    if mentions(text, "dis cephe|dis mekan|bahce cekim|5 sn|5 saniye"):
        return "exterior"
    if mentions(text, "kurulum|insaat|insa\\b|yapilis|olusum|yukselsin"):
        return "assembly"
    if mentions(text, "tur\\b|turu\\b|15 sn|15 saniye"):
        return "tour"
    movie = mentions(text, "video|film|kli[pb]|hareket|6 sn|6 saniye")
    if mentions(text, "izometrik|izo\\b|3d|kus bakisi"):
        return "orbit" if movie else "iso"
    if mentions(text, "ustten|tepeden"):
        return "orbit" if movie else "top"
    if mentions(text, "ic mekan|ic cekim|" + "|".join(ROOMS.values())):
        return "clip" if movie else "interior"
    if movie:
        return "clip" if mentions(text, "kli[pb]|6 sn|6 saniye") else "showcase"
    return None


def _inside(rect, point):
    x, y, w, d = rect
    return x <= point[0] <= x + w and y <= point[1] <= y + d


def _finite(values):
    return all(type(v) in (int, float) and math.isfinite(v) for v in values)


def _authored(level, room):
    """An existing camera that already stands in ``room`` and frames it soundly.

    Such a camera was placed on purpose and is kept. A camera facing a blank
    wall, the back of a television or cropping the room's sofa or bed is not.
    """
    spec = level.get("camera")
    if not isinstance(spec, dict):
        return False
    eye, target, lens = spec.get("eye"), spec.get("target"), spec.get("lens", 23)
    if not (
        isinstance(eye, list)
        and isinstance(target, list)
        and len(eye) == len(target) == 3
        and _finite(eye + target + [lens])
        and _inside(room["rect"], eye)
        and 0.3 <= eye[2] <= level["height"] - 0.3
        and math.hypot(target[0] - eye[0], target[1] - eye[1]) > 0.05
        and 8 <= lens <= 200
    ):
        return False
    try:
        metrics = cinematography.assess(level, eye, cinematography.bearing(eye, target), lens, room)
    except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError):
        return False
    return metrics["blank"] < 0.45 and metrics["screen"] < 0.6 and metrics["lead"] >= 0


def _composed(level, room):
    """The automatic still for ``room`` as a plan camera, or None if unusable."""
    try:
        shot = cinematography.still(level, room)
    except (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError):
        return None
    if shot is None:
        return None
    eye, target = [round(v, 4) for v in shot.eye], [round(v, 4) for v in shot.target]
    if not (
        _finite(eye + target + [shot.lens])
        and _inside(room["rect"], eye)
        and math.dist(eye, target) > 0.5
        and 8 <= shot.lens <= 200
    ):
        return None
    return dict(eye=eye, target=target, lens=shot.lens)


def camera(plan, text, preferred, warnings):
    """Aim the floor camera at a requested room.

    A sound camera already standing in that room is kept. Otherwise the room is
    composed by the same cinematography as an automatic still, falling back
    to the exploration glide and finally to the floor's existing view.
    """
    floors = plan["floors"]
    for mode, pattern in ROOMS.items():
        if not mentions(text, pattern):
            continue
        for index, level in enumerate(floors):
            if preferred is not None and preferred != index:
                continue
            # Largest room of the kind first; the list order breaks ties.
            rooms = sorted(
                (r for r in level["rooms"] if r["kind"] == mode),
                key=lambda r: -r["rect"][2] * r["rect"][3],
            )
            for room in rooms:
                if _authored(level, room):
                    return index, room["name"]
                spec = _composed(level, room)
                if spec is None:
                    shot = explore._glide(level, room, index, 0, mode, room["name"])
                    if shot:
                        spec = dict(eye=list(shot.start), target=list(shot.target), lens=shot.lens)
                if spec:
                    level["camera"] = spec
                    return index, room["name"]
        warnings.append("Bu oda için uygun kamera bulunamadı. Katın mevcut kadrajını gösteriyoruz.")
        break
    return preferred or 0, None


def _match(plan, prompt, options):
    require(isinstance(prompt, str) and len(prompt) <= 1200, "İsteği kontrol et.")
    require(isinstance(options, dict), "Seçimleri kontrol et.")
    text = fold(prompt)
    warnings = []
    if mentions(text, r"istemiyo|olmasin|olmadan|ekleme(?:yin)?\b|kaldir|degil|yapma\b"):
        warnings.append(
            "Olumsuz istekleri otomatik uygulamıyoruz. Çıktıyı ve tarzı seçeneklerden belirle."
        )
        text = ""
    look = _look(options)
    # "havuz" in the text never builds a pool: the pool is the Çevre step's explicit choice.
    special = r"muzik|ses\b|seslendir|anlatici|dublaj|altyazi|dikey|havuz|drone|4k|logo"
    if "light" not in look:
        # A chosen light already answers "gece" or "gün batımı"; only warn without one.
        special += r"|gece|gunes bat"
    if mentions(text, special):
        warnings.append(
            "Özel ışık, yeni yapı, ses, yazı veya farklı görüntü formatları bu adımda eklenmez."
        )
    film = _film(plan, options, warnings)
    if film and mentions(text, r"muzik") and warnings:
        warnings = [w for w in warnings if not w.startswith("Özel ışık")]
    kind = "edit" if film else options.get("kind") or output_kind(text)
    if not kind and (mentions(text, "sinema") or options or not prompt.strip()):
        kind = "interior"
    if not kind and any(style(text, c, None, []) for c in (FURNISHINGS, ENVIRONMENTS)):
        kind = "interior"
    if not kind:
        kind = "iso"
        warnings.append("Çıktı türü belirsiz. İzometrik görseli önerdik, istersen değiştir.")
    require(kind in TOURS | CLIPS | STILLS, "Geçersiz çıktı türü.")
    cinematic = mentions(text, "sinema")
    if cinematic and not options.get("quality") and kind not in {"interior", "clip"}:
        warnings.append("Sinematik kalite yalnızca iç mekân görseli ve klibinde kullanılabilir.")
    quality = options.get("quality") or (
        "cinema"
        if cinematic and kind in {"interior", "clip"}
        else "final"
        if cinematic or mentions(text, "yuksek|final|kaliteli|hd\\b")
        else "draft"
    )
    require(quality in ("draft", "final", "cinema"), "Kaliteyi kontrol et.")
    if film and quality == "cinema":
        quality = "final"
    settings = dict(kind=kind, quality=quality, film=film)
    for name, catalog in (("furnishing", FURNISHINGS), ("environment", ENVIRONMENTS)):
        key = options.get(name) or style(text, catalog, plan.get(name, "avlu"), warnings)
        require(key in catalog, "Tarzı kontrol et.")
        settings[name] = key
        if name == "environment":
            settings["gardenActive"] = bool(
                options.get(name) or style(text, catalog, None, []) or name in plan or kind in TOURS
            )
    # The user's look choice wins key by key over a look the plan already carries.
    settings["look"] = {**looks.clean(plan.get("look")), **look}
    if film:
        settings["look"].update(film_style.PRESETS[film]["look"])
    # The user's opening reaches only the films that have one; stills and other
    # films ignore it.
    opening = _opening(options)
    settings["opening"] = opening if kind in OPENING_FILMS else None
    if film:
        settings["opening"] = film_style.PRESETS[film]["opening"]
    # The user's furniture pack; otherwise the one the plan carries (None without).
    settings["pack"] = _pack(options) or plan.get("pack")
    if film and settings["pack"] is None:
        settings["pack"] = film_style.PRESETS[film]["pack"]
    # Pool: off unless the user opts in (options.pool) or the plan already carries site.pool.
    pool = options.get("pool")
    require(pool is None or isinstance(pool, bool), "Havuz seçimini kontrol et.")
    if pool is None:
        own = (plan.get("site") or {}).get("pool")
        pool = own if film and own is not None else bool(film) or explore_site.wants_pool(plan)
    settings["pool"] = pool
    return settings, text, warnings


def _film(plan, options, warnings):
    """The film style in force: the user's choice, else the one the plan carries.

    ``options["film"]`` is a style id, or "" for a film without one."""
    chosen = options.get("film")
    require(chosen in (None, "", *film_style.CHOICES), "Film tarzını kontrol et.")
    if chosen is None:
        if options.get("kind") not in (None, "edit"):
            return None
        chosen = plan.get(film_style.KEY)
    if not chosen or "floors" not in plan:
        return chosen or None
    reason = film_style.suitable(plan)
    if reason is None:
        return chosen
    require(not options.get("film"), reason)
    warnings.append(reason + " Film bugünkü görünümüyle hazırlanır.")
    return None


def film_catalog():
    """Studio card of every film style."""
    return {k: dict(label=v[0], detail=v[1]) for k, v in film_style.CHOICES.items()}


def film_offer(plan):
    """What the Studio shows beside the film-style card of a plan."""
    validate(plan)
    reason = film_style.suitable(plan)
    out = dict(style="tasev", suitable=reason is None, reason=reason)
    if reason is None:
        frames = edit.frames(film_style.apply(plan))
        out.update(frames=frames, time=film_style.estimate(frames, film_style.speeds()))
    return out


def _film_opening(kind, value):
    """The opening a film will have; the edited film has no opening camera."""
    if kind not in OPENING_FILMS:
        return None
    value = opening_value(value)
    if kind not in OPENING_CAMERA_FILMS and isinstance(value, dict):
        return "staged"
    return value


def _pack(options):
    if options.get("pack") is None:
        return None
    try:
        return pack_value(options["pack"])
    except ValueError as exc:
        require(False, str(exc))


def _opening(options):
    """The user's validated opening from ``options["opening"]`` (None when absent)."""
    if options.get("opening") is None:
        return None
    try:
        return opening_value(options["opening"])
    except ValueError as exc:
        require(False, str(exc))


def _look(options):
    """The user's validated look choice from ``options["look"]`` ({} when absent)."""
    return looks.clean(options.get("look"))


def suggest(body):
    """Only match text and catalogue IDs. No plan data, rendering or saved state."""
    require(isinstance(body, dict), "Seçimleri kontrol et.")
    defaults = body.get("defaults", {})
    require(isinstance(defaults, dict), "Tarzı kontrol et.")
    settings = _match(defaults, body.get("prompt", ""), body.get("options", {}))[0]
    # options.look is validated above; the picker reply keeps its original keys.
    settings.pop("film")
    settings.pop("look")
    settings.pop("opening")
    settings.pop("pack")
    settings.pop("pool")
    return settings


def prepare(base, prompt, options):
    validate(base)
    require(
        isinstance(prompt, str) and (prompt.strip() or options),
        "Kısaca ne istediğini yaz veya seçim yap.",
    )
    matched, text, warnings = _match(base, prompt, options)
    # Surface incomplete floor outlines first, one diagnostic per floor.
    warnings[:0] = approximate_warnings(base)
    kind, quality = matched["kind"], matched["quality"]
    plan = copy.deepcopy(base)
    for name in ("environment", "furnishing"):
        key = matched[name]
        if (
            key != plan.get(name, "avlu")
            or options.get(name)
            or (name == "environment" and matched["gardenActive"] and kind not in TOURS)
        ):
            plan[name] = key
    plan.pop(film_style.KEY, None)
    if matched["film"]:
        plan[film_style.KEY] = matched["film"]
    if matched["look"]:
        plan["look"] = copy.deepcopy(matched["look"])
    if matched["opening"] is not None:
        plan["opening"] = copy.deepcopy(matched["opening"])
    if matched["pack"] is not None:
        plan["pack"] = matched["pack"]
    site = {k: v for k, v in plan.get("site", {}).items() if k != "pool"}
    if matched["pool"]:
        site["pool"] = True
    plan.pop("site", None)
    if site:
        plan["site"] = site
    preferred = options.get("floor")
    if preferred is None and mentions(text, "ust kat|birinci kat|1 kat"):
        preferred = max(1, len(plan["floors"]) - 1) if mentions(text, "ust kat") else 1
        if preferred >= len(plan["floors"]):
            preferred = 0
            warnings.append("İstenen kat bulunamadı. Zemin kat seçildi.")
    require(
        preferred is None or (type(preferred) is int and 0 <= preferred < len(plan["floors"])),
        "Katı kontrol et.",
    )
    floor, room = preferred or 0, None
    view = {"orbit": "iso", "assembly": "iso", "clip": "interior"}.get(kind, kind)
    if kind in TOURS:
        if preferred:
            warnings.append("Bu çekim kendi rotasını kullanır. Tek kat seçimi uygulanmaz.")
        floor, view = 0, "interior"
    elif view == "interior":
        floor, room = camera(plan, text, preferred, warnings)
    if view != "interior" and plan.get("environment", "avlu") != "avlu":
        warnings.append("Çevre, dış çekimlerde ve pencereden görünen manzarada belirir.")
    validate(plan)
    issue = None
    frames = TIME.get(kind)
    try:
        if kind in TOURS:
            width, _ = tour_options(
                plan,
                quality,
                presentation=kind in {"walk", "showcase", "explore", "edit"},
                walk=kind == "walk",
                edit=kind == "edit",
            )
            if kind in ("walk", "explore", "showcase", "edit"):
                frames = film_length(plan, kind)
        else:
            width, _ = render_options(plan, floor, view, quality, movie=kind in CLIPS)
    except ValueError as exc:
        issue = str(exc)
        width = None
    if frames and any(int(n) * 24 != frames for n in re.findall(r"\b(\d+) *(?:sn|saniye)", text)):
        warnings.append("İstediğin süre desteklenmiyor. Seçilen çekimin süresini kontrol et.")
    settings = dict(
        kind=kind,
        quality=quality,
        view=view,
        floor=floor,
        room=room,
        frames=frames,
        width=width,
        gardenActive=matched["gardenActive"],
        furnishing=plan.get("furnishing", "avlu"),
        environment=plan.get("environment", "avlu"),
        look=copy.deepcopy(plan.get("look", {})),
        # The opening the film will have (classic when the plan has none); None
        # for outputs without one.
        opening=_film_opening(kind, plan.get("opening", "classic")),
        pack=plan.get("pack"),
        film=plan.get(film_style.KEY),
        time=(
            film_style.estimate(frames, film_style.speeds())
            if frames and plan.get(film_style.KEY) else None
        ),
        pool=explore_site.wants_pool(plan),
    )
    return dict(plan=plan, settings=settings, warnings=warnings, issue=issue)


def request(result):
    s = result["settings"]
    body = {k: s[k] for k in ("floor", "view", "quality")}
    kind = s["kind"]
    if kind in TOURS:
        body["tour"] = True
        body[kind] = True
    elif kind == "assembly":
        body["assembly"] = True
    return dict(body, plan=result["plan"]), kind not in STILLS
