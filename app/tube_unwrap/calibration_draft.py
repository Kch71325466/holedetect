"""Operator-approved round-pipe calibration sets and a bounded, unsaved sample tray."""
from __future__ import annotations

from dataclasses import asdict
import math
from statistics import median
import uuid

from .ring_alignment import (
    AUTO_RING_CALIBRATION_ID, ProjectionReference, _REFERENCE_WIDTH_TOL,
    _RECIPE_MAX_DELTA_DIFF_PX, _RECIPE_MAX_PERSPECTIVE_DIFF,
)

MAX_SAMPLES = 20
PROFILE_PREFIX = 'cal:'
STATION_PROFILE_PREFIX = PROFILE_PREFIX + 'station:'


def _delta(a, b, period):
    return (a - b + period / 2) % period - period / 2


def _number(value):
    return type(value) in (int, float) and -1e7 < value < 1e7 and math.isfinite(value)


def read_reference(value, station=None):
    if not isinstance(value, dict):
        raise ValueError('缺少圆管标定参数')
    for field in ('diameters', 'phases'):
        values = value.get(field)
        if not isinstance(values, (list, tuple)) or len(values) != 4 or not all(map(_number, values)):
            raise ValueError('请填写四路有效的成像宽度和相位')
    if not _number(value.get('perspective')) or not .04 <= value['perspective'] <= .25:
        raise ValueError('透视系数应在 0.04 到 0.25 之间')
    if station is not None:
        value = dict(value, id=station.id, input_width=station.input_width, reference_width=station.reference_width)
    if (not isinstance(value.get('id'), str) or type(value.get('input_width')) is not int
            or type(value.get('reference_width')) is not int or type(value.get('raw_surface')) is not bool):
        raise ValueError('工位、网格或灰度模式无效')
    try:
        ref = ProjectionReference(**value)
    except (TypeError, ValueError) as exc:
        raise ValueError('成像宽度或相位超出当前工位范围') from exc
    w = ref.reference_width
    steps = [_delta(ref.phases[(i + 1) % 4], p, w) for i, p in enumerate(ref.phases)]
    if not (all(.2 * w < step < .3 * w for step in steps)
            or all(-.3 * w < step < -.2 * w for step in steps)):
        raise ValueError('四路相位应沿同一方向成环，相邻视角须在 72° 到 108° 之间')
    if station is not None and (not station.same_order(ref.phases) or
            abs(_delta(ref.phases[0], station.phases[0], w)) > _RECIPE_MAX_DELTA_DIFF_PX):
        raise ValueError('相机顺序或 0° 起点与当前工位不一致')
    return ref


def compatible(a, b):
    return (a.id == b.id and a.reference_width == b.reference_width and a.input_width == b.input_width
            and a.raw_surface == b.raw_surface and abs(a.perspective - b.perspective) <= _RECIPE_MAX_PERSPECTIVE_DIFF
            and all(abs(x / y - 1) <= _REFERENCE_WIDTH_TOL for x, y in zip(a.diameters, b.diameters))
            and all(abs(_delta(x, y, a.reference_width)) <= _RECIPE_MAX_DELTA_DIFF_PX
                    for x, y in zip(a.phases, b.phases)))


def observation(info):
    if (not isinstance(info.get('pipe_id'), str) or not info['pipe_id']
            or info['pipe_id'].startswith('incomplete_') or info.get('failure_reason')
            or info.get('phase_calibration_id') != AUTO_RING_CALIBRATION_ID):
        raise ValueError('只接受完整、已确认环向重叠的圆管')
    loc = info.get('body_localization')
    projection = loc.get('projection') if isinstance(loc, dict) else None
    sample = projection.get('sample') if isinstance(projection, dict) else None
    if not sample:
        raise ValueError('无可靠的四路实测标定，请检查轮廓、反光或重新采集')
    return read_reference(sample)


def _median_ref(refs):
    # Unwrap around one measured angle, not the arbitrary grid origin.
    first = refs[0]
    w = first.reference_width
    phases = [(p + median(_delta(r.phases[i], p, w) for r in refs)) % w
              for i, p in enumerate(first.phases)]
    return read_reference(dict(diameters=[median(t) for t in zip(*(r.diameters for r in refs))],
                               phases=phases, perspective=median(r.perspective for r in refs),
                               raw_surface=first.raw_surface), first)


def consensus(samples):
    """Require an unambiguous majority before aggregating; a tie is not a calibration."""
    if not samples:
        return None, set()
    groups = {frozenset(k for k, other in samples.items() if compatible(other, r) and compatible(r, other))
              for r in samples.values()}
    size = max(map(len, groups))
    best = [keys for keys in groups if len(keys) == size]
    if len(best) != 1 or 2 * size <= len(samples):
        return None, set()
    keys = best[0]
    try:
        ref = _median_ref([r for k, r in samples.items() if k in keys])
    except ValueError:
        return None, set()
    if not all(compatible(samples[k], ref) for k in keys):
        return None, set()
    return ref, keys


def profile_history(profiles, templates):
    result = []
    for key, profile in profiles.items():
        if (not isinstance(key, str) or not key.startswith(PROFILE_PREFIX) or profile.get('id') != key
                or not isinstance(profile.get('name'), str) or not profile['name'].strip()):
            raise ValueError('圆管标定方案无效')
        result.append((key, read_reference(profile.get('reference'))))
    for template in templates:
        if 'round_profile_id' in template and (template['round_profile_id'] not in profiles
                or template.get('phase_calibration_id') != AUTO_RING_CALIBRATION_ID):
            raise ValueError('模板引用了无效的圆管标定方案')
    return tuple(result)


class CalibrationDraft:
    """The coordinator owns the lock. No images, hole coordinates or verdicts are retained here."""
    def __init__(self):
        self.rows = {}
        self.remaining = 0
        self.revision = uuid.uuid4().hex

    def check(self, body):
        if body.get('revision') != self.revision:
            raise RuntimeError('本轮标定已更新，请刷新样本后重试')

    def change(self):
        self.revision = uuid.uuid4().hex

    def add(self, info, station, folder=None, *, capture=False):
        if len(self.rows) >= MAX_SAMPLES:
            raise ValueError(f'每轮最多 {MAX_SAMPLES} 组，请先保存或清空')
        key = info.get('pipe_id') or '未完成-' + uuid.uuid4().hex[:8]
        if key in self.rows:
            if capture:
                return
            raise ValueError('这次采集已加入，每个批次只能使用一次')
        error = ''
        try:
            ref = observation(info)
            if (ref.id != station.id or ref.reference_width != station.reference_width
                    or ref.input_width != station.input_width):
                raise ValueError('采集工位或相机图像宽度与当前设置不符')
            read_reference(asdict(ref), station)
        except ValueError as exc:
            if not capture:
                raise
            ref, error = None, str(exc)
        self.rows[key] = (ref, folder, error)
        self.change()

    def result(self):
        return consensus({k: row[0] for k, row in self.rows.items() if row[0] is not None})

    def view(self, station):
        ref, kept = self.result()
        rows = []
        for key, (sample, _, error) in self.rows.items():
            rows.append(dict(pipe_id=key, measurement=asdict(sample) if sample else None, used=key in kept,
                             reason=error or ('' if key in kept else '与多数样本不符' if kept else '未形成一致组')))
        return dict(revision=self.revision, station=asdict(station), remaining=self.remaining, rows=rows,
                    recommended=asdict(ref) if ref else None, used=len(kept), limit=MAX_SAMPLES)

    def build(self, body, station):
        name = body.get('name')
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError('标定名称需要 1 至 60 个字符')
        mm = body.get('diameter_mm')
        if mm is not None and not (_number(mm) and mm > 0):
            raise ValueError('公称外径应为正数，未知时可留空')
        ref, kept = self.result()
        manual = body.get('method') == 'manual'
        if manual:
            ref = read_reference(body.get('values'), station)
            if kept and not all(compatible(self.rows[k][0], ref) for k in kept):
                raise ValueError('输入参数与采集值偏差过大，请检查参数或清空样本后单独录入')
        elif body.get('method') != 'median' or ref is None:
            raise ValueError('没有一致的有效标定，请补采同规格样管或移除异常组')
        if self.rows and not kept:
            raise ValueError('本轮样本无法形成一致组，请补采或清空后手动输入')
        if len(kept) != len(self.rows) and body.get('accept_exclusions') is not True:
            raise ValueError('请先确认排除异常样本')
        return dict(id=PROFILE_PREFIX + uuid.uuid4().hex, name=name.strip(), diameter_mm=mm,
                    method=body['method'], reference=asdict(ref),
                    sample_ids=[k for k in self.rows if k in kept], excluded=len(self.rows) - len(kept))
