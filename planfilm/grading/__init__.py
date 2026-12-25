"""Colour finish, titles and fades of the film's frames. Needs numpy, OpenCV and Pillow.

Other sections import from this package only, not from the files in it.
"""

from .color import folders, grade, grade_file
from .titles import FADE_OUT, OPENING, font_file, titles

__all__ = ["FADE_OUT", "OPENING", "folders", "font_file", "grade", "grade_file", "titles"]
