"""An invented plot read from KML, GeoJSON and DXF, and the arithmetic of the Plot tab."""

import json
import math
import shutil
import subprocess
import time
import unittest
from pathlib import Path

from planfilm.agents.contract import validate
from planfilm.landscape import plot, plot_file

ROOT = Path(__file__).resolve().parents[1]
NODE = shutil.which("node")
# x east, y north, in metres. No real place: the degrees below are in the open sea.
SHAPE = [(0, 0), (22, 1), (24, 26), (3, 23.5)]
AREA = abs(plot.area(SHAPE))


def degrees(shape, lon=1.5, lat=0.25):
    """Metres to degrees with series for one degree, not with the reader's own formula."""
    p = math.radians(lat)
    north = 111132.954 - 559.822 * math.cos(2 * p) + 1.175 * math.cos(4 * p)
    east = 111412.84 * math.cos(p) - 93.5 * math.cos(3 * p)
    return [[lon + x / east, lat + y / north] for x, y in shape]


def kml(rings):
    body = "".join(
        "<Placemark><name>secret</name><Polygon><outerBoundaryIs><LinearRing><coordinates>"
        + " ".join(f"{x:.9f},{y:.9f},0" for x, y in ring + ring[:1])
        + "</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>" for ring in rings)
    return f'<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>{body}</Document></kml>'.encode()


def dxf(rings, unit=6, closed=1, old=False, bulge=None):
    out = ["0", "SECTION", "2", "HEADER", "9", "$INSUNITS", "70", str(unit), "0", "ENDSEC", "0", "SECTION", "2", "ENTITIES"]
    for name, ring in rings:
        if old:
            out += ["0", "POLYLINE", "8", name, "70", str(closed)]
            for x, y in ring:
                out += ["0", "VERTEX", "8", name, "10", str(x), "20", str(y)]
            out += ["0", "SEQEND"]
        else:
            out += ["0", "LWPOLYLINE", "8", name, "90", str(len(ring)), "70", str(closed)]
            for i, (x, y) in enumerate(ring):
                out += ["10", str(x), "20", str(y)] + (["42", str(bulge[i])] if bulge else [])
    return "\r\n".join(out + ["0", "ENDSEC", "0", "EOF", ""]).encode()


def lines(shape, name="PLOT", close=True):
    """The outline as single lines, the way some drawings hold it."""
    out = ["0", "SECTION", "2", "ENTITIES"]
    for (a, b), (c, d) in list(zip(shape, shape[1:] + shape[:1]))[: None if close else -1]:
        out += ["0", "LINE", "8", name, "10", str(a), "20", str(b), "11", str(c), "21", str(d)]
    return "\n".join(out + ["0", "ENDSEC", "0", "EOF", ""]).encode()


def times(shape, k):
    return [(x * k, y * k) for x, y in shape]


def geojson(shape, **more):
    return json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {"parcel": "secret"}, "geometry": {
        "type": "Polygon", "coordinates": [shape + shape[:1]]}, **more}]}).encode()


class PlotFile(unittest.TestCase):
    def same(self, raw, count=1):
        found = plot_file.read(raw)["outlines"]
        self.assertEqual(len(found), count)
        self.assertLessEqual(set(found[0]), {"corners", "area", "layer"})
        ring = found[0]["corners"]
        self.assertEqual(len(ring), 4)
        self.assertAlmostEqual(found[0]["area"], AREA, delta=0.15)
        # The same shape in place, north up: y runs down the sheet.
        if plot.area(ring) > 0:  # either direction will do
            ring = ring[::-1]
        start = min(range(4), key=lambda i: ring[i][0])
        for i, (x, y) in enumerate(SHAPE):
            self.assertAlmostEqual(ring[(start + i) % 4][0] - ring[start][0], x, delta=0.01)
            self.assertAlmostEqual(ring[start][1] - ring[(start + i) % 4][1], y, delta=0.01)
        return found

    def test_three_file_types_give_one_outline(self):
        for lat in (0.25, 41.0, -33.0):
            shape = degrees(SHAPE, lat=lat)
            self.same(kml([shape]))
            self.same(geojson(shape))
        self.same(dxf([("PLOT", SHAPE)]))
        self.same(dxf([("PLOT", SHAPE)], old=True))
        self.same(dxf([("PLOT", SHAPE + SHAPE[:1])], closed=0))

    def test_metres_far_from_zero(self):
        far = [(x + 512345.0, y + 4212345.0) for x, y in SHAPE]
        self.same(dxf([("PLOT", far)]))
        self.same(geojson([list(p) for p in far]))

    def test_dxf_units(self):
        for unit, scale in ((5, 100), (4, 1000), (0, 1), (0, 100), (0, 1000), (4, 1), (6, 1000)):
            with self.subTest(unit=unit, scale=scale):
                self.same(dxf([("PLOT", [(x * scale, y * scale) for x, y in SHAPE])], unit=unit))

    def test_the_largest_outline_tells_the_unit(self):
        column, symbol = [(0, 0), (30, 0), (30, 60), (0, 60)], [(0, 0), (100, 0), (100, 50), (0, 50)]
        for unit in (0, 4, 6):
            found = plot_file.read(dxf([("COLUMN", column), ("PLOT", times(SHAPE, 100))], unit=unit))
            self.assertEqual((found["unit"], [f["layer"] for f in found["outlines"]]), ("cm", ["PLOT"]))
        found = plot_file.read(dxf([("SYMBOL", symbol), ("PLOT", times(SHAPE, 1000))], unit=6))
        self.assertEqual((found["unit"], found["outlines"][0]["layer"]), ("mm", "PLOT"))
        # A frame round a drawing in metres is no plot.
        frame = [(-50, -50), (250, -50), (250, 200), (-50, 200)]
        found = plot_file.read(dxf([("FRAME", frame), ("PLOT", SHAPE)], unit=0))
        self.assertEqual((found["unit"], [f["layer"] for f in found["outlines"]]), ("m", ["PLOT"]))
        # Survey coordinates are metres, whatever the header and the largest outline say.
        far = [[(x + 512345, y + 4212345) for x, y in ring] for ring in (times(SHAPE, 30), SHAPE)]
        self.assertEqual(plot_file.read(dxf([("BLOCK", far[0]), ("PLOT", far[1])], unit=4))["unit"], "m")

    def test_the_unit_can_be_chosen(self):
        raw = dxf([("PLOT", [(0, 0), (6000, 0), (6000, 6000), (0, 6000)])], unit=4)
        self.assertEqual([(f["unit"], f["outlines"][0]["area"]) for f in (plot_file.read(raw), plot_file.read(raw, "cm"))],
                         [("mm", 36), ("cm", 3600)])
        self.assertIsNone(plot_file.read(kml([degrees(SHAPE)]), "cm")["unit"])

    def test_outlines_of_single_lines(self):
        self.same(lines(SHAPE))
        self.same(lines([(x + 512345.0, y + 4212345.0) for x, y in SHAPE]))
        with self.assertRaises(ValueError):
            plot_file.read(lines(SHAPE, close=False))
        # A last corner a millimetre off still closes the outline; the printed sheet is left out.
        self.same(dxf([("PLOT", SHAPE + [(0.001, 0)])], closed=0))
        sheet = dxf([("PLOT", SHAPE), ("SHEET", times(SHAPE, 1.5))]).replace(b"SHEET\r\n", b"SHEET\r\n67\r\n1\r\n")
        self.same(sheet)

    def test_heights_of_the_corners(self):
        high = [101.2, 101.35, 98.9, 99.0]
        solid = dxf([("PLOT", SHAPE)], old=True).decode().replace("\r\n", "\n")
        for (x, y), z in zip(SHAPE, high):
            solid = solid.replace(f"10\n{x}\n20\n{y}\n", f"10\n{x}\n20\n{y}\n30\n{z}\n", 1)
        points = "".join(f"0\nPOINT\n8\nLEVELS\n10\n{x + 0.1}\n20\n{y}\n30\n{z}\n" for (x, y), z in zip(SHAPE, high))
        beside = dxf([("PLOT", SHAPE)]).decode().replace("\r\n", "\n").replace("ENTITIES\n", "ENTITIES\n" + points)
        for raw in (solid, beside):
            entry, = plot_file.read(raw.encode())["outlines"]
            by_place = {min(range(4), key=lambda i: (x - x0 - SHAPE[i][0]) ** 2 + (y1 - y - SHAPE[i][1]) ** 2): z
                        for (x, y), z in zip(entry["corners"], entry["heights"])
                        for x0, y1 in [(min(p[0] for p in entry["corners"]), max(p[1] for p in entry["corners"]))]}
            self.assertEqual([by_place[i] for i in range(4)], high)
        # A height is missing, all are the same, or they lie elsewhere: the land stays level.
        for raw in (beside.replace("0\nPOINT", "0\nTEXT", 1), dxf([("PLOT", SHAPE)]).decode(),
                    beside.replace("30\n101.2\n", "30\n99\n").replace("30\n101.35\n", "30\n99\n").replace("30\n98.9\n", "30\n99\n"),
                    beside.replace("10\n0.1\n", "10\n1.1\n")):
            self.assertNotIn("heights", plot_file.read(raw.encode())["outlines"][0])

    def test_a_shape_drawn_from_below_is_not_mirrored(self):
        raw = dxf([("PLOT", [(-x, y) for x, y in SHAPE])]).replace(b"PLOT\r\n", b"PLOT\r\n230\r\n-1.0\r\n")
        self.same(raw)

    def test_web_map_metres(self):
        radius = 6378137.0
        flat = [[radius * math.radians(x), radius * math.asinh(math.tan(math.radians(y)))] for x, y in degrees(SHAPE, lat=41.0)]
        data = json.loads(geojson(flat))
        data["crs"] = {"type": "name", "properties": {"name": "urn:ogc:def:crs:EPSG::3857"}}
        self.same(json.dumps(data).encode())

    def test_kml_spelling(self):
        raw = kml([degrees(SHAPE)])
        self.same(raw.replace(b",", b", "))
        self.same(raw.decode().replace("UTF-8", "UTF-16").encode("utf-16"))

    def test_nothing_of_the_place_or_its_names_comes_out(self):
        text = json.dumps([plot_file.read(raw) for raw in (kml([degrees(SHAPE)]), geojson(degrees(SHAPE)))])
        self.assertNotIn("secret", text)
        for ring in json.loads(text):
            self.assertTrue(all(abs(v) < 20 for p in ring["outlines"][0]["corners"] for v in p))

    def test_several_outlines_largest_first(self):
        small, tiny = [(0, 0), (9, 0), (9, 8), (0, 8)], [(0, 0), (1, 0), (1, 1), (0, 1)]
        found = self.same(dxf([("HOUSE", small), ("TREE", tiny), ("PLOT", SHAPE)]), 2)
        self.assertEqual([f["layer"] for f in found], ["PLOT", "HOUSE"])

    def test_holes_and_open_lines_are_no_plots(self):
        shape = degrees(SHAPE)
        raw = json.dumps({"type": "Polygon", "coordinates": [shape + shape[:1], degrees([(5, 5), (15, 5), (15, 15), (5, 15), (5, 5)])]})
        self.same(raw.encode())
        with self.assertRaises(ValueError):
            plot_file.read(dxf([("PLOT", SHAPE)], closed=0))

    def test_extra_corners_go_and_arcs_stay_round(self):
        middle = [(11, 0.5), *SHAPE[1:]]
        self.same(dxf([("PLOT", [SHAPE[0], *middle, SHAPE[0]])]))
        round_end = plot_file.read(dxf([("PLOT", [(0, 0), (20, 0), (20, 20), (0, 20)])], bulge=[0, 1, 0, 0]))["outlines"][0]
        self.assertAlmostEqual(round_end["area"], 400 + math.pi * 50, delta=3)

    def test_only_outlines_that_can_be_saved(self):
        bevel = [(0.3, 0), (20, 0), (20, 20), (0, 20), (0, 0.3)]
        found = plot_file.read(dxf([("PLOT", bevel)]))["outlines"][0]
        self.assertEqual((len(found["corners"]), found["area"]), (4, 400))
        # A corner rounded at 1 m, a bow-tie beside a good outline, and a bow-tie alone.
        bend = math.tan(math.radians(22.5))
        soft = plot_file.read(dxf([("PLOT", [(1, 0), (20, 0), (20, 20), (0, 20), (0, 1)])], bulge=[0, 0, 0, 0, bend]))["outlines"][0]
        self.assertAlmostEqual(soft["area"], 400 - (1 - math.pi / 4), delta=0.4)
        bow = [(0, 0), (30, 20), (30, 0), (0, 25)]
        self.assertEqual([f["layer"] for f in plot_file.read(dxf([("BOW", bow), ("PLOT", SHAPE)]))["outlines"]], ["PLOT"])
        with self.assertRaisesRegex(ValueError, "birbirini kesiyor"):
            plot_file.read(dxf([("BOW", [(0, 0), (30, 0), (5, 20), (30, 30)])]))
        for found in plot_file.read(dxf([("A", bevel), ("B", SHAPE)]))["outlines"]:
            plot.check({"site": {"plot": {"corners": found["corners"]}}})

    def test_many_points(self):
        for count in (60, 1200, 20000):
            ring = [(10 * math.cos(math.tau * i / count), 10 * math.sin(math.tau * i / count)) for i in range(count)]
            with self.subTest(count):
                found = plot_file.read(dxf([("ROUND", ring)]))["outlines"][0]
                self.assertAlmostEqual(found["area"], math.pi * 100, delta=5)
                self.assertLessEqual(len(found["corners"]), plot.CORNERS)
        field = [(f"P{i}", [(x + 30 * i, y) for x, y in SHAPE]) for i in range(plot_file.MOST + 5)]
        found = plot_file.read(dxf(field))
        self.assertEqual((len(found["outlines"]), found["more"]), (plot_file.MOST, 5))

    def test_a_read_outline_is_a_valid_plot(self):
        plan = json.loads((ROOT / "examples" / "avlu.json").read_text(encoding="utf-8"))
        ring = plot_file.read(kml([degrees([(2 * x, 2 * y) for x, y in SHAPE])]))["outlines"][0]["corners"]
        plan["site"] = {"plot": {"corners": ring, "wall": 1.2}}
        validate(plan)

    def test_refused(self):
        bad = {
            "not a file": b"hello", "empty": b" ", "zip": b"PK\x03\x04", "binary": b"AutoCAD Binary DXF\r\n\x1a",
            "entity": b'<!DOCTYPE k [<!ENTITY a "b">]><kml/>', "broken": b"<kml>", "json": b"{",
            "null": b'{"type":"Polygon","coordinates":null}', "words": b'{"type":"Polygon","coordinates":[["a","b"]]}',
            "huge": b'{"type":"Polygon","coordinates":[[[1' + b"0" * 400 + b",1],[2,3],[4,5]]]}",
            "nan": b'{"type":"Polygon","coordinates":[[[NaN,1],[2,3],[4,5]]]}', "deep": b"[" * 200000,
            "dxf": b"0\nSECTION\nx\n", "large": geojson([[0, 0], [900, 0], [900, 900], [0, 900]]),
        }
        for name, raw in bad.items():
            with self.subTest(name), self.assertRaises(ValueError):
                plot_file.read(raw)

    def test_comments_before_the_first_section(self):
        self.same(b"999\r\nmade by hand\r\n999\r\n\r\n" + dxf([("PLOT", SHAPE)]))

    def test_files_made_to_be_slow(self):
        grow = '<!DOCTYPE k [<!ENTITY a0 "x">' + "".join(f'<!ENTITY a{i} "{f"&a{i - 1};" * 10}">' for i in range(1, 12)) + "]><kml>&a11;</kml>"
        slow = {
            "comments": b"999\n\n" * 300000, "spaces": b"999\n" + b" " * 2000000, "entities": grow.encode(),
            "heights": ("0\nSECTION\n2\nENTITIES\n" + "0\nPOINT\n10\n5\n20\n5\n30\n1\n" * 150000 + "0\nENDSEC\n").encode(),
            "gaps": b"<kml><LinearRing><coordinates>1" + b" " * 2000000 + b"2</coordinates></LinearRing></kml>",
        }
        for name, raw in slow.items():
            with self.subTest(name):
                start = time.perf_counter()
                with self.assertRaises(ValueError):
                    plot_file.read(raw)
                self.assertLess(time.perf_counter() - start, 5)

    @unittest.skipUnless(NODE, "node is not on PATH; the web checks need Node.js (CI runners have it)")
    def test_the_panel_places_the_house(self):
        run = subprocess.run([NODE, str(ROOT / "tests" / "web_plot.mjs")], capture_output=True, timeout=120, cwd=ROOT)
        err = run.stderr.decode("utf-8", "replace")[-4000:]
        self.assertEqual(run.returncode, 0, err)
        self.assertEqual(run.stdout.decode("utf-8", "replace").strip(), "ok", err)


if __name__ == "__main__":
    unittest.main()
