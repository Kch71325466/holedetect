"""ONNX Runtime and TensorRT-RTX adapters for the exported model."""

import ctypes
import logging
import os
from contextlib import ExitStack, contextmanager
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import Lock
from time import perf_counter

import numpy as np

from .pipeline import TILE, WINDOWS

LOG = logging.getLogger(__name__)

BACKENDS = ("cpu", "gpu", "tensorrt")
INPUT = "images"
OUTPUTS = ("boxes", "scores", "mask_coefficients", "mask_prototypes")
ONNX_NAME = "yolo_world_seg_m_640_fp32.onnx"
ENGINE_NAME = "yolo_world_seg_m_640_b1-8_fp16.engine"
ENGINE_NAME_SM75 = "yolo_world_seg_m_640_b1-8_fp16_sm75.engine"
RTX_VERSION = "1.7.1.116"
MIN_CUDA_DRIVER_VERSION = 13000  # CUDA 13.0 (Windows NVIDIA driver R580 / 580.xx+)
CHECKPOINT_ID = "sha256:2b70861ba4fe39076f15f2454bcb202441a51fcb237bad517adb59486115139c"
CHECKPOINT_ARTIFACTS = {
    "873793dddd5fe32809cbc5d089d475944839f05ca0abf612d1dfed119b20f395",
    "fd3cf779f35aec8af5c528453dbfa13ac241a8a6c60e282cbe2e58ae0ed8755f",
    "8e2da58bd4c72ef7dcf79530478697fc8b1f88fc4c2760526fc27b5cc1d86b76",
}


def _load_nvcuda():
    if hasattr(ctypes, "WinDLL"):
        return ctypes.WinDLL("nvcuda.dll")
    return ctypes.CDLL("libcuda.so.1")


def _probe_cuda_devices() -> tuple[int, list[tuple[int, str, int, int]]]:
    """Return (cuda_driver_version, [(device_index, gpu_name, sm_major, sm_minor), ...])."""
    try:
        nvcuda = _load_nvcuda()
    except OSError as exc:
        raise RuntimeError("未检测到 NVIDIA CUDA 驱动（nvcuda.dll 不可用）") from exc

    if nvcuda.cuInit(0) != 0:
        raise RuntimeError("NVIDIA CUDA 驱动初始化失败，请检查显卡驱动状态")

    driver_version = ctypes.c_int(0)
    if nvcuda.cuDriverGetVersion(ctypes.byref(driver_version)) != 0:
        raise RuntimeError("无法读取当前 NVIDIA 驱动支持的 CUDA 版本")

    count = ctypes.c_int(0)
    if nvcuda.cuDeviceGetCount(ctypes.byref(count)) != 0 or count.value <= 0:
        raise RuntimeError("未检测到可用的 NVIDIA CUDA 显卡")

    devices: list[tuple[int, str, int, int]] = []
    for idx in range(count.value):
        device = ctypes.c_int(0)
        if nvcuda.cuDeviceGet(ctypes.byref(device), ctypes.c_int(idx)) != 0:
            continue
        name_buf = ctypes.create_string_buffer(256)
        if nvcuda.cuDeviceGetName(name_buf, ctypes.c_int(len(name_buf)), device) == 0:
            gpu_name = name_buf.value.decode("utf-8", errors="replace").strip()
        else:
            gpu_name = f"CUDA GPU {idx}"
        major = ctypes.c_int(0)
        minor = ctypes.c_int(0)
        # CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR = 75, MINOR = 76
        if (
            nvcuda.cuDeviceGetAttribute(ctypes.byref(major), ctypes.c_int(75), device) != 0
            or nvcuda.cuDeviceGetAttribute(ctypes.byref(minor), ctypes.c_int(76), device) != 0
        ):
            continue
        devices.append((idx, gpu_name, major.value, minor.value))

    if not devices:
        raise RuntimeError("无法读取 NVIDIA 显卡的 Compute Capability")
    return driver_version.value, devices


def select_tensorrt_engine(model_dir: Path, default_name: str, sm75_name: str) -> tuple[Path, int, str]:
    """Validate GPU/driver support and choose the matching TensorRT-RTX engine for SM 7.5 vs SM 8.0+."""
    driver_version, devices = _probe_cuda_devices()
    drv_major, drv_minor = driver_version // 1000, (driver_version % 1000) // 10

    selected = None
    for idx, gpu_name, major, minor in devices:
        if (major, minor) == (7, 5):
            selected = (idx, gpu_name, major, minor, sm75_name)
            break
        if (major, minor) >= (8, 0):
            selected = (idx, gpu_name, major, minor, default_name)
            break

    if selected is None:
        summary = "、".join(f"{name} (SM {maj}.{minr})" for _, name, maj, minr in devices)
        raise RuntimeError(
            f"检测到显卡 {summary}，当前随包 TensorRT-RTX 引擎仅支持 Turing (SM 7.5，如 RTX 2080 Ti) 及 Ampere 以上 (SM 8.0+) 架构"
        )

    idx, gpu_name, major, minor, engine_name = selected
    if driver_version < MIN_CUDA_DRIVER_VERSION:
        raise RuntimeError(
            f"检测到显卡 {gpu_name} (SM {major}.{minor})，但当前 NVIDIA 驱动仅支持 CUDA {drv_major}.{drv_minor}；"
            "TensorRT-RTX 需要支持 CUDA 13.0 的驱动（Windows 请升级至 580.xx 或更高版本）"
        )

    path = model_dir / engine_name
    if not path.is_file():
        raise RuntimeError(f"缺少适用于 {gpu_name} (SM {major}.{minor}) 的引擎文件 {engine_name}")
    LOG.info(
        "Selected TensorRT-RTX engine %s for GPU %d: %s (SM %d.%d, CUDA driver %d.%d)",
        engine_name, idx, gpu_name, major, minor, drv_major, drv_minor,
    )
    return path, idx, f"{gpu_name}, SM {major}.{minor}"


class OrtRunner:
    def __init__(self, path, gpu):
        try:
            import onnxruntime as ort
        except ImportError as exc:
            raise RuntimeError("Install onnxruntime-gpu for gpu or onnxruntime for cpu") from exc

        provider = "CUDAExecutionProvider" if gpu else "CPUExecutionProvider"
        if provider not in ort.get_available_providers():
            raise RuntimeError(f"{provider} is unavailable in this ONNX Runtime installation")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        providers = [provider]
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
            raise RuntimeError(f"{provider} failed to initialize; check the CUDA 12 and cuDNN 9 libraries")
        self.batch_size = 8 if gpu else 1

    def __call__(self, inputs):
        return self.session.run(list(OUTPUTS), {INPUT: inputs})


_logger_lock = Lock()
_rtx_logger = None


def get_trt_logger(trt):
    # Both runtimes register a process-wide logger, which must outlive both engines.
    global _rtx_logger
    with _logger_lock:
        if _rtx_logger is None:
            _rtx_logger = trt.Logger(trt.Logger.WARNING)
        return _rtx_logger


class RtxRuntimeCache:
    """Keep the native cache and runtime config alive for the lifetime of a context."""

    def __init__(self, path, engine_bytes):
        self.artifact_id = sha256(engine_bytes).hexdigest()
        default = Path(__file__).resolve().parents[1] / "logs" / "trt_runtime_cache"
        folder = Path(os.environ.get("PIPE_INFERENCE_CACHE_DIR") or default)
        self.path = folder / f"{path.stem}.{self.artifact_id[:12]}.rtcache"
        self.config = self.cache = None
        self._saved_size = 0
        self._probed = False

    def create_context(self, engine):
        if not hasattr(engine, "create_runtime_config"):
            return engine.create_execution_context()
        try:
            self.config = engine.create_runtime_config()
            self.cache = self.config.create_runtime_cache()
            if self.path.is_file():
                try:
                    blob = self.path.read_bytes()
                    if self.cache.deserialize(blob):
                        self._saved_size = len(blob)
                    del blob
                except Exception as exc:
                    LOG.warning("Cannot load %s: %s", self.path.name, exc)
                if not self._saved_size:
                    LOG.warning("Rebuilding TensorRT cache %s", self.path.name)
                    self.cache = self.config.create_runtime_cache()
            if not self.config.set_runtime_cache(self.cache):
                raise RuntimeError("Could not attach TensorRT runtime cache")
            if not self._saved_size:
                LOG.info("Compiling TensorRT kernels for %s", self.path.name)
            started = perf_counter()
            context = engine.create_execution_context(self.config)
            if context is None:
                raise RuntimeError("Could not create cached execution context")
            LOG.info("%s: %s (context %.2fs)",
                     "TensorRT cache hit" if self._saved_size else "TensorRT cold start",
                     self.path.name, perf_counter() - started)
            return context
        except Exception as exc:
            LOG.warning("Using uncached TensorRT context for %s: %s", self.path.name, exc)
            self.cache = self.config = None
            return engine.create_execution_context()

    def save_after_probe(self):
        self._probed = True
        if not self._saved_size:
            self.save_if_grown()

    def save_if_grown(self):
        """Capture late JIT kernels on clean shutdown, never publish a failed probe."""
        if self.cache is None or not self._probed:
            return
        try:
            data = self.cache.serialize()
            if data is None:
                return
            blob = bytes(data)
            if len(blob) <= self._saved_size:
                return
            self.path.parent.mkdir(parents=True, exist_ok=True)
            stream = NamedTemporaryFile(dir=self.path.parent, suffix=".tmp", delete=False)
            tmp = Path(stream.name)
            try:
                with stream:
                    stream.write(blob)
                tmp.replace(self.path)
            finally:
                tmp.unlink(missing_ok=True)
            self._saved_size = len(blob)
            LOG.info("Saved TensorRT cache: %s (%d bytes)", self.path.name, len(blob))
        except Exception as exc:
            LOG.warning("Cannot save TensorRT cache %s: %s", self.path.name, exc)


class RtxRunner:
    batch_size = 8

    def __init__(self, path, *, device_index=0):
        try:
            import tensorrt_rtx as trt
            from cuda.bindings import driver
        except ImportError as exc:
            raise RuntimeError("Install TensorRT-RTX CUDA 13 and cuda-bindings for tensorrt") from exc
        if trt.__version__ != RTX_VERSION:
            raise RuntimeError(f"Engine requires TensorRT-RTX {RTX_VERSION}; found {trt.__version__}")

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
                    raise RuntimeError("Could not deserialize the TensorRT-RTX engine for this GPU and runtime")
                self.context = self.runtime_cache.create_context(self.engine)
                if self.context is None:
                    raise RuntimeError("Could not create the TensorRT-RTX execution context")
                self.stream = self.cuda(driver.cuStreamCreate, 1)[0]  # CU_STREAM_NON_BLOCKING
                self.resources.callback(self.cuda, driver.cuStreamDestroy, self.stream)
                self.events = []
                for _ in range(2):
                    ev = self.cuda(driver.cuEventCreate, 2)[0]  # CU_EVENT_DISABLE_TIMING
                    self.resources.callback(self.cuda, driver.cuEventDestroy, ev)
                    self.events.append(ev)
                self.set_shape((self.batch_size, 3, TILE, TILE))
                self._last_shape = (self.batch_size, 3, TILE, TILE)
                self.device_buffers = {}
                self.host_slots = [{}, {}]
                self.buffers = {}
                for name in (INPUT, *OUTPUTS):
                    dtype = np.dtype(trt.nptype(self.engine.get_tensor_dtype(name)))
                    if dtype not in (np.float32, np.float16):
                        raise RuntimeError(f"Unexpected TensorRT-RTX data type for {name}: {dtype}")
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
        if not self.context.set_input_shape(INPUT, shape):
            raise RuntimeError(f"TensorRT-RTX rejected the input shape {shape}")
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
            raise RuntimeError(f"TensorRT-RTX rejected the device address for {name}")
        return device, slot0, slot1

    def __call__(self, inputs):
        cuda = self.driver
        with self.current_device():
            if inputs.shape != self._last_shape:
                self.set_shape(inputs.shape)
            device, host, array = self.buffers[INPUT]
            np.copyto(array[:inputs.size].reshape(inputs.shape), inputs)
            self.cuda(cuda.cuMemcpyHtoDAsync, device, host, inputs.size * array.itemsize, self.stream)
            try:
                if not self.context.execute_async_v3(int(self.stream)):
                    raise RuntimeError("TensorRT-RTX failed to execute the model")
                results = []
                for name in OUTPUTS:
                    device, host, array = self.buffers[name]
                    shape = self.tensor_shape(name)
                    view = array[:int(np.prod(shape))].reshape(shape)
                    self.cuda(cuda.cuMemcpyDtoHAsync, host, device, view.nbytes, self.stream)
                    results.append(view)
            finally:
                self.cuda(cuda.cuStreamSynchronize, self.stream)
            return results

    def iter_batches(self, padded, batches, fill_fn):
        """Double-buffered host-pinned pipeline overlapping CPU input/output work with GPU execution."""
        if not batches:
            return
        cuda = self.driver
        with self.current_device():
            def launch_slot(slot_idx, in_nbytes):
                dev_in = self.device_buffers[INPUT]
                host_in, _ = self.host_slots[slot_idx][INPUT]
                self.cuda(cuda.cuMemcpyHtoDAsync, dev_in, host_in, in_nbytes, self.stream)
                if not self.context.execute_async_v3(int(self.stream)):
                    raise RuntimeError("TensorRT-RTX failed to execute the model")
                views = []
                for name in OUTPUTS:
                    dev_out = self.device_buffers[name]
                    host_out, host_arr = self.host_slots[slot_idx][name]
                    out_shape = self.tensor_shape(name)
                    view = host_arr[:int(np.prod(out_shape))].reshape(out_shape)
                    self.cuda(cuda.cuMemcpyDtoHAsync, host_out, dev_out, view.nbytes, self.stream)
                    views.append(view)
                self.cuda(cuda.cuEventRecord, self.events[slot_idx], self.stream)
                return views

            try:
                # Batch 0 -> slot 0
                prev_slot = 0
                prev_group = batches[0]
                shape0 = (len(prev_group), 3, TILE, TILE)
                _, host_arr0 = self.host_slots[0][INPUT]
                in_view0 = host_arr0[:int(np.prod(shape0))].reshape(shape0)
                fill_fn(padded, prev_group, in_view0)
                if shape0 != self._last_shape:
                    self.set_shape(shape0)
                prev_views = launch_slot(0, in_view0.nbytes)

                for idx in range(1, len(batches)):
                    next_slot = 1 - prev_slot
                    group = batches[idx]
                    shape = (len(group), 3, TILE, TILE)
                    _, host_arr = self.host_slots[next_slot][INPUT]
                    in_view = host_arr[:int(np.prod(shape))].reshape(shape)
                    # Fill next slot while GPU executes prev_slot.
                    fill_fn(padded, group, in_view)
                    prev_synced = False
                    if shape != self._last_shape:
                        # Ensure previous execution completes before changing context input shape.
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


def load_backend(backend, model_dir):
    if backend == "tensorrt":
        path, device_index, device_label = select_tensorrt_engine(model_dir, ENGINE_NAME, ENGINE_NAME_SM75)
        runner = RtxRunner(path, device_index=device_index)
        runner.device_label = device_label
        artifact_id = runner.runtime_cache.artifact_id
    else:
        path = model_dir / ONNX_NAME
        if not path.is_file():
            raise RuntimeError(f"Model file {path.name} is missing from {model_dir}")
        with path.open("rb") as handle:
            artifact_id = file_digest(handle, "sha256").hexdigest()
        runner = OrtRunner(path, gpu=backend == "gpu")
    runner.model_id = CHECKPOINT_ID if artifact_id in CHECKPOINT_ARTIFACTS else f"sha256:{artifact_id}"
    try:
        output_shapes = ((8400, 4), (8400,), (8400, 32), (32, 160, 160))
        batches = {runner.batch_size, len(WINDOWS) % runner.batch_size} - {0}
        for batch in sorted(batches):
            outputs = runner(np.zeros((batch, 3, TILE, TILE), dtype=np.float32))
            if tuple(output.shape for output in outputs) != tuple((batch, *shape) for shape in output_shapes):
                raise RuntimeError(f"Unexpected {backend} output shapes for the segmentation model")
        if isinstance(runner, RtxRunner):
            with runner.current_device():
                runner.runtime_cache.save_after_probe()
    except BaseException:
        if isinstance(runner, RtxRunner):
            runner.close()
        raise
    return runner
