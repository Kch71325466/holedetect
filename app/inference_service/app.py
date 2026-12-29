"""HTTP entry point for local panorama inference."""

import asyncio
import logging
import os
import re
import struct
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from functools import partial
from pathlib import Path
from time import perf_counter

import cv2
import numpy as np
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import ClientDisconnect
from starlette.responses import JSONResponse, Response

from .body import BodyRunner, MAX_TILES, TILE as BODY_TILE
from starlette.routing import Route

from .backends import BACKENDS, load_backend
from .pipeline import (
    TILE, WORK_WIDTH, CANDIDATE_CONFIDENCE, CONFIDENCE, MaskBudgetExceeded,
    accepted_holes, prepare_canonical_padded, segment, segment_padded,
)
from .surface_defects import (
    SurfaceDefectBundle,
    detect_detail_defects,
    detect_scratch_defects,
    detect_weld_defects,
    detect_white_paint,
    load_surface_bundle,
    prepare_surface_features,
    suppress_paint_blob_slugs,
    suppress_weld_overlap_cuts,
)

LOG = logging.getLogger(__name__)
DEFAULT_MODEL_DIR = (
    Path(__file__).resolve().parents[1]
    / "models" / "pipe_hole_yolo_world_seg_m_v1" / "ONNX_TensorRT_FP16"
)
PNG_HEADER = b"\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"
MAX_BODY_BYTES = 32 * 1024 * 1024
MAX_PIXELS = 32 * 1024 * 1024
MAX_DIMENSION = 16384


async def read_body(request):
    media_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if media_type not in ("image/png", "application/octet-stream"):
        raise HTTPException(415, "Content-Type must be image/png or application/octet-stream")
    expected_length = None
    content_length = request.headers.get("content-length")
    if content_length is not None:
        if not re.fullmatch(r"[0-9]{1,20}", content_length):
            raise HTTPException(400, "Invalid Content-Length")
        expected_length = int(content_length)
        if expected_length > MAX_BODY_BYTES:
            raise HTTPException(413, "Upload body exceeds the upload limit")

    if expected_length and expected_length > 0:
        payload = bytearray(expected_length)
        view = memoryview(payload)
        offset = 0
        overflow = False
        try:
            async with asyncio.timeout(30):
                async for chunk in request.stream():
                    n = len(chunk)
                    if not n:
                        continue
                    if not overflow and offset + n <= expected_length:
                        view[offset:offset + n] = chunk
                        offset += n
                    else:
                        if not overflow:
                            view.release()
                            del payload[offset:]
                            overflow = True
                        if len(payload) + n > MAX_BODY_BYTES:
                            raise HTTPException(413, "Upload body exceeds the upload limit")
                        payload.extend(chunk)
        except TimeoutError as exc:
            raise HTTPException(408, "Image upload timed out") from exc
        except ClientDisconnect as exc:
            raise HTTPException(400, "Image upload interrupted") from exc
        finally:
            if not overflow:
                view.release()
        if not overflow and offset < expected_length:
            del payload[offset:]
        return media_type, payload

    payload = bytearray()
    try:
        async with asyncio.timeout(30):
            async for chunk in request.stream():
                if len(payload) + len(chunk) > MAX_BODY_BYTES:
                    raise HTTPException(413, "Upload body exceeds the upload limit")
                payload.extend(chunk)
    except TimeoutError as exc:
        raise HTTPException(408, "Image upload timed out") from exc
    except ClientDisconnect as exc:
        raise HTTPException(400, "Image upload interrupted") from exc
    return media_type, payload


def infer(
    payload,
    backend,
    cut_x,
    runner,
    *,
    media_type="image/png",
    raw_dims=None,
    surface_bundle: SurfaceDefectBundle | None = None,
    aux_executor: ThreadPoolExecutor | None = None,
):
    start = perf_counter()
    if media_type == "application/octet-stream":
        if raw_dims is None:
            raise HTTPException(422, "Specify integer width and height for raw Mono8 payload")
        width, height = raw_dims
        if max(width, height) > MAX_DIMENSION or width * height > MAX_PIXELS:
            raise HTTPException(413, "Image dimensions exceed the decode limit")
        if min(width, height) < 2:
            raise HTTPException(422, "Image must be at least 2 pixels wide and high")
        if not 0 <= cut_x < width:
            raise HTTPException(422, f"cut_x must be between 0 and {width - 1}")
        if len(payload) != width * height:
            raise HTTPException(400, "Raw Mono8 payload length does not match width * height")
        image = np.frombuffer(payload, dtype=np.uint8).reshape(height, width)
    else:
        if len(payload) < 33 or not payload.startswith(PNG_HEADER):
            raise HTTPException(400, "Body must be a valid PNG with an IHDR header")
        width, height = struct.unpack_from(">II", payload, 16)
        if max(width, height) > MAX_DIMENSION or width * height > MAX_PIXELS:
            raise HTTPException(413, "PNG dimensions exceed the decode limit")
        if min(width, height) < 2:
            raise HTTPException(422, "PNG must be at least 2 pixels wide and high")
        if not 0 <= cut_x < width:
            raise HTTPException(422, f"cut_x must be between 0 and {width - 1}")
        try:
            image = cv2.imdecode(np.frombuffer(payload, np.uint8), cv2.IMREAD_GRAYSCALE)
        except cv2.error as exc:
            raise HTTPException(400, "PNG could not be decoded") from exc
        if image is None or image.shape != (height, width):
            raise HTTPException(400, "PNG could not be decoded")
    anomalies: list[dict] = []
    aux_future = None
    try:
        has_aux = surface_bundle is not None and (
            surface_bundle.detail_runner is not None or surface_bundle.paint_runner is not None
        )
        if has_aux:
            padded = prepare_canonical_padded(image, cut_x)
            canonical = padded[:, :WORK_WIDTH]

            def _run_cpu_aux():
                features = prepare_surface_features(canonical)
                paint = (
                    detect_white_paint(
                        canonical,
                        surface_bundle.paint_runner,
                        width,
                        height,
                        cut_x,
                        small=features.small_coarse if features is not None else None,
                    )
                    if surface_bundle.paint_runner is not None
                    else []
                )
                return features, paint

            surface_features = None
            paint_anomalies: list[dict] = []
            if aux_executor is not None:
                aux_future = aux_executor.submit(_run_cpu_aux)
            else:
                surface_features, paint_anomalies = _run_cpu_aux()
            # Surface analysis needs the unfiltered mask evidence to distinguish
            # retained slugs from open holes. Count holes only after that step.
            holes = segment_padded(padded, width, height, cut_x, runner, threshold=CANDIDATE_CONFIDENCE)
            detail_anomalies = (
                detect_detail_defects(padded, surface_bundle.detail_runner, holes, width, height, cut_x)
                if surface_bundle.detail_runner is not None
                else []
            )
            if aux_future is not None:
                surface_features, paint_anomalies = aux_future.result()
                aux_future = None
            weld_anomalies = detect_weld_defects(
                canonical,
                holes,
                width,
                height,
                cut_x,
                features=surface_features,
                paint_anomalies=paint_anomalies,
            )
            scratch_anomalies = detect_scratch_defects(
                canonical,
                holes,
                weld_anomalies,
                width,
                height,
                cut_x,
                features=surface_features,
                paint_anomalies=paint_anomalies,
            )
            detail_anomalies = suppress_paint_blob_slugs(
                detail_anomalies, paint_anomalies, canonical, width, height, cut_x,
            )
            detail_anomalies = suppress_weld_overlap_cuts(detail_anomalies, weld_anomalies)
            anomalies = detail_anomalies + paint_anomalies + weld_anomalies + scratch_anomalies
        else:
            holes = segment(image, cut_x, runner, threshold=CANDIDATE_CONFIDENCE)
    except MaskBudgetExceeded as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        LOG.exception("%s inference failed", backend)
        raise HTTPException(500, f"{backend} inference failed: {exc}") from exc
    finally:
        if aux_future is not None and not aux_future.done() and not aux_future.cancel():
            try:
                aux_future.exception()
            except Exception:
                pass
    result = {
        "width": width,
        "height": height,
        "backend": backend,
        "elapsed_ms": round((perf_counter() - start) * 1000, 2),
        "holes": accepted_holes(holes),
        "hole_min_confidence": CONFIDENCE,
        "filtered_hole_count": sum(h["score"] < CONFIDENCE for h in holes),
    }
    if has_aux:
        result["anomalies"] = anomalies
    if getattr(runner, "model_id", None):
        result["model_id"] = runner.model_id
    return result


def create_app(enabled=None, model_dir=None, *, load_runner=load_backend):
    if enabled is None:
        enabled = tuple(part.strip() for part in os.getenv("PIPE_INFERENCE_BACKENDS", "cpu").split(","))
    if not enabled or set(enabled) - set(BACKENDS) or len(set(enabled)) != len(enabled):
        raise ValueError("PIPE_INFERENCE_BACKENDS must list one or more of cpu,gpu,tensorrt without duplicates")
    if model_dir is None:
        model_dir = Path(os.getenv("PIPE_INFERENCE_MODEL_DIR", str(DEFAULT_MODEL_DIR)))

    @asynccontextmanager
    async def lifespan(app):
        cv2.setNumThreads(2)
        loop = asyncio.get_running_loop()
        executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pipe-inference")
        aux_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pipe-aux-cpu")
        runners = {}
        surface_bundles: dict[str, SurfaceDefectBundle] = {}
        statuses = {name: {"available": False, "detail": "Backend is disabled"} for name in BACKENDS}
        app.state.body_runner = None
        app.state.body_lock = asyncio.Lock()
        app.state.runners = runners
        app.state.surface_bundles = surface_bundles
        app.state.statuses = statuses
        app.state.executor = executor
        app.state.aux_executor = aux_executor
        app.state.inflight = asyncio.Lock()
        app.state.warmup_running = False

        def close_runners():
            if app.state.body_runner is not None:
                try:
                    app.state.body_runner.close()
                except Exception:
                    LOG.exception("Could not close pipe body model")
            seen_aux = set()
            for name, bundle in surface_bundles.items():
                for aux in (bundle.detail_runner, bundle.paint_runner):
                    if aux is not None and id(aux) not in seen_aux and hasattr(aux, "close"):
                        seen_aux.add(id(aux))
                        try:
                            aux.close()
                        except Exception:
                            LOG.exception("Could not close %s auxiliary runner", name)
            for name, runner in runners.items():
                if hasattr(runner, "close"):
                    try:
                        runner.close()
                    except Exception:
                        LOG.exception("Could not close %s backend", name)

        shared_paint_runner = None
        try:
            for name in enabled:
                started = perf_counter()
                with_surface = load_runner is load_backend and model_dir.is_dir()
                load_aux = partial(load_surface_bundle, name, model_dir, shared_paint_runner=shared_paint_runner)
                # Distinct TensorRT contexts and streams can compile and probe in parallel.
                surface_task = None
                if with_surface and name == "tensorrt":
                    surface_task = loop.run_in_executor(aux_executor, load_aux)
                try:
                    runner = await loop.run_in_executor(executor, load_runner, name, model_dir)
                except Exception as exc:
                    statuses[name]["detail"] = str(exc) or type(exc).__name__
                    LOG.warning("%s backend unavailable: %s", name, statuses[name]["detail"])
                    if surface_task is not None:
                        bundle = await surface_task
                        if bundle.paint_runner is shared_paint_runner:
                            bundle.paint_runner = None
                        await loop.run_in_executor(aux_executor, bundle.close)
                    continue
                runners[name] = runner
                status = {"available": True}
                if getattr(runner, "model_id", None):
                    status["model_id"] = runner.model_id
                if getattr(runner, "device_label", None):
                    status["device"] = runner.device_label
                if with_surface:
                    if surface_task is None:
                        surface_task = loop.run_in_executor(executor, load_aux)
                    bundle = await surface_task
                    if bundle.paint_runner is not None:
                        shared_paint_runner = bundle.paint_runner
                    surface_bundles[name] = bundle
                    status["surface_defects"] = bundle.status()
                statuses[name] = status
                LOG.info("%s startup probe completed in %.2fs", name, perf_counter() - started)
            if (runners and load_runner is load_backend and model_dir == DEFAULT_MODEL_DIR
                    and os.getenv("PIPE_BODY_LOCATOR") != "classic"):
                try:
                    mode = "tensorrt" if "tensorrt" in runners else "cpu"
                    app.state.body_runner = await loop.run_in_executor(executor, BodyRunner, mode)
                    LOG.info("Pipe body YOLO11n-Seg ready on %s", app.state.body_runner.backend)
                except Exception:
                    LOG.exception("Pipe body model unavailable, preserving classical localization")
            yield
        finally:
            try:
                await loop.run_in_executor(executor, close_runners)
            finally:
                aux_executor.shutdown()
                executor.shutdown()

    async def health(request):
        state = request.app.state
        ready = bool(state.runners)
        return JSONResponse(
            {"status": "ok" if ready else "unavailable", "backends": state.statuses,
             "hole_min_confidence": CONFIDENCE, "body_locator": getattr(state.body_runner, "backend", None)},
            status_code=200 if ready else 503,
        )

    async def body_route(request):
        state = request.app.state
        body = state.body_runner
        if body is None:
            raise HTTPException(503, "Pipe body model unavailable")
        if state.body_lock.locked():
            raise HTTPException(503, "Pipe body model busy")
        async with state.body_lock:
            kind, payload = await read_body(request)
            tile = BODY_TILE * BODY_TILE
            if kind != "application/octet-stream" or not 0 < len(payload) <= MAX_TILES * tile or len(payload) % tile:
                raise HTTPException(422, "Expected packed 640x640 Mono8 tiles")
            output = await asyncio.get_running_loop().run_in_executor(state.executor, body.predict, payload)
            return Response(output, media_type="application/octet-stream", headers={"X-Body-Backend": body.backend})

    async def segment_route(request):
        params = request.query_params
        backends = params.getlist("backend")
        if len(backends) != 1 or backends[0] not in BACKENDS:
            raise HTTPException(422, "Specify one backend: cpu, gpu, or tensorrt")
        backend = backends[0]
        cuts = params.getlist("cut_x")
        if len(cuts) != 1 or not re.fullmatch(r"[+-]?[0-9]{1,10}", cuts[0]):
            raise HTTPException(422, "Specify one integer cut_x")

        state = request.app.state
        if backend not in state.runners:
            raise HTTPException(503, f"{backend} unavailable: {state.statuses[backend]['detail']}")
        if state.inflight.locked():
            raise HTTPException(503, "Inference service is busy", headers={"Retry-After": "1"})
        async with state.inflight:
            media_type, payload = await read_body(request)
            raw_dims = None
            if media_type == "application/octet-stream":
                widths = params.getlist("width")
                heights = params.getlist("height")
                if (len(widths) != 1 or len(heights) != 1
                        or not re.fullmatch(r"[0-9]{1,6}", widths[0])
                        or not re.fullmatch(r"[0-9]{1,6}", heights[0])):
                    raise HTTPException(422, "Specify integer width and height for raw Mono8 payload")
                raw_dims = (int(widths[0]), int(heights[0]))
            response = await asyncio.get_running_loop().run_in_executor(
                state.executor,
                lambda: infer(
                    payload,
                    backend,
                    int(cuts[0]),
                    state.runners[backend],
                    media_type=media_type,
                    raw_dims=raw_dims,
                    surface_bundle=state.surface_bundles.get(backend),
                    aux_executor=state.aux_executor,
                ),
            )
            return JSONResponse(response)

    async def warmup_route(request):
        params = request.query_params
        backends = params.getlist("backend")
        if len(backends) != 1 or backends[0] not in BACKENDS:
            raise HTTPException(422, "Specify one backend: cpu, gpu, or tensorrt")
        backend = backends[0]
        state = request.app.state
        if backend not in state.runners:
            raise HTTPException(503, f"{backend} unavailable: {state.statuses[backend]['detail']}")
        if state.inflight.locked() or state.warmup_running:
            return JSONResponse({"status": "busy", "backend": backend})
        state.warmup_running = True
        started = perf_counter()
        try:
            runner = state.runners[backend]
            bundle = state.surface_bundles.get(backend)
            batch = max(1, int(getattr(runner, "batch_size", 1)))

            def _run_warmup():
                zeros = np.zeros((batch, 3, TILE, TILE), dtype=np.float32)
                runner(zeros)
                if bundle is not None and bundle.detail_runner is not None:
                    d_batch = max(1, int(getattr(bundle.detail_runner, "batch_size", 1)))
                    bundle.detail_runner(zeros[:d_batch] if d_batch <= batch else np.zeros((d_batch, 3, TILE, TILE), dtype=np.float32))

            await asyncio.get_running_loop().run_in_executor(state.executor, _run_warmup)
        except Exception as exc:
            LOG.warning("%s warmup failed: %s", backend, exc)
            raise HTTPException(500, f"{backend} warmup failed: {exc}") from exc
        finally:
            state.warmup_running = False
        return JSONResponse({
            "status": "ok",
            "backend": backend,
            "elapsed_ms": round((perf_counter() - started) * 1000, 2),
        })

    async def http_error(_request, exc):
        return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)

    return Starlette(
        routes=[
            Route("/health", health),
            Route("/v1/pipe-body", body_route, methods=["POST"]),
            Route("/v1/segment", segment_route, methods=["POST"]),
            Route("/v1/warmup", warmup_route, methods=["POST"]),
        ],
        lifespan=lifespan,
        exception_handlers={HTTPException: http_error},
    )


app = create_app()
