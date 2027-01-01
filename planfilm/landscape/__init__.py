"""The garden and its surroundings: ground, trees, beds, walk, pool, far landscape.

``environments`` holds the ten gardens; a garden writes only what makes it different. Light
and sky colours of a garden are in ``planfilm/lighting/settings.py``.
"""

__all__ = [
    "around",  # neighbouring houses and roads
    "environments",  # the ten gardens
    "explore_site",  # walk, steps and pool before the entrance
    "horizon",  # mountains and the sea far away
    "meadow",  # where the finished film's grass and flowers stand
    "osm_file",  # neighbouring houses and roads from a local map
    "osm_place",  # the part of that map round the plot
    "plot",  # the outline the house stands on, its wall and gate
    "plot_file",  # the outline from a KML, GeoJSON or DXF file
    "site_layout",  # where trees stand and hills rise
    "yard",  # the garden that fits itself to the house, with its toggles and check
    "tree_form",  # how the finished film's trees and bushes grow
]
