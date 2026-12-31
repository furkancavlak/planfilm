"""Colour finish of a film style, applied to the rendered frames before they are joined.

A soft glow on the brightest areas, calmer greens, slightly cool shadows and warm
highlights and a light vignette. A dither of half an 8-bit step hides banding in the sky
and stays invisible: film grain read as crawling dots on plain walls.
Uses numpy and OpenCV, which the Studio already needs.
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

from . import titles as lettering

# Glow strength by what the setup shows.
GLOW = {"plan": 0.0, "build": 0.30, "exterior": 0.30, "opened": 0.23, "entry": 0.23, "room": 0.16, "detail": 0.16}
# Outside, how far the shadows of lawn and trees are opened and the colours deepened.
OPEN, DEEPEN = 0.45, 1.10
GRAINS = 7
DITHER = 0.5 / 255  # standard deviation of the noise added before rounding to 8 bits


@lru_cache(maxsize=4)
def _fields(width, height):
    """Vignette and dither pictures of one frame size."""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    r2 = (xx / width - 0.5) ** 2 + ((yy / height - 0.5) * 0.85) ** 2
    shade = (1 - 0.20 * np.clip((r2 - 0.10) / 0.34, 0, 1) ** 1.3)[..., None].astype(np.float32)
    source = np.random.default_rng(5)
    grain = [
        source.standard_normal((height, width)).astype(np.float32) * DITHER for _ in range(GRAINS)
    ]
    return shade, grain


def grade(picture, subject, index=0, finish=None):
    """Finish one 8-bit BGR frame. ``subject`` is the setup's; ``index`` varies the dither.
    ``finish`` receives the RGB float frame last and may draw titles on it."""
    height, width = picture.shape[:2]
    shade, grain = _fields(width, height)
    im = cv2.cvtColor(picture, cv2.COLOR_BGR2RGB).astype(np.float32) / 255
    strength = GLOW.get(subject, 0.2)
    if subject != "plan":  # paper stays paper: only the vignette and dither
        scale = width / 1920
        small = cv2.resize(im, (width // 4, height // 4), interpolation=cv2.INTER_AREA)
        bright = np.clip((small.max(2, keepdims=True) - 0.80) / 0.20, 0, 1) ** 1.5 * small
        glow = cv2.GaussianBlur(bright, (0, 0), 7 * scale) * 0.6
        glow += cv2.GaussianBlur(bright, (0, 0), 26 * scale) * 0.5
        glow = cv2.resize(glow, (width, height)) * np.array([1.0, 0.90, 0.76], np.float32)
        im = 1 - (1 - im) * (1 - np.clip(glow * strength, 0, 1))
        if subject in ("build", "exterior", "opened"):
            dark = 1 - np.clip(im.max(2, keepdims=True), 0, 1)
            im = im * (1 + OPEN * dark**3)
            grey = im.mean(2, keepdims=True)
            im = np.clip(grey + (im - grey) * DEEPEN, 0, 1)
        hsv = cv2.cvtColor(im, cv2.COLOR_RGB2HSV)
        green = np.clip(1 - np.abs(hsv[..., 0] - 88) / 42, 0, 1)
        hsv[..., 1] *= 1 - 0.20 * green
        hsv[..., 0] -= 4 * green
        im = cv2.cvtColor(hsv, cv2.COLOR_HSV2RGB)
        l = im.mean(2, keepdims=True)
        im = im + (1 - l) ** 3 * np.array([-0.006, 0.0, 0.010], np.float32)
        im = im + l**2 * np.array([0.008, 0.001, -0.012], np.float32)
    im = im * shade
    noise = grain[index % GRAINS][:: -1 if index % 2 else 1, :: -1 if index // 2 % 2 else 1]
    im = im + noise[..., None]
    if finish is not None:
        im = finish(im)
    return cv2.cvtColor((np.clip(im, 0, 1) * 255 + 0.5).astype(np.uint8), cv2.COLOR_RGB2BGR)


def grade_file(path, subject, index=0, finish=None):
    """Write the finished copy of a PNG frame beside it and return its path."""
    path = Path(path)
    # OpenCV cannot open every Windows path (Turkish user names), so bytes go through numpy.
    picture = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if picture is None:
        raise ValueError(f"Film karesi okunamadı: {path.name}")
    ok, data = cv2.imencode(".png", grade(picture, subject, index, finish), [cv2.IMWRITE_PNG_COMPRESSION, 2])
    if not ok:
        raise ValueError(f"Film karesi yazılamadı: {path.name}")
    part = path.with_suffix(".graded")
    data.tofile(part)
    return part


def folders(work, cuts, titles=None, font=None):
    """Finish every newly rendered setup folder once. Joined setups are left alone.

    ``titles`` maps setup numbers to titles of titles.py, drawn with the font file."""
    for s in cuts:
        folder = Path(work) / f"setup-{s.number:02}"
        done = folder / "done.json"
        frames = sorted(folder.glob("[0-9][0-9][0-9][0-9].png"))
        if not done.is_file() or not frames:
            continue
        state = json.loads(done.read_text(encoding="utf-8"))
        if state.get("graded"):
            continue
        title, last = (titles or {}).get(s.number), titles is not None and s is cuts[-1]

        def finish(f, title=title, last=last, frames=len(frames), subject=s.subject):
            i = int(f.stem)
            return grade_file(
                f, subject, i, lambda im: lettering.draw(im, title, i, frames, font, last)
            )

        with ThreadPoolExecutor(min(6, os.cpu_count() or 2)) as pool:
            parts = list(pool.map(finish, frames))
        # Swapped only when the whole setup is finished, so a stopped run never grades twice.
        for frame, part in zip(frames, parts):
            os.replace(part, frame)
        done.write_text(json.dumps({**state, "graded": True}), encoding="utf-8")
