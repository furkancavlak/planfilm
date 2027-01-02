"""Optional staged opening for the plan-to-house films (showcase, explore, walk).

A plan opts in with the top-level key ``"opening": "staged"``. The paper then shows a
coloured presentation plan, and the house is built the way a site builds it: bricks fly
from their pallets and lie down course by course, a grey plaster coat climbs the walls, the rooms are
painted, the floors are laid, the joinery goes in, the furniture arrives and the roof
closes; the facade is painted last, as the camera comes down to the garden. Everything
happens inside the existing build window (frames 49 to 232), so the film length and
every camera key stay as they are.

``"opening": "classic"`` or no key keeps the original opening frame for frame.

Pure standard library. Blender imports this file by path, so the storyboard import
falls back to a plain import outside the package.
"""

import math

from .showcase import FLOORS_END, PLAN_END, ROOF_END, floor_end, walls_end

KEY = "opening"
CHOICES = {
    "classic": "Çizgi plan, duvarlar tek seferde yükselir.",
    "staged": "Renkli sunum planı; tuğla, sıva, boya, döşeme, doğrama, mobilya, çatı.",
}
# One masonry course in metres: a 39 x 19 cm block with its mortar joint.
COURSE = 0.2
BLOCK = 0.4
JOINT = 0.015
# Where the edited film cuts to its next view of the build. Pallets come and go there, unseen.
VIEWS = (62, 86, 122, 146, 190)


CAMERAS = ("auto", "corner", "entrance", "facade", "overhead")
SEED_LIMIT = 2**31 - 1


def settings(plan):
    """``{"build", "camera", "seed"}`` from the plan's ``opening`` value.

    ``"staged"`` and ``"classic"`` are the short forms. The object form
    ``{"build": "staged", "camera": "corner", "seed": 7}`` picks the camera sequence
    (``auto`` derives it from the plan) and an optional seed; ``build`` defaults to
    staged there. Unknown object keys are ignored. Raises ValueError when invalid.
    """
    value = (plan or {}).get(KEY)
    if value is None or isinstance(value, str):
        return {"build": clean(value), "camera": "auto", "seed": None}
    if not isinstance(value, dict):
        raise ValueError("Açılış seçimi classic, staged veya bir nesne olmalı.")
    build = value.get("build", "staged")
    if not isinstance(build, str) or build not in CHOICES:
        raise ValueError("Açılış seçimi classic veya staged olmalı.")
    camera = value.get("camera", "auto")
    if not isinstance(camera, str) or camera not in CAMERAS:
        raise ValueError("Açılış kamerası auto, corner, entrance, facade veya overhead olmalı.")
    seed = value.get("seed")
    if seed is not None and (type(seed) is not int or not 0 <= seed <= SEED_LIMIT):
        raise ValueError("Açılış tohumu 0 ile 2147483647 arasında bir tam sayı olmalı.")
    if build == "classic" and ("camera" in value or seed is not None):
        raise ValueError("Kamera ve tohum yalnız staged açılışta seçilebilir.")
    return {"build": build, "camera": camera, "seed": seed}


def clean(value):
    """Return the opening id of a short form. ``None`` means the classic opening."""
    if value is None:
        return "classic"
    if not isinstance(value, str) or value not in CHOICES:
        raise ValueError("Açılış seçimi classic veya staged olmalı.")
    return value


def enabled(plan):
    return settings(plan)["build"] == "staged"


def ease(t, start, end):
    u = max(0.0, min(1.0, (t - start) / (end - start)))
    return u * u * (3 - 2 * u)


def when(share, start, end):
    """The moment ``ease`` reaches ``share``, between two frames as well."""
    share = max(0.0, min(1.0, share))
    return start + (end - start) * (0.5 - math.sin(math.asin(1 - 2 * share) / 3))


def timeline(count):
    """Frame windows of every stage for a house with ``count`` storeys.

    Storey ``i`` keeps its original window ``start``..``end``; its masonry rises in
    the first half. Plaster, paint, joinery and facade run once for the whole house
    after the top storey's masonry, each one long enough to be read on screen.
    """
    if type(count) is not int or count < 1:
        raise ValueError("Kat sayısı en az 1 olmalı.")
    levels = []
    for i in range(count):
        start = floor_end(i - 1, count) + 1
        end = floor_end(i, count)
        # A lower storey takes longer: its slab is laid as soon as the last course lies.
        share = 0.65 if count == 1 else 0.45 if i == count - 1 else 0.66
        levels.append({"start": start, "bricks": start + round(share * (end - start)), "end": end})
    # On tall houses the plaster starts climbing from the ground while the top
    # storey is still being laid, so the facade is dressed before the roof closes.
    # The courses rise slowly, through the camera's whole descent to the walls.
    masonry = min(levels[-1]["bricks"], ROOF_END - 80)
    # Bare masonry holds for over half a second, seen from beside the walls, before
    # the plaster starts climbing.
    plaster = (masonry + 14, masonry + 40)
    paint = (plaster[1] - 6, plaster[1] + 20)
    boards = (paint[0] + 4, paint[0] + 24)
    joinery = (plaster[1] + 2, plaster[1] + 18)
    facade = (paint[1] - 4, paint[1] + 12)
    return {
        "plan": (1, PLAN_END),
        "levels": levels,
        "plaster": plaster,
        "paint": paint,
        "boards": boards,
        "joinery": joinery,
        "facade": facade,
        # Ground furniture lands ahead of the roof edge, which closes by ROOF_END - 6.
        "furniture": (joinery[0], ROOF_END - 6),
        "roof": (FLOORS_END + 1, ROOF_END - 6),
        # Outside faces keep their grey render until the roof is on, then the
        # facade is rolled white while the camera comes down to the garden.
        # Done before the garden has grown in, so no grey end is left beside it.
        "facade_paint": (ROOF_END - 2, ROOF_END + 22),
        # The coloured plan stays on the slab while the masonry grows out of its poché.
        "plan_fade": plan_fade(levels[0]),
        "labels_fade": (PLAN_END + 1, PLAN_END + 10),
    }


def roof_flight(window):
    """Frames over which the pieces of the roof fly in, within the roof's ``window``.

    None leaves its stand while the film still shows the plaster from close by, where a
    rafter would cross the picture for the last moments before the view of the roof.
    """
    return max(window[0], VIEWS[3]), window[1]


def hung(turn, start, end, longest=11):
    """Frames over which one window is hung; ``turn`` (0..1) is its place in the row."""
    longest = min(longest, end - start)
    first = start + round(max(0.0, min(1.0, turn)) * (end - start - longest))
    return first, first + longest


def hang(share, out=1.1, high=3.4):
    """How far a window still is before its opening and above it; it comes down, then goes in."""
    down, into = max(0.0, 1 - share / 0.72), max(0.0, min(1.0, (share - 0.6) / 0.4))
    return out * (1 - into * into * (3 - 2 * into)), high * down * down


def shutter_leaves(width, height, room, jamb):
    """Side, width and number of folded leaves that fit beside each jamb."""
    if height < 0.5:
        return
    for side, free in zip((-1, 1), room):
        for count in range(1, 4):
            leaf = width / 2 / count
            if leaf + jamb + 0.08 <= free:
                if leaf >= 0.22:
                    yield side, leaf, count
                break


def shutter_keys(clock, number, total, side):
    """(frame, hidden, lift, turn) relative to the finished leaf, in metres and radians."""
    first = max(clock["levels"][-1]["bricks"], clock["joinery"][1]) + 1
    # Spread a long row over the available frames, keeping both sides together.
    start = first + number * min(2, (ROOF_END - 13 - first) / max(1, total - 1))
    shut = side * math.radians(170)
    return ((start - 1, True, 0.42, shut), (start, False, 0.42, shut),
            (start + 3, False, 0, shut), (start + 9, False, 0, 0),
            (start + 10.5, False, 0, side * math.radians(3)), (start + 12, False, 0, 0))


def deliveries(levels):
    """``[(from, to)]`` for the brick pallets of every storey, whole views where they fit.

    Nothing stands on the drawing: the first ones are there when the view leaves the plan.
    Only a tower, whose ground floor stands by then, starts earlier."""
    found, free = [], min(VIEWS[0], levels[0]["bricks"] - 5)
    for level in levels:
        start = max(free, max((v for v in VIEWS if v <= level["start"]), default=0))
        after = min((v for v in VIEWS if v > level["bricks"]), default=level["bricks"] + 4)
        following = [other["start"] for other in levels if other["start"] > level["start"]]
        end = after if not following or after <= following[0] else level["bricks"] + 4
        found.append((start, end))
        free = end
    return found


def plan_fade(ground):
    """Frames over which the coloured plan leaves the slab.

    It is gone before the walls reach window sill height (about 0.9 m of a 3 m storey,
    a third of the rise on the eased clock). A window opening then looks onto a bare
    screed floor, not onto a translucent plan sheet that reads as a pane of glass
    hanging in the hole.
    """
    start, bricks = ground["start"], ground["bricks"]
    end = start + round(0.33 * (bricks - start))
    a = PLAN_END + 8
    # Never bare before the view leaves the plan, but for a tower, whose first walls stand by then.
    return (a, max(a + 4, min(VIEWS[0] + 2, bricks - 2), min(end, bricks - 2)))


STOREY_REVEAL = 97  # Ground furniture of a house with an upper storey, as before.


def furnished(count):
    """First frame of the furniture of a staged house with storeys: the roof is on.

    Its rooms cannot be seen from above, so nothing may stand in them while the walls seen
    through the windows are still bare."""
    return timeline(count)["roof"][1] + 4


def reveal(plan):
    """First frame the ground-floor furniture shows, for the classic and storey cases.

    A single-storey house shows its furniture once its walls stand, so the rooms
    stand furnished under the open sky while the roof closes (it used to appear a
    frame after the roof had closed, which hid every piece). With an upper storey the
    slab covers the ground floor, so the old frame is kept. The staged opening of a
    single-storey house lowers each piece by itself, see ``arrivals``.
    """
    return STOREY_REVEAL if len(plan["floors"]) > 1 else walls_end(0, 1) + 1


def _roof_edge(level_rooms):
    """Callable ``frame -> y`` of the rear-to-front roof edge, as the build draws it."""
    cells = [r for r in level_rooms if r["kind"] != "terrace"] or level_rooms
    rear = min(r["rect"][1] for r in cells)
    front = max(r["rect"][1] + r["rect"][3] for r in cells)
    start, end = FLOORS_END + 1, ROOF_END - 6
    return lambda t: rear + (front - rear) * ease(t, start, end), end


def _covered(edge, last, y):
    """First frame the roof edge has passed plan depth ``y``."""
    return next((t for t in range(FLOORS_END + 1, last + 1) if edge(t) >= y), last)


def arrivals(plan):
    """``{item index: (first frame seen, first frame covered by the roof or slab)}``.

    Ground pieces of a single-storey house under a roof that closes front to back. A
    house with an upper storey is covered by its slab as the ground furniture shows,
    so its list is the top storey's pieces, which appear once its walls stand.
    """
    levels = plan["floors"]
    top = len(levels) - 1
    level = levels[top]
    edge, last = _roof_edge(level["rooms"])
    first, final = timeline(len(levels))["furniture"]
    seen = {}
    for i, item in enumerate(level.get("items", [])):
        if item["kind"] == "rug":
            continue
        y = item["rect"][1] + item["rect"][3] / 2
        covered = _covered(edge, last, y)
        if top:
            start = furnished(len(levels)) if enabled(plan) else floor_end(top, len(levels))
        elif enabled(plan) and len(levels) > 1:
            start = furnished(len(levels))
        elif enabled(plan):
            # blend_showcase_room._arrive: lowered 14 frames ahead of the roof edge.
            start = max(first, min(final - 10, covered - 14) + i % 3)
        else:
            start = reveal(plan)
        seen[i] = (start, covered)
    return seen


def furnished_frame(plan):
    """Frame of the build with most furniture visible from above, or None.

    A piece counts while it has arrived and the roof edge has not yet reached it. Of
    the frames sharing the highest count the first is returned: pitched roofs lay whole
    slopes at once, so the earliest frame is the one with the most open sky. A different
    plan, storey count or opening moves it with the real timeline.
    """
    try:
        seen = arrivals(plan)
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    if not seen:
        return None
    frames = range(PLAN_END + 1, ROOF_END - 5)
    counts = [sum(a <= t < b for a, b in seen.values()) for t in frames]
    best = max(counts)
    if best == 0:
        return None
    peak = [t for t, n in zip(frames, counts) if n == best]
    return peak[0]


def board_frame(y, window, rear, front, cover=None):
    """Frame a floor board at plan depth ``y`` is laid, rear to front.

    ``cover`` is the frame the slab or roof above reaches the same depth; the
    board is laid at least eight frames earlier so that it is seen.
    """
    a, b = window
    depth = max(front - rear, 0.001)
    s = max(0.0, min(1.0, (y - rear) / depth))
    frame = round(a + (b - a) * s)
    if cover is not None:
        frame = min(frame, cover - 8)
    return max(PLAN_END + 2, frame)
