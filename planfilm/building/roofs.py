"""Roof geometry for PlanFilm houses: hip, gable, shed and flat with parapet.

Standard library only, no Blender import, so every roof can be unit-tested.
All lengths are metres, angles degrees. Coordinates are the caller's (x, y)
plan frame plus z up; faces are wound counter-clockwise when (x, y, z) is read
as a right-handed frame, so top faces have +z normals there. PlanFilm plans use
+y down; ``to_blender`` maps a roof to Blender axes (x, -y, z) and rewinds the
faces so the normals still point outward.

Public functions (every one returns a ``Roof`` and never raises on input):

    hip(footprint, holes=(), overhang=0.5, pitch=30, base_height=0, thickness=0.2)
    gable(footprint, holes=(), overhang=0.5, pitch=35, base_height=0, thickness=0.2)
    shed(footprint, holes=(), overhang=0.5, pitch=12, base_height=0, thickness=0.2, uphill=None)
    flat(footprint, holes=(), base_height=0, parapet_height=0.9, parapet_thickness=0.2,
         coping_overhang=0.03, coping_thickness=0.05)

``footprint`` is the outer face of the walls, a list of (x, y) in either
winding, concave allowed; ``holes`` are courtyards inside it. ``base_height``
is the top of the walls. A sloped roof is a slab of vertical ``thickness``:
its underside meets the wall line exactly at ``base_height`` (so the eave
hangs a little lower, as rafters on a wall plate do), its top surface is the
``slope`` faces, the underside copy is ``soffit``, the vertical edge band all
round the eave and rakes is ``eave_fascia``, and the vertical infill between
the wall top and the roof underside (gable triangles, shed side walls) is
``gable_end``. ``Roof.ok`` False means "use flat instead"; ``reason`` says why.
"""

import math
from dataclasses import dataclass, field

MIN_EDGE = 0.05  # outline edges shorter than this are merged away (m)
NEAR_PARALLEL = 0.5  # consecutive edges turning less than this are merged (degrees)
NEAR_PARALLEL_SHIFT = 0.05  # ...if dropping the corner moves the outline by less than this (m)
COLLINEAR = 0.002  # corners this close to their neighbours' chord are dropped regardless (m)
PLANAR_TOL = 0.001  # m
PITCH_TOL = 0.1  # degrees
TAGS = ("slope", "gable_end", "eave_fascia", "soffit", "deck", "parapet", "coping")


@dataclass
class Roof:
    ok: bool
    kind: str
    reason: str = ""
    vertices: list = field(default_factory=list)  # [(x, y, z)]
    faces: list = field(default_factory=list)  # [[vertex index, ...]]
    tags: list = field(default_factory=list)  # one of TAGS per face
    downhill: list = field(default_factory=list)  # per face: unit (x, y, z) in the face pointing downhill, or None
    ridges: list = field(default_factory=list)  # [(i, j)] vertex index pairs on the top surface
    hips: list = field(default_factory=list)
    valleys: list = field(default_factory=list)
    rakes: list = field(default_factory=list)  # sloped free edges (gable verges)
    footprint: list = field(default_factory=list)  # cleaned wall rings, outer CCW then holes CW
    eave: list = field(default_factory=list)  # eave outline rings the roof covers
    eave_z: float = 0.0  # lowest top-surface height (at the eave)
    ridge_z: float = 0.0  # highest top-surface height
    rise: float = 0.0  # underside height above base_height at the ridge
    notes: list = field(default_factory=list)

    def as_dict(self):
        return {k: getattr(self, k) for k in self.__dataclass_fields__}


def _fail(kind, reason, notes=None):
    return Roof(ok=False, kind=kind, reason=reason, notes=list(notes or []))


# ======================================================================================================
# Straight skeleton.
#
# Ported to Python from lib/straight-skeleton.mjs in https://github.com/mzhao1599/gingerplan
# (fetched 2026-12-17). The port keeps the algorithm and its self-check; names follow the original.
#
# MIT License
#
# Copyright (c) 2026 Max Zhao
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.
#
# Method (from the original): the wavefront (every edge moving inward at speed 1) is simulated event by
# event. Each wavefront vertex is a ray (origin, start time, velocity). All events at the same time are
# handled together: vertices that meet merge into one node, vertices landing on an edge split it, and the
# wavefront is re-linked around each node by which directions stay inside every piece meeting there.
# Afterwards verify() proves the result is a closed roof; if not, ok is False with a reason.
# ======================================================================================================

_TAU = 2 * math.pi
_SK_TOLERANCE = 1e-8
_SK_MAX_CORNERS = 1000


class _Refuse(Exception):
    pass


class _Obj:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def _area2(P):
    a = 0.0
    n = len(P)
    for i in range(n):
        p, q = P[i], P[(i + 1) % n]
        a += p[0] * q[1] - q[0] * p[1]
    return a


def _sk_clean_ring(ring, ccw, scale, minx, miny, eps):
    P = []
    for p in ring:
        x, y = float(p[0]), float(p[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise _Refuse("a point is not a finite number")
        P.append(((x - minx) / scale, (y - miny) / scale))
    n = len(P)
    P = [p for i, p in enumerate(P) if math.hypot(p[0] - P[(i + 1) % n][0], p[1] - P[(i + 1) % n][1]) > eps]
    K = [{"p": p, "gone": []} for p in P]

    def off(a, c, q):
        sx, sy = c[0] - a[0], c[1] - a[1]
        L = math.hypot(sx, sy)
        if L == 0:
            return 0.0
        return abs(sx * (q[1] - a[1]) - sy * (q[0] - a[0])) / L

    changed = True
    while changed and len(K) >= 3:
        changed = False
        for i in range(len(K)):
            A, B, C = K[(i + len(K) - 1) % len(K)], K[i], K[(i + 1) % len(K)]
            a, b, c = A["p"], B["p"], C["p"]
            if any(off(a, c, q) > eps for q in [b] + A["gone"] + B["gone"]):
                continue
            if (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]) < 0:
                raise _Refuse("the outline doubles back on itself (a zero-width spike)")
            A["gone"].extend([b] + B["gone"])
            K.pop(i)
            changed = True
            break
    P = [k["p"] for k in K]
    if len(P) < 3:
        raise _Refuse("a ring has fewer than 3 corners")
    A = _area2(P)
    if abs(A) < 1e-14:
        raise _Refuse("the outline has no area (it may cross itself)")
    if (A > 0) != ccw:
        P.reverse()
    return P


def _segs_touch(p, q, r, s):
    def o(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def on(a, b, c):
        return (
            min(a[0], b[0]) - 1e-12 <= c[0] <= max(a[0], b[0]) + 1e-12
            and min(a[1], b[1]) - 1e-12 <= c[1] <= max(a[1], b[1]) + 1e-12
        )

    d1, d2, d3, d4, e = o(r, s, p), o(r, s, q), o(p, q, r), o(p, q, s), 1e-14
    if ((d1 > e and d2 < -e) or (d1 < -e and d2 > e)) and ((d3 > e and d4 < -e) or (d3 < -e and d4 > e)):
        return True
    return (
        (abs(d1) <= e and on(r, s, p))
        or (abs(d2) <= e and on(r, s, q))
        or (abs(d3) <= e and on(p, q, r))
        or (abs(d4) <= e and on(p, q, s))
    )


def _point_in_ring(x, y, P):
    inside = False
    j = len(P) - 1
    for i in range(len(P)):
        a, b = P[i], P[j]
        if (a[1] > y) != (b[1] > y) and x < (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]:
            inside = not inside
        j = i
    return inside


def _sk_check_simple(rings):
    segs = []
    for r, P in enumerate(rings):
        for i, p in enumerate(P):
            segs.append((r, i, len(P), p, P[(i + 1) % len(P)]))
    order = sorted(range(len(segs)), key=lambda k: min(segs[k][3][0], segs[k][4][0]))
    for x in range(len(order)):
        s = segs[order[x]]
        sx = max(s[3][0], s[4][0])
        for y in range(x + 1, len(order)):
            t = segs[order[y]]
            if min(t[3][0], t[4][0]) > sx + 1e-12:
                break
            if s[0] == t[0] and (abs(s[1] - t[1]) == 1 or abs(s[1] - t[1]) == s[2] - 1):
                continue
            if _segs_touch(s[3], s[4], t[3], t[4]):
                raise _Refuse("the outline crosses or touches itself")
    for h in range(1, len(rings)):
        x, y = rings[h][0]
        if not _point_in_ring(x, y, rings[0]):
            raise _Refuse("a hole is not inside the outline")
        for g in range(1, len(rings)):
            if g != h and _point_in_ring(x, y, rings[g]):
                raise _Refuse("a hole is inside another hole")


def _velocity(A, B):
    sx, sy = A.nx + B.nx, A.ny + B.ny
    c = (sx * sx + sy * sy) / 2
    if not c > 1e-30:
        return None
    return (sx / c, sy / c)


def straight_skeleton(outer, holes=(), tolerance=_SK_TOLERANCE, max_corners=_SK_MAX_CORNERS):
    """Straight skeleton of a polygon with holes.

    Returns {"ok": bool, "reason": str, "nodes": [(x, y, t)], "faces": [{"edge", "nodes", "neighbors"}],
    "edges": [{"ring", "index", "a", "b"}], "rings": [...]}; t is the distance the wavefront travelled
    (the roof height at slope 1). Face i belongs to input edge i, is wound counter-clockwise and starts
    with that edge. neighbors[k] is the face across side k (-1 for the eave).
    """
    res = None
    ladder = [e for i, e in enumerate([tolerance, tolerance * 100, tolerance / 100, tolerance / 1e4])
              if i == 0 or (1e-12 <= e <= 1e-3)]
    for eps in ladder:
        stage = {"input": True}
        try:
            sk = _sk_build(outer, list(holes), max_corners, eps, stage)
            check = _sk_verify(sk)
            sk["ok"] = check[0]
            if not check[0]:
                sk["reason"] = check[1]
            res = _sk_finish(sk)
        except _Refuse as err:
            res = {"ok": False, "reason": str(err)}
        except Exception as err:  # noqa: BLE001 - a bookkeeping failure is a refusal, never a crash
            res = {"ok": False, "reason": "internal error: %s" % err}
        res["tolerance"] = eps
        if res["ok"] or stage["input"]:
            break
    return res


def _sk_build(outer_in, holes_in, max_corners, eps, stage):
    if not (1e-12 <= eps <= 1e-3):
        raise _Refuse("tolerance must be between 1e-12 and 1e-3")
    ANG = eps / 2
    allp = list(outer_in) + [p for h in holes_in for p in h]
    if not allp:
        raise _Refuse("no points")
    if len(allp) > max_corners:
        raise _Refuse("%d corners is more than max_corners (%d)" % (len(allp), max_corners))
    xs = [float(p[0]) for p in allp]
    ys = [float(p[1]) for p in allp]
    if not all(math.isfinite(v) for v in xs + ys):
        raise _Refuse("a point is not a pair of finite numbers")
    minx, miny, maxx, maxy = min(xs), min(ys), max(xs), max(ys)
    scale = max(maxx - minx, maxy - miny)
    if not (scale > 0) or not math.isfinite(scale):
        raise _Refuse("the shape has no size")
    rings = [_sk_clean_ring(outer_in, True, scale, minx, miny, eps)] + [
        _sk_clean_ring(h, False, scale, minx, miny, eps) for h in holes_in
    ]
    _sk_check_simple(rings)
    stage["input"] = False

    edges, nodes, traj, consumed = [], [], [], []

    def add_node(x, y, t):
        nodes.append((x, y, t))
        return len(nodes) - 1

    vid = [0]

    def mk_vert(ein, eout, x, y, t, node):
        v = _velocity(edges[ein], edges[eout])
        if v is None:
            raise _Refuse("two opposite edges met head-on at a point (a slit); not supported")
        vid[0] += 1
        E1, E2 = edges[ein], edges[eout]
        return _Obj(id=vid[0], ein=ein, eout=eout, ox=x, oy=y, t0=t, vx=v[0], vy=v[1], node=node,
                    next=None, prev=None, reflex=E1.dx * E2.dy - E1.dy * E2.dx < -1e-12,
                    segNext=None, ee=None, se=None, round=None, reg=None, inSub=None, outSub=None)

    def pos(v, t):
        return (v.ox + v.vx * (t - v.t0), v.oy + v.vy * (t - v.t0))

    region = []
    for r, P in enumerate(rings):
        base, n = len(edges), len(P)
        for i in range(n):
            a, b = P[i], P[(i + 1) % n]
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            dx, dy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
            edges.append(_Obj(id=base + i, ring=r, index=i, a=a, b=b, dx=dx, dy=dy, nx=-dy, ny=dx,
                              d=-dy * a[0] + dx * a[1], len=L, n0=None, n1=None))
        vs = [mk_vert(base + (i + n - 1) % n, base + i, p[0], p[1], 0.0, add_node(p[0], p[1], 0.0))
              for i, p in enumerate(P)]
        for i, v in enumerate(vs):
            v.next = vs[(i + 1) % n]
            v.prev = vs[(i + n - 1) % n]
        for i, e in enumerate(edges[base:]):
            e.n0 = vs[i].node
            e.n1 = vs[(i + 1) % n].node
        region.append(vs[0])
    regions = [region]

    def loop_verts(v0):
        out = [v0]
        v = v0.next
        while v is not v0:
            out.append(v)
            if len(out) > 1000000:
                raise RuntimeError("broken loop")
            v = v.next
        return out

    def edge_event(v, t):
        w = v.next
        E = edges[v.eout]
        pv, pw = pos(v, t), pos(w, t)
        L0 = E.dx * (pw[0] - pv[0]) + E.dy * (pw[1] - pv[1])
        rate = E.dx * (w.vx - v.vx) + E.dy * (w.vy - v.vy)
        return t - L0 / rate if rate < 0 else math.inf

    def split_candidate(u, a, t):
        b = a.next
        if a is u or b is u:
            return
        E = edges[a.eout]
        pu = pos(u, t)
        f0 = E.nx * pu[0] + E.ny * pu[1] - E.d - t
        rate = E.nx * u.vx + E.ny * u.vy - 1
        if not (rate < 0) or f0 <= 0:
            return
        te = t - f0 / rate
        if not (te > t) or te >= u.se[0]:
            return
        q, qa, qb = pos(u, te), pos(a, te), pos(b, te)
        s = E.dx * q[0] + E.dy * q[1]
        sa = E.dx * qa[0] + E.dy * qa[1]
        sb = E.dx * qb[0] + E.dy * qb[1]
        if sa - eps <= s <= sb + eps:
            u.se = (te, a, b)

    def step(reg, t):
        verts = [v for v0 in reg for v in loop_verts(v0)]
        P = [pos(v, t) for v in verts]
        parent = list(range(len(verts)))

        def find(i):
            while parent[i] != i:
                parent[i] = parent[parent[i]]
                i = parent[i]
            return i

        byX = sorted(range(len(verts)), key=lambda i: P[i][0])
        for x in range(len(byX)):
            for y in range(x + 1, len(byX)):
                i, j = byX[x], byX[y]
                if P[j][0] - P[i][0] > eps:
                    break
                if abs(P[j][1] - P[i][1]) <= eps and math.hypot(P[j][0] - P[i][0], P[j][1] - P[i][1]) <= eps:
                    parent[find(i)] = find(j)
        index = {v: i for i, v in enumerate(verts)}
        again = True
        stamp = 0
        while again:
            again = False
            clusters, cluster_of = {}, {}
            for i, v in enumerate(verts):
                r = find(i)
                if r not in clusters:
                    clusters[r] = _Obj(verts=[], x=0.0, y=0.0, node=-1, passages=[], r=r, stamp=-1, dies=False)
                c = clusters[r]
                c.verts.append(v)
                c.x += P[i][0]
                c.y += P[i][1]
                cluster_of[v] = c
            for c in clusters.values():
                c.x /= len(c.verts)
                c.y /= len(c.verts)
                for v in c.verts:
                    p = P[index[v]]
                    if math.hypot(p[0] - c.x, p[1] - c.y) > 4 * eps:
                        raise _Refuse("too many corners meet near one point at time %.6g" % t)
            touches = {}
            cl = list(clusters.values())
            x0 = min(c.x for c in cl)
            y0 = min(c.y for c in cl)
            x1 = max(c.x for c in cl)
            y1 = max(c.y for c in cl)
            G = math.ceil(math.sqrt(len(cl)))
            h = max(2 * eps, max(x1 - x0, y1 - y0) / G)
            grid = {}
            for c in cl:
                k = (math.floor((c.x - x0) / h), math.floor((c.y - y0) / h))
                grid.setdefault(k, []).append(c)
            for a in verts:
                b = a.next
                ca, cb = cluster_of[a], cluster_of[b]
                pa, pb = P[index[a]], P[index[b]]
                sx, sy = pb[0] - pa[0], pb[1] - pa[1]
                L = math.hypot(sx, sy)
                m = max(1, math.ceil(L / h))
                near = []
                stamp += 1
                for k in range(m + 1):
                    ix = math.floor((pa[0] + sx * k / m - x0) / h)
                    iy = math.floor((pa[1] + sy * k / m - y0) / h)
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            for c in grid.get((ix + dx, iy + dy), ()):
                                if c.stamp != stamp:
                                    c.stamp = stamp
                                    near.append(c)
                for c in near:
                    if ca is c or cb is c:
                        continue
                    qx, qy = c.x - pa[0], c.y - pa[1]
                    if L <= eps:
                        if math.hypot(qx, qy) <= eps:
                            parent[find(c.r)] = find(index[a])
                            again = True
                        continue
                    if abs(qx * sy - qy * sx) / L > eps:
                        continue
                    s = (qx * sx + qy * sy) / L
                    if s < -eps or s > L + eps:
                        continue
                    if s <= eps or s >= L - eps:
                        parent[find(c.r)] = find(index[a if s <= eps else b])
                        again = True
                        continue
                    touches.setdefault(a, []).append((s, c))
        subs, loops = [], []
        for v0 in reg:
            stops = []
            for v in loop_verts(v0):
                stops.append(_Obj(c=cluster_of[v], verts=[v], ein=v.ein, eout=v.eout))
                for s, c in sorted(touches.get(v, []), key=lambda q: q[0]):
                    stops.append(_Obj(c=c, verts=[], ein=v.eout, eout=v.eout))
            loops.append(stops)
        anything = any(len(c.verts) > 1 for c in clusters.values()) or bool(touches)
        if not anything:
            return [reg]
        counters["events"] += 1
        for stops in loops:
            k = next((i for i in range(len(stops)) if stops[i].c is not stops[i - 1].c), -1)
            if k < 0:
                stops[0].c.dies = True
                continue
            rot = stops[k:] + stops[:k]
            runs = []
            for s in rot:
                last = runs[-1] if runs else None
                if last is not None and last.c is s.c:
                    last.verts.extend(s.verts)
                    last.eout = s.eout
                else:
                    runs.append(_Obj(c=s.c, verts=list(s.verts), ein=s.ein, eout=s.eout,
                                     inSub=None, outSub=None, joined=False))
            for i in range(len(runs)):
                a, b = runs[i], runs[(i + 1) % len(runs)]
                if a.eout != b.ein:
                    raise RuntimeError("loop bookkeeping")
                sub = _Obj(frm=a.c, to=b.c, e=a.eout, out=None, inn=None, dead=False)
                subs.append(sub)
                a.outSub = sub
                b.inSub = sub
            for r in runs:
                r.c.passages.append(r)
        by_ends = {}
        for sub in subs:
            if sub.frm is not sub.to:
                by_ends.setdefault((sub.frm.r, sub.to.r), []).append(sub)

        def join(c, s_out, s_in):
            P1 = next(p for p in c.passages if p.outSub is s_out)
            P2 = next(p for p in c.passages if p.inSub is s_in)
            c.passages = [p for p in c.passages if p is not P1 and p is not P2]
            if P1 is not P2:
                c.passages.append(_Obj(c=c, verts=P1.verts + P2.verts, inSub=P1.inSub, outSub=P2.outSub,
                                       joined=True))

        for s1 in subs:
            if s1.frm is s1.to or s1.dead:
                continue
            back = next((q for q in by_ends.get((s1.to.r, s1.frm.r), []) if not q.dead), None)
            if back is None:
                continue
            s1.dead = back.dead = True
            join(s1.frm, s1, back)
            join(s1.to, back, s1)
        made = []

        def ang(x, y):
            a = math.atan2(y, x)
            return a + _TAU if a < 0 else a

        def near_ang(a, b):
            d = abs(a - b)
            return min(d, _TAU - d) <= ANG

        for c in clusters.values():
            ps = c.passages
            if not c.dies and len(ps) == 1 and not ps[0].joined and len(ps[0].verts) == 1 and len(c.verts) == 1:
                v = ps[0].verts[0]
                v.inSub = ps[0].inSub
                v.outSub = ps[0].outSub
                ps[0].inSub.inn = v
                ps[0].outSub.out = v
                made.append(v)
                continue
            c.node = add_node(c.x, c.y, t)
            for v in c.verts:
                traj.append((v.node, c.node, v.ein, v.eout))
            if not ps:
                continue
            wedges = []
            for p in ps:
                Ei, Eo = edges[p.inSub.e], edges[p.outSub.e]
                ao, ai = ang(Eo.dx, Eo.dy), ang(-Ei.dx, -Ei.dy)
                w = ai - ao
                if w < 0:
                    w += _TAU
                if Ei.dx * Eo.dx + Ei.dy * Eo.dy < 0 and abs(Ei.dx * Eo.dy - Ei.dy * Eo.dx) < ANG:
                    continue
                wedges.append((p, ao, ai, w))
            if not wedges:
                continue
            dirs = sorted([q[1] for q in wedges] + [q[2] for q in wedges])
            groups = []
            for a in dirs:
                if not groups or a - groups[-1] > ANG:
                    groups.append(a)
            if len(groups) > 1 and groups[0] + _TAU - groups[-1] <= ANG:
                groups.pop()
            k = len(wedges)
            for g in range(len(groups)):
                g0 = groups[g]
                g1 = groups[g + 1] if g + 1 < len(groups) else groups[0] + _TAU
                if g1 - g0 <= ANG:
                    continue
                mid = (g0 + g1) / 2
                cover = 0
                for q in wedges:
                    d = (mid - q[1]) % _TAU
                    if d < q[3]:
                        cover += 1
                if cover != k:
                    continue
                outs = [q for q in wedges if near_ang(q[1], g0)]
                ins = [q for q in wedges if near_ang(q[2], g1 % _TAU)]
                if len(outs) != 1 or len(ins) != 1:
                    raise _Refuse("two pieces of the wavefront overlap along a line")
                out_sub, in_sub = outs[0][0].outSub, ins[0][0].inSub
                if out_sub.out is not None or in_sub.inn is not None:
                    raise RuntimeError("edge used twice")
                v = mk_vert(in_sub.e, out_sub.e, c.x, c.y, t, c.node)
                v.inSub = in_sub
                v.outSub = out_sub
                in_sub.inn = v
                out_sub.out = v
                made.append(v)
        for s in subs:
            if (s.out is None) != (s.inn is None):
                raise _Refuse("the wavefront came apart at time %.6g (an edge kept at one end only)" % t)
            if s.out is None:
                consumed.append((s.e, s.frm.node, s.to.node))
        for v in made:
            v.next = v.outSub.inn
            v.next.prev = v
        live = dict.fromkeys(made)
        for v in made:
            if v.ein != v.eout or v not in live:
                continue
            if v.next is v:
                raise _Refuse("a loop shrank to a single edge")
            v.prev.next = v.next
            v.next.prev = v.prev
            del live[v]
        seen, outers, holes = set(), [], []
        for v in list(live):
            if v in seen:
                continue
            vs = loop_verts(v)
            seen.update(vs)
            pts = [pos(u, t) for u in vs]
            A = _area2(pts)
            span = 0.0
            for p in pts:
                span = max(span, abs(p[0] - pts[0][0]), abs(p[1] - pts[0][1]))
            if len(vs) < 3 or span < eps:
                ends = []
                for i, u in enumerate(vs):
                    if u.t0 == t:
                        ends.append(u.node)
                    else:
                        kk = add_node(pts[i][0], pts[i][1], t)
                        traj.append((u.node, kk, u.ein, u.eout))
                        ends.append(kk)
                for i, u in enumerate(vs):
                    if ends[i] != ends[(i + 1) % len(vs)]:
                        consumed.append((u.eout, ends[i], ends[(i + 1) % len(vs)]))
                continue
            if abs(A) < 1e-18:
                raise _Refuse("a wavefront loop with no area")
            (outers if A > 0 else holes).append((v, pts, A))
        if not outers and holes:
            raise _Refuse("a hole outlived its outline")
        out = [[o[0]] for o in outers]
        for hv, hpts, _ in holes:
            best = -1
            if len(outers) == 1:
                best = 0
            else:
                p, q = hpts[0], hpts[1]
                mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
                for i, o in enumerate(outers):
                    if _point_in_ring(mx, my, o[1]) and (best < 0 or o[2] < outers[best][2]):
                        best = i
            if best < 0:
                raise _Refuse("a hole could not be placed in an outline")
            out[best].append(hv)
        return out

    counters = {"events": 0}
    t = 0.0
    batches = 0
    limit = 50 * len(edges) + 200
    while True:
        t_next = math.inf
        rnd = batches
        verts_of = [[v for v0 in reg for v in loop_verts(v0)] for reg in regions]
        for ri, verts in enumerate(verts_of):
            for v in verts:
                v.round = rnd
                v.reg = ri
        for ri, verts in enumerate(verts_of):
            fresh = [a for a in verts if a.segNext is not a.next]
            for a in fresh:
                a.segNext = a.next
            for v in verts:
                if v.ee is None or v.ee[0] is not v.next:
                    v.ee = (v.next, edge_event(v, t))
                if t < v.ee[1] < t_next:
                    t_next = v.ee[1]
            for u in verts:
                if not u.reflex:
                    continue
                c = u.se
                if c is None or not (c[0] > t) or (
                    c[1] is not None and (c[1].round != rnd or c[1].reg != ri or c[1].next is not c[2])
                ):
                    u.se = (math.inf, None, None)
                    for a in verts:
                        split_candidate(u, a, t)
                else:
                    for a in fresh:
                        split_candidate(u, a, t)
                if u.se[0] < t_next:
                    t_next = u.se[0]
        if t_next == math.inf:
            if regions:
                raise _Refuse("the wavefront stopped with pieces left (no further event)")
            break
        t = t_next
        batches += 1
        if batches > limit:
            raise _Refuse("too many events; gave up")
        nxt = []
        for reg in regions:
            nxt.extend(step(reg, t))
        regions = nxt

    return {"edges": edges, "nodes": nodes, "traj": traj, "consumed": consumed, "rings": rings,
            "scale": scale, "minx": minx, "miny": miny, "eps": eps}


def _sk_assemble_faces(sk):
    edges = sk["edges"]
    segs = [[(e.n0, e.n1)] for e in edges]
    for frm, to, ein, eout in sk["traj"]:
        if frm == to:
            continue
        if ein != eout:
            segs[ein].append((frm, to))
            segs[eout].append((to, frm))
    for e, frm, to in sk["consumed"]:
        segs[e].append((to, frm))
    faces = []
    for e in edges:
        nxt = {}
        for a, b in segs[e.id]:
            if a in nxt:
                return None, "the face of edge %d touches itself" % (e.index + 1)
            nxt[a] = b
        loop = [e.n0]
        v = nxt.get(e.n0)
        while v != e.n0:
            if v is None or len(loop) > len(segs[e.id]):
                return None, "the face of edge %d is not closed" % (e.index + 1)
            loop.append(v)
            v = nxt.get(v)
        if len(loop) != len(segs[e.id]):
            return None, "the face of edge %d has a stray piece" % (e.index + 1)
        faces.append({"edge": e.id, "nodes": loop})
    return faces, None


def _dist_seg(x, y, a, b):
    sx, sy = b[0] - a[0], b[1] - a[1]
    L2 = sx * sx + sy * sy
    u = ((x - a[0]) * sx + (y - a[1]) * sy) / L2 if L2 > 0 else 0.0
    u = max(0.0, min(1.0, u))
    return math.hypot(x - a[0] - u * sx, y - a[1] - u * sy)


def _sk_verify(sk):
    edges, nodes, rings = sk["edges"], sk["nodes"], sk["rings"]
    faces, reason = _sk_assemble_faces(sk)
    if reason:
        return False, reason
    sk["faces"] = faces
    tol = max(1e-8, 10 * sk["eps"])
    for f in faces:
        e = edges[f["edge"]]
        for k in f["nodes"]:
            x, y, t = nodes[k]
            if abs(e.nx * x + e.ny * y - e.d - t) > tol:
                return False, "face %d is not flat" % (f["edge"] + 1)
    dirmap = {}
    for f in faces:
        ns = f["nodes"]
        for i, a in enumerate(ns):
            key = (a, ns[(i + 1) % len(ns)])
            dirmap[key] = -3 if key in dirmap else f["edge"]
    for f in faces:
        ns = f["nodes"]
        nb = []
        for i, a in enumerate(ns):
            if i == 0:
                nb.append(-1)
                continue
            o = dirmap.get((ns[(i + 1) % len(ns)], a))
            nb.append(-2 if o is None else o)
        f["neighbors"] = nb
        if any(x in (-2, -3, f["edge"]) for x in nb) or dirmap.get((ns[0], ns[1])) == -3:
            return False, "a seam of face %d has no single partner" % (f["edge"] + 1)
    total = 0.0
    for f in faces:
        P = [(nodes[k][0], nodes[k][1]) for k in f["nodes"]]
        A = _area2(P) / 2
        if not A > 0:
            return False, "face %d is flipped or has no area" % (f["edge"] + 1)
        n = len(P)
        for i in range(n):
            for j in range(i + 2, n):
                if i == 0 and j == n - 1:
                    continue
                if _segs_touch(P[i], P[(i + 1) % n], P[j], P[(j + 1) % n]):
                    return False, "face %d crosses itself" % (f["edge"] + 1)
        total += A
    foot = sum(_area2(P) / 2 for P in rings)
    if abs(total - foot) > 1e-9 * max(1.0, foot):
        return False, "the roof pieces do not cover the footprint exactly"
    segs = [(P[i], P[(i + 1) % len(P)]) for P in rings for i in range(len(P))]
    for x, y, t in nodes:
        d = min(_dist_seg(x, y, a, b) for a, b in segs)
        if t > d + tol:
            return False, "a roof corner is higher than the walls allow"
    return True, ""


def _sk_finish(sk):
    res = {"ok": sk["ok"]}
    if not sk["ok"]:
        res["reason"] = sk.get("reason", "")
        return res
    scale, minx, miny = sk["scale"], sk["minx"], sk["miny"]
    N = sk["nodes"]
    res["nodes"] = [(x * scale + minx, y * scale + miny, t * scale) for x, y, t in N]
    res["edges"] = [{"ring": e.ring, "index": e.index, "a": (e.a[0] * scale + minx, e.a[1] * scale + miny),
                     "b": (e.b[0] * scale + minx, e.b[1] * scale + miny)} for e in sk["edges"]]
    res["rings"] = [[(p[0] * scale + minx, p[1] * scale + miny) for p in P] for P in sk["rings"]]
    faces = []
    for f in sk["faces"]:
        ns, nb = list(f["nodes"]), list(f["neighbors"])
        changed = True
        while changed:
            changed = False
            for i in range(1, len(ns)):
                a, b, c = N[ns[i - 1]], N[ns[i]], N[ns[(i + 1) % len(ns)]]
                if nb[i - 1] != nb[i] or nb[i] < 0:
                    continue
                ux, uy, wx, wy = b[0] - a[0], b[1] - a[1], c[0] - b[0], c[1] - b[1]
                if abs(ux * wy - uy * wx) <= 1e-9 * math.hypot(ux, uy) * math.hypot(wx, wy) and ux * wx + uy * wy > 0:
                    ns.pop(i)
                    nb.pop(i)
                    changed = True
                    break
        faces.append({"edge": f["edge"], "nodes": ns, "neighbors": nb})
    res["faces"] = faces
    res["height"] = max(n[2] for n in res["nodes"])
    return res


# ======================================================================================================
# Outline preparation (PlanFilm's own code from here on).
# ======================================================================================================


def _dist(p, q):
    return math.hypot(p[0] - q[0], p[1] - q[1])


def _area(P):
    return _area2(P) / 2


def _line_x(a, b, c, d):
    """Intersection of the infinite lines a-b and c-d, or None when (near) parallel."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-12 * max(1e-12, math.hypot(*r) * math.hypot(*s)):
        return None
    u = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    return (a[0] + u * r[0], a[1] + u * r[1])


def _proper_cross(p, q, r, s, tol=1e-9):
    """True when segments p-q and r-s intersect other than at shared endpoints."""
    def o(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    d1, d2, d3, d4 = o(r, s, p), o(r, s, q), o(p, q, r), o(p, q, s)
    if ((d1 > tol and d2 < -tol) or (d1 < -tol and d2 > tol)) and ((d3 > tol and d4 < -tol) or (d3 < -tol and d4 > tol)):
        return True
    shared = {p, q} & {r, s}

    def on(a, b, c):
        return abs(o(a, b, c)) <= tol * max(1.0, _dist(a, b)) and min(a[0], b[0]) - tol <= c[0] <= max(a[0], b[0]) + tol \
            and min(a[1], b[1]) - tol <= c[1] <= max(a[1], b[1]) + tol

    for a, b, c in ((r, s, p), (r, s, q), (p, q, r), (p, q, s)):
        if c not in shared and on(a, b, c):
            return True
    return False


def _ring_simple(P):
    n = len(P)
    for i in range(n):
        for j in range(i + 1, n):
            if j == i + 1 or (i == 0 and j == n - 1):
                continue
            if _proper_cross(P[i], P[(i + 1) % n], P[j], P[(j + 1) % n]):
                return False
    return True


def _rings_apart(P, Q):
    for i in range(len(P)):
        for j in range(len(Q)):
            if _proper_cross(P[i], P[(i + 1) % len(P)], Q[j], Q[(j + 1) % len(Q)]):
                return False
    return True


def _drop_collinear(P, angle=NEAR_PARALLEL, shift=NEAR_PARALLEL_SHIFT):
    """Drop one corner that is straight-through, a spike, or near-parallel; True if dropped."""
    n = len(P)
    sin_tol = math.sin(math.radians(angle))
    for i in range(n):
        a, b, c = P[i - 1], P[i], P[(i + 1) % n]
        u = (b[0] - a[0], b[1] - a[1])
        w = (c[0] - b[0], c[1] - b[1])
        lu, lw = math.hypot(*u), math.hypot(*w)
        if lu < 1e-9 or lw < 1e-9:
            P.pop(i)
            return True
        cross = (u[0] * w[1] - u[1] * w[0]) / (lu * lw)
        dot = (u[0] * w[0] + u[1] * w[1]) / (lu * lw)
        ac = _dist(a, c)
        dev = abs(u[0] * w[1] - u[1] * w[0]) / ac if ac > 1e-9 else 0.0
        if dot < 0 and abs(cross) < sin_tol:  # zero-width spike
            P.pop(i)
            return True
        if dot > 0 and (dev < COLLINEAR or (abs(cross) < sin_tol and dev < shift)):
            P.pop(i)
            return True
    return False


def clean_ring(points, min_edge=MIN_EDGE):
    """Clean one ring: duplicates, collinear and near-parallel corners, spikes and edges under ``min_edge``.

    Returns a new list of (x, y) in the input winding; raises ValueError when nothing usable is left.
    """
    P = []
    for p in points:
        x, y = float(p[0]), float(p[1])
        if not (math.isfinite(x) and math.isfinite(y)):
            raise ValueError("a point is not a finite number")
        P.append((x, y))
    for _ in range(10 * len(P) + 20):
        Q = []
        for p in P:
            if not Q or _dist(p, Q[-1]) > 1e-6:
                Q.append(p)
        while len(Q) > 1 and _dist(Q[0], Q[-1]) <= 1e-6:
            Q.pop()
        P = Q
        if len(P) < 3:
            raise ValueError("the outline has fewer than 3 distinct corners")
        if _drop_collinear(P):
            continue
        n = len(P)
        short = next((i for i in range(n) if _dist(P[i], P[(i + 1) % n]) < min_edge), None)
        if short is None:
            break
        i = short
        a, b, c, d = P[i - 1], P[i], P[(i + 1) % n], P[(i + 2) % n]
        mid = ((b[0] + c[0]) / 2, (b[1] + c[1]) / 2)
        X = _line_x(a, b, c, d) if n > 3 else None
        if X is None or _dist(X, mid) > max(3 * _dist(b, c), 0.1):
            X = mid
        j = (i + 1) % n
        if j == 0:
            P = [X] + P[1:i]
        else:
            P = P[:i] + [X] + P[j + 1:]
    else:
        raise ValueError("the outline could not be cleaned")
    if len(P) < 3 or abs(_area(P)) < 0.05:
        raise ValueError("the outline has (almost) no area")
    return P


def _prepare(footprint, holes):
    """Cleaned rings: outer CCW, holes CW. Raises ValueError with a reason."""
    if footprint is None or len(footprint) < 3:
        raise ValueError("the footprint needs at least 3 corners")
    outer = clean_ring(footprint)
    if _area(outer) < 0:
        outer.reverse()
    if not _ring_simple(outer):
        raise ValueError("the footprint crosses itself")
    rings = [outer]
    for h in holes or ():
        H = clean_ring(h)
        if _area(H) > 0:
            H.reverse()
        if not _ring_simple(H):
            raise ValueError("a courtyard outline crosses itself")
        if not _rings_apart(outer, H) or not all(_point_in_ring(p[0], p[1], outer) for p in H):
            raise ValueError("a courtyard is not inside the footprint")
        for G in rings[1:]:
            if not _rings_apart(G, H) or _point_in_ring(H[0][0], H[0][1], G) or _point_in_ring(G[0][0], G[0][1], H):
                raise ValueError("two courtyards overlap")
        rings.append(H)
    return rings


def _offset_ring(P, d):
    """Mitred offset of a ring to its right-hand side by d (outer CCW / holes CW: d > 0 grows the solid)."""
    n = len(P)
    out = []
    for i in range(n):
        a, b, c = P[i - 1], P[i], P[(i + 1) % n]
        l1, l2 = _dist(a, b), _dist(b, c)
        u1 = ((b[0] - a[0]) / l1, (b[1] - a[1]) / l1)
        u2 = ((c[0] - b[0]) / l2, (c[1] - b[1]) / l2)
        n1, n2 = (u1[1], -u1[0]), (u2[1], -u2[0])
        den = 1 + n1[0] * n2[0] + n1[1] * n2[1]
        if den < 0.03:  # corner sharper than ~28 degrees inside out: the mitre runs away
            return None
        out.append((b[0] + d * (n1[0] + n2[0]) / den, b[1] + d * (n1[1] + n2[1]) / den))
    return out


def without(ring, other, walls=None, overhang=0.0):
    """The largest part of an outline outside another one, wound like ``ring``.

    With ``walls``, ``ring`` is the eave ``overhang`` outside them. It then turns no corner of the
    other outline: a roof that ends at a wall has no strip left beside that wall.
    None when a side of either is not level or upright, when nothing is left, or when the rest
    has a hole."""
    rings = [ring, other]
    if any(
        min(abs(p[0] - q[0]), abs(p[1] - q[1])) > 1e-6
        for P in rings for p, q in zip(P, [*P[1:], P[0]])
    ):
        return None
    lines = rings + ([walls] if walls else [])
    xs, ys = (sorted({round(p[axis], 9) for P in lines for p in P}) for axis in (0, 1))
    left = set()
    for i in range(len(xs) - 1):
        for j in range(len(ys) - 1):
            x, y = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            if not _point_in_ring(x, y, ring) or _point_in_ring(x, y, other):
                continue
            if walls:
                d = overhang + 0.01
                near = [(x + d, y), (x - d, y), (x, y + d), (x, y - d)]
                if any(_point_in_ring(*p, other) for p in near) and not any(
                    _point_in_ring(*p, walls) for p in [(x, y), *near]
                ):
                    continue
            left.add((i, j))
    best, most = None, 0.0
    while left:
        part, todo = set(), [left.pop()]
        while todo:
            i, j = todo.pop()
            part.add((i, j))
            for cell in ((i + 1, j), (i - 1, j), (i, j + 1), (i, j - 1)):
                if cell in left:
                    left.remove(cell)
                    todo.append(cell)
        size = sum((xs[i + 1] - xs[i]) * (ys[j + 1] - ys[j]) for i, j in part)
        if size > most:
            best, most = part, size
    if not best:
        return None
    after = {}
    for i, j in best:
        for a, b, beside in (
            ((i, j), (i + 1, j), (i, j - 1)),
            ((i + 1, j), (i + 1, j + 1), (i + 1, j)),
            ((i + 1, j + 1), (i, j + 1), (i, j + 1)),
            ((i, j + 1), (i, j), (i - 1, j)),
        ):
            if beside not in best:
                if a in after:  # two parts that touch in one corner
                    return None
                after[a] = b
    start = at = next(iter(after))
    out = []
    while at in after:
        out.append((xs[at[0]], ys[at[1]]))
        at = after.pop(at)
    if after or at != start:
        return None
    while len(out) > 3 and _drop_collinear(out, angle=0.01, shift=0.0):
        pass
    return out if (_area(out) > 0) == (_area(ring) > 0) else out[::-1]


def _offset_ok(P, Q):
    n = len(P)
    for i in range(n):
        p0, p1, q0, q1 = P[i], P[(i + 1) % n], Q[i], Q[(i + 1) % n]
        if (p1[0] - p0[0]) * (q1[0] - q0[0]) + (p1[1] - p0[1]) * (q1[1] - q0[1]) <= 0 or _dist(q0, q1) < 1e-3:
            return i
    return -1


def _eave_ring(P, d):
    """Offset P outward by d, filling notches narrower than the overhang. Returns the ring or None."""
    P = list(P)
    for _ in range(2 * len(P) + 2):
        if len(P) < 3:
            return None
        Q = _offset_ring(P, d)
        if Q is None:
            return None
        i = _offset_ok(P, Q)
        if i < 0:
            return Q if _ring_simple(Q) else None
        n = len(P)
        a, b, c, e = P[i - 1], P[i], P[(i + 1) % n], P[(i + 2) % n]
        u1 = (b[0] - a[0], b[1] - a[1])
        u3 = (e[0] - c[0], e[1] - c[1])
        cos13 = (u1[0] * u3[0] + u1[1] * u3[1]) / (math.hypot(*u1) * math.hypot(*u3))
        X = None if cos13 < -0.999 else _line_x(a, b, c, e)
        j = (i + 1) % n
        repl = [] if X is None else [X]
        if j == 0:
            P = repl + P[1:i]
        else:
            P = P[:i] + repl + P[j + 1:]
        while len(P) >= 3 and _drop_collinear(P, angle=0.01, shift=0.0):
            pass
    return None


def _merge_jogs(Q, jog):
    """Straighten eave steps shorter than ``jog`` between parallel edges by pushing the inner edge out."""
    Q = list(Q)
    cos_tol = math.cos(math.radians(0.5))
    for _ in range(len(Q)):
        n = len(Q)
        if n < 6:
            return Q
        merged = False
        for i in range(n):
            R = Q[i - 2:] + Q[:i - 2] if i >= 2 else Q[i - 2 + n:] + Q[:i - 2 + n]
            z, a, b, c, d, e = R[0], R[1], R[2], R[3], R[4], R[5 % n]
            if _dist(b, c) >= jog:
                continue
            u1 = ((b[0] - a[0]) / _dist(a, b), (b[1] - a[1]) / _dist(a, b))
            u3 = ((d[0] - c[0]) / _dist(c, d), (d[1] - c[1]) / _dist(c, d))
            if u1[0] * u3[0] + u1[1] * u3[1] < cos_tol:
                continue
            right = -(u1[0] * (c[1] - b[1]) - u1[1] * (c[0] - b[0]))  # > 0: line c-d lies outward of a-b
            if right > 0:
                a2 = _line_x(z, a, c, d)
                new = None if a2 is None else [z, a2] + R[4:]
            else:
                d2 = _line_x(d, e, a, b)
                new = None if d2 is None else [z, a] + [d2] + R[5:]
            if new is None or len(new) < 3 or _area(new) <= _area(Q) or not _ring_simple(new):
                continue
            if any(_dist(new[k], new[(k + 1) % len(new)]) < 1e-3 for k in range(len(new))):
                continue
            Q = new
            merged = True
            break
        if not merged:
            return Q
    return Q


# ======================================================================================================
# Mesh assembly and checks.
# ======================================================================================================


def _newell(pts):
    nx = ny = nz = 0.0
    n = len(pts)
    for i in range(n):
        x0, y0, z0 = pts[i]
        x1, y1, z1 = pts[(i + 1) % n]
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    return nx, ny, nz


def face_area(pts):
    """3D area of a planar polygon."""
    return 0.5 * math.sqrt(sum(c * c for c in _newell(pts)))


def face_plane(pts):
    """Unit normal and offset (n, d) with n.p = d; normal follows the winding."""
    nx, ny, nz = _newell(pts)
    L = math.sqrt(nx * nx + ny * ny + nz * nz)
    if L < 1e-15:
        return None
    n = (nx / L, ny / L, nz / L)
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    cz = sum(p[2] for p in pts) / len(pts)
    return n, n[0] * cx + n[1] * cy + n[2] * cz


def planarity(pts):
    """Largest distance of a corner from the face's best plane (m)."""
    pl = face_plane(pts)
    if pl is None:
        return math.inf
    n, d = pl
    return max(abs(n[0] * p[0] + n[1] * p[1] + n[2] * p[2] - d) for p in pts)


def face_pitch(pts):
    """Angle between the face and the horizontal, degrees."""
    pl = face_plane(pts)
    if pl is None:
        return math.nan
    return math.degrees(math.acos(max(-1.0, min(1.0, abs(pl[0][2])))))


def _downhill(pts):
    n, _ = face_plane(pts)
    h = n[0] * n[0] + n[1] * n[1]
    if h < 1e-18:
        return None
    v = (n[0] * n[2], n[1] * n[2], -h)
    L = math.sqrt(v[0] ** 2 + v[1] ** 2 + v[2] ** 2)
    return (v[0] / L, v[1] / L, v[2] / L)


class _Mesh:
    def __init__(self):
        self.vertices, self.faces, self.tags, self.downhill = [], [], [], []
        self._key = {}

    def v(self, p):
        k = (round(p[0], 7), round(p[1], 7), round(p[2], 7))
        i = self._key.get(k)
        if i is None:
            i = len(self.vertices)
            self._key[k] = i
            self.vertices.append((float(p[0]), float(p[1]), float(p[2])))
        return i

    def face(self, pts, tag, downhill=None):
        idx = []
        for p in pts:
            i = self.v(p)
            if not idx or idx[-1] != i:
                idx.append(i)
        while len(idx) > 1 and idx[0] == idx[-1]:
            idx.pop()
        if len(idx) < 3:
            return None
        self.faces.append(idx)
        self.tags.append(tag)
        self.downhill.append(downhill)
        return len(self.faces) - 1


def _vertical(m, a, b, z0a, z0b, z1a, z1b, tag):
    """Vertical quad over plan segment a->b facing its right-hand side (bottom z0, top z1)."""
    pts = [(a[0], a[1], z0a), (b[0], b[1], z0b), (b[0], b[1], z1b), (a[0], a[1], z1a)]
    if face_area(pts) > 1e-9:
        m.face(pts, tag)


def _point_on_ring(p, rings, tol=1e-6):
    return any(_dist_seg(p[0], p[1], R[i], R[(i + 1) % len(R)]) <= tol for R in rings for i in range(len(R)))


def _in_face(x, y, P, tol=1e-7):
    n = len(P)
    for i in range(n):
        if _dist_seg(x, y, P[i], P[(i + 1) % n]) <= tol:
            return True
    return _point_in_ring(x, y, P)


def _sloped(kind, top_faces, eave, walls, base, thickness, pitch, notes, check_pitch=True):
    """Turn top-surface polygons [(x, y, z)] into a checked roof slab with soffit, fascia and wall infill."""
    T = thickness
    m = _Mesh()
    region = sum(_area(R) for R in eave)
    covered = 0.0
    planes = []
    for pts in top_faces:
        plan = [(p[0], p[1]) for p in pts]
        A = _area(plan)
        if not A > 1e-8:
            return _fail(kind, "a roof face is flipped or has no area", notes)
        if planarity(pts) > PLANAR_TOL:
            return _fail(kind, "a roof face is not planar", notes)
        if check_pitch and abs(face_pitch(pts) - pitch) > PITCH_TOL:
            return _fail(kind, "a roof face does not have the requested pitch", notes)
        if not _ring_simple(plan):
            return _fail(kind, "a roof face crosses itself", notes)
        covered += A
        if m.face(pts, "slope", _downhill(pts)) is None:
            return _fail(kind, "a roof face collapsed", notes)
        planes.append((plan, face_plane(pts)))
    if abs(covered - region) > 1e-3 * region:
        return _fail(kind, "the roof faces do not cover the eave outline (%.3f of %.3f m2)" % (covered, region), notes)
    # seams: every inner edge shared by exactly two faces in opposite directions; free edges on the eave
    directed = {}
    for fi, f in enumerate(m.faces):
        for k in range(len(f)):
            key = (f[k], f[(k + 1) % len(f)])
            if key in directed:
                return _fail(kind, "two roof faces overlap along a seam", notes)
            directed[key] = fi
    V = m.vertices
    boundary, inner = [], []
    for (a, b), fi in directed.items():
        if (b, a) in directed:
            if a < b:
                inner.append((a, b, fi, directed[(b, a)]))
        else:
            mid = ((V[a][0] + V[b][0]) / 2, (V[a][1] + V[b][1]) / 2)
            if not (_point_on_ring(V[a], eave) and _point_on_ring(V[b], eave) and _point_on_ring(mid, eave)):
                return _fail(kind, "a roof face has a free edge inside the roof (a gap or overlap)", notes)
            boundary.append((a, b))
    perimeter = sum(_dist(R[i], R[(i + 1) % len(R)]) for R in eave for i in range(len(R)))
    if abs(sum(_dist(V[a], V[b]) for a, b in boundary) - perimeter) > 1e-4 * perimeter:
        return _fail(kind, "the roof edge does not follow the eave outline", notes)
    ridges, hips, valleys, rakes = [], [], [], []
    for a, b, f, g in inner:
        s = 0.0
        for fi, (p, q) in ((f, (a, b)), (g, (b, a))):
            e = (V[q][0] - V[p][0], V[q][1] - V[p][1])
            left = (-e[1], e[0])
            dh = m.downhill[fi]
            if dh is not None:
                s += dh[0] * left[0] + dh[1] * left[1]
        level = abs(V[a][2] - V[b][2]) < 1e-6
        if s > 0:
            (ridges if level else hips).append((a, b))
        else:
            valleys.append((a, b))
    for a, b in boundary:
        if abs(V[a][2] - V[b][2]) > 1e-6:
            rakes.append((a, b))
    nslope = len(m.faces)
    # soffit: the top surface lowered by the slab thickness, facing down
    for fi in range(nslope):
        pts = [V[i] for i in m.faces[fi]]
        m.face([(p[0], p[1], p[2] - T) for p in reversed(pts)], "soffit")
    # fascia band all round the free edge
    for a, b in boundary:
        pa, pb = V[a], V[b]
        _vertical(m, pa, pb, pa[2] - T, pb[2] - T, pa[2], pb[2], "eave_fascia")
    # infill between the wall top and the roof underside along every wall line
    for R in walls:
        for i in range(len(R)):
            err = _infill(m, R[i], R[(i + 1) % len(R)], planes, base, T)
            if err:
                return _fail(kind, err, notes)
    zs = [V[i][2] for f in m.faces[:nslope] for i in f]
    roof = Roof(ok=True, kind=kind, vertices=m.vertices, faces=m.faces, tags=m.tags, downhill=m.downhill,
                ridges=ridges, hips=hips, valleys=valleys, rakes=rakes, footprint=walls, eave=eave,
                eave_z=min(zs), ridge_z=max(zs), rise=max(zs) - T - base, notes=notes)
    bad = [i for i, f in enumerate(roof.faces) if face_area([roof.vertices[k] for k in f]) < 1e-6]
    if bad:
        return _fail(kind, "a face has no area", notes)
    return roof


def _top_height(x, y, planes):
    best = None
    for plan, (n, d) in planes:
        if _in_face(x, y, plan):
            z = (d - n[0] * x - n[1] * y) / n[2]
            best = z if best is None else max(best, z)
    return best


def _infill(m, A, B, planes, base, T):
    """Vertical wall pieces from base up to the roof underside over the wall segment A->B (outward = right)."""
    ts = {0.0, 1.0}
    for plan, _ in planes:
        n = len(plan)
        for k in range(n):
            p, q = plan[k], plan[(k + 1) % n]
            r = (B[0] - A[0], B[1] - A[1])
            s = (q[0] - p[0], q[1] - p[1])
            den = r[0] * s[1] - r[1] * s[0]
            if abs(den) < 1e-12:
                continue
            u = ((p[0] - A[0]) * s[1] - (p[1] - A[1]) * s[0]) / den
            v = ((p[0] - A[0]) * r[1] - (p[1] - A[1]) * r[0]) / den
            if 1e-9 < u < 1 - 1e-9 and -1e-9 <= v <= 1 + 1e-9:
                ts.add(u)
    ts = sorted(ts)
    merged = [ts[0]]
    for u in ts[1:]:
        if (u - merged[-1]) * _dist(A, B) > 1e-6:
            merged.append(u)
    if merged[-1] != 1.0:
        merged[-1] = 1.0
    samples = []
    for u in merged:
        x, y = A[0] + u * (B[0] - A[0]), A[1] + u * (B[1] - A[1])
        z = _top_height(x, y, planes)
        if z is None:
            return "the roof does not cover a wall"
        samples.append((u, z - T - base))
    # split where the underside crosses the wall top, keep the parts above it
    pts = []
    for k, (u, h) in enumerate(samples):
        if k:
            u0, h0 = samples[k - 1]
            if (h0 > 1e-6) != (h > 1e-6) and abs(h - h0) > 1e-12:
                uc = u0 + (u - u0) * (0 - h0) / (h - h0)
                pts.append((uc, 0.0))
        pts.append((u, max(h, 0.0)))
    run = []
    for u, h in pts + [(2.0, 0.0)]:
        if h > 1e-6:
            run.append((u, h))
            continue
        if run:
            ua = run[0][0]
            ub = run[-1][0]
            prev = [q for q in pts if q[0] < ua and q[1] <= 1e-6]
            nxt = [q for q in pts if q[0] > ub and q[1] <= 1e-6]
            u_start = prev[-1][0] if prev else ua
            u_end = nxt[0][0] if nxt else ub
            at = lambda uu: (A[0] + uu * (B[0] - A[0]), A[1] + uu * (B[1] - A[1]))  # noqa: E731
            poly = [(*at(u_start), base), (*at(u_end), base)]
            for uu, hh in reversed(run):
                poly.append((*at(uu), base + hh))
            poly = _drop_straight(poly)
            if len(poly) >= 3 and face_area(poly) > 1e-6:
                m.face(poly, "gable_end")
            run = []
    return None


def _drop_straight(poly):
    out = list(poly)
    changed = True
    while changed and len(out) > 3:
        changed = False
        for i in range(len(out)):
            a, b, c = out[i - 1], out[i], out[(i + 1) % len(out)]
            u = [b[k] - a[k] for k in range(3)]
            w = [c[k] - b[k] for k in range(3)]
            cr = (u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0])
            if math.sqrt(sum(x * x for x in cr)) < 1e-9 * (1 + math.sqrt(sum(x * x for x in u)) * math.sqrt(sum(x * x for x in w))):
                out.pop(i)
                changed = True
                break
    return out


def _params(overhang, pitch, thickness, lo=0.5, hi=75.0):
    for name, v in (("overhang", overhang), ("pitch", pitch), ("thickness", thickness)):
        if not isinstance(v, (int, float)) or not math.isfinite(v):
            return "%s must be a finite number" % name
    if overhang < 0 or overhang > 3:
        return "overhang must be between 0 and 3 m"
    if not lo <= pitch <= hi:
        return "pitch must be between %g and %g degrees" % (lo, hi)
    if not 0.01 <= thickness <= 1.5:
        return "thickness must be between 0.01 and 1.5 m"
    return None


def _jog_err(jog):
    if not isinstance(jog, (int, float)) or not math.isfinite(jog) or not 0 <= jog <= 3:
        return "merge_jogs must be between 0 and 3 m"
    return None


def _setup(kind, footprint, holes, overhang, jog=0.0):
    """Cleaned wall rings and eave rings, or a failed Roof."""
    try:
        walls = _prepare(footprint, holes)
    except (ValueError, TypeError, IndexError) as err:
        return None, None, _fail(kind, str(err))
    notes = []
    eave = []
    for k, R in enumerate(walls):
        Q = _eave_ring(R, overhang) if overhang > 0 else list(R)
        if Q is not None and jog > 0 and k == 0:
            Q = _merge_jogs(Q, jog)
        if Q is None:
            if k == 0:
                return None, None, _fail(kind, "the eave outline cannot be offset by the overhang")
            notes.append("courtyard %d is narrower than the overhang; the roof covers it" % k)
            continue
        eave.append(Q)
    for i in range(1, len(eave)):
        if not _rings_apart(eave[0], eave[i]) or not all(_point_in_ring(p[0], p[1], eave[0]) for p in eave[i]):
            return None, None, _fail(kind, "a courtyard eave meets the outer eave")
        for j in range(1, i):
            if not _rings_apart(eave[j], eave[i]):
                return None, None, _fail(kind, "two courtyard eaves meet")
    for R in walls:
        if not all(_rings_apart(R, E) for E in eave):
            return None, None, _fail(kind, "the eave outline does not cover the walls")
        for p in R:
            inside = _point_in_ring(p[0], p[1], eave[0]) or _point_on_ring(p, eave[:1])
            if not inside or any(_point_in_ring(p[0], p[1], H) for H in eave[1:]):
                return None, None, _fail(kind, "the eave outline does not cover the walls")
    return walls, eave, notes


# ======================================================================================================
# Public roof builders.
# ======================================================================================================


def hip(footprint, holes=(), overhang=0.5, pitch=30.0, base_height=0.0, thickness=0.2, merge_jogs=0.5):
    """Hip roof on the straight skeleton of the eave outline; every face rises at ``pitch`` from its eave.

    Steps in the outer eave shorter than ``merge_jogs`` (m) are straightened outward first, so small
    facade jogs do not sprout sliver roof faces; 0 keeps every jog.
    """
    try:
        return _hip(footprint, holes, overhang, pitch, base_height, thickness, merge_jogs)
    except Exception as err:  # noqa: BLE001 - never raise on input
        return _fail("hip", "internal error: %s" % err)


def _skeleton_faces(eave, overhang, pitch, base, T):
    sk = straight_skeleton(eave[0], eave[1:])
    if not sk["ok"]:
        return None, "the straight skeleton failed: " + sk.get("reason", "")
    if len(sk["edges"]) != sum(len(R) for R in eave):
        return None, "the straight skeleton changed the outline"
    return sk, None


def _sk_z(t, overhang, pitch, base, T):
    return base + T + math.tan(math.radians(pitch)) * (t - overhang)


def _hip(footprint, holes, overhang, pitch, base, T, jog):
    err = _params(overhang, pitch, T) or _jog_err(jog)
    if err:
        return _fail("hip", err)
    walls, eave, notes = _setup("hip", footprint, holes, overhang, jog)
    if walls is None:
        return notes
    sk, err = _skeleton_faces(eave, overhang, pitch, base, T)
    if err:
        return _fail("hip", err, notes)
    N = sk["nodes"]
    tops = [[(N[k][0], N[k][1], _sk_z(N[k][2], overhang, pitch, base, T)) for k in f["nodes"]] for f in sk["faces"]]
    return _sloped("hip", tops, eave, walls, base, T, pitch, notes)


def gable(footprint, holes=(), overhang=0.5, pitch=35.0, base_height=0.0, thickness=0.2, merge_jogs=0.5, ridge=None):
    """Gable roof: rectangles directly, other outlines by turning hip ends with a level ridge into gables.

    ``ridge``: a plan vector the ridge of a rectangle runs along; by default its long side.

    Returns ok=False ("not supported for this outline") when no wing end can carry a gable.
    """
    try:
        return _gable(footprint, holes, overhang, pitch, base_height, thickness, merge_jogs, ridge)
    except Exception as err:  # noqa: BLE001
        return _fail("gable", "internal error: %s" % err)


def _is_rectangle(R, tol_deg=0.5):
    if len(R) != 4:
        return False
    for i in range(4):
        a, b, c = R[i - 1], R[i], R[(i + 1) % 4]
        u = (b[0] - a[0], b[1] - a[1])
        w = (c[0] - b[0], c[1] - b[1])
        cosang = (u[0] * w[0] + u[1] * w[1]) / (math.hypot(*u) * math.hypot(*w))
        if abs(cosang) > math.sin(math.radians(tol_deg)):
            return False
    return True


def _gable(footprint, holes, overhang, pitch, base, T, jog, ridge=None):
    err = _params(overhang, pitch, T) or _jog_err(jog)
    if err:
        return _fail("gable", err)
    walls, eave, notes = _setup("gable", footprint, holes, overhang, jog)
    if walls is None:
        return notes
    tanp = math.tan(math.radians(pitch))
    if len(eave) == 1 and len(walls) == 1 and _is_rectangle(eave[0]):
        c = eave[0]
        turned = _dist(c[0], c[1]) < _dist(c[1], c[2]) - 1e-9
        if ridge:
            ux, uy = c[1][0] - c[0][0], c[1][1] - c[0][1]
            turned = abs(ux * ridge[0] + uy * ridge[1]) < abs(ux * ridge[1] - uy * ridge[0])
        if turned:
            c = c[1:] + c[:1]  # make c0->c1 a side along the ridge
        half = _dist(c[1], c[2]) / 2
        r1 = ((c[1][0] + c[2][0]) / 2, (c[1][1] + c[2][1]) / 2)
        r3 = ((c[3][0] + c[0][0]) / 2, (c[3][1] + c[0][1]) / 2)
        zr = _sk_z(half, overhang, pitch, base, T)
        ze = _sk_z(0, overhang, pitch, base, T)
        tops = [
            [(c[0][0], c[0][1], ze), (c[1][0], c[1][1], ze), (r1[0], r1[1], zr), (r3[0], r3[1], zr)],
            [(c[2][0], c[2][1], ze), (c[3][0], c[3][1], ze), (r3[0], r3[1], zr), (r1[0], r1[1], zr)],
        ]
        roof = _sloped("gable", tops, eave, walls, base, T, pitch, notes)
        return roof
    sk, err = _skeleton_faces(eave, overhang, pitch, base, T)
    if err:
        return _fail("gable", "not supported for this outline (%s)" % err, notes)
    N = list(sk["nodes"])
    faces = [list(f["nodes"]) for f in sk["faces"]]
    alive = [True] * len(faces)
    ends = 0
    for fi, f in enumerate(sk["faces"]):
        ns = faces[fi]
        if len(ns) != 3:
            continue
        apex = ns[2]
        e = sk["edges"][f["edge"]]
        users = [g for g in range(len(faces)) if alive[g] and apex in faces[g]]
        if len(users) != 3:
            continue
        others = [g for g in users if g != fi]
        # the ridge: the edge from the apex shared by the two other faces
        ridge = None
        for g in others:
            G = faces[g]
            k = G.index(apex)
            for m_ in (G[k - 1], G[(k + 1) % len(G)]):
                h = [x for x in others if x != g][0]
                if m_ in faces[h] and m_ not in ns:
                    ridge = m_
        if ridge is None:
            continue
        A, Rn = N[apex], N[ridge]
        if abs(A[2] - Rn[2]) > 1e-7 * max(1.0, A[2]):
            continue
        ex, ey = e["b"][0] - e["a"][0], e["b"][1] - e["a"][1]
        rx, ry = A[0] - Rn[0], A[1] - Rn[1]
        L = math.hypot(ex, ey) * math.hypot(rx, ry)
        if L < 1e-12 or abs(ex * rx + ey * ry) / L > math.sin(math.radians(0.5)):
            continue
        X = _line_x(Rn[:2], A[:2], e["a"], e["b"])
        if X is None:
            continue
        trial = [list(g) for g in faces]
        N.append((X[0], X[1], A[2]))
        new = len(N) - 1
        for g in others:
            trial[g] = [new if k == apex else k for k in trial[g]]
        trial_alive = list(alive)
        trial_alive[fi] = False
        tops = [[(N[k][0], N[k][1], _sk_z(N[k][2], overhang, pitch, base, T)) for k in trial[g]]
                for g in range(len(trial)) if trial_alive[g]]
        probe = _sloped("gable", tops, eave, walls, base, T, pitch, [])
        if probe.ok:
            faces, alive = trial, trial_alive
            ends += 1
    if not ends:
        return _fail("gable", "not supported for this outline (no wing end can carry a gable)", notes)
    tops = [[(N[k][0], N[k][1], _sk_z(N[k][2], overhang, pitch, base, T)) for k in faces[g]]
            for g in range(len(faces)) if alive[g]]
    roof = _sloped("gable", tops, eave, walls, base, T, pitch, notes)
    if roof.ok:
        roof.notes.append("%d gable end(s); other ends stay hipped" % ends)
    return roof


def shed(footprint, holes=(), overhang=0.5, pitch=12.0, base_height=0.0, thickness=0.2, uphill=None,
         merge_jogs=0.5, house=None):
    """Single-slope roof. ``uphill`` is a plan vector pointing up the slope; by default the slope
    runs across the narrower side of the outline's minimum-area bounding rectangle. ``house`` is
    the outline of a higher part of the building: the roof ends at its walls, without overhang."""
    try:
        return _shed(footprint, holes, overhang, pitch, base_height, thickness, uphill, merge_jogs, house)
    except Exception as err:  # noqa: BLE001
        return _fail("shed", "internal error: %s" % err)


def _narrow_axis(R):
    best = None
    n = len(R)
    for i in range(n):
        a, b = R[i], R[(i + 1) % n]
        L = _dist(a, b)
        u = ((b[0] - a[0]) / L, (b[1] - a[1]) / L)
        v = (-u[1], u[0])
        su = [p[0] * u[0] + p[1] * u[1] for p in R]
        sv = [p[0] * v[0] + p[1] * v[1] for p in R]
        wu, wv = max(su) - min(su), max(sv) - min(sv)
        area = wu * wv
        axis = v if wv <= wu else u
        if best is None or area < best[0] - 1e-9:
            best = (area, axis)
    ax = best[1]
    # deterministic sign: prefer +x, then +y
    if ax[0] < -1e-9 or (abs(ax[0]) <= 1e-9 and ax[1] < 0):
        ax = (-ax[0], -ax[1])
    return ax


def _shed(footprint, holes, overhang, pitch, base, T, uphill, jog, house=None):
    err = _params(overhang, pitch, T, lo=0.5, hi=45.0) or _jog_err(jog)
    if err:
        return _fail("shed", err)
    walls, eave, notes = _setup("shed", footprint, holes, overhang, jog)
    if walls is None:
        return notes
    if house:
        # Walls of two storeys stand over each other within a few centimetres.
        house = [
            tuple(min((q[axis] for q in walls[0]), key=lambda v: abs(v - p[axis]), default=p[axis])
                  if min(abs(q[axis] - p[axis]) for q in walls[0]) < 0.08 else p[axis] for axis in (0, 1))
            for p in house
        ]
        below = without(walls[0], house)
        over = below and without(eave[0], house, below, overhang)
        if over:
            walls[0], eave[0] = below, over
    if uphill is None:
        u = _narrow_axis(walls[0])
    else:
        L = math.hypot(float(uphill[0]), float(uphill[1]))
        if not L > 1e-9 or not math.isfinite(L):
            return _fail("shed", "uphill must be a non-zero plan vector")
        u = (uphill[0] / L, uphill[1] / L)
    tanp = math.tan(math.radians(pitch))
    s0 = min(p[0] * u[0] + p[1] * u[1] for R in walls for p in R)

    def z(p):
        return base + T + tanp * (p[0] * u[0] + p[1] * u[1] - s0)

    if len(eave) == 1:
        polys = [eave[0]]
    else:
        polys = _triangulate(eave[0], eave[1:])
        if polys is None:
            return _fail("shed", "the roof with courtyards could not be split into faces", notes)
    tops = [[(p[0], p[1], z(p)) for p in P] for P in polys]
    return _sloped("shed", tops, eave, walls, base, T, pitch, notes)


def flat(footprint, holes=(), base_height=0.0, parapet_height=0.9, parapet_thickness=0.2,
         coping_overhang=0.03, coping_thickness=0.05, rail_holes=True):
    """Flat roof: deck inside a parapet that stands on the wall line, capped by a coping strip.

    Without ``rail_holes`` a hole has none: a higher part of the house stands in it."""
    try:
        return _flat(footprint, holes, base_height, parapet_height, parapet_thickness, coping_overhang,
                     coping_thickness, rail_holes)
    except Exception as err:  # noqa: BLE001
        return _fail("flat", "internal error: %s" % err)


def _flat(footprint, holes, base, H, t, c, ct, rail_holes=True):
    for name, v in (("parapet_height", H), ("parapet_thickness", t), ("coping_overhang", c),
                    ("coping_thickness", ct), ("base_height", base)):
        if not isinstance(v, (int, float)) or not math.isfinite(v):
            return _fail("flat", "%s must be a finite number" % name)
    if not (0.05 <= H <= 3 and 0.05 <= t <= 1 and 0 <= c <= 0.3 and 0.01 <= ct <= 0.5):
        return _fail("flat", "parapet or coping size out of range")
    try:
        walls = _prepare(footprint, holes)
    except (ValueError, TypeError, IndexError) as err:
        return _fail("flat", str(err))
    notes = []
    rings = None
    for tt in sorted({t, min(t, 0.12), min(t, 0.08), 0.05}, reverse=True):
        for cc in sorted({c, min(c, 0.01), 0.0}, reverse=True):
            rings = _parapet_rings(walls, tt, cc)
            if rings is not None:
                break
        if rings is not None:
            break
    if rings is None:
        return _bare_deck(walls, base, ct, ["the parapet does not fit this outline; a bare deck with a slab edge is used"])
    if (tt, cc) != (t, c):
        notes.append("parapet thinned to %.2f m and coping overhang to %.2f m to fit narrow parts" % (tt, cc))
    t, c = tt, cc
    inner, cin, cout = rings
    if not rail_holes:
        inner = [inner[0], *walls[1:]]
    railed = len(walls) if rail_holes else 1
    m = _Mesh()
    zt, zc = base + H, base + H + ct
    # deck
    if len(inner) == 1:
        polys = [inner[0]]
    else:
        polys = _triangulate(inner[0], inner[1:])
        if polys is None:
            return _fail("flat", "the deck with courtyards could not be split into faces")
    for P in polys:
        m.face([(p[0], p[1], base) for p in P], "deck")
    for R, Q, Qc, Oc in zip(walls[:railed], inner, cin, cout):
        n = len(R)
        for i in range(n):
            j = (i + 1) % n
            _vertical(m, R[i], R[j], base, base, zt, zt, "parapet")  # outer face, facing out
            _vertical(m, Q[j], Q[i], base, base, zt, zt, "parapet")  # inner face, facing the deck
            # coping: top, outer and inner edges, and the overhanging undersides
            m.face([(Oc[i][0], Oc[i][1], zc), (Oc[j][0], Oc[j][1], zc), (Qc[j][0], Qc[j][1], zc),
                    (Qc[i][0], Qc[i][1], zc)], "coping")
            _vertical(m, Oc[i], Oc[j], zt, zt, zc, zc, "coping")
            _vertical(m, Qc[j], Qc[i], zt, zt, zc, zc, "coping")
            if c > 0:
                m.face([(Oc[i][0], Oc[i][1], zt), (R[i][0], R[i][1], zt), (R[j][0], R[j][1], zt),
                        (Oc[j][0], Oc[j][1], zt)], "coping")
                m.face([(Q[i][0], Q[i][1], zt), (Qc[i][0], Qc[i][1], zt), (Qc[j][0], Qc[j][1], zt),
                        (Q[j][0], Q[j][1], zt)], "coping")
    for f in m.faces:
        pts = [m.vertices[k] for k in f]
        if face_area(pts) < 1e-6 or planarity(pts) > PLANAR_TOL:
            return _fail("flat", "a parapet face collapsed")
    return Roof(ok=True, kind="flat", vertices=m.vertices, faces=m.faces, tags=m.tags, downhill=m.downhill,
                footprint=walls, eave=walls, eave_z=base, ridge_z=zc, rise=0.0, notes=notes)


def _parapet_rings(walls, t, c):
    inner, cin, cout = [], [], []
    for R in walls:
        Q = _offset_ring(R, -t)
        Qc = _offset_ring(R, -(t + c)) if c > 0 else Q
        Oc = _offset_ring(R, c) if c > 0 else list(R)
        for P2 in (Q, Qc, Oc):
            if P2 is None or _offset_ok(R, P2) >= 0 or not _ring_simple(P2):
                return None
        inner.append(Q)
        cin.append(Qc)
        cout.append(Oc)
    for group in (inner, cin, cout):
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                if not _rings_apart(group[i], group[j]):
                    return None
        for k in range(1, len(group)):
            if not all(_point_in_ring(p[0], p[1], group[0]) for p in group[k]):
                return None
    return inner, cin, cout


def _bare_deck(walls, base, ct, notes):
    m = _Mesh()
    polys = [walls[0]] if len(walls) == 1 else _triangulate(walls[0], walls[1:])
    if polys is None:
        return _fail("flat", "the deck with courtyards could not be split into faces")
    for P in polys:
        m.face([(p[0], p[1], base + ct) for p in P], "deck")
    for R in walls:
        for i in range(len(R)):
            _vertical(m, R[i], R[(i + 1) % len(R)], base, base, base + ct, base + ct, "coping")
    return Roof(ok=True, kind="flat", vertices=m.vertices, faces=m.faces, tags=m.tags, downhill=m.downhill,
                footprint=walls, eave=walls, eave_z=base + ct, ridge_z=base + ct, rise=0.0, notes=notes)


# ======================================================================================================
# Triangulation of a polygon with holes (ear clipping after bridging each hole to the outline).
# ======================================================================================================


def _triangulate(outer, holes):
    """Triangles [(p, q, r)] (CCW) covering outer (CCW) minus holes (CW); None if it gets stuck."""
    poly = list(outer)
    rest = [list(h) for h in holes]
    rest.sort(key=lambda h: -max(p[0] for p in h))
    while rest:
        h = rest.pop(0)
        mi = max(range(len(h)), key=lambda i: (h[i][0], h[i][1]))
        M = h[mi]
        cands = sorted(range(len(poly)), key=lambda i: _dist(poly[i], M))
        bridge = None
        segs = [(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly))]
        for H in [h] + rest:
            segs += [(H[i], H[(i + 1) % len(H)]) for i in range(len(H))]
        for i in cands:
            V = poly[i]
            if any(_proper_cross(V, M, a, b) for a, b in segs):
                continue
            mid = ((V[0] + M[0]) / 2, (V[1] + M[1]) / 2)
            if not _point_in_ring(mid[0], mid[1], outer) or any(_point_in_ring(mid[0], mid[1], H) for H in holes):
                continue
            bridge = i
            break
        if bridge is None:
            return None
        hole_seq = h[mi:] + h[:mi]
        poly = poly[:bridge + 1] + hole_seq + [M, poly[bridge]] + poly[bridge + 1:]
    tris = []
    idx = list(range(len(poly)))

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    guard = 0
    while len(idx) > 3:
        guard += 1
        if guard > 10 * len(poly) * len(poly) + 100:
            return None
        n = len(idx)
        cut = False
        for k in range(n):
            ia, ib, ic = idx[k - 1], idx[k], idx[(k + 1) % n]
            a, b, c = poly[ia], poly[ib], poly[ic]
            if cross(a, b, c) <= 1e-12:
                continue
            ok = True
            for j in idx:
                p = poly[j]
                if p == a or p == b or p == c:
                    continue
                if cross(a, b, p) >= -1e-12 and cross(b, c, p) >= -1e-12 and cross(c, a, p) >= -1e-12:
                    ok = False
                    break
            if not ok:
                continue
            tris.append((a, b, c))
            idx.pop(k)
            cut = True
            break
        if not cut:
            return None
    a, b, c = (poly[i] for i in idx)
    if cross(a, b, c) > 1e-12:
        tris.append((a, b, c))
    total = sum(_area(t) for t in tris)
    want = _area(outer) + sum(_area(h) for h in holes)
    if abs(total - want) > 1e-6 * max(1.0, want):
        return None
    return [list(t) for t in tris]


# ======================================================================================================
# Blender axes.
# ======================================================================================================


def to_blender(roof):
    """Copy of ``roof`` in Blender axes (x, -y, z) for PlanFilm's +y-down plans, faces rewound outward."""
    if not roof.ok:
        return roof
    out = Roof(**roof.as_dict())
    out.vertices = [(x, -y, z) for x, y, z in roof.vertices]
    out.faces = [list(reversed(f)) for f in roof.faces]
    out.downhill = [None if d is None else (d[0], -d[1], d[2]) for d in roof.downhill]
    out.ridges = [(b, a) for a, b in roof.ridges]
    out.hips = [(b, a) for a, b in roof.hips]
    out.valleys = [(b, a) for a, b in roof.valleys]
    out.rakes = [(b, a) for a, b in roof.rakes]
    out.footprint = [[(x, -y) for x, y in reversed(R)] for R in roof.footprint]
    out.eave = [[(x, -y) for x, y in reversed(R)] for R in roof.eave]
    return out
