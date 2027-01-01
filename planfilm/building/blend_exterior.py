"""Exterior character shell for ``look.facade``. Runs inside Blender.

Called from ``blend_facade`` only when the plan's look sets a facade; plans
without one never reach this file. Four parts:

* ``skin`` gives the outside faces of the wall boxes, sills, footings and window
  frames the character's own materials (a second material slot), so the inside
  of every room, its ``look.walls`` paint and the flat ceiling stay as they were.
* ``roof`` builds the structural slab and the character's roof from ``facades``
  (flat with parapet and coping, hip or gable with tiles or standing seams,
  ridge and hip caps, gutters, downpipes, chimney) and lower roofs on two floors.
* ``dress`` adds window surrounds, liners or casings, shutters, plinth, the
  timber accent wall, entrance canopy or porch and the pergola.
* ``door`` returns the entrance leaf recipe for ``blend_facade.leaf``.

Every roof object carries ``planfilm_roof`` so the build films can close it with
the same front that closed the flat slab.
"""

import math

import bpy
from mathutils import Matrix, Vector

from planfilm.materials.blend import blend_cladding

from . import blend_laying, blend_masonry, facades, facing, footprint, fronts, heads, laying, parts, roofs, staging, villa

IDENTITY = Matrix.Identity(4)
UNIT = [(x / 2, y / 2, z / 2 + 0.5) for z in (-1, 1) for y in (-1, 1) for x in (-1, 1)]
FACES = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
ROOF_TAG = "planfilm_roof"


def spec(model):
    return facades.character(getattr(model, "look", None))


def wall_material(model, level):
    """The facade's outside wall material name, or None without a facade."""
    sp = parts.storey(spec(model), is_ground(model, level))
    return blend_cladding.ensure(model, sp["wall"]) if sp else None


class Batch:
    """Boxes and polygons in arbitrary frames, emitted as one mesh per material."""

    def __init__(self):
        self.parts = {}

    def _add(self, mat):
        return self.parts.setdefault(mat, ([], []))

    def box(self, mat, M, x, y, z, w, d, h, turn=None):
        """Box centred on (x, y) in frame M, resting on z; ``turn`` rotates it about its local x."""
        if min(w, d, h) < 1e-4:
            return
        verts, faces = self._add(mat)
        base = len(verts)
        local = Matrix.Translation((x, y, z + h / 2))
        if turn:
            local = local @ Matrix.Rotation(turn, 4, "X")
        T = M @ local
        for a, b, c in UNIT:
            verts.append(tuple(T @ Vector((a * w, b * d, (c - 0.5) * h))))
        faces += [tuple(base + i for i in f) for f in FACES]

    def poly(self, mat, points, faces):
        verts, out = self._add(mat)
        base = len(verts)
        verts += [tuple(p) for p in points]
        out += [tuple(base + i for i in f) for f in faces]

    def emit(self, model, name, bevel=None, tag=False):
        objs = []
        model.datum = IDENTITY
        for mat, (verts, faces) in self.parts.items():
            if not faces:
                continue
            blend_cladding.ensure(model, mat) if mat.startswith("fx_") else None
            r = (bevel or {}).get(mat, 0)
            obj = model.mesh(verts, faces, f"{name} | {mat}", IDENTITY, mat, r)
            if r:
                obj.modifiers[-1].limit_method = "ANGLE"
                obj.modifiers[-1].segments = 4
            if tag:
                obj[ROOF_TAG] = 1
            objs.append(obj)
        self.parts = {}
        return objs


def tube(a, b, r, segments=8, start=0.0):
    """Closed cylinder points and faces between a and b."""
    a, b = Vector(a), Vector(b)
    axis = b - a
    if axis.length < 1e-6:
        return [], []
    axis.normalize()
    side = axis.cross(Vector((0, 0, 1)))
    if side.length < 1e-4:
        side = axis.cross(Vector((1, 0, 0)))
    side.normalize()
    up = side.cross(axis)
    pts = []
    for end in (a, b):
        for k in range(segments):
            t = start + 2 * math.pi * k / segments
            pts.append(tuple(end + (side * math.cos(t) + up * math.sin(t)) * r))
    n = segments
    faces = [(k, (k + 1) % n, n + (k + 1) % n, n + k) for k in range(n)]
    faces += [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    return pts, faces


def _profile(b, part):
    """Masonry with the outline of ``part``, straight through from front to back."""
    _, mat, along, v0, v1, outline = part
    if sum(p[0] * q[1] - q[0] * p[1] for p, q in zip(outline, [*outline[1:], outline[0]])) < 0:
        outline = outline[::-1]
    n = len(outline)
    points = [(u, -v, z) if along == "x" else (v, -u, z) for v in (v1, v0) for u, z in outline]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1)),
             *((i, n + i, n + (i + 1) % n, (i + 1) % n) for i in range(n))]
    b.poly(mat, points, faces if along == "x" else [f[::-1] for f in faces])


def _column(b, part):
    """A round column: a square foot, a slightly swelling shaft and a square capital."""
    _, mat, x, y, z0, z1, r = part
    high, n = z1 - z0, 28 if r > 0.1 else 12
    foot, cap = min(1.2 * r, 0.12 * high), min(1.1 * r, 0.12 * high)
    outline = [(1.22, foot * 0.4), (1.27, foot * 0.7), (1.08, foot)]
    outline += [(1.0 - 0.14 * (k / 6) ** 1.8, foot + (high - foot - cap) * k / 6) for k in range(7)]
    outline += [(0.98, high - cap), (0.88, high - cap * 0.8), (1.2, high - cap * 0.4)]
    if r <= 0.1:  # a turned baluster is thickest low down
        body = high - foot - cap
        outline = [(1.0, foot), (0.62, foot + 0.08 * body), (1.35, foot + 0.32 * body), (0.6, foot + 0.72 * body), (1.0, high - cap)]
    points = [(x + r * w * math.cos(2 * math.pi * k / n), -y + r * w * math.sin(2 * math.pi * k / n), z0 + z)
              for w, z in outline for k in range(n)]
    faces = [(j * n + k, j * n + (k + 1) % n, (j + 1) * n + (k + 1) % n, (j + 1) * n + k)
             for j in range(len(outline) - 1) for k in range(n)]
    faces += [tuple(range(n - 1, -1, -1)), tuple(range((len(outline) - 1) * n, len(outline) * n))]
    b.poly(mat, points, faces)
    wide = 2.7 * r
    b.box(mat, IDENTITY, x, -y, z0, wide, wide, outline[0][1])
    b.box(mat, IDENTITY, x, -y, z0 + outline[-1][1], wide, wide, high - outline[-1][1])


def _slope(b, part):
    _, mat, x0, y0, x1, y1, z0, z1, thick = part
    n = max(1, round((x1 - x0) / 0.46)) if mat == "fx_seam_metal" else 1
    corners = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z1), (x0, y1, z1)]
    points = [(x, -y, z - d) for d in (0, thick) for x, y, z in corners]
    faces = [(3, 2, 1, 0), (4, 5, 6, 7), *((i, (i + 1) % 4, 4 + (i + 1) % 4, 4 + i) for i in range(4))]
    b.poly("fx_sheet_metal" if n > 1 else mat, points, faces)
    for k in range(n + 1):  # the standing seams
        x = x0 + 0.01 + (x1 - x0 - 0.02) * k / n
        points = [(x + s, -y, z + h) for h in (0, 0.03) for s, y, z in
                  ((-0.008, y0, z0), (0.008, y0, z0), (0.008, y1, z1), (-0.008, y1, z1))]
        b.poly("fx_dark_metal", points, faces)


def _pediment(b, part, cover):
    """A gable whose face stands back in its frame, under a thin roof."""
    _, mat, x0, x1, y0, y1, z, rise = part
    m = (x0 + x1) / 2

    def prism(mat, half, low, high, near, far):
        points = [(m + x, -y, h) for y in (near, far) for x, h in ((-half, low), (half, low), (0, high))]
        b.poly(mat, points, [(0, 1, 2), (3, 5, 4), (0, 3, 4, 1), (1, 4, 5, 2), (2, 5, 3, 0)])

    half = (x1 - x0) / 2
    prism(mat, half - 0.16, z, z + rise - 0.11, y0, y1 - 0.12)
    for side in (-1, 1):
        for name, lift, thick, over in ((mat, 0.0, 0.11, 0.0), (cover, 0.055, 0.05, 0.05)):
            a, c = (m + side * (half + over), z + lift - over * rise / half), (m, z + rise + lift)
            points = [(x, -y, h - d) for y in (y0, y1 + over) for d in (thick, 0) for x, h in (a, c)]
            faces = [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)]
            b.poly(name, points, faces if side < 0 else [f[::-1] for f in faces])


def _shape(b, part, cover="fx_dark_metal"):
    """Add a box or a shape of ``fronts.py`` to the batch."""
    if fronts.is_box(part):
        mat, x0, y0, z0, x1, y1, z1 = part
        b.box(mat, IDENTITY, (x0 + x1) / 2, -(y0 + y1) / 2, z0, x1 - x0, y1 - y0, z1 - z0)
    elif part[0] == "pediment":
        _pediment(b, part, cover)
    else:
        {"profile": _profile, "column": _column, "slope": _slope}[part[0]](b, part)


# ---------------------------------------------------------------- outside faces

def skin(model, level, objects, ground=False):
    """Give outside faces of wall-built boxes, and whole window frames, the facade materials (slot 2)."""
    sp = spec(model)
    if not sp:
        return
    sp = parts.storey(sp, ground)
    mapping = {
        "wall": sp["wall"],
        "cap": sp["wall"],
        "base": sp["plinth"] if ground and sp["plinth"] else sp["wall"],
        # The skirting is a little wider than the wall; outside it would show as a strip.
        "trim": sp["plinth"] if ground and sp["plinth"] else sp["wall"],
        "black": sp["frame"],
        "oak": sp["frame"],
        "marble": sp["sill"],
    }
    inside = facing.interior(sp, level)
    soft = {}
    for obj in objects:
        if obj.type != "MESH" or not obj.active_material:
            continue
        target = mapping.get(obj.active_material.name)
        if not target:
            continue
        mesh = obj.data
        world = obj.matrix_world
        turn = world.to_3x3()
        flags = []
        for poly in mesh.polygons:
            n = turn @ poly.normal
            if abs(n.z) > 0.5 or n.length < 1e-6:
                flags.append(False)
                continue
            n.z = 0
            n.normalize()
            c = world @ poly.center
            flags.append(not inside(c.x + n.x * 0.3, -(c.y + n.y * 0.3)))
        if not any(flags):
            continue
        if obj.active_material.name in ("wall", "cap"):
            soft[obj.name] = flags
        mesh.materials.append(model.materials[blend_cladding.ensure(model, target)])
        # A window frame is one piece of joinery: the room sees the finish the garden sees.
        whole = obj.get("window_frame")
        for poly, out in zip(mesh.polygons, flags):
            if out or whole:
                poly.material_index = len(mesh.materials) - 1
        top = max((world @ v.co).z for v in mesh.vertices)
        if obj.active_material.name != "cap" or top > level["height"] - 0.01:
            # Covered by the next box, but its edge shows in the joint between two storeys.
            for poly in mesh.polygons:
                if (turn @ poly.normal).z > 0.5:
                    poly.material_index = len(mesh.materials) - 1
        inset = {"trim": 0.025, "base": 0 if ground else 0.012}.get(obj.active_material.name, 0)
        if inset:
            # The skirting stands 11 mm proud of the wall and would read as a light
            # ledge; an upper storey's footing overlaps the wall below in one plane
            # and would flicker dark. Their outer faces step just behind the wall.
            for poly, out in zip(mesh.polygons, flags):
                if out:
                    for i in poly.vertices:
                        mesh.vertices[i].co -= poly.normal * inset
    if soft:
        _close_joints(objects, soft)
    if sp.get("soft") and soft:
        walls = [o for o in objects if o.type == "MESH" and o.active_material
                 and (o.active_material.name in ("wall", "cap", "base", "trim", "marble") or o.get("window_corner"))]
        bpy.context.view_layer.update()
        soften(walls, soft, sp["soft"])


def _box_faces(obj):
    """World-space faces of a box object: (normal, offset, centre, half-extents, index)."""
    M = obj.matrix_world
    out = []
    for poly in obj.data.polygons:
        pts = [M @ obj.data.vertices[i].co for i in poly.vertices]
        n = (M.to_3x3() @ poly.normal).normalized()
        c = sum(pts, Vector()) / len(pts)
        out.append((n, n.dot(c), c, pts, poly.index))
    return out


def _touching(face, other):
    """True when two faces lie in one plane back to back and overlap."""
    n, d, c, pts, _ = face
    m, e, c2, pts2, _ = other
    if n.dot(m) > -0.99 or abs(d + e) > 0.002:
        return False
    # Overlap of the two rectangles, measured along two in-plane axes.
    u = (pts[1] - pts[0]).normalized()
    v = n.cross(u)
    def span(ps, axis):
        vals = [p.dot(axis) for p in ps]
        return min(vals), max(vals)
    for axis in (u, v):
        a0, a1 = span(pts, axis)
        b0, b1 = span(pts2, axis)
        if min(a1, b1) - max(a0, b0) < 0.005:
            return False
    return True


def _close_joints(objects, outside):
    """Keep the small edge radius off the joints between the boxes of one wall plane.

    Rounded there, every joint is a groove whose floor has the inside paint: a light
    hairline across dark cladding."""
    walls = [o for o in objects if o.type == "MESH" and o.active_material
             and (o.active_material.name in ("wall", "cap", "base", "trim") or o.get("window_corner"))]
    bpy.context.view_layer.update()
    faces = {obj.name: _box_faces(obj) for obj in walls}
    reach = {}
    for name, rows in faces.items():
        points = [p for row in rows for p in row[3]]
        reach[name] = [(min(p[k] for p in points), max(p[k] for p in points)) for k in range(3)]
    for obj in walls:
        mod = obj.modifiers.get("Edge radius")
        if mod is None or obj.name not in outside:
            continue
        here = reach[obj.name]
        others = [
            faces[n] for n, there in reach.items() if n != obj.name
            and all(a[0] <= b[1] + 0.01 and b[0] <= a[1] + 0.01 for a, b in zip(here, there))
        ]
        # A level face meets the next box, the storey above or the roof.
        joined = {
            face[4] for face in faces[obj.name]
            if abs(face[0].z) > 0.5 or any(_touching(face, f) for rows in others for f in rows)
        }
        mesh = obj.data
        edges = {}
        for poly in mesh.polygons:
            for key in poly.edge_keys:
                edges.setdefault(key, []).append(poly.index)
        weight = mesh.attributes.new("edge_radius", "FLOAT", "EDGE")
        for edge in mesh.edges:
            weight.data[edge.index].value = 0.0 if joined & set(edges.get(edge.key, ())) else 1.0
        mod.limit_method = "WEIGHT"
        mod.edge_weight = "edge_radius"


def soften(objects, flags_of, radius):
    """Round the free outside edges of plastered wall boxes (corners and reveals).

    Only edges of outside faces whose other face is free too are rounded, so
    joints between boxes in one wall plane stay invisible and interiors keep
    their sharp corners.
    """
    faces = {obj.name: _box_faces(obj) for obj in objects}
    near = []
    for obj in objects:
        lo = obj.matrix_world @ Vector(obj.bound_box[0])
        hi = obj.matrix_world @ Vector(obj.bound_box[6])
        near.append((obj, Vector(map(min, lo, hi)) - Vector((0.01,) * 3), Vector(map(max, lo, hi)) + Vector((0.01,) * 3)))
    top = max(hi.z for _, _, hi in near) - 0.01
    for obj, lo, hi in near:
        flags = flags_of.get(obj.name)
        if not flags or not any(flags):
            continue
        others = [faces[o.name] for o, a, b in near if o is not obj
                  and all(a[k] <= hi[k] and lo[k] <= b[k] for k in range(3))]
        free = []
        for face in faces[obj.name]:
            # The roof lies on the wall's upper edge: rounded, it leaves a dark slot below it.
            under = face[0].z > 0.5 and face[2].z > top - 0.03
            free.append(not under and not any(_touching(face, f) for fs in others for f in fs))
        mesh = obj.data
        attr = mesh.attributes.get("bevel_weight_edge") or mesh.attributes.new("bevel_weight_edge", "FLOAT", "EDGE")
        edge_faces = {}
        for poly in mesh.polygons:
            for key in poly.edge_keys:
                edge_faces.setdefault(key, []).append(poly.index)
        any_edge = False
        for edge in mesh.edges:
            ps = edge_faces.get(edge.key, [])
            if len(ps) == 2 and all(free[p] for p in ps) and any(flags[p] for p in ps):
                attr.data[edge.index].value = 1.0
                any_edge = True
        if not any_edge:
            continue
        mod = obj.modifiers.new("Plastered corner", "BEVEL")
        mod.width = radius
        mod.segments = 4
        mod.limit_method = "WEIGHT"
        mod.harden_normals = False
        # Round the box first; the small edge radius then runs over the result.
        obj.modifiers.move(obj.modifiers.find(mod.name), 0)


# ---------------------------------------------------------------- roofs


def _uv_slopes(mesh, downhill):
    """Write RoofUV: u along the eave, v down the slope, in metres."""
    layer = mesh.uv_layers.new(name=blend_cladding.UV_NAME)
    for poly, d in zip(mesh.polygons, downhill):
        if d is None:
            continue
        d = Vector(d)
        h = d.cross(Vector((0, 0, 1)))
        if h.length < 1e-6:
            continue
        h.normalize()
        for li in poly.loop_indices:
            p = mesh.vertices[mesh.loops[li].vertex_index].co
            layer.data[li].uv = (p.dot(h), p.dot(d))


def _faces_by(roof, tags):
    used, faces, downs = {}, [], []
    verts = []
    for f, tag, d in zip(roof.faces, roof.tags, roof.downhill):
        if tag not in tags:
            continue
        out = []
        for i in f:
            if i not in used:
                used[i] = len(verts)
                verts.append(roof.vertices[i])
            out.append(used[i])
        faces.append(out)
        downs.append(d)
    return verts, faces, downs


def _cover_material(sp, laid):
    """Under real tiles lies only a dark sheet: no light and no view through the gaps."""
    return "fx_underlay" if laid else sp["cover"]


def _cover_pieces(model, roof, sp, name, laid):
    """The roof cover as one object per slope, so the slopes can arrive one by one."""
    pieces = []
    for k, (f, tag) in enumerate(zip(roof.faces, roof.tags)):
        if tag != "slope":
            continue
        one = roofs.Roof(
            ok=True, kind=roof.kind, vertices=roof.vertices, faces=[f], tags=["slope"],
            downhill=[roof.downhill[k]],
        )
        pieces.append(_roof_mesh(model, one, {"slope"}, f"{name} {len(pieces) + 1}", _cover_material(sp, laid), uv=True))
    return pieces


def _roof_mesh(model, roof, tags, name, mat, uv=False, bevel=0):
    verts, faces, downs = _faces_by(roof, tags)
    if not faces:
        return None
    blend_cladding.ensure(model, mat)
    model.datum = IDENTITY
    obj = model.mesh(verts, faces, name, IDENTITY, mat, bevel)
    if bevel:
        obj.modifiers[-1].limit_method = "ANGLE"
        obj.modifiers[-1].segments = 4
    if uv:
        _uv_slopes(obj.data, downs)
    obj[ROOF_TAG] = 1
    return obj


def _eave_edges(roof):
    """Horizontal top-surface edges at the eave, with an outward plan direction."""
    out = []
    z0 = roof.eave_z
    for f, tag in zip(roof.faces, roof.tags):
        if tag != "slope":
            continue
        pts = [Vector(roof.vertices[i]) for i in f]
        centre = sum(pts, Vector()) / len(pts)
        for a, b in zip(pts, pts[1:] + pts[:1]):
            if abs(a.z - z0) < 2e-3 and abs(b.z - z0) < 2e-3 and (a - b).length > 0.3:
                mid = (a + b) / 2
                o = Vector((mid.x - centre.x, mid.y - centre.y, 0))
                edge = (b - a).normalized()
                o -= edge * o.dot(edge)
                if o.length > 1e-6:
                    out.append((a, b, o.normalized()))
    return out


def _caps(batch, roof, sp):
    if sp.get("roof_pieces") in ("tiles", "slates"):
        return  # the ridge has tiles of its own
    clay = parts.plain(sp["cover"]) == "fx_clay_tile"
    for i, j in list(roof.ridges) + list(roof.hips):
        a, b = Vector(roof.vertices[i]), Vector(roof.vertices[j])
        if (b - a).length < 0.2:
            continue
        if clay:
            pts, faces = tube(a + Vector((0, 0, -0.015)), b + Vector((0, 0, -0.015)), 0.095, 10)
        else:
            pts, faces = tube(a + Vector((0, 0, 0.0)), b + Vector((0, 0, 0.0)), 0.07, 4, math.pi / 4)
        batch.poly(sp["cap"] if clay else "fx_dark_metal", pts, faces)
    if not clay:
        for i, j in roof.rakes:
            a, b = Vector(roof.vertices[i]), Vector(roof.vertices[j])
            pts, faces = tube(a + Vector((0, 0, -0.04)), b + Vector((0, 0, -0.04)), 0.06, 4, math.pi / 4)
            batch.poly("fx_dark_metal", pts, faces)


def _gutters(batch, pipes, roof, wall_ring, drop):
    """Gutters go up with the roof when the house opens; the ``pipes`` down the walls stay."""
    edges = _eave_edges(roof)
    for a, b, o in edges:
        lift = Vector((0, 0, -0.06))
        pts, faces = tube(a + o * 0.06 + lift, b + o * 0.06 + lift, 0.07, 8)
        batch.poly("fx_dark_metal", pts, faces)
    if not edges or not wall_ring:
        return
    ring = [Vector((x, y, 0)) for x, y in wall_ring]
    n = len(ring)
    for k in range(n):
        p, prev, nxt = ring[k], ring[k - 1], ring[(k + 1) % n]
        e1, e2 = (p - prev).normalized(), (nxt - p).normalized()
        if e1.cross(e2).z <= 0:
            continue  # concave corner (outer ring counter-clockwise in Blender axes)
        bis = (e1 - e2)
        if bis.length < 1e-6:
            continue
        bis.normalize()
        spot = p + bis * 0.09
        near = min((min((spot - Vector((a.x, a.y, 0))).length, (spot - Vector((b.x, b.y, 0))).length)
                    for a, b, _ in edges), default=9)
        if near > 1.4:
            continue
        top = roof.eave_z - 0.12
        pts, faces = tube((spot.x, spot.y, -drop + 0.05), (spot.x, spot.y, top), 0.045, 8)
        pipes.poly("fx_dark_metal", pts, faces)


def _chimney(batch, roof, sp, outer, slab_top):
    kind = sp["chimney"]
    if not kind:
        return
    if roof.kind in ("hip", "gable") and roof.ridges:
        i, j = max(roof.ridges, key=lambda e: (Vector(roof.vertices[e[0]]) - Vector(roof.vertices[e[1]])).length)
        a, b = Vector(roof.vertices[i]), Vector(roof.vertices[j])
        p = a.lerp(b, 0.28)
        x, y, top = p.x, p.y, roof.ridge_z
        y += 0.5  # on the rear slope (Blender +y is the plan rear), behind the ridge
        bottom = slab_top + 0.01
    else:
        xs = [q[0] for q in outer]
        ys = [q[1] for q in outer]
        x, y = min(xs) + 0.3 * (max(xs) - min(xs)), max(ys) - 1.3
        if not footprint.inside([[(q[0], q[1]) for q in outer]], x, y):
            x, y = sum(xs) / len(xs), sum(ys) / len(ys)
        top = roof.ridge_z + 0.2
        bottom = slab_top + 0.01
    if kind == "plain":
        h = top + 0.7 - bottom
        batch.box(sp["wall"], IDENTITY, x, y, bottom, 0.62, 0.9, h)
        batch.box(sp["surround"], IDENTITY, x, y, bottom + h, 0.76, 1.04, 0.1)
        for dy in (-0.22, 0.22):
            pts, faces = tube((x, y + dy, bottom + h + 0.1), (x, y + dy, bottom + h + 0.38), 0.09, 12)
            batch.poly("fx_clay_cap", pts, faces)
    elif kind == "stone":
        h = top + 0.75 - bottom
        batch.box("fx_stone", IDENTITY, x, y, bottom, 0.68, 0.68, h)
        batch.box("fx_limestone", IDENTITY, x, y, bottom + h, 0.82, 0.82, 0.08)
        for dx in (-0.14, 0.14):
            pts, faces = tube((x + dx, y, bottom + h + 0.08), (x + dx, y, bottom + h + 0.34), 0.08, 10)
            batch.poly("fx_clay_cap", pts, faces)
    elif kind == "bodrum":
        h = top + 1.05 - bottom
        batch.box("fx_whitewash", IDENTITY, x, y, bottom, 0.6, 0.6, h)
        batch.box("fx_whitewash", IDENTITY, x, y, bottom + h + 0.22, 0.86, 0.86, 0.09)
        for dx, dy in ((-0.25, -0.25), (0.25, -0.25), (-0.25, 0.25), (0.25, 0.25)):
            batch.box("fx_whitewash", IDENTITY, x + dx, y + dy, bottom + h, 0.1, 0.1, 0.22)
    else:  # flue
        pts, faces = tube((x, y, bottom), (x, y, top + 1.0), 0.12, 12)
        batch.poly("fx_dark_metal", pts, faces)
        batch.box("fx_dark_metal", IDENTITY, x, y, top + 1.0, 0.34, 0.34, 0.04)


def _villa(model, level):
    """(the villa parts of the plan, this storey's number), or (None, 0) for other facades."""
    plan = getattr(model, "plan", None) or {}
    number = next((i for i, one in enumerate(plan.get("floors") or []) if one is level), None)
    house = villa.house({**plan, "look": getattr(model, "look", None)}) if number is not None else None
    return house, number or 0


def _boxes(model, boxes, name, tag=False):
    batch = Batch()
    for box in boxes:
        _shape(batch, box)
    return batch.emit(model, name, tag=tag)


def roof(model, level, top, above=None, drop=0.0):
    """The character's slab and roofs over one storey (heights local to the storey)."""
    sp = parts.storey(spec(model), is_ground(model, level))
    house, number = _villa(model, level)
    if house and house.wide(number):
        slab, under = house.eaves(number)
        return _boxes(model, slab, "Roof eaves", True) + _boxes(model, under, "Roof eaves soffit", True)
    z = level["height"]
    model.datum = IDENTITY
    made = []
    flat = sp["roof"] == "flat"
    planned = facades.plan_roofs(level, sp, above)
    front = house.front_roof() if house and top else None
    if front:
        planned.append(("front", front))
    if top:
        outer, holes = facades.outline(level)
        if outer is not None:
            plates = footprint.convex(facades.slab_rings(outer, holes, any(r.kind == "flat" for _, r in planned)))
            deck = blend_cladding.ensure(model, sp["deck"]) if flat else "slate"
            obj = model.mesh(*footprint.prisms(plates, z, z + facades.SLAB), "Roof slab", IDENTITY, deck)
            obj[ROOF_TAG] = 1
            # The slab edge shows until the parapet stands: it takes the wall finish.
            obj.data.materials.append(model.materials[blend_cladding.ensure(model, sp["wall"])])
            for poly in obj.data.polygons:
                if abs(poly.normal.z) < 0.5:
                    poly.material_index = 1
            made.append(obj)
        if outer is not None and sp.get("deck") == "fx_gravel":
            made += _roof_terrace(model, level, sp, outer, z + facades.SLAB)
    for role, plan_roof in planned:
        if not plan_roof.ok:
            print("PlanFilm: roof skipped:", plan_roof.reason)
            continue
        for note in plan_roof.notes:
            print("PlanFilm: roof:", note)
        made += _build(model, plan_roof, sp, role, drop, z + facades.SLAB)
    return made


def _roof_terrace(model, level, sp, outer, top):
    """A designed flat roof: paver margin inside the parapet, skylights, outlets."""
    inner = roofs._offset_ring(outer, -sp["parapet_thickness"])
    margin = roofs._offset_ring(outer, -(sp["parapet_thickness"] + 0.62))
    if not inner or not margin or not roofs._ring_simple(margin) or roofs._area(margin) <= 0:
        return []
    batch = Batch()
    # Pavers between the parapet and the gravel, one slab every 0.6 m.
    n = len(inner)
    for k in range(n):
        a, b = Vector((*inner[k], 0)), Vector((*inner[(k + 1) % n], 0))
        c, d = Vector((*margin[(k + 1) % n], 0)), Vector((*margin[k], 0))
        length = (b - a).length
        count = max(1, round(length / 0.6))
        for i in range(count):
            t0, t1 = i / count, (i + 1) / count
            gap = 0.006 / max(length, 0.1)
            quad = [a.lerp(b, t0 + gap), a.lerp(b, t1 - gap), d.lerp(c, t1 - gap), d.lerp(c, t0 + gap)]
            pts = [(p.x, -p.y, top + 0.03) for p in quad] + [(p.x, -p.y, top) for p in quad]
            batch.poly("fx_paver", pts, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5),
                                         (2, 3, 7, 6), (3, 0, 4, 7)])
    # Two rainwater outlets in the paver margin, at opposite corners.
    for k in sorted({0, n // 2}):
        p = (Vector(inner[k]) + Vector(margin[k])) / 2
        batch.box("fx_dark_metal", IDENTITY, p.x, -p.y, top + 0.03, 0.22, 0.22, 0.012)
    # Skylights over the largest rooms, clear of the margin.
    rooms = sorted(
        (r for r in facades.covered(level) if r["kind"] not in ("bath", "terrace")),
        key=lambda r: -r["rect"][2] * r["rect"][3],
    )
    ring = [list(margin)]
    for r in rooms[:2]:
        x, y, w, d = r["rect"]
        if w * d < 10:
            continue
        size = min(1.4, 0.32 * min(w, d))
        cx, cy = x + w / 2, y + d / 2
        if not all(footprint.inside(ring, cx + sx * size, cy + sy * size) for sx in (-1, 1) for sy in (-1, 1)):
            continue
        batch.box(sp["frame"], IDENTITY, cx, -cy, top, size + 0.16, size + 0.16, 0.2)
        batch.box("glass", IDENTITY, cx, -cy, top + 0.2, size, size, 0.02)
    return batch.emit(model, "Roof terrace", tag=True)


def _build(model, plan_roof, sp, role, drop, slab_top):
    r = roofs.to_blender(plan_roof)
    name = f"Roof {role}"
    made = []
    if r.kind == "flat":
        f = facades.flat_spec(sp, role)
        bevel = f.get("rounded", 0)
        made.append(_roof_mesh(model, r, {"parapet"}, name + " parapet", f["parapet_material"], bevel=bevel))
        made.append(_roof_mesh(model, r, {"coping"}, name + " coping", f["coping_material"], bevel=bevel))
        if role == "lower":
            # The lower deck has no slab of its own.
            made.append(_roof_mesh(model, r, {"deck"}, name + " deck", f["deck"]))
    else:
        laid = {
            "tiles": blend_laying.tiled_roof, "slates": blend_laying.slate_roof, "sheets": blend_laying.sheet_roof,
        }.get(sp.get("roof_pieces"), lambda *_: [])(model, r, name, sp["cover"].partition("@")[2])
        for obj in laid + blend_laying.roof_timbers(model, r, name, sp["soffit"]):
            obj[ROOF_TAG] = 1
            made.append(obj)
        made += _cover_pieces(model, r, sp, name + " cover", bool(laid))
        made.append(_roof_mesh(model, r, {"soffit"}, name + " soffit", sp["soffit"]))
        made.append(_roof_mesh(model, r, {"eave_fascia"}, name + " fascia", sp["fascia"]))
        batch, pipes = Batch(), Batch()
        if "upper_finish" in sp:
            ends = Batch()  # its name keeps it under the tiles while the roof is laid, see stretch()
            for mat, points, faces in facing.gable_meshes(r, sp, facades.SLAB if role == "main" else 0):
                ends.poly(mat, points, faces)
            made += ends.emit(model, name + " gable", tag=True)
        else:
            made.append(_roof_mesh(model, r, {"gable_end"}, name + " gable", sp["wall"]))
        _caps(batch, r, sp)
        if sp["gutter"]:
            _gutters(batch, pipes, r, r.footprint[0] if r.footprint else None, drop)
        made += batch.emit(model, name + " details", tag=True)
        made += pipes.emit(model, name + " pipes", tag=True)
    if role == "main":
        batch = Batch()
        outer = r.footprint[0] if r.footprint else []
        _chimney(batch, r, sp, outer, slab_top)
        made += batch.emit(model, name + " chimney", tag=True)
    return [m for m in made if m]


def stretch(obj, sweep, lag=0):
    """Close a roof object rear to front with the construction sweep of the film.

    The flat roof slab unfolds from its rear edge (a shape key), as the original
    slab does. Every other roof piece (each slope of the cover, trims, caps,
    chimney) stays rigid, so tiles and seams never change scale: it appears a
    little above its place when the sweep reaches its rear edge and settles down
    into place by the time the sweep has passed its front edge. ``sweep.edges``
    carries the film's own timing, so nothing here assumes a frame number.
    """
    ys = [v.co.y + obj.location.y for v in obj.data.vertices]
    if not ys or not sweep.edges:
        return
    back, front = max(ys), min(ys)
    depth = max(back - front, 1e-3)
    if obj.name.startswith("Roof slab"):
        _unfold(obj, sweep, lag, back, depth)
        return
    if obj.get("planfilm_laid"):
        blend_laying.lay_roof([obj], sweep.edges[0][0] + lag, sweep.edges[-1][0] + lag)
        return
    rear = -back  # plan y of the piece's rear edge
    last = sweep.edges[-1][0]
    start = next((t for t, edge in sweep.edges if edge > rear), last)
    end = next((t for t, edge in sweep.edges if edge >= rear + depth), last)
    sheet = bool(obj.active_material and obj.active_material.name == "fx_underlay")
    if sheet:
        start, end = last - 3, last  # the tiles above it are laid by now
        obj.location.z -= 0.03
    elif " chimney" in obj.name:
        # A chimney stands on the finished roof: it lands with the last piece.
        start, end = last - 8, last
    elif " cover" in obj.name:
        # The rafters stand before the cover comes down on them.
        first = sweep.edges[0][0]
        start = max(start, first + round(0.45 * (last - first)))
    else:
        # Soffits, trims, gables and caps run the whole roof; they settle as the
        # last slope lands, so a bare soffit never shows from above.
        start = max(start, end - 8)
    end = max(end, start + (3 if sheet else 8))
    home = obj.location.z
    obj.hide_render = True
    obj.keyframe_insert(data_path="hide_render", frame=start + lag - 1)
    obj.hide_render = False
    obj.keyframe_insert(data_path="hide_render", frame=start + lag)
    # Under-roof pieces would cover the slopes if they came from above.
    under = sheet or any(k in obj.name for k in (" soffit", " fascia", " gable"))
    obj.location.z = home + (0.0 if under else LIFT)
    obj.keyframe_insert(data_path="location", index=2, frame=start + lag)
    obj.location.z = home
    obj.keyframe_insert(data_path="location", index=2, frame=end + lag)
    for curve in getattr(obj.animation_data.action, "fcurves", []):
        if curve.data_path == "location":
            for point in curve.keyframe_points:
                point.interpolation = "BEZIER"
                point.easing = "EASE_OUT"


# How far above its place a roof piece appears before it settles (m).
LIFT = 0.9


def _unfold(obj, sweep, lag, back, depth):
    rear = -back
    local_back = max(v.co.y for v in obj.data.vertices)
    obj.shape_key_add(name="Basis", from_mix=False)
    folded = obj.shape_key_add(name="Retracted", from_mix=False)
    for p in folded.data:
        p.co.y = local_back
    shown = False
    for t, edge in sweep.edges:
        amount = max(0.0, min(1.0, (edge - rear) / depth))
        if t == sweep.edges[-1][0]:
            amount = 1.0
        if not amount:
            continue
        if not shown:
            obj.hide_render = True
            obj.keyframe_insert(data_path="hide_render", frame=t + lag - 1)
            obj.hide_render = False
            obj.keyframe_insert(data_path="hide_render", frame=t + lag)
            folded.value = 1.0
            folded.keyframe_insert(data_path="value", frame=t + lag - 1)
            shown = True
        folded.value = 1.0 - amount
        folded.keyframe_insert(data_path="value", frame=t + lag)
        if amount == 1:
            break


# ---------------------------------------------------------------- walls and openings


def _frame(level, index, inside):
    """Outer-face frame of an exterior wall: (M, sign, thickness, length) or None.

    Local x runs along the wall (x = sign * distance from the wall start), y points
    out of the house, z up from the storey floor; the origin is the wall start on
    the outer face.
    """
    if index in level.get("parapets", []):
        return None
    x1, y1, x2, y2, t = level["walls"][index][:5]
    length = math.hypot(x2 - x1, y2 - y1)
    if length < 0.3:
        return None
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    outward = facing.outward(inside, x1, y1, ux, uy, length, t)
    if outward is None:
        return None
    nx, ny = outward
    X = Vector((ux, -uy, 0))
    Y = Vector((nx, -ny, 0))
    sign = 1
    if X.cross(Y).z < 0:
        X, sign = -X, -1
    origin = Vector((x1 + nx * t / 2, -(y1 + ny * t / 2), 0))
    M = Matrix((
        (X.x, Y.x, 0, origin.x),
        (X.y, Y.y, 0, origin.y),
        (0, 0, 1, 0),
        (0, 0, 0, 1),
    ))
    return M, sign, t, length


def window_walls(model, level):
    sp = parts.storey(spec(model), is_ground(model, level))
    inside = facing.interior(sp, level)
    return {i: (sp, frame[1]) for i in range(len(level["walls"])) if (frame := _frame(level, i, inside))}


def arch(model, outside, op, thickness):
    """Keep the reveal in the joinery group, so it lands with its window."""
    sp, sign = outside
    head = heads.at(sp, op)
    if not head:
        return False
    M = Matrix.Translation((op["offset"], 0, op.get("sill", 0.86)))
    wall = blend_cladding.ensure(model, sp["wall"])
    frame = blend_cladding.ensure(model, sp["frame"])
    for points, faces, outer in heads.reveals(head, thickness, sign):
        obj = model.mesh(points, faces, "Window corner", M, wall)
        obj["window_corner"] = 1
        obj.data.materials.append(model.materials["wall"])
        mask = obj.data.attributes.new(blend_masonry.OUTSIDE, "FLOAT", "FACE")
        for poly in obj.data.polygons:
            poly.material_index = 0 if poly.index in outer else 1
            mask.data[poly.index].value = float(poly.index in outer)
    model.mesh(*heads.prism(head.glass(), -0.0025, 0.0025), "glass", M, "glass")
    for polygon, depth in head.joinery(sp["panes"]):
        model.mesh(*heads.prism(polygon, -depth / 2, depth / 2), "Window frame", M, frame)
    return True


def _openings(level, index):
    found = []
    for number, o in enumerate(level.get("openings", [])):
        if o.get("wall") != index:
            continue
        window = o["kind"] == "window"
        sill = o.get("sill", 0.86 if window else 0)
        head = sill + o.get("height", 1.38 if window else 2.18)
        found.append(dict(o, index=number, s=o["offset"], sill=sill, head=min(head, level["height"] - 0.02)))
    return sorted(found, key=lambda o: o["s"])


def _runs(length, cuts, extend=0.0):
    """Solid intervals of [-extend, length + extend] outside the given (a, b) cuts."""
    out, a = [], -extend
    for lo, hi in sorted(cuts):
        if lo > a:
            out.append((a, lo))
        a = max(a, hi)
    if length + extend > a:
        out.append((a, length + extend))
    return [(p, q) for p, q in out if q - p > 0.05]


def _space(op, ops, length):
    """Free wall either side of an opening along the wall (start side, end side)."""
    lo, hi = op["s"] - op["width"] / 2, op["s"] + op["width"] / 2
    before = max([o["s"] + o["width"] / 2 for o in ops if o["s"] < op["s"]], default=None)
    after = min([o["s"] - o["width"] / 2 for o in ops if o["s"] > op["s"]], default=None)
    left = (lo - before) / 2 if before is not None else lo
    right = (after - hi) / 2 if after is not None else length - hi
    return left, right


def _surround(b, sp, M, x, op, entry):
    """Window or door surround in the wall's outer-face frame, centred at local x."""
    out = sp.get("relief", 0.0)  # it reaches from the wall to the front of the facing
    w, sill, head = op["width"], op["sill"], op["head"]
    window = op["kind"] == "window"
    style = sp["window"]
    if style == "liner":
        depth = 0.13
        for side in (-1, 1):
            b.box(sp["frame"], M, x + side * (w / 2 - 0.012), -depth / 2 + 0.012, sill, 0.024, depth, head - sill)
        b.box(sp["frame"], M, x, -depth / 2 + 0.012, head - 0.024, w, depth, 0.024)
        if window:
            b.box(sp["sill"], M, x, -depth / 2 + 0.06, sill - 0.035, w + 0.06, depth + 0.1, 0.035)
    elif style == "surround":
        jamb = 0.16
        for side in (-1, 1):
            b.box(sp["surround"], M, x + side * (w / 2 + jamb / 2), 0.012 + out / 2, sill - (0.06 if window else 0),
                  jamb, 0.03 + out, head - sill + 0.2 + (0.06 if window else 0))
        b.box(sp["surround"], M, x, 0.012 + out / 2, head, w + 2 * jamb, 0.034 + out, 0.2)
        if window:
            b.box(sp["sill"], M, x, 0.03 + out / 2, sill - 0.075, w + 0.26, 0.09 + out, 0.075)
    elif style == "deep":
        jamb = 0.2
        for side in (-1, 1):
            b.box(sp["surround"], M, x + side * (w / 2 + jamb / 2), 0.055, sill - (0.09 if window else 0),
                  jamb, 0.13, head - sill + 0.21 + (0.09 if window else 0))
        b.box(sp["surround"], M, x, 0.055, head, w + 2 * jamb, 0.13, 0.21)
        if window:
            b.box(sp["sill"], M, x, 0.07, sill - 0.09, w + 0.36, 0.16, 0.09)
    elif style == "casing":
        jamb = 0.11
        for side in (-1, 1):
            b.box(sp["surround"], M, x + side * (w / 2 + jamb / 2), 0.014, sill - (0.05 if window else 0),
                  jamb, 0.028, head - sill + 0.15 + (0.05 if window else 0))
        b.box(sp["surround"], M, x, 0.014, head, w + 2 * jamb, 0.028, 0.15)
        b.box(sp["surround"], M, x, 0.045, head + 0.15, w + 2 * jamb + 0.06, 0.09, 0.03)
        if window:
            b.box(sp["sill"], M, x, 0.04, sill - 0.05, w + 0.3, 0.08, 0.05)
    return {"liner": 0.0, "surround": 0.16, "deep": 0.2, "casing": 0.11}[style]


def _curved(b, sp, M, x, op, head, space, clearance, thickness, feature):
    trim, jamb = head.surround(sp, space, clearance, thickness)
    if feature:
        house, cuts = feature
        trim.extend((house.slabs, p, 0, villa.STONE) for p in cuts)
        trim.extend(head.feature(house.dark, space, clearance))
    for material, polygon, back, front in trim:
        points, faces = heads.prism(polygon, back, front)
        b.poly(material, [M @ Vector((x + u, v, op["sill"] + z)) for u, v, z in points], faces)
    return jamb


def _shutters(b, sp, M, x, op, room, jamb, moving):
    """Keep folded leaves together on their jamb hinge during the staged opening."""
    window = []
    w, h = op["width"], op["head"] - op["sill"]
    for side, leaf, count in staging.shutter_leaves(w, h, room, jamb):
        hinge = x + side * (w / 2 + jamb + 0.015)
        cx = hinge + side * leaf / 2
        batch = Batch() if moving is not None else b
        for k in range(count):
            y = 0.03 + sp.get("relief", 0.0) + k * 0.042
            _leaf(batch, sp, M, cx, y, op["sill"] + 0.01, leaf, h - 0.02)
            if k < count - 1:
                batch.box("fx_dark_metal", M, hinge + side * 0.01, y + 0.02, op["sill"] + h * 0.2, 0.02, 0.03, 0.05)
        if moving is not None:
            window.append((batch, M @ Vector((hinge, y + 0.05, 0)), side))
    if window:
        moving.append(window)


def _leaf(b, sp, M, cx, y, z, w, h):
    mat = sp["shutter_colour"]
    d = 0.034
    if sp["shutters"] == "louvred":
        for side in (-1, 1):
            b.box(mat, M, cx + side * (w / 2 - 0.028), y, z, 0.056, d, h)
        for rz, rh in ((0, 0.08), (h - 0.08, 0.08), (h * 0.45, 0.06)):
            b.box(mat, M, cx, y, z + rz, w - 0.1, d, rh)
        inner = w - 0.11
        for lo, hi in ((0.08, h * 0.45), (h * 0.45 + 0.06, h - 0.08)):
            k = lo + 0.02
            while k + 0.03 < hi:
                b.box(mat, M, cx, y + 0.004, z + k, inner, 0.042, 0.007, turn=math.radians(48))
                k += 0.048
    else:
        planks = max(2, round(w / 0.15))
        for i in range(planks):
            pw = w / planks
            b.box(mat, M, cx - w / 2 + pw * (i + 0.5), y, z, pw - 0.008, d, h)
        for rz in (0.12, h - 0.22):
            b.box(mat, M, cx, y + d * 0.7, z + rz, w - 0.06, 0.022, 0.1)


def _entrance(b, sp, M, x, op):
    w, head = op["width"], op["head"]
    kind = sp["entrance"]
    if kind == "canopy":
        b.box("fx_anthracite", M, x, 0.65, head + 0.32, w + 1.5, 1.3, 0.11)
        b.box("light", M, x, 0.72, head + 0.315, w + 0.9, 0.04, 0.006)
    elif kind == "porch":
        span, depth = w + 1.2, 1.15
        z0 = head + 0.32
        rise = math.tan(math.radians(14)) * depth
        # Sloping metal canopy on two pale timber brackets.
        pts = [(x - span / 2, 0.0, z0 + rise), (x + span / 2, 0.0, z0 + rise),
               (x + span / 2, depth, z0), (x - span / 2, depth, z0)]
        top = [M @ Vector(p) for p in pts]
        low = [M @ Vector((p[0], p[1], p[2] - 0.09)) for p in pts]
        b.poly("fx_dark_metal", top + low, [(0, 1, 2, 3), (7, 6, 5, 4), (3, 2, 6, 7),
                                            (0, 3, 7, 4), (1, 5, 6, 2), (0, 4, 5, 1)])
        b.box("fx_pale_timber", M, x, depth - 0.03, z0 - 0.17, span, 0.05, 0.17)
        for side in (-1, 1):
            px = x + side * (span / 2 - 0.12)
            b.box("fx_pale_timber", M, px, depth / 2, z0 - 0.16, 0.08, depth, 0.14)
            b.box("fx_pale_timber", M, px, 0.25, z0 - 0.7, 0.08, 0.08, 0.6,
                  turn=-math.radians(40))


def _pergola(b, M, x, op, level):
    w = op["width"]
    span, depth = w + 1.3, 2.3
    z = min(level["height"] - 0.12, op["head"] + 0.42)
    mat = "fx_whitewash"
    for side in (-1, 1):
        px = x + side * (span / 2 - 0.1)
        b.box(mat, M, px, depth - 0.1, 0, 0.2, 0.2, z)
    b.box(mat, M, x, depth - 0.1, z, span + 0.3, 0.16, 0.22)
    b.box(mat, M, x, 0.09, z, span + 0.3, 0.18, 0.2)
    count = max(3, round(span / 0.5))
    for i in range(count + 1):
        px = x - span / 2 + span * i / count
        b.box(mat, M, px, depth / 2, z + 0.2, 0.08, depth + 0.35, 0.16)


def dress(model, level, entry=None, shutters=None):
    """Surrounds, shutters, plinth, accent wall, entrance and pergola for one storey."""
    ground = is_ground(model, level)
    sp = parts.storey(spec(model), ground)
    house, number = _villa(model, level)
    features = house.arch_cladding(number) if house and sp.get("head") else {}
    b, curved = Batch(), Batch()
    if ground and "upper_finish" in sp:
        floors = model.plan["floors"]
        for points, faces in facing.bands(sp, level, floors[1] if len(floors) > 1 else None):
            b.poly(sp["surround"], points, faces)
    best_glass = None
    accent = None
    inside = facing.interior(sp, level)
    for index in range(len(level.get("walls", []))):
        frame = _frame(level, index, inside)
        if not frame:
            continue
        M, sign, t, length = frame
        ops = _openings(level, index)
        is_entry = False
        for op in ops:
            x = sign * op["s"]
            here = entry is not None and op["kind"] == "door" and _matches(level, index, op, entry)
            is_entry = is_entry or here
            if op["kind"] == "passage":
                continue
            head = heads.at(sp, op)
            if head:
                space = min(_space(op, ops, length)) - 0.005
                clearance = level["height"] - op["sill"] - head.height
                feature = features.get(op["index"])
                jamb = _curved(curved, sp, M, x, op, head, space, clearance, t,
                               (house, feature) if feature else None)
            else:
                style = dict(sp, window="liner") if heads.near_light(sp, op, ops) else sp
                jamb = _surround(b, style, M, x, op, here)
            if op["kind"] == "window" and sp["shutters"]:
                left, right = _space(op, ops, length)
                room = (left, right) if sign > 0 else (right, left)
                leaf = dict(op, head=op["sill"] + head.spring) if head else op
                _shutters(b, sp, M, x, leaf, room, jamb, shutters)
            if here and not heads.near_light(sp, op, ops):
                _entrance(b, sp, M, x, op)
            if (
                op["kind"] == "window" and op["sill"] < 0.5 and op["width"] >= 1.5
                and M.col[1].y < -0.7  # facing the front (+y on the plan)
                and (best_glass is None or op["width"] > best_glass[2]["width"])
            ):
                best_glass = (M, x, op)
        if sp["plinth"] and is_ground(model, level):
            cuts = [(o["s"] - o["width"] / 2, o["s"] + o["width"] / 2) for o in ops if o["sill"] < 0.5]
            for a, c in _runs(length, cuts, t / 2 + 0.03):
                mid = sign * (a + c) / 2
                b.box(sp["plinth"], M, mid, 0.012, -0.1, c - a, 0.034, 0.5)
        if sp["accent"] and is_entry:
            accent = (index, M, sign, t, length, ops)
    # The accent field runs up to the parapet and the pergola stands free: they are
    # emitted apart ("Facade tall") so the staged opening can fit them after the roof.
    tall = Batch()
    if accent:
        _accent(tall, sp, level, entry, *accent)
    if sp["pergola"] and entry is not None and best_glass:
        _pergola(tall, best_glass[0], best_glass[1], best_glass[2], level)
    if house:
        for part in [*house.front_parts(number), *house.shapes(number)]:
            _shape(tall, part)
    bevel = {"fx_whitewash": 0.035}
    if parts.plain(sp["wall"]) == "fx_whitewash":
        bevel[sp["wall"]] = 0.035
    made = b.emit(model, "Facade", bevel=bevel) + tall.emit(model, "Facade tall", bevel=bevel)
    made += curved.emit(model, "Facade arch")
    if sp.get("wall_pieces") == "stones":
        arches = []
        walls = outside(level, sp, arches)
        if walls:
            low = -0.1 if is_ground(model, level) else 0.0
            top = level["height"] + (facades.SLAB if _is_top(model, level) else 0.0)
            made.append(blend_laying.stone_facing(model, walls, low, top, "Facade stones",
                                                  sp["wall"].partition("@")[2], arches))
    return made


def _is_top(model, level):
    last = ((getattr(model, "plan", None) or {}).get("floors") or [None])[-1]
    return level is last


def outside(level, sp=None, arches=None):
    """The outside faces of a storey with their openings, or [] without an outline."""
    outer, holes = facades.outline(level)
    if outer is None:
        return []
    found = []
    rails = set(level.get("parapets", []))
    for index, (x1, y1, x2, y2, _t) in enumerate(w[:5] for w in level.get("walls", [])):
        length = math.hypot(x2 - x1, y2 - y1)
        if index in rails or length < 0.3:
            continue
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        for o in _openings(level, index):
            opening = (x1 + ux * o["s"], y1 + uy * o["s"], ux, uy, o["width"], o["sill"], o["head"])
            found.append(opening)
            head = heads.at(sp, o) if sp else None
            if head and arches is not None:
                arches.append((opening, head))
    return laying.faces(outer, holes, found)


def _matches(level, index, op, entry):
    x1, y1, x2, y2 = level["walls"][index][:4]
    length = math.hypot(x2 - x1, y2 - y1)
    cx = x1 + (x2 - x1) / length * op["s"]
    cy = y1 + (y2 - y1) / length * op["s"]
    return abs(cx - entry[0]) < 0.3 and abs(cy - entry[1]) < 0.3


def _accent(b, sp, level, entry, index, M, sign, t, length, ops):
    """One timber field: the solid wall beside the entrance door, wrapped over it."""
    doors = [o for o in ops if o["kind"] == "door" and _matches(level, index, o, entry)]
    if not doors:
        return
    door = doors[0]
    cuts = [(o["s"] - o["width"] / 2, o["s"] + o["width"] / 2) for o in ops]
    runs = _runs(length, cuts, t / 2 + 0.025)
    lo, hi = door["s"] - door["width"] / 2, door["s"] + door["width"] / 2
    beside = [r for r in runs if abs(r[1] - lo) < 0.01 or abs(r[0] - hi) < 0.01]
    if not beside:
        return
    a, c = max(beside, key=lambda r: r[1] - r[0])
    if c - a < 0.9:
        return
    top = level["height"] + (sp.get("parapet", 0) if sp["roof"] == "flat" else -0.02)
    b.box(sp["accent"], M, sign * (a + c) / 2, 0.016, -0.05, c - a, 0.032, top + 0.05)
    b.box(sp["accent"], M, sign * door["s"], 0.016, door["head"], door["width"], 0.032, top - door["head"])


def staged(model):
    """Facade materials that take the staged opening's masonry and plaster."""
    sp = spec(model)
    names = (sp["wall"], sp.get("upper")) if sp else ()
    return [name for name in dict.fromkeys(names) if name and name in model.materials]


def door_style(model):
    """Leaf recipe for blend_facade.leaf: None keeps the original door."""
    sp = spec(model)
    if not sp:
        return None
    metal = blend_cladding.ensure(model, "fx_dark_metal" if sp["door"] == "plank" else "fx_metal")
    return sp["door"], blend_cladding.ensure(model, sp["door_colour"]), metal


def is_ground(model, level):
    """True for the plan's first storey (the one standing on the ground)."""
    first = ((getattr(model, "plan", None) or {}).get("floors") or [None])[0]
    return level is first


def portal_style(model, level=None):
    """Materials for a recessed terrace portal: piers, cap, frame and railing kind."""
    sp = parts.storey(spec(model), level is None or is_ground(model, level))
    cap = sp.get("coping_material") or (sp["surround"] if sp["window"] == "surround" else sp["fascia"])
    return dict(
        pier=blend_cladding.ensure(model, sp["wall"] if sp["pier"] == "wall" else sp["frame"]),
        frame=blend_cladding.ensure(model, sp["frame"]),
        cap=blend_cladding.ensure(model, cap),
        rail=sp["balustrade"],
    )


def balustrade(model, x0, x1, y, z0, height=1.08):
    """A railing along plan x from x0 to x1 at Blender y; False keeps the glass one."""
    sp = spec(model)
    kind = sp["balustrade"]
    if kind == "glass":
        return False
    span = x1 - x0
    mid = (x0 + x1) / 2
    b = Batch()
    if kind == "solid":
        b.box(sp["wall"], IDENTITY, mid, y, z0, span, 0.16, height - 0.1)
        b.box(sp.get("coping_material") or sp["wall"], IDENTITY, mid, y, z0 + height - 0.1, span + 0.04, 0.2, 0.1)
    else:
        mat = "fx_dark_metal" if kind == "iron" else sp["frame"]
        bar, step = (0.018, 0.12) if kind == "iron" else (0.045, 0.1)
        b.box(mat, IDENTITY, mid, y, z0 + height - 0.05, span, 0.06 if kind == "iron" else 0.09, 0.05)
        b.box(mat, IDENTITY, mid, y, z0 + 0.08, span, 0.03, 0.04)
        count = max(2, int(span / step))
        for i in range(count + 1):
            b.box(mat, IDENTITY, x0 + span * i / count, y, z0 + 0.08, bar, bar if kind == "iron" else 0.03,
                  height - 0.13)
    model.datum = IDENTITY
    b.emit(model, "Facade railing", bevel={"fx_whitewash": 0.035})
    return True
