"""In-memory four-camera round tube unwrapping."""

from __future__ import annotations

import json
import math
from concurrent.futures import CancelledError, ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from enum import Enum
from importlib.resources import files
from pathlib import Path
from time import perf_counter
from typing import Sequence

import cv2
import numpy as np

from .geometry import (
    BodyGeometry, CameraCalibration, _row_profiles, locate_body_from_background, locate_body_from_texture,
    locate_body_with_fallback, project_contour, source_coordinates,
)
from .hole_blending import blend_holes
from .holes import Hole, HoleSettings, find_hole_groups, find_holes
from .ring_alignment import (
    AUTO_RING_CALIBRATION_ID, ProjectionReference, estimate_ring_alignment, has_cylindrical_pair_overlap,
)


class UnwrapStatus(str, Enum):
    OK = "ok"
    INVALID_INPUT = "invalid_input"
    REVIEW = "review"


@dataclass(frozen=True)
class PhaseCalibration:
    id: str
    width_fraction: tuple[float, float]
    phases: tuple[float, float, float, float]


@dataclass(frozen=True)
class Recipe:
    cameras: tuple[CameraCalibration, ...]
    input_shape: tuple[int, int]
    width: int
    height: int
    trim_px: float = 5.0
    blend_px: int = 12
    max_view_deg: float = 68.0
    hole_settings: HoleSettings = field(default_factory=HoleSettings)
    input_height_range: tuple[int, int] | None = None
    reference_size: tuple[int, int] | None = None  # Calibrated width/height, not an intermediate image.
    nominal_phase_calibration: PhaseCalibration | None = None
    input_widths: tuple[int, ...] | None = None  # Per-view sensor ROI in native pixels.
    projection_reference: ProjectionReference | None = None

    @property
    def reference_grid(self) -> tuple[int, int]:
        return (self.width, self.height) if self.reference_size is None else self.reference_size

    @property
    def output_scale(self) -> tuple[float, float]:
        w, h = self.reference_grid
        # X is periodic; Y includes both end rows.
        return self.width / w, (self.height - 1) / (h - 1)

    @classmethod
    def sample(cls) -> Recipe:
        return cls._from_data(json.loads(files(__package__).joinpath("sample_recipe.json").read_text(encoding="utf-8")))

    @classmethod
    def from_json(cls, path: str | Path) -> Recipe:
        return cls._from_data(json.loads(Path(path).read_text(encoding="utf-8")))

    @classmethod
    def _from_data(cls, data: dict) -> Recipe:
        calibration = data.get("nominal_phase_calibration")
        reference = data.get("projection_reference")
        return cls(
            cameras=tuple(CameraCalibration(**camera) for camera in data["cameras"]),
            input_shape=tuple(data["input_shape"]),
            width=data["width"],
            height=data["height"],
            reference_size=tuple(data["reference_size"]) if data.get("reference_size") is not None else None,
            trim_px=data.get("trim_px", 5.0),
            blend_px=data.get("blend_px", 12),
            max_view_deg=data.get("max_view_deg", 68.0),
            hole_settings=HoleSettings(**data.get("hole_settings", {})),
            input_height_range=(tuple(data["input_height_range"])
                                if "input_height_range" in data else None),
            nominal_phase_calibration=PhaseCalibration(**calibration) if calibration is not None else None,
            projection_reference=ProjectionReference(**reference) if reference is not None else None,
        )


@dataclass(frozen=True)
class UnwrapResult:
    status: UnwrapStatus
    image: np.ndarray | None = None
    valid_mask: np.ndarray | None = None
    source_camera: np.ndarray | None = None
    holes: tuple[Hole, ...] = ()
    message: str = ""
    elapsed_ms: float = 0.0
    camera_bounds: tuple[tuple[float, float, float, float], ...] = ()
    phase_calibration_id: str | None = None
    projection_info: dict | None = None
    allow_face_fallback: bool = False


@dataclass(frozen=True)
class _View:
    columns: np.ndarray
    ratio: np.ndarray
    local_column: np.ndarray
    primary_spans: tuple[tuple[slice, slice], ...]


def _lost_scan_rows(frame: np.ndarray, body: BodyGeometry) -> bool:
    """Detect full-width dropouts inside a tube, never a local highlight."""
    region = frame[round(body.top) + 1:round(body.bottom)]
    # Shortlist runs by sampling columns. Confirm on every sensor pixel.
    def has_gap(rows):
        empty = (rows.max(axis=1) == 0) | (rows.min(axis=1) == 255)
        # Sixteen missing lines between two valid positions, including both ends.
        positions = np.flatnonzero(np.r_[True, ~empty, True])
        return bool(np.any(np.diff(positions) > 16))

    return has_gap(region[:, ::32]) and has_gap(region)


def _primary_spans(columns: np.ndarray, local: np.ndarray) -> tuple[tuple[slice, slice], ...]:
    runs = np.split(columns, np.flatnonzero(np.diff(columns) != 1) + 1)
    return tuple((slice(run[0], run[-1] + 1), slice(local[run[0]], local[run[-1]] + 1))
                 for run in runs if run.size)


def _run_parallel(executor: ThreadPoolExecutor | None, fn, count: int) -> list:
    """Run fn(0..count-1) with calling thread taking 0 and executor taking 1..count-1, preserving index order."""
    if executor is None or count <= 1:
        return [fn(i) for i in range(count)]
    futures = {}
    for i in range(1, count):
        try:
            futures[i] = executor.submit(fn, i)
        except RuntimeError:
            break
    try:
        results = [None] * count
        results[0] = fn(0)
        for i in range(1, count):
            fut = futures.get(i)
            if fut is not None:
                try:
                    results[i] = fut.result()
                except CancelledError:
                    results[i] = fn(i)
            else:
                results[i] = fn(i)
        return results
    finally:
        for fut in futures.values():
            if not fut.done():
                try:
                    fut.exception()
                except CancelledError:
                    pass


class TubeUnwrapper:
    """Process a group in camera order. Reuse the instance for subsequent groups."""

    def __init__(self, recipe: Recipe):
        self.recipe = recipe
        self._validate_recipe()
        axis = np.arange(recipe.width, dtype=np.float32)
        sx, _ = recipe.output_scale
        phases = np.array([camera.phase * sx for camera in recipe.cameras], dtype=np.float32)
        offset = (axis - phases[:, None] + recipe.width / 2) % recipe.width - recipe.width / 2
        angles = offset * np.float32(2 * np.pi / recipe.width)
        distances = np.abs(offset)
        rank = np.argsort(distances, axis=0, kind="stable")
        self._primary, self._secondary = rank[0], rank[1]
        best = np.take_along_axis(np.abs(angles), self._primary[None, :], axis=0)[0]
        limit = np.deg2rad(recipe.max_view_deg)
        if np.any(best > limit):
            raise ValueError("Camera recipe has gaps in circumferential coverage")
        self._alpha = np.zeros(recipe.width, dtype=np.float32)
        if recipe.blend_px:
            nearest = np.take_along_axis(distances, rank[:2], axis=0)
            weight = np.clip(1 - (nearest[1] - nearest[0]) / (2 * recipe.blend_px), 0, 1)
            alternate = np.take_along_axis(np.abs(angles), self._secondary[None, :], axis=0)[0]
            self._alpha = 0.5 * weight * (alternate <= limit)
        self._views = []
        for i, (camera, theta) in enumerate(zip(recipe.cameras, angles)):
            columns = np.flatnonzero(np.abs(theta) <= limit)
            active = theta[columns]
            k = camera.perspective
            ratio = np.sqrt(1 - k*k) * np.sin(active) / (1 - k*np.cos(active))
            local = np.full(recipe.width, -1, dtype=np.int32)
            local[columns] = np.arange(len(columns), dtype=np.int32)
            spans = _primary_spans(np.flatnonzero(self._primary == i), local)
            self._views.append(_View(columns, ratio.astype(np.float32), local, spans))
        self._rows = np.linspace(0, 1, recipe.height, dtype=np.float32)

    def _validate_recipe(self) -> None:
        r = self.recipe
        if len(r.cameras) != 4 or len(r.input_shape) != 2:
            raise ValueError("Recipe must specify four cameras and one input shape (height, width)")
        if len(r.reference_grid) != 2:
            raise ValueError("Reference grid must have two dimensions")
        dimensions = (*r.input_shape, r.width, r.height, *r.reference_grid)
        if any(not isinstance(value, int) or not 1 < value < 32767 for value in dimensions):
            raise ValueError("Input and output dimensions must be integers between 2 and 32766")
        if r.input_widths is not None and (
            len(r.input_widths) != 4 or any(not isinstance(w, int) or not r.input_shape[1] <= w < 32767
                                            for w in r.input_widths)
        ):
            raise ValueError("Expected four camera widths at least as wide as the calibrated ROI")
        if r.input_height_range is not None:
            bounds = r.input_height_range
            if (len(bounds) != 2 or any(not isinstance(value, int) for value in bounds)
                    or not 1 < bounds[0] <= r.input_shape[0] <= bounds[1] < 32767):
                raise ValueError("input_height_range must contain the nominal input height")
        if not isinstance(r.blend_px, int) or not 0 <= r.blend_px < r.width / 8:
            raise ValueError("blend_px must be a nonnegative integer smaller than width/8")
        if not math.isfinite(r.trim_px) or r.trim_px < 0 or not 0 < r.max_view_deg < 90:
            raise ValueError("Invalid trim or view angle")
        profile = r.nominal_phase_calibration
        if profile is not None:
            if (not isinstance(profile.id, str) or not profile.id.strip() or len(profile.width_fraction) != 2
                    or not all(map(math.isfinite, profile.width_fraction))
                    or not 0 < profile.width_fraction[0] <= 1 <= profile.width_fraction[1]
                    or len(profile.phases) != len(r.cameras)
                    or not all(0 <= phase < r.reference_grid[0] for phase in profile.phases)):
                raise ValueError("Invalid nominal camera phase calibration")
        for c in r.cameras:
            values = (c.left, c.right, c.top, c.bottom, c.phase, c.perspective)
            if not all(map(math.isfinite, values)) or not 0 <= c.phase < r.reference_grid[0]:
                raise ValueError("Invalid camera coordinates or phase")
            if not (0 <= c.left < c.right < r.input_shape[1]
                    and 0 <= c.top < c.bottom < r.input_shape[0]
                    and 0 <= c.perspective < math.cos(math.radians(r.max_view_deg))
                    and c.bottom - c.top > 2 * r.trim_px):
                raise ValueError("Invalid camera silhouette bounds or perspective")

    def process(
        self,
        frames: Sequence[np.ndarray],
        *,
        localization_executor: ThreadPoolExecutor | None = None,
        localization_frames: Sequence[np.ndarray] | None = None,
        body_profiles: Sequence[tuple[BodyGeometry, CameraCalibration]] | None = None,
    ) -> UnwrapResult:
        """Accept four uint8 Mono8 or BGR arrays. OK reports processing, not part acceptance."""
        started = perf_counter()

        def failure(status: UnwrapStatus, message: str) -> UnwrapResult:
            return UnwrapResult(status, message=message, elapsed_ms=(perf_counter()-started)*1000)

        if isinstance(frames, np.ndarray) or not hasattr(frames, "__len__") or len(frames) != 4:
            return failure(UnwrapStatus.INVALID_INPUT, "Expected four camera frames in recipe order")
        gray = []
        nominal_height, width = self.recipe.input_shape
        min_height, max_height = self.recipe.input_height_range or (nominal_height, nominal_height)
        sensor_widths = self.recipe.input_widths or (width,) * 4
        for index, frame in enumerate(frames, 1):
            if (not isinstance(frame, np.ndarray) or frame.dtype != np.uint8
                    or frame.ndim not in (2, 3) or frame.shape[1] != sensor_widths[index - 1]
                    or not min_height <= frame.shape[0] <= max_height
                    or (frame.ndim == 3 and frame.shape[2] != 3)):
                return failure(UnwrapStatus.INVALID_INPUT, f"Camera {index}: unexpected shape or pixel format")
            gray.append(frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))

        if localization_frames is None:
            loc_gray = gray
        else:
            if (isinstance(localization_frames, np.ndarray)
                    or not hasattr(localization_frames, "__len__")
                    or len(localization_frames) != 4):
                return failure(UnwrapStatus.INVALID_INPUT, "Expected four localization frames in recipe order")
            loc_gray = []
            for index, (frame, ref) in enumerate(zip(localization_frames, gray, strict=True), 1):
                if (not isinstance(frame, np.ndarray) or frame.dtype != np.uint8
                        or frame.ndim not in (2, 3) or frame.shape[:2] != ref.shape
                        or (frame.ndim == 3 and frame.shape[2] != 3)):
                    return failure(UnwrapStatus.INVALID_INPUT,
                                   f"Camera {index}: unexpected localization shape or pixel format")
                loc_gray.append(frame if frame.ndim == 2 else cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY))

        if body_profiles is not None and len(body_profiles) != 4:
            return failure(UnwrapStatus.INVALID_INPUT, "Expected four body profiles in camera order")

        r = self.recipe
        ref_w, ref_h = r.reference_grid
        reference = r.projection_reference
        if reference is not None and not reference.matches_grid(ref_w, sensor_widths):
            reference = None

        def initial_location(i: int):
            if body_profiles is not None:
                return (*body_profiles[i], None)
            frame, camera = loc_gray[i], self.recipe.cameras[i]
            try:
                return (*locate_body_with_fallback(frame, camera), None)
            except ValueError as exc:
                try:
                    return (*locate_body_from_background(frame, camera), "bg")
                except ValueError as bg_exc:
                    try:
                        return (*locate_body_from_texture(frame, camera), "texture")
                    except ValueError as tex_exc:
                        raise ValueError(
                            f"Camera {i + 1} (cam_{i * 90}): {exc}，背景分割失败: {bg_exc}，纹理定位失败: {tex_exc}"
                        ) from tex_exc

        def locate_one(i: int):
            original = initial_location(i)
            if reference is None or not reference.unstable_sides(original[0], i):
                return original
            # Check the motion of the wall independently of the intensity edge.
            # Use the measured silhouette only if both flanks are now stable.
            try:
                body, camera = locate_body_from_texture(loc_gray[i], r.cameras[i], texture_only=True)
            except ValueError:
                return original
            if not reference.accepts_texture(body, original[0], i):
                return original
            return body, camera, "texture"

        try:
            located = _run_parallel(localization_executor, locate_one, 4)
        except ValueError as exc:
            return replace(failure(UnwrapStatus.REVIEW, str(exc)), allow_face_fallback=True)
        geometries, cameras, recovered = zip(*located, strict=True)
        for i, body in enumerate(geometries):
            if _lost_scan_rows(loc_gray[i], body):
                return failure(UnwrapStatus.REVIEW, f"cam_{90*i} 管身内连续整行全黑或全白，请检查采集并重拍")
        bg_views = [f"cam_{i * 90}" for i, mode in enumerate(recovered) if mode == "bg"]
        tex_views = [f"cam_{i * 90}" for i, mode in enumerate(recovered) if mode == "texture"]
        parts = []
        if bg_views:
            parts.append("背景差分定位: " + ", ".join(bg_views))
        if tex_views:
            parts.append("纹理定位: " + ", ".join(tex_views))
        message = "；".join(parts)

        projection = self
        phase_calibration_id = None
        phases_updated = False
        profile = r.nominal_phase_calibration
        if profile is not None:
            # Evaluate projected silhouette width on the same central rows in every view.
            fractions = np.linspace(.2, .8, 9, dtype=np.float32)
            widths = [np.median(_row_profiles(body, fractions, r.trim_px)[1]) / nominal.radius
                      for body, nominal in zip(geometries, r.cameras, strict=True)]
            low, high = profile.width_fraction
            if all(low <= width <= high for width in widths):
                cameras = tuple(replace(camera, phase=phase)
                                for camera, phase in zip(cameras, profile.phases, strict=True))
                phase_calibration_id = profile.id
                phases_updated = True
        aligned = estimate_ring_alignment(
            gray, geometries, cameras, r.cameras, ref_w, r.trim_px, r.max_view_deg,
        )
        # The contour and overlap thresholds are calibrated on contrast-adjusted
        # frames. Sample the panorama from the original pixels only for a verified
        # optical reference that requests it. Other pipe families keep their LUT.
        surface_frames = gray
        projection_info = None
        needs_reference = (reference is not None and reference.raw_surface
                           and reference.expects_reference(geometries))
        # A weak overlap must never silently resurrect a reversed legacy recipe.
        phases = aligned.phases if aligned is not None else tuple(c.phase for c in cameras)
        if reference is not None and not reference.same_order(phases):
            # A four-sided flat/square tube does not match the calibrated round-tube
            # diameters and has no cylindrical flank overlap between orthogonal faces.
            # Keep rejecting it for cylindrical unwrapping, but allow flat-face fallback.
            allow_flat = (
                aligned is None
                and not needs_reference
                and not has_cylindrical_pair_overlap(
                    gray, geometries, cameras, r.cameras, ref_w, r.trim_px, r.max_view_deg,
                )
            )
            return replace(
                failure(UnwrapStatus.REVIEW, "四路环向顺序与工位标定不符，无法确认拼接，请复核原图"),
                allow_face_fallback=allow_flat,
            )
        if needs_reference and aligned is None:
            return failure(UnwrapStatus.REVIEW, "管径符合工位参考，但未确认四路重叠，请检查标定和原图")
        if aligned is not None:
            if reference is not None:
                stabilized = reference.apply(aligned, geometries, ref_w, sensor_widths)
                if needs_reference and stabilized is None:
                    return failure(UnwrapStatus.REVIEW, "管径符合工位参考，但相位或轮廓不可靠，请检查标定和原图")
                projection_info = {
                    "reference": reference.id, "applied": stabilized is not None,
                    "texture_views": tex_views,
                    "raw_surface": stabilized is not None and reference.raw_surface,
                    "measured_phases": [round(p, 3) for p in aligned.phases],
                    "measured_perspective": round(aligned.perspective, 6),
                    "pair_correlations": [round(v, 4) for v in aligned.pair_correlations],
                }
                if stabilized is not None:
                    if reference.raw_surface:
                        surface_frames = loc_gray
                    geometries, aligned, diameters = stabilized
                    projection_info.update(measured_diameters=diameters, phases=list(reference.phases),
                                           perspective=reference.perspective, diameters=list(reference.diameters))
            cameras = tuple(
                replace(camera, phase=phase, perspective=aligned.perspective)
                for camera, phase in zip(cameras, aligned.phases, strict=True)
            )
            phase_calibration_id = AUTO_RING_CALIBRATION_ID
            phases_updated = True
        if phases_updated:
            projection = TubeUnwrapper(replace(r, cameras=cameras, nominal_phase_calibration=None))

        def project(camera_index: int, points: np.ndarray) -> tuple[np.ndarray, float]:
            return project_contour(points, geometries[camera_index], cameras[camera_index],
                                   ref_w, ref_h, r.trim_px)

        # Group/clamp the few contours at calibrated coordinates, not at integer output rows.
        # Otherwise the last output pixel can admit a contour outside the calibrated pipe end.
        holes, alternates = find_hole_groups(
            gray, geometries, project, ref_w, ref_h,
            settings=r.hole_settings, executor=localization_executor,
        )
        if (r.width, r.height) != (ref_w, ref_h):
            sx, sy = r.output_scale
            holes = tuple(h.scaled(sx, sy) for h in holes)
            alternates = tuple(tuple(h.scaled(sx, sy) for h in group) for group in alternates)

        def remap_one(i: int) -> np.ndarray:
            frame, body, camera, view = surface_frames[i], geometries[i], cameras[i], projection._views[i]
            strip = np.empty((r.height, view.columns.size), dtype=np.uint8)
            for start in range(0, r.height, 256):
                rows = slice(start, start + 256)
                map_x, map_y = source_coordinates(body, camera, view.ratio, projection._rows[rows], r.trim_px)
                if (not 0 <= map_x.min() <= map_x.max() <= frame.shape[1]-1
                        or not 0 <= map_y.min() <= map_y.max() <= frame.shape[0]-1):
                    raise ValueError(f"Camera {i + 1}: estimated mapping falls outside image")
                cv2.remap(frame, map_x, map_y, cv2.INTER_LINEAR, dst=strip[rows])
            return strip

        try:
            strips = _run_parallel(localization_executor, remap_one, 4)
        except ValueError as exc:
            return failure(UnwrapStatus.REVIEW, str(exc))
        image, source = projection._assemble(strips, holes, alternates)
        valid = np.ones_like(image, dtype=bool)
        camera_bounds = tuple((c.left, c.right, c.top, c.bottom) for c in cameras)
        return UnwrapResult(UnwrapStatus.OK, image, valid, source, holes, message=message,
                            elapsed_ms=(perf_counter()-started)*1000, camera_bounds=camera_bounds,
                            phase_calibration_id=phase_calibration_id, projection_info=projection_info)

    def _assemble(
        self, strips: list[np.ndarray], holes: tuple[Hole, ...],
        alternate_contours: tuple[tuple[Hole, ...], ...] = (),
    ) -> tuple[np.ndarray, np.ndarray]:
        r = self.recipe
        image = np.empty((r.height, r.width), dtype=np.uint8)
        source = np.broadcast_to(self._primary + 1, image.shape).astype(np.uint8)
        for i, view in enumerate(self._views):
            for columns, local in view.primary_spans:
                image[:, columns] = strips[i][:, local]
        for i, view in enumerate(self._views):
            columns = np.flatnonzero((self._secondary == i) & (self._alpha > 0))
            if columns.size:
                alpha = self._alpha[columns]
                mix = image[:, columns] * (1-alpha) + strips[i][:, view.local_column[columns]] * alpha
                image[:, columns] = np.rint(mix).astype(np.uint8)

        blend_holes(image, source, strips, tuple(view.local_column for view in self._views),
                    self._primary, self._alpha, holes, alternate_contours,
                    r.hole_settings.dark_threshold, output_scale=r.output_scale)
        return image, source
