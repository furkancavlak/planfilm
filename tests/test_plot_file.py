"""An invented plot read from KML, GeoJSON and DXF, and the arithmetic of the Plot tab."""

import json
import math
import shutil
import subprocess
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
            "nan": b'{"type":"Polygon","coordinates":[[[NaN,1],[2,3],[4,5]]]}', "deep": b"[" * 200000,
            "dxf": b"0\nSECTION\nx\n", "large": geojson([[0, 0], [900, 0], [900, 900], [0, 900]]),
        }
        for name, raw in bad.items():
            with self.subTest(name), self.assertRaises(ValueError):
                plot_file.read(raw)

    @unittest.skipUnless(NODE, "node is not on PATH; the web checks need Node.js (CI runners have it)")
    def test_the_panel_places_the_house(self):
        run = subprocess.run([NODE, str(ROOT / "tests" / "web_plot.mjs")], capture_output=True, timeout=120, cwd=ROOT)
        err = run.stderr.decode("utf-8", "replace")[-4000:]
        self.assertEqual(run.returncode, 0, err)
        self.assertEqual(run.stdout.decode("utf-8", "replace").strip(), "ok", err)


if __name__ == "__main__":
    unittest.main()
