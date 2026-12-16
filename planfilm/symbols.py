"""Conservative furniture cues for choosing a layout, without inferring exact objects."""

import cv2
import numpy as np


def _table(ink, ppm):
    """Four edges at table scale and chair marks on both long sides."""
    for patch in (ink, ink.T):
        bars = cv2.morphologyEx(
            (patch > 105).astype("uint8"),
            cv2.MORPH_OPEN,
            np.ones((max(3, round(0.68 * ppm)), 1), np.uint8),
        )
        strokes = [
            (x, y, h)
            for x, y, w, h, _ in cv2.connectedComponentsWithStats(bars)[2][1:].tolist()
            if 0.72 * ppm < h < 1.35 * ppm and w < 0.14 * ppm
        ]
        if len(strokes) > 96:
            continue
        for x, y, h in strokes:
            pad = max(2, round(0.09 * ppm))
            end = y + h
            reach = round(0.50 * ppm)
            if y < reach or end + reach > len(patch):
                continue
            for right, top, depth in strokes:
                if (
                    not 1.35 * ppm < right - x < 2.65 * ppm
                    or abs(top - y) + abs(depth - h) > 0.14 * ppm
                ):
                    continue
                field = patch[:, x + pad : right - pad]
                if any(
                    (field[pos - pad : pos + pad] > 65).mean(axis=1).max() < 0.8 for pos in (y, end)
                ):
                    continue
                bands = (field[y - reach : y - pad], field[end + pad : end + reach])
                if all(((band > 100).mean(axis=1) > 0.25).sum() >= 0.055 * ppm for band in bands):
                    return True
    return False


def _outlined_twins(field, ppm):
    """Two parallel narrow mattress outlines with matching pillow seams."""
    rows = cv2.morphologyEx(
        (field > 100).astype(np.uint8),
        cv2.MORPH_OPEN,
        np.ones((1, max(3, round(0.65 * ppm))), np.uint8),
    )
    edges = [
        (x, y, w)
        for x, y, w, h, _ in cv2.connectedComponentsWithStats(rows)[2][1:].tolist()
        if 0.70 * ppm <= w <= 1.25 * ppm and h < 0.10 * ppm
    ]
    if len(edges) > 60:
        return False
    beds = []
    for x, y, w in edges:
        for a, b, end_width in edges:
            if not 1.66 * ppm <= b - y <= 2.25 * ppm:
                continue
            if abs(x - a) + abs(w - end_width) > 0.24 * ppm:
                continue
            if not any(
                0.26 * ppm < min(c - y, b - c) < 0.6 * ppm
                and abs(x - u) < 0.20 * ppm
                and width >= w * 0.7
                for u, c, width in edges
            ):
                continue
            band = field[y:b, max(0, min(x, a) - 2) : max(x + w, a + end_width) + 2] > 100
            if not np.any(band.mean(axis=0) > 0.75):
                continue
            if any(
                1.1 * ppm < abs(left - x) < 2.6 * ppm
                and abs(y - top) + abs(b - bottom) < 0.25 * ppm
                for left, top, bottom in beds
            ):
                return True
            beds.append((x, y, b))
    return False


def _twins(ink, ppm):
    """Pair of similarly sized parallel hatched mattresses in the same bedroom."""
    k = max(3, round(0.17 * ppm))
    for field in (ink, ink.T):
        if _outlined_twins(field, ppm):
            return True
        mask = (cv2.blur(field, (k, k)) > 75).astype("uint8")
        beds = [
            (x, y, w, h)
            for x, y, w, h, area in cv2.connectedComponentsWithStats(mask)[2][1:].tolist()
            if 0.72 * ppm < w < 1.3 * ppm
            and 1.55 * ppm < h < 2.42 * ppm
            and 0.42 < area / (w * h) < 0.91
        ]
        for x, y, w, h in beds:
            if any(
                0.92 * ppm < u - x < 2.2 * ppm
                and abs(y - v) < 0.27 * ppm
                and abs(w - a) + abs(h - b) < 0.4 * ppm
                for u, v, a, b in beds
            ):
                return True
    return False


def cues(ink, floor):
    """Return local template hints by cell index. Never mark uncertain detections as items."""
    ppm = floor["px_per_m"]
    if ppm < 14:
        return {}
    x, y = floor["source_box"][:2]
    hint = {}
    for i, room in enumerate(floor["rooms"]):
        kind = room["kind"]
        a, b, w, d = room["rect"]
        if kind not in ("living", "bedroom") or min(w, d) < 2.5:
            continue
        pad = round(0.10 * ppm)
        field = ink[
            max(0, round(y + b * ppm) + pad) : round(y + (b + d) * ppm) - pad,
            max(0, round(x + a * ppm) + pad) : round(x + (a + w) * ppm) - pad,
        ]
        if min(field.shape) < 2 * ppm:
            continue
        if kind == "living" and _table(field, ppm):
            hint[i] = "dining_table"
        if kind == "bedroom" and _twins(field, ppm):
            hint[i] = "paired_beds"
    return hint
