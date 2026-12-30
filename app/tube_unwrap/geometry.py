"""Locate the tube in each camera and map between image and surface pixels."""
from __future__ import annotations

from dataclasses import dataclass, replace

import cv2
import numpy as np


@dataclass(frozen=True)
class CameraCalibration:
    """Silhouette in camera pixels; phase is the frontal column in the calibrated reference panorama."""

    left: float
    right: float
    top: float
    bottom: float
    phase: float
    perspective: float = 0.09
    search_x: int = 32
    search_y: int = 54
    round_diameters: tuple[float, ...] = ()

    def supports_width(self, width: float) -> bool:
        # A known thin size may seed a search below the legacy lower bound.
        # This is NOT acceptance: the four refined views must still agree.
        nominal = self.right - self.left
        return (.55 * nominal <= width <= 1.50 * nominal
                or (width < .55 * nominal and any(abs(width / d - 1) <= .06 for d in self.round_diameters)))

    def __post_init__(self) -> None:
        if not np.isfinite((self.left, self.right, self.top, self.bottom,
                            self.phase, self.perspective)).all():
            raise ValueError("Camera calibration must contain finite numbers")
        if self.left >= self.right or self.top >= self.bottom:
            raise ValueError("Camera calibration bounds are reversed or empty")
        if not 0 <= self.perspective < 1:
            raise ValueError("Camera perspective must be in [0, 1)")
        if any(not isinstance(span, int) or span < 4 for span in (self.search_x, self.search_y)):
            raise ValueError("Camera search windows must be integers of at least 4 pixels")

    @property
    def center(self) -> float:
        return (self.left + self.right) / 2

    @property
    def radius(self) -> float:
        return (self.right - self.left) / 2


@dataclass(frozen=True)
class BodyGeometry:
    """Current side boundaries and cubic end curves in source image coordinates."""

    left: np.ndarray
    right: np.ndarray
    top: float
    bottom: float
    top_curve: np.ndarray
    bottom_curve: np.ndarray
    # Center and radius used for projection when the measured width is unstable.
    projection_profile: tuple[np.ndarray, np.ndarray] | None = None


def _gradient(image: np.ndarray, dx: int, dy: int) -> np.ndarray:
    blurred = cv2.GaussianBlur(image, (5, 5), 1)
    return cv2.Sobel(blurred, cv2.CV_16S, dx, dy, ksize=3)


def _restore_supported_runs(
    points: np.ndarray, reference: np.ndarray, displaced: np.ndarray, recovered: np.ndarray,
    gradient: np.ndarray, persistent: np.ndarray, floors: tuple[float, float], *, min_rows: int,
) -> None:
    anchors = np.flatnonzero(np.abs(points - reference) <= 7)
    columns = np.rint(points[anchors]).astype(np.intp)
    anchor_signal = np.column_stack((gradient[anchors, columns], persistent[anchors, columns]))
    validated = (anchor_signal >= floors).all(axis=1)
    anchors, anchor_signal = anchors[validated], anchor_signal[validated]
    signal = np.column_stack((gradient[displaced, recovered], persistent[displaced, recovered]))
    half_floors = np.asarray(floors) * 0.5
    splits = np.flatnonzero(np.diff(displaced) > 1) + 1
    for run in np.split(np.arange(len(displaced)), splits):
        if run.size < min_rows:
            continue
        start, stop = displaced[run[0]], displaced[run[-1]] + 1
        before, first, last, after = np.searchsorted(anchors, (start-256, start, stop, stop+256))
        if min(first-before, after-last) < 8:
            continue
        # A weak line next to the tube must resemble the confirmed edge on both sides.
        shoulder = np.minimum(np.median(anchor_signal[before:first], axis=0),
                              np.median(anchor_signal[last:after], axis=0))
        threshold = np.maximum(half_floors, 0.45 * shoulder)
        matched = run[(signal[run] >= threshold).all(axis=1)]
        if matched.size < max(2, 0.8 * run.size):
            continue
        points[displaced[matched]] = recovered[matched]
        # Bridge brief losses of contrast between verified samples of the same edge.
        gaps = np.diff(matched)
        for index in np.flatnonzero((gaps > 1) & (gaps <= 25)):
            start, stop = matched[index:index+2]
            points[displaced[start+1:stop]] = np.linspace(
                recovered[start], recovered[stop], stop-start+1,
            )[1:-1]


def _sliding_extremum_1d(arr: np.ndarray, window: int, *, maximum: bool) -> np.ndarray:
    """Exact Van Herk-Gil-Werman O(N) 1-D sliding min/max matching OpenCV BORDER_REPLICATE."""
    n = arr.shape[0]
    if window <= 1 or n <= 1:
        return arr.copy()
    pad = window // 2
    padded = np.empty(n + 2 * pad, dtype=arr.dtype)
    padded[:pad] = arr[0]
    padded[pad:pad + n] = arr
    padded[pad + n:] = arr[-1]
    m = padded.shape[0]
    rem = m % window
    if rem:
        full = np.empty(m + (window - rem), dtype=arr.dtype)
        full[:m] = padded
        full[m:] = padded[-1]
    else:
        full = padded
    blocks = full.reshape(-1, window)
    acc = np.maximum.accumulate if maximum else np.minimum.accumulate
    prefix = acc(blocks, axis=1)
    suffix = acc(blocks[:, ::-1], axis=1)[:, ::-1]
    out_start = suffix.ravel()[:n]
    out_end = prefix.ravel()[window - 1:window - 1 + n]
    return np.maximum(out_start, out_end) if maximum else np.minimum(out_start, out_end)


def _morph_open_1d(arr: np.ndarray, radius: int) -> np.ndarray:
    window = 2 * radius + 1
    eroded = _sliding_extremum_1d(arr, window, maximum=False)
    return _sliding_extremum_1d(eroded, window, maximum=True)


def _restore_outer_edge(
    points: np.ndarray, gradient: np.ndarray, persistent: np.ndarray, sign: int,
    persistent_floor: float, strength_floor: float,
) -> None:
    extent = np.ptp(points)
    if len(points) <= 300 or extent < 6:
        return
    # Signed inward jumps are peaks. Use a wider longitudinal window for a
    # stripe that suppressed the outer edge for longer than the short pass,
    # and repair shorter 6..24 px transition shoulders when the true outer
    # silhouette still has full-strength gradient and persistent support.
    long_radius = max(300, len(points) // 12)
    for radius, jump, search, signal_fraction, min_rows in (
        (150, 30, 5, 1.0, 1),
        (long_radius, 24, 7, 0.5, 1),
        (150, 6, 5, 1.0, 1),
        (long_radius, 6, 5, 1.0, 1),
        (long_radius, 10, 5, 0.5, 64),
    ):
        if len(points) <= 2 * radius or extent < jump:
            continue
        signed = points * sign
        envelope = _morph_open_1d(signed, radius)
        # Both shoulders of the jump must lie on the imaged body.
        displaced = np.flatnonzero(signed[radius:-radius] - envelope[radius:-radius] >= jump) + radius
        if displaced.size == 0:
            continue

        centers = np.rint(envelope[displaced] * sign).astype(np.intp)
        columns = np.clip(centers[:, None] + np.arange(-search, search + 1), 2, gradient.shape[1] - 3)
        supported = persistent[displaced[:, None], columns] >= persistent_floor * signal_fraction
        scores = np.where(supported, gradient[displaced[:, None], columns], np.iinfo(gradient.dtype).min)
        best = scores.argmax(axis=1)
        row_indices = np.arange(len(displaced))
        proven = scores[row_indices, best] >= strength_floor * signal_fraction
        recovered = columns[row_indices, best]
        if signal_fraction == 1.0:
            points[displaced[proven]] = recovered[proven]
        _restore_supported_runs(points, envelope * sign, displaced, recovered,
                                gradient, persistent, (strength_floor, persistent_floor), min_rows=min_rows)


def _side_boundary_pass(
    image: np.ndarray, rows: np.ndarray, x: int, span: int, side_sign: int, grad_sign: int, *,
    edge_gain: float = 1.0, _side_cache: dict | None = None,
) -> tuple[np.ndarray, float, np.ndarray]:
    start = x - span
    cache_key = (int(rows[0]), int(rows[-1]), int(x), int(span), int(grad_sign))
    cached = _side_cache.get(cache_key) if _side_cache is not None else None
    if cached is not None:
        gradient, persistent, row_max, row_cap = cached
    else:
        region = image[rows[0]-3:rows[-1]+4, start-3:x+span+4]
        gradient = grad_sign * _gradient(region, 1, 0)[3:-3, 3:-3]
        # An interior mark can be stronger than the silhouette on individual rows.
        # Find the outermost persistent edge first, then refine close to that edge.
        persistent = gradient.astype(np.float32)
        for _ in range(3):
            cv2.blur(persistent, (1, 133), dst=persistent)
        row_max = persistent.max(axis=1, keepdims=True)
        row_cap = float(np.median(row_max)) * 1.25
        if _side_cache is not None:
            _side_cache[cache_key] = (gradient, persistent, row_max, row_cap)
    persistent_floor, strength_floor = 25 / edge_gain, 40 / edge_gain
    # Cap localized interior glare spikes so they cannot push the relative
    # threshold above a steady outer silhouette edge on those rows.
    threshold = np.maximum(persistent_floor, np.minimum(row_max, row_cap) * 0.44)
    candidates = persistent >= threshold
    candidates[:, :2] = False
    candidates[:, 2 * span - 1:] = False
    if side_sign > 0:
        outer = candidates.argmax(axis=1)
    else:
        outer = gradient.shape[1] - 1 - candidates[:, ::-1].argmax(axis=1)
    row_indices = np.arange(len(rows))
    has_edge = candidates[row_indices, outer]
    nearby = np.clip(outer[:, None] + np.arange(-5, 6), 0, gradient.shape[1] - 1)
    nearby_gradients = gradient[row_indices[:, None], nearby]
    best = nearby_gradients.argmax(axis=1)
    peaks = nearby[row_indices, best]
    strengths = nearby_gradients[row_indices, best]
    usable = has_edge & (strengths >= strength_floor) & (peaks > 1) & (peaks < 2 * span - 1)
    if usable.mean() < 0.70:
        raise ValueError("Tube side edge is weak or outside the calibrated search window")

    points = np.interp(rows, rows[usable], peaks[usable]).astype(np.float32)
    _restore_outer_edge(points, gradient, persistent, side_sign, persistent_floor, strength_floor)
    points = cv2.medianBlur(np.rint(points).astype(np.uint16)[:, None], 5)
    smoothed = cv2.GaussianBlur(points.astype(np.float32), (1, 111), 18.5).ravel()
    boundary = np.interp(np.arange(image.shape[0]), rows, smoothed + start).astype(np.float32)
    return boundary, float(usable.mean()), strengths[usable]


def _is_dark_on_bright_side(
    image: np.ndarray, rows: np.ndarray, boundary: np.ndarray, side_sign: int,
) -> bool:
    """Confirm the exterior background on this side is clearly brighter than the tube interior."""
    sample_rows = rows[::max(1, len(rows) // 64)]
    width = image.shape[1]
    diffs = []
    for row in sample_rows:
        bx = int(round(float(boundary[row])))
        if side_sign > 0:
            out_lo, out_hi = max(0, bx - 35), max(0, bx - 6)
            in_lo, in_hi = min(width, bx + 12), min(width, bx + 60)
        else:
            in_lo, in_hi = max(0, bx - 60), max(0, bx - 12)
            out_lo, out_hi = min(width, bx + 6), min(width, bx + 35)
        if out_hi - out_lo >= 8 and in_hi - in_lo >= 16:
            diffs.append(float(np.median(image[row, out_lo:out_hi]))
                         - float(np.median(image[row, in_lo:in_hi])))
    return len(diffs) >= 16 and float(np.median(diffs)) >= 20.0


def _side_boundary(
    image: np.ndarray, rows: np.ndarray, x: int, span: int, sign: int, *,
    edge_gain: float = 1.0, _side_cache: dict | None = None,
) -> np.ndarray:
    try:
        boundary, usable_frac, strengths = _side_boundary_pass(
            image, rows, x, span, sign, sign, edge_gain=edge_gain, _side_cache=_side_cache,
        )
    except ValueError:
        # When the background on this side is brighter than the tube (e.g. bright backlight),
        # the outer silhouette has opposite gradient polarity (-sign).
        if edge_gain <= 2.0:
            try:
                opp_boundary, _, _ = _side_boundary_pass(
                    image, rows, x, span, sign, -sign, edge_gain=edge_gain, _side_cache=_side_cache,
                )
            except ValueError:
                opp_boundary = None
            if opp_boundary is not None and _is_dark_on_bright_side(image, rows, opp_boundary, sign):
                return opp_boundary
        raise
    if edge_gain <= 2.0 and usable_frac < 0.90:
        try:
            opp_boundary, opp_usable, opp_strengths = _side_boundary_pass(
                image, rows, x, span, sign, -sign, edge_gain=edge_gain, _side_cache=_side_cache,
            )
        except ValueError:
            return boundary
        if (opp_usable >= max(0.85, usable_frac + 0.10)
                and float(np.median((boundary[rows] - opp_boundary[rows]) * sign)) >= 2.0
                and float(np.median(opp_strengths)) >= 1.5 * float(np.median(strengths))
                and _is_dark_on_bright_side(image, rows, opp_boundary, sign)):
            return opp_boundary
    return boundary


def _end_curve(
    image: np.ndarray,
    calibration: CameraCalibration,
    columns: np.ndarray,
    nominal_y: float,
    sign: int,
) -> np.ndarray:
    y = round(nominal_y)
    span = calibration.search_y
    region = image[y-span-3:y+span+4, columns[0]-3:columns[-1]+4]
    gradient = sign * _gradient(region, 0, 1)[3:-3, 3:-3]
    peaks = gradient.argmax(axis=0)
    strengths = gradient[peaks, np.arange(len(columns))]
    x = (columns - calibration.center) / calibration.radius
    positions = peaks + y - span
    usable = (strengths >= max(32, np.percentile(strengths, 25)))
    usable &= (peaks > 1) & (peaks < 2 * span - 1)
    for _ in range(4):
        if usable.mean() < 0.45 or np.ptp(x[usable]) < 0.95:
            raise ValueError("Tube end edge has insufficient support in the search window")
        curve = np.polynomial.polynomial.polyfit(x[usable], positions[usable], 3)
        residual = np.abs(np.polynomial.polynomial.polyval(x, curve) - positions)
        usable &= residual < max(2.0, 2 * np.percentile(residual[usable], 70))
    if usable.mean() < 0.45 or np.ptp(x[usable]) < 0.95:
        raise ValueError("Tube end profile could not be fitted reliably")
    return np.polynomial.polynomial.polyfit(x[usable], positions[usable], 3).astype(np.float32)


def _axial_trend(
    values: np.ndarray, quantile: float = 0.5, *,
    radius: int | None = None, full_end_window: bool = False,
) -> np.ndarray:
    """Estimate slow changes along the tube without following local edge dropouts."""
    count = len(values)
    span = max(16, count // 12) if radius is None else max(16, radius)
    knots = np.linspace(0, count - 1, min(25, count), dtype=np.intp)
    samples = []
    for k in knots:
        if full_end_window and count > 2 * span + 1:
            lo = max(0, min(int(k) - span, count - (2 * span + 1)))
            hi = min(count, lo + 2 * span + 1)
        else:
            lo = max(0, int(k) - span)
            hi = min(count, int(k) + span + 1)
        samples.append(np.quantile(values[lo:hi], quantile))
    return np.interp(np.arange(count), knots, samples).astype(np.float32)


def _fit_projection_profile(
    left: np.ndarray, right: np.ndarray, rows: np.ndarray,
) -> tuple[np.ndarray, np.ndarray] | None:
    width = right[rows] - left[rows]
    # Local edge dropouts mostly shrink the observed width. Use a wide window
    # and upper quantile so sustained or end-adjacent dropouts do not drag the
    # reference width downward.
    expected_width = _axial_trend(width, 0.75, radius=max(16, len(width) // 4), full_end_window=True)
    tolerance = max(2.5, 0.006 * float(np.median(expected_width)))
    if np.max(np.abs(width - expected_width)) < tolerance:
        return None

    row_axis = np.arange(len(left))
    # Estimate the axial center trend from width-consistent anchor rows so a long
    # one-sided edge dropout cannot pull the center prior off-axis.
    raw_center = (left[rows] + right[rows]) * 0.5
    reliable = np.abs(width - expected_width) <= max(tolerance, 4.0)
    if reliable.mean() >= 0.35:
        clean_center = np.interp(rows, rows[reliable], raw_center[reliable]).astype(np.float32)
    else:
        clean_center = raw_center
    expected_center = _axial_trend(clean_center)
    prior = np.interp(row_axis, rows, expected_center).astype(np.float32)
    radius = np.interp(row_axis, rows, expected_width * 0.5).astype(np.float32)
    left_center, right_center = left + radius, right - radius
    # Each side proposes a center using the same scale. When one side wanders,
    # favor the one that follows the axial trend. Two agreeing sides retain motion.
    left_weight = 1 / (1 + ((left_center - prior) * 0.5)**4)
    right_weight = 1 / (1 + ((right_center - prior) * 0.5)**4)
    center = (left_center * left_weight + right_center * right_weight) / (left_weight + right_weight)
    center.flags.writeable = False
    radius.flags.writeable = False
    return center, radius


def locate_body(
    image: np.ndarray, calibration: CameraCalibration, *,
    edge_gain: float = 1.0, _side_cache: dict | None = None,
) -> BodyGeometry:
    """Fit the side and end profiles. Raise ValueError if a profile is unreliable."""
    if image.ndim != 2 or image.dtype != np.uint8:
        raise ValueError("Tube localization requires a 2-D uint8 image")
    h, w = image.shape
    xl, xr, yt, yb = map(round, (calibration.left, calibration.right,
                                 calibration.top, calibration.bottom))
    sx, sy = calibration.search_x, calibration.search_y
    if xl - sx < 3 or xr + sx + 3 >= w or yt - sy < 3 or yb + sy + 3 >= h:
        raise ValueError("Calibrated silhouette search windows exceed the input image")
    if xr - xl < 35 or yb - yt <= 2 * (sy + 30) + 8:
        raise ValueError("Calibrated silhouette is too small for the configured search windows")

    rows = np.arange(yt + sy + 30, yb - sy - 30)
    left = _side_boundary(image, rows, xl, sx, 1, edge_gain=edge_gain, _side_cache=_side_cache)
    right = _side_boundary(image, rows, xr, sx, -1, edge_gain=edge_gain, _side_cache=_side_cache)
    widths = (right - left)[rows]
    if np.mean((0.8 * (xr - xl) <= widths) & (widths <= 1.2 * (xr - xl))) < 0.95:
        raise ValueError("Observed tube width is inconsistent with its calibration")

    columns = np.arange(xl + 15, xr - 14)
    top_curve = _end_curve(image, calibration, columns, calibration.top, 1)
    bottom_curve = _end_curve(image, calibration, columns, calibration.bottom, -1)
    test_x = np.linspace(-1, 1, 33)
    lengths = np.polynomial.polynomial.polyval(test_x, bottom_curve - top_curve)
    if np.any(np.abs(lengths - (yb - yt)) > 2 * sy):
        raise ValueError("Observed tube length is inconsistent with its calibration")

    for array in (left, right, top_curve, bottom_curve):
        array.flags.writeable = False
    projection = _fit_projection_profile(left, right, rows)
    return BodyGeometry(left, right, float(top_curve[0]), float(bottom_curve[0]),
                        top_curve, bottom_curve, projection)


def _recenter_side_search(
    image: np.ndarray, calibration: CameraCalibration, *, edge_gain: float,
) -> CameraCalibration:
    inset = calibration.search_y + 30
    start = round(calibration.top) + inset
    stop = round(calibration.bottom) - inset
    if not 0 <= start < stop <= image.shape[0]:
        raise ValueError("Tube ends leave no interior rows for automatic side search")

    rows = np.linspace(start, stop - 1, min(129, stop - start), dtype=np.intp)
    sampled = cv2.GaussianBlur(image[rows], (5, 1), 1)
    # Leave room for the side fitter's minimum search window and padding.
    margin = 7
    if image.shape[1] < 2 * margin + 36:
        raise ValueError("Image is too narrow for automatic side search")
    gradient = cv2.Sobel(sampled, cv2.CV_16S, 1, 0, ksize=3)[:, margin:-margin]
    profile = np.median(gradient, axis=0)
    left, right = int(profile.argmax()), int(profile.argmin())
    if right - left < 35 or profile[left] < 25 / edge_gain or profile[right] > -25 / edge_gain:
        # A slanted edge can be strong in each row but weak at any fixed column.
        left_peaks, right_peaks = gradient.argmax(axis=1), gradient.argmin(axis=1)
        samples = np.arange(len(rows))
        usable = ((right_peaks - left_peaks >= 35)
                  & (gradient[samples, left_peaks] >= 40 / edge_gain)
                  & (gradient[samples, right_peaks] <= -40 / edge_gain))
        if usable.mean() < 0.70:
            raise ValueError("Could not find two persistent tube side edges")
        left = round(float(np.median(left_peaks[usable])))
        right = round(float(np.median(right_peaks[usable])))
    left += margin
    right += margin

    span = min(calibration.search_x, left - 3, image.shape[1] - right - 4, (right - left) // 4)
    return replace(calibration, left=float(left), right=float(right), search_x=span)


@dataclass(frozen=True)
class _EndFootprint:
    """Tube outer span inferred from both ends, preserving top-to-bottom horizontal drift."""

    calibration: CameraCalibration
    top_left: float
    top_right: float
    bottom_left: float
    bottom_right: float


def _extract_end_span(support: np.ndarray, gap: int) -> tuple[int, int] | None:
    filled = cv2.morphologyEx(
        support[None, :].astype(np.uint8), cv2.MORPH_CLOSE,
        np.ones((1, gap), dtype=np.uint8),
    ).ravel()
    columns = np.flatnonzero(filled)
    if not columns.size:
        return None
    candidates = [
        (int(support[span].sum()), int(span[0]), int(span[-1]))
        for span in np.split(columns, np.flatnonzero(np.diff(columns) != 1) + 1)
        if span.size >= 36 and support[span].mean() >= .70
    ]
    if not candidates:
        return None
    candidates.sort(reverse=True)
    strongest, left, right = candidates[0]
    if len(candidates) > 1 and candidates[1][0] >= .8 * strongest:
        return None
    return left, right


def _recenter_from_ends(image: np.ndarray, calibration: CameraCalibration) -> _EndFootprint:
    """Use both tube ends to seed the outer side edges, tolerating drift and bright backgrounds."""
    inner = max(3, calibration.search_y // 5)
    outer = max(inner + 3, 3 * calibration.search_y // 4)
    top, bottom = round(calibration.top), round(calibration.bottom)
    if top < outer or bottom + outer > image.shape[0] or bottom - top <= 2 * outer:
        raise ValueError("Tube ends leave insufficient rows for independent side search")

    def onset(row: int, sign: int) -> np.ndarray:
        before = np.median(image[row - outer:row - inner], axis=0)
        after = np.median(image[row + inner:row + outer], axis=0)
        change = (sign * (after - before)).astype(np.float32)
        return cv2.blur(change[None, :], (11, 1)).ravel()

    top_change = onset(top, 1)
    bottom_change = onset(bottom, -1)
    gap = max(3, 2 * round(calibration.radius * .2) + 1)

    # Extract each end independently so sideways drift between top and bottom
    # does not shrink the estimated tube width, and allow strong dark-on-bright
    # transitions (change <= -12) when a bright background sits behind an edge.
    top_span = _extract_end_span((top_change >= 6) | (top_change <= -12), gap)
    bottom_span = _extract_end_span((bottom_change >= 6) | (bottom_change <= -12), gap)
    if top_span is not None and bottom_span is not None:
        tl, tr = top_span
        bl, br = bottom_span
        wt, wb = tr - tl, br - bl
        overlap = min(tr, br) - max(tl, bl)
        if 0.70 * max(wt, wb) <= min(wt, wb) and overlap >= 0.50 * min(wt, wb):
            left = 0.5 * (tl + bl)
            right = 0.5 * (tr + br)
            drift = max(abs(bl - tl), abs(br - tr))
            drift_span = (int(np.ceil(0.5 * drift)) + 24) if drift > 8 else 0
            span = min(
                max(calibration.search_x, drift_span),
                max(12, round(.09 * (right - left)), drift_span),
                round(left) - 3,
                image.shape[1] - round(right) - 4,
                round(right - left) // 4,
            )
            cal = replace(calibration, left=float(left), right=float(right), search_x=span)
            return _EndFootprint(cal, float(tl), float(tr), float(bl), float(br))

    shared = _extract_end_span(np.minimum(top_change, bottom_change) >= 6, gap)
    if shared is None:
        raise ValueError("Tube ends do not support a common outer span")
    left, right = shared
    span = min(calibration.search_x, max(12, round(.09 * (right - left))),
               left - 3, image.shape[1] - right - 4)
    cal = replace(calibration, left=float(left), right=float(right), search_x=span)
    return _EndFootprint(cal, float(left), float(right), float(left), float(right))


def _effective_sides(body: BodyGeometry) -> tuple[np.ndarray, np.ndarray]:
    if body.projection_profile is not None:
        center, radius = body.projection_profile
        return center - radius, center + radius
    return body.left, body.right


def _covers_end_footprint(body: BodyGeometry, ends: _EndFootprint, search_y: int) -> bool:
    """Reject fits locked onto an interior stripe when both ends confirm a wider body."""
    end_cal = ends.calibration
    tol = max(14.0, 0.04 * (end_cal.right - end_cal.left))
    inset = search_y + 30
    top = int(np.clip(round(body.top) + inset, 0, len(body.left) - 1))
    bottom = int(np.clip(round(body.bottom) - inset, 0, len(body.left) - 1))
    left, right = _effective_sides(body)
    return (float(left[top]) <= ends.top_left + tol
            and float(left[bottom]) <= ends.bottom_left + tol
            and float(right[top]) >= ends.top_right - tol
            and float(right[bottom]) >= ends.bottom_right - tol)


def _window_can_cover_end_footprint(calibration: CameraCalibration, ends: _EndFootprint) -> bool:
    """Fast exact bound: every point from _side_boundary stays in [x - sx, x + sx]."""
    end_cal = ends.calibration
    tol = max(14.0, 0.04 * (end_cal.right - end_cal.left))
    xl, xr = round(calibration.left), round(calibration.right)
    sx = calibration.search_x
    return (xl - sx <= min(ends.top_left, ends.bottom_left) + tol
            and xr + sx >= max(ends.top_right, ends.bottom_right) - tol)


def locate_body_with_fallback(
    image: np.ndarray, calibration: CameraCalibration,
) -> tuple[BodyGeometry, CameraCalibration]:
    """Locate the tube and use both ends to resolve ambiguous side searches."""
    ends: _EndFootprint | None = None
    ends_error: str | None = None
    try:
        ends = _recenter_from_ends(image, calibration)
    except ValueError as error:
        ends_error = str(error)

    side_cache: dict = {}
    errors = []
    for edge_gain in (1.0, 2.0):
        for recenter in (False, True):
            try:
                adjusted = (_recenter_side_search(image, calibration, edge_gain=edge_gain)
                            if recenter else calibration)
                if recenter and not .8 * calibration.radius <= adjusted.radius <= 1.2 * calibration.radius:
                    # A strong stripe can yield two internal edges. A large width change
                    # requires independent support from the tube ends.
                    raise ValueError("Recentered tube width needs support from both ends")
                if ends is not None and not _window_can_cover_end_footprint(adjusted, ends):
                    raise ValueError("Located side edges do not cover the tube end footprint")
                body = locate_body(image, adjusted, edge_gain=edge_gain, _side_cache=side_cache)
                if ends is not None and not _covers_end_footprint(body, ends, adjusted.search_y):
                    raise ValueError("Located side edges do not cover the tube end footprint")
                return body, adjusted
            except ValueError as error:
                errors.append(str(error))
    if ends is None:
        if ends_error is not None:
            errors.append(ends_error)
    else:
        # The ends establish the footprint before the fitter tries weaker side gradients.
        end_cal = ends.calibration
        for edge_gain in (1.0, 2.0, 4.0, 6.0):
            try:
                body = locate_body(image, end_cal, edge_gain=edge_gain, _side_cache=side_cache)
                if edge_gain > 4.0:
                    # A faint silhouette can survive axial averaging but lose individual
                    # row peaks. Only trust this last pass if both sides track the ends.
                    inset = end_cal.search_y + 30
                    r0 = round(end_cal.top) + inset
                    r1 = round(end_cal.bottom) - inset
                    rows = np.arange(r0, r1)
                    frac = (rows - end_cal.top) / max(1.0, end_cal.bottom - end_cal.top)
                    exp_left = ends.top_left + frac * (ends.bottom_left - ends.top_left)
                    exp_right = ends.top_right + frac * (ends.bottom_right - ends.top_right)
                    tol = max(14.0, 0.04 * (end_cal.right - end_cal.left))
                    left, right = _effective_sides(body)
                    supported = ((np.abs(left[rows] - exp_left) <= tol)
                                 & (np.abs(right[rows] - exp_right) <= tol))
                    if supported.mean() < 0.90 or not _covers_end_footprint(body, ends, end_cal.search_y):
                        raise ValueError("Weak side edges disagree with the tube end footprint")
                return body, end_cal
            except ValueError as error:
                errors.append(str(error))
    raise ValueError(f"{errors[0]}; automatic side search failed: {errors[-1]}")


def locate_body_from_background(
    image: np.ndarray, calibration: CameraCalibration,
) -> tuple[BodyGeometry, CameraCalibration]:
    """Last resort for a displaced, dim or dark-on-bright view. Only fit on the difference image."""
    height = image.shape[0]
    if height < 128:
        raise ValueError("Insufficient rows for background segmentation")
    # Require agreement with empty line-scan background at BOTH ends. A fixed
    # vertical lighting stripe then disappears regardless of exposure polarity.
    before = np.median(image[:16], axis=0).astype(np.int16)
    after = np.median(image[-16:], axis=0).astype(np.int16)
    if np.median(np.abs(before - after)) > 6:
        raise ValueError("Unstable background at the two frame edges")
    contrast = np.empty_like(image)
    for start in range(0, height, 256):
        band = image[start:start + 256]
        delta = np.minimum(np.abs(band - before), np.abs(band - after))
        contrast[start:start + 256] = cv2.convertScaleAbs(delta, alpha=4)

    # Search for both transitions again. Signed frame averages can lock onto
    # an internal mark when the tube is darker than the background.
    profile = cv2.reduce(contrast, 1, cv2.REDUCE_AVG, dtype=cv2.CV_32F).ravel()
    win = min(48, max(16, height // 120))
    sums = np.r_[0., np.cumsum(profile, dtype=np.float64)]
    steps = (sums[2*win:] - 2*sums[win:-win] + sums[:-2*win]) / win
    third = height // 3
    top = win + int(steps[:third].argmax())
    bottom = len(steps) + win - third + int(steps[-third:].argmin())
    margin = min(calibration.search_y, top - 4, height - bottom - 4)
    if margin < 12 or bottom - top < .4 * height:
        raise ValueError("Missing background around the tube ends")
    seed = replace(calibration, top=float(top), bottom=float(bottom), search_y=margin)
    ends = _recenter_from_ends(contrast, seed)
    adjusted = ends.calibration
    if not calibration.supports_width(2 * adjusted.radius):
        raise ValueError("Unsupported width in background segmentation")
    body = locate_body(contrast, adjusted)
    if not _covers_end_footprint(body, ends, margin):
        raise ValueError("Side profiles do not cover both end footprints")
    return body, adjusted


def _texture_activity_map(image: np.ndarray, *, row_step: int = 4) -> np.ndarray:
    """Compute a variance-stabilized vertical band-pass activity map.

    Suppresses static background stripes, shadow halos, and row-coherent lighting flicker
    while preserving sustained moving surface texture along the line-scan axis.
    """
    h, w = image.shape
    if row_step > 1:
        h_s = h // row_step
        sub = cv2.resize(
            image[:h_s * row_step], (w, h_s), interpolation=cv2.INTER_AREA,
        ).astype(np.float32)
    else:
        sub = image.astype(np.float32)
        h_s = h

    # Anscombe transform stabilizes CMOS photon shot noise across all brightness levels.
    stabilized = np.sqrt(sub + np.float32(4.0))
    k_lo = min(5, max(3, (h_s // 8) | 1))
    k_hi = min(41, max(k_lo + 2, (h_s // 3) | 1))
    s_lo = cv2.GaussianBlur(stabilized, (1, k_lo), 0)
    s_hi = cv2.GaussianBlur(stabilized, (1, k_hi), 0)
    bandpass = s_lo - s_hi
    s_scale = np.maximum(s_hi, np.float32(2.0))

    # Remove row-coherent multiplicative lighting flicker estimated from outer background columns.
    edge_w = max(16, min(w // 7, w // 3))
    bg_cols = np.r_[0:edge_w, w - edge_w:w]
    col_stride = max(1, bg_cols.size // 64)
    sample_cols = bg_cols[::col_stride]
    bg_sub = sub[:, sample_cols]
    valid = (bg_sub > 15.0) & (bg_sub < 245.0)
    rel = np.where(valid, bandpass[:, sample_cols] / s_scale[:, sample_cols], np.nan)
    with np.errstate(all="ignore"):
        row_flicker = np.nanmedian(rel, axis=1)
    row_flicker = np.where(np.isfinite(row_flicker), row_flicker, 0.0).astype(np.float32)

    residual = np.abs(bandpass - row_flicker[:, None] * s_scale)
    k_acc = min(65, max(9, (h_s // 4) | 1))
    return cv2.GaussianBlur(residual, (3, k_acc), 0)


def locate_body_from_texture(
    image: np.ndarray, calibration: CameraCalibration, *, texture_only: bool = False,
) -> tuple[BodyGeometry, CameraCalibration]:
    """Locate a low-contrast / same-brightness-as-background tube via moving surface texture."""
    if image.ndim != 2 or image.dtype != np.uint8:
        raise ValueError("Tube localization requires a 2-D uint8 image")
    h, w = image.shape
    yt, yb = round(calibration.top), round(calibration.bottom)
    sy = calibration.search_y
    if yt - sy < 3 or yb + sy + 3 >= h or yb - yt <= 2 * (sy + 30) + 8:
        raise ValueError("Tube ends leave insufficient rows for texture segmentation")

    row_step = 4 if h >= 2048 else 1
    act_small = _texture_activity_map(image, row_step=row_step)
    r0_s = max(0, (yt + sy + 30) // row_step)
    r1_s = min(act_small.shape[0], (yb - sy - 30) // row_step)
    if r1_s - r0_s < 16:
        raise ValueError("Insufficient interior rows for texture segmentation")

    profile = np.median(act_small[r0_s:r1_s], axis=0)
    edge_w = max(16, min(w // 7, w // 3))
    bg_floor = float(np.median(np.r_[profile[:edge_w], profile[-edge_w:]]))
    peak = float(np.percentile(profile, 95))
    if peak - bg_floor < 0.04 or peak < 2.2 * max(bg_floor, 0.01):
        raise ValueError("Insufficient surface texture contrast above background")

    threshold = bg_floor + max(0.035, 0.25 * (peak - bg_floor))
    mask = (profile > threshold).astype(np.uint8)
    mask = cv2.morphologyEx(mask[None, :], cv2.MORPH_OPEN, np.ones((1, 9), np.uint8))
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, np.ones((1, 21), np.uint8)).ravel()
    cols = np.flatnonzero(mask)
    if not cols.size:
        raise ValueError("Could not find a textured tube span")
    runs = np.split(cols, np.flatnonzero(np.diff(cols) != 1) + 1)
    candidates = [(float(profile[run].sum()), int(run[0]), int(run[-1])) for run in runs if run.size >= 36]
    if not candidates:
        raise ValueError("Could not find a wide textured tube span")
    candidates.sort(reverse=True)
    if len(candidates) > 1 and candidates[1][0] >= 0.8 * candidates[0][0]:
        raise ValueError("Ambiguous textured spans in texture segmentation")
    _, xl, xr = candidates[0]
    est_width = float(xr - xl)
    if not calibration.supports_width(est_width):
        raise ValueError("Unsupported width in texture segmentation")

    span = min(
        max(calibration.search_x, 48),
        max(24, round(0.12 * est_width)),
        xl - 3,
        w - xr - 4,
        int(est_width) // 4,
    )
    if span < 8:
        raise ValueError("Textured tube edges are too close to frame borders")

    scale = 200.0 / max(peak - bg_floor, 1e-4)
    act_u8 = np.clip((act_small - bg_floor) * scale, 0.0, 255.0).astype(np.uint8)
    act_full = cv2.resize(act_u8, (w, h), interpolation=cv2.INTER_LINEAR) if row_step > 1 else act_u8
    rows = np.arange(yt + sy + 30, yb - sy - 30)

    # On a retry for unstable sides, use independent texture evidence. Repeating
    # the same gradient search can lock back onto a weld or a specular stripe.
    sides: list[np.ndarray] = []
    raw_tol = max(20.0, 0.08 * est_width)
    tex_tol = max(24.0, 0.10 * est_width)
    for x_est, side_sign in ((xl, 1), (xr, -1)):
        fitted: np.ndarray | None = None
        for edge_gain in (() if texture_only else (1.0, 2.0)):
            try:
                candidate = _side_boundary(image, rows, x_est, span, side_sign, edge_gain=edge_gain)
            except ValueError:
                continue
            if abs(float(np.median(candidate[rows])) - x_est) <= raw_tol:
                fitted = candidate
                break
        if fitted is None:
            for edge_gain in (1.0, 2.0, 4.0):
                try:
                    candidate, _, _ = _side_boundary_pass(
                        act_full, rows, x_est, span, side_sign, side_sign, edge_gain=edge_gain,
                    )
                except ValueError:
                    continue
                if abs(float(np.median(candidate[rows])) - x_est) <= tex_tol:
                    fitted = candidate
                    break
        if fitted is None:
            raise ValueError("Texture side boundary could not be fitted reliably")
        sides.append(fitted)

    left, right = sides
    med_left = float(np.median(left[rows]))
    med_right = float(np.median(right[rows]))
    med_width = med_right - med_left
    if not calibration.supports_width(med_width):
        raise ValueError("Observed tube width is inconsistent with its calibration")
    widths = (right - left)[rows]
    if np.mean((0.8 * med_width <= widths) & (widths <= 1.2 * med_width)) < 0.95:
        raise ValueError("Observed tube width is inconsistent along its length")

    adjusted = replace(calibration, left=med_left, right=med_right, search_x=span)
    columns = np.arange(round(med_left) + 15, round(med_right) - 14)
    if columns.size < 20:
        raise ValueError("Calibrated silhouette is too small for end fitting")
    top_curve = _end_curve(image, adjusted, columns, adjusted.top, 1)
    bottom_curve = _end_curve(image, adjusted, columns, adjusted.bottom, -1)
    test_x = np.linspace(-1, 1, 33)
    lengths = np.polynomial.polynomial.polyval(test_x, bottom_curve - top_curve)
    if np.any(np.abs(lengths - (yb - yt)) > 2 * sy):
        raise ValueError("Observed tube length is inconsistent with its calibration")

    for array in (left, right, top_curve, bottom_curve):
        array.flags.writeable = False
    projection = _fit_projection_profile(left, right, rows)
    return BodyGeometry(left, right, float(top_curve[0]), float(bottom_curve[0]),
                        top_curve, bottom_curve, projection), adjusted


def _row_profiles(
    body: BodyGeometry, row_fraction: np.ndarray, trim: float,
) -> tuple[np.ndarray, np.ndarray]:
    y = body.top + trim + row_fraction * (body.bottom - body.top - 2 * trim)
    lower = np.clip(y.astype(np.intp), 0, len(body.left) - 2)
    fraction = y - lower.astype(np.float32)
    if body.projection_profile is not None:
        center, radius = body.projection_profile
        return (center[lower] + fraction * (center[lower + 1] - center[lower]),
                radius[lower] + fraction * (radius[lower + 1] - radius[lower]))
    left = body.left[lower] + fraction * (body.left[lower + 1] - body.left[lower])
    right = body.right[lower] + fraction * (body.right[lower + 1] - body.right[lower])
    return (left + right) * 0.5, (right - left) * 0.5


def _evaluate_curve(coordinate: np.ndarray, coefficients: np.ndarray) -> np.ndarray:
    result = coefficients[3] * coordinate
    result += coefficients[2]
    result *= coordinate
    result += coefficients[1]
    result *= coordinate
    result += coefficients[0]
    return result


def source_coordinates(
    body: BodyGeometry,
    calibration: CameraCalibration,
    projected_ratio: np.ndarray,
    output_rows: np.ndarray,
    trim: float,
) -> tuple[np.ndarray, np.ndarray]:
    """Return OpenCV remap grids for the supplied projection ratios and row fractions."""
    row_fraction = np.asarray(output_rows, dtype=np.float32)
    ratios = np.asarray(projected_ratio, dtype=np.float32)
    center, radius = _row_profiles(body, row_fraction, trim)
    map_x = radius[:, None] * ratios[None, :]
    map_x += center[:, None]
    normalized_x = map_x - calibration.center
    normalized_x /= calibration.radius
    start = _evaluate_curve(normalized_x, body.top_curve)
    start += trim
    map_y = _evaluate_curve(normalized_x, body.bottom_curve)
    map_y -= trim
    map_y -= start
    map_y *= row_fraction[:, None]
    map_y += start
    return map_x, map_y


def project_contour(
    points: np.ndarray,
    body: BodyGeometry,
    calibration: CameraCalibration,
    width: int,
    height: int,
    trim: float,
) -> tuple[np.ndarray, float]:
    """Map camera contour points to wrapped panorama pixels and report frontality."""
    x, y = np.asarray(points, dtype=np.float32).T
    normalized_x = (x - calibration.center) / calibration.radius
    start = _evaluate_curve(normalized_x, body.top_curve) + trim
    end = _evaluate_curve(normalized_x, body.bottom_curve) - trim
    row_fraction = (y - start) / (end - start)
    center, radius = _row_profiles(body, np.clip(row_fraction, 0, 1), trim)
    ratio = np.clip((x - center) / radius, -1, 1)

    # Rearranging the perspective model yields a sine with a phase offset.
    k = calibration.perspective
    s = np.float32(np.sqrt(1 - k * k))
    offset = k * ratio
    angle = np.arcsin(np.clip(ratio / np.hypot(s, offset), -1, 1)) - np.arctan2(offset, s)
    panorama_x = (calibration.phase + angle * (width / (2 * np.pi))) % width
    panorama_y = row_fraction * (height - 1)
    return np.column_stack((panorama_x, panorama_y)), float(np.cos(angle).mean())
