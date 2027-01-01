"""Make a tiny invented street with python tests/make_osm.py street.osm."""

import sys
from pathlib import Path
from xml.etree import ElementTree as xml


class Map:
    def __init__(self):
        self.root = xml.Element("osm", version="0.6")
        xml.SubElement(self.root, "bounds", minlat="-0.001", minlon="-0.001", maxlat="0.001", maxlon="0.001")
        self.ids = {}

    def way(self, points, **tags):
        key = str(900001 + len(self.root))
        way = xml.SubElement(self.root, "way", id=key)
        for x, y in points:
            if (x, y) not in self.ids:
                number = str(700001 + len(self.ids))
                self.ids[x, y] = number
                xml.SubElement(self.root, "node", id=number, lon=f"{x / 111319.49:.10f}", lat=f"{-y / 110574.28:.10f}")
            xml.SubElement(way, "nd", ref=self.ids[x, y])
        for k, v in tags.items():
            xml.SubElement(way, "tag", k=k, v=v)
        return key

    def house(self, x, y, w=10, h=8, building="house", **tags):
        return self.way([(x, y), (x+w, y), (x+w, y+h), (x, y+h), (x, y)], building=building, **tags)

    def raw(self):
        return xml.tostring(self.root, encoding="utf-8")


def street():
    area = Map()
    for x in (-40, -5, 30):
        area.house(x, -4, **{"roof:shape": "gabled", "building:levels": "3"})
        area.house(x, 32, **{"building:colour": "#f3e4ca"})
    area.way([(-65, 23), (20, 23), (65, 19)], highway="residential")
    return area.raw()


if __name__ == "__main__":
    with Path(sys.argv[1]).open("xb") as out:
        out.write(street())
