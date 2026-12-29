"""Auxiliary multi-scale surface defect detection (frozen hole model + multi-branch surface suite).

Branch A (native 1152x7500, 45 tiles of 640x640, GPU TensorRT-RTX / CUDA ONNX / CPU ONNX):
- `slug_retained` (孔皮未脱落)
- `cut_mark`      (切割痕迹)

Branch B (coarse 384x2500 wrapped to 5 tiles of 640x640, CPU ONNX concurrent with GPU hole seg):
- `white_paint`   (白漆字)

Branch C (multi-scale canonical geometry & texture analysis, CPU concurrent with GPU hole seg):
- `weld`          (焊接)
- `scratch`       (划痕)
"""

from __future__ import annotations

import ctypes
import logging
import os
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from .backends import RtxRuntimeCache, get_trt_logger, select_tensorrt_engine
from tube_unwrap.tile_detection import (
    TILE,
    WORKING_SIZE,
    TileBox,
    merge_holes,
    project_tile_box,
)

LOG = logging.getLogger(__name__)

WORK_WIDTH, WORK_HEIGHT = WORKING_SIZE
DETAIL_STEP_X = 384
DETAIL_STEP_Y = 512
DETAIL_WINDOWS = tuple(
    (x, y)
    for y in sorted({*range(0, WORK_HEIGHT - TILE + 1, DETAIL_STEP_Y), WORK_HEIGHT - TILE})
    for x in range(0, WORK_WIDTH, DETAIL_STEP_X)
)

PAINT_WIDTH, PAINT_HEIGHT = 384, 2500
PAINT_SCALE_X = WORK_WIDTH / PAINT_WIDTH
PAINT_SCALE_Y = WORK_HEIGHT / PAINT_HEIGHT
PAINT_YS = (0, 465, 930, 1395, 1860)

DETAIL_ONNX_NAME = "surface_detail_yolo11n_640_fp32.onnx"
DETAIL_ENGINE_NAME = "surface_detail_yolo11n_640_b1-8_fp16.engine"
DETAIL_ENGINE_NAME_SM75 = "surface_detail_yolo11n_640_b1-8_fp16_sm75.engine"
PAINT_ONNX_NAME = "surface_paint_yolo11n_640_fp32.onnx"
RTX_VERSION = "1.7.1.116"

INPUT_NAME = "images"
DETECT_OUTPUTS = ("boxes", "scores")

SURFACE_DEFECT_KINDS = ("slug_retained", "white_paint", "cut_mark", "scratch", "weld")

SLUG_CONFIDENCE = float(os.getenv("PIPE_SLUG_CONFIDENCE", "0.45"))
CUT_CONFIDENCE = float(os.getenv("PIPE_CUT_CONFIDENCE", "0.45"))
PAINT_CONFIDENCE = float(os.getenv("PIPE_PAINT_CONFIDENCE", "0.45"))
SCRATCH_CONFIDENCE = float(os.getenv("PIPE_SCRATCH_CONFIDENCE", "0.45"))
WELD_CONFIDENCE = float(os.getenv("PIPE_WELD_CONFIDENCE", "0.45"))

_INV_255 = np.float32(1.0 / 255.0)


def _fill_wrapped_tiles(padded: np.ndarray, windows, out: np.ndarray) -> np.ndarray:
    for i, (x, y) in enumerate(windows):
        np.multiply(padded[y:y + TILE, x:x + TILE], _INV_255, out=out[i, 0])
        out[i, 1] = out[i, 0]
        out[i, 2] = out[i, 0]
    return out


class DetectOrtRunner:
    """ONNX Runtime runner for YOLO11n detect models returning (boxes, scores)."""

    def __init__(self, path: Path, *, gpu: bool, expected_nc: int, intra_threads: int = 4, batch_size: int | None = None):
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise RuntimeError("Install onnxruntime for surface defect detection") from exc

        provider = "CUDAExecutionProvider" if gpu else "CPUExecutionProvider"
        if provider not in ort.get_available_providers():
            raise RuntimeError(f"{provider} is unavailable in this ONNX Runtime installation")

        options = ort.SessionOptions()
        options.intra_op_num_threads = intra_threads
        providers: list = [provider]
        if gpu:
            ort.preload_dlls()
            providers = [(provider, {
                "use_tf32": "0",
                "cudnn_conv_use_max_workspace": "0",
                "arena_extend_strategy": "kSameAsRequested",
            })]
        self.session = ort.InferenceSession(str(path), sess_options=options, providers=providers)
        self.session.disable_fallback()
        if self.session.get_providers()[0] != provider:
            raise RuntimeError(f"{provider} failed to initialize for {path.name}")
        self.expected_nc = expected_nc
        self.batch_size = batch_size if batch_size is not None else (8 if gpu else 1)

    def __call__(self, inputs: np.ndarray):
        return self.session.run(list(DETECT_OUTPUTS), {INPUT_NAME: inputs})


class DetectRtxRunner:
    """Double-buffered TensorRT-RTX runner for YOLO11n detect engines returning (boxes, scores)."""

    batch_size = 8

    def __init__(self, path: Path, *, expected_nc: int, device_index: int = 0):
        try:
            import tensorrt_rtx as trt
            from cuda.bindings import driver
        except ImportError as exc:
            raise RuntimeError("Install TensorRT-RTX CUDA 13 and cuda-bindings for tensorrt") from exc
        if trt.__version__ != RTX_VERSION:
            raise RuntimeError(f"Engine requires TensorRT-RTX {RTX_VERSION}; found {trt.__version__}")

        self.expected_nc = expected_nc
        self.driver = driver
        self.resources = ExitStack()
        self.cuda(driver.cuInit, 0)
        self.device = self.cuda(driver.cuDeviceGet, device_index)[0]
        self.cuda_context = self.cuda(driver.cuDevicePrimaryCtxRetain, self.device)[0]
        self.runtime = self.engine = self.context = self.runtime_cache = None
        try:
            with self.current_device():
                self.logger = get_trt_logger(trt)
                self.runtime = trt.Runtime(self.logger)
                engine_bytes = path.read_bytes()
                self.runtime_cache = RtxRuntimeCache(path, engine_bytes)
                self.engine = self.runtime.deserialize_cuda_engine(engine_bytes)
                del engine_bytes
                if self.engine is None:
                    raise RuntimeError(f"Could not deserialize TensorRT-RTX engine {path.name}")
                self.context = self.runtime_cache.create_context(self.engine)
                if self.context is None:
                    raise RuntimeError(f"Could not create execution context for {path.name}")
                self.stream = self.cuda(driver.cuStreamCreate, 1)[0]
                self.resources.callback(self.cuda, driver.cuStreamDestroy, self.stream)
                self.events = []
                for _ in range(2):
                    ev = self.cuda(driver.cuEventCreate, 2)[0]
                    self.resources.callback(self.cuda, driver.cuEventDestroy, ev)
                    self.events.append(ev)
                self.set_shape((self.batch_size, 3, TILE, TILE))
                self._last_shape = (self.batch_size, 3, TILE, TILE)
                self.device_buffers = {}
                self.host_slots = [{}, {}]
                self.buffers = {}
                for name in (INPUT_NAME, *DETECT_OUTPUTS):
                    dtype = np.dtype(trt.nptype(self.engine.get_tensor_dtype(name)))
                    if dtype not in (np.float32, np.float16):
                        raise RuntimeError(f"Unexpected TensorRT-RTX dtype for {name}: {dtype}")
                    size = self.tensor_shape(name)
                    device, slot0, slot1 = self.allocate(name, dtype, size)
                    self.device_buffers[name] = device
                    self.host_slots[0][name] = slot0
                    self.host_slots[1][name] = slot1
                    self.buffers[name] = (device, slot0[0], slot0[1])
        except BaseException:
            self.close()
            raise

    def cuda(self, operation, *args):
        code, *result = operation(*args)
        if code != self.driver.CUresult.CUDA_SUCCESS:
            _, name = self.driver.cuGetErrorName(code)
            raise RuntimeError(f"{operation.__name__} failed: {name.decode() if name else code}")
        return result

    @contextmanager
    def current_device(self):
        self.cuda(self.driver.cuCtxPushCurrent, self.cuda_context)
        try:
            yield
        finally:
            self.cuda(self.driver.cuCtxPopCurrent)

    def set_shape(self, shape):
        if not self.context.set_input_shape(INPUT_NAME, shape):
            raise RuntimeError(f"TensorRT-RTX rejected input shape {shape}")
        self._last_shape = shape

    def tensor_shape(self, name):
        shape = tuple(self.context.get_tensor_shape(name))
        if not shape or min(shape) < 1:
            raise RuntimeError(f"Unresolved TensorRT-RTX shape for {name}: {shape}")
        return shape

    def _alloc_host(self, dtype, byte_size):
        host = self.cuda(self.driver.cuMemAllocHost, byte_size)[0]
        self.resources.callback(self.cuda, self.driver.cuMemFreeHost, host)
        memory = (ctypes.c_ubyte * byte_size).from_address(int(host))
        array = np.frombuffer(memory, dtype=dtype)
        return host, array

    def allocate(self, name, dtype, shape):
        size = int(np.prod(shape)) * dtype.itemsize
        device = self.cuda(self.driver.cuMemAlloc, size)[0]
        self.resources.callback(self.cuda, self.driver.cuMemFree, device)
        slot0 = self._alloc_host(dtype, size)
        slot1 = self._alloc_host(dtype, size)
        if not self.context.set_tensor_address(name, int(device)):
            raise RuntimeError(f"TensorRT-RTX rejected device address for {name}")
        return device, slot0, slot1

    def __call__(self, inputs: np.ndarray):
        cuda = self.driver
        with self.current_device():
            if inputs.shape != self._last_shape:
                self.set_shape(inputs.shape)
            device, host, array = self.buffers[INPUT_NAME]
            np.copyto(array[:inputs.size].reshape(inputs.shape), inputs)
            self.cuda(cuda.cuMemcpyHtoDAsync, device, host, inputs.size * array.itemsize, self.stream)
            try:
                if not self.context.execute_async_v3(int(self.stream)):
                    raise RuntimeError("TensorRT-RTX failed to execute surface defect model")
                results = []
                for name in DETECT_OUTPUTS:
                    device, host, array = self.buffers[name]
                    shape = self.tensor_shape(name)
                    view = array[:int(np.prod(shape))].reshape(shape)
                    self.cuda(cuda.cuMemcpyDtoHAsync, host, device, view.nbytes, self.stream)
                    results.append(view)
            finally:
                self.cuda(cuda.cuStreamSynchronize, self.stream)
            return results

    def iter_batches(self, padded, batches, fill_fn):
        if not batches:
            return
        cuda = self.driver
        with self.current_device():
            def launch_slot(slot_idx, in_nbytes):
                dev_in = self.device_buffers[INPUT_NAME]
                host_in, _ = self.host_slots[slot_idx][INPUT_NAME]
                self.cuda(cuda.cuMemcpyHtoDAsync, dev_in, host_in, in_nbytes, self.stream)
                if not self.context.execute_async_v3(int(self.stream)):
                    raise RuntimeError("TensorRT-RTX failed to execute surface defect model")
                views = []
                for name in DETECT_OUTPUTS:
                    dev_out = self.device_buffers[name]
                    host_out, host_arr = self.host_slots[slot_idx][name]
                    out_shape = self.tensor_shape(name)
                    view = host_arr[:int(np.prod(out_shape))].reshape(out_shape)
                    self.cuda(cuda.cuMemcpyDtoHAsync, host_out, dev_out, view.nbytes, self.stream)
                    views.append(view)
                self.cuda(cuda.cuEventRecord, self.events[slot_idx], self.stream)
                return views

            try:
                prev_slot = 0
                prev_group = batches[0]
                shape0 = (len(prev_group), 3, TILE, TILE)
                _, host_arr0 = self.host_slots[0][INPUT_NAME]
                in_view0 = host_arr0[:int(np.prod(shape0))].reshape(shape0)
                fill_fn(padded, prev_group, in_view0)
                if shape0 != self._last_shape:
                    self.set_shape(shape0)
                prev_views = launch_slot(0, in_view0.nbytes)

                for idx in range(1, len(batches)):
                    next_slot = 1 - prev_slot
                    group = batches[idx]
                    shape = (len(group), 3, TILE, TILE)
                    _, host_arr = self.host_slots[next_slot][INPUT_NAME]
                    in_view = host_arr[:int(np.prod(shape))].reshape(shape)
                    fill_fn(padded, group, in_view)
                    prev_synced = False
                    if shape != self._last_shape:
                        self.cuda(cuda.cuEventSynchronize, self.events[prev_slot])
                        self.set_shape(shape)
                        prev_synced = True
                    next_views = launch_slot(next_slot, in_view.nbytes)
                    if not prev_synced:
                        self.cuda(cuda.cuEventSynchronize, self.events[prev_slot])
                    yield prev_group, prev_views
                    prev_slot = next_slot
                    prev_group = group
                    prev_views = next_views

                self.cuda(cuda.cuEventSynchronize, self.events[prev_slot])
                yield prev_group, prev_views
            finally:
                self.cuda(cuda.cuStreamSynchronize, self.stream)

    def close(self):
        try:
            with self.current_device():
                if self.runtime_cache is not None:
                    self.runtime_cache.save_if_grown()
                self.context = self.runtime_cache = self.engine = self.runtime = None
                self.resources.close()
        finally:
            self.cuda(self.driver.cuDevicePrimaryCtxRelease, self.device)


@dataclass
class SurfaceDefectBundle:
    detail_runner: object | None = None
    paint_runner: object | None = None

    def close(self):
        for runner in (self.detail_runner, self.paint_runner):
            if runner is not None and hasattr(runner, "close"):
                try:
                    runner.close()
                except Exception:
                    LOG.exception("Could not close surface defect runner")

    def status(self) -> dict:
        return {
            "detail": self.detail_runner is not None,
            "paint": self.paint_runner is not None,
        }


def _probe_detect_runner(runner, expected_nc: int, batches: set[int]) -> None:
    for batch in sorted(batches):
        outputs = runner(np.zeros((batch, 3, TILE, TILE), dtype=np.float32))
        if len(outputs) != 2:
            raise RuntimeError(f"Expected 2 outputs (boxes, scores), got {len(outputs)}")
        if tuple(outputs[0].shape) != (batch, 8400, 4) or tuple(outputs[1].shape) != (batch, 8400, expected_nc):
            raise RuntimeError(
                f"Unexpected detect shapes: {outputs[0].shape}, {outputs[1].shape} (expected nc={expected_nc})",
            )


def load_surface_bundle(backend: str, model_dir: Path, *, shared_paint_runner=None) -> SurfaceDefectBundle:
    """Optionally load auxiliary detail & coarse paint runners if artifacts exist in model_dir."""
    detail_runner = None
    paint_runner = shared_paint_runner

    runner = None
    try:
        if backend == "tensorrt":
            detail_path, device_index, _ = select_tensorrt_engine(
                model_dir, DETAIL_ENGINE_NAME, DETAIL_ENGINE_NAME_SM75,
            )
            runner = DetectRtxRunner(detail_path, expected_nc=2, device_index=device_index)
        else:
            detail_path = model_dir / DETAIL_ONNX_NAME
            if detail_path.is_file():
                runner = DetectOrtRunner(detail_path, gpu=backend == "gpu", expected_nc=2)
        if runner is not None:
            batches = {runner.batch_size, len(DETAIL_WINDOWS) % runner.batch_size} - {0}
            _probe_detect_runner(runner, 2, batches)
            if isinstance(runner, DetectRtxRunner):
                with runner.current_device():
                    runner.runtime_cache.save_after_probe()
            detail_runner = runner
            LOG.info("Loaded surface detail detector (%s) for %s backend", detail_path.name, backend)
    except Exception as exc:
        LOG.warning("Surface detail detector unavailable for %s: %s", backend, exc)
        if runner is not None and hasattr(runner, "close"):
            runner.close()

    if paint_runner is None:
        paint_path = model_dir / PAINT_ONNX_NAME
        if paint_path.is_file():
            try:
                p_runner = DetectOrtRunner(
                    paint_path,
                    gpu=False,
                    expected_nc=1,
                    intra_threads=4,
                    batch_size=len(PAINT_YS),
                )
                _probe_detect_runner(p_runner, 1, {len(PAINT_YS)})
                paint_runner = p_runner
                LOG.info("Loaded coarse CPU white-paint detector (%s)", paint_path.name)
            except Exception as exc:
                LOG.warning("White-paint detector unavailable: %s", exc)

    return SurfaceDefectBundle(detail_runner=detail_runner, paint_runner=paint_runner)


def _tile_class_nms(boxes: np.ndarray, class_scores: np.ndarray, conf: float, iou_thr: float = 0.50):
    cand = np.flatnonzero((class_scores >= conf) & (class_scores <= 1.0))
    if not cand.size:
        return []
    cand_boxes = boxes[cand].astype(np.float32, copy=False)
    valid = (
        np.isfinite(cand_boxes).all(axis=1)
        & (cand_boxes[:, 2] > cand_boxes[:, 0] + 2.0)
        & (cand_boxes[:, 3] > cand_boxes[:, 1] + 2.0)
    )
    anchors = cand[valid]
    if not anchors.size:
        return []
    raw_boxes = np.clip(boxes[anchors].astype(np.float32, copy=False), 0.0, float(TILE))
    scores = class_scores[anchors].astype(np.float32, copy=False)
    rects = raw_boxes.copy()
    rects[:, 2:] -= rects[:, :2]
    keep = cv2.dnn.NMSBoxes(rects.tolist(), scores.tolist(), conf, iou_thr)
    keep = np.asarray(keep, dtype=np.intp).ravel()[:128]
    if not keep.size:
        return []
    return [(float(raw_boxes[i, 0]), float(raw_boxes[i, 1]), float(raw_boxes[i, 2]), float(raw_boxes[i, 3]), float(scores[i])) for i in keep]


def _circular_x_gap(a_left: float, a_right: float, b_left: float, b_right: float, period: float) -> float:
    """Minimum horizontal gap between two intervals on a circle of circumference `period` (0 if overlapping)."""
    best = period
    for shift in (-period, 0.0, period):
        bl, br = b_left + shift, b_right + shift
        if a_left <= br and bl <= a_right:
            return 0.0
        gap = min(abs(a_left - br), abs(bl - a_right))
        if gap < best:
            best = gap
    return best


def _minimal_circular_arc(intervals: list[tuple[float, float]], period: float) -> tuple[float, float]:
    """Compute the tightest continuous [left, right] arc on a circle covering all input intervals."""
    if not intervals:
        return 0.0, 0.0
    # Rasterize onto 1-pixel ring bins for exact, edge-case-free circular union even across wrap seams
    n = int(round(period))
    covered = np.zeros(n, dtype=bool)
    for left, right in intervals:
        span = right - left
        if span >= period - 1.0:
            return 0.0, float(period)
        l_idx = int(np.floor(left)) % n
        steps = max(1, int(np.ceil(span)))
        if l_idx + steps <= n:
            covered[l_idx:l_idx + steps] = True
        else:
            covered[l_idx:] = True
            covered[:(l_idx + steps) - n] = True
    if covered.all():
        return 0.0, float(period)
    if not covered.any():
        return intervals[0]
    # Find the largest contiguous uncovered gap; the complement is the minimal covering arc
    uncovered = ~covered
    doubled = np.concatenate((uncovered, uncovered))
    best_len = 0
    best_start = 0
    cur_len = 0
    cur_start = 0
    for idx, is_gap in enumerate(doubled):
        if is_gap:
            if cur_len == 0:
                cur_start = idx
            cur_len += 1
            if cur_len > best_len and cur_start < n:
                best_len = min(cur_len, n)
                best_start = cur_start
        else:
            cur_len = 0
    arc_start = (best_start + best_len) % n
    arc_span = n - best_len
    return float(arc_start), float(arc_start + arc_span)


def merge_periodic_regions(
    boxes: list[tuple[float, float, float, float, float]],
    period: float,
    *,
    x_gap: float,
    y_gap: float,
) -> list[tuple[float, float, float, float, float]]:
    """Merge multi-tile linear/macro defect fragments on a cylinder using circular proximity union."""
    if not boxes:
        return []
    n = len(boxes)
    parent = list(range(n))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def union(i: int, j: int) -> None:
        ri, rj = find(i), find(j)
        if ri != rj:
            parent[ri] = rj

    for i in range(n):
        al, at, ar, ab, _ = boxes[i]
        for j in range(i + 1, n):
            bl, bt, br, bb, _ = boxes[j]
            vy = max(0.0, max(at, bt) - min(ab, bb))
            if vy > y_gap:
                continue
            vx = _circular_x_gap(al, ar, bl, br, period)
            if vx <= x_gap:
                union(i, j)

    groups: dict[int, list[tuple[float, float, float, float, float]]] = {}
    for idx, box in enumerate(boxes):
        groups.setdefault(find(idx), []).append(box)

    merged = []
    for members in groups.values():
        left, right = _minimal_circular_arc([(m[0], m[2]) for m in members], period)
        top = min(m[1] for m in members)
        bottom = max(m[3] for m in members)
        score = max(m[4] for m in members)
        merged.append((left, top, right, bottom, score))
    merged.sort(key=lambda item: (item[1], item[0]))
    return merged


def _box_overlap_with_holes(slug: TileBox, holes_working: list[tuple[float, float, float, float]]) -> bool:
    """Suppress a slug candidate if it heavily overlaps a confirmed high-confidence through-hole."""
    s_area = max(1.0, slug.area)
    for hl, ht, hr, hb in holes_working:
        h_area = max(1.0, (hr - hl) * (hb - ht))
        ih = min(slug.bottom, hb) - max(slug.top, ht)
        if ih <= 0.0:
            continue
        iw = sum(
            max(0.0, min(slug.right, hr + dx) - max(slug.left, hl + dx))
            for dx in (-WORK_WIDTH, 0.0, WORK_WIDTH)
        )
        if iw <= 0.0:
            continue
        inter = iw * ih
        iou = inter / (s_area + h_area - inter)
        if iou >= 0.35 or inter >= 0.60 * min(s_area, h_area):
            return True
    return False


def _working_box_to_display_anomaly(
    kind: str,
    left: float,
    top: float,
    right: float,
    bottom: float,
    score: float,
    out_width: int,
    out_height: int,
    cut_x: int,
) -> dict:
    """Convert a continuous working-grid box into display-space contours (splitting cleanly at cut seam)."""
    sx = out_width / WORK_WIDTH
    sy = out_height / WORK_HEIGHT
    span = min(float(out_width), max(1.0, (right - left) * sx))
    disp_left = (left * sx - cut_x) % out_width
    disp_right = disp_left + span
    disp_top = max(0.0, min(float(out_height) - 1.0, top * sy))
    disp_bottom = max(disp_top + 1.0, min(float(out_height) - 1e-3, bottom * sy))

    def rect(x1: float, x2: float):
        # The alignment layer wraps x modulo width. Keep the right edge inside
        # the display *after* rounding, including very narrow split fragments.
        x1 = min(round(x1, 2), out_width - .02)
        x2 = min(round(x2, 2), out_width - .01)
        y1 = min(round(disp_top, 2), out_height - .02)
        y2 = min(round(disp_bottom, 2), out_height - .01)
        return [[x1, y1], [x2, y1], [x2, y2], [x1, y2]]

    if span >= out_width - 1.0:
        contours = [rect(0.0, float(out_width) - 1e-3)]
        center_x = out_width * 0.5
    elif disp_right <= out_width:
        contours = [rect(disp_left, disp_right)]
        center_x = (disp_left + span * 0.5) % out_width
    else:
        contours = [rect(disp_left, float(out_width) - 1e-3), rect(0.0, disp_right - out_width)]
        center_x = (disp_left + span * 0.5) % out_width

    center_y = (disp_top + disp_bottom) * 0.5
    area = span * (disp_bottom - disp_top)
    return {
        "kind": kind,
        "score": round(float(score), 4),
        "center": [round(float(center_x), 2) % out_width, round(float(center_y), 2)],
        "contours": contours,
        "area": round(float(area), 1),
    }


def _rim_support(contrast, rim, sectors):
    # One-sided glare and isolated paint strokes do not surround the centre.
    return np.unique(sectors[contrast[rim] > 26]).size


def _wall_inside_rim(patch, radius, rim):
    low, core, high = np.percentile(patch[radius < 8], [10, 50, 90])
    dark, wall, light = np.percentile(patch[radius > 13], [10, 50, 90])
    if light - dark > 55 or high - low > 32 or abs(core - wall) > max(16, .2 * wall) or core < 35:
        return False
    return np.percentile(patch[rim], 91) >= core + 40


def _resample_round_rim(canonical, row, col, rim, sectors, radius):
    """Recheck a near miss on the other eight phases of the 3-by-3 sampling grid."""
    # Only resample the candidate plus the four-cell halo used by the 9x9 blur.
    pad = rim.shape[0] // 2
    size = rim.shape[0] + 8
    top = (row - 4) * 3
    if top < 1 or top + size * 3 >= canonical.shape[0]:
        return None
    left = (col - pad - 4) * 3
    # Keep the original diagonal probes first, then vary each axis independently.
    for dx, dy in ((1, 1), (-1, -1), (-1, 0), (1, 0), (0, 1), (0, -1), (1, -1), (-1, 1)):
        start = top + dy
        xs = (left + dx + np.arange(size * 3)) % canonical.shape[1]
        native = canonical[start:start + size * 3, xs]
        small = cv2.resize(native, (size, size), interpolation=cv2.INTER_AREA)
        contrast = cv2.subtract(small, cv2.blur(small, (9, 9)))[4:-4, 4:-4]
        if _rim_support(contrast, rim, sectors) < 10:
            continue
        edges = np.clip((contrast.astype(np.float32) - 8) / 28, 0, 1)
        score = float(cv2.matchTemplate(edges, rim.astype(np.float32), cv2.TM_CCOEFF_NORMED)[0, 0])
        if score >= .37 and _wall_inside_rim(small[4:-4, 4:-4], radius, rim):
            return score, dx, dy
    return None


def _closed_rims(canonical: np.ndarray) -> list[TileBox]:
    """Find bright cut rims missed by the detail network on the calibrated grid.

    Score a circle and a round-ended slot on the 1/3 grid. Require a quiet,
    wall-coloured centre: an open bore, a weld and a highlight can all have
    a bright perimeter. Search through the wrap, but never through a pipe end.
    """
    small = cv2.resize(canonical, (PAINT_WIDTH, PAINT_HEIGHT), interpolation=cv2.INTER_AREA)
    pad = 15
    small = cv2.copyMakeBorder(small, 0, 0, pad, pad, cv2.BORDER_WRAP)
    contrast = cv2.subtract(small, cv2.blur(small, (9, 9)))
    edges = np.clip((contrast.astype(np.float32) - 8) / 28, 0, 1)
    boxes = []
    # A one-cell radius difference on this grid is three native pixels.
    # Probe both round sizes before the existing overlap suppression so a
    # small change of lighting cannot invalidate an otherwise closed rim.
    for half_slot, rim_radius in ((0, 11), (0, 10), (10, 11)):
        x = np.arange(-pad, pad + 1)
        y = np.arange(-pad - half_slot, pad + half_slot + 1)[:, None]
        radius = np.hypot(x, np.maximum(abs(y) - half_slot, 0))
        rim = abs(radius - rim_radius) <= 1.8
        sectors = np.floor(np.arctan2(y, x)[rim] * (8 / np.pi)).astype(int) % 16
        scores = cv2.matchTemplate(edges, rim.astype(np.float32), cv2.TM_CCOEFF_NORMED)
        peaks = scores == cv2.dilate(scores, np.ones((13, 13), np.uint8))
        # A one-pixel phase change can shift a thin bright rim between cells.
        # Only near misses on round rims qualify for a native-pixel recheck.
        probe = .37 if half_slot else .35
        for i, j in zip(*np.where(peaks & (scores >= probe))):
            if j >= PAINT_WIDTH:
                continue
            support = _rim_support(contrast[i:i + len(y), j:j + len(x)], rim, sectors)
            patch = small[i:i + len(y), j:j + len(x)]
            score, dx, dy = float(scores[i, j]), 0, 0
            if not (scores[i, j] >= .37 and support >= (13 if half_slot else 10)
                    and _wall_inside_rim(patch, radius, rim)):
                if half_slot or support < 9:
                    continue
                refined = _resample_round_rim(canonical, int(i), int(j), rim, sectors, radius)
                if refined is None:
                    continue
                score, dx, dy = refined
            cx = (int(j) * 3 + 1 + dx) % WORK_WIDTH
            cy = (int(i) + pad + half_slot) * 3 + 1 + dy
            ry = 39 + half_slot * 3
            boxes.append(TileBox(cx - 39, cy - ry, cx + 39, cy + ry,
                                 score, (0, 0), False))
    return boxes


def _slug_patch(canonical, box):
    """Sample the interior and surrounding wall without splitting at x=0."""
    x = (box.left + box.right) / 2
    y = (box.top + box.bottom) / 2
    dx = np.arange(-.7, .71, .025)
    xs = np.rint(x + dx * (box.right - box.left)).astype(int) % WORK_WIDTH
    ys = np.rint(y + dx * (box.bottom - box.top)).astype(int).clip(0, WORK_HEIGHT - 1)
    patch = canonical[np.ix_(ys, xs)]
    radius = np.hypot(dx, dx[:, None])
    return patch[radius < .23], patch[(radius > .55) & (radius < .70)]


def _hole_boxes(holes, out_width, out_height, cut_x):
    for hole in holes:
        cx = (float(hole['center'][0]) + cut_x) % out_width
        points = [pt for poly in hole['contours'] for pt in poly]
        if not points:
            continue
        xs, ys = np.array(points, dtype=float).T
        xs = (cx + (xs + cut_x - cx + out_width / 2) % out_width - out_width / 2) * WORK_WIDTH / out_width
        ys *= WORK_HEIGHT / out_height
        yield hole, (xs.min(), ys.min(), xs.max(), ys.max())


def detect_detail_defects(
    padded: np.ndarray,
    runner,
    holes: list[dict],
    out_width: int,
    out_height: int,
    cut_x: int,
) -> list[dict]:
    """Detect surface defects and remove confirmed retained discs from `holes` in place."""
    if runner is None:
        return []
    batches = [
        DETAIL_WINDOWS[offset:offset + runner.batch_size]
        for offset in range(0, len(DETAIL_WINDOWS), runner.batch_size)
    ]
    if hasattr(runner, "iter_batches"):
        batch_iter = runner.iter_batches(padded, batches, _fill_wrapped_tiles)
    else:
        buf = np.empty((runner.batch_size, 3, TILE, TILE), dtype=np.float32)

        def _serial():
            for group in batches:
                batch_in = buf[:len(group)]
                _fill_wrapped_tiles(padded, group, batch_in)
                yield group, runner(batch_in)

        batch_iter = _serial()

    slug_candidates: list[TileBox] = []
    cut_candidates: list[tuple[float, float, float, float, float]] = []

    for group, (batch_boxes, batch_scores) in batch_iter:
        for tile, boxes, scores in zip(group, batch_boxes, batch_scores, strict=True):
            tx, ty = tile
            for row in _tile_class_nms(boxes, scores[:, 0], SLUG_CONFIDENCE, iou_thr=0.50):
                slug_candidates.append(project_tile_box(tile, row, WORK_WIDTH, WORK_HEIGHT, TILE))
            for l, t, r, b, sc in _tile_class_nms(boxes, scores[:, 1], CUT_CONFIDENCE, iou_thr=0.50):
                cut_candidates.append((tx + l, ty + t, tx + r, ty + b, sc))

    anomalies: list[dict] = []

    canonical = padded[:, :WORK_WIDTH]
    rims = _closed_rims(canonical)
    rim_boxes = [(r.left, r.top, r.right, r.bottom) for r in rims]
    holes_by_box = list(_hole_boxes(holes, out_width, out_height, cut_x))
    confirmed = []
    for box in merge_holes(slug_candidates + rims, WORK_WIDTH, nms_iou=.40, covered_fraction=.50):
        if _box_overlap_with_holes(box, confirmed):
            continue
        closed = _box_overlap_with_holes(box, rim_boxes)
        core, wall = _slug_patch(canonical, box)
        low, middle, high = np.percentile(core, [10, 50, 90])
        background = np.median(wall)
        if not closed and (high - low > 75 or middle > background + 40 or box.score < .55):
            continue
        if box.top <= 2 or box.bottom >= WORK_HEIGHT - 2:
            # A dark handwritten mark at the pipe mouth can have a bright
            # centre relative to the ink but has no highlight above the wall.
            if box.bottom - box.top < 30 or np.percentile(core, 98) < max(background, middle) + 45:
                continue
        overlapping = [hole for hole, rect in holes_by_box if _box_overlap_with_holes(box, [rect])]
        if overlapping:
            # The segmenter also outlines retained discs. Only override it on
            # positive evidence of metal inside the outline, never a dark bore.
            if middle < max(35, .72 * background) or (not closed and box.score < .75):
                continue
            # Leave unresolved weak segments for review when no closed rim
            # corroborates the classifier (e.g. a shallow circular reflection).
            if not closed and all(hole['score'] < .35 for hole in overlapping):
                continue
            for hole in overlapping:
                if hole in holes:
                    holes.remove(hole)
        confirmed.append((box.left, box.top, box.right, box.bottom))
        anomalies.append(_working_box_to_display_anomaly(
            "slug_retained", box.left, box.top, box.right, box.bottom, box.score,
            out_width, out_height, cut_x,
        ))

    if cut_candidates:
        merged_cuts = merge_periodic_regions(cut_candidates, float(WORK_WIDTH), x_gap=44.0, y_gap=20.0)
        for left, top, right, bottom, score in merged_cuts:
            # Judge the full circumferential span after joining tile fragments.
            if right - left < max(WORK_WIDTH / 4, 4 * (bottom - top)):
                continue
            cut = TileBox(left, top, right, bottom, score, (0, 0), False)
            if _box_overlap_with_holes(cut, confirmed):
                continue
            anomalies.append(
                _working_box_to_display_anomaly(
                    "cut_mark", left, top, right, bottom, score,
                    out_width, out_height, cut_x,
                ),
            )

    return anomalies


def _has_paint_strokes(small, left, top, right, bottom):
    """Reject isolated rims and broad overexposure in uncertain paint boxes."""
    x = np.arange(int(left / PAINT_SCALE_X), int(np.ceil(right / PAINT_SCALE_X)))
    patch = small[int(top / PAINT_SCALE_Y):int(np.ceil(bottom / PAINT_SCALE_Y)), x % PAINT_WIDTH]
    if not patch.size:
        return False
    bright = patch > 232
    return .025 <= bright.mean() <= .42 and np.percentile(patch, 25) < 200


def detect_white_paint(
    canonical: np.ndarray,
    runner,
    out_width: int,
    out_height: int,
    cut_x: int,
    *,
    small: np.ndarray | None = None,
) -> list[dict]:
    """Detect coarse-scale `white_paint` writing on 5 wrapped 640x640 tiles (safe to run concurrently on CPU)."""
    if runner is None:
        return []
    if small is None:
        small = cv2.resize(canonical, (PAINT_WIDTH, PAINT_HEIGHT), interpolation=cv2.INTER_AREA)
    wrapped = cv2.copyMakeBorder(small, 0, 0, 0, TILE - PAINT_WIDTH, cv2.BORDER_WRAP)
    windows = tuple((0, y) for y in PAINT_YS)

    batch_size = max(1, int(getattr(runner, "batch_size", len(windows))))
    candidates: list[tuple[float, float, float, float, float]] = []
    for offset in range(0, len(windows), batch_size):
        group = windows[offset:offset + batch_size]
        batch_in = np.empty((len(group), 3, TILE, TILE), dtype=np.float32)
        _fill_wrapped_tiles(wrapped, group, batch_in)
        batch_boxes, batch_scores = runner(batch_in)
        for (_, ty), boxes, scores in zip(group, batch_boxes, batch_scores, strict=True):
            cls_scores = scores[:, 0] if scores.ndim == 2 else scores
            for l, t, r, b, sc in _tile_class_nms(boxes, cls_scores, PAINT_CONFIDENCE, iou_thr=0.45):
                span_x = min(float(PAINT_WIDTH), r - l)
                left_c = l % PAINT_WIDTH
                right_c = left_c + span_x
                top_c = max(0.0, min(float(PAINT_HEIGHT), ty + t))
                bottom_c = max(top_c + 1.0, min(float(PAINT_HEIGHT), ty + b))
                candidates.append((
                    left_c * PAINT_SCALE_X,
                    top_c * PAINT_SCALE_Y,
                    right_c * PAINT_SCALE_X,
                    bottom_c * PAINT_SCALE_Y,
                    sc,
                ))

    if not candidates:
        return []

    merged = merge_periodic_regions(candidates, float(WORK_WIDTH), x_gap=64.0, y_gap=72.0)
    return [
        _working_box_to_display_anomaly(
            "white_paint", left, top, right, bottom, score,
            out_width, out_height, cut_x,
        )
        for left, top, right, bottom, score in merged
        if score >= .70 or _has_paint_strokes(small, left, top, right, bottom)
    ]


def suppress_paint_blob_slugs(
    detail_anomalies: list[dict],
    paint_anomalies: list[dict],
    canonical: np.ndarray,
    out_width: int,
    out_height: int,
    cut_x: int,
) -> list[dict]:
    """Suppress `slug_retained` detections that are purely saturated white-paint stroke blobs."""
    if not detail_anomalies or not paint_anomalies:
        return detail_anomalies
    sx = WORK_WIDTH / out_width
    sy = WORK_HEIGHT / out_height

    def contour_boxes(item: dict):
        boxes = []
        for poly in item.get("contours") or ():
            xs = [float(p[0]) for p in poly]
            ys = [float(p[1]) for p in poly]
            if xs and ys:
                boxes.append((min(xs), min(ys), max(xs), max(ys)))
        return boxes

    paint_boxes = [b for item in paint_anomalies for b in contour_boxes(item)]
    kept = []
    for item in detail_anomalies:
        if item.get("kind") != "slug_retained":
            kept.append(item)
            continue
        s_boxes = contour_boxes(item)
        overlaps_paint = False
        for sl, st, sr, sb in s_boxes:
            s_area = max(1.0, (sr - sl) * (sb - st))
            for pl, pt, pr, pb in paint_boxes:
                iw = max(0.0, min(sr, pr) - max(sl, pl))
                ih = max(0.0, min(sb, pb) - max(st, pt))
                if iw * ih >= 0.35 * s_area:
                    overlaps_paint = True
                    break
            if overlaps_paint:
                break
        if overlaps_paint and s_boxes:
            # Check whether the slug patch interior is dominated by saturated white paint (>220)
            sl, st, sr, sb = s_boxes[0]
            y1 = max(0, int(st * sy))
            y2 = min(WORK_HEIGHT, max(y1 + 1, int(sb * sy)))
            x_start = int(((sl + cut_x) % out_width) * sx)
            x_span = max(1, int((sr - sl) * sx))
            xs = (np.arange(x_start, x_start + x_span) % WORK_WIDTH)
            patch = canonical[y1:y2, :][:, xs]
            if patch.size and float((patch > 220).mean()) >= 0.40:
                continue
        kept.append(item)
    return kept


@dataclass
class SurfaceFeatureCache:
    """Precomputed hole-independent coarse & half-resolution maps for weld/scratch analysis."""

    small_coarse: np.ndarray
    weld_rough: np.ndarray
    weld_y_bounds: tuple[int, int]
    small_half: np.ndarray
    scratch_resp: np.ndarray
    scratch_ridge31: np.ndarray
    scratch_hp5: np.ndarray
    scratch_raw_norm: np.ndarray
    scratch_col_strip_frac: np.ndarray
    scratch_y_bounds: tuple[int, int]


def _end_glare_bounds(small: np.ndarray) -> tuple[int, int]:
    """Return interior [y_min, y_max] rows excluding saturated pipe-end glare bands."""
    sh = small.shape[0]
    row_med = np.median(small, axis=1)
    y_min = int(round(sh * 0.008))
    top_limit = int(round(sh * 0.12))
    bright_top = np.flatnonzero(row_med[:top_limit] > 195)
    if bright_top.size:
        y_min = max(y_min, int(bright_top[-1]) + int(round(sh * 0.006)))
    y_max = sh - int(round(sh * 0.006))
    bot_start = int(round(sh * 0.88))
    bright_bot = np.flatnonzero(row_med[bot_start:] > 195)
    if bright_bot.size:
        y_max = min(y_max, bot_start + int(bright_bot[0]) - int(round(sh * 0.006)))
    return y_min, y_max


def _rasterize_hole_mask(
    holes: list[dict] | tuple[dict, ...],
    out_width: int,
    out_height: int,
    cut_x: int,
    target_w: int,
    target_h: int,
    dilate_native_px: float,
) -> np.ndarray:
    """Rasterize detected hole contours onto a canonical target grid with circular dilation."""
    mask = np.zeros((target_h, target_w), dtype=np.uint8)
    if not holes or out_width <= 0 or out_height <= 0:
        return mask
    sx = target_w / out_width
    sy = target_h / out_height
    for hole in holes:
        for poly in hole.get("contours") or ():
            if not poly:
                continue
            pts = np.asarray(poly, dtype=np.float64)
            if pts.ndim != 2 or pts.shape[1] != 2 or len(pts) < 3:
                continue
            xs = ((pts[:, 0] + cut_x) % out_width) * sx
            ys = pts[:, 1] * sy
            x0 = xs[0]
            xs_u = x0 + ((xs - x0 + target_w * 0.5) % target_w - target_w * 0.5)
            for shift in (-target_w, 0.0, target_w):
                shifted = np.column_stack((xs_u + shift, ys))
                if shifted[:, 0].max() < 0 or shifted[:, 0].min() >= target_w:
                    continue
                cv2.fillPoly(mask, [np.rint(shifted).astype(np.int32)], 255)
    rad = max(1, int(round(dilate_native_px * target_w / WORK_WIDTH)))
    if mask.any() and rad > 0:
        pad = rad + 2
        mw = cv2.copyMakeBorder(mask, 0, 0, pad, pad, cv2.BORDER_WRAP)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * rad + 1, 2 * rad + 1))
        mw = cv2.dilate(mw, kernel)
        mask = mw[:, pad:pad + target_w]
    return mask


def _dark_bore_fallback_mask(small: np.ndarray, dilate_small_px: int = 8) -> np.ndarray:
    """Fallback compact dark-bore mask when hole contours are unavailable."""
    sh, sw = small.shape
    spad = min(40, sw // 4)
    sp = cv2.copyMakeBorder(small, 0, 0, spad, spad, cv2.BORDER_WRAP)
    dark = (sp < 42).astype(np.uint8)
    edge = min(30, sh // 10)
    if edge > 0:
        dark[:edge, :] = 0
        dark[-edge:, :] = 0
    num, labels, stats, _ = cv2.connectedComponentsWithStats(dark, connectivity=8)
    mask_p = np.zeros_like(dark)
    scale_area = (sw / 576.0) ** 2
    for k in range(1, num):
        x, y, w, h, area = stats[k]
        if 70.0 * scale_area <= area <= 4500.0 * scale_area:
            aspect = max(h / max(1.0, w), w / max(1.0, h))
            if aspect <= 3.5:
                mask_p[y:y + h, x:x + w] |= (labels[y:y + h, x:x + w] == k).astype(np.uint8) * 255
    if mask_p.any() and dilate_small_px > 0:
        k_d = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * dilate_small_px + 1, 2 * dilate_small_px + 1))
        mask_p = cv2.dilate(mask_p, k_d)
    mask = mask_p[:, spad:spad + sw].copy()
    if spad > 0:
        mask[:, :spad] |= mask_p[:, spad + sw:spad + sw + spad]
        mask[:, sw - spad:] |= mask_p[:, :spad]
    return mask


def prepare_surface_features(canonical: np.ndarray) -> SurfaceFeatureCache | None:
    """Precompute canonical weld and scratch feature maps (safe to run concurrently on CPU)."""
    if canonical is None or canonical.ndim != 2 or canonical.shape != (WORK_HEIGHT, WORK_WIDTH):
        return None

    # 1) Coarse 1/3 scale (384x2500) for circumferential weld texture & shared white-paint input
    small_coarse = cv2.resize(canonical, (PAINT_WIDTH, PAINT_HEIGHT), interpolation=cv2.INTER_AREA)
    sw_c = PAINT_WIDTH
    pad_c = 12
    wp_c = cv2.copyMakeBorder(small_coarse, 0, 0, pad_c, pad_c, cv2.BORDER_WRAP).astype(np.float32)
    gx_c = np.abs(cv2.Sobel(wp_c, cv2.CV_32F, 1, 0, ksize=3))[:, pad_c:pad_c + sw_c]
    gy_c = np.abs(cv2.Sobel(wp_c, cv2.CV_32F, 0, 1, ksize=3))[:, pad_c:pad_c + sw_c]
    m1_c = cv2.blur(wp_c, (11, 11))[:, pad_c:pad_c + sw_c]
    m2_c = cv2.blur(wp_c * wp_c, (11, 11))[:, pad_c:pad_c + sw_c]
    lstd_c = np.sqrt(np.maximum(0.0, m2_c - m1_c * m1_c))
    # True 2D lumpy roughness: requires both |gx| and |gy| alongside local contrast,
    # rejecting smooth 1D horizontal cut lines and dark marker strokes.
    weld_rough = np.sqrt(np.sqrt(gx_c * gy_c) * lstd_c)
    weld_y_bounds = _end_glare_bounds(small_coarse)

    # 2) Half scale (576x3750) for localized bright metallic scratch detection
    sh_h, sw_h = WORK_HEIGHT // 2, WORK_WIDTH // 2
    small_half = cv2.resize(canonical, (sw_h, sh_h), interpolation=cv2.INTER_AREA)
    spad = 48
    wp_h = cv2.copyMakeBorder(small_half, 0, 0, spad, spad, cv2.BORDER_WRAP)
    wp_hf = wp_h.astype(np.float32)

    # Flanking horizontal wall baseline at +/-36 and +/-64 native px (immune to adjacent dark ERW seam)
    side = cv2.blur(wp_hf, (14, 11), borderType=cv2.BORDER_REPLICATE)
    l1 = side[:, spad - 18:spad + sw_h - 18]
    l2 = side[:, spad - 32:spad + sw_h - 32]
    r1 = side[:, spad + 18:spad + sw_h + 18]
    r2 = side[:, spad + 32:spad + sw_h + 32]
    bg_lr = np.maximum(np.maximum(l1, l2), np.maximum(r1, r2))
    res_lr = small_half.astype(np.float32) - bg_lr

    scratch_y_bounds = _end_glare_bounds(small_half)
    y_stat_lo = max(160, scratch_y_bounds[0] + 20)
    y_stat_hi = min(sh_h - 100, scratch_y_bounds[1] - 20)
    if y_stat_hi <= y_stat_lo + 40:
        y_stat_lo, y_stat_hi = 0, sh_h

    # Column-wise baseline of res_lr clamped >= 0: cancels persistent vertical ERW ridges
    # without allowing dark oil blotches to fabricate positive excess.
    col_res_base = np.maximum(0.0, np.percentile(res_lr[y_stat_lo:y_stat_hi:4, :], 55, axis=0))

    # Full-pipe continuous rough bright grinding-strip coverage along each column
    k_open = cv2.getStructuringElement(cv2.MORPH_RECT, (29, 1))
    tophat_sub = cv2.morphologyEx(wp_h[y_stat_lo:y_stat_hi:4, :], cv2.MORPH_TOPHAT, k_open)[:, spad:spad + sw_h]
    scratch_col_strip_frac = (tophat_sub >= 22).mean(axis=0).astype(np.float32)

    wall_bright = float(np.median(small_half[y_stat_lo:y_stat_hi:4, :]))
    exp_scale = np.float32(108.0 / float(np.clip(wall_bright, 55.0, 175.0)))

    scratch_resp = cv2.GaussianBlur((res_lr - col_res_base[None, :]) * exp_scale, (3, 7), 0)
    blur_x31 = cv2.GaussianBlur(wp_hf, (31, 3), 0)[:, spad:spad + sw_h]
    scratch_ridge31 = np.maximum(0.0, small_half.astype(np.float32) - blur_x31) * exp_scale
    scratch_hp5 = np.abs(small_half.astype(np.float32) - cv2.GaussianBlur(wp_hf, (5, 5), 0)[:, spad:spad + sw_h]) * exp_scale
    scratch_raw_norm = small_half.astype(np.float32) * exp_scale

    return SurfaceFeatureCache(
        small_coarse=small_coarse,
        weld_rough=weld_rough,
        weld_y_bounds=weld_y_bounds,
        small_half=small_half,
        scratch_resp=scratch_resp,
        scratch_ridge31=scratch_ridge31,
        scratch_hp5=scratch_hp5,
        scratch_raw_norm=scratch_raw_norm,
        scratch_col_strip_frac=scratch_col_strip_frac,
        scratch_y_bounds=scratch_y_bounds,
    )


def _anomaly_contour_boxes(anomalies: list[dict] | tuple[dict, ...]) -> list[tuple[float, float, float, float]]:
    boxes: list[tuple[float, float, float, float]] = []
    for item in anomalies or ():
        for poly in item.get("contours") or ():
            if not poly:
                continue
            xs = [float(p[0]) for p in poly]
            ys = [float(p[1]) for p in poly]
            if xs and ys:
                boxes.append((min(xs), min(ys), max(xs), max(ys)))
    return boxes


def _paint_band_coverage(
    top_disp: float,
    bottom_disp: float,
    paint_boxes: list[tuple[float, float, float, float]],
    out_width: int,
) -> float:
    """Fraction of the circumference covered by white_paint boxes overlapping [top_disp, bottom_disp]."""
    if not paint_boxes or out_width <= 0:
        return 0.0
    covered = np.zeros(out_width, dtype=bool)
    band_h = max(1.0, bottom_disp - top_disp)
    for pl, pt, pr, pb in paint_boxes:
        ih = min(bottom_disp, pb) - max(top_disp, pt)
        if ih <= 0.15 * min(band_h, max(1.0, pb - pt)):
            continue
        x1 = max(0, int(np.floor(pl)))
        x2 = min(out_width, int(np.ceil(pr)))
        if x2 > x1:
            covered[x1:x2] = True
    return float(covered.mean())


def detect_weld_defects(
    canonical: np.ndarray,
    holes: list[dict] | tuple[dict, ...],
    out_width: int,
    out_height: int,
    cut_x: int,
    *,
    features: SurfaceFeatureCache | None = None,
    paint_anomalies: list[dict] | tuple[dict, ...] = (),
    confidence: float | None = None,
) -> list[dict]:
    """Detect circumferential butt-weld joints (`焊接`) spanning the pipe circumference."""
    if features is None:
        features = prepare_surface_features(canonical)
    if features is None:
        return []
    conf = WELD_CONFIDENCE if confidence is None else float(confidence)
    small = features.small_coarse
    rough = features.weld_rough
    sh, sw = small.shape  # 2500 x 384

    hmask = _rasterize_hole_mask(holes, out_width, out_height, cut_x, sw, sh, dilate_native_px=26)
    if not holes:
        hmask |= _dark_bore_fallback_mask(small, dilate_small_px=6)
    valid = hmask == 0

    y_min, y_max = features.weld_y_bounds
    y_lo = max(y_min + 18, int(sh * 0.02))
    y_hi = min(y_max - 15, int(sh * 0.98))
    if y_hi <= y_lo + 60:
        return []

    n_sec = 16
    sec_w = sw // n_sec
    rough_v = np.where(valid, rough, 0.0)
    cnt_v = valid.astype(np.float32)
    r_sec_sum = rough_v.reshape(sh, n_sec, sec_w).sum(axis=2)
    c_sec_sum = cnt_v.reshape(sh, n_sec, sec_w).sum(axis=2)

    win_h = 36
    r_band = cv2.blur(r_sec_sum, (1, win_h), borderType=cv2.BORDER_REPLICATE)
    c_band = cv2.blur(c_sec_sum, (1, win_h), borderType=cv2.BORDER_REPLICATE)
    sec_score = r_band / np.maximum(c_band, 0.5)

    wall_base = float(np.median(sec_score[y_lo:y_hi, :]))
    wall_bright = float(np.median(small[y_lo:y_hi, :]))
    exp_scale = 110.0 / float(np.clip(wall_bright, 55.0, 175.0))

    # Gentle vertical waviness tolerance (+/-54 native px) across the 16 angular sectors
    sec_flex = cv2.dilate(sec_score, np.ones((37, 1), np.float32))
    q25_flex = np.sort(sec_flex, axis=1)[:, 4]  # >= 12/16 (75%) sectors exceed this
    q50_raw = np.median(sec_score, axis=1)

    q25_norm = q25_flex * exp_scale
    ratio_profile = q25_flex / max(wall_base, 6.0)

    # Require sustained axial thickness (>= 42 native px of rough rows in >= 75% of sectors)
    # so thin horizontal cut_mark lines cannot mimic a wide circumferential weld bead.
    row_sec = r_sec_sum / np.maximum(c_sec_sum, 1.0)
    rough_row_hit = (row_sec * exp_scale >= max(24.0, wall_base * exp_scale * 1.9)).astype(np.float32)
    thick_sec = cv2.blur(rough_row_hit, (1, 56), borderType=cv2.BORDER_REPLICATE) * 56.0
    thick_flex = cv2.dilate(thick_sec, np.ones((37, 1), np.float32))
    thick_q25 = np.sort(thick_flex, axis=1)[:, 4]

    valid_rows = (
        (q25_norm >= 27.0)
        & (ratio_profile >= 2.25)
        & (q50_raw * exp_scale >= 23.0)
        & (thick_q25 >= 14.0)
    )
    valid_rows[:y_lo] = False
    valid_rows[y_hi:] = False
    if not valid_rows.any():
        return []

    bands: list[list[int]] = []
    in_band = False
    start = 0
    for y in range(sh):
        if valid_rows[y] and not in_band:
            in_band = True
            start = y
        elif not valid_rows[y] and in_band:
            in_band = False
            bands.append([start, y])
    if in_band:
        bands.append([start, sh])

    merged_bands: list[list[int]] = []
    for s, e in bands:
        if merged_bands and s - merged_bands[-1][1] <= 45:
            merged_bands[-1][1] = e
        else:
            merged_bands.append([s, e])

    row_fine = np.median(row_sec, axis=1)
    row_fine = cv2.GaussianBlur(row_fine.reshape(-1, 1), (1, 11), 0).ravel()
    paint_boxes = _anomaly_contour_boxes(paint_anomalies)
    sy = out_height / WORK_HEIGHT

    anomalies: list[dict] = []
    for s, e in merged_bands:
        y_center = s + int(np.argmax(q25_norm[s:e]))
        peak_val = float(q25_norm[y_center])
        peak_ratio = float(ratio_profile[y_center])
        lo_s = max(y_lo, min(s, y_center - 45))
        hi_s = min(y_hi, max(e, y_center + 45))
        row_peak = float(row_fine[lo_s:hi_s].max())
        row_thr = wall_base + 0.45 * max(0.0, row_peak - wall_base)
        y_fine_pk = lo_s + int(np.argmax(row_fine[lo_s:hi_s]))
        top_s = y_fine_pk
        while top_s > lo_s and row_fine[top_s - 1] >= row_thr:
            top_s -= 1
        bot_s = y_fine_pk + 1
        while bot_s < hi_s and row_fine[bot_s] >= row_thr:
            bot_s += 1
        top_nat = max(0.0, (top_s - 8) * PAINT_SCALE_Y)
        bot_nat = min(float(WORK_HEIGHT), (bot_s + 8) * PAINT_SCALE_Y)
        if bot_nat - top_nat < 90.0:
            mid = 0.5 * (top_nat + bot_nat)
            top_nat = max(0.0, mid - 45.0)
            bot_nat = min(float(WORK_HEIGHT), mid + 45.0)
        if paint_boxes and _paint_band_coverage(top_nat * sy, bot_nat * sy, paint_boxes, out_width) >= 0.50:
            continue
        z = 0.16 * (peak_val - 25.0) + 0.9 * (peak_ratio - 2.1)
        score = min(0.99, max(0.0, float(1.0 / (1.0 + np.exp(-z)))))
        if score >= conf:
            anomalies.append(
                _working_box_to_display_anomaly(
                    "weld", 0.0, top_nat, float(WORK_WIDTH), bot_nat, score,
                    out_width, out_height, cut_x,
                ),
            )
    return anomalies


def detect_scratch_defects(
    canonical: np.ndarray,
    holes: list[dict] | tuple[dict, ...],
    weld_anomalies: list[dict] | tuple[dict, ...],
    out_width: int,
    out_height: int,
    cut_x: int,
    *,
    features: SurfaceFeatureCache | None = None,
    paint_anomalies: list[dict] | tuple[dict, ...] = (),
    confidence: float | None = None,
) -> list[dict]:
    """Detect localized bright metallic scratches (`划痕`) while suppressing holes, welds, and ERW strips."""
    if features is None:
        features = prepare_surface_features(canonical)
    if features is None:
        return []
    conf = SCRATCH_CONFIDENCE if confidence is None else float(confidence)
    small = features.small_half
    sh, sw = small.shape  # 3750 x 576
    spad = 48

    hmask = _rasterize_hole_mask(holes, out_width, out_height, cut_x, sw, sh, dilate_native_px=14)
    if not holes:
        hmask |= _dark_bore_fallback_mask(small, dilate_small_px=8)

    resp_clean = features.scratch_resp.copy()
    resp_clean[hmask > 0] = 0.0
    y_min, y_max = features.scratch_y_bounds
    resp_clean[:max(25, y_min), :] = 0.0
    resp_clean[min(sh - 20, y_max):, :] = 0.0

    # Exclude weld bands and their immediate grinding/heat-affected halos (+/-210 native px)
    for w_item in weld_anomalies or ():
        ys_w = [float(pt[1]) for poly in (w_item.get("contours") or ()) for pt in poly]
        if ys_w:
            wy1 = max(0, int(min(ys_w) * sh / out_height) - 105)
            wy2 = min(sh, int(max(ys_w) * sh / out_height) + 105)
            resp_clean[wy1:wy2, :] = 0.0

    bw = (resp_clean >= 24.0).astype(np.uint8)
    if not bw.any():
        return []

    bw_w = cv2.copyMakeBorder(bw, 0, 0, 0, spad, cv2.BORDER_WRAP)
    resp_w = cv2.copyMakeBorder(resp_clean, 0, 0, 0, spad, cv2.BORDER_WRAP)
    r31_w = cv2.copyMakeBorder(features.scratch_ridge31, 0, 0, 0, spad, cv2.BORDER_WRAP)
    hp_w = cv2.copyMakeBorder(features.scratch_hp5, 0, 0, 0, spad, cv2.BORDER_WRAP)
    raw_w = cv2.copyMakeBorder(features.scratch_raw_norm, 0, 0, 0, spad, cv2.BORDER_WRAP)

    # Tight vertical closing (6x10 native px) keeps gouges intact without merging isolated dust specks
    bw_c = cv2.morphologyEx(bw_w, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 5)))
    num, labels, stats, _ = cv2.connectedComponentsWithStats(bw_c, connectivity=8)

    raw_boxes: list[tuple[float, float, float, float, float]] = []
    col_strip_frac = features.scratch_col_strip_frac

    for k in range(1, num):
        x, y, w, h, _ = stats[k]
        if x >= sw:
            continue
        nw, nh = w * 2, h * 2
        if nh < 76:
            continue
        sub = (labels[y:y + h, x:x + w] == k) & (bw_w[y:y + h, x:x + w] > 0)
        if not sub.any():
            continue
        row_hits = sub.any(axis=1)
        if float(row_hits.mean()) < 0.72:
            continue

        xs_c = np.arange(x, x + w) % sw
        if float(col_strip_frac[xs_c].mean()) >= 0.44:
            continue

        vals = resp_w[y:y + h, x:x + w][sub]
        r31 = r31_w[y:y + h, x:x + w][sub]
        hpv = hp_w[y:y + h, x:x + w][sub]
        rawv = raw_w[y:y + h, x:x + w][sub]

        peak = float(vals.max())
        p85 = float(np.percentile(vals, 85))
        r31_90 = float(np.percentile(r31, 90))
        r31_m = float(r31.max())
        hp90 = float(np.percentile(hpv, 90))
        raw95 = float(np.percentile(rawv, 95))
        energy = float(np.maximum(0.0, vals - 18.0).sum())
        core_area = int(sub.sum()) * 4

        ys_p, xs_p = np.where(sub)
        if len(ys_p) >= 10:
            cov = np.cov(xs_p.astype(np.float32), ys_p.astype(np.float32))
            eigvals = np.linalg.eigvalsh(cov)
            elong = float(np.sqrt(max(eigvals[1], 1.0) / max(eigvals[0], 0.5)))
        else:
            elong = nh / max(1.0, nw)
        if elong < 2.6:
            continue

        if (
            peak < 75.0
            or p85 < 48.0
            or r31_90 < 36.0
            or r31_m < 74.0
            or hp90 < 11.5
            or raw95 < 165.0
            or core_area < 950
            or energy < 5500.0
        ):
            continue

        z = (
            0.055 * (peak - 74.0)
            + 0.050 * (p85 - 48.0)
            + 0.035 * (r31_m - 74.0)
            + 0.120 * (hp90 - 11.5)
            + 0.00015 * (energy - 6000.0)
        )
        score = min(0.99, max(0.0, float(1.0 / (1.0 + np.exp(-z)))))
        if score >= conf:
            pad_x, pad_y = 14.0, 16.0
            left = x * 2.0 - pad_x
            right = (x + w) * 2.0 + pad_x
            top = max(0.0, y * 2.0 - pad_y)
            bottom = min(float(WORK_HEIGHT), (y + h) * 2.0 + pad_y)
            raw_boxes.append((left, top, right, bottom, score))

    if not raw_boxes:
        return []

    merged = merge_periodic_regions(raw_boxes, float(WORK_WIDTH), x_gap=24.0, y_gap=48.0)
    if len(merged) > 32:
        merged = sorted(merged, key=lambda item: -item[4])[:32]
        merged.sort(key=lambda item: (item[1], item[0]))

    anomalies = [
        _working_box_to_display_anomaly(
            "scratch", left, top, right, bottom, score,
            out_width, out_height, cut_x,
        )
        for left, top, right, bottom, score in merged
    ]

    paint_boxes = _anomaly_contour_boxes(paint_anomalies)
    if not paint_boxes:
        return anomalies

    kept: list[dict] = []
    for item in anomalies:
        s_boxes = _anomaly_contour_boxes([item])
        overlaps_paint = False
        for sl, st, sr, sb in s_boxes:
            s_area = max(1.0, (sr - sl) * (sb - st))
            for pl, pt, pr, pb in paint_boxes:
                iw = max(0.0, min(sr, pr) - max(sl, pl))
                ih = max(0.0, min(sb, pb) - max(st, pt))
                if iw * ih >= 0.35 * s_area:
                    overlaps_paint = True
                    break
            if overlaps_paint:
                break
        if not overlaps_paint:
            kept.append(item)
    return kept


def suppress_weld_overlap_cuts(
    detail_anomalies: list[dict],
    weld_anomalies: list[dict] | tuple[dict, ...],
) -> list[dict]:
    """Suppress `cut_mark` fragments that lie inside a confirmed circumferential `weld` band."""
    if not detail_anomalies or not weld_anomalies:
        return detail_anomalies
    weld_ys: list[tuple[float, float]] = []
    for item in weld_anomalies:
        ys = [float(pt[1]) for poly in (item.get("contours") or ()) for pt in poly]
        if ys:
            weld_ys.append((min(ys) - 24.0, max(ys) + 24.0))
    if not weld_ys:
        return detail_anomalies
    kept: list[dict] = []
    for item in detail_anomalies:
        if item.get("kind") == "cut_mark":
            ys = [float(pt[1]) for poly in (item.get("contours") or ()) for pt in poly]
            if ys:
                ct, cb = min(ys), max(ys)
                ch = max(1.0, cb - ct)
                if any(max(0.0, min(cb, wb) - max(ct, wt)) >= 0.70 * ch for wt, wb in weld_ys):
                    continue
        kept.append(item)
    return kept
