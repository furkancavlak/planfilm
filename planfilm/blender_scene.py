"""PlanFilm | Standalone Blender 4.5 scene builder. Run via Blender's --python.

Model in local metres. At the input boundary convert plan (right, down) to
Blender (right, back). Furniture parts use their own right/back/up axes.
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Euler, Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from planfilm import render_device
from planfilm.furniture import packs, placement
from planfilm.furniture.blend import blend_decor, blend_furniture, blend_packs, blend_trim
from planfilm.building import doors, facades, windows
from planfilm.building.blend import blend_doors, blend_stairs
from planfilm.lighting import blend as lighting
from planfilm.materials import looks
from planfilm.materials.blend import blend_finish, blend_materials
from planfilm.shared.rects import subtract

IDENTITY = Matrix.Identity(4)


def frame(x, y, z=0, yaw=0):
    return Matrix.Translation((x, y, z)) @ Matrix.Rotation(yaw, 4, "Z")


def rgb(hexcode):
    return tuple(((b / 255 + 0.055) / 1.055) ** 2.4 for b in bytes.fromhex(hexcode)) + (1,)


def finish(name, color, rough=0.64, pattern=None, metallic=0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    mat.diffuse_color = shader.inputs["Base Color"].default_value = rgb(color)
    shader.inputs["Roughness"].default_value = rough
    shader.inputs["Metallic"].default_value = metallic
    blend_materials.apply(mat, pattern)
    return mat


def palette(style="avlu", look=None, pack=None):
    from planfilm.furniture.furnishings import palette_overrides

    overrides = palette_overrides(style)
    if pack:
        overrides.update(pack.get("palette", {}))
    colors = {
        "wall": "f3eee5",
        "cap": "645e54",
        "trim": "f9f6ed",
        "base": "675e52",
        "black": "282928",
        "white": "fcfafa",
        "earth": "9e5336",
        "soil": "493626",
        "leaf": "446335",
        "leaf2": "779949",
        "leaf3": "24462a",
        "sage": "738375",
        "paper": "e3cdaa",
        "ocean": "354b4b",
        "screen": "162028",
        "sky": "95b4bc",
        "floor": "f6f4ef",
    }
    materials = {}
    for k, v in colors.items():
        color = overrides.get(k, v)
        if k == "wall" and look and "walls" in look:
            materials["ceiling"] = finish("ceiling", color, pattern="plaster")
            color = looks.WALLS[look["walls"]][1]
        materials[k] = finish(k, color)
    planks = looks.FLOORS[look["floor"]][1] if look and "floor" in look else None
    for pattern, options in {
        "wood": {
            "oak": "ac7951",
            "walnut": "724733",
            "ash": "ac8562",
            "plank0": "c49970",
            "plank1": "cfa57b",
            "plank2": "d5b08c",
            "plank3": "c9a681",
        },
        "stone": {"tile": "c1bdb4", "marble": "eae5dc", "slate": "969187"},
        "weave": {
            "linen": "d2bda4",
            "sofa": overrides.get("linen", "d2bda4"),
            "cotton": "f5f2ed",
            "drapery": "e1d6c4",
            "rust": "bd6b44",
            "velvet": "585e47",
            "seat": "828774",
            "blanket": "828774",
            "rug": "bda68a",
            "stripe": "8e6b4d",
        },
    }.items():
        for k, v in options.items():
            v = planks[int(k[-1])] if planks and k.startswith("plank") else overrides.get(k, v)
            materials[k] = finish(k, v, 0.84 if pattern == "weave" else 0.53, pattern)
            if k in ("ash", "oak", "walnut"):
                for suffix in ("_rail", "_rail_y"):
                    materials[k + suffix] = finish(k + suffix, v, 0.53, pattern)
    materials["brass"] = finish("brass", overrides.get("brass", "b29261"), 0.32, metallic=0.82)
    materials["ceramic"] = finish("ceramic", overrides.get("ceramic", "fbf9f3"), 0.24)
    materials["glass"] = finish("glass", "dfedf0", 0.03)
    pane = materials["glass"].node_tree.nodes.get("Principled BSDF")
    pane.inputs["Alpha"].default_value = 0.089
    materials["light"] = finish("light", "f8ebdb", 0.38)
    light = materials["light"].node_tree.nodes.get("Principled BSDF")
    light.inputs["Emission Color"].default_value = rgb("ffdbad")
    light.inputs["Emission Strength"].default_value = 2.5
    materials["opal"] = finish("opal", "f4ede0", 0.32)
    if pack:
        blend_packs.finishes(materials, pack)
    return materials


verts = [(x / 2, y / 2, z / 2) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)]
faces = [
    (0, 2, 3, 1),
    (4, 5, 7, 6),
    (0, 1, 5, 4),
    (2, 6, 7, 3),
    (0, 4, 6, 2),
    (1, 3, 7, 5),
]


class Model:
    def __init__(self, plan=None):
        self.furnishing = (plan or {}).get("furnishing", "avlu")
        self.environment = (plan or {}).get("environment", "avlu")
        self.look = looks.clean((plan or {}).get("look"))
        self.film = False  # blend_tour sets it for the finished edited film
        self.front_tree = None  # and where its cameras leave room for the garden's tree
        self.plan = plan or {}
        # Optional furniture pack (plan key "pack"): models plus the code pieces' finishes.
        self.pack = packs.load(self.plan)
        if self.pack:
            self.furnishing = self.pack["code_style"]
        self.materials = palette(self.furnishing, self.look, self.pack)
        self.rng = random.Random(91)
        self.group = bpy.context.scene.collection
        self.datum = IDENTITY

    def collection(self, name):
        self.group = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(self.group)

    def mesh(self, points, polygons, name, matrix, mat, bevel=0, smooth=False):
        data = bpy.data.meshes.new(name)
        data.from_pydata(points, [], polygons)
        if mat in ("ash", "oak", "walnut") and name == "Bentwood back":
            mat += "_rail"
        data.materials.append(self.materials[mat])
        data.update()
        obj = bpy.data.objects.new(name, data)
        if hasattr(self, "item_id"):
            obj["item_id"] = self.item_id
        self.group.objects.link(obj)
        obj.matrix_world = self.datum @ matrix
        if bevel > 0:
            mod = obj.modifiers.new("Edge radius", "BEVEL")
            mod.width = bevel
            mod.segments = 5 if bevel > 0.03 else 2
            mod.harden_normals = True
        if smooth:
            for p in data.polygons:
                p.use_smooth = True
        return obj

    def box(self, x, y, z, w, d, h, mat, r=0.005, rot=None):
        if min(w, d, h) < 0.0001:
            return
        if mat in ("ash", "oak", "walnut") and h < max(w, d):
            mat += "_rail_y" if d > w else "_rail"
        m = frame(x, y, z + h / 2)
        if rot:
            m = m @ Euler(rot).to_matrix().to_4x4()
        return self.mesh(
            [(a * w, b * d, c * h) for a, b, c in verts],
            faces,
            mat,
            m,
            mat,
            min(r, 0.48 * min(w, d, h)),
        )

    def round(self, x, y, z, w, d, h, mat, rot=None, ball=False):
        import bmesh

        bm = bmesh.new()
        if ball:
            u, v = (64, 32) if mat == "opal" else (16, 10)
            bmesh.ops.create_uvsphere(bm, u_segments=u, v_segments=v, radius=0.5)
        else:
            bmesh.ops.create_cone(bm, cap_ends=True, segments=24, radius1=0.5, radius2=0.5, depth=1)
        bm.verts.index_update()
        ps = [(v.co.x * w, v.co.y * d, v.co.z * h) for v in bm.verts]
        fs = [tuple(v.index for v in f.verts) for f in bm.faces]
        bm.free()
        m = frame(x, y, z + h / 2)
        if rot:
            m = m @ Euler(rot).to_matrix().to_4x4()
        return self.mesh(ps, fs, mat, m, mat, 0 if ball else 0.003, ball)

    def floors(self, level, holes):
        self.collection("01 | Slab & flooring")
        if not self.plates(level, holes):
            for room in level["rooms"]:
                for x, y, w, d in subtract(room["rect"], holes):
                    self.surface(x, y, w, d, room["kind"])
        self.datum = IDENTITY

    def plates(self, level, holes):
        """Slab and boards cut to the exact outline of a floor with inclined walls.

        Orthogonal floors return False and keep their rectangle surfaces, as
        does any floor whose outline cannot be derived from its walls and rooms.
        """
        from planfilm.building import footprint

        if not footprint.applies(level):
            return False
        try:
            shape = footprint.outline(level)
            pieces = footprint.cover(level, holes, shape)
        except ValueError as error:
            print("PlanFilm:", error)
            return False
        if not pieces:
            return False
        for note in shape["notes"]:
            print("PlanFilm:", note)
        self.datum = IDENTITY
        slab = footprint.prisms([p for _, _, p in pieces], -0.18, -0.021)
        self.mesh(*slab, "Slab", IDENTITY, "base")
        # One object per board keeps the per-object grain offset of the box floor.
        for _, (material, parts) in sorted(footprint.finish(pieces).items()):
            xs = [x for part in parts for x, _ in part]
            ys = [y for part in parts for _, y in part]
            cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
            verts, faces = footprint.prisms(parts, -0.021, 0, (cx, cy))
            self.mesh(verts, faces, material, frame(cx, -cy), material)
        return True

    def surface(self, x, y, w, d, kind):
        self.datum = frame(x, -y - d)
        tile = kind in ("bath", "terrace", "kitchen")
        self.box(w / 2, d / 2, -0.18, w, d, 0.159, "base")
        for j in range(math.ceil(d / (0.65 if tile else 0.196))):
            depth = 0.65 if tile else 0.196
            width = 0.65 if tile else 1.87
            a = 0 if tile else -self.rng.uniform(0.2, 1.7)
            h = min(depth, d - j * depth)
            while a < w:
                start, end = max(0, a), min(w, a + width)
                mat = (
                    ("slate" if kind == "terrace" else "tile")
                    if tile
                    else "plank" + str(self.rng.randrange(4))
                )
                self.box(
                    (start + end) / 2,
                    j * depth + h / 2,
                    -0.021,
                    end - start - 0.001,
                    h - 0.001,
                    0.021,
                    mat,
                    0.0008,
                )
                a += width

    def _entry(self, level, op):
        """True for the tour's entrance door: films hang it themselves (blend_facade.leaf)."""
        floors = self.plan.get("floors") or []
        entry = (self.plan.get("tour") or {}).get("entry")
        if not floors or level is not floors[0] or type(entry) is not int:
            return False
        openings = level.get("openings", [])
        return 0 <= entry < len(openings) and openings[entry] is op

    def _beside_stairwell(self, level, wall, offset):
        """True for an opening of an upper storey with the open stairwell on one side."""
        floors = self.plan.get("floors") or []
        if not floors or level is floors[0]:
            return False
        x1, y1, x2, y2, _ = level["walls"][wall]
        long = math.hypot(x2 - x1, y2 - y1)
        dx, dy = (x2 - x1) / long, (y2 - y1) / long
        return any(
            x <= x1 + dx * offset - dy * side <= x + w and y <= y1 + dy * offset + dx * side <= y + d
            for side in (-0.3, 0.3)
            for x, y, w, d in (r["rect"] for r in level["rooms"] if r["kind"] == "stairs")
        )

    def walls(self, level, view):
        self.collection("02 | Structure & joinery")
        full = level["height"]
        b = self.box

        def extension(x, y, i, horizontal, t):
            # Butt joints: trim at T junctions; horizontal surfaces own an L corner.
            for j, (p, q, u, v, thick) in enumerate(level["walls"]):
                if j == i or (abs(q - v) < 0.001) == horizontal:
                    continue
                along, first, last, across = (y, q, v, x - p) if horizontal else (x, p, u, y - q)
                if (
                    abs(across) > 0.035
                    or not min(first, last) - 0.035 <= along <= max(first, last) + 0.035
                ):
                    continue
                if horizontal and min(abs(along - first), abs(along - last)) < 0.035:
                    return thick / 2
                return -thick / 2
            return t / 2

        spec = facades.character(self.look) or {}
        panes = spec.get("panes", "plain")
        outside = {}
        if view == "interior" and spec.get("head") in ("arched", "segment"):
            from planfilm.building.blend import blend_exterior

            outside = blend_exterior.window_walls(self, level)
        for i, (x1, y1, x2, y2, t) in enumerate(level["walls"]):
            rail = i in level.get("parapets", [])
            cut = 0.94 if rail else full if view == "interior" else min(full, 1.22)
            L = math.hypot(x2 - x1, y2 - y1)
            self.datum = frame(x1, -y1, 0, math.atan2(y1 - y2, x2 - x1))
            a = -extension(x1, y1, i, abs(y2 - y1) < 0.001, t)
            end = L + extension(x2, y2, i, abs(y2 - y1) < 0.001, t)
            b((end + a) / 2, 0, -0.18, end - a, t, 0.179, "base")

            def wall(a, e, t=t, cut=cut, rail=rail):
                mid = (a + e) / 2
                cap = 0.038 if rail else 0.015
                b(mid, 0, 0, e - a, t, cut - cap, "wall", 0.002)
                b(
                    mid,
                    0,
                    cut - cap,
                    e - a,
                    t + (0.018 if rail else 0),
                    cap,
                    "cap",
                    0.002,
                )
                b(mid, 0, 0, e - a, t + 0.022, 0.082, "trim")

            curtains = lighting.curtain_rows(level, i) if view == "interior" else {}
            for op in sorted(
                (o for o in level.get("openings", []) if o["wall"] == i),
                key=lambda o: o["offset"],
            ):
                m, w = op["offset"], op["width"]
                left, right = m - w / 2, m + w / 2
                win = op["kind"] == "window"
                sill = op.get("sill", 0.86 if win else 0)
                if sill >= cut:
                    continue
                wall(a, left)
                a = right
                head = sill + op.get("height", 1.38 if win else 2.18)
                b(m, 0, head, w, t, cut - head, "wall")
                if sill:
                    # The wall ends just inside the marble: two top faces in one plane render black.
                    top = min(cut, sill)
                    b(m, 0, 0, w, t, top - min(0.001, top / 2), "wall")
                    b(m, 0, top - 0.03, w, t + 0.045, 0.03, "marble")
                if op["kind"] == "passage":
                    if self._beside_stairwell(level, i, m):
                        # No boards beyond this wall: finish the bare slab edge.
                        b(m, 0, -0.021, w, t, 0.025, "plank0", 0.002)
                    continue
                if win and i in outside and blend_exterior.arch(self, outside[i], op, t):
                    row = curtains.get(next(j for j, o in enumerate(level["openings"]) if o is op))
                    if row:
                        lighting.dress_window(self, level, *row, t)
                    continue
                mat = "black" if win else "oak"
                depth = 0.064 if win else t + 0.025

                def bar(*size, win=win, mat=mat):
                    piece = b(*size, mat)
                    if win and piece is not None:
                        piece["window_frame"] = 1  # blend_exterior.skin paints both sides alike

                for side in (-1, 1):
                    bar(
                        m + side * (w / 2 - 0.022),
                        0,
                        sill,
                        0.044,
                        depth,
                        min(cut, head) - sill,
                    )
                if win:
                    b(m, 0, sill, w, 0.005, min(cut, head) - sill, "glass", 0)
                    bar(m, 0, sill, w, depth, 0.04)
                    for p in range(1, math.ceil(w / 1.16)):
                        bar(
                            left + w * p / math.ceil(w / 1.16),
                            0,
                            sill,
                            0.036,
                            depth,
                            min(cut, head) - sill,
                        )
                    if sill + 0.03 < cut:
                        bar(m, 0, min(cut, head) - 0.032, w, depth, 0.032)
                    if cut > head and panes != "plain":
                        for size in windows.bars(panes, w, head - sill):
                            bar(left + size[0], 0, sill + size[1], size[2], 0.03, size[3])
                    row = curtains.get(next(j for j, o in enumerate(level["openings"]) if o is op))
                    if row:
                        lighting.dress_window(self, level, *row, t)
                else:
                    b(m, 0, 0, w, t + 0.015, 0.009, "ash")
                    if head < cut:
                        b(m, 0, head - 0.05, w, depth, 0.05, mat)
                    if view == "interior" and not self._entry(level, op):
                        # Every drawn door gets a leaf, standing open so no route is blocked.
                        layout = doors.hang(
                            level,
                            i,
                            op,
                            self.plan,
                            ground=level is (self.plan.get("floors") or [None])[0],
                        )
                        if layout:
                            blend_doors.build(self, self.datum, layout, min(cut, head))
            wall(a, end)
        self.datum = IDENTITY
        if self.look.get("facade"):
            # The exterior character dresses outside faces and window frames; rooms keep their paint.
            from planfilm.building.blend import blend_exterior

            first = (self.plan.get("floors") or [None])[0]
            blend_exterior.skin(self, level, list(self.group.objects), ground=level is first)


def look(obj, eye, target):
    obj.location = eye
    obj.rotation_euler = (Vector(target) - Vector(eye)).to_track_quat("-Z", "Y").to_euler()


def setup(scene, model, level, args, holes):
    interior = args.view == "interior"
    camera = bpy.data.cameras.new("Lens")
    cam = bpy.data.objects.new("PlanFilm", camera)
    scene.collection.objects.link(cam)
    scene.camera = cam
    model.collection("04 | Studio")
    if interior:
        room = max(
            level["rooms"],
            key=lambda r: (r["kind"] == "living", r["rect"][2] * r["rect"][3]),
        )
        x, y, w, d = room["rect"]
        spec = level.get("camera", {})
        if not spec:
            # No authored camera: compose from walls, glazing and furniture.
            from planfilm.camera import cinematography

            shot = cinematography.still(level, room)
            if shot is not None:
                spec = dict(eye=shot.eye, target=shot.target, lens=shot.lens)
                cam["planfilm_focus"] = shot.focus

        def xyz(x, y, z):
            return x, -y, z

        look(
            cam,
            xyz(*spec.get("eye", (x + 0.14 * w, y + 0.88 * d, 1.46))),
            xyz(*spec.get("target", (x + 0.58 * w, y + 0.35 * d, 0.95))),
        )
        camera.lens = spec.get("lens", 21)
        aspect = 1.6
    else:
        camera.type = "ORTHO"
        cam.rotation_euler = (
            (0, 0, 0) if args.view == "top" else (math.radians(35), 0, math.radians(22))
        )
        rot = cam.rotation_euler.to_matrix()
        bpy.context.view_layer.update()
        bounds = [
            rot.transposed() @ (o.matrix_world @ Vector(v))
            for o in scene.objects
            if o.type == "MESH"
            for v in o.bound_box
        ]
        low = Vector(tuple(map(min, zip(*bounds))))
        high = Vector(tuple(map(max, zip(*bounds))))
        dx, dy, dz = high - low
        aspect = min(1.75, max(0.8, dx / dy))
        camera.ortho_scale = max(dx, dy * aspect) * 1.119 / min(aspect, 1)
        cam.location = rot @ ((low + high) / 2 + Vector((0, 0, 40 + dz)))
        camera.clip_end = 500
        for x, y, w, d in subtract((-500, -500, 1000, 1000), holes):
            model.box(x + w / 2, -y - d / 2, -0.29, w, d, 0.105, "floor", 0)
    world = scene.world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    bg.inputs[0].default_value = (0.79, 0.88, 1, 1)
    bg.inputs[1].default_value = 1.15 if interior else 0.79
    sun = bpy.data.lights.new("Sun", "SUN")
    sun.energy = 3.1
    sun.angle = 0.19
    sun.color = (1, 0.885, 0.747)
    key = bpy.data.objects.new("Afternoon", sun)
    model.group.objects.link(key)
    look(key, (-5, 1.5, 7), (0, 0, 0))
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0.55 if interior else 0.23
    if interior:
        lighting.interior(
            model, level, scene, key, args.cinema, landscape=getattr(args, "landscape", False)
        )
    scene.render.resolution_x = args.width
    scene.render.resolution_y = round(args.width / aspect)
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGB"
    scene.render.engine = "CYCLES"
    scene.cycles.samples = args.samples
    scene.cycles.max_bounces = 7 if interior else 4
    scene.cycles.transparent_max_bounces = 12
    scene.cycles.use_denoising = True
    if interior and args.cinema:
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.024 if args.motion else 0.012
        scene.cycles.adaptive_min_samples = min(12 if args.motion else 20, args.samples)
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        scene.cycles.denoising_prefilter = "ACCURATE"
        scene.cycles.denoiser = "OPENIMAGEDENOISE"
        scene.cycles.filter_width = 1.13

    addon = bpy.context.preferences.addons.get("cycles")
    if addon is None:
        scene.cycles.device = "CPU"
        print("PlanFilm: CPU")
    else:
        render_device.choose(addon.preferences, scene)


def export_glb(model, path):
    """Translate procedural shaders to standard PBR colours for portable glTF."""
    saved = []
    for mat in model.materials.values():
        tree = mat.node_tree
        shader = tree.nodes.get("Principled BSDF")
        for socket in ("Base Color", "Normal", "Roughness"):
            for link in list(shader.inputs[socket].links):
                saved.append((tree, link.from_socket, link.to_socket))
                tree.links.remove(link)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        bpy.ops.export_scene.gltf(
            filepath=str(path.resolve()), export_format="GLB", export_apply=True
        )
    finally:
        for tree, source, target in saved:
            tree.links.new(source, target)


def furnish(model, level):
    model.collection("03 | Furniture")
    for index, it in enumerate(level.get("items", [])):
        if it["kind"] == "stairs":
            continue
        x, y, w, d = it["rect"]
        ang = it.get("rotation", 0)
        model.datum = frame(x + w / 2, -y - d / 2, 0, -math.radians(ang))
        if ang % 180:
            w, d = d, w
        cx, cy = x + it["rect"][2] / 2, y + it["rect"][3] / 2
        room = next(
            (
                r["kind"]
                for r in level["rooms"]
                for u, v, p, q in [r["rect"]]
                if u <= cx <= u + p and v <= cy <= v + q
            ),
            None,
        )
        model.item_id = index
        if it.get("model"):
            blend_packs.exact(model, it)
            continue
        if it.get("placed"):
            dict(rug=blend_trim.rug, shower=blend_trim.shower)[it["kind"]](model, it)
            continue
        if model.pack and blend_packs.place(model, level, index, it, w, d, room):
            continue
        if model.pack and it["kind"] == "chair" and packs.slot(level, index) == "bar_stool":
            # A pack without a fitting stool model still seats the island at counter height.
            from planfilm.furniture.blend import blend_soft

            blend_soft.bar_stool(model, w, d)
            continue
        blend_furniture.build(model, it["kind"], w, d, level["height"], room)
    if hasattr(model, "item_id"):
        del model.item_id

    def named(item):
        index = placement.room_at(level, *placement.middle(item))
        return "" if index is None else level["rooms"][index].get("name", "") + ":"
    blend_packs.audit(level.get("items", []), named)
    if "dressing" in level:
        blend_trim.dress(model, level)
    else:
        blend_decor.dress(model, level, frame)
    if model.pack:
        blend_packs.report(model)
    model.datum = IDENTITY


def cycles_materials(model):
    # GLB keeps the portable translucent material. Cycles uses view-dependent reflection.
    blend_finish.house(model.materials, bpy.context.scene.objects)
    blend_trim.finish_surfaces()
    blend_packs.finish_surfaces(model)
    blend_materials.glazing(model.materials["glass"])
    blend_finish.pane(model.materials["glass"])
    blend_materials.opal(model.materials["opal"])
    blend_materials.transmission(model.materials["drapery"], blend_finish.CURTAIN)
    for leaf in ("leaf", "leaf2", "leaf3"):
        blend_materials.transmission(model.materials[leaf], 0.24)


def window_landscape(model, plan, view, floor):
    """Keep legacy interiors on their original HDR and add gardens only when selected."""
    if view != "interior" or "environment" not in plan:
        return False
    from planfilm.landscape.blend import blend_landscape

    blend_landscape.window_view(model, plan["floors"], floor)
    return True


def main():
    # The engine reads this script's prints as UTF-8; Blender's Python would otherwise
    # write the code page (cp1252 on Windows runners) or fail on Turkish letters.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass
    parser = argparse.ArgumentParser()
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--floor", type=int, default=0)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--view", choices=["top", "iso", "interior"], default="iso")
    parser.add_argument("--width", type=int, default=1600)
    parser.add_argument("--samples", type=int, default=12)
    parser.add_argument("--blend", type=Path)
    parser.add_argument("--glb", type=Path)
    parser.add_argument("--motion", type=Path)
    parser.add_argument("--frames", help="Comma-separated sample frames for a motion preview")
    parser.add_argument("--assembly", action="store_true")
    parser.add_argument("--cinema", action="store_true")
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1 :])
    plan = json.loads(args.plan.read_text(encoding="utf-8-sig"))
    floors = plan["floors"]
    level = floors[args.floor]
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.world = bpy.data.worlds.new("Daylight")
    model = Model(plan)
    holes = blend_stairs.build(model, level, frame, floors[args.floor - 1] if args.floor else None)
    model.floors(level, holes)
    model.walls(level, args.view)
    furnish(model, level)
    if args.glb:
        export_glb(model, args.glb)
    cycles_materials(model)
    args.landscape = window_landscape(model, plan, args.view, args.floor)
    setup(scene, model, level, args, holes)
    if args.motion:
        from planfilm.editing.blend import motion

        motion.animate(scene, args)
        return
    args.out.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(args.out.resolve())
    if args.blend:
        args.blend.parent.mkdir(parents=True, exist_ok=True)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))
    bpy.ops.render.render(write_still=True)


if __name__ == "__main__":
    main()
