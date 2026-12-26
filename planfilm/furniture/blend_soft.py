"""Furniture construction in metres. All stitches and folds are physical geometry."""

from dataclasses import dataclass
from math import cos, exp, pi, sin

from mathutils import Euler, Matrix, Vector
from mathutils.noise import noise


@dataclass(frozen=True)
class SofaDesign:
    support: str = "turned"
    arm_width: float = 0.168
    arm_height: float = 0.434
    arm_rounding: float = 1.0
    back_rise: float = 0.0
    seat_pitch: float | None = 0.754
    pillows: int = 3


SOFA_DESIGNS = {
    "avlu": SofaDesign(),
    "japandi": SofaDesign("panel", 0.148, 0.32, 1.35, -0.075, None, 1),
    "iskandinav": SofaDesign("splayed", 0.112, 0.365, 0.9, -0.02, 0.83, 2),
    "endustriyel": SofaDesign("sled", 0.133, 0.345, 0.5, -0.025, 0.93, 1),
    "retro": SofaDesign("splayed", 0.157, 0.337, 1.55, -0.058, 0.61, 2),
    "akdeniz": SofaDesign("plinth", 0.233, 0.4, 1.65, -0.032, 1.08, 3),
    "rustik": SofaDesign("panel", 0.216, 0.45, 0.75, 0.042, 0.78, 2),
    "art-deco": SofaDesign("brass", 0.199, 0.49, 1.35, 0.064, 0.69, 2),
    "minimal": SofaDesign("plinth", 0.122, 0.36, 0.58, -0.055, None, 0),
    "klasik": SofaDesign("bun", 0.228, 0.43, 1.8, 0.095, 0.87, 3),
}


@dataclass(frozen=True)
class TableDesign:
    support: str
    top_material: str
    coffee_material: str
    coffee_rounding: float
    top_rounding: float
    thickness: float


TABLE_DESIGNS = {
    "japandi": TableDesign("panel", "ash", "ash", 0.71, 0.56, 0.038),
    "iskandinav": TableDesign("splayed", "ash", "ash", 0.99, 0.58, 0.034),
    "endustriyel": TableDesign("sled", "walnut", "walnut", 0.21, 0.18, 0.043),
    "retro": TableDesign("pedestal", "walnut", "walnut", 1.0, 0.72, 0.039),
    "akdeniz": TableDesign("drums", "marble", "marble", 0.79, 0.47, 0.053),
    "rustik": TableDesign("panel", "walnut", "walnut", 0.29, 0.22, 0.066),
    "art-deco": TableDesign("brass", "marble", "marble", 0.56, 0.50, 0.045),
    "minimal": TableDesign("plinth", "marble", "marble", 0.16, 0.16, 0.028),
    "klasik": TableDesign("turned", "walnut", "marble", 0.74, 0.38, 0.057),
}


def pose(center, angles=(0, 0, 0)):
    return Matrix.Translation(center) @ Euler(angles).to_matrix().to_4x4()


def links(a, b, reverse=False):
    faces = [(a[i - 1], a[i], b[i], b[i - 1]) for i in range(len(a))]
    return [f[::-1] for f in faces] if reverse else faces


def piping(m, path, transform, mat, radius=0.0031, closed=True, n=6):
    """Sweep a cord around a sewn edge, following its local tangent."""
    points, faces = [], []
    path = [Vector(p) for p in path]
    for i, p in enumerate(path):
        start = path[i - 1] if closed or i else p
        end = path[(i + 1) % len(path)] if closed or i < len(path) - 1 else p
        tangent = (end - start).normalized()
        up = Vector((0, 0, 1)) if abs(tangent.z) < 0.95 else Vector((0, 1, 0))
        right = tangent.cross(up).normalized()
        up = tangent.cross(right).normalized()
        for j in range(n):
            f = j * 2 * pi / n
            points.append(p + radius * (cos(f) * right + sin(f) * up))
        if i or closed:
            previous = (i - 1) % len(path) * n
            faces.extend(links(range(previous, previous + n), range(i * n, i * n + n)))
    m.mesh(points, faces, "Welt", transform, mat, smooth=True)


def perimeter(n):
    """Counterclockwise boundary of an (n+1) square grid."""
    return (
        [(i, 0) for i in range(n)]
        + [(n, j) for j in range(n)]
        + [(n - i, n) for i in range(n)]
        + [(0, n - j) for j in range(n)]
    )


def panel(points, faces, n, fn, reverse=False):
    grid = {}
    for j in range(n + 1):
        for i in range(n + 1):
            grid[i, j] = k = len(points)
            points.append(fn(i * 2 / n - 1, j * 2 / n - 1))
            if i and j:
                quad = (k - n - 2, k - n - 1, k, k - 1)
                faces.append(quad[::-1] if reverse else quad)
    return [grid[idx] for idx in perimeter(n)]


def pillow(m, center, w, h, depth, mat, angles):
    """Two down-filled fabric panels pulled together at the welt."""
    transform = pose(center, angles)
    points, faces = [], []
    phase = m.rng.uniform(0, 6.28)
    n = 40

    def surface(u, v, side):
        edge = (1 - u * u) * (1 - v * v)
        crown = 0.56 * depth * edge**0.42
        # Creases fan out from the compressed bottom seam and pinched corners.
        folds = (0.021 * sin(18 * u + v * 5 + phase) + 0.008 * sin(38 * u - v * 8)) * exp(
            -2.8 * (1 + v)
        )
        folds += (0.013 * sin(21 * v + u * 6 + phase) + 0.009 * sin(31 * v - u * 5)) * abs(u) ** 6
        folds += 0.012 * cos(17 * u + v * 7 + phase) * max(v, 0) ** 7
        folds -= 0.017 * exp(-35 * (u + 0.33 * v) ** 2 - 12 * (v + 0.75) ** 2)
        # Fabric is drawn towards the knots in the seam. Each long, narrow
        # valley has a softer ridge on one side, fading out towards the fill.
        for anchor, tilt in ((-0.65, 0.28), (0.23, -0.24), (0.71, 0.19)):
            k = u - anchor + tilt * (1 + v) + 0.056 * sin(phase + 5 * v + anchor)
            folds += exp(-2.0 * (1 + v)) * (
                0.019 * exp(-64 * (k - 0.088) ** 2) - 0.027 * exp(-138 * k * k)
            )
        folds += 0.011 * sin(36 * u + v * 8 + 2 * sin(14 * u + phase)) * max(v, 0) ** 4
        pinch = exp(-26 * (u + 0.13 * sin(phase)) ** 2) * max(0, v) ** 4
        folds -= 0.027 * pinch
        x = 0.5 * w * u * (0.935 + 0.065 * v * v) + 0.009 * v * sin(phase + v * 2 + u)
        y = 0.5 * h * v * (0.915 + 0.085 * u * u) + 0.009 * u * cos(v * 4 + phase)
        y += 0.006 * sin(10 * u + phase + 2 * v) * v**4 - 0.014 * pinch
        z = side * (0.0018 + max(0, crown + folds * edge**0.22))
        z += 0.019 * (u * u - 0.5) + 0.01 * sin(phase + v * 4 + u * 3) + 0.016 * u * v
        return x, y, z

    low = panel(points, faces, n, lambda u, v: surface(u, v, -1), True)
    high = panel(points, faces, n, lambda u, v: surface(u, v, 1))
    faces.extend(links(low, high))
    m.mesh(points, faces, "Scatter cushion", transform, mat, smooth=True)
    piping(
        m,
        [surface(2 * i / n - 1, 2 * j / n - 1, 0) for i, j in perimeter(n)],
        transform,
        mat,
        0.0036,
    )


def pad(m, center, w, d, h, mat, angles=(0, 0, 0), kind="seat", rounding=1.0):
    """Box cushion with crowned faces, a compressed centre and sewn side boxing."""
    points, faces = [], []
    transform = pose(center, angles)
    phase = m.rng.uniform(0, 6.28)
    radius = min(w * 0.13, d * 0.16, h * 0.23, 0.039) * rounding
    n = {"seat": 32, "back": 36, "arm": 18, "dining": 10}[kind]

    def face(u, v, s, scale=1, height=1):
        k = (1 - u * u) * (1 - v * v)
        # The centre compresses under load, bunching the fabric around the edges.
        folds = (0.0031 * sin(16 * u + v * 4 + phase) + 0.0015 * sin(29 * u - v * 7)) * abs(v) ** 5
        folds += (0.004 * sin(19 * v - u * 4 + phase) + 0.0017 * cos(29 * v + u * 3)) * abs(u) ** 5
        crown = 0.29 * k
        if kind == "seat":
            crown -= 0.19 * exp(-3.1 * u * u - 3.3 * (v - 0.17) ** 2)
        elif kind == "back":
            crown += 0.095 * sin(3 * v) * k - 0.087 * exp(-24 * u * u - 16 * (v + 0.2) ** 2)
            folds += 0.009 * cos(19 * u + v * 5 + phase) * exp(-3.1 * (1 + v))
        else:
            folds *= 0.38
        if kind in ("seat", "back"):
            # Short fan folds softened by the foam underneath. Leave the
            # narrow boxing taut while letting the foam compress locally.
            axial = u + (0.19 * u + 0.063 * sin(8 * u + phase)) * (1 - abs(v))
            folds += (0.0053 * sin(47 * axial + phase) + 0.0041 * sin(29 * axial - phase)) * (
                8 * (1 - abs(v)) * abs(v) ** 5
            )
            crown += (0.105 * sin(4 * u + phase) + 0.068 * cos(5 * v - phase)) * k
            folds -= 0.004 * exp(-400 * (max(abs(u), abs(v)) - 0.94) ** 2)
        corner = radius * (0.52 * abs(u * v) ** 7 + 0.17 * abs(u * v) ** 3)
        x = u * (w / 2 - radius * scale - corner + 0.0025 * sin(phase + 7 * v))
        y = v * (d / 2 - radius * scale - corner + 0.0021 * sin(phase + 6 * u))
        z = s * (h / 2 * (height + crown) + folds)
        return x, y, z

    ring = panel(points, faces, n, lambda u, v: face(u, v, -1), True)
    for side, scale, height in [
        (-1, 0.38, 0.88),
        (-1, 0.08, 0.724),
        (-1, 0, 0.46),
        (0, -0.066, 0),
        (1, 0, 0.46),
        (1, 0.08, 0.724),
        (1, 0.38, 0.88),
    ]:
        pts = [face(i * 2 / n - 1, j * 2 / n - 1, side, scale, height) for i, j in perimeter(n)]
        nxt = list(range(len(points), len(points) + len(pts)))
        points.extend(pts)
        faces.extend(links(ring, nxt))
        ring = nxt
        if height == 0.724 and kind != "dining" and (side == 1 or kind == "seat"):
            cord = [
                (x * (1 + 0.004 / w), y * (1 + 0.004 / d), z + 0.0015 * side) for x, y, z in pts
            ]
            piping(m, cord, transform, mat, 0.0043)
    top = panel(points, faces, n, lambda u, v: face(u, v, 1))
    faces.extend(links(ring, top))
    m.mesh(points, faces, "Upholstery | " + kind, transform, mat, smooth=True)


def leg(m, x, y, h, r, lean_x, lean_y, mat="walnut"):
    """Taper with a turned shoulder and slight splay towards the foot."""
    vs, fs = [], []
    n = 10
    for i, (k, f) in enumerate(((0, 0.59), (0.011, 0.662), (0.51, 0.81), (0.91, 1), (1, 0.94))):
        for j in range(n):
            a = 2 * pi * j / n
            vs.append(
                (
                    r * f * cos(a) + lean_x * (1 - k) ** 1.22,
                    r * f * sin(a) + lean_y * (1 - k) ** 1.22,
                    k * h,
                )
            )
        if i:
            fs.extend(links(range((i - 1) * n, i * n), range(i * n, (i + 1) * n)))
    fs.extend([tuple(reversed(range(n))), tuple(range(4 * n, 5 * n))])
    m.mesh(vs, fs, "Turned foot", pose((x, y, 0)), mat, smooth=True)


def feet(m, w, d, h, inset, r, splay=0.035, mat="walnut"):
    for u in (-1, 1):
        for v in (-1, 1):
            leg(
                m,
                u * (w / 2 - inset),
                v * (d / 2 - inset),
                h,
                r,
                u * splay,
                v * splay,
                mat,
            )


def sled(m, w, d, height):
    """Two square metal frames with a rail along the floor."""
    section = min(w * 0.08, d * 0.08, 0.031)
    for s in (-1, 1):
        x = s * w * 0.37
        for z in (0, height - section):
            m.box(x, 0, z, section, d * 0.81, section, "black", 0.005)
        for v in (-1, 1):
            m.box(x, v * (d * 0.405 - section / 2), 0, section, section, height, "black", 0.005)


def sofa_support(m, w, d, support):
    if support == "turned":
        feet(m, w, d, 0.168, 0.122, 0.035)
    elif support == "splayed":
        feet(m, w, d, 0.178, min(w * 0.2, d * 0.2, 0.124), 0.029, 0.054, "ash")
    elif support == "sled":
        sled(m, w, d, 0.171)
    elif support == "plinth":
        m.box(0, 0, 0, w * 0.86, d * 0.68, 0.171, "walnut", 0.026)
    elif support == "panel":
        for s in (-1, 1):
            m.box(s * w * 0.33, 0, 0, min(0.086, w * 0.13), d * 0.72, 0.171, "walnut", 0.013)
    else:
        mat = "brass" if support == "brass" else "walnut"
        radius = min(w * 0.058, d * 0.085, 0.053)
        for s in (-1, 1):
            for v in (-1, 1):
                profile = [(0.67, 0), (0.72, 0.018), (1.0, 0.068), (0.91, 0.111), (0.63, 0.171)]
                lathe(m, s * w * 0.38, v * d * 0.34, 0, [(radius * r, z) for r, z in profile], mat)


def sofa(m, w, d):
    a, half_depth = w / 2, d / 2
    default = SOFA_DESIGNS["avlu"]
    design = SOFA_DESIGNS.get(getattr(m, "furnishing", "avlu"), default)
    arm_width = design.arm_width if design is default else min(w * 0.24, design.arm_width)
    sofa_support(m, w, d, design.support)
    m.box(0, 0, 0.122, w - 0.116, d - 0.103, 0.068, "walnut", 0.021)
    m.box(0, 0.013, 0.169, w - 0.015, d - 0.029, 0.153, "linen", 0.042)
    m.box(0, half_depth - 0.08, 0.262, w - 0.02, 0.146, 0.486 + design.back_rise, "linen", 0.061)
    for s in (-1, 1):
        pad(
            m,
            (s * (a - arm_width / 2 - 0.001), 0, 0.181 + design.arm_height / 2),
            arm_width,
            d - 0.021,
            design.arm_height,
            "linen",
            kind="arm",
            rounding=design.arm_rounding,
        )
    count = 1 if design.seat_pitch is None else max(1, round((w - 0.27) / design.seat_pitch))
    inside = w - 0.335 if design is default else w - 2 * arm_width
    width = inside / count
    for i in range(count):
        x = (i + 0.5 - count / 2) * width
        pad(
            m,
            (x, -0.075, 0.385),
            width - 0.007,
            d - 0.144,
            0.154,
            "linen",
            (-0.045, 0, 0),
        )
        pad(
            m,
            (x, half_depth - 0.243, 0.641 + design.back_rise / 2),
            width - 0.012,
            0.464 + design.back_rise,
            0.199,
            "linen",
            (1.339, m.rng.uniform(-0.025, 0.025), m.rng.uniform(-0.02, 0.02)),
            "back",
        )
    for s, mat in ((-1, "velvet"), (1, "rust"))[: design.pillows]:
        if w < 1.27 and s == 1:
            break
        pillow(
            m,
            (s * (a - 0.348), -0.035, 0.616),
            0.421,
            0.424,
            0.194,
            mat,
            (1.23, s * m.rng.uniform(0.15, 0.31), s * 0.401),
        )
    if design.pillows == 3 and w > 1.62:
        pillow(
            m,
            (-a + 0.665, -0.222, 0.568),
            0.365,
            0.302,
            0.149,
            "cotton",
            (1.26, -0.19, -0.175),
        )


def lounge(m, w, d):
    """One continuous upholstered tub back, rising smoothly from both arms."""
    a, half_depth = w / 2, d / 2
    feet(m, w, d, 0.212, 0.14, 0.033, 0.052)
    m.box(0, 0.018, 0.147, w - 0.144, d - 0.124, 0.075, "walnut", 0.033)
    m.box(0, 0.009, 0.205, w - 0.059, d - 0.05, 0.12, "velvet", 0.052)
    points, faces, welt = [], [], []
    r = min(0.077, w * 0.105)
    path = []
    # The back turns through a half-ellipse; the arm fronts have soft rolled noses.
    for step in range(10):
        t = step / 10
        path.append(
            (
                -a + r,
                -half_depth + r + 0.003 + t * (half_depth - r + 0.027),
                -1,
                0,
                0.559 + 0.05 * t * t,
            )
        )
    for step in range(33):
        t = pi * step / 32
        path.append(
            (
                -(a - r) * cos(t),
                0.03 + (half_depth - r - 0.03) * sin(t),
                -cos(t),
                sin(t),
                0.609 + 0.222 * sin(t) ** 1.6,
            )
        )
    path.extend([(-x, y, 1, 0, top) for x, y, _, _, top in reversed(path[:10])])
    n = 22

    def shape(x):
        return (1 if x >= 0 else -1) * abs(x) ** 0.51

    for i, (x, y, nx, ny, top) in enumerate(path):
        edge = min(i, len(path) - 1 - i)
        scale = min(1, 0.05 + 0.39 * edge) ** 0.45
        nose = max(0, 1 - edge / 3) ** 2
        for j in range(n):
            theta = 2 * pi * j / n
            k = shape(sin(theta))
            dist = r * scale * (shape(cos(theta)) + 0.115 * k)
            z = 0.213 + (top - 0.213) * (0.5 + 0.5 * k * (1 - 0.285 * nose))
            p = (x + nx * dist, y + ny * dist - 0.053 * nose, z)
            points.append(p)
            if j == 3:
                welt.append(p)
        if i:
            faces.extend(links(range((i - 1) * n, i * n), range(i * n, (i + 1) * n)))
    faces.extend([tuple(reversed(range(n))), tuple(range(len(points) - n, len(points)))])
    m.mesh(points, faces, "Curved tub", Matrix.Identity(4), "velvet", smooth=True)
    piping(m, welt, Matrix.Identity(4), "velvet", 0.0037, False)
    pad(m, (0, -0.066, 0.377), w - 0.286, d - 0.155, 0.142, "velvet", (-0.065, 0, 0))
    pad(
        m,
        (0, half_depth - 0.246, 0.606),
        w - 0.316,
        0.385,
        0.137,
        "velvet",
        (1.279, 0.032 * sin(m.datum.translation.x * 3), 0),
        "back",
    )
    offset = m.rng.uniform(-0.087, 0.087)
    pillow(
        m,
        (offset, -0.072, 0.543),
        0.343,
        0.251,
        0.124,
        "linen",
        (1.221, -offset * 1.57, offset * 2.2),
    )


def lathe(m, x, y, z, profile, mat, n=24, stretch=1, fluting=0):
    """Turn a radius/height section. Rings run from the foot to the rim."""
    points, faces = [], []
    for k, (r, h) in enumerate(profile):
        for i in range(n):
            a = i * 2 * pi / n
            rr = r + fluting * (i % 2)
            points.append((rr * cos(a) * stretch, rr * sin(a), h))
        if k:
            faces.extend(links(range((k - 1) * n, k * n), range(k * n, (k + 1) * n)))
    faces.extend([tuple(reversed(range(n))), tuple(range(len(points) - n, len(points)))])
    m.mesh(points, faces, "Turned " + mat, pose((x, y, z)), mat, smooth=True)


def slab(m, w, d, top, t, mat, power):
    """A solid superelliptic top with eased edges and an undercut."""
    points, faces = [], []
    n = 64

    def oval(x):
        return (1 if x > 0 else -1) * abs(x) ** power

    for k, (inset, z) in enumerate(
        (
            (0.021, -t),
            (0.013, -t),
            (0.002, -0.021),
            (0, -0.015),
            (0, -0.005),
            (0.003, -0.001),
            (0.008, 0),
            (0.033, 0),
        )
    ):
        for i in range(n):
            a = i * 2 * pi / n
            points.append(((w / 2 - inset) * oval(cos(a)), (d / 2 - inset) * oval(sin(a)), z))
        if k:
            faces.extend(links(range((k - 1) * n, k * n), range(k * n, (k + 1) * n)))
    faces.extend([tuple(reversed(range(n))), tuple(range(len(points) - n, len(points)))])
    if mat in ("ash", "oak", "walnut"):
        mat += "_rail_y" if d > w else "_rail"
    m.mesh(points, faces, "Table", pose((0, 0, top)), mat, smooth=True)


def table_support(m, w, d, height, design):
    support = design.support
    mat = design.top_material
    if support == "sled":
        sled(m, w, d, height)
    elif support == "plinth":
        m.box(0, 0, 0, w * 0.46, d * 0.43, height, "walnut", 0.012)
    elif support == "panel":
        thick = min(w * 0.11, d * 0.14, design.thickness * 1.44)
        for s in (-1, 1):
            m.box(s * w * 0.31, 0, 0, thick, d * 0.65, height, mat, 0.012)
        m.box(0, 0, 0.34 * height, w * 0.62, thick, thick, mat, 0.01)
    elif support in ("splayed", "turned"):
        radius = min(w * 0.055, d * 0.07, 0.032 if support == "splayed" else 0.045)
        splay = min(w * 0.075, d * 0.075, 0.052) if support == "splayed" else 0
        for s in (-1, 1):
            for v in (-1, 1):
                leg(m, s * w * 0.32, v * d * 0.30, height, radius, s * splay, v * splay, mat)
    elif support == "pedestal":
        radius = min(w, d) * 0.30
        profile = [(0.95, 0), (1, 0.045), (0.51, 0.14), (0.4, 0.23), (0.4, 0.95), (0.57, 1)]
        lathe(m, 0, 0, 0, [(r * radius, z * height) for r, z in profile], mat, n=40)
    else:
        radius = min(w * 0.155, d * 0.235)
        for s in (-1, 1):
            x = s * 0.196 * w
            if support == "brass":
                collar = [(radius * 0.89, 0), (radius, 0.02), (radius, 0.036)]
                lathe(m, x, 0, 0, collar, "brass", n=40)
                shaft = [(radius * 0.82, 0), (radius * 0.83, height - 0.031)]
                lathe(m, x, 0, 0.032, shaft, "walnut", n=64, fluting=min(radius * 0.08, 0.005))
            else:
                profile = [(0.87, 0), (0.97, 0.06), (1, 0.24), (0.9, 0.87), (0.75, 1)]
                lathe(m, x, 0, 0, [(r * radius, z * height) for r, z in profile], "marble", n=48)


def table(m, w, d, top, coffee):
    design = TABLE_DESIGNS.get(getattr(m, "furnishing", "avlu"))
    if design:
        mat = design.coffee_material if coffee else design.top_material
        power = design.coffee_rounding if coffee else design.top_rounding
        slab(m, w, d, top, design.thickness, mat, power)
        table_support(m, w, d, top - design.thickness + 0.002, design)
        return
    if coffee:
        slab(m, w, d, top, 0.039, "marble", 0.68)
        # Fluted twin pedestals with a recessed foot.
        for s in (-1, 1):
            x = 0.206 * w * s
            radius = min(d * 0.204, w * 0.139)
            lathe(m, x, 0, 0, [(radius * 0.84, 0), (radius * 0.84, 0.049)], "black")
            lathe(
                m,
                x,
                0,
                0.026,
                [(radius * 0.91, 0), (radius, 0.004), (radius, top - 0.065)],
                "walnut",
                96,
                1,
                0.004,
            )
    else:
        slab(m, w, d, top, 0.049, "oak", 0.35)
        feet(m, w, d, top - 0.04, 0.164, 0.046, 0.084)
        for s in (-1, 1):
            m.box(
                0,
                s * (d / 2 - 0.156),
                top - 0.097,
                w - 0.336,
                0.037,
                0.056,
                "walnut",
                0.011,
            )


def dining_chair(m, w, d):
    """Scandinavian dining chair, open back with bentwood yoke."""
    style = getattr(m, "furnishing", "avlu")
    mat = "ash" if style in ("japandi", "iskandinav") else "walnut"
    curve = 0.088
    rise = 0.0
    if style == "endustriyel":
        sled(m, w, d, 0.427)
        curve = 0.023
        mat = "black"
    else:
        feet(m, w, d, 0.427, 0.079, 0.023, 0.038, mat)
        if style == "retro":
            curve = 0.124
        elif style == "klasik":
            rise = 0.065
    slab(m, w - 0.01, d, 0.425, 0.046, mat, 0.449)
    pad(m, (0, -0.029, 0.451), w - 0.033, d - 0.077, 0.064, "seat", kind="dining")
    for s in (-1, 1):
        m.round(
            s * (w / 2 - 0.066),
            d / 2 - 0.104,
            0.392,
            0.033,
            0.033,
            0.388 + rise,
            mat,
            (-0.13, 0, 0),
        )
    vs, fs = [], []
    for i in range(21):
        t = i / 10 - 1
        x = t * (w / 2 - 0.006)
        y = d / 2 - 0.044 - curve * t * t
        top = 0.815 + rise - 0.035 * t * t
        bottom = 0.661 + rise - 0.048 * t * t + 0.016 * t**6
        for v, h in ((-0.026, bottom), (0.011, bottom), (0.032, top), (-0.01, top)):
            vs.append((x, y + v, h))
        if i:
            fs.extend(links(range(4 * i - 4, 4 * i), range(4 * i, 4 * i + 4)))
    fs.extend([(3, 2, 1, 0), tuple(range(len(vs) - 4, len(vs)))])
    m.mesh(vs, fs, "Bentwood back", Matrix.Identity(4), mat, 0.009)


def bar_stool(m, w, d):
    """Counter stool for a kitchen island: splayed timber legs, a foot ring and a
    round upholstered seat at counter height (packs without a stool model)."""
    style = getattr(m, "furnishing", "avlu")
    mat = "ash" if style in ("japandi", "iskandinav") else "walnut"
    size = min(w, d, 0.44)
    seat = 0.66
    feet(m, size, size, seat - 0.03, 0.07, 0.022, 0.05, mat)
    for s in (-1, 1):
        m.box(s * (size / 2 - 0.085), 0, 0.27, 0.022, size - 0.13, 0.022, mat)
        m.box(0, s * (size / 2 - 0.085), 0.27, size - 0.13, 0.022, 0.022, mat)
    lathe(
        m,
        0,
        0,
        seat - 0.035,
        [(0.0, 0), (size * 0.47, 0), (size * 0.5, 0.012), (size * 0.5, 0.03), (size * 0.47, 0.038), (0.0, 0.038)],
        mat,
        32,
    )
    pad(m, (0, 0, seat), size * 0.8, size * 0.8, 0.05, "seat", kind="dining", rounding=1.6)


def place_setting(m, x, y, h, side):
    lathe(
        m,
        x,
        y,
        h,
        [
            (0.09, 0),
            (0.092, 0.004),
            (0.141, 0.017),
            (0.14, 0.021),
            (0.121, 0.016),
            (0.087, 0.009),
            (0.044, 0.009),
        ],
        "ceramic",
        32,
    )
    lathe(
        m,
        x,
        y,
        h + 0.01,
        [
            (0.05, 0),
            (0.086, 0.015),
            (0.096, 0.036),
            (0.093, 0.038),
            (0.087, 0.026),
            (0.053, 0.009),
            (0.023, 0.006),
        ],
        "ceramic",
        32,
    )
    m.box(x + 0.163 * side, y, h + 0.002, 0.012, 0.204, 0.007, "brass", 0.003)
    m.box(
        x + 0.166 * side,
        y - 0.058 * side,
        h + 0.002,
        0.019,
        0.095,
        0.005,
        "brass",
        0.002,
    )
    m.box(
        x - 0.16 * side,
        y + 0.023 * side,
        h + 0.002,
        0.009,
        0.131,
        0.006,
        "brass",
        0.003,
    )
    for k in range(-1, 2):
        m.box(
            x - (0.16 + 0.007 * k) * side,
            y - 0.065 * side,
            h + 0.004,
            0.003,
            0.052,
            0.004,
            "brass",
        )
    lathe(
        m,
        x + 0.127 * side,
        y - 0.154 * side,
        h,
        [
            (0.029, 0),
            (0.033, 0.011),
            (0.036, 0.104),
            (0.034, 0.104),
            (0.031, 0.014),
            (0.021, 0.012),
        ],
        "glass",
        20,
    )


def coffee_tray(m, x, y, z):
    lathe(
        m,
        x,
        y,
        z,
        [
            (0.093, 0),
            (0.119, 0.011),
            (0.124, 0.027),
            (0.119, 0.029),
            (0.114, 0.017),
            (0.097, 0.012),
            (0.033, 0.012),
        ],
        "walnut",
        36,
    )
    cx, cy = x + 0.022, y + 0.033
    lathe(
        m,
        cx,
        cy,
        z + 0.012,
        [
            (0.037, 0),
            (0.052, 0.011),
            (0.058, 0.069),
            (0.041, 0.106),
            (0.027, 0.121),
            (0.024, 0.164),
            (0.018, 0.164),
            (0.019, 0.136),
        ],
        "ceramic",
        36,
    )
    for i in range(6):
        a = i * 2.4
        height = 0.205 + m.rng.random() * 0.106
        dx, dy = cos(a) * 0.127, sin(a) * 0.127

        def point(t, dx=dx, dy=dy, height=height):
            return Vector((cx + t**1.42 * dx, cy + t**1.42 * dy, z + 0.161 + t * height))

        piping(
            m,
            [point(j / 9) for j in range(10)],
            Matrix.Identity(4),
            "walnut",
            0.0019,
            False,
        )
        for k in range(6):
            tip = point(0.447 + 0.105 * k)
            sign = (-1) ** k
            direction = Vector((-sin(a) * sign, cos(a) * sign, 0.55)).normalized()
            normal = Vector((cos(a), sin(a), 0.18))
            pts = []
            for j in range(7):
                f = j / 6
                for s in (-1, 0, 1):
                    pts.append(
                        tip
                        + 0.059 * f * direction
                        + s * 0.018 * (sin(f * pi) ** 0.58 + 0.002) * normal
                        + Vector((0, 0, 0.017 * sin(2.3 * f) - abs(s) * 0.004))
                    )
            polys = [(j, j + 1, j + 4, j + 3) for j in range(18) if j % 3 != 2]
            m.mesh(
                pts,
                polys,
                "Eucalyptus",
                Matrix.Identity(4),
                "leaf" if k % 3 else "sage",
                smooth=True,
            )
    m.round(x - 0.042, y - 0.057, z + 0.012, 0.073, 0.073, 0.04, "brass")
    m.round(x - 0.042, y - 0.057, z + 0.051, 0.065, 0.065, 0.005, "cotton")


def bedding(m, w, d, single):
    """Draped duvet, folded return and throw on the same curved mattress edge."""
    a, half_depth = w / 2, d / 2
    phase = m.rng.uniform(0, 6.28)
    m.box(0, 0, 0.045, w - 0.15, d - 0.15, 0.17, "walnut")
    # Separate end and side rails so each visible face follows its own grain.
    rail = min(0.056, d / 5, w / 5)
    for sign in (-1, 1):
        m.box(0, sign * (d - rail) / 2, 0.175, w, rail, 0.17, "ash", 0.009)
        m.box(sign * (w - rail) / 2, 0, 0.175, rail, d - 2 * rail, 0.17, "ash", 0.009)
    m.box(0, 0, 0.27, w - 2 * rail, d - 2 * rail, 0.045, "ash", 0.004)
    m.box(0, half_depth - 0.063, 0.18, w, 0.125, 0.948, "linen", 0.052)
    m.box(0, -0.046, 0.31, w - 0.062, d - 0.173, 0.24, "cotton", 0.075)
    # Fluted headboard, softened by a perimeter flange.
    count = max(4, round(w / 0.243))
    for j in range(count):
        x = w * ((j + 0.5) / count - 0.5)
        m.box(x, half_depth - 0.119, 0.478, w / count - 0.002, 0.091, 0.638, "linen", 0.043)

    def bend(q):
        """Quarter-circle over the side seam, hanging straight past the tangent."""
        r = 0.113
        if q <= 0:
            return q, 0.0, 0.0
        angle = min(pi / 2, q / r)
        return r * sin(angle), r * (1 - cos(angle)) + max(0, q - r * pi / 2), sin(angle)

    def texture(x, y, head, drop, fall):
        """Shallow oblique wrinkles taper towards the flat centre of the quilt."""
        warp = noise((x * 2.9, y * 2.5, phase))
        along = x + 0.023 * warp + (0.26 * x + 0.21 * sin(9 * x + phase)) * fall
        across = y + 0.017 * warp + 0.21 * drop * sin(9 * y + phase)
        foot = noise((along * 33, y * 6, phase)) + 0.47 * noise((along * 63, y * 13, phase))
        side = noise((x * 5, across * 28, phase)) + 0.39 * noise((x * 13, across * 55, phase))
        loft = 0.011 * warp + 0.006 * noise((x * 8, (y + 0.21 * x) * 29, phase))
        loft += 0.005 * side * exp(-10 * abs(abs(x) - a + 0.12))
        loft += 0.006 * foot * exp(-11 * abs(y + half_depth - 0.11))
        loft += 0.012 * noise((x * 19, y * 8, phase)) * exp(-6 * abs(y - head))
        return loft, side, foot

    def drape(u, v, kind, hem=0):
        # Cut lengths include the material that hangs down the mattress sides.
        width = a + {"throw": 0.292, "fold": 0.143, "duvet": 0.165}[kind]
        x = width * u
        head = half_depth - 0.61 + 0.023 * sin(4 * u + phase)
        if kind == "throw":
            y = (
                -half_depth
                + 0.193
                + 0.607 * v
                + 0.022 * sin(4 * u)
                + 0.042 * u
                + 0.006 * cos(10 * u + v * 3)
            )
        elif kind == "fold":
            y = head - 0.188 + 0.185 * v + 0.013 * sin(6 * u + v)
        else:
            y = -half_depth - 0.156 + (head + half_depth + 0.156) * v
        sx, drop, slope = bend(abs(x) - (a - 0.106))
        sy, fall, foot = bend(-y - (half_depth - 0.121))
        # Slight central compression and two soft diagonal tension lines.
        loft, side_crease, foot_crease = texture(x, y, head, drop, fall)
        body = 0.616 + 0.014 * cos(1.7 * x) + loft + 0.009 * noise((x * 10, y * 5, phase))
        body -= 0.009 * exp(-8 * x * x - 13 * (y - 0.12) ** 2)
        for centre, angle, weight in ((0.04, 0.17, 0.015), (0.22, -0.087, 0.011)):
            ridge = y - centre + angle * x + 0.021 * sin(6 * x + phase)
            body += (
                weight
                * exp(-2.4 * x * x)
                * (exp(-235 * ridge**2) - 0.48 * exp(-590 * (ridge + 0.056) ** 2))
            )
        lift = {"duvet": 0, "fold": 0.035, "throw": 0.025}[kind]
        if kind == "fold":
            lift += 0.004 * noise((x * 19, y * 7, phase)) + 0.009 * sin(pi * v)
        if kind == "throw":
            # Lengthwise ridge from the folded fabric near the far side.
            axis = y + half_depth - 0.54 - 0.066 * x + 0.028 * sin(4.2 * x + phase)
            lift += (
                0.023 * exp(-235 * axis**2) * exp(-0.82 * (x - 0.38) ** 2)
                + 0.013 * exp(-360 * (axis + 0.161 - 0.082 * x) ** 2)
                + 0.011 * noise((x * 4, y * 13, phase + 5))
                + 0.01 * sin(13 * x - 4 * y) * sin(pi * v)
            )
        if kind != "duvet":
            lift = max(0.022, lift - 0.007 * exp(-27 * min(v, 1 - v)))
            lift = lift * (1 - hem) + 0.009 * hem
        xx = a - 0.106 + sx + slope * (0.024 + lift + 0.010 * side_crease)
        yy = half_depth - 0.121 + sy + foot * (0.031 + 0.012 * foot_crease)
        zz = body - max(drop, fall) - 0.23 * min(drop, fall) + lift * (1 - 0.93 * slope)
        zz -= min(drop + fall, 0.28) * 0.032 * noise((x * 4, y * 3, phase))
        # A tucked corner flares out under its own extra fabric.
        flare = min(drop, fall) * 0.16
        return ((xx + flare) * (1 if x >= 0 else -1), -yy - flare, zz)

    cols = 220

    def cloth(kind, mat, n):
        points, faces = [], []
        for j in range(n + 1):
            for i in range(cols + 1):
                points.append(drape(i * 2 / cols - 1, j / n, kind))
                k = len(points) - 1
                if i and j:
                    faces.append((k - cols - 2, k - cols - 1, k, k - 1))
        # Round the hem over a few millimetres rather than ending in a paper edge.
        boundary = list(range(cols)) + [j * (cols + 1) + cols for j in range(n)]
        boundary += [n * (cols + 1) + i for i in range(cols, 0, -1)]
        boundary += [j * (cols + 1) for j in range(n, 0, -1)]
        previous = boundary
        for amount, offset in ((0.001, 0.21), (0.003, 0.68), (0.009, 1)):
            inds = []
            for idx in boundary:
                # Turn the outer layers under towards their support surface.
                # A fixed vertical drop would cut across the duvet on the sides.
                if kind != "duvet":
                    j, i = divmod(idx, cols + 1)
                    u, v = i * 2 / cols - 1, j / n
                    roll = amount * amount / 0.009
                    u *= 1 - roll / (a + 0.2)
                    v += (0.5 - v) * roll * (6 if kind == "fold" else 2.5)
                    inds.append(len(points))
                    points.append(drape(u, v, kind, offset))
                    continue
                thickness = 0.039
                x, y, z = points[idx]
                s = 1 if x >= 0 else -1
                side = min(1, max(0, (abs(x) - a + 0.05) / 0.065))
                foot = min(1, max(0, (-y - half_depth + 0.06) / 0.05))
                inds.append(len(points))
                points.append(
                    (
                        x - s * (amount + side * thickness * offset),
                        y + foot * thickness * offset,
                        z - thickness * offset * (1 - 0.8 * max(side, foot)),
                    )
                )
            faces.extend(links(inds, previous))
            previous = inds
        obj = m.mesh(points, faces, kind, Matrix.Identity(4), mat, smooth=True)
        if kind == "throw":
            # Stripes are woven into existing quads so they follow the folded
            # surface continuously, even where it hangs almost vertically.
            obj.data.materials.append(m.materials["cotton"])
            for row in (3, 5, 8, 10):
                for index in range(row * cols, (row + 1) * cols):
                    obj.data.polygons[index].material_index = 1

    cloth("duvet", "cotton", 130)
    cloth("fold", "cotton", 21)
    cloth("throw", "blanket", 62)
    for kind, mat in (("duvet", "cotton"), ("fold", "cotton"), ("throw", "blanket")):
        piping(
            m,
            [drape(i * 2 / cols - 1, 0, kind) for i in range(cols + 1)],
            Matrix.Identity(4),
            mat,
            0.0037,
            False,
        )
    # Rear pillows compress against the headboard, front pillows overlap their base.
    n = 1 if single else 2
    for i in range(n):
        x = w * ((i + 0.5) / n - 0.5)
        angle = m.rng.uniform(-0.04, 0.04)
        pillow(
            m,
            (x, half_depth - 0.329, 0.733),
            w / n - 0.046,
            0.547,
            0.222,
            "cotton",
            (0.948 + m.rng.uniform(-0.037, 0.037), angle, (i - 0.5) * 0.13),
        )
        pillow(
            m,
            (x, half_depth - 0.499, 0.713),
            w / n - 0.082,
            0.469,
            0.19,
            "cotton",
            (0.606 + m.rng.uniform(-0.056, 0.056), -0.022 - angle, -(i - 0.5) * 0.105),
        )
    pillow(
        m,
        (-a * 0.29, half_depth - 0.688, 0.761),
        min(0.477, w * 0.45),
        0.322,
        0.146,
        "velvet",
        (1.108, -0.064, -0.061),
    )
    if not single:
        pillow(
            m,
            (a * 0.269, half_depth - 0.68, 0.744),
            0.404,
            0.289,
            0.153,
            "rug",
            (1.181, 0.064, 0.08),
        )
