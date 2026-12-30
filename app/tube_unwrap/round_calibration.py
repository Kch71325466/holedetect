"""Round-tube optics only. A template contributes a measurement, never its hole pattern."""
from __future__ import annotations

from dataclasses import asdict, replace
from typing import Iterable, Sequence

import numpy as np

from .calibration_draft import PROFILE_PREFIX, STATION_PROFILE_PREFIX
from .geometry import BodyGeometry
from .ring_alignment import (
    AUTO_RING_CALIBRATION_ID, ProjectionReference, RingAlignment,
    _REFERENCE_WIDTH_TOL, _RECIPE_MAX_DELTA_DIFF_PX, _RECIPE_MAX_PERSPECTIVE_DIFF,
)

# One independent observation per explicitly enrolled capture. The reference ID
# identifies the station/ROI revision, not the product or the panorama cut.
RoundHistory = tuple[tuple[str, ProjectionReference], ...]


def sample_reference(data: dict) -> ProjectionReference | None:
    """Read the optional versioned sample on a template; old templates have none."""
    if data.get('phase_calibration_id') != AUTO_RING_CALIBRATION_ID:
        return None
    saved = data.get('round_calibration')
    if saved is None:
        return None
    try:
        ref = ProjectionReference(**saved)
        if (not isinstance(ref.id, str) or type(ref.input_width) is not int
                or type(ref.reference_width) is not int):
            raise ValueError
        return ref
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError('圆管标定样本格式错误，请检查模板设置') from exc


def enrolled_references(templates: Iterable[dict]) -> RoundHistory:
    samples = {}
    for item in templates:
        ref = sample_reference(item)
        if ref is not None:
            samples[item['pipe_id']] = ref
    return tuple(samples.items())


def _measure(bodies: Sequence[BodyGeometry]) -> tuple[np.ndarray | None, bool]:
    """Measure before applying any prior. Exclude both pipe ends as in reference.apply."""
    medians = []
    stable = True
    for body in bodies:
        lo, hi = round(body.top) + 105, round(body.bottom) - 105
        if lo < 0 or hi > len(body.left) or hi - lo < 256:
            return None, False
        widths = body.right[lo:hi] - body.left[lo:hi]
        median = float(np.median(widths))
        if not np.isfinite(median) or median < 32:
            return None, False
        stable &= bool(np.mean(np.abs(widths / median - 1) <= .06) >= .93)
        medians.append(median)
    return np.array(medians), stable


def flank_reference(station: ProjectionReference, history: RoundHistory, bodies: Sequence[BodyGeometry]):
    """Seed an independent texture retry only when all four coarse widths fit."""
    if not history:
        return station
    widths, _ = _measure(bodies)
    if widths is None or np.all(np.abs(widths / station.diameters - 1) <= _REFERENCE_WIDTH_TOL):
        return station
    best, distance = station, .06
    for _, ref in history:
        if ref.id != station.id or not ref.matches_grid(station.reference_width, (station.input_width,) * 4):
            continue
        error = float(np.max(np.abs(widths / ref.diameters - 1)))
        if error < distance:
            best, distance = ref, error
    return best


def _blend(live: ProjectionReference, refs: list[ProjectionReference]) -> tuple[ProjectionReference, float]:
    # Never average phases across the wrap (e.g. columns 1535 and 1). Even a
    # large library has at most three votes against the current measurement.
    w = live.reference_width
    phases = np.array(live.phases)
    offsets = (np.array([r.phases for r in refs]) - phases + w/2) % w - w/2
    diameters = np.array(live.diameters)
    ratios = np.array([r.diameters for r in refs]) / diameters
    perspectives = np.array([r.perspective for r in refs])
    if (np.any(np.ptp(ratios, axis=0) > _REFERENCE_WIDTH_TOL)
            or np.any(np.ptp(offsets, axis=0) > _RECIPE_MAX_DELTA_DIFF_PX)
            or np.ptp(perspectives) > _RECIPE_MAX_PERSPECTIVE_DIFF
            or len({r.raw_surface for r in refs}) != 1):
        raise ValueError('相近管径的历史标定相互冲突，请核对样管和相机设置')
    weight = 1 - 1 / (1 + min(len(refs), 3))
    # Bound the correction in native units, not the selected display resolution.
    shift = np.clip(weight * np.median(offsets, axis=0), -4., 4.)
    scale = np.clip(weight * (np.median(ratios, axis=0) - 1), -.006, .006)
    dk = np.clip(weight * (np.median(perspectives) - live.perspective), -.006, .006)
    return replace(live, phases=tuple(map(float, (phases + shift) % w)),
                   perspective=float(live.perspective + dk), raw_surface=refs[0].raw_surface,
                   diameters=tuple(map(float, diameters * (1 + scale)))), weight


def resolve_projection(station: ProjectionReference, history: RoundHistory, ring: RingAlignment,
                       bodies: Sequence[BodyGeometry], sensor_widths: Sequence[int],
                       needs_station: bool, texture_views: list[str]):
    """Choose optical geometry only after a successful independent circular solve."""
    ref_w = station.reference_width
    widths, stable = _measure(bodies)
    info = dict(reference=station.id, applied=False, strategy='live', raw_surface=False,
                texture_views=texture_views, history_sources=[], history_weight=0.,
                measured_phases=[round(p, 3) for p in ring.phases],
                measured_perspective=round(ring.perspective, 6),
                pair_correlations=[round(v, 4) for v in ring.pair_correlations])
    if widths is None or np.any(widths >= station.input_width):
        if needs_station:
            raise ValueError('管径符合工位参考，但轮廓不完整，请检查标定和原图')
        return bodies, ring, info
    info['measured_diameters'] = widths.round(2).tolist()
    live = replace(station, diameters=tuple(map(float, widths)), phases=ring.phases,
                   perspective=ring.perspective, raw_surface=False)
    strong = (stable and ring.ring_score >= 1.8 and min(ring.pair_correlations) >= .35
              and live.accepts_ring(ring))
    station_ratio = widths / station.diameters
    station_size = bool(np.all(np.abs(station_ratio - 1) <= _REFERENCE_WIDTH_TOL))
    # All four views must shrink together. A single bad flank is not a new
    # diameter. Never promote weak evidence by scaling a rejected station fit.
    adjacent = (needs_station and strong and np.all(station_ratio < 1 - _REFERENCE_WIDTH_TOL)
                and np.ptp(station_ratio) <= .015)
    if needs_station and not (station_size or adjacent):
        raise ValueError('管径接近工位参考，但四路宽度或重叠不一致，请检查标定和原图')
    if needs_station and not station.accepts_ring(ring):
        raise ValueError('管径符合工位参考，但相位或轮廓不可靠，请检查标定和原图')

    info['requires_round_template'] = bool(adjacent)
    matches = []
    partial = False
    for source, prior in history:
        # An explicitly linked station snapshot must still be the current recipe.
        if source.startswith(STATION_PROFILE_PREFIX) and prior != station:
            continue
        if prior.id != station.id or not prior.matches_grid(ref_w, sensor_widths):
            continue
        close = np.abs(widths / prior.diameters - 1) <= _REFERENCE_WIDTH_TOL
        if close.all():
            if not stable or not prior.accepts_ring(ring):
                raise ValueError('圆管实测轮廓、相位或透视与历史标定不一致，请复核原图')
            matches.append(prior)
            info['history_sources'].append(source)
        elif close.sum() == 3:
            partial = True

    # A named solution is already a group estimate. Do not give its original
    # template samples a second vote. Bound templates supply just their plan.
    plans = [r for key, r in zip(info['history_sources'], matches)
             if key.startswith(PROFILE_PREFIX) and not key.startswith(STATION_PROFILE_PREFIX)]
    selected = None
    if plans:
        selected, info['history_weight'] = _blend(live, plans)
        info['strategy'] = 'history_blend'
    elif station_size:
        # Existing validated diameter: let the samples veto a bad fit, but do
        # not reintroduce capture-to-capture angular jitter into the station grid.
        selected = station
        info['strategy'] = 'station_checked' if matches else 'station'
    elif matches:
        selected, info['history_weight'] = _blend(live, matches)
        info['strategy'] = 'history_blend'
    elif partial:
        raise ValueError('仅三路符合历史圆管标定，请检查另一相机的轮廓和原图')
    elif adjacent:
        # A first sample of a smaller size: keep the measured scale instead of
        # expanding the pipe back to the larger station diameter.
        scale = float(np.median(station_ratio))
        prior = replace(station, diameters=tuple(d * scale for d in station.diameters),
                        perspective=station.perspective * scale)
        selected, info['history_weight'] = _blend(live, [prior])
        info['strategy'] = 'station_scaled'
    if selected is not None:
        result = selected.apply(ring, bodies, ref_w, sensor_widths)
        if result is None:
            raise ValueError('圆管标定校验未通过，请核对四路轮廓和重叠区域')
        bodies, ring, _ = result
        info.update(applied=True, raw_surface=selected.raw_surface, phases=list(selected.phases),
                    perspective=selected.perspective, diameters=list(selected.diameters))
    if strong:
        # Do not feed the fused values back into the next enrollment.
        info['sample'] = asdict(replace(live, raw_surface=info['raw_surface']))
    return bodies, ring, info
