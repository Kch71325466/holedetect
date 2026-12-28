"""Pick a publication origin on a circular panorama; camera calibration never changes."""
from __future__ import annotations

from dataclasses import dataclass
from math import ceil, floor, isfinite, pi
from typing import Iterable, Sequence

import cv2
import numpy as np

from .holes import Hole


@dataclass(frozen=True)
class PanoramaSeam:
    # Published column 0 is this column of the calibrated image, in output pixels.
    cut_x: int
    status: str
    clearance_px: int | None
    crossing_candidates: int | None


def choose_seam(width: int, spans: Iterable[tuple[float, float]], margin_px: int) -> PanoramaSeam:
    """Use one straight cut for every row. Spans are locally unwrapped (e.g. -30..12)."""
    if width < 2 or margin_px < 1:
        raise ValueError('Invalid panorama width or seam margin')
    # Difference array counts how many protected silhouettes each cut would touch.
    diff = np.zeros(width + 1, dtype=np.int32)
    for left, right in spans:
        if not (isfinite(left) and isfinite(right) and left <= right):
            raise ValueError('Invalid hole longitude span')
        first, last = floor(left), ceil(right)  # conservative to the nearest outside column
        length = min(width, last - first + 1)
        start = first % width
        stop = start + length
        diff[start] += 1
        diff[min(stop, width)] -= 1
        if stop > width:
            diff[0] += 1
            diff[stop - width] -= 1
    counts = np.cumsum(diff[:-1]); occupied = np.flatnonzero(counts)
    if not occupied.size:
        return PanoramaSeam(0, 'no_candidates', None, 0)
    columns = np.arange(width)
    if counts.min() > 0:
        # No straight cut can leave every candidate whole. Minimize splits; report it.
        choices = columns[counts == counts.min()]
        cut = int(choices[np.argmin(np.minimum(choices, width - choices))])
        return PanoramaSeam(cut, 'no_clear_column', 0, int(counts[cut]))
    idx = np.searchsorted(occupied, columns)
    clearance = np.minimum((columns - occupied[(idx-1) % occupied.size]) % width,
                           (occupied[idx % occupied.size] - columns) % width)
    if clearance[0] >= margin_px:
        return PanoramaSeam(0, 'kept', int(clearance[0]), 0)
    best = int(clearance.max())
    choices = columns[clearance == best]
    cut = int(choices[np.argmin(np.minimum(choices, width - choices))])
    return PanoramaSeam(cut, 'limited_clearance' if best < margin_px else 'shifted', best, 0)


def _hole_span(hole: Hole, width: int) -> tuple[float, float]:
    if not hole.contour:
        return hole.x - hole.width / 2, hole.x + hole.width / 2
    # Both locally unwrapped and modulo-width coordinates may straddle column 0.
    xs = [hole.x + (x - hole.x + width / 2) % width - width / 2 for x, _ in hole.contour]
    return min(xs), max(xs)


def _crossing_spans(image: np.ndarray, cut: int) -> list[tuple[int, int]]:
    """Look across a proposed cut for openings or bright rims missed in camera space."""
    if image.ndim != 2 or image.dtype != np.uint8:
        return []
    height, width = image.shape
    scale = max(1, round(width / 384))
    half = min(64, width // (2 * scale))
    if half < 8 or height < 8 * scale:
        return []
    # A narrow periodic strip puts the seam between columns half-1 and half.
    radius = half * scale
    start = (cut - radius) % width
    stop = start + 2 * radius
    band = image[:, start:stop]
    if stop > width:
        band = np.hstack((band, image[:, :stop - width]))
    grid = cv2.resize(band, (2 * half, round(height / scale)), interpolation=cv2.INTER_AREA)
    edges = cv2.Canny(cv2.GaussianBlur(grid, (3, 3), 0.7), 35, 90)
    closed = cv2.morphologyEx(edges, cv2.MORPH_CLOSE, np.ones((3, 3), np.uint8))
    contours, _ = cv2.findContours(closed, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
    spans = []
    for contour in contours:
        x, y, w, h = cv2.boundingRect(contour)
        if not (0 < x < half < x + w < 2 * half):
            continue
        if min(w, h) < max(5, half // 8) or max(w, h) > 4 * min(w, h):
            continue
        area = cv2.contourArea(contour)
        if area < 0.60 * w * h or 4 * pi * area < 0.45 * cv2.arcLength(contour, True)**2:
            continue
        # A bore has a dark core. For a retained disc the centre may be wall
        # coloured, but highlights must surround it, not run along a weld.
        patch = grid[y:y+h, x:x+w]
        core = patch[h//4:h-h//4, w//4:w-w//4]
        middle = float(np.median(core))
        flanks = np.hstack((grid[y:y+h, max(0, x-4):x], grid[y:y+h, x+w:x+w+4]))
        wall = float(np.median(flanks))
        if not (middle < 0.65 * wall and wall - middle >= 22 and (middle < 65 or core.std() < 8)):
            if min(w, h) < half / 4 or abs(middle - wall) > 22 or core.std() > 18:
                continue
            y0, x0 = max(0, y-3), max(0, x-3)
            rim = grid[y0:y+h+3, x0:x+w+3]
            yy, xx = np.nonzero(rim > middle + 30)
            u = (xx + x0 - x + 0.5) * 2 / w - 1
            v = (yy + y0 - y + 0.5) * 2 / h - 1
            r = np.hypot(u, v)
            sectors = np.floor(np.arctan2(v, u) * (8 / pi)).astype(int) % 16
            if np.unique(sectors[(r > 0.8) & (r < 1.25)]).size < 10:
                continue
        spans.append((cut + (x-half-1)*scale, cut + (x+w-half+1)*scale))
    return spans


def present_panorama(image: np.ndarray, holes: Sequence[Hole], mode: str) -> tuple[np.ndarray, PanoramaSeam]:
    """Select one origin for all rows. Calibration and detection coordinates stay unchanged."""
    if mode == 'fixed':
        return image, PanoramaSeam(0, 'fixed', None, None)
    if mode != 'auto':
        raise ValueError('panorama_seam must be auto or fixed')
    width = image.shape[1]
    margin = max(2, round(width / 64))
    spans = [_hole_span(hole, width) for hole in holes]
    seam = choose_seam(width, spans, margin)
    # Camera-space dark contours can miss a bore after blending, or a bright
    # retained disc. Recheck the assembled pixels before rolling, never after.
    # Bound work on noisy frames and never trade a known opening for a guess.
    max_checks = 8
    for attempt in range(max_checks):
        if seam.crossing_candidates:
            break
        extra = _crossing_spans(image, seam.cut_x)
        if not extra:
            break
        spans.extend(extra)
        candidate = choose_seam(width, spans, margin)
        # Never return an unverified last column as a clear cut, even when
        # the search budget is exhausted on a noisy image.
        if candidate.crossing_candidates or attempt + 1 == max_checks:
            seam = PanoramaSeam(seam.cut_x, 'no_clear_column', 0, len(extra))
            break
        seam = candidate
    return (np.roll(image, -seam.cut_x, axis=1) if seam.cut_x else image), seam
