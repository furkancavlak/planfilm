"""Opening and closing titles of a film style, drawn onto the finished frames.

The letters are Inter, read from the Blender installation that renders the film, so no
font file is shipped here. Without that file the engine does not start the film.
"""

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

INK, WHITE, GREEN = (33, 48, 45), (255, 255, 255), (159, 211, 190)
OPENING = "Bu bir kat planı."
BUILDING = "Bu da ondan çıkan ev."
CREDIT = "PlanFilm ile kat planından yapıldı"
FADE_OUT = 16  # last frames of the film that go to black


def font_file(blender):
    """Inter in the folder of a Blender program, or None."""
    exe = Path(blender).resolve()  # on Linux the program is often only a link
    for root in (exe.parent, exe.parent.parent / "Resources"):
        found = sorted(root.glob("[0-9].[0-9]*/datafiles/fonts/Inter*"))
        if found:
            return str(found[-1])
    return None


def titles(plan, cuts):
    """{setup number: (kind, text)} for the setups that carry a title."""
    out = {}
    first = next((s for s in cuts if s.subject == "plan"), None)
    build = next((s for s in cuts if s.subject == "build"), None)
    if first:
        out[first.number] = ("opening", OPENING)
        if build:
            out[build.number] = ("building", BUILDING)
    name = " ".join(str(plan.get("name") or "").replace("•", "·").split())
    if cuts and cuts[-1].subject == "exterior":
        out[cuts[-1].number] = ("closing", name if len(name) <= 42 else name[:41].rstrip() + "…")
    return out


@lru_cache(maxsize=16)
def _font(path, size, weight):
    font = ImageFont.truetype(path, max(8, round(size)))
    try:
        font.set_variation_by_axes([32, weight])
    except (OSError, ValueError):
        pass  # a plain font file: its own weight is used
    return font


def _mark(height, colour):
    """The PlanFilm cube."""
    big, f = 8, height * 8 / 36
    mask = Image.new("L", (round(34 * f), round(36 * f)), 0)
    draw = ImageDraw.Draw(mask)
    for face in (
        [(1, 9), (17, 0), (33, 9), (17, 18)],
        [(1, 12), (9, 16.5), (9, 31.5), (1, 27)],
        [(12, 18), (17, 21), (33, 12), (33, 20), (20, 27), (20, 34), (17, 36), (12, 33)],
    ):
        draw.polygon([(x * f, y * f) for x, y in face], fill=255)
    mask = mask.resize((mask.width // big, mask.height // big), Image.LANCZOS)
    out = Image.new("RGBA", mask.size, (*colour, 0))
    out.putalpha(mask)
    return out


@lru_cache(maxsize=8)
def layer(kind, text, width, height, font):
    """The title as (colour, alpha) arrays for a frame of this size."""
    k = height / 1080
    im = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    if kind == "closing":
        size = 88
        while size > 40 and draw.textlength(text, _font(font, size * k, 620)) > width * 0.86:
            size -= 4
        draw.text((width / 2, 168 * k), text, font=_font(font, size * k, 620), fill=(*WHITE, 255), anchor="ms")
        small = _font(font, 34 * k, 450)
        mark = _mark(max(8, round(38 * k)), GREEN)
        total = mark.width + 16 * k + draw.textlength(CREDIT, small)
        x = (width - total) / 2
        im.alpha_composite(mark, (round(x), round(238 * k - mark.height * 0.86)))
        draw.text((x + mark.width + 16 * k, 236 * k), CREDIT, font=small, fill=(*WHITE, 235), anchor="ls")
    else:
        colour = INK if kind == "opening" else WHITE
        draw.text((110 * k, 975 * k), text, font=_font(font, 70 * k, 600), fill=(*colour, 255), anchor="ls")
    if kind != "opening":
        blur = im.getchannel("A").filter(ImageFilter.GaussianBlur(16 * k)).point(lambda v: min(255, int(v * 0.95)))
        shade = Image.new("RGBA", im.size, (8, 14, 14, 0))
        shade.putalpha(blur)
        im = Image.alpha_composite(shade, im)
    data = np.asarray(im, np.float32) / 255
    return data[..., :3], data[..., 3:]


def _smooth(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


def visible(kind, index, frames):
    """How strongly the title shows at frame ``index`` (1-based) of its setup."""
    enter, start = (18, 8) if kind != "closing" else (24, 26)
    shown = _smooth((index - start) / enter)
    return shown if kind == "closing" else shown * _smooth((frames - index) / 10)


def draw(im, title, index, frames, font, last=False):
    """Lay the title over an RGB float frame, and fade the film's last frames out."""
    height, width = im.shape[:2]
    if title and font:
        kind, text = title
        w = visible(kind, index, frames)
        if w > 0:
            if kind == "closing":  # calm the sky behind the letters
                y = np.arange(height, dtype=np.float32) / height
                im = im * (1 - 0.30 * w * np.clip(1.25 - np.abs(y - 0.17) / 0.2, 0, 1))[:, None, None]
            colour, alpha = layer(kind, text, width, height, font)
            im = im * (1 - alpha * w) + colour * alpha * w
    if last and index > frames - FADE_OUT:
        im = im * _smooth((frames - index) / (FADE_OUT - 1))
    return im
