"""Exterior materials for ``look.facade``: stone, tile, plaster, timber, metal. Runs in Blender.

Every material is procedural (no file needed) and built in metres, so it reads
the same at walk-film distance and from the air. Three coordinate frames:

* ``facade``: world position folded onto the wall face (along the face, height),
  continuous across separate wall boxes and the staged opening's masonry.
* ``roof``: the ``RoofUV`` map written by ``blend_exterior`` on every sloped roof
  face (u along the eave, v down the slope), so tile courses and standing seams
  follow each face's downhill direction.
* ``plane``: world x and y, for decks.

Image textures replace a procedural recipe when ``local/assets/exterior-textures.json``
lists one of the recipe's ``SCANS`` and its colour file exists on disk; the
procedural recipe stays the fallback for machines without the cache. Scans are
tinted to the character's colour (as ``blend_materials`` does for interior
scans), scaled by their real tile size and, on walls, sampled twice with an
offset blended by a large noise so big walls do not show the repeat.
"""

import json
import os
from pathlib import Path

import bpy

PACKAGE = Path(__file__).resolve().parents[1]
UV_NAME = "RoofUV"


def rgb(hexcode):
    return tuple(((b / 255 + 0.055) / 1.055) ** 2.4 for b in bytes.fromhex(hexcode))


class Nodes:
    def __init__(self, mat):
        self.tree = mat.node_tree
        self.bsdf = self.tree.nodes.get("Principled BSDF")
        self.x = -1600

    def new(self, kind, **values):
        node = self.tree.nodes.new("ShaderNode" + kind)
        node.location = self.x, 0
        self.x += 4
        for key, value in values.items():
            self.set(node.inputs[key], value)
        return node

    def set(self, socket, value):
        if isinstance(value, bpy.types.NodeSocket):
            self.tree.links.new(value, socket)
        elif isinstance(value, (tuple, list)) and len(value) == 3 and socket.type == "RGBA":
            socket.default_value = (*value, 1)
        else:
            socket.default_value = value

    def math(self, op, a, b=0.0, clamp=False):
        node = self.new("Math")
        node.operation = op
        node.use_clamp = clamp
        self.set(node.inputs[0], a)
        self.set(node.inputs[1], b)
        return node.outputs[0]

    def mad(self, a, b, c):
        node = self.new("Math")
        node.operation = "MULTIPLY_ADD"
        for i, v in enumerate((a, b, c)):
            self.set(node.inputs[i], v)
        return node.outputs[0]

    def smooth(self, lo, hi, value):
        node = self.new("MapRange")
        node.interpolation_type = "SMOOTHSTEP"
        self.set(node.inputs["Value"], value)
        node.inputs["From Min"].default_value = lo
        node.inputs["From Max"].default_value = hi
        return node.outputs[0]

    def remap(self, value, a, b, c, d):
        node = self.new("MapRange")
        self.set(node.inputs["Value"], value)
        node.inputs["From Min"].default_value = a
        node.inputs["From Max"].default_value = b
        node.inputs["To Min"].default_value = c
        node.inputs["To Max"].default_value = d
        node.clamp = True
        return node.outputs[0]

    def vec(self, op, a, b):
        node = self.new("VectorMath")
        node.operation = op
        self.set(node.inputs[0], a)
        self.set(node.inputs[1], b)
        return node.outputs[0]

    def sep(self, v):
        node = self.new("SeparateXYZ")
        self.set(node.inputs[0], v)
        return node.outputs[0], node.outputs[1], node.outputs[2]

    def comb(self, x, y, z=0.0):
        node = self.new("CombineXYZ")
        for i, v in enumerate((x, y, z)):
            self.set(node.inputs[i], v)
        return node.outputs[0]

    def noise(self, vector, scale, detail=3.0, rough=0.55, distortion=0.0):
        node = self.new("TexNoise", Scale=scale, Detail=detail, Roughness=rough, Distortion=distortion)
        self.set(node.inputs["Vector"], vector)
        return node.outputs["Fac"]

    def voronoi(self, vector, scale, feature="F1", randomness=1.0):
        node = self.new("TexVoronoi", Scale=scale, Randomness=randomness)
        node.feature = feature
        self.set(node.inputs["Vector"], vector)
        return node.outputs

    def white(self, vector):
        node = self.new("TexWhiteNoise")
        node.noise_dimensions = "3D"
        self.set(node.inputs["Vector"], vector)
        return node.outputs["Value"]

    def ramp(self, fac, stops, constant=False):
        node = self.new("ValToRGB")
        if constant:
            node.color_ramp.interpolation = "CONSTANT"
        elems = node.color_ramp.elements
        while len(elems) < len(stops):
            elems.new(0.5)
        for elem, (pos, color) in zip(elems, stops):
            elem.position = pos
            elem.color = (*(rgb(color) if isinstance(color, str) else color), 1)
        self.set(node.inputs[0], fac)
        return node.outputs[0]

    def mix(self, fac, a, b, blend="MIX"):
        node = self.new("Mix")
        node.data_type = "RGBA"
        node.blend_type = blend
        self.set(node.inputs[0], fac)
        first, second = [s for s in node.inputs if s.type == "RGBA"][:2]
        self.set(first, a if not isinstance(a, str) else rgb(a))
        self.set(second, b if not isinstance(b, str) else rgb(b))
        return next(s for s in node.outputs if s.type == "RGBA")

    def scale_color(self, color, fac):
        return self.vec("MULTIPLY", color, self.comb(fac, fac, fac))

    def floor(self, v):
        return self.math("FLOOR", v)

    def fract(self, v):
        return self.math("FRACT", v)


# ---------------------------------------------------------------- coordinates


def facade_coords(n):
    """(along, up) in metres on any wall face; (x, y) on horizontal faces."""
    geo = n.new("NewGeometry")
    x, y, z = n.sep(geo.outputs["Position"])
    nx, ny, nz = n.sep(geo.outputs["Normal"])
    ax, ay, az = (n.math("ABSOLUTE", c) for c in (nx, ny, nz))
    flat = n.math("GREATER_THAN", az, 0.7)
    wall = n.math("SUBTRACT", 1.0, flat)
    # Faces looking along y run along x; faces looking along x run along y.
    facing_y = n.math("GREATER_THAN", ay, ax)
    along = n.math("ADD", n.math("MULTIPLY", x, facing_y),
                   n.math("MULTIPLY", y, n.math("SUBTRACT", 1.0, facing_y)))
    u = n.math("ADD", n.math("MULTIPLY", along, wall), n.math("MULTIPLY", x, flat))
    v = n.math("ADD", n.math("MULTIPLY", z, wall), n.math("MULTIPLY", y, flat))
    return u, v


def roof_coords(n):
    uv = n.new("UVMap")
    uv.uv_map = UV_NAME
    u, v, _ = n.sep(uv.outputs["UV"])
    return u, v


def plane_coords(n):
    geo = n.new("NewGeometry")
    x, y, _ = n.sep(geo.outputs["Position"])
    return x, y


def object_coords(n):
    tc = n.new("TexCoord")
    return tc.outputs["Object"]


# ---------------------------------------------------------------- recipes
# Each returns (color socket, roughness, height socket or None, bump strength, bump distance).


def _render(n, base, lump, tone=0.03):
    u, v = facade_coords(n)
    p = n.comb(u, v)
    blotch = n.noise(p, 0.9, 3)
    color = n.scale_color(rgb(base), n.remap(blotch, 0.3, 0.7, 1 - tone, 1 + tone))
    fine = n.noise(p, 140, 2)
    big = n.noise(p, 3.2, 4)
    height = n.math("ADD", n.math("MULTIPLY", fine, 0.35), n.math("MULTIPLY", big, lump))
    return color, 0.9, height, 0.22 + lump, 0.004


def render(n):
    return _render(n, "eeebe3", 0.0, 0.025)


def whitewash(n):
    color, rough, height, strength, dist = _render(n, "f5f4ef", 0.9, 0.04)
    return color, 0.93, height, 0.5, 0.02


def stone(n):
    u, v = facade_coords(n)
    warp = n.noise(n.comb(u, v), 1.7, 2)
    wu = n.math("ADD", u, n.math("MULTIPLY", n.math("SUBTRACT", warp, 0.5), 0.12))
    p = n.comb(wu, n.math("MULTIPLY", v, 1.65), 0.0)
    edge = n.voronoi(p, 2.7, "DISTANCE_TO_EDGE", 1.0)["Distance"]
    cell = n.voronoi(p, 2.7, "F1", 1.0)["Color"]
    r, g, b = n.sep(cell)
    tone = n.ramp(r, [(0.0, "a8957a"), (0.2, "c4b293"), (0.4, "8f7f69"), (0.6, "cbbd9f"),
                      (0.8, "b09a7a"), (1.0, "9a8b74")])
    grain = n.noise(n.comb(u, v), 22, 4)
    tone = n.scale_color(tone, n.remap(grain, 0.3, 0.7, 0.86, 1.1))
    dirt = n.noise(n.comb(u, v), 0.6, 2)
    tone = n.scale_color(tone, n.remap(dirt, 0.35, 0.65, 0.9, 1.04))
    joint = n.smooth(0.03, 0.08, edge)
    color = n.mix(joint, "cfc5b0", tone)
    shade = n.scale_color(color, n.remap(edge, 0.0, 0.06, 0.5, 1.0))
    bulge = n.math("SQRT", n.smooth(0.0, 0.3, edge))
    height = n.math("ADD", n.math("MULTIPLY", bulge, 0.8), n.math("MULTIPLY", grain, 0.2))
    return shade, 0.9, height, 0.9, 0.035


def limestone(n):
    u, v = facade_coords(n)
    p = n.comb(u, v)
    color = n.scale_color(rgb("e4dac6"), n.remap(n.noise(p, 2.5, 3), 0.3, 0.7, 0.93, 1.05))
    pits = n.voronoi(p, 70, "F1")["Distance"]
    height = n.math("ADD", n.noise(p, 30, 4), n.math("MULTIPLY", pits, 0.4))
    return color, 0.86, height, 0.25, 0.004


def _piece(tones, spots, grit, bump):
    """A finish for pieces that are laid one by one: each has its own tone and its own marks."""

    def recipe(n):
        pick = n.new("ObjectInfo").outputs["Random"]
        tone = n.ramp(pick, [(k / len(tones), c) for k, c in enumerate(tones)], constant=True)
        place = n.vec("ADD", n.new("NewGeometry").outputs["Position"],
                      n.vec("MULTIPLY", n.comb(pick, pick, pick), (31.0, 17.0, 47.0)))
        large, small = n.noise(place, spots, 6, 0.67), n.noise(place, grit, 6, 0.7)
        tone = n.scale_color(tone, n.remap(large, 0.28, 0.76, 0.64, 1.18))
        tone = n.scale_color(tone, n.remap(small, 0.3, 0.7, 0.88, 1.09))
        if bump.get("aged"):
            fac, colour = bump["aged"]
            tone = n.mix(n.math("MULTIPLY", n.smooth(0.6, 0.75, n.noise(place, spots * 0.7, 5, 0.65)), fac), tone, colour)
        height = n.math("ADD", n.math("MULTIPLY", large, 0.8), n.math("MULTIPLY", small, 0.5))
        return tone, bump.get("rough", 0.87), height, bump["strength"], bump["depth"]

    return recipe


# Burnt clay, eight firings from pale to dark, with a little lichen.
clay_tile = _piece(("a5623f", "b57850", "945236", "bd8a65", "a96a47", "88492f", "b5805b", "73432d"),
                   9, 48, dict(strength=0.5, depth=0.004, aged=(0.35, "8f8a72")))
laid_stone = _piece(("cdb991", "dccdaa", "bba27a", "d2c19c", "ab9570", "e2d6b8", "c6ae83", "9d8866", "d6c49e"),
                    5.5, 30, dict(strength=0.75, depth=0.008, aged=(0.4, "a9713f")))
corner_stone = _piece(("e4dac2", "dccfb2", "e9e0cc", "d5c6a6", "e2d6bb", "ddd0b4", "eae2d0", "d8caac"),
                      5.5, 30, dict(strength=0.6, depth=0.006))
# Coated steel: matt, so that it stays grey under a blue sky.
sheet_metal = _piece(("3a3a39", "3f3f3d", "353534", "3c3b3a"), 1.4, 30, dict(strength=0.12, depth=0.01, rough=0.62))
laid_brick = _piece(("98543a", "844632", "a8674c", "8d4d37", "b27558", "743c2b"),
                    9, 60, dict(strength=0.6, depth=0.004))


def clay_cap(n):
    p = object_coords(n)
    color = n.scale_color(rgb("b8633f"), n.remap(n.noise(p, 3, 3), 0.3, 0.7, 0.8, 1.08))
    return color, 0.7, n.noise(p, 25, 3), 0.2, 0.003


def seam_metal(n):
    u, v = roof_coords(n)
    S = 0.46
    fu = n.fract(n.math("DIVIDE", u, S))
    dist = n.math("MULTIPLY", n.math("MINIMUM", fu, n.math("SUBTRACT", 1.0, fu)), S)
    seam = n.math("SUBTRACT", 1.0, n.smooth(0.004, 0.02, dist))
    canning = n.noise(n.comb(n.math("MULTIPLY", u, 0.7), n.math("MULTIPLY", v, 0.25)), 2.0, 2)
    tone = n.scale_color(rgb("3a3a39"), n.remap(canning, 0.3, 0.7, 0.88, 1.12))
    color = n.mix(n.math("MULTIPLY", seam, 0.7), tone, "5f5f5d")
    height = n.math("ADD", seam, n.math("MULTIPLY", canning, 0.06))
    return color, 0.6, height, 1.0, 0.03


def _boards(n, width, base, spread, batten, grain_scale, groove):
    u, v = facade_coords(n)
    cu = n.math("DIVIDE", u, width)
    index, fu = n.floor(cu), n.fract(cu)
    pick = n.white(n.comb(index, 0.0, 0.0))
    tone = n.scale_color(rgb(base), n.remap(pick, 0.0, 1.0, 1 - spread, 1 + spread))
    streak = n.noise(n.comb(n.math("MULTIPLY", u, grain_scale), n.math("MULTIPLY", v, 0.9),
                            n.math("MULTIPLY", index, 7.0)), 1.0, 6, 0.6, 0.6)
    tone = n.scale_color(tone, n.remap(streak, 0.25, 0.75, 0.82, 1.15))
    edge = n.math("MINIMUM", fu, n.math("SUBTRACT", 1.0, fu))
    if batten:
        raised = n.math("SUBTRACT", 1.0, n.smooth(batten * 0.5, batten * 0.5 + 0.03, edge))
        height = n.math("ADD", raised, n.math("MULTIPLY", streak, 0.08))
        tone = n.scale_color(tone, n.remap(edge, batten * 0.5, batten * 0.5 + 0.04, 1.15, 0.72))
    else:
        cut = n.smooth(0.0, groove, edge)
        height = n.math("ADD", cut, n.math("MULTIPLY", streak, 0.08))
        tone = n.scale_color(tone, n.remap(cut, 0.0, 1.0, 0.35, 1.0))
    return tone, height


def dark_cladding(n):
    tone, height = _boards(n, 0.16, "3a322c", 0.2, 0.2, 45, 0.0)
    return tone, 0.8, height, 0.6, 0.012


def cedar(n):
    tone, height = _boards(n, 0.095, "9c6a45", 0.16, 0.0, 60, 0.07)
    return tone, 0.62, height, 0.5, 0.005


def concrete(n):
    u, v = facade_coords(n)
    p = n.comb(u, v)
    tone = n.scale_color(rgb("aeaba4"), n.remap(n.noise(p, 1.8, 4), 0.3, 0.7, 0.9, 1.08))
    pores = n.voronoi(p, 90, "F1")["Distance"]
    return tone, 0.88, n.math("ADD", n.noise(p, 40, 3), pores), 0.25, 0.003


def gravel(n):
    x, y = plane_coords(n)
    p = n.comb(x, y)
    cells = n.voronoi(p, 55, "F1")
    r, g, b = n.sep(cells["Color"])
    tone = n.ramp(r, [(0.0, "7a766f"), (0.4, "928e86"), (0.7, "6b6761"), (1.0, "a29d94")])
    tone = n.scale_color(tone, n.remap(n.noise(p, 0.8, 2), 0.3, 0.7, 0.85, 1.08))
    return tone, 0.95, n.math("SUBTRACT", 1.0, cells["Distance"]), 0.7, 0.008


def paver(n):
    """Light cast-stone roof pavers; each slab is its own box, so only the stone is drawn."""
    x, y = plane_coords(n)
    p = n.comb(x, y)
    tone = n.scale_color(rgb("c9c5bc"), n.remap(n.noise(p, 2.5, 3), 0.3, 0.7, 0.9, 1.06))
    return tone, 0.85, n.noise(p, 60, 2), 0.2, 0.002


def terracotta_deck(n):
    x, y = plane_coords(n)
    S = 0.33
    cx, cy = n.math("DIVIDE", x, S), n.math("DIVIDE", y, S)
    fx, fy = n.fract(cx), n.fract(cy)
    ex = n.math("MINIMUM", fx, n.math("SUBTRACT", 1.0, fx))
    ey = n.math("MINIMUM", fy, n.math("SUBTRACT", 1.0, fy))
    joint = n.smooth(0.0, 0.03, n.math("MINIMUM", ex, ey))
    pick = n.white(n.comb(n.floor(cx), n.floor(cy), 1.0))
    tone = n.ramp(pick, [(0.0, "c08159"), (0.5, "cd8f66"), (1.0, "b27552")])
    tone = n.scale_color(tone, n.remap(n.noise(n.comb(x, y), 1.1, 3), 0.3, 0.7, 0.85, 1.06))
    color = n.mix(joint, "e6ddd0", tone)
    return color, 0.8, joint, 0.4, 0.004


def _paint(base, rough=0.5, wear=0.0):
    def recipe(n):
        p = object_coords(n)
        tone = n.scale_color(rgb(base), n.remap(n.noise(p, 6, 3), 0.3, 0.7, 0.93, 1.05))
        if wear:
            chips = n.smooth(0.66, 0.7, n.noise(p, 9, 5))
            tone = n.mix(n.math("MULTIPLY", chips, wear), tone, "8b6f50")
        return tone, rough, n.noise(p, 40, 3), 0.12, 0.002

    return recipe


def _wood(base, rough=0.55, spread=0.12):
    def recipe(n):
        p = object_coords(n)
        x, y, z = n.sep(p)
        grain = n.noise(n.comb(n.math("MULTIPLY", x, 30), n.math("MULTIPLY", y, 30), z), 1.6, 6, 0.6, 0.8)
        tone = n.scale_color(rgb(base), n.remap(grain, 0.25, 0.75, 1 - spread, 1 + spread))
        return tone, rough, grain, 0.18, 0.002

    return recipe


RECIPES = {
    "fx_render": (render, 0.0),
    "fx_whitewash": (whitewash, 0.0),
    "fx_stone": (stone, 0.0),
    "fx_limestone": (limestone, 0.0),
    "fx_clay_tile": (clay_tile, 0.0),
    "fx_laid_stone": (laid_stone, 0.0),
    "fx_corner_stone": (corner_stone, 0.0),
    "fx_laid_brick": (laid_brick, 0.0),
    "fx_sheet_metal": (sheet_metal, 0.0),
    "fx_underlay": (_paint("2b2622", 0.95), 0.0),
    "fx_clay_cap": (clay_cap, 0.0),
    "fx_seam_metal": (seam_metal, 0.0),
    "fx_dark_cladding": (dark_cladding, 0.0),
    "fx_cedar": (cedar, 0.0),
    "fx_concrete": (concrete, 0.0),
    "fx_gravel": (gravel, 0.0),
    "fx_paver": (paver, 0.0),
    "fx_terracotta_deck": (terracotta_deck, 0.0),
    "fx_anthracite": (_paint("2b2d2f", 0.42), 0.35),
    "fx_metal": (_paint("3a3d40", 0.34), 0.6),
    "fx_dark_metal": (_paint("2d2d2c", 0.55), 0.1),
    "fx_white_frame": (_paint("f1f0eb", 0.42), 0.0),
    "fx_shutter_green": (_paint("4f6f5c", 0.55, 0.5), 0.0),
    "fx_bodrum_blue": (_paint("1d4f9a", 0.45, 0.25), 0.0),
    "fx_oak_frame": (_wood("7e5d3d", 0.5), 0.0),
    "fx_old_oak": (_wood("5e4430", 0.6, 0.18), 0.0),
    "fx_timber_soffit": (_wood("6a4a31", 0.6), 0.0),
    "fx_pale_timber": (_wood("d2b48a", 0.5, 0.08), 0.0),
}

# Image texture sets (ids in local/assets/exterior-textures.json) that may replace a
# recipe, the colour the scan is tinted to, how much of the scan's own contrast is kept,
# the coordinates and whether the scan is turned a quarter (planks running vertically).
SCANS = {
    "fx_stone": (("rustic_stone_wall", "stacked_stone_wall"), "bcaa8e", 0.9, "facade", False),
    "fx_whitewash": (("Plaster001", "clay_plaster"), "f4f2ec", 0.35, "facade", False),
    "fx_render": (("Plaster001",), "eeebe3", 0.25, "facade", False),
    "fx_limestone": (("clay_plaster",), "e2d8c4", 0.6, "facade", False),
    "fx_dark_cladding": (("dark_planks", "WoodSiding009"), "342d28", 0.85, "facade", True),
    "fx_cedar": (("WoodSiding009",), "9c6a45", 0.8, "facade", True),
    "fx_concrete": (("concrete_wall_001",), "aeaba4", 0.7, "facade", False),
}


# Repeat widths (m) for sets whose index gives none.
SIZES = {"Plaster001": 2.0, "WoodSiding009": 2.2}
# How much of a scan's relief a recipe keeps, where the whole of it is too coarse: a
# whitewashed wall is brushed smooth many times over.
RELIEF = {("fx_whitewash", "clay_plaster"): 0.3}


def asset_root():
    return PACKAGE.parent / "local" / "assets"


_INDEX = {}


def _index():
    """Texture sets from the optional cache index, keyed by id. {} when absent."""
    if "sets" in _INDEX:
        return _INDEX["sets"]
    sets = {}
    file = Path(os.environ.get("PLANFILM_ASSETS", asset_root())) / "exterior-textures.json"
    try:
        data = json.loads(file.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        data = None
    entries = []
    if isinstance(data, list):
        entries = data
    elif isinstance(data, dict):
        found = data.get("sets", data.get("textures", data))
        if isinstance(found, dict):
            entries = [dict(v, id=v.get("id", k)) for k, v in found.items() if isinstance(v, dict)]
        elif isinstance(found, list):
            entries = found
    for entry in entries:
        if isinstance(entry, dict) and isinstance(entry.get("id"), str):
            sets[entry["id"]] = (entry, file.parent)
    _INDEX["sets"] = sets
    return sets


def _map(entry, base, roles):
    maps = entry.get("maps") if isinstance(entry.get("maps"), dict) else entry
    for role in roles:
        value = maps.get(role)
        if isinstance(value, dict):
            value = value.get("path")
        if not isinstance(value, str):
            continue
        for root in (base, base.parent, base.parent.parent):
            path = (root / value).resolve()
            if path.is_file():
                return path
    return None


def _size(entry):
    for key in ("tile_size_m", "tile_m", "size_m", "tile_size", "size", "real_size_m"):
        value = entry.get(key)
        if isinstance(value, (list, tuple)) and value:
            value = value[0]
        if isinstance(value, (int, float)) and 0.05 <= value <= 50:
            return float(value)
    return None


def scan_for(name):
    """(paths by role, tile size in m, set id) for the first available scan, else None."""
    if name not in SCANS:
        return None
    sets = _index()
    for key in SCANS[name][0]:
        if key not in sets:
            continue
        entry, base = sets[key]
        color = _map(entry, base, ("color", "colour", "diffuse", "albedo", "basecolor", "Color"))
        if color is None:
            continue
        paths = dict(color=color)
        for role, names in (("roughness", ("roughness", "rough", "Roughness")),
                            ("height", ("height", "displacement", "disp", "Displacement"))):
            path = _map(entry, base, names)
            if path:
                paths[role] = path
        return paths, _size(entry) or SIZES.get(key, 2.0), key
    return None


def _image(path, color):
    image = bpy.data.images.load(str(path), check_existing=True)
    if not color:
        image.colorspace_settings.name = "Non-Color"
    return image


USED = set()


def _scanned(n, name, paths, size):
    from .blend_materials import mean_rgb

    _, tint, keep, frame, turn = SCANS[name]
    u, v = roof_coords(n) if frame == "roof" else facade_coords(n)
    if frame == "roof":
        v = n.math("MULTIPLY", v, -1.0)  # image up is up the slope
    if turn:
        u, v = v, u
    uv = n.comb(n.math("DIVIDE", u, size), n.math("DIVIDE", v, size))

    def sample(path, vector, color):
        tex = n.new("TexImage")
        tex.image = _image(path, color)
        tex.extension = "REPEAT"
        n.set(tex.inputs["Vector"], vector)
        return tex.outputs["Color"]

    vectors = [uv]
    if frame == "facade" and not turn:
        # A second, shifted sampling blended in by a large noise hides the repeat.
        shifted = n.vec("ADD", n.vec("MULTIPLY", uv, (0.97, 0.97, 1.0)), (0.437, 0.291, 0.0))
        vectors.append(shifted)
        blend = n.smooth(0.42, 0.58, n.noise(n.comb(u, v), 0.18, 2))
    image = _image(paths["color"], True)
    gain = tuple(t / m for t, m in zip(rgb(tint), mean_rgb(image)))
    colors = [n.vec("MULTIPLY", sample(paths["color"], vec, True), gain) for vec in vectors]
    color = colors[0] if len(colors) == 1 else n.mix(blend, colors[0], colors[1])
    color = n.mix(keep, rgb(tint), color)
    tone = n.remap(n.noise(n.comb(u, v), 0.35, 2), 0.3, 0.7, 0.92, 1.06)
    color = n.scale_color(color, tone)
    rough, height = 0.8, None
    if "roughness" in paths:
        rough = sample(paths["roughness"], vectors[0], False)
    if "height" in paths:
        heights = [sample(paths["height"], vec, False) for vec in vectors]
        height = heights[0] if len(heights) == 1 else n.mix(blend, heights[0], heights[1])
    return color, rough, height, 0.8, 0.02 * size / 2


# Plastered by hand: how deep the wall waves, and how much weather it shows.
PLASTER = {"fx_whitewash": (0.022, 0.16), "fx_render": (0.010, 0.10)}


def _worked(n, name, color):
    """Weathered colour and the soft waves of a hand-plastered wall in raking light."""
    depth, weather = PLASTER[name]
    u, v = facade_coords(n)
    p = n.comb(u, v)
    # Rain leaves faint runs down the wall, the ground splashes its foot.
    runs = n.noise(n.comb(n.math("MULTIPLY", u, 5.0), n.math("MULTIPLY", v, 0.35)), 1.0, 4, 0.6)
    patches = n.noise(p, 0.9, 4, 0.6)
    foot = n.math("MULTIPLY", n.remap(v, 0.0, 0.7, 1.0, 0.0), n.remap(n.noise(p, 3.5, 5, 0.65), 0.3, 0.7, 0.2, 1.0))
    aged = n.math("ADD", n.math("MULTIPLY", n.smooth(0.5, 0.78, runs), 0.5), n.math("MULTIPLY", n.smooth(0.45, 0.8, patches), 0.5))
    aged = n.math("MULTIPLY", n.math("ADD", aged, n.math("MULTIPLY", foot, 1.6)), weather, clamp=True)
    color = n.mix(aged, color, "a3937a")
    waves = n.math("ADD", n.noise(p, 2.6, 3, 0.5), n.math("MULTIPLY", n.noise(p, 13, 4, 0.6, 0.6), 0.16))
    bump = n.new("Bump", Strength=0.85, Distance=depth)
    n.set(bump.inputs["Height"], waves)
    return color, bump.outputs["Normal"]


def build(name):
    """A new material ``name`` with a Principled BSDF fed by its recipe."""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    n = Nodes(mat)
    recipe, metallic = RECIPES[name]
    scan = scan_for(name)
    if scan:
        paths, size, key = scan
        color, rough, height, strength, distance = _scanned(n, name, paths, size)
        distance *= RELIEF.get((name, key), 1.0)
        USED.add(key)
        mat["planfilm_scan"] = key
        print("PlanFilm: exterior texture", key, "for", name)
    else:
        color, rough, height, strength, distance = recipe(n)
    normal = None
    if name in PLASTER:
        color, normal = _worked(n, name, color)
    n.set(n.bsdf.inputs["Base Color"], color)
    n.set(n.bsdf.inputs["Roughness"], rough)
    n.bsdf.inputs["Metallic"].default_value = metallic
    if height is not None:
        bump = n.new("Bump", Strength=strength, Distance=distance)
        n.set(bump.inputs["Height"], height)
        if normal:
            n.set(bump.inputs["Normal"], normal)
        normal = bump.outputs["Normal"]
    if normal:
        n.set(n.bsdf.inputs["Normal"], normal)
    # A flat viewport/export colour close to the shaded average.
    sample = {"fx_stone": "bcaa8e", "fx_clay_tile": "b86a45", "fx_seam_metal": "3a3a39",
              "fx_dark_cladding": "2f2925", "fx_cedar": "9c6a45", "fx_whitewash": "f5f4ef",
              "fx_render": "eeebe3", "fx_gravel": "99958d", "fx_terracotta_deck": "c38660"}.get(name)
    if sample:
        mat.diffuse_color = (*rgb(sample), 1)
    return mat


# Dark finishes that would read as a black shape against a dusk or night sky.
DARK = ("fx_dark_cladding", "fx_sheet_metal", "fx_seam_metal", "fx_dark_metal", "fx_anthracite")
# How much their albedo is lifted under the look.light presets of the evening.
EVENING = {"dusk": 1.45, "night": 2.2}


def ensure(model, name):
    """Add the material to ``model.materials`` once and return its name."""
    if name not in model.materials:
        mat = build(name)
        light = (getattr(model, "look", None) or {}).get("light")
        if name in DARK and light in EVENING:
            lift(mat, EVENING[light])
        model.materials[name] = mat
    return name


def lift(mat, factor):
    """Scale the base colour (and lower the roughness a little) so form survives low light."""
    tree = mat.node_tree
    bsdf = next((n for n in tree.nodes if n.type == "BSDF_PRINCIPLED"), None)
    if bsdf is None:
        return
    socket = bsdf.inputs["Base Color"]
    if socket.is_linked:
        source = socket.links[0].from_socket
        scale = tree.nodes.new("ShaderNodeVectorMath")
        scale.operation = "SCALE"
        scale.inputs["Scale"].default_value = factor
        tree.links.new(source, scale.inputs[0])
        tree.links.new(scale.outputs[0], socket)
    else:
        socket.default_value = tuple(min(1.0, c * factor) for c in socket.default_value[:3]) + (1.0,)
    rough = bsdf.inputs["Roughness"]
    if not rough.is_linked:
        rough.default_value *= 0.85
    mat["planfilm_evening"] = factor
