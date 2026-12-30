"""Exterior characters for ``look.facade``: one drawing, five different shells.

Standard library only.

A character is a table of choices (roof type and its parameters, materials,
window frame, shutters, door, details). ``outline`` and ``plan_roofs`` turn a
validated plan level into roof geometry from ``roofs.py`` so that the choice of
roof and its fallbacks can be unit-tested without Blender. Plan metres
throughout (+x right, +y down); ``roofs.to_blender`` converts.

Two storeys: the top storey carries the character's roof over its covered
(non-terrace) rooms. Where a lower storey reaches out beyond the storey above
it (by more than ``LOWER_MIN_AREA``), that part gets its own lower roof: a flat
deck with the character's parapet for flat characters, a lean-to (shed) sloping
away from the upper walls for pitched characters. Open terraces stay open.
"""

import math

from . import footprint, roofs

SLAB = 0.13  # structural roof slab over the top storey (as the original cornice)
SLAB_INSET = 0.005  # how far its edge stays behind the parapet of a flat roof
LEAN_TOP = 0.8  # m, how far a lower roof may climb the wall above it; sills are at 0.86 m
LOWER_MIN_AREA = 3.0  # m², smaller uncovered strips of a lower storey get no roof

# Materials are names resolved by blend_cladding.RECIPES.
CHARACTERS = {
    "modern": dict(
        roof="flat",
        parapet=0.62,  # above the wall top, slab included
        parapet_thickness=0.2,
        coping=0.035,
        coping_thickness=0.05,
        rounded=0.0,
        deck="fx_gravel",
        parapet_material="fx_render",
        coping_material="fx_metal",
        wall="fx_render",
        accent="fx_cedar",
        plinth=None,
        frame="fx_anthracite",
        window="liner",
        sill="fx_anthracite",
        shutters=None,
        door="flush",
        door_colour="fx_anthracite",
        entrance="canopy",
        chimney=None,
        gutter=False,
        balustrade="glass",  # terrace and balcony railing style
        pier="frame",  # terrace portal piers: slim frame or the wall finish
        pergola=False,
    ),
    "ege": dict(
        roof="hip",
        pitch=24.0,
        overhang=0.55,
        thickness=0.2,
        cover="fx_clay_tile",
        roof_pieces="tiles",  # every tile is a piece of its own
        wall_pieces="stones",  # and so is every facing stone
        relief=0.03,  # how far the facing stands out of the wall (m)
        cap="fx_clay_cap",
        soffit="fx_timber_soffit",
        fascia="fx_timber_soffit",
        wall="fx_stone",
        accent=None,
        plinth=None,
        frame="fx_oak_frame",
        window="surround",
        surround="fx_limestone",
        sill="fx_limestone",
        shutters="louvred",
        shutter_colour="fx_shutter_green",
        door="plank",
        door_colour="fx_old_oak",
        entrance="step",
        chimney="stone",
        gutter=False,
        balustrade="iron",  # terrace and balcony railing style
        pier="wall",  # terrace portal piers: slim frame or the wall finish
        pergola=False,
    ),
    "bodrum": dict(
        roof="flat",
        parapet=0.5,
        parapet_thickness=0.24,
        coping=0.0,
        coping_thickness=0.06,
        rounded=0.07,
        deck="fx_terracotta_deck",
        parapet_material="fx_whitewash",
        coping_material="fx_whitewash",
        wall="fx_whitewash",
        accent=None,
        plinth=None,
        frame="fx_white_frame",
        window="deep",
        surround="fx_whitewash",
        sill="fx_whitewash",
        shutters="plank",
        shutter_colour="fx_bodrum_blue",
        door="plank",
        door_colour="fx_bodrum_blue",
        entrance="step",
        chimney="bodrum",
        gutter=False,
        balustrade="solid",  # terrace and balcony railing style
        soft=0.045,  # radius of the hand-plastered outside corners and reveals (m)
        pier="wall",  # terrace portal piers: slim frame or the wall finish
        pergola=True,
    ),
    "iskandinav": dict(
        roof="gable",
        pitch=35.0,
        overhang=0.32,
        thickness=0.16,
        cover="fx_seam_metal",
        roof_pieces="sheets",  # one metal sheet after the other
        cap="fx_seam_metal",
        soffit="fx_pale_timber",
        fascia="fx_dark_metal",
        wall="fx_dark_cladding",
        accent=None,
        plinth="fx_concrete",
        frame="fx_pale_timber",
        window="casing",
        surround="fx_pale_timber",
        sill="fx_pale_timber",
        shutters=None,
        door="glazed",
        door_colour="fx_pale_timber",
        entrance="porch",
        chimney="flue",
        gutter=True,
        balustrade="slats",  # terrace and balcony railing style
        pier="frame",  # terrace portal piers: slim frame or the wall finish
        pergola=False,
    ),
    "villa": dict(
        villa=True,  # eaves, frame, stone and canopy of villa.py
        roof="flat",
        parapet=0.45,
        parapet_thickness=0.2,
        coping=0.0,
        coping_thickness=0.05,
        rounded=0.0,
        deck="fx_gravel",
        parapet_material="fx_render",
        coping_material="fx_render",
        wall="fx_render",
        accent=None,
        plinth=None,
        frame="fx_bronze",
        window="liner",
        surround="fx_bronze",
        sill="fx_bronze",
        shutters=None,
        door="flush",
        door_colour="fx_teak",
        entrance="blade",
        chimney=None,
        gutter=False,
        balustrade="glass",  # terrace and balcony railing style
        pier="frame",  # terrace portal piers: slim frame or the wall finish
        pergola=False,
    ),
}


# Roof, outside wall and accent colours (sRGB hex) for the Studio picker.
SWATCHES = {
    "modern": ("3a3d40", "eeebe3", "9c6a45"),
    "ege": ("b26a49", "bcaa8e", "4f6f5c"),
    "bodrum": ("c38660", "f5f4ef", "1d4f9a"),
    "iskandinav": ("33373b", "342d28", "d2b48a"),
    "villa": ("eeebe3", "d2c4ab", "8a5632"),
}


def character(look):
    """The character table for a cleaned look, or None when no facade is set."""
    key = (look or {}).get("facade")
    return CHARACTERS.get(key) if key else None


def covered(level):
    """Rooms under a roof: every cell except open terraces."""
    return [r for r in level.get("rooms", []) if r.get("kind") != "terrace"]


def _ring_key(ring):
    return -abs(footprint.area(ring))


def _thickness(level):
    """Half the exterior wall thickness, used to grow the room outline to the wall face."""
    rails = set(level.get("parapets", []))
    ts = [w[4] for i, w in enumerate(level.get("walls", [])) if i not in rails and len(w) > 4]
    return min(0.2, max(ts) / 2) if ts else 0.11


def outline(level, rooms=None):
    """Outer wall-face rings of the covered rooms: (outer, holes), or (None, [])."""
    rooms = covered(level) if rooms is None else rooms
    if not rooms:
        return None, []
    try:
        if footprint.applies(level):
            # Inclined walls: the exact outline already follows the wall faces.
            rails = set(level.get("parapets", []))
            body = dict(
                level, rooms=rooms, walls=[w for i, w in enumerate(level["walls"]) if i not in rails]
            )
            rings = footprint.outline(body)["rings"]
            rings.sort(key=_ring_key)
            return rings[0], rings[1:]
        rings = footprint.outline(dict(level, rooms=rooms, walls=[]))["rings"]
    except (ValueError, KeyError, TypeError, IndexError):
        return None, []
    if not rings:
        return None, []
    rings.sort(key=_ring_key)
    try:
        clean = roofs._prepare(rings[0], rings[1:])
    except (ValueError, TypeError, IndexError):
        return rings[0], rings[1:]
    d = _thickness(level)
    grown = [roofs._offset_ring(r, d) for r in clean]
    if any(g is None or not roofs._ring_simple(g) for g in grown):
        return clean[0], clean[1:]
    return grown[0], grown[1:]


def _subtract(rect, holes):
    x, y, w, d = rect
    pieces = [(x, y, x + w, y + d)]
    for hx, hy, hw, hd in holes:
        out = []
        for a, b, c, e in pieces:
            u, v, p, q = max(a, hx), max(b, hy), min(c, hx + hw), min(e, hy + hd)
            if u >= p or v >= q:
                out.append((a, b, c, e))
                continue
            for part in ((a, b, c, v), (a, q, c, e), (a, v, u, q), (p, v, c, q)):
                if part[2] - part[0] > 1e-6 and part[3] - part[1] > 1e-6:
                    out.append(part)
        pieces = out
    return [(a, b, c - a, e - b) for a, b, c, e in pieces]


def lower_rooms(level, above):
    """Covered cells of ``level`` not under a covered cell of the storey ``above``."""
    if above is None:
        return []
    # Grow the upper cells by its wall thickness so slivers along its walls vanish.
    g = _thickness(above) + 0.05
    upper = [(x - g, y - g, w + 2 * g, d + 2 * g) for x, y, w, d in (r["rect"] for r in covered(above))]
    out = []
    for room in covered(level):
        for piece in _subtract(room["rect"], upper):
            if min(piece[2], piece[3]) > 0.6:
                out.append(dict(room, rect=list(piece)))
    return out


def _centroid(ring):
    xs = [p[0] for p in ring]
    ys = [p[1] for p in ring]
    return sum(xs) / len(xs), sum(ys) / len(ys)


def _lean_pitch(ring, lean, spec):
    """The usual 14 degrees, or less where a deep roof would rise over the sills above it."""
    size = math.hypot(*lean)
    along = [(x * lean[0] + y * lean[1]) / size for x, y in ring]
    # Beside the wall the roof keeps its overhang, up to a corner of it.
    depth = max(along) - min(along) + 1.42 * spec["overhang"]
    rise = max(0.1, LEAN_TOP - spec["thickness"])
    return max(2.0, min(14.0, math.degrees(math.atan(rise / max(0.1, depth)))))


def roof_for(spec, outer, holes, base, lean=None, house=None, role="main"):
    """A ``roofs.Roof`` for one outline; pitched roofs fall back gable -> hip -> flat."""
    kind = spec["roof"]
    if lean is not None and kind != "flat":
        roof = roofs.shed(
            outer, holes, overhang=spec["overhang"], base_height=base,
            pitch=_lean_pitch(outer, lean, spec),
            thickness=spec["thickness"], uphill=lean, house=house,
        )
        if roof.ok:
            return roof
        kind = "hip"
    if kind == "gable":
        roof = roofs.gable(
            outer, holes, overhang=spec["overhang"], pitch=spec["pitch"], base_height=base,
            thickness=spec["thickness"],
        )
        if roof.ok:
            return roof
        kind = "hip"
    if kind == "hip":
        roof = roofs.hip(
            outer, holes, overhang=spec["overhang"], pitch=spec["pitch"], base_height=base,
            thickness=spec["thickness"],
        )
        if roof.ok:
            return roof
    flat = flat_spec(spec, role)
    return roofs.flat(
        outer, holes, base_height=base,
        parapet_height=flat["parapet"],
        parapet_thickness=flat["parapet_thickness"],
        coping_overhang=flat["coping"],
        coping_thickness=flat["coping_thickness"],
        rail_holes=role == "main",
    )


def slab_rings(outer, holes, flat):
    """Rings of the roof slab; ``flat`` when a parapet stands around it.

    The slab's edge then stays just behind the parapet: in one plane they shade each other
    and a grey band runs along the wall.
    """
    rings = [outer, *holes]
    if not flat:
        return rings
    try:
        inside = [roofs._offset_ring(ring, -SLAB_INSET) for ring in roofs._prepare(outer, holes)]
    except (ValueError, TypeError, IndexError):
        return rings
    return rings if None in inside else inside


def flat_spec(spec, role="main"):
    """The parapet and deck of a flat roof; a pitched house has a terrace of its own materials."""
    if spec["roof"] == "flat":
        return spec
    flat = CHARACTERS["modern"]
    if role == "main":
        return flat
    return dict(flat, deck="fx_terracotta_deck", parapet_material=spec["wall"], coping_material=spec["surround"])


def _around(rings, centre):
    """``(outline, hole)`` of a lower storey that reaches out all round the one above, or None."""
    around = [r for r in rings if centre and footprint.inside([r], *centre)]
    return tuple(sorted(around, key=_ring_key)) if len(around) == 2 else None


def plan_roofs(level, spec, above=None):
    """Roofs over one storey: ``[(role, Roof)]`` with role ``main`` or ``lower``.

    ``above`` is the next storey up, or None for the top storey. Heights are
    relative to the storey's own floor.
    """
    z = level["height"]
    out = []
    if above is None:
        outer, holes = outline(level)
        if outer is not None:
            out.append(("main", roof_for(spec, outer, holes, z)))
        return out
    rooms = lower_rooms(level, above)
    if not rooms:
        return out
    try:
        rings = footprint.outline(dict(level, rooms=rooms, walls=[]))["rings"]
    except (ValueError, KeyError, TypeError, IndexError):
        return out
    top_outer, _ = outline(above)
    centre = _centroid(top_outer) if top_outer else None
    # The roof runs into the wall above by a few centimetres, never through it.
    house = roofs._offset_ring(top_outer, -0.04) if top_outer else None
    d = _thickness(level)
    terrace = _around(rings, centre)
    if terrace:
        # Four lean-tos would cut into each other at the corners: a terrace runs round the house.
        outer, hole = (roofs._prepare(ring, [])[0] for ring in terrace)
        outer, hole = roofs._offset_ring(outer, d), roofs._offset_ring(hole, -d / 2)
        if outer and hole:
            kind = "flat" if spec["roof"] == "flat" else "terrace"
            out.append(("lower", roof_for(dict(spec, roof=kind), outer, [hole], z, role="lower")))
            rings = [ring for ring in rings if ring not in terrace]
    for ring in rings:
        if footprint.area(ring) * (1 if footprint.area(ring) > 0 else -1) < LOWER_MIN_AREA:
            continue
        try:
            clean = roofs._prepare(ring, [])[0]
        except (ValueError, TypeError, IndexError):
            continue
        grown = roofs._offset_ring(clean, d)
        if grown is None or not roofs._ring_simple(grown):
            grown = clean
        lean = None
        if centre is not None:
            cx, cy = _centroid(grown)
            lean = (centre[0] - cx, centre[1] - cy)
            if abs(lean[0]) < 1e-6 and abs(lean[1]) < 1e-6:
                lean = None
            elif min(map(abs, lean)) < 0.35 * max(map(abs, lean)):
                # Rows of tiles run along the wall.
                lean = (lean[0], 0.0) if abs(lean[0]) > abs(lean[1]) else (0.0, lean[1])
        out.append(("lower", roof_for(spec, grown, [], z, lean=lean, house=house)))
    return out


def summary(level, spec, above=None):
    """Plain description of the roofs, for logs and tests."""
    return [
        dict(role=role, kind=roof.kind, ok=roof.ok, faces=len(roof.faces), notes=list(roof.notes))
        for role, roof in plan_roofs(level, spec, above)
    ]
