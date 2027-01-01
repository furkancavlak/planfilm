"""Invented exports only. No downloaded maps or server sockets."""

import gzip
import json
import math
import random
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree as xml

from make_osm import Map, street
from test_language import Request
from planfilm.__main__ import cli
from planfilm.agents import contract
from planfilm.landscape import around, osm_file, osm_place, plot
from planfilm.shared import lang, orient
from planfilm.studio.server import Handler

ROOT = Path(__file__).resolve().parents[1]
OWN = {"corners": [[-10, -10], [10, -10], [10, 10], [-10, 10]]}


class Reader(unittest.TestCase):
    def test_coordinates_and_text_end_at_the_reader(self):
        area = Map()
        area.house(20, -40, name="Secret", **{"addr:street": "Private", "building:colour": "Unknown"})
        area.way([(0, 0), (10, -20)], highway="service", ref="Private")
        data = osm_file.read(area.raw())
        self.assertEqual(data, osm_file.read(gzip.compress(area.raw())))
        self.assertEqual(set(data), {"houses", "roads", "omitted"})
        self.assertEqual(data["houses"], [{"corners": [[30, -32], [20, -32], [20, -40], [30, -40]]}])
        self.assertEqual(data["roads"], [{"line": [[0, 0], [10, -20]], "width": 3.5, "pavement": 0}])
        area.root.remove(area.root[0])
        self.assertEqual(osm_file.read(area.raw())["roads"][0]["line"], [[-15, 20], [-5, 0]])

    def test_buildings(self):
        area = Map()
        for kind in ("shed", "roof", "ruins", "construction", "no"):
            area.house(0, 0, building=kind)
        for tags in ({"layer": "-1"}, {"location": "underground"}, {"ruins": "yes"}):
            area.house(0, 0, **tags)
        area.house(0, 0, 2, 4, building="garage")
        area.house(0, 0, 70, 50)
        area.way([(0, 0), (2, 2), (3, 4)], building="house")
        for roof in ("hipped", "pyramidal", "half-hipped", "gabled", "flat", "other"):
            area.house(0, 0, height="9 m", **{"roof:shape": roof, "building:colour": "Red"})
        area.house(0, 0, 30, 25, height="3", **{"building:levels": "24", "building:colour": "#aaBB00"})
        data = osm_file.read(area.raw())
        self.assertEqual(data["omitted"]["houses"], 11)
        houses = data["houses"]
        self.assertEqual([h.get("roof") for h in houses], ["hip", "hip", "hip", "gable", "flat", None, "flat"])
        self.assertEqual([h["wall"] for h in houses], ["ff0000"] * 6 + ["aabb00"])
        self.assertEqual([h["storeys"] for h in houses], [3] * 6 + [12])

    def test_split_outer_and_inner(self):
        area = Map()
        a = area.way([(0, 0), (10, 0), (10, 10)])
        b = area.way([(0, 0), (0, 10), (10, 10)])
        c = area.house(3, 3, 4, 4)
        d = area.house(20, 0)
        group = xml.SubElement(area.root, "relation", id="123456")
        for key in (a, b, c, d):
            xml.SubElement(group, "member", type="way", ref=key, role="inner" if key == c else "outer")
        for k, v in (("type", "multipolygon"), ("building", "yes"), ("building:levels", "4")):
            xml.SubElement(group, "tag", k=k, v=v)
        houses = osm_file.read(area.raw())["houses"]
        self.assertEqual([abs(plot.area(h["corners"])) for h in houses], [100, 80])
        self.assertEqual([h["storeys"] for h in houses], [4, 4])

    def test_simplify(self):
        area = Map()
        area.way([(0, 0), (9.9, 0), (10, .1), (10, 10), (0, 10), (0, 0)], building="yes")
        ring = [(10 * math.cos(i / 100 * math.tau), 10 * math.sin(i / 100 * math.tau)) for i in range(100)]
        area.way(ring + ring[:1], building="yes")
        square, many = osm_file.read(area.raw())["houses"]
        self.assertIn([10, 0], square["corners"])
        self.assertEqual(len(square["corners"]), 4)
        self.assertLessEqual(len(many["corners"]), 40)
        self.assertEqual(many["roof"], "flat")

    def test_streets(self):
        area = Map()
        for kind in ("footway", "cycleway", "steps", "path", "motorway"):
            area.way([(1, 0), (2, 0)], highway=kind)
        area.way([(1, 0), (2, 0)], highway="primary", layer="-2")
        for i, kind in enumerate(osm_file.WIDTHS):
            area.way([(0, i), (10, i)], highway=kind)
            area.way([(0, i+10), (10, i+10)], highway=kind + "_link")
        area.way([(0, 20), (10, 20)], highway="residential", width="4.6 m", lanes="4", sidewalk="no")
        area.way([(0, 21), (10, 21)], highway="service", lanes="2", **{"sidewalk:left": "yes"})
        area.way([(0, 22), (10, 22)], highway="track", **{"sidewalk:width": "2"})
        data = osm_file.read(area.raw())
        self.assertEqual(data["omitted"]["roads"], 6)
        roads = {r["line"][0][1]: r for r in data["roads"]}
        for i, kind in enumerate(osm_file.WIDTHS):
            self.assertEqual(roads[i]["width"], roads[i+10]["width"])
            self.assertEqual(roads[i]["pavement"] == 0, kind in ("track", "service"))
        self.assertEqual([(roads[i]["width"], roads[i]["pavement"]) for i in (20, 21, 22)],
                         [(4.6, 0), (6, 1.2), (3, 2)])

    def test_join_and_thin(self):
        area = Map()
        points = [(i, math.sin(i / 10)) for i in range(100)]
        for part in (points[:51], points[:49:-1]):
            area.way(part, highway="residential")
        road, = osm_file.read(area.raw())["roads"]
        self.assertLess(len(road["line"]), 20)
        self.assertLessEqual(max(around._off(*p, road["line"]) for p in points), .15)

    def test_hostile(self):
        for raw in (b"", b"<osm>", b"<osm version='0.5'/>", b"\x1f\x8bgarbage", gzip.compress(street())[:-3],
                    b"<!DOCTYPE osm SYSTEM 'missing'>" + street(),
                    b'<!DOCTYPE osm [<!ENTITY a "bad">]>' + street(),
                    street().replace(b'lat="0.', b'lat="nan'), street().replace(b'lon="-', b'lon="999'),
                    b"<osm version='0.6'>" + b"<a>" * 10000, b"." * (osm_file.LIMIT + 1),
                    gzip.compress(b" " * (osm_file.LIMIT + 1))):
            with self.subTest(size=len(raw)), self.assertRaises(ValueError) as caught:
                osm_file.read(raw)
            message = str(caught.exception)
            self.assertIn(message, (osm_file.LARGE, osm_file.BROKEN))
            self.assertNotEqual(message, lang.translate(message, "en"))


class Placement(unittest.TestCase):
    def test_terrace_keeps_shared_walls_and_rejects_overlaps(self):
        own = {"corners": [[-5, -5], [5, -5], [5, 5], [-5, 5]]}
        for shift, kept in ((0, 3), (-0.001, 3), (-0.2, 2)):
            area = Map()
            for x in (10, 15 + shift, 20):
                area.house(x, 0, 5, 8)
            data = osm_file.read(area.raw())
            for turn in (0, 27):
                result = osm_place.place(data, own, turn=turn)
                self.assertEqual(len(result["around"]["houses"]), kept)
                self.assertEqual(result["omitted"]["houses"], 3 - kept)

        area = Map()
        area.house(10, 0, 10, 8)
        area.house(10, 0, 10, 8)
        area.house(12, 2, 4, 4)
        area.house(14, -2, 3, 12)
        area.house(20, 8, 5, 8)
        self.assertEqual(osm_place.place(osm_file.read(area.raw()), own)["omitted"]["houses"], 3)

    def test_split_road_has_one_height_on_a_slope(self):
        own = {"corners": [[-6, -6], [6, -6], [6, 6], [-6, 6]], "heights": [-0.6, 0.6, 0.6, -0.6]}
        area = Map()
        area.way([(2 * (i - 59), 15 + 0.3 * (i % 2)) for i in range(70)], highway="residential")
        near = osm_place.place(osm_file.read(area.raw()), own)["around"]
        self.assertEqual([len(r["line"]) for r in near["roads"]], [60, 11])
        plan = {"floors": [{"rooms": [{"rect": [-2, -2, 4, 4]}]}], "site": {"plot": own, "around": near}}
        a, b = plot.rising(plan).roads
        self.assertEqual(a["line"][-1], b["line"][0])
        self.assertEqual(a["high"][-1], b["high"][0])
        levels = a["high"][-4:] + b["high"][1:4]
        for lo, hi in zip(levels, levels[1:]):
            self.assertLessEqual(lo, hi)
            self.assertLess(hi - lo, 0.06)

    def test_shrink_or_drop_and_split_long_lines(self):
        area = Map()
        area.house(25, 24)
        area.way([(-40, 20), (55, 20)], highway="residential", width="6")
        area.way([(-40, 25), (55, 25)], highway="residential")
        area.way([(i-50, -40 + i % 2) for i in range(100)], highway="track")
        result = osm_place.place(osm_file.read(area.raw()), OWN)
        roads = result["around"]["roads"]
        self.assertEqual(result["omitted"]["roads"], 1)
        self.assertEqual([len(r["line"]) for r in roads], [2, 60, 41])
        self.assertEqual(roads[0]["width"], 5.1)

    def test_turn_distance_and_conflicts(self):
        area = Map()
        for x in (0, 30, 32, 165):
            area.house(x, 0)
        area.way([(-500, 0), (500, 0)], highway="service")
        area.way([(-500, -40), (500, -40)], highway="service")
        result = osm_place.place(osm_file.read(area.raw()), OWN, [5, 0], 90)
        self.assertEqual(result["omitted"], {"houses": 3, "roads": 1})
        near = result["around"]
        self.assertIn([0, -25], near["houses"][0]["corners"])
        self.assertEqual(len(near["roads"]), 2)
        self.assertTrue(all(0 < -plot.room(OWN["corners"], *p) <= 120 for r in near["roads"] for p in r["line"]))

    def test_nearest_and_limits(self):
        area = Map()
        for x in reversed(range(20, 120, 5)):
            for y in range(0, 25, 5):
                area.house(x, y, 4, 4)
        for y in reversed(range(20, 120, 4)):
            area.way([(-50, y), (-10, y)], highway="track")
        result = osm_place.place(osm_file.read(area.raw()), OWN)
        self.assertEqual(result["omitted"], {"houses": 20, "roads": 5})
        self.assertEqual(len(result["around"]["houses"]), 80)
        self.assertEqual([r["line"][0][1] for r in result["around"]["roads"]], list(range(20, 100, 4)))

    def test_random(self):
        rng = random.Random(37)
        for _ in range(60):
            area = Map()
            for i in range(25):
                area.house(rng.randrange(-150, 150), rng.randrange(-150, 150), rng.randrange(4, 14))
            for i in range(6):
                area.way([(rng.randrange(-200, 200), rng.randrange(-200, 200)) for j in range(4)], highway="service")
            near = osm_place.place(osm_file.read(area.raw()), OWN, [5, -7], rng.random() * 360)["around"]
            plan = {"site": {"plot": OWN, "around": near}}
            around.check(plan)
            for i, h in enumerate(near["houses"]):
                base = h["corners"]
                self.assertFalse(any(around._touch(base, other["corners"]) for other in near["houses"][:i]))
                for road in near["roads"]:
                    self.assertTrue(around._clear(road["line"], around._edge(road), [(base, osm_place._box(base))]))

    def test_source(self):
        plan = contract.read_plan(ROOT / "examples/avlu.json")
        near = osm_place.place(osm_file.read(street()), OWN)["around"]
        plan["site"] = {"plot": OWN, "around": near}
        for i in range(4):
            moved = orient.Frame.of(plan, i).plan(plan)
            self.assertEqual(moved["site"]["around"]["source"], "osm")
            around.check(moved)
        for source in ("other", None, 1, {}):
            near["source"] = source
            with self.assertRaises(ValueError):
                around.check(plan)

    def test_command(self):
        with tempfile.TemporaryDirectory() as folder:
            source, raw, out = (Path(folder) / name for name in ("plan.json", "street.osm", "out.json"))
            plan = contract.read_plan(ROOT / "examples/avlu.json")
            plan["site"] = {"plot": OWN, "around": {"view": []}}
            source.write_text(json.dumps(plan), encoding="utf-8")
            raw.write_bytes(street())
            with patch.object(sys, "argv", ["planfilm", "osm", str(source), str(raw), "--out", str(out),
                                            "--at", "1", "2", "--turn", "90"]):
                counts = cli()
            self.assertEqual(counts, {"houses": 5, "roads": 1, "omitted": {"houses": 1, "roads": 0}})
            near = contract.read_plan(out)["site"]["around"]
            self.assertEqual(near, dict(osm_place.place(osm_file.read(street()), OWN, [1, 2], 90)["around"], view=[]))
            self.assertEqual(contract.read_plan(source), plan)

    def test_routes(self):
        def post(path, raw, status=200):
            head = f"POST /api/osm{path} HTTP/1.1\r\nHost: 127.0.0.1:8848\r\n{lang.HEADER}: en\r\n"
            request = Request((head + f"Content-Length: {len(raw)}\r\n\r\n").encode() + raw)
            Handler(request, ("127.0.0.1", 0), SimpleNamespace(server_port=8848, workspace=None))
            header, payload = request.output.getvalue().split(b"\r\n\r\n", 1)
            self.assertEqual(int(header.split()[1]), status, payload)
            return json.loads(payload)

        data = post("", gzip.compress(street()))
        self.assertEqual(data, osm_file.read(street()))
        body = {"map": data, "plot": OWN, "turn": 15, "at": [2, -5]}
        self.assertEqual(post("/place", json.dumps(body).encode()), osm_place.place(data, OWN, [2, -5], 15))
        self.assertIn("Cannot read", post("", b"broken", 400)["error"])
        self.assertIn("Invalid map", post("/place", json.dumps(dict(body, at=["bad", 0])).encode(), 400)["error"])
