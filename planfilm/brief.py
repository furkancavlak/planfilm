"""Offline, inspectable Turkish brief mapping for the guided Studio workflow."""

import copy
import re
import unicodedata

from . import explore, showcase, walk
from .agents import require, validate
from .engine import render_options, tour_options
from .environments import ENVIRONMENTS
from .furnishings import FURNISHINGS

TOURS = {"showcase", "explore", "walk", "exterior", "tour"}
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


def camera(plan, text, preferred, warnings):
    floors = plan["floors"]
    for mode, pattern in ROOMS.items():
        if not mentions(text, pattern):
            continue
        for index, level in enumerate(floors):
            if preferred is not None and preferred != index:
                continue
            for room in level["rooms"]:
                if room["kind"] != mode:
                    continue
                shot = explore._glide(level, room, index, 0, mode, room["name"])
                if shot:
                    level["camera"] = dict(
                        eye=list(shot.start), target=list(shot.target), lens=shot.lens
                    )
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
    if mentions(
        text,
        r"muzik|ses\b|seslendir|anlatici|dublaj|altyazi|dikey|gece|havuz|drone|4k|logo|gunes bat",
    ):
        warnings.append(
            "Özel ışık, yeni yapı, ses, yazı veya farklı görüntü formatları bu adımda eklenmez."
        )
    kind = options.get("kind") or output_kind(text)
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
    settings = dict(kind=kind, quality=quality)
    for name, catalog in (("furnishing", FURNISHINGS), ("environment", ENVIRONMENTS)):
        key = options.get(name) or style(text, catalog, plan.get(name, "avlu"), warnings)
        require(key in catalog, "Tarzı kontrol et.")
        settings[name] = key
        if name == "environment":
            settings["gardenActive"] = bool(
                options.get(name) or style(text, catalog, None, []) or name in plan or kind in TOURS
            )
    return settings, text, warnings


def suggest(body):
    """Only match text and catalogue IDs. No plan data, rendering or saved state."""
    require(isinstance(body, dict), "Seçimleri kontrol et.")
    defaults = body.get("defaults", {})
    require(isinstance(defaults, dict), "Tarzı kontrol et.")
    return _match(defaults, body.get("prompt", ""), body.get("options", {}))[0]


def prepare(base, prompt, options):
    validate(base)
    require(
        isinstance(prompt, str) and (prompt.strip() or options),
        "Kısaca ne istediğini yaz veya seçim yap.",
    )
    matched, text, warnings = _match(base, prompt, options)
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
                presentation=kind in {"walk", "showcase", "explore"},
                walk=kind == "walk",
            )
            if kind in ("walk", "explore"):
                frames = (walk if kind == "walk" else explore).events(plan)[-1]["end"]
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
