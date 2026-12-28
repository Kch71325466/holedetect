"""Auxiliary multi-scale surface defect detection (Option 1: frozen hole model + dual branches).

Branch A (native 1152x7500, 45 tiles of 640x640, GPU TensorRT-RTX / CUDA ONNX / CPU ONNX):
- `slug_retained` (孔片未脱落)
- `cut_mark`      (切割痕迹)

Branch B (coarse 384x2500 wrapped to 5 tiles of 640x640, CPU ONNX concurrent with GPU hole seg):
- `white_paint`   (白漆写的字)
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

SURFACE_DEFECT_KINDS = ("slug_retained", "white_paint", "cut_mark")

SLUG_CONFIDENCE = float(os.getenv("PIPE_SLUG_CONFIDENCE", "0.45"))
CUT_CONFIDENCE = float(os.getenv("PIPE_CUT_CONFIDENCE", "0.45"))
PAINT_CONFIDENCE = float(os.getenv("PIPE_PAINT_CONFIDENCE", "0.45"))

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
) -> list[dict]:
    """Detect coarse-scale `white_paint` writing on 5 wrapped 640x640 tiles (safe to run concurrently on CPU)."""
    if runner is None:
        return []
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
