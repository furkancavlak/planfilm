"""Sample the real camera track without saving a project or publishing an output."""

import base64
import math
import os
import subprocess
import tempfile
from pathlib import Path

from planfilm.building import showcase, staging
from planfilm.camera import cinematography, edit, showcase_camera, tour, walk
from planfilm.camera.walk import JOIN

from planfilm import film_style
from .contract import ROOT, require
from .brief import CLIPS, TOURS
from planfilm.engine import child_env, write

_FAILED = (KeyError, TypeError, ValueError, IndexError, ZeroDivisionError)


def _room(level, x, y):
    """First indoor room whose rectangle holds the plan point, or None."""
    for room in level.get("rooms", []):
        if room.get("kind") in cinematography.OUTDOOR:
            continue
        u, v, w, d = room["rect"]
        if u <= x <= u + w and v <= y <= v + d:
            return room
    return None


def _hug(level, x, y):
    """0..1 as the eye closes within 0.3 m of a wall face (jambs, wall interiors)."""
    gap = math.inf
    for x1, y1, x2, y2, t in level.get("walls", []):
        dx, dy = x2 - x1, y2 - y1
        size = dx * dx + dy * dy
        u = 0.0 if size < 1e-12 else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / size))
        gap = min(gap, math.hypot(x - x1 - u * dx, y - y1 - u * dy) - t / 2)
    return max(0.0, 0.3 - gap) / 0.3


def _sliver(level, eye, yaw, lens):
    """0..2: how much a wall within about 1.5 m fills the outer quarter of each side."""
    half = math.degrees(math.atan(cinematography.SENSOR / 2 / lens))
    cone = min(10.0, half / 3)
    narrow = cinematography.SENSOR / 2 / math.tan(math.radians(cone))
    total = 0.0
    for side in (-1, 1):
        depth = cinematography.assess(level, eye, yaw + side * (half - cone), narrow)["depth"]
        total += max(0.0, min(1.0, (0.47 - depth) / 0.17))
    return total


def _lonely_screen(level, room, eye, yaw, lens):
    """A television of this room near the middle of a frame that holds no lead piece."""
    half = math.degrees(math.atan(cinematography.SENSOR / 2 / lens))
    for item in level.get("items", []):
        if item.get("kind") != "tv":
            continue
        a, b, w, d = item["rect"]
        cx, cy = a + w / 2, b + d / 2
        if room is not None:
            u, v, rw, rd = room["rect"]
            if not (u <= cx <= u + rw and v <= cy <= v + rd):
                continue
        if not 0.3 < math.hypot(cx - eye[0], cy - eye[1]) <= 6:
            continue
        rel = math.remainder(cinematography.bearing(eye, (cx, cy)) - yaw, 360)
        if abs(rel) <= 0.6 * half:
            return True
    return False


def _toward(level, index, eye):
    """Cosine between the lead piece's front and the direction to the eye, 0 if unknown."""
    item = level["items"][index]
    turn = item.get("rotation", 0)
    if type(turn) not in (int, float) or not math.isfinite(turn) or turn != round(turn):
        return 0.0
    front = cinematography.FRONTS.get(round(turn) % 360)
    a, b, w, d = item["rect"]
    dx, dy = eye[0] - (a + w / 2), eye[1] - (b + d / 2)
    r = math.hypot(dx, dy)
    if front is None or r < 1e-6:
        return 0.0
    return (dx * front[0] + dy * front[1]) / r


def _composition(level, eye, yaw, lens):
    """Score one real pose as a room photograph, from the eye's room or the room ahead."""
    x, y, _ = eye
    here = _room(level, x, y)
    ahead = _room(
        level, x + 2.5 * math.sin(math.radians(yaw)), y - 2.5 * math.cos(math.radians(yaw))
    )
    rooms = [here] if here is not None else []
    if ahead is not None and ahead is not here:
        rooms.append(ahead)
    best = None
    for room in rooms or [None]:
        m = cinematography.assess(level, eye, yaw, lens, room)
        value = m["score"] + 0.3 * m["glazing"] - m["screen"] - 0.8 * m["clipping"]
        # The lead counts again: a whole sofa or bed facing the lens, cut ones cost twice.
        value += m["lead"]
        if m["lead"] > 0:
            index = cinematography.lead_item(level, room)
            if index is not None:
                value += 0.5 * _toward(level, index, eye)
        elif _lonely_screen(level, room, eye, yaw, lens):
            value -= 0.8
        best = value if best is None else max(best, value)
    return best - (0.8 if here is None else 0.0)


def _interior_frame(plan, end):
    """Choose a real walk frame composed like a room photograph.

    Candidates keep the bounded sample of the walk. Each is ranked by the
    shared cinematography metrics: a whole, front-facing lead piece, daylight,
    depth and balance, against blank walls, near wall slivers at the frame
    edges, a lone television, clipped furnishings and eyes hugging a wall.
    """
    middle = round(JOIN + 0.55 * (end - JOIN))
    if not plan or not plan.get("floors"):
        return middle
    # Include the original sample and the final directed shot in a bounded search.
    step = max(1, (end - JOIN) // 36)
    frames = {*range(JOIN + step, end, step), middle, end}
    ranked = []
    for frame, pose in enumerate(walk.poses(plan), 1):
        if frame > end:
            break
        if frame not in frames:
            continue
        x, y, z = pose.eye
        for level in plan["floors"]:
            if z < level["height"]:
                break
            z -= level["height"]
        if z < 0.3 or z > level["height"] - 0.3:
            continue
        eye = (x, y, z)
        try:
            value = _composition(level, eye, pose.yaw, pose.lens)
            value -= 1.5 * _hug(level, x, y)
        except _FAILED:
            continue
        value -= 0.08 * max(0.0, abs(pose.pitch) - 12)
        if frame == end:
            value += 0.3  # The directed final view, when it composes as well.
        ranked.append((value, frame, level, eye, pose))
    if not ranked:
        return middle

    def rank(value, frame):
        return (round(value, 3), -abs(middle - frame), -frame)

    ranked.sort(key=lambda r: rank(r[0], r[1]), reverse=True)
    best, highest = middle, None
    for value, frame, level, eye, pose in ranked:
        # Edge penalties only lower a value, so later candidates cannot win.
        if highest is not None and rank(value, frame) <= highest:
            break
        try:
            value -= 1.5 * _sliver(level, eye, pose.yaw, pose.lens)
        except _FAILED:
            continue
        key = rank(value, frame)
        if highest is None or key > highest:
            best, highest = frame, key
    return best


# Sample frames as (shot, frames after that shot's first frame). Read against the film's
# own timeline, so a longer staged opening moves them with the shots: today they are
# walk 155 and 362, showcase 92, 332 and 530. The showcase's first frame moves to the
# furnished build (see staging.furnished_frame) when the plan has furniture to show.
_WALK_SAMPLES = (("Çatı", 10), ("Yaklaşma", 73))
_SHOWCASE_SAMPLES = (("structure", 43), ("approach", 43), ("living", 49))


def _shot_frames(rows, key, picks):
    """``start + offset`` of each named shot, kept inside the shot; None if one is missing."""
    shots = {row.get(key): row for row in rows if row.get("object") == "shot"}
    if not all(name in shots for name, _ in picks):
        return None
    return [min(shots[n]["start"] + offset, shots[n]["end"]) for n, offset in picks]


def _timeline(module, plan):
    try:
        return module.events(plan) if plan else None
    except (KeyError, TypeError, ValueError, IndexError):
        return None


ABOVE = 0.8  # Metres the eye must stand over the wall tops to see into open rooms.
STEEP = math.radians(70)  # Widest angle from straight down that still looks into them.


def _from_above(plan):
    """``frame -> bool``: the film's camera stands over the walls, looking down into them.

    The classic crane hovers high over the house during the build; the staged opening
    follows the facade at about two metres, outside, where furnished rooms are hidden
    behind the walls however many pieces have arrived.
    """
    height = sum(level["height"] for level in plan["floors"])
    shots = list(showcase_camera.camera_path(plan, tour.validate_tour(plan), height, living=True))
    return lambda frame: (
        shots[frame - 1].eye[2] >= height + ABOVE and shots[frame - 1].pitch <= STEEP
    )


def _furnished(plan):
    """First frame that shows the most furniture, from a camera that can see it, or None."""
    try:
        frame = staging.furnished_frame(plan) if plan else None
        if frame is None:
            return None
        above = _from_above(plan)
        if above(frame):
            return frame
        seen = staging.arrivals(plan)
        best = None
        for t in range(showcase.PLAN_END + 1, showcase.ROOF_END - 5):
            if above(t):
                count = sum(a <= t < b for a, b in seen.values())
                if count and (best is None or count > best[0]):
                    best = (count, t)
        return best[1] if best else None
    except _FAILED:
        return None


_FURNISHED_INSIDE = 456  # Showcase frame inside the living room, mid placement.


def _has_furniture(plan):
    try:
        return bool(staging.arrivals(plan))
    except _FAILED:
        return False


def samples(settings, plan=None):
    kind = settings["kind"]
    end = settings["frames"]
    if kind == "walk":
        rows = _timeline(walk, plan)
        found = _shot_frames(rows, "label", _WALK_SAMPLES) if rows else None
        return (found or [155, 362]) + [_interior_frame(plan, end)]
    if kind == "edit":
        # The middle of a build setup, of the first room and of the closing view.
        try:
            cuts = edit.setups(plan) if plan else None
        except _FAILED:
            cuts = None
        if cuts:
            middles = edit.middles(cuts)
            build = [m for s, m in zip(cuts, middles) if s.subject == "build"]
            rooms = [m for s, m in zip(cuts, middles) if s.subject == "room"]
            if film_style.enabled(plan):
                # A styled film is judged on its light too: the front, two rooms and the closing.
                front = [m for s, m in zip(cuts, middles) if s.subject == "exterior"][:1]
                return sorted({*build[len(build) // 2 : len(build) // 2 + 1], *front, *rooms[:2], middles[-1]})
            picks = [build[len(build) // 2] if build else middles[0],
                     rooms[0] if rooms else middles[len(middles) // 2], middles[-1]]
            return sorted(set(picks))
    if kind == "showcase":
        rows = _timeline(showcase, plan)
        found = _shot_frames(rows, "name", _SHOWCASE_SAMPLES) if rows else None
        found = found or [92, 332, 530]
        # The first frame is the build as the user checks it: walls up, rooms furnished
        # and still open to the sky. A bare walls-rising frame cannot show furniture.
        furnished = _furnished(plan)
        if furnished and rows:
            # A retimed opening moves the roof; the furnished build moves with it.
            roof = next((r["start"] for r in rows if r.get("name") == "roof"), None)
            furnished += 0 if roof is None else roof - (showcase.FLOORS_END + 1)
        if furnished:
            return [furnished, *found[1:]]
        if plan and _has_furniture(plan):
            # No camera frame of this opening looks into the open rooms (the staged
            # opening stays outside and low): check the furnished rooms from inside,
            # where the sofa and table have just been placed.
            placed = _shot_frames(rows, "name", (("placement", 23),)) if rows else None
            return [placed[0] if placed else _FURNISHED_INSIDE, *found[1:]]
        return found
    if end:
        return [round(end * f) for f in (0.17, 0.52, 0.86)]
    return []


def _stands(cuts, frame):
    setup = edit.locate(cuts, frame)[0]
    return "exterior" if setup.outside else None if setup.subject == "plan" else "interior"


def render(exe, root, result):
    settings = result["settings"]
    kind = settings["kind"]
    if kind == "edit":
        # The frames of the film itself: a set that lays whole rooms does it here too.
        result = dict(result, plan=film_style.dress(result["plan"]))
    frames = samples(settings, result["plan"])
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        folder = Path(tmp)
        source = folder / "plan.json"
        target = folder / "draft.png"
        write(source, result["plan"])
        script = "blend_tour.py" if kind in TOURS else "blender_scene.py"
        args = [
            str(exe),
            "--background",
            "--quiet",
            "--factory-startup",
            "--disable-autoexec",
            "--python-exit-code",
            "1",
            "--python",
            str(ROOT / "planfilm" / script),
            "--",
            "--plan",
            str(source),
            "--out",
            str(target),
            "--width",
            "768",
            "--samples",
            "5",
        ]
        if kind in TOURS:
            if kind != "tour":
                args.append("--" + kind)
        else:
            args.extend(["--view", settings["view"], "--floor", str(settings["floor"])])
            if settings["quality"] == "cinema":
                args.append("--cinema")
            if kind in CLIPS:
                args.extend(["--motion", str(target.with_suffix(".mp4"))])
                if kind == "assembly":
                    args.append("--assembly")
        if frames:
            args.extend(["--frames", ",".join(map(str, frames))])
        try:
            proc = subprocess.run(
                args,
                cwd=tmp,
                timeout=300,
                env=child_env(),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.STDOUT,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Taslak kareler 5 dakikada hazırlanamadı.") from exc
        require(proc.returncode == 0, "Blender taslak kareleri oluşturamadı.")
        images = []
        cuts = edit.setups(result["plan"]) if kind == "edit" else []
        if cuts and film_style.enabled(result["plan"]):
            from planfilm import grading

            for n in frames:
                file = target.with_suffix(f".{n:03}.png")
                if file.is_file():
                    setup, i = edit.locate(cuts, n)
                    os.replace(grading.grade_file(file, setup.subject, i), file)
        for n in frames or [None]:
            file = target if n is None else target.with_suffix(f".{n:03}.png")
            require(file.is_file() and file.stat().st_size > 100, "Taslak kare eksik.")
            images.append(
                dict(
                    frame=n,
                    # The film knows where its camera stands; other frames are judged by eye.
                    shot=_stands(cuts, n) if cuts and n else None,
                    src="data:image/png;base64,"
                    + base64.b64encode(file.read_bytes()).decode("ascii"),
                )
            )
        return {"images": images}
