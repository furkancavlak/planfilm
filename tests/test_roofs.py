"""Roof geometry: hip, gable, shed and flat roofs on synthetic and real outlines. No Blender needed."""

import json
import math
import os
import random
import unittest

from planfilm.building import roofs

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _skewed_wing():
    """A 12 x 5 bar with a 5 m wide wing turned 30 degrees off the bar's normal."""
    s, c = math.sin(math.radians(30)), math.cos(math.radians(30))
    d, n = (s, c), (c, -s)
    centre = (5.0, 5.0)
    left = (centre[0] - 2.5 * n[0], centre[1] - 2.5 * n[1])
    right = (centre[0] + 2.5 * n[0], centre[1] + 2.5 * n[1])

    def at_y5(p):
        k = (5.0 - p[1]) / d[1]
        return (p[0] + k * d[0], 5.0)

    tip = (centre[0] + 6 * d[0], centre[1] + 6 * d[1])
    return [(0, 0), (12, 0), (12, 5), at_y5(right), (tip[0] + 2.5 * n[0], tip[1] + 2.5 * n[1]),
            (tip[0] - 2.5 * n[0], tip[1] - 2.5 * n[1]), at_y5(left), (0, 5)]


SHAPES = {
    "rectangle": ([(0, 0), (12, 0), (12, 8), (0, 8)], []),
    "square": ([(0, 0), (9, 0), (9, 9), (0, 9)], []),
    "L": ([(0, 0), (12, 0), (12, 5), (5, 5), (5, 11), (0, 11)], []),
    "T": ([(0, 0), (14, 0), (14, 5), (9, 5), (9, 12), (5, 12), (5, 5), (0, 5)], []),
    "U": ([(0, 0), (14, 0), (14, 10), (10, 10), (10, 4), (4, 4), (4, 10), (0, 10)], []),
    "Z": ([(0, 0), (9, 0), (9, 4), (14, 4), (14, 9), (5, 9), (5, 5), (0, 5)], []),
    "courtyard": ([(0, 0), (14, 0), (14, 12), (0, 12)], [[(4, 4), (10, 4), (10, 8), (4, 8)]]),
    "skewed quad": ([(0, 0), (11, 0.4), (11.6, 8), (-0.3, 7.5)], []),
    "30 degree wing": (_skewed_wing(), []),
}


def _plan_outline(path, floor=0):
    from planfilm.building import footprint

    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        plan = json.load(fh)
    rings = footprint.outline(plan["floors"][floor])["rings"]
    rings.sort(key=lambda r: -abs(footprint.area(r)))
    return rings[0], rings[1:]


def _real_shapes():
    out = {}
    for name, path in (("avlu", "examples/avlu.json"),
                       ("villa", "local/opus-qa-1217/checks/revfinal/villa/model.json")):
        if os.path.exists(os.path.join(ROOT, path)):
            out[name] = _plan_outline(path)
    return out


def _area(P):
    return sum(P[i][0] * P[(i + 1) % len(P)][1] - P[(i + 1) % len(P)][0] * P[i][1] for i in range(len(P))) / 2


def _inside(P, x, y):
    hit = False
    j = len(P) - 1
    for i in range(len(P)):
        (ax, ay), (bx, by) = P[i], P[j]
        if (ay > y) != (by > y) and x < (bx - ax) * (y - ay) / (by - ay) + ax:
            hit = not hit
        j = i
    return hit


def _near_edge(P, x, y, tol):
    return any(roofs._dist_seg(x, y, P[i], P[(i + 1) % len(P)]) < tol for i in range(len(P)))


class RoofChecks:
    """Mixin with the acceptance checks shared by every test."""

    def assert_sloped(self, roof, pitch, samples=40, label=""):
        self.assertTrue(roof.ok, "%s: %s" % (label, roof.reason))
        V = roof.vertices
        slopes = [f for f, t in zip(roof.faces, roof.tags) if t == "slope"]
        self.assertTrue(slopes, label)
        for f, tag, dh in zip(roof.faces, roof.tags, roof.downhill):
            pts = [V[k] for k in f]
            self.assertGreater(roofs.face_area(pts), 1e-6, "%s: zero-area %s face" % (label, tag))
            self.assertLessEqual(roofs.planarity(pts), 0.001, "%s: %s face not planar" % (label, tag))
            self.assertIn(tag, roofs.TAGS)
            if tag == "slope":
                self.assertAlmostEqual(roofs.face_pitch(pts), pitch, delta=0.1, msg=label)
                self.assertIsNotNone(dh)
                n, _ = roofs.face_plane(pts)
                self.assertGreater(n[2], 0, "%s: slope face points down" % label)
                self.assertAlmostEqual(sum(a * b for a, b in zip(n, dh)), 0, places=9)
                self.assertLess(dh[2], 0)
            elif tag in ("eave_fascia", "gable_end"):
                n, _ = roofs.face_plane(pts)
                self.assertLess(abs(n[2]), 1e-6, "%s: %s not vertical" % (label, tag))
            elif tag == "soffit":
                self.assertLess(roofs.face_plane(pts)[0][2], 0)
        # plan projection: equal area and every interior sample covered exactly once
        plans = [[(V[k][0], V[k][1]) for k in f] for f in slopes]
        region = sum(_area(R) for R in roof.eave)
        self.assertTrue(all(_area(P) > 0 for P in plans), label)
        self.assertAlmostEqual(sum(_area(P) for P in plans), region, delta=1e-3 * region, msg=label)
        xs = [p[0] for p in roof.eave[0]]
        ys = [p[1] for p in roof.eave[0]]
        rnd = random.Random(7)
        hits = 0
        for _ in range(samples * samples):
            x, y = rnd.uniform(min(xs), max(xs)), rnd.uniform(min(ys), max(ys))
            inside = _inside(roof.eave[0], x, y) and not any(_inside(H, x, y) for H in roof.eave[1:])
            if any(_near_edge(P, x, y, 1e-4) for P in plans):
                continue
            count = sum(1 for P in plans if _inside(P, x, y))
            self.assertEqual(count, 1 if inside else 0, "%s: plan coverage %d at (%.3f, %.3f)" % (label, count, x, y))
            hits += inside
        self.assertGreater(hits, 0, label)

    def assert_same_roof(self, a, b, label=""):
        self.assertEqual(a.ok, b.ok, label)
        if not a.ok:
            return
        key = lambda r: sorted((round(x, 6), round(y, 6), round(z, 6)) for x, y, z in r.vertices)  # noqa: E731
        self.assertEqual(key(a), key(b), label)
        areas = lambda r: sorted(  # noqa: E731
            (t, round(roofs.face_area([r.vertices[k] for k in f]), 6)) for f, t in zip(r.faces, r.tags))
        self.assertEqual(areas(a), areas(b), label)


class RoofShapes(unittest.TestCase, RoofChecks):
    def test_hip_on_every_outline(self):
        shapes = dict(SHAPES, **_real_shapes())
        for name, (P, holes) in shapes.items():
            with self.subTest(name):
                roof = roofs.hip(P, holes, overhang=0.5, pitch=30, base_height=3.0)
                self.assert_sloped(roof, 30, label="hip " + name)
                self.assertTrue(roof.hips, name)
                # without jog merging the eave keeps the overhang everywhere: no wall infill under a hip roof
                exact = roofs.hip(P, holes, overhang=0.5, pitch=30, base_height=3.0, merge_jogs=0)
                self.assert_sloped(exact, 30, label="hip exact " + name)
                self.assertFalse(any(t == "gable_end" for t in exact.tags), name)

    def test_shed_on_every_outline(self):
        shapes = dict(SHAPES, **_real_shapes())
        for name, (P, holes) in shapes.items():
            with self.subTest(name):
                roof = roofs.shed(P, holes, overhang=0.4, pitch=10, base_height=3.0)
                self.assert_sloped(roof, 10, label="shed " + name)
                self.assertTrue(any(t == "gable_end" for t in roof.tags), name)

    def test_gable_on_wing_outlines(self):
        supported = ["rectangle", "square", "L", "T", "U", "Z", "30 degree wing"]
        for name in supported:
            P, holes = SHAPES[name]
            with self.subTest(name):
                roof = roofs.gable(P, holes, overhang=0.5, pitch=35, base_height=3.0)
                self.assert_sloped(roof, 35, label="gable " + name)
                self.assertTrue(any(t == "gable_end" for t in roof.tags), name)
                self.assertTrue(roof.rakes and roof.ridges, name)

    def test_gable_refuses_outlines_without_wing_ends(self):
        for name in ("courtyard", "skewed quad"):
            P, holes = SHAPES[name]
            roof = roofs.gable(P, holes)
            self.assertFalse(roof.ok, name)
            self.assertIn("not supported for this outline", roof.reason)

    def test_gable_on_real_outlines(self):
        for name, (P, holes) in _real_shapes().items():
            with self.subTest(name):
                roof = roofs.gable(P, holes, pitch=35)
                if roof.ok:
                    self.assert_sloped(roof, 35, label="gable " + name)
                else:
                    self.assertIn("not supported", roof.reason)

    def test_rectangle_ridge_height(self):
        for (w, d, p) in ((12, 8, 30), (10, 10, 45), (6, 15, 22.5)):
            P = [(0, 0), (w, 0), (w, d), (0, d)]
            for fn in (roofs.hip, roofs.gable):
                roof = fn(P, overhang=0.6, pitch=p, base_height=3.0, thickness=0.25)
                self.assertTrue(roof.ok, roof.reason)
                want = min(w, d) / 2 * math.tan(math.radians(p))
                self.assertAlmostEqual(roof.rise, want, places=6)
                self.assertAlmostEqual(roof.ridge_z, 3.0 + 0.25 + want, places=6)
                self.assertAlmostEqual(roof.eave_z, 3.0 + 0.25 - 0.6 * math.tan(math.radians(p)), places=6)

    def test_gable_rectangle_shape(self):
        roof = roofs.gable([(0, 0), (12, 0), (12, 8), (0, 8)], pitch=30, overhang=0.5, base_height=3)
        self.assertEqual(roof.tags.count("slope"), 2)
        self.assertEqual(roof.tags.count("gable_end"), 2)
        self.assertEqual(len(roof.ridges), 1)
        a, b = roof.ridges[0]
        V = roof.vertices
        self.assertAlmostEqual(abs(V[a][0] - V[b][0]), 13.0)  # ridge runs the long way, past both rakes
        for f, t in zip(roof.faces, roof.tags):
            if t == "gable_end":
                pts = [V[k] for k in f]
                self.assertEqual(len(pts), 3)
                self.assertAlmostEqual(roofs.face_area(pts), 0.5 * 8 * 4 * math.tan(math.radians(30)), places=6)

    def test_downhill_points_away_from_ridge(self):
        roof = roofs.hip([(0, 0), (12, 0), (12, 8), (0, 8)], pitch=30)
        V = roof.vertices
        for f, t, dh in zip(roof.faces, roof.tags, roof.downhill):
            if t != "slope":
                continue
            low = min(V[k][2] for k in f)
            eave = [V[k] for k in f if abs(V[k][2] - low) < 1e-9]
            mx, my = sum(p[0] for p in eave) / len(eave), sum(p[1] for p in eave) / len(eave)
            # the eave lies downhill of the face centroid
            cx = sum(V[k][0] for k in f) / len(f)
            cy = sum(V[k][1] for k in f) / len(f)
            self.assertGreater((mx - cx) * dh[0] + (my - cy) * dh[1], 0)

    def test_classification_of_l_shape(self):
        roof = roofs.hip(SHAPES["L"][0], pitch=30)
        self.assertEqual(len(roof.valleys), 1)
        self.assertEqual(len(roof.hips), 5)
        self.assertEqual(len(roof.ridges), 2)

    def test_both_windings_give_the_same_roof(self):
        shapes = dict(SHAPES, **_real_shapes())
        for name, (P, holes) in shapes.items():
            rev_holes = [list(reversed(h)) for h in holes]
            for fn in (roofs.hip, roofs.gable, roofs.shed, roofs.flat):
                with self.subTest(name=name, kind=fn.__name__):
                    self.assert_same_roof(fn(P, holes), fn(list(reversed(P)), rev_holes), name)

    def test_flat_with_parapet(self):
        shapes = dict(SHAPES, **_real_shapes())
        for name, (P, holes) in shapes.items():
            with self.subTest(name):
                roof = roofs.flat(P, holes, base_height=3.0, parapet_height=0.9, parapet_thickness=0.2)
                self.assertTrue(roof.ok, roof.reason)
                V = roof.vertices
                for f in roof.faces:
                    pts = [V[k] for k in f]
                    self.assertGreater(roofs.face_area(pts), 1e-6)
                    self.assertLessEqual(roofs.planarity(pts), 0.001)
                deck = sum(_area([V[k][:2] for k in f]) for f, t in zip(roof.faces, roof.tags) if t == "deck")
                want = sum(_area(roofs._offset_ring(R, -0.2)) for R in roof.footprint)
                self.assertAlmostEqual(deck, want, delta=1e-6 * want)
                self.assertTrue(all(abs(V[k][2] - 3.0) < 1e-9 for f, t in zip(roof.faces, roof.tags)
                                    if t == "deck" for k in f))
                self.assertAlmostEqual(roof.ridge_z, 3.0 + 0.9 + 0.05)
                self.assertIn("parapet", roof.tags)
                self.assertIn("coping", roof.tags)

    def test_cleaning(self):
        base = [(0, 0), (12, 0), (12, 8), (0, 8)]
        noisy = [(0, 0), (0, 0), (6, 0.0004), (12, 0), (12, 0.03), (12.0, 4), (12, 8), (11.98, 8), (6, 8.02),
                 (0, 8), (0, 0)]
        a, b = roofs.hip(base), roofs.hip(noisy)
        self.assertTrue(b.ok, b.reason)
        self.assertEqual(b.tags.count("slope"), 4)
        self.assertAlmostEqual(a.ridge_z, b.ridge_z, delta=0.02)
        self.assertEqual(len(roofs.clean_ring(noisy)), 4)

    def test_bad_input_never_raises(self):
        bad = [None, [], [(0, 0)], [(0, 0), (1, 1)], [(0, 0), (1, 0), (2, 0)], [(0, 0), (4, 4), (4, 0), (0, 4)],
               [(0, 0), (float("nan"), 0), (1, 1)], [(0, 0), (6, 0), (6, 4), (3, -2), (0, 4)],
               "abc", [(0, 0), (10, 0), (10, 10), (0, 10)]]
        for P in bad:
            for fn in (roofs.hip, roofs.gable, roofs.shed, roofs.flat):
                r = fn(P, holes=[[(20, 20), (21, 20), (21, 21)]]) if P == bad[-1] else fn(P)
                self.assertIsInstance(r, roofs.Roof)
                self.assertFalse(r.ok)
                self.assertTrue(r.reason)
        # a stray point 0.1 mm off the start is cleaned away, not refused
        self.assertTrue(roofs.hip([(0, 0), (10, 0), (10, 10), (0, 10), (0, 0.0001)]).ok)
        self.assertFalse(roofs.hip(SHAPES["L"][0], pitch=0).ok)
        self.assertFalse(roofs.hip(SHAPES["L"][0], overhang=-1).ok)

    def test_small_jogs_merge_into_a_straight_eave(self):
        P = [(0, 0), (12, 0), (12, 8), (7, 8), (7, 8.3), (0, 8.3)]
        merged = roofs.hip(P, pitch=30)
        self.assert_sloped(merged, 30, label="jog")
        self.assertEqual(len(merged.eave[0]), 4)
        self.assertEqual(merged.tags.count("slope"), 4)
        self.assertIn("gable_end", merged.tags)  # the wall under the pushed-out eave is closed up
        exact = roofs.hip(P, pitch=30, merge_jogs=0)
        self.assertEqual(len(exact.eave[0]), 6)

    def test_narrow_notch_is_bridged_by_the_eave(self):
        # a 0.6 m slot is narrower than two 0.5 m overhangs: the eave closes over it
        P = [(0, 0), (12, 0), (12, 8), (6.3, 8), (6.3, 6), (5.7, 6), (5.7, 8), (0, 8)]
        roof = roofs.hip(P, overhang=0.5, pitch=30)
        self.assert_sloped(roof, 30, label="notch")

    def test_to_blender_keeps_normals_up(self):
        roof = roofs.to_blender(roofs.gable(SHAPES["L"][0], pitch=35))
        V = roof.vertices
        for f, t in zip(roof.faces, roof.tags):
            n, _ = roofs.face_plane([V[k] for k in f])
            if t == "slope":
                self.assertGreater(n[2], 0)
            if t == "soffit":
                self.assertLess(n[2], 0)

    def test_skeleton_reports_failure_instead_of_raising(self):
        sk = roofs.straight_skeleton([(0, 0), (1, 0), (0.5, 0), (0, 1)])
        self.assertIn("ok", sk)
        sk = roofs.straight_skeleton([(0, 0), (4, 0), (4, 3), (0, 3)])
        self.assertTrue(sk["ok"])
        self.assertAlmostEqual(sk["height"], 1.5)


def _random_rectilinear(rnd):
    """Union of grid cells with random column widths and row heights; rings without pinch corners."""
    nx, ny = rnd.randint(2, 7), rnd.randint(2, 7)
    widths = [rnd.choice([0.3, 0.8, 1.5, 2.5, 3.0, 4.0, 5.0]) for _ in range(nx)]
    heights = [rnd.choice([0.3, 0.8, 1.5, 2.5, 3.0, 4.0, 5.0]) for _ in range(ny)]
    xs = [sum(widths[:i]) for i in range(nx + 1)]
    ys = [sum(heights[:j]) for j in range(ny + 1)]
    if nx >= 3 and ny >= 3 and rnd.random() < 0.3:
        # a courtyard house: a full block with one inner cell (or a strip of them) left open, then a few bites
        cells = {(i, j) for i in range(nx) for j in range(ny)}
        i, j = rnd.randint(1, nx - 2), rnd.randint(1, ny - 2)
        cells.discard((i, j))
        if i + 1 < nx - 1 and rnd.random() < 0.5:
            cells.discard((i + 1, j))
        for _ in range(rnd.randint(0, 3)):
            cells.discard(rnd.choice([(0, 0), (nx - 1, 0), (0, ny - 1), (nx - 1, ny - 1),
                                      (rnd.randrange(nx), 0), (0, rnd.randrange(ny))]))
    else:
        cells = {(rnd.randrange(nx), rnd.randrange(ny))}
        for _ in range(rnd.randint(1, 2 * nx * ny)):
            i, j = rnd.choice(sorted(cells))
            di, dj = rnd.choice([(1, 0), (-1, 0), (0, 1), (0, -1)])
            if 0 <= i + di < nx and 0 <= j + dj < ny:
                cells.add((i + di, j + dj))
    edges = {}
    for i, j in cells:
        corners = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
        for k in range(4):
            a, b = corners[k], corners[(k + 1) % 4]
            if (b, a) in edges:
                del edges[(b, a)]
            else:
                edges[(a, b)] = True
    nxt = {}
    for a, b in edges:
        if a in nxt:
            return None  # pinch corner: not a simple polygon
        nxt[a] = b
    loops, seen = [], set()
    for start in nxt:
        if start in seen:
            continue
        loop, v = [], start
        while v not in seen:
            seen.add(v)
            loop.append((xs[v[0]], ys[v[1]]))
            v = nxt[v]
        loops.append(loop)
    loops.sort(key=lambda r: -abs(_area(r)))
    angle = rnd.choice([0, 0, 0, rnd.uniform(0, math.pi)])
    c, s = math.cos(angle), math.sin(angle)
    rot = [[(x * c - y * s, x * s + y * c) for x, y in r] for r in loops]
    return rot[0], rot[1:]


class RandomOutlines(unittest.TestCase, RoofChecks):
    COUNT = 300

    def test_random_rectilinear_outlines(self):
        rnd = random.Random(20261217)
        failed = {"hip": 0, "gable": 0, "shed": 0, "flat": 0}
        thinned = 0
        made = 0
        while made < self.COUNT:
            shape = _random_rectilinear(rnd)
            if shape is None:
                continue
            made += 1
            P, holes = shape
            for fn, pitch in ((roofs.hip, 30), (roofs.gable, 35), (roofs.shed, 10), (roofs.flat, None)):
                try:
                    roof = fn(P, holes) if pitch is None else fn(P, holes, pitch=pitch)
                except Exception as err:  # noqa: BLE001
                    self.fail("%s raised %r on %r %r" % (fn.__name__, err, P, holes))
                if not roof.ok:
                    failed[fn.__name__] += 1
                    self.assertTrue(roof.reason)
                    continue
                if pitch is not None:
                    self.assert_sloped(roof, pitch, samples=12, label="%s %r %r" % (fn.__name__, P, holes))
                else:
                    thinned += bool(roof.notes)
                    for f in roof.faces:
                        pts = [roof.vertices[k] for k in f]
                        self.assertGreater(roofs.face_area(pts), 1e-6)
                        self.assertLessEqual(roofs.planarity(pts), 0.001)
        print("\nrandom rectilinear outlines: %d, ok=False per roof: %s, flat with thinner or no parapet: %d"
              % (made, failed, thinned))
        # the hip and shed roofs must work on almost every rectilinear outline
        self.assertLess(failed["hip"], made * 0.05)
        self.assertLess(failed["shed"], made * 0.05)
        self.assertEqual(failed["flat"], 0)


if __name__ == "__main__":
    unittest.main()
