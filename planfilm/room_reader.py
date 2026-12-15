"""Recognize printed room labels in a local plan using their sheet coordinates."""

import base64
import csv
import io
import json
import os
import re
import shutil
import subprocess
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from functools import lru_cache
from math import hypot
from pathlib import Path

import cv2
import numpy as np

_ROOM_LABELS = (
    ("living", "Salon", "salon|oturma odası|oturma alanı|living room|lounge"),
    ("dining", "Yemek odası", "yemek odası|yemek alanı|dining room|dining"),
    ("kitchen", "Mutfak", "mutfak|açık mutfak|kitchen"),
    ("bedroom", "Yatak odası", "yatak odası|yatak|bedroom"),
    ("bedroom", "Ebeveyn yatak odası", "ebeveyn yatak odası|master bedroom"),
    ("bedroom", "Çocuk odası", "çocuk odası|çocuk|genç odası|kids room"),
    ("bath", "Banyo", "banyo|bathroom|bath"),
    ("bath", "Ebeveyn banyosu", "ebeveyn banyo|ebeveyn banyosu|ensuite"),
    ("bath", "WC", "wc|w c|tuvalet|lavabo|toilet"),
    ("hall", "Hol", "hol|koridor|hall|hallway|corridor"),
    ("hall", "Antre", "antre|giriş holü|vestibül|foyer|entrance hall"),
    ("hall", "Sahanlık", "sahanlık|landing"),
    ("terrace", "Teras", "teras|terrace|veranda"),
    ("terrace", "Balkon", "balkon|balcony"),
    ("study", "Çalışma odası", "çalışma odası|çalışma|ofis|study room|study|office"),
    ("play", "Oyun odası", "oyun odası|oyun|playroom"),
    ("closet", "Giyinme odası", "giyinme odası|giyinme|dressing room|walk in closet"),
    ("closet", "Dolap", "dolap|closet|gardırop"),
    ("closet", "Kiler", "kiler|pantry"),
    ("stairs", "Merdiven", "merdiven|staircase|stairs"),
)


def _tokens(text):
    plain = unicodedata.normalize("NFKD", text.lower().replace("ı", "i"))
    return re.findall(r"[a-z]+", "".join(c for c in plain if not unicodedata.combining(c)))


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


@lru_cache(maxsize=1)
def _tesseract():
    executable = shutil.which("tesseract")
    if os.name == "nt" and not executable:
        program_files = os.environ.get("ProgramFiles")
        if program_files:
            local = Path(program_files) / "Tesseract-OCR" / "tesseract.exe"
            if local.is_file():
                executable = str(local)
    if not executable:
        return None
    languages = set(_run([executable, "--list-langs"]).splitlines())
    preferred = "+".join(lang for lang in ("tur", "eng") if lang in languages)
    if preferred:
        return executable, preferred
    return None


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


def _windows_lines(png):
    powershell = shutil.which("powershell.exe") if os.name == "nt" else None
    if not powershell:
        return []
    script = base64.b64encode(_WINDOWS_OCR.encode("utf-16-le")).decode("ascii")
    result = _run(
        [powershell, "-NoProfile", "-NonInteractive", "-EncodedCommand", script],
        base64.b64encode(png),
    )
    try:
        rows = json.loads(result) if result else []
    except json.JSONDecodeError:
        return []
    return [[_Word(**word, confidence=60) for word in row["words"]] for row in rows]


def _ocr_lines(image, psm=11):
    encoded, data = cv2.imencode(".png", image)
    if not encoded:
        return []
    png = data.tobytes()
    tesseract = _tesseract()
    if tesseract:
        exe, languages = tesseract
        result = _run(
            [exe, "stdin", "stdout", "-l", languages, "--dpi", "300", "--psm", str(psm), "tsv"],
            png,
        )
        if result:
            return _tsv_lines(result)
    return _windows_lines(png)


@lru_cache(maxsize=1024)
def _match(text):
    if text in _ALIASES:
        return *_ALIASES[text], 1.0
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


def _labels(lines, left, top, scale):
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
            for length, (tail, last) in enumerate(tokens[index : index + 4], 1):
                if last.x - previous.x - previous.w > 2 * max(last.h, previous.h):
                    break
                previous = last
                text += tail
                confidence += last.confidence
                match = _match(text)
                if not match:
                    continue
                kind, name, similarity = match
                certainty = confidence / length
                threshold = 48 if len(text) <= 3 else 16 if similarity == 1 else 22
                if certainty < threshold:
                    continue
                score = 100 * similarity + 0.18 * certainty + 0.75 * min(16, len(text))
                x = left + (first.x + last.x + last.w) / (2 * scale)
                y = top + (first.y + first.h / 2) / scale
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
    return list(_labels(_ocr_lines(large, psm), left, top, scale))


def _inside(x, y, box):
    left, top, right, bottom = box
    return left < x < right and top < y < bottom


def _pick(labels):
    if not labels:
        return None
    best = max(labels, key=lambda label: label.score)
    if any(label.kind != best.kind and best.score - label.score < 9 for label in labels):
        return None
    return best


def _corridor(room, floor):
    x, y, w, h = room["rect"]
    short, long = sorted((w, h))
    if not 0.8 <= short <= 1.7 or long < max(2.5, 2.2 * short):
        return False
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
    return len(doors) >= 2


def _room_crop(image, box, left, top, ppm):
    x, y, right, bottom = box
    height, width = image.shape
    inset = max(2, round(ppm * 0.055))
    a, b = max(0, round(x - left) + inset), max(0, round(y - top) + inset)
    c, d = min(width, round(right - left) - inset), min(height, round(bottom - top) - inset)
    if min(c - a, d - b) < 20:
        return []
    crop = image[b:d, a:c]
    hits = _scan(_unline(crop, ppm), left + a, top + b, psm=6)
    if hits or min(crop.shape) > 3.5 * ppm:
        return hits
    # Small lettering can overlap tile strokes. Read the untouched crop at
    # a different size before giving up, especially for short room labels.
    hits = _scan(crop, left + a, top + b, psm=6, zoom=3)
    if hits or min(crop.shape) < 40 or max(crop.shape) > 3.4 * ppm:
        return hits
    return _scan(crop[2:-2, 2:-2], left + a + 2, top + b + 2, psm=6)


def read_rooms(gray, floor, index):
    """Return cloned rooms labeled exclusively within this floor's source pixels."""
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
    if _tesseract():
        # A dense annotation can defeat whole-floor segmentation. Limit the
        # second pass to the largest unread rectangles to bound OCR work.
        unread = (i for i in unknown if not candidates[i])
        largest = sorted(
            unread, key=lambda i: rooms[i]["rect"][2] * rooms[i]["rect"][3], reverse=True
        )
        for i in largest[:8]:
            candidates[i] = [
                label
                for label in _room_crop(image, boxes[i], left, top, ppm)
                if not any(_inside(label.x, label.y, box) for box in protected)
            ]
    identified = {i: _pick(candidates[i]) for i in unknown}
    by_name = defaultdict(list)
    for i in unknown:
        hits = [identified[i]] if identified[i] else candidates[i]
        by_name[rooms[i]["name"]].extend(hits)
    for i in unknown:
        room = rooms[i]
        label = identified[i]
        if label is None and not candidates[i]:
            siblings = by_name[room["name"]]
            if len({(hit.kind, hit.name) for hit in siblings}) == 1:
                label = siblings[0]
        if label:
            room.update(kind=label.kind, name=label.name)
        elif not candidates[i] and _corridor(room, floor):
            room.update(kind="hall", name="Koridor")
    return rooms
