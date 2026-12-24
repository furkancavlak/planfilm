"""Bounded, inspectable art direction for fresh Studio uploads.

Local specialist agents run in a fixed order with explicit budgets:

    architect -> interior designer -> route director -> critic -> correction -> director

Each agent receives copies, reports evidence and proposed changes, and never
writes the workspace. The director recommends deterministically and keeps the
baseline unless a proposal is safe and measurably better. Nothing is applied
until the user picks a variant and approves the preview. A valid walk is route
evidence only, and the critic's scores are heuristics: visual quality is only
ever reviewed on real Blender draft frames (``review_draft``) and by the user.
"""

import copy
import importlib
import math
import threading
import time

from planfilm.camera.tour import validate_tour

from .contract import approximate, approximate_warnings, inspect, validate
from planfilm.engine import tour_options

PROPOSALS = 2  # interior alternatives examined per upload
ASSESSMENTS = 4  # source comparisons: baseline and proposals
CORRECTIONS = 1  # correction rounds per proposal
FRAME_RETRIES = 1  # second-candidate draft renders per frame review
MARGIN = 3  # score points a change must win by
SECONDS = 30.0  # time budget for one upload; partner calls are cut off after it
BASELINE = "baseline"
BARE = "bare"
SOLID = frozenset("sofa bed single table desk cabinet counter island tub shower car stairs".split())
CRITICAL = ("bedroom", "kitchen", "bath", "living")  # roles that decide the furniture
COMPATIBLE = (frozenset(("living", "dining")), frozenset(("kitchen", "dining")))
ROLE_M2 = 3.0  # smaller rooms are fragments: listed, never a blocking reason
OPEN_M2 = 8.0  # a usable room this large without drawing evidence for its role
MATCH = 0.5  # share of either room's area that ties a baseline room to a traced room
UNSAFE_SHARE = 0.5  # uncertain share of role area that blocks a recommendation
ROLE_NAMES = dict(
    living="salon",
    dining="yemek alanı",
    kitchen="mutfak",
    bedroom="yatak odası",
    bath="banyo",
    hall="hol",
    terrace="teras",
    study="çalışma odası",
    play="oyun odası",
    closet="giyinme odası",
    stairs="merdiven",
    other="işlevi belirsiz",
)
_AUTO = object()

NAMES = dict(
    architect="Mimar",
    designer="İç mimar",
    route="Rota yönetmeni",
    critic="Görsel eleştirmen",
    correction="Düzeltme",
    director="Yönetmen",
)
VISUAL_PENDING = (
    "Görsel kalite yalnız Blender taslak kareleri incelendiğinde değerlendirilir. "
    "Geçerli bir rota görsel onay sayılmaz."
)
BARE_NOTE = (
    "Boş plan seçildi. Eşya ve rota önerileri uygulanmadı. "
    "Eleştirmenin yerleşim puanları bu sürüme ait değil."
)


def partner(module, name):
    """Resolve an optional partner function. A missing partner is reported, never faked."""
    try:
        found = getattr(importlib.import_module(f".{module}", __package__), name)
    except Exception:  # a broken partner must not break uploads
        return None
    return found if callable(found) else None


def _timed(fn, args, limit):
    """Run a partner with a wall-clock limit. A late partner is abandoned, never awaited."""
    if limit <= 0:
        raise TimeoutError("süre bütçesi doldu")
    box = {}

    def work():
        try:
            box["value"] = fn(*args)
        except BaseException as exc:  # reported to the caller, never swallowed
            box["error"] = exc

    worker = threading.Thread(target=work, name="planfilm-agent", daemon=True)
    worker.start()
    worker.join(limit)
    if worker.is_alive():
        raise TimeoutError("süre sınırında yanıt vermedi")
    if "error" in box:
        raise box["error"]
    return box.get("value")


def _clean(value, depth=0):
    """JSON-safe copy of partner metrics (no NaN, bounded size)."""
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value[:300]
    if isinstance(value, int):
        return value if abs(value) < 2**53 else None
    if isinstance(value, float):
        return round(value, 4) if math.isfinite(value) else None
    if depth < 3 and isinstance(value, dict):
        return {str(k)[:60]: _clean(v, depth + 1) for k, v in list(value.items())[:40]}
    if depth < 3 and isinstance(value, (list, tuple)):
        return [_clean(v, depth + 1) for v in list(value)[:40]]
    return None


def normalize(result):
    """Accept only the partner contract {score, issues, review, metrics}."""
    if not isinstance(result, dict):
        return None
    score, issues, review = result.get("score"), result.get("issues"), result.get("review")
    metrics = result.get("metrics", {})
    if (
        type(score) is not int
        or not 0 <= score <= 100
        or type(review) is not bool
        or not isinstance(issues, list)
        or not all(isinstance(i, str) for i in issues)
        or not isinstance(metrics, dict)
    ):
        return None
    return dict(
        score=score,
        issues=_unique(i.strip()[:300] for i in issues if i.strip()),
        review=review,
        metrics=_clean(metrics),
    )


def _call(fn, *args, limit=SECONDS):
    """Return (critique, error). Partner failures and timeouts become review reasons."""
    if fn is None:
        return None, "Görsel eleştirmen modülü bulunamadı."
    try:
        out = normalize(_timed(fn, args, limit))
    except TimeoutError as exc:
        return None, "Görsel eleştirmen " + str(exc) + "."
    except Exception as exc:  # partner code is isolated from the upload flow
        return None, "Görsel eleştirmen çalışmadı: " + (str(exc)[:160] or type(exc).__name__)
    if out is None:
        return None, "Görsel eleştirmen geçersiz bir sonuç döndürdü."
    return out, None


def _unique(lines):
    seen, out = set(), []
    for line in lines:
        if line not in seen:
            seen.add(line)
            out.append(line)
    return out


def better(first, second):
    """True only with evidence that ``second`` beats ``first``."""
    if not first or not second or first.get("score") is None or second.get("score") is None:
        return False
    if first["review"] != second["review"]:
        return first["review"] and not second["review"]
    return second["score"] >= first["score"] + MARGIN


def _step(agent, status, detail, evidence=(), changes=(), metrics=None):
    return dict(
        agent=agent,
        name=NAMES[agent],
        status=status,
        detail=detail,
        evidence=list(evidence),
        changes=list(changes),
        metrics=metrics or {},
    )


def _inside(item, rooms):
    x, y, w, h = item["rect"]
    cx, cy = x + w / 2, y + h / 2
    return any(
        a - 1e-6 <= cx <= a + c + 1e-6 and b - 1e-6 <= cy <= b + d + 1e-6
        for a, b, c, d in (r["rect"] for r in rooms)
    )


def _overlap(p, q):
    w = min(p[0] + p[2], q[0] + q[2]) - max(p[0], q[0])
    h = min(p[1] + p[3], q[1] + q[3]) - max(p[1], q[1])
    return max(0.0, w) * max(0.0, h)


def _clashes(items):
    """Indices of solid furniture overlapping an earlier solid piece by over a quarter."""
    solid = [(i, item["rect"]) for i, item in enumerate(items) if item["kind"] in SOLID]
    hits = []
    for n, (i, rect) in enumerate(solid):
        for _, other in solid[:n]:
            if _overlap(rect, other) > 0.25 * min(rect[2] * rect[3], other[2] * other[3]):
                hits.append(i)
                break
    return hits


def route(plan):
    """Return (issue, metrics). Walkability is never visual quality."""
    tour = plan.get("tour")
    if not isinstance(tour, dict):
        return None, dict(tour=False, walk=False, points=0)
    path = tour.get("path")
    metrics = dict(
        tour=True, walk="walk" in tour, points=len(path) if isinstance(path, list) else 0
    )
    try:
        validate_tour(plan)
        if metrics["walk"]:
            tour_options(plan, "draft", presentation=True, walk=True)
    except (ValueError, KeyError, TypeError, IndexError) as exc:
        return (str(exc)[:240] or "Rota doğrulanamadı."), metrics
    return None, metrics


def survey(plan):
    """Item and route findings shared by every candidate."""
    findings, outside, clashes = [], 0, 0
    for level in plan["floors"]:
        if approximate(level):
            continue
        out = sum(not _inside(item, level["rooms"]) for item in level["items"])
        hits = len(_clashes(level["items"]))
        outside += out
        clashes += hits
        if out:
            findings.append(f"{level['name']} · {out} eşyanın merkezi odaların dışında.")
        if hits:
            findings.append(f"{level['name']} · {hits} büyük eşya başka bir eşyayla çakışıyor.")
    issue, path = route(plan)
    if issue:
        findings.append("Rota: " + issue)
    metrics = dict(
        items=sum(len(f["items"]) for f in plan["floors"]),
        outside=outside,
        clashes=clashes,
        route=dict(path, valid=issue is None),
    )
    return findings, issue, metrics


def check(plan, baseline, base_walk):
    """Return (issues, structural, metrics) for a proposal. Only items and the route may differ."""
    try:
        validate(plan)
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError) as exc:
        return ["Plan doğrulanamadı: " + str(exc)[:200]], True, {}

    def frame(p):
        return {k: v for k, v in p.items() if k not in ("tour", "floors")}

    if frame(plan) != frame(baseline) or len(plan["floors"]) != len(baseline["floors"]):
        return ["Öneri proje ayarlarını veya kat sayısını değiştirdi."], True, {}
    structural = [
        f"{base['name']} · Öneri duvar, oda, açıklık veya kamerayı değiştirdi."
        for level, base in zip(plan["floors"], baseline["floors"])
        if {k: v for k, v in level.items() if k != "items"}
        != {k: v for k, v in base.items() if k != "items"}
    ]
    if structural:
        return structural, True, {}
    issues = [
        f"{base['name']} · Kat sınırı belirsiz. Bu kata otomatik eşya eklenemez."
        for level, base in zip(plan["floors"], baseline["floors"])
        if approximate(base) and level["items"] != base["items"]
    ]
    findings, _, metrics = survey(plan)
    issues += findings
    if base_walk and not metrics["route"]["walk"]:
        issues.append("Öneri doğrulanmış yürüyüş rotasını kaldırdı.")
    return issues, False, metrics


def correct(plan, baseline, base_walk):
    """One bounded correction round. Removes or restores, never invents geometry."""
    fixed, changes = copy.deepcopy(plan), []
    for level, base in zip(fixed["floors"], baseline["floors"]):
        name = level["name"]
        if approximate(base):
            if level["items"] != base["items"]:
                level["items"] = copy.deepcopy(base["items"])
                changes.append(f"{name} · Belirsiz kattaki eşyalar temel plana döndürüldü.")
            continue
        keep = [item for item in level["items"] if _inside(item, level["rooms"])]
        if len(keep) < len(level["items"]):
            dropped = len(level["items"]) - len(keep)
            changes.append(f"{name} · Oda dışındaki {dropped} eşya çıkarıldı.")
            level["items"] = keep
        hits = set(_clashes(level["items"]))
        if hits:
            level["items"] = [item for i, item in enumerate(level["items"]) if i not in hits]
            changes.append(f"{name} · Çakışan {len(hits)} büyük eşya çıkarıldı.")
    issue, path = route(fixed)
    if issue or (base_walk and not path["walk"]):
        if "tour" in baseline:
            fixed["tour"] = copy.deepcopy(baseline["tour"])
            changes.append("Rota temel plandaki rotaya döndürüldü.")
        else:
            fixed.pop("tour", None)
            changes.append("Doğrulanamayan rota çıkarıldı.")
    return fixed, changes


def _area(rect):
    return max(0.0, rect[2]) * max(0.0, rect[3])


def _m2(value):
    return f"{value:.1f}".replace(".", ",")


def _traced(room, rooms):
    """Traced rooms that cover most of ``room`` or that ``room`` mostly covers."""
    own = _area(room["rect"])
    out = []
    for other in rooms:
        common = _overlap(room["rect"], other["rect"])
        if common > 0 and (common >= MATCH * own or common >= MATCH * _area(other["rect"])):
            out.append(other)
    return out


def _agrees(kind, seen):
    return any(kind == s or frozenset((kind, s)) in COMPATIBLE for s in seen)


def _label(entry):
    was = [w for w in entry["was"] if w != entry["room"]]
    name = "/".join(was) + f' ("{entry["room"]}")' if was else entry["room"]
    role = ROLE_NAMES.get(entry["role"], entry["role"])
    if entry["state"] == "conflict":
        drawn = ", ".join(ROLE_NAMES.get(s, s) for s in entry["evidence"])
        return f"{name}: çizimde {drawn}, atanan {role} ({_m2(entry['area'])} m²)"
    if entry["state"] == "open":
        return f"{name} ({_m2(entry['area'])} m², {role})"
    return f"{name} → {role} ({_m2(entry['area'])} m²)"


def _listed(entries, limit=8):
    names = [_label(e) for e in entries[:limit]]
    if len(entries) > limit:
        names.append(f"+{len(entries) - limit} oda")
    return ", ".join(names)


def confidence(bare, baseline):
    """Independent evidence for the room roles the baseline furnishes.

    Each baseline room is tied to the traced (bare) rooms it overlaps. A critical role
    (bedroom, kitchen, bath, living) is ``confirmed`` when the trace already had a
    compatible role, ``inferred`` when the trace had none (the role is the layout's
    guess) and a ``conflict`` when the trace had another role. Rooms sharing a name on
    a floor are one zoned room. Large rooms without role evidence are ``open``.
    Fragments under ``ROLE_M2`` are counted but never block. The result is blocking
    when any significant role conflicts, when at least half of the bedrooms are
    guesses, or when at least ``UNSAFE_SHARE`` of the role area is uncertain.
    Uncertain floors (no automatic layout) are skipped; they are flagged elsewhere.
    """
    groups = {}
    bare_floors = bare.get("floors", [])
    for index, level in enumerate(baseline.get("floors", [])):
        if approximate(level):
            continue
        traced = bare_floors[index]["rooms"] if index < len(bare_floors) else []
        for room in level["rooms"]:
            key = (index, room["name"], room["kind"])
            g = groups.setdefault(
                key,
                dict(
                    floor=level["name"],
                    room=room["name"],
                    role=room["kind"],
                    area=0.0,
                    seen=[],
                    was=[],
                ),
            )
            g["area"] += _area(room["rect"])
            for other in _traced(room, traced):
                if other["kind"] != "other" and other["kind"] not in g["seen"]:
                    g["seen"].append(other["kind"])
                if other["name"] not in g["was"]:
                    g["was"].append(other["name"])
    found = dict(confirmed=[], inferred=[], conflict=[], open=[])
    fragments = 0
    for g in groups.values():
        role, seen = g["role"], g["seen"]
        state = "confirmed" if _agrees(role, seen) else "conflict" if seen else "inferred"
        critical = role in CRITICAL or (state == "conflict" and any(s in CRITICAL for s in seen))
        if critical and g["area"] < ROLE_M2:
            fragments += state != "confirmed"
            continue
        if not critical:
            if state == "confirmed" or g["area"] < OPEN_M2:
                continue
            state = "open"
        entry = dict(
            floor=g["floor"],
            room=g["room"],
            was=list(g["was"]),
            role=role,
            state=state,
            evidence=list(seen),
            area=round(g["area"], 2),
        )
        found[state].append(entry)
    beds = [
        e for k in ("confirmed", "inferred", "conflict") for e in found[k] if e["role"] == "bedroom"
    ]
    guessed = sum(e["state"] != "confirmed" for e in beds)
    total = sum(e["area"] for k in found for e in found[k])
    unsure = total - sum(e["area"] for e in found["confirmed"])
    share = unsure / total if total > 0 else 0.0
    blocking = bool(
        found["conflict"]
        or (guessed and 2 * guessed >= len(beds))
        or (unsure > 0 and share >= UNSAFE_SHARE)
    )
    reasons, notes = [], []
    doubtful = any(found[k] for k in ("inferred", "conflict", "open"))
    if doubtful:
        head = (
            f"Oda işlevleri çizimle doğrulanamadı: {len(found['inferred'])} önemli oda yalnız "
            f"tahmine dayanıyor, {len(found['confirmed'])} oda çizimle doğrulandı"
        )
        if found["conflict"]:
            head += f", {len(found['conflict'])} atama çizimle çelişiyor"
        if found["open"]:
            head += f", {len(found['open'])} büyük odanın işlevi belirsiz"
        head += f" (belirsiz alan %{round(100 * share)})."
        if blocking:
            head += (
                " Boş plan dahil hiçbir sürüm hazır sayılmaz. Yatak odası, mutfak, banyo ve "
                "salon atamalarını çizimle karşılaştırıp elle doğrula."
            )
        else:
            head += " Bu öneriler düşük güvenlidir; atamaları elle doğrula."
        lines = [head]
        floors = _unique(e["floor"] for k in found for e in found[k])
        for name in floors:
            for state, title in (
                ("conflict", "Çizimle çelişen atamalar"),
                ("inferred", "Kanıtsız tahmini atamalar"),
                ("open", "İşlevi doğrulanmamış büyük odalar"),
            ):
                rows = [e for e in found[state] if e["floor"] == name]
                if rows:
                    lines.append(f"{name} · {title}: {_listed(rows)}.")
        (reasons if blocking else notes).extend(lines)
        confirmed = found["confirmed"]
        if confirmed:
            notes.append("Çizimle doğrulanan oda işlevleri: " + _listed(confirmed) + ".")
    status = "unsafe" if blocking else "partial" if doubtful else "confirmed"
    return dict(
        status=status,
        blocking=blocking,
        confirmed=found["confirmed"],
        inferred=found["inferred"],
        conflicts=found["conflict"],
        open=found["open"],
        bedrooms=dict(total=len(beds), inferred=guessed),
        fragments=fragments,
        share=round(share, 4),
        reasons=reasons,
        notes=notes,
    )


def architect(bare, raw, assess, compare=True, *, against=None, limit=SECONDS, trust=None):
    """Structural evidence from the trace and, if available, the source drawing.

    The drawing is compared with ``against`` (the furnished baseline when given), so
    furniture missing from the bare trace is never an architecture finding. Only the
    critic's optional ``metrics.structural`` lines are treated as structural reasons.
    """
    report = inspect(bare)
    floors = bare["floors"]
    oblique = [f["name"] for f in floors if f.get("oblique")]
    uncertain = [f["name"] for f in floors if approximate(f)]
    reasons = [
        f"{name} · Eğik duvarlar yaklaşık okundu. Açıları ve açıklıkları çizimle karşılaştır."
        for name in oblique
    ]
    reasons += approximate_warnings(bare)
    reasons += [f["name"] + " için zemin sınırı eksik." for f in floors if not f["rooms"]]
    issues = [i for i in report["review"] if i not in reasons]
    metrics = dict(
        floors=len(floors),
        walls=sum(len(f["walls"]) for f in floors),
        rooms=sum(len(f["rooms"]) for f in floors),
        openings=sum(len(f["openings"]) for f in floors),
        unknownRooms=sum(r["kind"] == "other" for f in floors for r in f["rooms"]),
        approximate=len(uncertain),
        oblique=len(oblique),
    )
    evidence = [
        f"{metrics['floors']} kat · {metrics['walls']} duvar · {metrics['rooms']} oda · "
        f"{metrics['openings']} açıklık"
    ]
    evidence += [n for n in bare.get("notes", []) if isinstance(n, str)][:8]
    source = None
    if compare:
        subject = bare if against is None else against
        source, error = _call(assess, raw, copy.deepcopy(subject), limit=limit)
        if source is None:
            reasons.append("Kaynak çizim karşılaştırılamadı. " + error)
        else:
            metrics["sourceScore"] = source["score"]
            what = "temel yerleşim" if against is not None else "okunan plan"
            evidence.append(f"Kaynak karşılaştırma puanı ({what}) {source['score']}/100")
            structural = source["metrics"].get("structural")
            if isinstance(structural, list):
                reasons += [
                    "Kaynak çizim · " + s.strip()
                    for s in structural
                    if isinstance(s, str) and s.strip()
                ]
    if trust is not None:
        # Role evidence: what the trace read versus what the layout guessed.
        reasons += trust["reasons"]
        issues += trust["notes"]
        metrics.update(
            confirmedRoles=len(trust["confirmed"]),
            inferredRoles=len(trust["inferred"]),
            conflictingRoles=len(trust["conflicts"]),
            openRooms=len(trust["open"]),
            inferredBedrooms=trust["bedrooms"]["inferred"],
            bedrooms=trust["bedrooms"]["total"],
            uncertainShare=trust["share"],
        )
        if trust["status"] != "confirmed":
            evidence.append(
                f"Oda işlevi kanıtı: {len(trust['confirmed'])} doğrulandı · "
                f"{len(trust['inferred'])} tahmin · {len(trust['conflicts'])} çelişki · "
                f"{len(trust['open'])} belirsiz büyük oda"
            )
            if source is not None:
                evidence.append("Kaynak puanı tahmini oda işlevlerine göre hesaplandı.")
    detail = reasons[0] if reasons else "Duvar, oda ve açıklıklar okundu."
    step = _step("architect", "review" if reasons else "done", detail, evidence, (), metrics)
    return step, _unique(reasons), _unique(issues), source


def _envelope(entry):
    """Return (plan, title, notes) for a designer entry.

    ``interior_agent.proposals`` returns envelopes ``{plan, id, title, summary, rooms,
    review, ...}``; plain plans are accepted too. Only the plan, the short title and
    the agent's own review notes are used. Summaries are not repeated because
    corrections may change what a proposal contains.
    """
    if not isinstance(entry, dict):
        return None, "", []
    if not isinstance(entry.get("plan"), dict):
        return entry, "", []
    title = entry.get("title")
    title = " ".join(title.split())[:80] if isinstance(title, str) else ""
    notes = entry.get("review")
    notes = notes if isinstance(notes, list) else []
    return (
        entry["plan"],
        title,
        _unique(n.strip()[:300] for n in notes if isinstance(n, str) and n.strip()),
    )


def _own(c):
    """Blocking reasons a candidate carries itself: the critic asked for review."""
    if not c["review"]:
        return []
    return [f"{c['label']} · {i}" for i in c["critic"]] or [
        f"{c['label']} · Eleştirmen inceleme istedi."
    ]


def _warnings(c, known=()):
    """Non-blocking notes of a candidate: designer notes, checks and critic remarks."""
    lines = [w for w in c.get("warnings", []) if w not in known] + list(c.get("issues", []))
    if not c.get("review"):
        lines += c.get("critic", [])
    return [f"{c['label']} · {line}" for line in lines]


def _public(candidate):
    return {k: v for k, v in candidate.items() if k != "plan"}


def direct(
    raw, bare, baseline, *, assess=_AUTO, proposals=_AUTO, clock=time.monotonic, seconds=SECONDS
):
    """Run the pipeline. Return (report, plans).

    ``plans`` maps the ids of safe variants (the baseline and scored proposals) to plan
    copies. ``report["order"]`` lists the same ids, the recommendation first.
    """
    start = clock()
    if assess is _AUTO:
        assess = partner("art_critic", "assess")
    if proposals is _AUTO:
        proposals = partner("interior_agent", "proposals")
    validate(bare)
    validate(baseline)
    bare, baseline = copy.deepcopy(bare), copy.deepcopy(baseline)
    used = dict(proposals=0, assessments=0, corrections=0)
    steps, failures, context = [], [], []

    def left():
        return seconds - (clock() - start)

    def late():
        return left() < 0

    # 1. Architect: what was read and what must be reviewed regardless of furniture.
    # The drawing is compared with the furnished baseline, not the bare trace.
    # Room roles are checked against the trace so a guessed role never reads as ready.
    trust = confidence(bare, baseline)
    budget = left()
    step, arch, issues, source = architect(
        bare, raw, assess, against=baseline, limit=budget if budget > 0 else 0, trust=trust
    )
    used["assessments"] += assess is not None and budget > 0
    steps.append(step)
    context += issues

    # 2. Interior designer: up to PROPOSALS complete alternatives.
    base_findings, base_issue, base_metrics = survey(baseline)
    base_walk = base_metrics["route"]["walk"] and base_issue is None
    base = dict(
        id=BASELINE,
        label="Temel yerleşim",
        title="Temel yerleşim",
        origin="autolayout",
        status="eligible",
        issues=base_findings,
        warnings=[],
        corrections=[],
        metrics=base_metrics,
        score=None,
        review=None,
        critic=[],
        plan=baseline,
    )
    if source is not None:
        base.update(score=source["score"], review=source["review"], critic=source["issues"])
    candidates = [base]
    if proposals is None:
        failures.append("İç mimar modülü bulunamadı. Yalnızca temel yerleşim değerlendirildi.")
        steps.append(_step("designer", "error", "İç mimar modülü bulunamadı."))
    elif late():
        failures.append("Süre bütçesi doldu. İç mimar önerisi istenmedi.")
        steps.append(_step("designer", "skipped", "Süre bütçesi doldu. Öneri istenmedi."))
    else:
        try:
            offered = _timed(proposals, (copy.deepcopy(bare), copy.deepcopy(baseline)), left())
            if not isinstance(offered, list):
                raise TypeError("liste bekleniyordu")
        except Exception as exc:  # partner failure or timeout keeps the baseline, visibly
            message = "İç mimar önerisi alınamadı: " + (str(exc)[:160] or type(exc).__name__)
            failures.append(message)
            steps.append(_step("designer", "error", message))
        else:
            extra = max(0, len(offered) - PROPOSALS)
            changes, invalid, titles = [], 0, set()
            for entry in offered[:PROPOSALS]:
                used["proposals"] += 1
                n = used["proposals"]
                plan, title, notes = _envelope(entry)
                if plan is None:
                    invalid += 1
                    changes.append(f"Öneri {n} geçersiz biçimde.")
                    continue
                if any(plan == c["plan"] for c in candidates):
                    changes.append(f"Öneri {n} mevcut bir yerleşimle aynı.")
                    continue
                label = title if title and title not in titles else f"İç mimar önerisi {n}"
                titles.add(label)
                changes.append(f"Öneri {n} alındı: {label}.")
                candidates.append(
                    dict(
                        id=f"oneri-{n}",
                        label=label,
                        title=title,
                        origin="interior",
                        status="eligible",
                        issues=[],
                        warnings=notes,
                        corrections=[],
                        metrics={},
                        score=None,
                        review=None,
                        critic=[],
                        plan=copy.deepcopy(plan),
                    )
                )
            if invalid:
                failures.append(f"İç mimar {invalid} geçersiz öneri döndürdü.")
            names = [c["label"] for c in candidates[1:]]
            detail = (
                f"{len(names)} alternatif yerleşim: " + ", ".join(names) + "."
                if names
                else "Temel yerleşimden farklı güvenli bir öneri gelmedi."
            )
            if extra:
                detail += f" Bütçe nedeniyle {extra} öneri incelenmedi."
            metrics = dict(offered=len(offered))
            status = "review" if invalid else "done"
            steps.append(_step("designer", status, detail, changes=changes, metrics=metrics))

    # 3. Safety checks and one bounded correction round for each proposal.
    corrected = []
    for c in candidates[1:]:
        found, structural, metrics = check(c["plan"], baseline, base_walk)
        # CORRECTIONS rounds per proposal: this single pass is the whole budget.
        if found and not structural and CORRECTIONS:
            used["corrections"] += 1
            fixed, changes = correct(c["plan"], baseline, base_walk)
            again, structural, metrics = check(fixed, baseline, base_walk)
            c["corrections"] = changes
            corrected += [f"{c['label']} · {line}" for line in changes]
            if any(fixed == o["plan"] for o in candidates if o is not c):
                same = "Düzeltme sonrası mevcut bir adayla aynı."
                c.update(status="rejected", issues=found + [same], metrics=metrics)
                continue
            c["plan"], found = fixed, again
        c["metrics"] = metrics
        if found:
            c.update(status="rejected", issues=found)
    if len(candidates) > 1:
        steps.append(
            _step(
                "correction",
                "done" if corrected else "skipped",
                f"{len(corrected)} düzeltme uygulandı." if corrected else "Düzeltme gerekmedi.",
                changes=corrected,
                metrics=dict(rounds=used["corrections"], perProposal=CORRECTIONS),
            )
        )

    # 4. Route director: walkability evidence only.
    lines = []
    for c in candidates:
        r = c["metrics"].get("route")
        if r is None:
            continue
        if not r["tour"]:
            lines.append(f"{c['label']} · Rota yok.")
        else:
            state = "geçerli" if r["valid"] else "geçersiz"
            lines.append(f"{c['label']} · {r['points']} nokta · rota {state}")
    steps.append(
        _step(
            "route",
            "done" if base_issue is None else "review",
            "Rota yürünebilirliği denetlendi. Bu görsel onay değildir.",
            evidence=lines,
        )
    )

    # 5. Critic: compare safe proposals with the source drawing. The baseline was
    # compared by the architect step; that result is reused, not requested twice.
    notes = []
    if base["score"] is not None:
        flag = " · inceleme" if base["review"] else ""
        notes.append(f"{base['label']} · {base['score']}/100{flag}")
    elif assess is None:
        notes.append("Eleştirmen yok. Adaylar puanlanmadı.")
    for c in candidates[1:]:
        if c["status"] != "eligible" or assess is None:
            continue
        if used["assessments"] >= ASSESSMENTS or late():
            c["status"] = "skipped"
            line = f"{c['label']} · Bütçe doldu, puanlanmadı."
            notes.append(line)
            failures.append(line)
            continue
        used["assessments"] += 1
        critique, error = _call(assess, raw, copy.deepcopy(c["plan"]), limit=max(0.0, left()))
        if critique is None:
            notes.append(f"{c['label']} · {error}")
            failures.append(f"{c['label']} puanlanamadı. {error}")
            continue
        c.update(score=critique["score"], review=critique["review"], critic=critique["issues"])
        flag = " · inceleme" if critique["review"] else ""
        notes.append(f"{c['label']} · {critique['score']}/100{flag}")
    scored = [c for c in candidates if c["score"] is not None]
    compared = f"{len(scored)} aday kaynak çizimle karşılaştırıldı (sezgisel puan)."
    steps.append(
        _step(
            "critic",
            "done" if scored else "error" if assess else "skipped",
            compared if scored else "Adaylar puanlanamadı.",
            evidence=notes,
            metrics=dict(assessments=used["assessments"], budget=ASSESSMENTS),
        )
    )

    # 6. Director: deterministic recommendation with a margin; the baseline wins ties.
    chosen = base
    for c in candidates[1:]:
        if c["status"] == "eligible" and better(base, c) and (chosen is base or better(chosen, c)):
            chosen = c
    chosen["status"] = "selected"
    for c in candidates:
        c["reasons"] = _own(c)
    allowed = [
        c
        for c in candidates
        if c["status"] in ("eligible", "selected") and (c is base or c["score"] is not None)
    ]
    order = sorted(
        allowed,
        key=lambda c: (
            c is not chosen,
            c["score"] is None,
            c["review"] is True,
            -(c["score"] or 0),
        ),
    )
    for c in candidates[1:]:
        if c["status"] == "rejected":
            context.append(f"{c['label']} reddedildi: " + "; ".join(c["issues"][:3]))
    common = _unique(arch + failures)
    reasons = _unique(common + chosen["reasons"])
    issues = _unique(i for i in context + _warnings(chosen, common) if i not in reasons)
    if chosen is not base:
        summary = (
            f"{chosen['label']} öneriliyor: kaynak karşılaştırma puanı "
            f"{base['score']} → {chosen['score']}. Plan yalnızca onayınla değişir."
        )
    elif base["score"] is None and len(candidates) > 1:
        summary = "Karşılaştırma kanıtı yok. Otomatik öneri temel yerleşim."
    else:
        summary = "Otomatik öneri temel yerleşim: daha iyi bir yerleşim bulunamadı."
    if trust["blocking"]:
        summary += (
            " Oda işlevleri çoğunlukla tahmin; puanlar bu tahminlere dayanır. "
            "Atamaları elle doğrulamadan hiçbir sürüm hazır değildir."
        )
    steps.append(
        _step(
            "director",
            "review" if reasons else "done",
            summary,
            evidence=[f"İnceleme gerekli: {len(reasons)} neden"] if reasons else [],
            metrics=dict(selected=chosen["id"], candidates=len(candidates)),
        )
    )
    report = dict(
        version=1,
        status="review" if reasons else "ready",
        review=bool(reasons),
        reasons=reasons,
        issues=issues,
        common=common,
        context=_unique(context),
        selected=chosen["id"],
        changed=chosen is not base,
        summary=summary,
        steps=steps,
        candidates=[_public(c) for c in candidates],
        order=[c["id"] for c in order],
        source=source,
        confidence={k: v for k, v in trust.items() if k not in ("reasons", "notes")},
        visual=dict(status="pending", detail=VISUAL_PENDING),
        budget=dict(used, seconds=round(clock() - start, 2), limit=seconds),
    )
    plans = {c["id"]: c["plan"] for c in allowed}
    return report, plans


# Designer notes that only say nothing needed changing. interior_agent writes them as plain
# strings (no flag in the envelope), so the exact sentence endings are matched. Nobody can
# "fix" these, so they never block: they stay visible as notes.
_INFO_ENDINGS = (
    "daha iyi bir yerleşim bulunamadı, temel öneri korundu.",
    "elle eklenmiş eşyalar korundu, bu odaya öneri yapılmadı.",
)


def _informational(line):
    return isinstance(line, str) and line.rstrip().endswith(_INFO_ENDINGS)


def _layout_name(report, key):
    if key == BARE:
        return "Boş plan (eşyasız)"
    c = next((c for c in report.get("candidates", []) if c.get("id") == key), None)
    return c.get("label") if c and c.get("label") else "Temel yerleşim"


def _variant_summary(report, variant, selected):
    """Say which layout the preview really uses; the director's own pick is mentioned apart."""
    old = report.get("summary") or ""
    if variant == selected:
        return old
    tail = old[old.index(" Oda işlevleri") :] if " Oda işlevleri" in old else ""
    mine = _layout_name(report, variant)
    if selected == BASELINE:
        auto_part = "Otomatik öneri temel yerleşimdi."
    else:
        auto_part = f"Otomatik öneri: {_layout_name(report, selected)}."
    return f"Senin seçtiğin yerleşim uygulanıyor: {mine}. {auto_part}{tail}"


def for_variant(report, variant):
    """Copy of ``report`` for the variant actually previewed.

    The recommended variant keeps the director's reasons. Any other variant is gated
    by the shared reasons plus its own critic findings and warnings. The bare plan
    keeps only the shared (architecture and pipeline) reasons.
    """
    out = copy.deepcopy(report)
    selected = out.get("selected", BASELINE)
    variant = variant or BASELINE
    out.update(
        variant=variant,
        applied=variant not in (BASELINE, BARE),
        recommended=variant == selected,
    )
    out["summary"] = _variant_summary(out, variant, selected)
    if variant == selected or "common" not in out:
        return out
    reasons, issues = list(out["common"]), list(out.get("context", []))
    if variant == BARE:
        issues.append(BARE_NOTE)
    else:
        c = next((c for c in out.get("candidates", []) if c.get("id") == variant), None)
        if c is None:
            reasons.append("Önizlenen yerleşim raporda bulunamadı.")
        else:
            notes = _warnings(c, out["common"])
            reasons += c.get("reasons", []) + [n for n in notes if not _informational(n)]
            issues += [n for n in notes if _informational(n)]
    reasons = _unique(reasons)
    out.update(
        reasons=reasons,
        issues=_unique(i for i in issues if i not in reasons),
        review=bool(reasons),
        status="review" if reasons else "ready",
    )
    return out


def _static(steps, reasons, issues, summary):
    return dict(
        version=1,
        status="review" if reasons else "ready",
        review=bool(reasons),
        reasons=reasons,
        issues=issues,
        selected=BASELINE,
        changed=False,
        summary=summary,
        steps=steps,
        candidates=[],
        order=[BASELINE],
        source=None,
        visual=dict(status="pending", detail=VISUAL_PENDING),
        budget=dict(proposals=0, assessments=0, corrections=0, seconds=0, limit=SECONDS),
    )


def protected(plan, detail):
    """Report for user-approved plans: evidence only, no agent changes."""
    step, reasons, issues, _ = architect(plan, None, None, compare=False)
    final = _step("director", "review" if reasons else "done", detail)
    return _static([step, final], reasons, issues, detail)


def failed(error):
    """Visible report when the pipeline itself could not finish. Keeps the baseline."""
    reason = "Sanat yönetimi tamamlanamadı: " + (str(error)[:200] or type(error).__name__)
    return _static([_step("director", "error", reason)], [reason], [], "Otomatik öneri temel yerleşim.")


def review_draft(images, plan, *, review_frames=_AUTO):
    """Heuristic critic review of real draft frames. Never a final visual approval."""
    if review_frames is _AUTO:
        review_frames = partner("art_critic", "review_frames")
    if not images:
        critique, error = None, "İncelenecek taslak kare yok."
    else:
        critique, error = _call(review_frames, images, copy.deepcopy(plan))
    if critique is None:
        return dict(
            status="unavailable",
            score=None,
            issues=[error],
            review=True,
            metrics={},
            frames=len(images or []),
            detail="Taslak kareler otomatik denetlenemedi. Kareleri kendin kontrol et.",
        )
    passed = not critique["review"]
    return dict(
        critique,
        status="passed" if passed else "review",
        frames=len(images),
        detail=(
            f"Sezgisel denetim belirgin sorun bulmadı ({critique['score']}/100)."
            if passed
            else f"Taslak karelerde inceleme gerekli ({critique['score']}/100)."
        ),
    )
