"""Music of a film style, played from the cut list. Written and synthesised here.

Nothing is sampled or downloaded: nylon guitar, felt piano, strings, bass and light
percussion are computed with numpy, so the music carries no third-party licence. The bar
length is fitted so the full band enters exactly on the first view of the finished house.
"""

import wave
import zlib

import numpy as np

RATE = 48000
BAR = 2.5  # seconds; fitted to the cut by up to about a tenth
NOTES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# Guitar strings low to high, strings section and bass of each chord.
CHORDS = {
    "D": ("D3 A3 D4 E4 F#4 A4", "D3 A3 F#4 A4", "D2"),
    "D/F#": ("F#2 D3 A3 D4 F#4 A4", "F#3 A3 D4 A4", "F#2"),
    "Gmaj7": ("G2 D3 B3 D4 F#4 B4", "G2 D3 B3 F#4", "G1"),
    "G": ("G2 D3 G3 B3 D4 G4", "G2 D3 B3 G4", "G1"),
    "Asus": ("A2 E3 A3 D4 E4 G4", "A2 E3 D4 E4", "A1"),
    "A": ("A2 E3 A3 C#4 E4 A4", "A2 E3 C#4 E4", "A1"),
    "A/C#": ("C#3 E3 A3 C#4 E4 A4", "C#3 A3 E4 A4", "C#2"),
    "Bm7": ("B2 F#3 A3 D4 F#4 A4", "B2 F#3 D4 F#4", "B1"),
    "Em7": ("E2 B2 G3 D4 E4 B4", "E3 B3 D4 G4", "E2"),
    "F#m7": ("F#2 C#3 A3 C#4 E4 A4", "F#3 C#4 E4 A4", "F#2"),
    "Gm6": ("G2 D3 Bb3 D4 E4 Bb4", "G2 D3 Bb3 E4", "G1"),
}
# (chord, melody as (note, beats)) of the bars of each part, repeated when it runs on.
PARTS = {
    "paper": [("D", [(None, 2), ("A5", 1), ("F#5", 1)]), ("D/F#", [("E5", 1.5), ("D5", 2.5)])],
    "build": [
        ("Gmaj7", [("F#5", 0.5), ("B5", 1), ("A5", 0.5), ("F#5", 1), ("E5", 1)]),
        ("D/F#", [("D5", 1.5), ("E5", 0.5), ("F#5", 2)]),
        ("Bm7", [("F#5", 0.5), ("A5", 1), ("B5", 0.5), ("A5", 1), ("F#5", 1)]),
        ("A", [("E5", 1), ("F#5", 1), ("A5", 1), ("C#6", 1)]),
    ],
    "lift": [("Asus", [("E5", 0.5), ("G5", 0.5), ("A5", 0.5), ("D6", 0.5), ("E6", 1.2)])],
    "house": [
        ("D", [("F#5", 1), ("A5", 0.5), ("D6", 1.5), ("C#6", 0.5), ("B5", 0.5)]),
        ("A/C#", [("A5", 1.5), ("E5", 0.5), ("F#5", 1), ("G5", 0.5), ("A5", 0.5)]),
    ],
    "rooms": [
        ("Bm7", [("F#5", 1), ("D5", 0.5), ("F#5", 0.5), ("B5", 1.5), ("A5", 0.5)]),
        ("G", [("G5", 1), ("F#5", 0.5), ("E5", 0.5), ("D5", 1), ("E5", 1)]),
        ("D", [("F#5", 1.5), ("E5", 0.5), ("D5", 1), ("A4", 1)]),
        ("A/C#", [("E5", 1.5), ("F#5", 0.5), ("E5", 1), ("C#5", 1)]),
        ("Bm7", [("D5", 1.5), ("E5", 0.5), ("F#5", 1), ("B5", 1)]),
        ("Gmaj7", [("A5", 1.5), ("G5", 0.5), ("F#5", 1), ("E5", 1)]),
        ("Em7", [("G5", 1.5), ("F#5", 0.5), ("E5", 1), ("B4", 1)]),
        ("F#m7", [("A5", 1.5), ("F#5", 0.5), ("E5", 1), ("C#5", 1)]),
    ],
    "evening": [("Gmaj7", [("B5", 2), ("A5", 1), ("F#5", 1)]), ("Gm6", [("Bb5", 2), ("A5", 1), ("E5", 1)])],
    "end": [("D", [])],
}


def pitch(note):
    step = NOTES[note[0]] + (1 if "#" in note else -1 if "b" in note[1:] else 0)
    return 440.0 * 2 ** ((step + 12 * (int(note[-1]) + 1) - 69) / 12)


def _source(*key):
    """The same noise for the same sound on every run."""
    return np.random.default_rng(zlib.crc32(repr(key).encode()))


def _band(x, low=None, high=None, peaks=()):
    """Filter in the frequency domain: soft low and high edges, (centre, width, dB) peaks."""
    size = 1 << int(np.ceil(np.log2(len(x) + 4096)))
    f = np.fft.rfftfreq(size, 1 / RATE)
    gain = np.ones_like(f)
    if low:
        gain /= np.sqrt(1 + (low / np.maximum(f, 1e-3)) ** 4)
    if high:
        gain /= np.sqrt(1 + (f / high) ** 4)
    for centre, width, level in peaks:
        gain *= 10 ** (level * np.exp(-0.5 * ((f - centre) / width) ** 2) / 20)
    if x.ndim == 2:
        gain = gain[:, None]
    return np.fft.irfft(np.fft.rfft(x, size, axis=0) * gain, size, axis=0)[: len(x)]


def _fade(x, seconds):
    n = int(seconds * RATE)
    ramp = np.linspace(1, 0, n) ** 2
    x[-n:] *= ramp[:, None] if x.ndim == 2 else ramp


def guitar(note, seconds=2.4):
    rng = _source("guitar", note)
    f0, t = pitch(note), np.arange(int(seconds * RATE)) / RATE
    x = np.zeros(len(t))
    pluck = 0.17 + 0.05 * rng.random()
    sustain = 1.9 * (196 / f0) ** 0.38
    for k in range(1, int(min(34, 9500 / f0)) + 1):
        f = f0 * k * np.sqrt(1 + 5.5e-5 * k * k)
        a = abs(np.sin(np.pi * k * pluck)) / k**0.92 * np.exp(-((f / 4700) ** 1.25))
        a *= 1 + 0.18 * rng.standard_normal()
        tau = sustain / (1 + (f / 1500) ** 1.15)
        phase = rng.uniform(0, 6.28)
        x += a * (0.72 * np.exp(-t / (tau * 0.55)) + 0.45 * np.exp(-t / (tau * 1.7))) * np.sin(2 * np.pi * f * t + phase)
    x *= np.minimum(1, t / 0.0022) ** 0.8
    x = _band(x, peaks=[(104, 16, 4.5), (208, 26, 4.0), (415, 60, 2.0), (900, 260, -2.0), (2600, 700, 1.5)])
    _fade(x, 0.08)
    return x / np.abs(x).max()


def piano(note, seconds=2.6):
    rng = _source("piano", note)
    f0, t = pitch(note), np.arange(int(seconds * RATE)) / RATE
    x = np.zeros((len(t), 2))
    sustain = 2.6 * (262 / f0) ** 0.55
    for k in range(1, int(min(26, 8000 / f0)) + 1):
        f = f0 * k * np.sqrt(1 + 3.2e-4 * k * k)
        a = np.exp(-((f / 2300) ** 0.95)) / k**0.35 * (1 - 0.75 * abs(np.cos(np.pi * k / 7.3)) ** 6)
        tau = sustain / (1 + f / 1900)
        for detune, level, pan in ((-0.00033, 0.42, 0.32), (0.0, 0.5, 0.5), (0.00041, 0.42, 0.68)):
            tone = a * level * (0.65 * np.exp(-t / (tau * 0.4)) + 0.35 * np.exp(-t / (tau * 1.5)))
            tone *= np.sin(2 * np.pi * f * (1 + detune) * t + rng.uniform(0, 0.8))
            x += tone[:, None] * np.sqrt([1 - pan, pan])
    x *= (np.minimum(1, t / 0.006) ** 1.2)[:, None]
    _fade(x, 0.25)
    return x / np.abs(x).max()


def strings(notes, seconds, attack, bright, release=1.0):
    rng = _source("strings", notes, bright)
    t = np.arange(int((seconds + release) * RATE)) / RATE
    x = np.zeros((len(t), 2))
    for note in notes.split():
        f0 = pitch(note)
        for _ in range(4):
            wobble = 0.0032 * np.sin(2 * np.pi * (4.7 + 0.5 * rng.random()) * t + rng.uniform(0, 6.28))
            f = f0 * 2 ** (rng.normal(0, 5.5) / 1200) * (1 + wobble * np.minimum(1, t / 0.8))
            phase = 2 * np.pi * np.cumsum(f) / RATE + rng.uniform(0, 6.28)
            tone = sum(
                np.sin(k * phase) / k * np.exp(-((k * f0 / bright) ** 1.1))
                for k in range(1, int(min(14, 5200 / f0)) + 1)
            )
            pan = rng.uniform(0.12, 0.88)
            x += tone[:, None] * np.sqrt([1 - pan, pan])
    shape = np.minimum(1, t / attack) ** 1.5
    shape *= np.where(t > seconds, np.maximum(0, 1 - (t - seconds) / release) ** 1.6, 1)
    x = _band(x * shape[:, None], 140, 4200)
    return x / np.abs(x).max()


def bass(note, seconds, up=0):
    f0, t = pitch(note) * 2 ** (up / 12), np.arange(int((seconds + 0.12) * RATE)) / RATE
    x = sum(
        a * np.exp(-t / (1.15 / (1 + 0.55 * (k - 1)))) * np.sin(2 * np.pi * f0 * k * t + 0.4 * k)
        for k, a in ((1, 1.0), (2, 0.55), (3, 0.26), (4, 0.12))
    )
    x *= np.minimum(1, t / 0.006) * np.where(t > seconds, np.maximum(0, 1 - (t - seconds) / 0.12), 1)
    return np.tanh(x * 0.9)


def _drums():
    rng = _source("drums")

    def noise(seconds):
        return rng.standard_normal(int(seconds * RATE)), np.arange(int(seconds * RATE)) / RATE

    n, t = noise(0.42)
    kick = np.sin(2 * np.pi * np.cumsum(46 + 78 * np.exp(-t / 0.028)) / RATE) * np.exp(-t / 0.13)
    kick = np.tanh((kick + _band(n * np.exp(-t / 0.004), 800, 4000) * 0.25) * 1.3)
    n, t = noise(0.13)
    shaker = _band(n * np.minimum(1, t / 0.012) * np.exp(-np.maximum(0, t - 0.012) / 0.055), 5200, 13500)
    n, t = noise(0.22)
    snap = _band(n * np.exp(-t / 0.016), 850, 6500, [(1550, 330, 8), (2900, 500, 4)])
    woods = []
    for f in (610, 760, 930):  # knocks on wood for the building part
        n, t = noise(0.16)
        body = np.sin(2 * np.pi * f * t) * np.exp(-t / 0.016) + 0.5 * np.sin(2 * np.pi * f * 2.6 * t) * np.exp(-t / 0.007)
        woods.append(body + 0.3 * _band(n * np.exp(-t / 0.004), 500, 5000))
    n, t = noise(1.6)
    drum = sum(
        a * np.exp(-t / (0.7 * b)) * np.sin(2 * np.pi * 73.4 * r * t)
        for r, a, b in ((1, 1, 1), (1.5, 0.5, 0.6), (1.98, 0.3, 0.45))
    )
    drum = np.tanh(drum + _band(n * np.exp(-t / 0.012), 90, 900) * 0.7)
    n, t = noise(2.6)
    cymbal = _band(n, 3800, 14000) * np.exp(-t / 0.75)
    level = lambda x: x / np.abs(x).max()  # noqa: E731
    return dict(kick=kick, shaker=level(shaker), snap=level(snap), woods=[level(w) for w in woods],
                drum=drum, cymbal=level(cymbal))


class _Track:
    def __init__(self, seconds):
        self.y = np.zeros((int(seconds * RATE), 2))

    def put(self, x, at, level=1.0, pan=0.5):
        i = max(0, int(round(at * RATE)))
        n = min(len(x), len(self.y) - i)
        if n <= 0:
            return
        x = x[:n] * level
        if x.ndim == 1:
            x = x[:, None] * np.sqrt([1 - pan, pan]) * 1.414
        self.y[i : i + n] += x


def _hall(seconds):
    rng = _source("hall", seconds)
    t = np.arange(int(seconds * 1.25 * RATE)) / RATE
    x = np.zeros((len(t), 2))
    for c in range(2):
        n = rng.standard_normal(len(t))
        x[:, c] = _band(n, 150, 900) * np.exp(-6.6 * t / seconds) + _band(n, 900, 3700) * np.exp(-8 * t / seconds)
    x *= np.minimum(1, t / 0.03)[:, None]
    return x / np.sqrt((x**2).sum())


def _echo(x, hall):
    size = 1 << int(np.ceil(np.log2(len(x) + len(hall))))
    return np.fft.irfft(np.fft.rfft(x, size, axis=0) * np.fft.rfft(hall, size, axis=0), size, axis=0)[: len(x)]


def plan_bars(total, reveal, closing, paper):
    """(bar seconds, part name of every bar). Times in seconds; ``reveal`` is the first
    view of the finished house and falls on a bar line."""
    before = max(3, round(reveal / BAR))
    bar = reveal / before
    count = max(before + 4, int(np.ceil(total / bar)))
    intro = max(1, min(before - 2, round(paper / bar)))
    end = count - max(1, min(2, round(4.0 / bar)))  # the last chord rings out
    evening = max(before + 2, min(end, round(closing / bar)))
    names = []
    for i in range(count):
        names.append(
            "paper" if i < intro
            else "lift" if i == before - 1
            else "build" if i < before
            else "house" if i < before + 2
            else "end" if i >= end
            else "evening" if i >= evening
            else "rooms"
        )
    return bar, names


def compose(total, reveal, closing, paper):
    """Stereo music of ``total`` seconds as a float array."""
    bar, names = plan_bars(total, reveal, closing, paper)
    beat = bar / 4
    rng = _source("play")
    git, pia, stg, low, hit = (_Track(total + 3) for _ in range(5))
    drums = _drums()
    cache = {}

    def note(make, name, *args):
        key = (make.__name__, name, *args)
        if key not in cache:
            cache[key] = make(name, *args)
        return cache[key]

    seen = {}
    for i, part in enumerate(names):
        t0 = i * bar
        k = seen[part] = seen.get(part, -1) + 1
        chord, melody = PARTS[part][k % len(PARTS[part])]
        frets, section, root = CHORDS[chord]
        frets = frets.split()
        if part == "end":
            if k:
                continue
            hit.put(drums["drum"], t0, 0.36)
            for j, n in enumerate(("D3", "A3", "D4", "F#4", "A4", "E5")):
                git.put(note(guitar, n, 4.6), t0 + j * 0.055, 0.6, 0.42)
            for j, n in enumerate(("D2", "A3", "F#4", "D5", "A5")):
                pia.put(note(piano, n, 4.6), t0 + j * 0.02, 0.44, 0.56)
            stg.put(strings("D2 A2 F#3 D4 A4", max(1.5, total - t0 - 1), 0.6, 1300), t0, 0.4)
            continue
        pattern = {
            "paper": (0, None, 2, 3, 4, None, 5, 3), "evening": (0, None, 2, 3, 4, None, 5, None),
            "lift": (0, 2, 3, 4, 5, 4, None, None), "rooms": (0, 2, 4, 3, 5, 3, 4, 2),
        }.get(part, (0, 3, 4, 2, 5, 3, 4, 3))
        for j, s in enumerate(pattern):
            if s is not None:
                level = 0.55 * (1.0 if j in (0, 3, 6) else 0.74) * rng.uniform(0.88, 1.06)
                git.put(note(guitar, frets[s]), t0 + j * beat / 2 + rng.normal(0, 0.005), level, 0.36 + 0.02 * s)
        if part in ("build", "house", "rooms"):
            strum = {"build": 0.2, "house": 0.3, "rooms": 0.13}[part]
            for v, down, g in ((0, 1, 1.0), (1.5, 0, 0.6), (2.5, 0, 0.55), (3, 1, 0.75), (3.5, 0, 0.45)):
                for j, n in enumerate(frets[1:] if down else frets[:1:-1]):
                    git.put(note(guitar, n, 1.6), t0 + v * beat + j * 0.011, strum * g * (1 - 0.05 * j), 0.62)
        level, bright = {
            "paper": (0.18, 1000), "build": (0.26, 1400), "lift": (0.52, 2300), "house": (0.42, 1900),
            "rooms": (0.27, 1400), "evening": (0.34, 1200),
        }[part]
        stg.put(note(strings, section, round(bar, 3), 0.6, bright), t0, level)
        voices = {"paper": ((piano, 0.26),), "build": ((guitar, 0.42),), "house": ((piano, 0.5), (guitar, 0.4))}
        at = t0
        for n, beats in melody:
            for make, level in voices.get(part, ((piano, 0.48),)):
                if n:
                    at_level = level * rng.uniform(0.92, 1.05)
                    (pia if make is piano else git).put(note(make, n), at + rng.normal(0, 0.005), at_level, 0.58)
            at += beats * beat
        line = {
            "paper": ((0, 3.6, 0),) if k else (), "evening": ((0, 3.8, 0),), "lift": ((0, 1.8, 0), (2, 1.2, 0)),
            "rooms": ((0, 1.9, 0), (2.5, 1.2, 7 if k % 2 else 0)),
        }.get(part, ((0, 1.4, 0), (1.5, 0.9, 0), (2.5, 0.9, 7), (3.5, 0.5, 12)))
        for v, beats, up in line:
            low.put(note(bass, root, round(beats * beat * 0.92, 3), up), t0 + v * beat, 0.66)
        if part in ("build", "house", "rooms"):
            kick, snap, shake = {"build": (0.6, 0.24, 0.8), "house": (0.82, 0.36, 1.0), "rooms": (0.58, 0.23, 0.75)}[part]
            for v in (0, 2.5) if part == "rooms" else (0, 1.5, 2.5):
                hit.put(drums["kick"], t0 + v * beat, kick)
            for v in (1, 3):
                hit.put(drums["snap"], t0 + v * beat + 0.004, snap, 0.55)
            for j in range(16):
                accent = (1.0, 0.42, 0.7, 0.42)[j % 4] * rng.uniform(0.85, 1.1)
                hit.put(drums["shaker"], t0 + (j + (0.1 if j % 2 else 0)) * beat / 4, 0.085 * shake * accent, 0.68)
        if part == "build":
            for j, c in enumerate("2..0..1.2..0.11."):
                if c != ".":
                    hit.put(drums["woods"][int(c)], t0 + j * beat / 4, 0.26 * rng.uniform(0.7, 1), 0.3 + 0.2 * int(c))
        if part == "lift":
            for j, v in enumerate(np.linspace(0, 3.2, 21)):
                hit.put(drums["drum"], t0 + v * beat, 0.05 + 0.2 * (j / 20) ** 1.7)
        if part == "house" and not k:
            hit.put(drums["drum"], t0, 0.62)
            hit.put(drums["cymbal"], t0, 0.1, 0.45)
    hall = _hall(1.9)
    parts = [
        (_band(git.y, 75, 12500), 0.60, 0.20), (_band(pia.y, 70, 9000), 1.35, 0.30),
        (_band(stg.y, 110, 6500), 1.25, 0.38), (_band(low.y, 32, 2600), 0.60, 0.0),
        (_band(hit.y, 30, 15000), 0.78, 0.10),
    ]
    y = sum(level * (x + (wet * _echo(x, hall) if wet else 0)) for x, level, wet in parts)
    y = y[: int(round(total * RATE))]
    y *= 1.1 / np.abs(y).max()
    y = np.tanh(y * 0.8) / 0.8
    _fade(y, 1.4)
    return y * (0.82 / np.abs(y).max())


def times(cuts, fps=24):
    """(total, reveal, closing, paper) seconds of a setup list."""
    start, reveal, closing, paper = 0, None, None, 0
    for s in cuts:
        if s.subject == "plan":
            paper += s.frames
        if reveal is None and s.subject not in ("plan", "build"):
            reveal = start
        closing = start
        start += s.frames
    return start / fps, (reveal or start / 3) / fps, closing / fps, paper / fps


def write(path, cuts):
    """Write the film's music as a 16-bit WAV exactly as long as the cut."""
    y = compose(*times(cuts))
    dither = _source("dither").uniform(-0.5, 0.5, y.shape)
    data = np.clip(y * 32767 + dither, -32768, 32767).astype("<i2")
    with wave.open(str(path), "wb") as f:
        f.setnchannels(2)
        f.setsampwidth(2)
        f.setframerate(RATE)
        f.writeframes(data.tobytes())
