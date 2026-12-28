"""Recognize printed room labels in a local plan using their sheet coordinates."""

import base64
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import unicodedata
from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from math import hypot
from pathlib import Path

import cv2
import numpy as np

from . import angled_rooms, cad_rooms, textured_rooms

_ROOM_LABELS = (
    ("living", "Salon", "salon|oturma odası|oturma alanı|living room|living|lounge|great room"),
    ("living", "Kış bahçesi", "kış bahçesi|sun porch|sun room|sunroom|solarium|conservatory"),
    ("dining", "Yemek odası", "yemek odası|yemek alanı|dining room|dining"),
    ("kitchen", "Mutfak", "mutfak|açık mutfak|kitchen"),
    ("bedroom", "Yatak odası", "yatak odası|yatak|bedroom|bed|bldroom|budroom|bidroom|chamber|sleeping porch"),
    (
        "bedroom",
        "Ebeveyn yatak odası",
        "ebeveyn yatak odası|e yatak odası|master bedroom|master suite|owners suite|owner suite"
        "|primary suite",
    ),
    ("bedroom", "Çocuk odası", "çocuk odası|çocuk|genç odası|kids room"),
    ("bath", "Banyo", "banyo|bathroom|bath"),
    ("bath", "Ebeveyn banyosu", "ebeveyn banyo|ebeveyn banyosu|ensuite"),
    ("bath", "WC", "wc|w c|tuvalet|lavabo|toilet|lavatory|powder room"),
    ("hall", "Hol", "hol|holü|koridor|hall|hallway|corridor"),
    ("hall", "Antre", "antre|giriş holü|g holü|vestibül|foyer|entrance hall|entry|entrance lobby|ent lobby|lobby"),
    ("hall", "Servis girişi", "mud room|mudroom|servis girişi"),
    ("hall", "Sahanlık", "sahanlık|landing"),
    ("terrace", "Teras", "teras|terrace|veranda|porch|screen porch|open porch"),
    ("terrace", "Balkon", "balkon|balcony"),
    ("study", "Çalışma odası", "çalışma odası|çalışma|ofis|study room|study|office"),
    ("play", "Oyun odası", "oyun odası|oyun|playroom"),
    ("closet", "Giyinme odası", "giyinme odası|giyinme|dressing room|walk in closet"),
    ("closet", "Dolap", "dolap|closet|gardırop"),
    ("closet", "Kiler", "kiler|pantry"),
    ("other", "Garaj", "garage|garaj"),
    ("stairs", "Merdiven", "merdiven|staircase|stairs"),
)


def _tokens(text):
    plain = unicodedata.normalize("NFKD", text.lower().replace("ı", "i"))
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    # Hand lettering has a round R that is read as Q or 2, a wide M that falls apart and a
    # G that is read as Q: BED QOOM, DINING ROOIZI, LIVINQ 200M.
    plain = re.sub(r"\b(?:2[o0]{2}[mnu]|[rq][o0]{2}(?!f)[a-z0-9]{1,3})\b", "room", plain)
    plain = re.sub(r"(?<=[a-z]{3})q\b", "g", plain)
    plain = re.sub(r"\brm\b", "room", plain)
    # The same letters as digits or in pieces: LIVIN6, DIfllNG, 5UN.
    plain = re.sub(r"(?<=[a-z]{4})[36]\b", "g", plain)
    plain = re.sub(r"\b5(?=[a-z]{2})", "s", plain)
    plain = re.sub(r"(?<=[a-z])fll(?=[a-z])", "n", plain)
    # Soft scans often turn a small O into a zero (H0L, BANY0). Repair it
    # only inside words with real letters so plan codes like 1-06 stay numeric.
    if len(re.findall(r"[a-z]", plain)) >= 2:
        plain = re.sub(r"(?<=[a-z])0|0(?=[a-z])", "o", plain)
        # Capitals of hand lettering inside a word: KITCt-lEN, CL03Z7, PO2Ch, T22ACZ.
        plain = re.sub(r"(?<=[a-z]c)(?:t[-—]?[l1]|h[l1])", "h", plain)
        plain = re.sub(r"(?<=[a-z])3(?=[a-z])", "s", plain)
        plain = re.sub(r"(?<=[a-z]{4})7\b", "t", plain)
        plain = re.sub(r"(?<=[a-z])2{1,2}(?=[a-z]{2})", lambda two: "r" * len(two[0]), plain)
        plain = re.sub(r"(?<=[a-z]{5})z\b", "e", plain)
    return re.findall(r"[a-z]+", plain)


_ALIASES = {
    "".join(_tokens(alias)): (kind, name)
    for kind, name, aliases in _ROOM_LABELS
    for alias in aliases.split("|")
}


@dataclass(frozen=True)
class _Word:
    text: str
    x: float
    y: float
    w: float
    h: float
    confidence: float


@dataclass(frozen=True)
class _Label:
    kind: str
    name: str
    score: float
    x: float
    y: float


def _run(command, data=None):
    try:
        result = subprocess.run(
            command,
            input=data,
            capture_output=True,
            timeout=8,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode == 0:
            return result.stdout.decode("utf-8-sig", errors="replace")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""


_WINDOWS = os.name == "nt"
_POSIX_TESSERACT_DIRS = ("/opt/homebrew/bin", "/usr/local/bin", "/usr/bin")


@lru_cache(maxsize=1)
def _tesseract():
    executable = shutil.which("tesseract")
    if _WINDOWS and not executable:
        program_files = os.environ.get("ProgramFiles")
        if program_files:
            local = Path(program_files) / "Tesseract-OCR" / "tesseract.exe"
            if local.is_file():
                executable = str(local)
    if not _WINDOWS and not executable:
        # Homebrew (Apple Silicon, then Intel) and distribution packages, for a Studio
        # started from Finder or a desktop launcher with a short PATH.
        for folder in _POSIX_TESSERACT_DIRS:
            local = Path(folder) / "tesseract"
            if local.is_file() and os.access(local, os.X_OK):
                executable = str(local)
                break
    if not executable:
        return None
    languages = set(_run([executable, "--list-langs"]).splitlines())
    preferred = "+".join(lang for lang in ("tur", "eng") if lang in languages)
    if preferred:
        return executable, preferred
    return None


def tesseract_status():
    engine = _tesseract()
    return {
        "available": engine is not None,
        "turkish": engine is not None and "tur" in engine[1].split("+"),
    }


# Read-only: lists the OCR languages Windows has installed, recognizes nothing.
_WINDOWS_LANGUAGES = r"""
$ErrorActionPreference = 'Stop'
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
foreach ($language in [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages) {
    [Console]::WriteLine($language.LanguageTag)
}
"""


@lru_cache(maxsize=1)
def _windows_languages():
    """Tags of the built-in Windows reader's languages: () when there is no reader on
    this system, None when Windows could not be asked (the answer is unknown)."""
    powershell = shutil.which("powershell.exe") if _WINDOWS else None
    if not powershell:
        return ()
    script = base64.b64encode(_WINDOWS_LANGUAGES.encode("utf-16-le")).decode("ascii")
    try:
        result = subprocess.run(
            [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=8,
            check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode:
        return None
    text = result.stdout.decode("utf-8-sig", errors="replace")
    return tuple(line.strip() for line in text.splitlines() if line.strip())


def _turkish_tag(tag):
    tag = tag.lower()
    return tag == "tr" or tag.startswith("tr-")


def _choose_reader():
    """The one choice of room-name reader, used by _ocr_lines and by ocr_status.

    Returns (reader, turkish, tesseract): reader is "tesseract", "windows" or "none";
    turkish is None when Windows could not report its languages; tesseract is the
    (executable, languages) pair or None. The reader that can read Turkish wins:
    Tesseract with "tur", else the Windows reader when it lists "tr", else Tesseract
    with English only, else the Windows reader with its own languages. When Windows
    does not answer, Tesseract stays first, as before. Off Windows the language query
    never runs (_windows_languages returns () there).
    """
    tesseract = _tesseract()
    if tesseract and "tur" in tesseract[1].split("+"):
        return "tesseract", True, tesseract
    languages = _windows_languages()
    if languages and any(_turkish_tag(tag) for tag in languages):
        return "windows", True, tesseract
    if tesseract:
        return "tesseract", False, tesseract
    if languages is None:
        return "windows", None, None
    if languages:
        return "windows", False, None
    return "none", False, None


def _tesseract_reads():
    """True when Tesseract is the chosen reader (its tuned extra passes then run)."""
    return _choose_reader()[0] == "tesseract"


def ocr_status():
    """Which reader names the rooms of a drawing here, and whether it reads Turkish."""
    reader, turkish, _ = _choose_reader()
    return {"reader": reader, "turkish": turkish}


def _tsv_lines(tsv):
    lines = defaultdict(list)
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        text = row.get("text") or ""
        if row.get("level") != "5" or not text.strip():
            continue
        try:
            key = row["block_num"], row["par_num"], row["line_num"]
            values = tuple(float(row[k]) for k in ("left", "top", "width", "height", "conf"))
        except (KeyError, TypeError, ValueError):
            continue
        lines[key].append(_Word(text, *values))
    return list(lines.values())


_WINDOWS_OCR = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Foundation, ContentType=WindowsRuntime]
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Count -eq 1
} | Select-Object -First 1
function Await($operation, $resultType) {
    $task = $asTask.MakeGenericMethod($resultType).Invoke($null, @($operation))
    $task.GetAwaiter().GetResult()
}
$locale = [Windows.Globalization.Language]::new('tr')
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($locale)
if (!$engine) { $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages() }
if (!$engine) { exit 2 }
$memory = [System.IO.MemoryStream]::new([Convert]::FromBase64String([Console]::In.ReadToEnd()))
$stream = [System.IO.WindowsRuntimeStreamExtensions]::AsRandomAccessStream($memory)
$decoderType = [Windows.Graphics.Imaging.BitmapDecoder]
$decoder = Await ($decoderType::CreateAsync($stream)) $decoderType
$bitmap = Await ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$result = Await ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$rows = foreach ($line in $result.Lines) {
    [pscustomobject]@{words=@(foreach ($word in $line.Words) {
        $r = $word.BoundingRect
        [pscustomobject]@{text=$word.Text; x=$r.X; y=$r.Y; w=$r.Width; h=$r.Height}
    })}
}
[Console]::Write((ConvertTo-Json -InputObject @($rows) -Depth 6 -Compress))
"""


_WINDOWS_READS = ContextVar("windows_ocr_reads", default=None)


@contextmanager
def reuse_windows_ocr():
    """Keep recognized words only while trying different tracings of one drawing."""
    token = _WINDOWS_READS.set({})
    try:
        yield
    finally:
        _WINDOWS_READS.reset(token)


def _windows_lines(png):
    powershell = shutil.which("powershell.exe") if _WINDOWS else None
    if not powershell:
        return []
    reads = _WINDOWS_READS.get()
    if reads is not None:
        # Windows sees only the PNG, not its position on the sheet or Tesseract's psm.
        key = hashlib.sha256(png).digest()
        if key in reads:
            return [list(line) for line in reads[key]]
    script = base64.b64encode(_WINDOWS_OCR.encode("utf-16-le")).decode("ascii")
    result = _run(
        [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
        base64.b64encode(png),
    )
    if not result:  # A failed process can be retried. A successful "[]" is reusable.
        return []
    try:
        rows = json.loads(result)
        if not isinstance(rows, list) or any(not isinstance(row["words"], list) for row in rows):
            return []
        lines = [[_Word(**word, confidence=60) for word in row["words"]] for row in rows]
    except (json.JSONDecodeError, KeyError, TypeError):
        return []
    if reads is not None:
        reads[key] = tuple(tuple(line) for line in lines)
    return lines


def _ocr_lines(image, psm=11):
    encoded, data = cv2.imencode(".png", image)
    if not encoded:
        return []
    png = data.tobytes()
    reader, _, tesseract = _choose_reader()
    if reader == "windows":
        lines = _windows_lines(png)
        if lines or not tesseract:
            return lines
    if tesseract:
        exe, languages = tesseract
        result = _run(
            [exe, "stdin", "stdout", "-l", languages, "--dpi", "300", "--psm", str(psm), "tsv"],
            png,
        )
        if result:
            return _tsv_lines(result)
    return _windows_lines(png) if reader != "windows" else []


# Words that are close to an alias but name no room on their own. A lone
# "Suite" under "Owners'" must not be corrected to "ensuite" (a bath).
_NOT_ROOMS = frozenset({"suite"})


@lru_cache(maxsize=1024)
def _match(text):
    if text in _ALIASES:
        return *_ALIASES[text], 1.0
    if text in _NOT_ROOMS:
        return None
    # Small sans-serif 'n' often separates into two letters in raster exports.
    if len(text) >= 6 and "ri" in text and text.replace("ri", "n") in _ALIASES:
        return *_ALIASES[text.replace("ri", "n")], 0.9
    if len(text) < 4:
        return None
    near = []
    for alias, (kind, name) in _ALIASES.items():
        if len(alias) < 5 or abs(len(alias) - len(text)) > 2:
            continue
        ratio = SequenceMatcher(None, text, alias, autojunk=False).ratio()
        if ratio >= (0.82 if len(alias) < 6 else 0.8):
            near.append((ratio, kind, name))
    if near:
        best = max(near)
        if all(best[0] - ratio >= 0.04 or kind == best[1] for ratio, kind, _ in near):
            return best[1], best[2], best[0]
    return None


def _labels(lines, left, top, scale, strict=False):
    """Yield room labels; strict mode is used for cleaned tiles that OCR reads more eagerly."""
    for line in lines:
        # English OCR often reads a tiny C as E. Only accept this confusion
        # on isolated, high-confidence, numbered room tags.
        if (
            len(line) == 2
            and re.fullmatch(r"\d{1,3}", line[0].text)
            and line[0].confidence >= 55
            and line[1].text.lower() == "we"
            and line[1].confidence >= 90
        ):
            word = line[1]
            yield _Label(
                "bath",
                "WC",
                96,
                left + (word.x + word.w / 2) / scale,
                top + (word.y + word.h / 2) / scale,
            )
        tokens = [(token, word) for word in line for token in _tokens(word.text)]
        for index, (token, first) in enumerate(tokens):
            text = ""
            previous = first
            confidence = 0
            words = []
            for length, (tail, last) in enumerate(tokens[index : index + 4], 1):
                if last.x - previous.x - previous.w > 2 * max(last.h, previous.h):
                    break
                previous = last
                text += tail
                confidence += last.confidence
                if not words or words[-1] is not last:
                    words.append(last)
                match = _match(text)
                if not match:
                    continue
                kind, name, similarity = match
                certainty = confidence / length
                if strict:
                    threshold = 65 if len(text) <= 3 else 35 if similarity == 1 else 50
                else:
                    threshold = 48 if len(text) <= 3 else 16 if similarity == 1 else 22
                if certainty < threshold:
                    continue
                # A short tag read from a cleaned tile must be the whole word,
                # not a fragment of a longer letter run around hatch residue.
                if strict and len(text) <= 3:
                    if "".join(t for word in words for t in _tokens(word.text)) != text:
                        continue
                score = 100 * similarity + 0.18 * certainty + 0.75 * min(16, len(text))
                x = left + (first.x + last.x + last.w) / (2 * scale)
                y = top + (first.y + first.h / 2) / scale
                yield _Label(kind, name, score, x, y)


def _stacked(lines, left, top, scale):
    """Yield exact two-word titles printed on two centred lines ("Owners'" over "Suite").

    Only joins whose parts are not room words by themselves are accepted, so a
    title already read on one line is never duplicated or reinterpreted.
    """
    words = [word for line in lines for word in line if _tokens(word.text)]
    for upper in words:
        head = _tokens(upper.text)[-1]
        if head in _ALIASES:
            continue
        for lower in words:
            if lower is upper:
                continue
            tail = _tokens(lower.text)[0]
            height = max(upper.h, lower.h)
            gap = lower.y - upper.y - upper.h
            if (
                tail in _ALIASES
                or (head + tail) not in _ALIASES
                or not -0.2 * height <= gap <= 0.9 * height
                or min(upper.h, lower.h) < 0.6 * height
                or abs(upper.x + upper.w / 2 - lower.x - lower.w / 2) > 0.5 * max(upper.w, lower.w)
            ):
                continue
            certainty = (upper.confidence + lower.confidence) / 2
            if certainty < 35:
                continue
            kind, name = _ALIASES[head + tail]
            score = 100 + 0.18 * certainty + 0.75 * min(16, len(head + tail))
            x = left + (upper.x + upper.w / 2) / scale
            y = top + (upper.y + upper.h + lower.y) / (2 * scale)
            yield _Label(kind, name, score, x, y)


def _unline(image, ppm):
    ink = cv2.inRange(image, 0, 170)
    span = max(18, round(ppm * 0.4))
    horizontal = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((1, span), np.uint8))
    vertical = cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((span, 1), np.uint8))
    return cv2.inpaint(image, cv2.bitwise_or(horizontal, vertical), 2, cv2.INPAINT_TELEA)


def _scan(image, left, top, psm=11, zoom=None):
    scale = min(zoom or (5 if psm == 6 else 3), 2500 / max(image.shape))
    large = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    lines = _ocr_lines(large, psm)
    return [*_labels(lines, left, top, scale), *_stacked(lines, left, top, scale)]


def _inside(x, y, box):
    left, top, right, bottom = box
    return left < x < right and top < y < bottom


def _pick(labels):
    if not labels:
        return None
    best = max(labels, key=lambda label: label.score)
    rivals = [label for label in labels if best.score - label.score < 9]
    kinds = {label.kind for label in rivals}
    if kinds == {"living", "dining"}:  # DINING AND LIVING ROOM is a living room with a table
        return max((x for x in rivals if x.kind == "living"), key=lambda label: label.score)
    if len(kinds) > 1:
        return None
    if best.name in ("Banyo", "Yatak odası"):
        # A generic single word can score just above the full title on the same line.
        for label in labels:
            if (
                label.kind == best.kind
                and label.name.startswith("Ebeveyn ")
                and abs(label.y - best.y) <= 2
                and label.score >= best.score - 5
            ):
                return label
    return best


_SIZES = 0.67, 1.5  # a second and a third reading, as a share of the usual enlargement
CLOSET = 6.0  # largest closet, in square metres


def _corridor(room, floor):
    x, y, w, h = room["rect"]
    short, long = sorted((w, h))
    if not 0.8 <= short <= 1.7 or long < max(2.5, 2.2 * short):
        return False
    return _entrances(room, floor) >= 2


def _entrances(room, floor):
    """How many doors and passages lead into a room."""
    x, y, w, h = room["rect"]
    walls = floor.get("walls", [])
    doors = set()
    for opening in floor.get("openings", []):
        if opening["kind"] not in ("door", "passage"):
            continue
        a, b, c, d, thickness = walls[opening["wall"]]
        span = hypot(c - a, d - b)
        if not span:
            continue
        offset = opening["offset"] / span
        u, v = a + (c - a) * offset, b + (d - b) * offset
        tolerance = max(0.12, thickness / 2)
        if (
            y <= v <= y + h
            and min(abs(u - x), abs(u - x - w)) <= tolerance
            or x <= u <= x + w
            and min(abs(v - y), abs(v - y - h)) <= tolerance
        ):
            doors.add((round(u, 2), round(v, 2)))
    return len(doors)


def _crop_bounds(shape, box, left, top, ppm, minimum=20):
    """Return the wall-inset pixel bounds of a room inside the floor image."""
    x, y, right, bottom = box
    height, width = shape
    inset = max(2, round(ppm * 0.055))
    a, b = max(0, round(x - left) + inset), max(0, round(y - top) + inset)
    c, d = min(width, round(right - left) - inset), min(height, round(bottom - top) - inset)
    if min(c - a, d - b) < minimum:
        return None
    return a, b, c, d


# Room tiles are rendered at a common physical resolution so a label keeps
# roughly the same pixel height whether the scan was large or downscaled.
_TILE_PPM = 140
_TILE_ZOOM = 6.0
_TILE_SIDE = 1000
_SHEET_SIDE = 2200
_SHEET_GUTTER = 64
_SHEET_CALLS = 2


def _clean_tile(crop, scale, ppm):
    """Return a scale-normalized binary tile without hatching, or None if no text-like ink."""
    if crop.size == 0 or int(crop.max()) - int(crop.min()) < 48:
        return None
    unit = min(200, scale * ppm)
    size = (max(1, round(crop.shape[1] * scale)), max(1, round(crop.shape[0] * scale)))
    sample = cv2.resize(crop, size, interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)
    # Upscaling amplifies JPEG blocks and ringing; a light blur keeps strokes whole.
    sample = cv2.GaussianBlur(sample, (3, 3), 0)
    level = cv2.threshold(sample, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[0]
    ink = cv2.inRange(sample, 0, int(min(level, 200)))
    span = max(24, round(0.6 * unit))
    diagonal = max(17, round(0.71 * span))
    eye = np.eye(diagonal, dtype=np.uint8)
    pad = max(1, round(scale / 2))
    grow = np.ones((2 * pad + 1, 2 * pad + 1), np.uint8)

    def strokes(kernel):
        return cv2.dilate(cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel), grow)

    horizontal = strokes(np.ones((1, span), np.uint8))
    vertical = strokes(np.ones((span, 1), np.uint8))
    slanted = strokes(eye) | strokes(np.ascontiguousarray(np.fliplr(eye)))
    text = ink & ~(horizontal | vertical | slanted)
    # Restore letter strokes cut where they cross an axis-aligned hatch line,
    # but only on pixels that were inked in the source.
    bridge = 2 * pad + round(2 * scale) + 3
    for kernel, mask in (((bridge, 1), horizontal), ((1, bridge), vertical)):
        closed = cv2.morphologyEx(text, cv2.MORPH_CLOSE, np.ones(kernel, np.uint8))
        text |= closed & mask & ink
    count, labels, stats, _ = cv2.connectedComponentsWithStats(text, connectivity=8)
    width = stats[1:, cv2.CC_STAT_WIDTH]
    height = stats[1:, cv2.CC_STAT_HEIGHT]
    keep = (np.maximum(width, height) >= 0.045 * unit) & (height <= 0.6 * unit)
    keep &= width <= 2 * unit
    # Empty or hatch-only rooms never reach OCR, which avoids invented labels.
    if np.count_nonzero(keep & (height >= 0.06 * unit)) < 2:
        return None
    lut = np.zeros(count, np.uint8)
    lut[1:][keep] = 255
    return cv2.bitwise_not(lut[labels])


def _sheet_labels(lines, placed, left, top):
    """Map mosaic words to the single tile containing them; words across tiles are dropped."""
    found = defaultdict(list)
    for line in lines:
        groups = defaultdict(list)
        for word in line:
            for k, (*_, x, y, w, h) in enumerate(placed):
                if (
                    x - 2 <= word.x
                    and word.x + word.w <= x + w + 2
                    and y - 2 <= word.y
                    and word.y + word.h <= y + h + 2
                ):
                    groups[k].append(
                        _Word(word.text, word.x - x, word.y - y, word.w, word.h, word.confidence)
                    )
                    break
        for k, words in groups.items():
            room, a, b, scale = placed[k][:4]
            found[room].extend(_labels([words], left + a, top + b, scale, strict=True))
    return found


def _read_sheet(sheet, placed, left, top, found):
    width = max(p[4] + p[6] for p in placed) + _SHEET_GUTTER
    height = max(p[5] + p[7] for p in placed) + _SHEET_GUTTER
    lines = _ocr_lines(sheet[:height, :width], psm=11)
    for room, labels in _sheet_labels(lines, placed, left, top).items():
        found[room].extend(labels)


def _mosaic_labels(image, boxes, left, top, ppm):
    """Read many unread rooms as normalized tiles in at most _SHEET_CALLS OCR calls."""
    plans = []
    for room, box in boxes.items():
        bounds = _crop_bounds(image.shape, box, left, top, ppm, max(10, round(0.4 * ppm)))
        if bounds is None:
            continue
        a, b, c, d = bounds
        scale = min(_TILE_ZOOM, max(1.0, _TILE_PPM / ppm), _TILE_SIDE / max(c - a, d - b))
        if scale * ppm < 0.5 * _TILE_PPM:
            continue
        plans.append(((c - a) * (d - b) * scale * scale, room, bounds, scale))
    found = defaultdict(list)
    if not plans:
        return found
    # Smallest rooms first: they are the ones the per-room fallback skips.
    plans.sort(key=lambda plan: plan[:2])
    sheet = np.full((_SHEET_SIDE, _SHEET_SIDE), 255, np.uint8)
    placed, calls = [], 0
    x = y = _SHEET_GUTTER
    row = 0
    for _, room, (a, b, c, d), scale in plans:
        tile = _clean_tile(image[b:d, a:c], scale, ppm)
        if tile is None:
            continue
        h, w = tile.shape
        if x + w + _SHEET_GUTTER > _SHEET_SIDE:
            x, y, row = _SHEET_GUTTER, y + row + _SHEET_GUTTER, 0
        if y + h + _SHEET_GUTTER > _SHEET_SIDE:
            _read_sheet(sheet, placed, left, top, found)
            calls += 1
            placed = []
            if calls >= _SHEET_CALLS:
                break
            sheet[:] = 255
            x = y = _SHEET_GUTTER
            row = 0
        sheet[y : y + h, x : x + w] = tile
        placed.append((room, a, b, scale, x, y, w, h))
        x += w + _SHEET_GUTTER
        row = max(row, h)
    if placed:
        _read_sheet(sheet, placed, left, top, found)
    return found


def _room_crop(image, box, left, top, ppm):
    bounds = _crop_bounds(image.shape, box, left, top, ppm)
    if bounds is None:
        return []
    a, b, c, d = bounds
    crop = image[b:d, a:c]
    hits = _scan(_unline(crop, ppm), left + a, top + b, psm=6)
    if not hits and 23 <= ppm < 37 and min(crop.shape) >= 1.5 * ppm:
        sharp = cv2.addWeighted(crop, 2, cv2.GaussianBlur(crop, (3, 3), 0.78), -1, 0)
        scale = min(6, 1400 / max(crop.shape))
        enlarged = cv2.resize(sharp, None, fx=scale, fy=scale, interpolation=cv2.INTER_LANCZOS4)
        hits = list(_labels(_ocr_lines(enlarged), left + a, top + b, scale))
    if hits or min(crop.shape) > 3.5 * ppm:
        return hits
    # Small lettering can overlap tile strokes. Read the untouched crop at
    # a different size before giving up, especially for short room labels.
    hits = _scan(crop, left + a, top + b, psm=6, zoom=3)
    if hits or min(crop.shape) < 40 or max(crop.shape) > 3.4 * ppm:
        return hits
    return _scan(crop[2:-2, 2:-2], left + a + 2, top + b + 2, psm=6)


# Require a clear label (exact match with confidence, or a strong OCR correction).
_ZONE_SCORE = 102


def _open_zones(room, hits, ppm, x, y):
    """Zone a shared room from well separated labels. Do not add physical walls."""
    groups = defaultdict(list)
    for label in hits:
        if label.kind not in ("kitchen", "living", "dining"):
            return []
        groups[label.kind].append(label)
    if len(groups) < 2:
        return []
    anchors = []
    for labels in groups.values():
        best = max(labels, key=lambda label: label.score)
        if best.score < _ZONE_SCORE or any(hypot(t.x - best.x, t.y - best.y) > ppm for t in labels):
            return []
        anchors.append(((best.x - x) / ppm, (best.y - y) / ppm, best))

    def divide(rect, points):
        if len(points) == 1:
            label = points[0][2]
            return [dict(room, name=label.name, kind=label.kind, rect=rect)]
        # Split first along the cleanest gap between text rows or columns.
        choices = []
        for axis in (0, 1):
            ordered = sorted(points, key=lambda p: p[axis])
            for i in range(1, len(ordered)):
                a, b = ordered[i - 1][axis], ordered[i][axis]
                if b - a >= 1.8:
                    choices.append((b - a, axis, i, (a + b) / 2, ordered))
        for _, axis, i, cut, ordered in sorted(choices, reverse=True):
            first, second = list(rect), list(rect)
            first[axis + 2] = round(cut - rect[axis], 6)
            second[axis] = round(rect[axis] + first[axis + 2], 6)
            second[axis + 2] = round(rect[axis + 2] - first[axis + 2], 6)
            if min(*first[2:], *second[2:]) < 2.1:
                continue
            a = divide(first, ordered[:i])
            b = divide(second, ordered[i:])
            if a and b:
                return a + b
        return []

    return divide(room["rect"], anchors)


def _textured_hits(image, left, top, ppm):
    """Read small titles on wood or tile finishes in at most textured_rooms.CALLS OCR calls."""
    lines = textured_rooms.text_lines(image, ppm, _ocr_lines)
    hits = list(_labels(lines, left, top, 1, strict=True))
    for kind, name, confidence, x, y in textured_rooms.local_titles(lines):
        score = 100 + 0.18 * confidence + 0.75 * len(name)
        hits.append(_Label(kind, name, score, left + x, top + y))
    return hits


def _fill_textured(image, left, top, ppm, boxes, unknown, candidates):
    """Give rooms that every ordinary pass left without any title a textured reading.

    Rooms with any candidate, even contradictory ones (often two rooms merged
    by the tracer), are left untouched for review. Hits must fall inside the
    room and outside every other room rectangle, and must agree on one title;
    a contradictory textured reading changes nothing. Returns the filled indexes.
    """
    empty = [i for i in unknown if not candidates[i]]
    if not empty:
        return []
    hits = _textured_hits(image, left, top, ppm)
    filled = []
    for i in empty:
        local = [
            hit
            for hit in hits
            if _inside(hit.x, hit.y, boxes[i])
            and not any(_inside(hit.x, hit.y, box) for j, box in enumerate(boxes) if j != i)
        ]
        if local and _pick(local):
            candidates[i] = local
            filled.append(i)
    return filled


def _carve(rooms, floor, image, left, top, ppm, labels, boxes, unknown, candidates):
    """Apply cad_rooms.carve and rebuild boxes, unread indexes and room-local candidates.

    Unchanged rooms keep their candidates. New pieces take only hits inside
    them and outside every other room, so a carved title never leaks.
    Returns the inputs unchanged (plus an empty flag set) when nothing is carved.
    """
    pool = [*labels, *(hit for found in candidates.values() for hit in found)]
    reread = None
    if _tesseract_reads():

        def reread(box):
            return _room_crop(image, box, left, top, ppm)

    split = cad_rooms.carve(rooms, floor, image, left, top, pool, reread)
    if split is None:
        return rooms, boxes, unknown, candidates, set()
    x, y = floor["source_box"][:2]
    rooms = split.rooms
    old, boxes = boxes, [
        (x + a * ppm, y + b * ppm, x + (a + c) * ppm, y + (b + d) * ppm)
        for a, b, c, d in (room["rect"] for room in rooms)
    ]
    fresh = [*pool, *split.hits]
    cells = [
        box
        for box, origin, parent in zip(boxes, split.origin, split.parent)
        if origin is None and parent is None
    ]
    known = set(unknown)
    unknown, rebuilt = [], {}
    for i, room in enumerate(rooms):
        j, host = split.origin[i], split.parent[i]
        if j is not None:
            if j in known:
                unknown.append(i)
                rebuilt[i] = candidates[j]
            continue
        if not cad_rooms.unknown(room):
            continue
        unknown.append(i)
        if host is not None:
            # Remainder pieces stay one zoned room: they share the evidence left
            # in their source room, so no piece is titled by how it was cut.
            rebuilt[i] = [
                hit
                for hit in fresh
                if _inside(hit.x, hit.y, old[host])
                and not any(_inside(hit.x, hit.y, cell) for cell in cells)
            ]
        else:
            rebuilt[i] = [
                hit
                for hit in fresh
                if _inside(hit.x, hit.y, boxes[i])
                and not any(_inside(hit.x, hit.y, box) for k, box in enumerate(boxes) if k != i)
            ]
    return rooms, boxes, unknown, rebuilt, split.flagged


def read_rooms(gray, floor, index, *, open_plan=False, textured=False):
    """Return cloned rooms labeled exclusively within this floor's source pixels."""
    painted = textured
    rooms = [dict(room, rect=list(room["rect"])) for room in floor["rooms"]]
    unknown = [
        i
        for i, room in enumerate(rooms)
        if room["kind"] == "other" and re.fullmatch(r"Oda \d+", room["name"])
    ]
    if not unknown:
        return rooms
    if "source_box" not in floor or not floor.get("px_per_m"):
        return rooms
    x, y, w, h = floor["source_box"]
    ppm = floor["px_per_m"]
    boxes = [
        (x + a * ppm, y + b * ppm, x + (a + c) * ppm, y + (b + d) * ppm)
        for a, b, c, d in (room["rect"] for room in rooms)
    ]
    left, top = max(0, int(x)), max(0, int(y))
    right, bottom = min(gray.shape[1], round(x + w)), min(gray.shape[0], round(y + h))
    if left >= right or top >= bottom:
        return rooms
    image = gray[top:bottom, left:right]
    if np.median(image) < 128:
        image = 255 - image
    clean = _unline(image, ppm)
    labels = _scan(image, left, top)
    labels.extend(_scan(clean, left, top))
    if 23 <= ppm < 32 and _tesseract_reads():
        scale = min(4.3, 2900 / max(image.shape))
        sharp = cv2.addWeighted(image, 2, cv2.GaussianBlur(image, (3, 3), 0.78), -1, 0)
        enlarged = cv2.resize(sharp, None, fx=scale, fy=scale, interpolation=cv2.INTER_LANCZOS4)
        labels.extend(_labels(_ocr_lines(enlarged), left, top, scale))
    if textured and _tesseract_reads() and np.mean((image > 140) & (image < 243)) > 0.35:
        # Remove variations in wood and tile backgrounds before reading dark type.
        size = round(0.155 * ppm) | 1
        pen = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
        text = 255 - cv2.convertScaleAbs(
            cv2.morphologyEx(image, cv2.MORPH_BLACKHAT, pen), alpha=1.9
        )
        labels.extend(_scan(text, left, top))
    else:
        textured = False
    protected = [box for i, box in enumerate(boxes) if i not in unknown]
    candidates = {
        i: [
            label
            for label in labels
            if _inside(label.x, label.y, boxes[i])
            and not any(_inside(label.x, label.y, box) for box in protected)
        ]
        for i in unknown
    }
    if not _tesseract_reads():
        # The Windows reader misses other words at every size, so a room that is still
        # unread is looked up at two more. A title that was read is never questioned.
        usual = min(3, 2500 / max(image.shape))
        for zoom in dict.fromkeys(min(usual * size, 2500 / max(image.shape)) for size in _SIZES):
            if zoom == usual:
                continue
            unread = [i for i in unknown if not candidates[i]]
            hits = _scan(image, left, top, zoom=zoom) if unread else []
            for i in unread:
                candidates[i] = [
                    hit
                    for hit in hits
                    if _inside(hit.x, hit.y, boxes[i])
                    and not any(_inside(hit.x, hit.y, box) for box in protected)
                ]
    if _tesseract_reads():
        # Downscaled or recompressed scans lose small labels on the whole
        # floor. Re-read unread rooms as normalized, cleaned tiles batched in
        # one or two OCR calls. A tile hit must not also fall inside any other
        # room rectangle, so overlapping boxes cannot leak a neighbor's label.
        # Preserve the more specific original crop (e.g. an en suite vs
        # generic "bath") when a partial title survives the cleanup.
        unread = [i for i in unknown if not candidates[i]]
        largest = sorted(
            unread, key=lambda i: rooms[i]["rect"][2] * rooms[i]["rect"][3], reverse=True
        )
        for i in largest[:8]:
            candidates[i] = [
                label
                for label in _room_crop(image, boxes[i], left, top, ppm)
                if not any(_inside(label.x, label.y, box) for box in protected)
            ]
            if textured and not candidates[i]:
                u, v, r, t = boxes[i]
                a, b = max(0, round(u - left)), max(0, round(v - top))
                crop = image[b : round(t - top), a : round(r - left)]
                if min(crop.shape) >= 1.2 * ppm:
                    size = round(0.225 * ppm) | 1
                    pen = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (size, size))
                    cleaned = 255 - cv2.convertScaleAbs(
                        cv2.morphologyEx(crop, cv2.MORPH_BLACKHAT, pen), alpha=1.9
                    )
                    hits = _scan(cleaned, left + a, top + b) or _scan(
                        crop, left + a, top + b, psm=6, zoom=3
                    )
                    candidates[i] = [
                        hit
                        for hit in hits
                        if _inside(hit.x, hit.y, boxes[i])
                        and not any(_inside(hit.x, hit.y, box) for box in protected)
                    ]
        remaining = {i: boxes[i] for i in unread if not candidates[i]}
        for i, hits in _mosaic_labels(image, remaining, left, top, ppm).items():
            candidates[i] = [
                label
                for label in hits
                if _inside(label.x, label.y, boxes[i])
                and not any(_inside(label.x, label.y, box) for j, box in enumerate(boxes) if j != i)
            ]
        if painted and textured_rooms.applies(image):
            # Low-resolution rendered sale drawings print 4-8 px titles over
            # wood and tile. One bounded, scale-normalized row reading fills
            # only rooms that are still entirely unread.
            _fill_textured(image, left, top, ppm, boxes, unknown, candidates)
    flagged = set()
    if not painted and not floor.get("parapets"):
        # Ink plans: split titled rooms closed off by partial partitions
        # (painted/textured sheets hide wall ink and are left as read; floors
        # with traced parapets are already partitioned by terrace detail).
        rooms, boxes, unknown, candidates, flagged = _carve(
            rooms, floor, image, left, top, ppm, labels, boxes, unknown, candidates
        )
    for i in unknown:
        # The title of a closet whose front was not traced says nothing about its room.
        if rooms[i]["rect"][2] * rooms[i]["rect"][3] > CLOSET:
            candidates[i] = [hit for hit in candidates[i] if hit.name != "Dolap"]
    identified = {i: _pick(candidates[i]) for i in unknown}
    zones = {}
    if open_plan:
        for i in unknown:
            # Zone only from titles inside this piece (carved remainders share evidence).
            local = [hit for hit in candidates[i] if _inside(hit.x, hit.y, boxes[i])]
            parts = _open_zones(rooms[i], local, ppm, x, y)
            if (
                parts
                and len(rooms) + sum(len(p) - 1 for p in zones.values()) + len(parts) - 1 <= 300
            ):
                zones[i] = parts
    by_name = defaultdict(list)
    for i in unknown:
        hits = [identified[i]] if identified[i] else candidates[i]
        by_name[rooms[i]["name"]].extend(hits)
    for i in unknown:
        room = rooms[i]
        label = identified[i]
        if label is None and not candidates[i]:
            siblings = by_name[room["name"]]
            if room["rect"][2] * room["rect"][3] > CLOSET:
                # Nor does the title of a closet that opens onto the room.
                siblings = [hit for hit in siblings if hit.name != "Dolap"]
            if len({(hit.kind, hit.name) for hit in siblings}) == 1:
                label = siblings[0]
                if label.kind != "hall" and (
                    _corridor(room, floor)
                    or label.kind == "stairs"
                    and _entrances(room, floor) >= 2
                ):
                    # A room open to the hall lends it no name: the other rooms open onto it.
                    room.update(kind="hall", name="Hol")
                    continue
        if label:
            room.update(kind=label.kind, name=label.name)
        elif not candidates[i] and i not in flagged and _corridor(room, floor):
            # A flagged room still holds an enclosed, untitled cell: leave it for review.
            room.update(kind="hall", name="Koridor")
    result = [part for i, room in enumerate(rooms) for part in zones.get(i, [room])]
    if textured:
        # Wood or tile backgrounds hide wall ink; keep the fragments as read.
        return result
    # Stepped oblique floors: give confident titles a usable zone (no-op otherwise).
    hits = [*labels, *(hit for found in candidates.values() for hit in found)]
    return angled_rooms.refit(result, floor, image, left, top, hits)


# What a kitchen has written on its floor when its own title cannot be read.
_COOKING = "range", "stove", "refrigerator", "buzdolabi", "ocak"


def _cooks(image, ppm):
    """Whether the name of a cooker or refrigerator is written in this piece of a plan."""
    words = []
    for size in (110, 150):  # each size misses other words
        zoom = min(size / ppm, 2500 / max(image.shape))
        how = cv2.INTER_CUBIC if zoom > 1 else cv2.INTER_AREA
        lines = _ocr_lines(cv2.resize(image, None, fx=zoom, fy=zoom, interpolation=how))
        words += [token for line in lines for word in line for token in _tokens(word.text)]
    return any(
        word == name
        or len(word) >= 5 <= len(name)
        and SequenceMatcher(None, word, name, autojunk=False).ratio() > 0.82
        for word in words
        for name in _COOKING
    )


def name_kitchen(image, floor, scale=1.0):
    """Name the kitchen of a finished plan by its cooker when its title could not be read.

    ``image`` is grey with dark ink, ``scale`` times the size of the drawing the plan is from.
    """
    rooms = floor["rooms"]
    x, y = (value * scale for value in floor["source_box"][:2])
    ppm = floor["px_per_m"] * scale
    found = set()
    for room in rooms:
        left, top, width, height = room["rect"]
        if room["kind"] != "other" or not CLOSET < width * height <= 25:
            continue
        a, b = max(0, round(x + left * ppm)), max(0, round(y + top * ppm))
        crop = image[b : round(y + (top + height) * ppm), a : round(x + (left + width) * ppm)]
        if crop.size and _cooks(crop, ppm):
            found.add(room["name"])
    if len(found) == 1:
        for room in rooms:
            if room["name"] in found:
                room.update(kind="kitchen", name="Mutfak")
