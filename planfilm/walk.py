"""One uninterrupted camera from the blueprint to a directed, metre-based walk."""

import math
from typing import NamedTuple

if __package__:
    from . import showcase_camera, tour
else:
    import showcase_camera
    import tour


class Pose(NamedTuple):
    eye: tuple
    yaw: float
    pitch: float
    lens: float
    focus: float
    exposure: float
    west: float


# Reference time on the original camera path. Decelerate before crossing the threshold.
ARRIVAL = (
    (288, 288),
    (330, 321),
    (380, 355),
    (422, 371),
    (468, 384),
    (510, 396),
    (548, 409),
    (588, 425),
    (627, 440),
    (660, 458),
    (684, 529),
)
JOIN = ARRIVAL[-1][0]


def _slope(d, e, h, k):
    if d * e <= 0:
        return 0.0
    return 3 * (h + k) / ((2 * k + h) / d + (k + 2 * h) / e)


def _curve(points):
    """Shape-preserving Hermite curves with continuous velocity and no corner overshoot."""
    times = [p[0] for p in points]
    gaps = [v - u for u, v in zip(times, times[1:])]
    controls = []
    for column in zip(*(p[1] for p in points)):
        rates = [(b - a) / dt for a, b, dt in zip(column, column[1:], gaps)]
        tangent = (
            [0.0]
            + [_slope(rates[i - 1], rates[i], gaps[i - 1], gaps[i]) for i in range(1, len(gaps))]
            + [0.0]
        )
        controls.append((column, tangent))

    def sample(frame):
        i = next((j for j, t in enumerate(times[1:]) if frame <= t), len(gaps) - 1)
        h = gaps[i]
        u = max(0.0, min(1.0, (frame - times[i]) / h))
        a = u * u * (3 - 2 * u)
        return tuple(
            v[i] * (1 - a) + v[i + 1] * a + h * u * (1 - u) * ((1 - u) * m[i] - u * m[i + 1])
            for v, m in controls
        )

    return sample


def _number(x, lo, hi):
    return type(x) in (int, float) and lo <= x <= hi


def _check(plan):
    stops = plan["tour"].get("walk")
    if not isinstance(stops, list) or not 2 <= len(stops) <= 200:
        raise ValueError("Yürüyüş için 2–200 kamera noktası gerekli.")
    total = 0
    for i, s in enumerate(stops):
        if not isinstance(s, dict):
            raise ValueError("Yürüyüş noktası bir nesne olmalı.")
        frames = s.get("frames")
        eye = s.get("eye")
        if type(frames) is not int or not 4 <= frames <= 480:
            raise ValueError("Yürüyüş adımı 4–480 kare olmalı.")
        total += frames
        if (
            not isinstance(eye, list)
            or len(eye) != 3
            or not all(_number(a, -5000, 5000) for a in eye)
        ):
            raise ValueError("Yürüyüş konumu üç sayı içermeli.")
        for field, lo, hi, default in (
            ("yaw", -3600, 3600, None),
            ("pitch", -80, 65, None),
            ("focus", 0.3, 300, 3),
            ("lens", 14, 60, 22),
            ("exposure", 0.05, 4, 1.1),
            ("sun", 0, 12, 0),
        ):
            if not _number(s.get(field, default), lo, hi):
                raise ValueError(f"Yürüyüş noktasında geçersiz {field} ({i + 1}).")
        if i == 0 or "label" in s:
            label = s.get("label")
            if (
                not isinstance(label, str)
                or not label.strip()
                or len(label) > 150
                or not label.isprintable()
            ):
                raise ValueError("Yürüyüş bölümüne bir isim verin.")
        if "room" in s or "floor" in s:
            f, r = s.get("floor"), s.get("room")
            if (
                "label" not in s
                or type(f) is not int
                or type(r) is not int
                or not 0 <= f < len(plan["floors"])
                or not 0 <= r < len(plan["floors"][f]["rooms"])
            ):
                raise ValueError("Yürüyüş bölümünün kat veya oda numarası geçersiz.")
    if total > 5760:
        raise ValueError("Yürüyüş dört dakikayı aşamaz.")
    if math.dist(stops[0]["eye"], plan["tour"]["path"][-1]) > 0.001:
        raise ValueError("Yürüyüşün ilk konumu giriş rotasının son noktası olmalı.")
    return stops


def _opening(plan):
    entry = tour.validate_tour(plan)
    height = sum(level["height"] for level in plan["floors"])
    path = list(showcase_camera.camera_path(plan, entry, height))
    # The original orbit eases to rest at frame 288, so start the approach from rest.
    retime = _curve([(a, (b,)) for a, b in ARRIVAL])
    light = _curve(
        [
            (a, (b, c))
            for a, b, c in (
                (288, 0.255, 7.35),
                (325, 0.26, 6.8),
                (355, 0.38, 2),
                (371, 0.53, 0),
                (383, 0.74, 0),
                (403, 1.0, 0),
                (432, 1.1, 0),
            )
        ]
    )

    def values(p):
        return (*p.eye, -math.degrees(p.yaw), math.degrees(p.pitch) - 90, p.lens, p.focus)

    for frame in range(1, JOIN + 1):
        t = frame if frame <= 288 else retime(frame)[0]
        lo = int(t)
        a, b = path[lo - 1 : lo + 1]
        v = tour._point(values(a), values(b), t - lo)
        yield Pose(v[:3], *v[3:], *light(t))


def _controls(stops, first):
    yaw = first.yaw
    frame = JOIN
    points = [(frame, (*first.eye, *first[1:]))]
    for s in stops:
        frame += s["frames"]
        yaw += math.remainder(s["yaw"] - yaw, 360)
        points.append(
            (
                frame,
                (
                    *s["eye"],
                    yaw,
                    s["pitch"],
                    s.get("lens", 22),
                    s.get("focus", 3.4),
                    s.get("exposure", 1.1),
                    s.get("sun", 0),
                ),
            )
        )
    return points


def poses(plan):
    stops = _check(plan)
    for pose in _opening(plan):
        yield pose
    points = _controls(stops, pose)
    sample = _curve(points)
    previous = pose.eye
    stride = 0.0
    for f in range(JOIN + 1, points[-1][0] + 1):
        p = sample(f)
        eye = p[:3]
        speed = math.dist(previous, eye) * 24
        previous = eye
        # A stabilized rig retains a small amount of gait at walking speeds.
        stride += speed * math.tau / (1.5 * 24)
        gain = math.sin(math.pi * min(speed / 3, 1)) ** 2
        dx = 0.009 * gain * math.sin(stride)
        angle = math.radians(p[3])
        eye = (
            eye[0] + dx * math.cos(angle),
            eye[1] + dx * math.sin(angle),
            eye[2] + 0.005 * gain * math.sin(2 * stride),
        )
        yield Pose(eye, *p[3:])


def _check_slabs(level, above, path):
    """Check the full interval in the ceiling/slab, not just the actual stair landing."""
    ceiling = level["height"]
    holes = [r["rect"] for r in above["rooms"] if r["kind"] == "stairs"] if above else []
    solid = [r["rect"] for r in level["rooms"] if r["kind"] != "terrace"]
    if above:
        solid.extend(r["rect"] for r in above["rooms"] if r["kind"] != "stairs")
    for frame, (a, b) in enumerate(zip(path, path[1:]), JOIN + 1):
        low = ceiling - (0.27 if above else 0.08)
        high = ceiling + (0.08 if above else 0.25)
        if max(a[2], b[2]) < low or min(a[2], b[2]) > high:
            continue
        for x, y, w, d in solid:
            hit = tour._clip_interval(a, b, (x, y, low), (x + w, y + d, high))
            if hit is None:
                continue
            points = [tour._point(a, b, t) for t in hit]
            if not any(
                all(u < px < u + width and v < py < v + depth for px, py, _ in points)
                for u, v, width, depth in holes
            ):
                raise ValueError(f"Yürüyüş, {frame}. karede döşeme veya çatıyla çakışıyor.")


def validate_walk(plan):
    """Preflight the interpolated path, including camera sway, before starting Blender."""
    eyes = [p.eye for i, p in enumerate(poses(plan), 1) if i >= JOIN]
    if any(z < 0.045 for _, _, z in eyes):
        raise ValueError("Yürüyüş kamerasını zemin seviyesinin üstünde tutun.")
    floors = plan["floors"]
    base = 0
    for i, level in enumerate(floors):
        path = [(x, y, z - base) for x, y, z in eyes]
        height = level["height"]
        base += height
        if max(p[2] for p in path) < -0.08 or min(p[2] for p in path) > height + 0.25:
            continue
        tour._check_walls(level, path, margin=0.07, offset=JOIN)
        _check_slabs(level, floors[i + 1] if i + 1 < len(floors) else None, path)
        tour._check_cabinets(level, path)
        for it in level["items"]:
            if it["kind"] not in {"plant", "shower", "tv"}:
                continue
            x, y, w, d = it["rect"]
            lower, upper = (x - 0.06, y - 0.06, 0), (x + w + 0.06, y + d + 0.06, min(height, 2.2))
            for frame, (a, b) in enumerate(zip(path, path[1:]), JOIN + 1):
                if tour._clip_interval(a, b, lower, upper) is not None:
                    raise ValueError(f"Yürüyüş, {frame}. karede bir eşyayla çakışıyor.")


def events(plan):
    stops = _check(plan)
    rows = []

    def add(start, label, **meta):
        if rows:
            rows[-1]["end"] = start - 1
        rows.append(
            dict(name=f"walk-{len(rows) + 1}", object="shot", start=start, label=label, **meta)
        )

    for start, label in [
        (1, "Kat planı"),
        (49, "Binanın yükselişi"),
        (145, "Çatı"),
        (193, "Bahçe"),
        (289, "Yaklaşma"),
        (468, "Giriş ve hol"),
    ]:
        add(start, label)
    frame = JOIN
    for s in stops:
        if "label" in s:
            add(frame + 1, s["label"], **{k: s[k] for k in ("floor", "room") if k in s})
        frame += s["frames"]
    rows[-1]["end"] = frame
    return rows
