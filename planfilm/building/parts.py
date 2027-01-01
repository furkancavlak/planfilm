"""Single parts of a facade (``look.parts``): what each choice changes in a character.

Standard library only. ``facades.CHARACTERS`` names whole houses; ``compose`` puts other parts
into one of them and returns a complete table. The choices and their labels stand in
``materials/looks.py`` (``PARTS`` and ``COLOURS``). A material may carry a colour of its own:
``fx_render@d9c2a0``.
"""

# What the parts in front of the walls (villa.py, fronts.py) are made of, and which are built.
KIT = dict(
    eaves=False,  # wide slab in place of a parapet
    frame=False,  # deep frame round the glass of the upper storey
    stone=False,  # cladding round the entrance and on the side wall at its corner
    canopy=False,  # blade over the front door
    front=None,  # "arcade", "veranda", "columns", "portico" or "pergola"
    gable=False,  # a gable on the front of the main roof, over the portico where there is one
    slats=False,  # upright timber over wide stretches of blank wall
    trim=False,  # string courses, cornice and corner stones
    white="fx_render", timber="fx_teak", dark="fx_bronze", slabs="fx_travertine",
    slab=(1.2, 0.6),  # size of a slab of the cladding; None for one sheet
    masonry="fx_render",  # piers, arches, columns, string courses
    order=None,  # columns, balustrade and string courses where they differ from the masonry
    posts=None,  # posts and beams of a veranda or pergola; None for the timber
    lean="fx_seam_metal",  # roof of a veranda
)

# Every key a renderer may ask for, so that any mixture of parts is complete.
BASE = dict(
    roof="flat", pitch=24.0, overhang=0.45, thickness=0.18, cover="fx_clay_tile", roof_pieces=None,
    cap="fx_clay_cap", soffit="fx_timber_soffit", fascia="fx_dark_metal",
    parapet=0.5, parapet_thickness=0.2, coping=0.0, coping_thickness=0.05, rounded=0.0,
    deck="fx_gravel", parapet_material="fx_render", coping_material="fx_render",
    wall="fx_render", wall_pieces=None, relief=0.0, accent=None, plinth=None,
    frame="fx_bronze", window="liner", surround="fx_limestone", sill="fx_limestone",
    shutters=None, shutter_colour="fx_shutter_green", door="flush", door_colour="fx_teak",
    entrance="step", chimney=None, gutter=False, balustrade="glass", pier="wall", pergola=False,
    glass="plan", garden=None, panes="plain",
)

WALL = {
    "plaster": dict(wall="fx_render"),
    "whitewash": dict(wall="fx_whitewash", soft=0.045),
    "stone": dict(wall="fx_stone", wall_pieces="stones", relief=0.03),
    "limestone": dict(wall="fx_ashlar"),
    "brick": dict(wall="fx_brick"),
    "timber": dict(wall="fx_cedar"),
    "boards": dict(wall="fx_boards"),
    "concrete": dict(wall="fx_cast_concrete"),
}
COVER = {
    "clay": dict(cover="fx_clay_tile", roof_pieces="tiles", cap="fx_clay_cap"),
    "slate": dict(cover="fx_slate", roof_pieces="slates", cap="fx_slate"),
    "metal": dict(cover="fx_seam_metal", roof_pieces="sheets", cap="fx_seam_metal"),
}
FEATURE = {
    "stone": dict(slabs="fx_stone", slab=None),
    "travertine": dict(slabs="fx_travertine", slab=(1.2, 0.6)),
    "slate": dict(slabs="fx_basalt", slab=(1.2, 0.3)),
    "timber": dict(slabs="fx_cedar", slab=None),
    "brick": dict(slabs="fx_brick", slab=None),
    "concrete": dict(slabs="fx_cast_concrete", slab=(2.4, 1.2)),
}
SLOPE = {"low": 17.0, "medium": 26.0, "steep": 40.0}
OVERHANG = {"short": 0.35, "deep": 1.1}
# The scanned frame colours; any other colour is painted on the same joinery.
PAINT = {"frame_colour": "fx_metal", "door_colour": "fx_metal", "shutter_colour": "fx_white_frame"}


def tinted(name, colour):
    """The material ``name`` in another colour."""
    return f"{name.split('@')[0]}@{colour}"


def plain(name):
    """The recipe of a material name, without its colour."""
    return name.split("@")[0]


def _dark(colour):
    """Whether a colour is darker than a middle grey, by eye."""
    red, green, blue = (int(colour[k:k + 2], 16) for k in (0, 2, 4))
    return 0.299 * red + 0.587 * green + 0.114 * blue < 90


def _roof(out, kit, picked):
    roof = picked.get("roof")
    if roof:
        out["roof"] = "flat" if roof == "eaves" else roof
        kit["eaves"] = roof == "eaves"
        if roof in ("hip", "gable") and not out.get("roof_pieces"):
            out.update(COVER["clay" if roof == "hip" else "metal"])
        if roof == "gable" and "slope" not in picked:
            out["pitch"] = max(out["pitch"], 35.0)
        if roof in ("hip", "gable"):
            kit["frame"] = False
    if "cover" in picked:
        out.update(COVER[picked["cover"]])
    if "slope" in picked:
        out["pitch"] = SLOPE[picked["slope"]]
    if "overhang" in picked:
        out["overhang"] = OVERHANG[picked["overhang"]]
    if "roof_colour" in picked:
        out["cover"] = tinted(out["cover"], picked["roof_colour"])
        out["cap"] = tinted(out["cap"], picked["roof_colour"])
        if plain(out["cover"]) == kit["lean"]:
            kit["lean"] = out["cover"]


def _wall(out, kit, picked):
    if "wall" in picked:
        for key, usual in (("wall_pieces", None), ("relief", 0.0), ("soft", 0.0), ("accent", None)):
            out[key] = usual
        out.update(WALL[picked["wall"]])
    if "wall_colour" in picked:
        out["wall"] = tinted(out["wall"], picked["wall_colour"])
        if _dark(picked["wall_colour"]) and out["fascia"] == "fx_white_frame":
            out["fascia"] = "fx_dark_metal"  # no white line round the roof of a black house
    if "wall" in picked or "wall_colour" in picked:
        # What is plastered with the wall follows it; stone and brick end under a plain coping.
        out["parapet_material"] = out["wall"]
        out["coping_material"] = out["wall"] if plain(out["wall"]) in ("fx_render", "fx_whitewash") else "fx_metal"
        smooth = plain(out["wall"]) in ("fx_render", "fx_whitewash", "fx_ashlar", "fx_cast_concrete")
        kit["white"] = kit["masonry"] = out["wall"] if smooth else "fx_render"


def _front(out, kit, picked):
    if "feature" in picked:
        kit["stone"] = picked["feature"] != "none"
        out["accent"] = None
        kit.update(FEATURE.get(picked["feature"], {}))
    if "feature_colour" in picked:
        kit["slabs"] = tinted(kit["slabs"], picked["feature_colour"])
    if "front" in picked:
        front = picked["front"]
        kit["frame"] = front == "frame"
        kit["front"] = front if front not in ("none", "frame") else None
        out["pergola"] = False
    if "gable" in picked:
        kit["gable"] = picked["gable"] == "front"
    if "front_colour" in picked:
        kit["order"] = tinted("fx_render", picked["front_colour"])
        kit["posts"] = tinted("fx_white_frame", picked["front_colour"])
    if "slats" in picked:
        kit["slats"] = picked["slats"] == "timber"
    if "trim" in picked:
        kit["trim"] = picked["trim"] == "classic"
    if "canopy" in picked:
        kit["canopy"] = picked["canopy"] == "slab"
        out["entrance"] = "porch" if picked["canopy"] == "porch" else "step"


def _openings(out, kit, picked):
    if "window" in picked:
        out["window"] = {"slim": "liner"}.get(picked["window"], picked["window"])
        if picked["window"] == "deep":
            out["surround"] = out["sill"] = kit["masonry"]
        elif picked["window"] == "casing":
            out["surround"] = out["sill"] = "fx_white_frame"
    for key in ("frame_colour", "door_colour", "shutter_colour"):
        if key in picked:
            out[{"frame_colour": "frame"}.get(key, key)] = tinted(PAINT[key], picked[key])
    if "frame_colour" in picked:
        kit["dark"] = out["frame"]
        if out["window"] == "liner":
            out["sill"] = out["frame"]
    if "shutters" in picked:
        out["shutters"] = None if picked["shutters"] == "none" else picked["shutters"]
    for key, name in (("glass", "glass"), ("panes", "panes"), ("door", "door"), ("railing", "balustrade")):
        if key in picked:
            out[name] = picked[key]
    if "chimney" in picked:
        out["chimney"] = None if picked["chimney"] == "none" else picked["chimney"]


def compose(spec, picked):
    """A complete character: ``spec`` with the parts of ``look.parts``. ``spec`` is not changed."""
    out = {**BASE, **spec}
    kit = {**KIT, **(spec.get("kit") or {})}
    for step in (_roof, _wall, _front, _openings):
        step(out, kit, picked)
    if "head" in picked:
        out["head"] = picked["head"]
    if "upper" in picked or "upper_colour" in picked:
        finish = WALL.get(picked.get("upper"), out)
        name = finish["wall"]
        out["upper"] = tinted(name, picked["upper_colour"]) if "upper_colour" in picked else name
        if out["upper"] != out["wall"]:
            out["upper_finish"] = dict(wall=out["upper"], wall_pieces=finish.get("wall_pieces"),
                                       relief=finish.get("relief", 0.0), soft=finish.get("soft", 0.0))
    # A table without any of these parts builds no house of villa.py.
    built = any(kit[key] for key in ("eaves", "frame", "stone", "canopy", "front", "gable", "slats", "trim"))
    out["kit"] = kit if built or out["glass"] == "tall" else None
    return out


def storey(spec, ground):
    """Keep the ground-floor kit, changing only the finish above it."""
    if not spec or ground or "upper_finish" not in spec:
        return spec
    return {**spec, **spec["upper_finish"], "parapet_material": spec["upper"]}
