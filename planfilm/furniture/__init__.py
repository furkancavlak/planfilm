"""What stands in the rooms: styles, furniture packs, their download and the small things.

A model is a record in ``packs/<id>.json``; a new piece is a new record, not new code.
"""

__all__ = [
    "arrange",  # lays every room of a house with a set that keeps its real sizes
    "decor",  # small things on tables and shelves
    "film_pack",  # the free models and textures, and their download
    "furnishings",  # colours and shapes of the code-built styles
    "packs",  # which model fits which piece of the layout
    "placement",  # what is wrong with a furnished floor, found without drawing it
    "styling",  # what a finished film adds round a sofa
    "trim",  # what a laid house wears on its walls
]
