"""Concept facade and entrance, derived from the plan's front edge (+Y)."""

import math

import bpy
from mathutils import Matrix

from planfilm.shared.blend import area

from . import doors
from .showcase import DOOR_TRAVEL


def spans(level):
    """Merge adjacent room cells with the same front and rear edges."""
    cells = [r["rect"] for r in level["rooms"] if r["kind"] != "terrace"]
    edges = sorted({a for x, _, w, _ in cells for a in (x, x + w)})
    strips = []
    for a, b in zip(edges, edges[1:]):
        if b - a < 0.001:
            continue
        runs = []
        for y, end in sorted((y, y + d) for x, y, w, d in cells if x <= (a + b) / 2 <= x + w):
            if runs and runs[-1][1] >= y - 0.002:
                runs[-1][1] = max(end, runs[-1][1])
            else:
                runs.append([y, end])
        for y, end in runs:
            if (
                strips
                and abs(strips[-1][1] - a) < 0.002
                and abs(strips[-1][2] - y) < 0.002
                and abs(strips[-1][3] - end) < 0.002
            ):
                strips[-1][1] = b
            else:
                strips.append([a, b, y, end])
    return strips


def oblique_cornice(model, level, top):
    """Eaves along the exact outline of a floor with inclined walls.

    Stepped room cells would leave a saw-tooth fascia, so the strips follow
    the derived footprint instead. Returns False for orthogonal floors or an
    outline that cannot be derived, leaving the rectangle eaves in charge.
    """
    from . import footprint

    if not footprint.applies(level):
        return False
    covered = dict(level, rooms=[r for r in level["rooms"] if r["kind"] != "terrace"])
    try:
        rings = footprint.outline(covered)["rings"] if covered["rooms"] else []
    except ValueError:
        return False
    if not rings:
        return False
    z = level["height"]
    identity = Matrix.Identity(4)
    model.datum = identity
    if top:
        plates = footprint.convex(rings)
        model.mesh(*footprint.prisms(plates, z, z + 0.13), "Roof", identity, "slate")
        model.mesh(*footprint.prisms(plates, z + 0.13, z + 0.17), "Roof cap", identity, "marble")
    strips = [(0.19, 0.31, z - 0.19, 0.14, "wall"), (0.21, 0.41, z - 0.055, 0.076, "black")]
    if top:
        strips += [(0.14, 0.37, z + 0.02, 0.19, "wall"), (0.15, 0.4, z + 0.21, 0.035, "black")]

    def outward(a, b):
        length = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        sign = -1 if footprint.inside(rings, mx - uy * 0.05, my + ux * 0.05) else 1
        return ux, uy, -uy * sign, ux * sign

    for ring in rings:
        n = len(ring)
        edges = [outward(ring[k], ring[(k + 1) % n]) for k in range(n)]

        def overhang(k):
            # Convex corners: lengthen both strips so the fascia meets at the mitre.
            ux, uy, ox, oy = edges[k - 1]
            vx, vy, px, py = edges[k]
            bx, by = ox + px, oy + py
            norm = math.hypot(bx, by)
            x, y = ring[k]
            if norm < 1e-6 or footprint.inside(rings, x + bx / norm * 0.1, y + by / norm * 0.1):
                return 0.0
            turn = math.acos(max(-1.0, min(1.0, ux * vx + uy * vy)))
            return min(0.6, 0.42 * math.tan(turn / 2))

        for k in range(n):
            a, b = ring[k], ring[(k + 1) % n]
            length = math.dist(a, b)
            if length < 0.02:
                continue
            ux, uy, ox, oy = edges[k]
            yaw = math.atan2(-uy, ux)
            side = 1 if -math.sin(yaw) * ox + math.cos(yaw) * -oy > 0 else -1
            start, end = overhang(k), overhang((k + 1) % n)
            model.datum = Matrix.Translation(((a[0] + b[0]) / 2, -(a[1] + b[1]) / 2, 0)) @ (
                Matrix.Rotation(yaw, 4, "Z")
            )
            for offset, depth, height, thick, mat in strips:
                model.box(
                    (end - start) / 2,
                    side * offset,
                    height,
                    length + start + end,
                    depth,
                    thick,
                    mat,
                )
    model.datum = identity
    return True


def _facade(model):
    """The exterior character module when the plan's look sets a facade, else None."""
    if not (getattr(model, "look", None) or {}).get("facade"):
        return None
    from . import blend_exterior

    return blend_exterior


def cornice(model, level, top, above=None, drop=0.0):
    """Cast a shallow shadow over windows. Keep open terraces clear.

    With ``look.facade`` the character's roof replaces the slab and eaves;
    ``above`` (the next storey) and ``drop`` (this storey's height above the
    ground) let it roof lower storeys and run downpipes to the ground.
    """
    model.collection("08 | Eaves")
    exterior = _facade(model)
    if exterior:
        exterior.roof(model, level, top, above, drop)
        return
    if oblique_cornice(model, level, top):
        return
    z = level["height"]
    b = model.box
    for a, c, rear, front in spans(level):
        x, y = (a + c) / 2, -(rear + front) / 2
        width, depth = c - a, front - rear
        if top:
            b(x, y, z, width, depth, 0.13, "slate")
            b(x, y, z + 0.13, width, depth, 0.04, "marble")
        for sign, edge in ((1, front), (-1, rear)):
            b(x, -edge - sign * 0.19, z - 0.19, width, 0.31, 0.14, "wall")
            b(x, -edge - sign * 0.21, z - 0.055, width, 0.41, 0.076, "black")
            if top:
                b(x, -edge - sign * 0.14, z + 0.02, width, 0.37, 0.19, "wall")
                b(x, -edge - sign * 0.15, z + 0.21, width, 0.4, 0.035, "black")
        for sign, edge in ((1, c), (-1, a)):
            adjacent = any(
                u < edge + sign * 0.02 < u + w and v <= -y <= v + d
                for room in level["rooms"]
                if room["kind"] != "terrace"
                for u, v, w, d in [room["rect"]]
            )
            if not adjacent:
                b(edge + sign * 0.18, y, z - 0.19, 0.34, depth + 0.68, 0.14, "wall")
                b(edge + sign * 0.205, y, z - 0.055, 0.42, depth + 0.8, 0.076, "black")
                if top:
                    b(edge + sign * 0.143, y, z + 0.02, 0.365, depth + 0.63, 0.19, "wall")
                    b(edge + sign * 0.15, y, z + 0.21, 0.4, depth + 0.7, 0.035, "black")


def posts(model, ground, above, entry):
    for room in ground["rooms"]:
        x, y, w, d = room["rect"]
        if room["kind"] != "terrace" or min(w, d) < 1.3 or x <= entry[0] <= x + w:
            continue
        # Use the outer edge of stacked side balconies only.
        right = x > entry[0]
        edge = x + w - 0.145 if right else x + 0.145
        for side in (y + 0.135, y + d - 0.135):
            if not any(
                r["kind"] == "terrace" and u < edge < u + a and v < side < v + b
                for r in above["rooms"]
                for u, v, a, b in [r["rect"]]
            ):
                continue
            exterior = _facade(model)
            post = exterior.portal_style(model)["frame"] if exterior else "black"
            model.box(edge, -side, 0, 0.177, 0.177, ground["height"] - 0.172, post)
            model.box(edge, -side, 0, 0.207, 0.207, 0.26, "slate")


def portal(model, level, entrance, top):
    """Frame a recessed terrace with timber lining and a narrow skylight fascia."""
    x, y, _, _ = entrance
    height = level["height"]
    b = model.box
    exterior = _facade(model)
    style = exterior.portal_style(model, level) if exterior else dict(pier="black", cap="black", frame="black")
    for room in level["rooms"]:
        u, v, w, d = room["rect"]
        if room["kind"] != "terrace" or abs(v - y) > 0.15 or not u < x < u + w:
            continue
        mid = u + w / 2
        b(mid, -v - d / 2, height - 0.23, w + 0.26, d + 0.39, 0.24, "walnut")
        b(mid, -v - d - 0.17, height - 0.24, w + 0.39, 0.15, 0.27, style["pier"])
        for side in (-1, 1):
            edge = mid + side * w / 2
            b(edge, -v - d - 0.135, 0, 0.32, 0.155, height - 0.23, style["pier"])
            b(edge, -v - d - 0.219, 0.17, 0.019, 0.01, height - 0.54, "light")
            for i in range(3):
                b(
                    edge - side * 0.127,
                    -v - d + 0.15 + i * 0.145,
                    0.03,
                    0.079,
                    0.115,
                    height - 0.27,
                    "oak",
                )
            b(edge - side * 0.23, -v - d / 2, height - 0.245, 0.018, d - 0.36, 0.016, "light")
        if top:
            fascia = exterior.wall_material(model, level) if exterior else "wall"
            b(mid, -v - d + 0.04, height + 0.005, w + 0.39, 0.47, 0.20, fascia)
            b(mid, -v - d + 0.04, height + 0.205, w + 0.42, 0.49, 0.035, style["cap"])
            railed = exterior and exterior.balustrade(
                model, mid - (w - 0.21) / 2, mid + (w - 0.21) / 2, -v - d + 0.052, 0.0
            )
            if not railed:
                b(mid, -v - d + 0.052, 0.07, w - 0.21, 0.018, 1.015, "glass")
                b(mid, -v - d + 0.052, 1.085, w - 0.21, 0.037, 0.036, style["frame"])
        else:
            area(model, (mid, -v - d / 2, height - 0.31), 1.3, 38)


def accents(model, level, entry=None, shutters=None):
    """Recessed reveals and timber rainscreen at the ends of front window bays.

    With ``look.facade`` the character's surrounds, shutters and entrance are
    built instead; ``entry`` marks the entrance door on the ground floor.
    """
    exterior = _facade(model)
    if exterior:
        exterior.dress(model, level, entry, shutters)
        return
    b = model.box
    for a, c, _, front in spans(level):
        for j, (u, v, p, q, depth) in enumerate(level["walls"]):
            if abs(q - v) > 0.001 or abs(front - v) > 0.035 or j in level.get("parapets", []):
                continue
            left, right = max(a, min(u, p)), min(c, max(u, p))
            slots = []
            for o in level["openings"]:
                if o["wall"] != j:
                    continue
                x = u + (o["offset"] if p > u else -o["offset"])
                if not left < x < right:
                    continue
                w = o["width"]
                slots.append((x - w / 2, x + w / 2))
                if o["kind"] != "window":
                    continue
                y = -v - depth / 2 - 0.068
                z, h = o.get("sill", 0.86), o.get("height", 1.38)
                for sign in (-1, 1):
                    b(x + sign * (w / 2 + 0.024), y, z - 0.041, 0.055, 0.16, h + 0.082, "black")
                b(x, y, z - 0.059, w + 0.113, 0.202, 0.048, "black")
                b(x, y, z + h, w + 0.113, 0.17, 0.054, "black")
            if not slots:
                continue
            slots.sort()
            for lo, hi in [
                (left + 0.075, slots[0][0] - 0.07),
                (slots[-1][1] + 0.07, right - 0.075),
            ]:
                if hi - lo < 0.63:
                    continue
                edge = -v - depth / 2 - 0.016
                b((lo + hi) / 2, edge, 0, hi - lo, 0.028, level["height"] - 0.18, "black")
                n = round((hi - lo) / 0.107)
                for i in range(n):
                    step = (hi - lo) / n
                    b(
                        lo + (i + 0.5) * step,
                        edge - 0.04,
                        0.015,
                        step - 0.016,
                        0.063,
                        level["height"] - 0.218,
                        "walnut",
                        0.003,
                    )


def hall(model, level, entry):
    """Place a shallow illuminated relief on a solid, unobstructed end wall."""
    x, y, _, _ = entry
    b = model.box
    candidates = [
        (q, t, j)
        for j, (u, v, p, q, t) in enumerate(level["walls"])
        if abs(v - q) < 0.001 and 2.3 < y - q < 5.6 and min(u, p) + 0.85 < x < max(u, p) - 0.85
    ]
    if not candidates:
        return
    v, t, j = max(candidates)
    if any(o["wall"] == j for o in level["openings"]) or any(
        a - 1 < x < a + w + 1 and v - 0.25 < q + d and q < v + 0.34
        for it in level["items"]
        for a, q, w, d in [it["rect"]]
    ):
        return
    edge = -v - t / 2
    b(x, edge - 0.025, 0.39, 1.37, 0.045, 2.02, "walnut")
    b(x, edge - 0.049, 0.422, 1.306, 0.023, 1.956, "linen")
    b(x - 0.29, edge - 0.064, 0.441, 0.69, 0.012, 0.62, "ocean")
    b(x + 0.31, edge - 0.064, 1.228, 0.375, 0.013, 1.122, "sage")
    model.round(x - 0.213, edge - 0.076, 1.21, 0.70, 0.70, 0.019, "earth", (math.pi / 2, 0, 0))
    b(x + 0.114, edge - 0.084, 0.612, 0.018, 0.019, 1.11, "brass")
    b(x, edge - 0.133, 2.504, 0.83, 0.072, 0.043, "brass")
    b(x, edge - 0.133, 2.496, 0.806, 0.032, 0.009, "light")
    area(model, (x, edge - 0.37, 2.47), 0.52, 18)


def leaf(model, entrance, parent, opened):
    """Outboard face towards -Y. The free edge swings into the hall."""
    x, y, w, h = entrance
    if w < 0.32 or h < 1.72:
        return
    width = w - 0.104
    pivot = (x + width / 2, -y + 0.024, 0)
    hinge = bpy.data.objects.new("Entry | hinge", None)
    model.group.objects.link(hinge)
    hinge.parent = parent
    hinge.location = pivot
    model.datum = Matrix.Translation(pivot)
    b = model.box
    exterior = _facade(model)
    style = exterior.door_style(model) if exterior else None
    if style:
        pieces = _styled_leaf(b, width, h, *style)
    else:
        pieces = _leaf_pieces(b, width, h)
    boarded = not style or style[0] == "plank"  # boards stand proud of the slab
    for x_, y_, z, w_, d, high in doors.entry_stop(width, h - 0.059, -0.0545 if boarded else -0.033):
        strip = b(x_, y_, z, w_, d, high, "oak", 0.002)
        if strip:
            strip.parent = parent
    for obj in pieces:
        obj.parent = hinge
        obj.matrix_parent_inverse = Matrix.Translation(pivot).inverted()
    model.datum = Matrix.Identity(4)
    for i in range(DOOR_TRAVEL + 1):
        u = i / DOOR_TRAVEL
        hinge.rotation_euler.z = -math.radians(90) * u * u * (3 - 2 * u)
        hinge.keyframe_insert(data_path="rotation_euler", index=2, frame=opened - DOOR_TRAVEL + i)


def _styled_leaf(b, width, h, kind, colour, metal):
    """Entrance leaf of an exterior character, in the hinge frame of ``leaf``."""
    pieces = [b(-width / 2, 0, 0.012, width, 0.066, h - 0.071, colour)]
    if kind == "plank":
        count = max(4, round(width / 0.16))
        for i in range(count):
            pieces.append(b(-width * (i + 0.5) / count, -0.043, 0.019, width / count - 0.007,
                            0.023, h - 0.087, colour, 0.003))
        for z in (0.34, h - 0.5):
            pieces.append(b(-width * 0.47, -0.059, z, width * 0.8, 0.012, 0.055, metal, 0.002))
        pieces.append(b(-width + 0.13, -0.075, 1.0, 0.03, 0.05, 0.11, metal))
    elif kind == "glazed":
        pieces.append(b(-width * 0.64, -0.036, 0.32, 0.15, 0.012, h - 0.72, "screen", 0.002))
        pieces.append(b(-width + 0.11, -0.084, 0.62, 0.028, 0.07, 0.9, metal))
    else:
        pieces.append(b(-width + 0.1, -0.084, 0.42, 0.03, 0.08, 1.35, metal))
    return [p for p in pieces if p]


def _leaf_pieces(b, width, h):
    pieces = [b(-width / 2, 0, 0.012, width, 0.066, h - 0.071, "black")]
    count = max(3, round(width / 0.133))
    for i in range(count):
        pieces.append(
            b(
                -width * (i + 0.5) / count,
                -0.043,
                0.019,
                width / count - 0.004,
                0.023,
                h - 0.087,
                "walnut",
                0.002,
            )
        )
    handle = -width + 0.134
    for z in (0.59, 1.53):
        pieces.append(b(handle, -0.084, z, 0.027, 0.08, 0.026, "brass"))
    pieces.append(b(handle, -0.133, 0.49, 0.035, 0.032, 1.18, "brass"))
    return pieces
