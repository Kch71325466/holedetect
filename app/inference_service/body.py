"""Single-class YOLO11n-Seg inference in the existing inference worker."""
from pathlib import Path
import logging
import numpy as np

from .backends import OrtRunner, RtxRunner, select_tensorrt_engine

LOG = logging.getLogger(__name__)
MODEL_DIR = Path(__file__).resolve().parents[1] / 'models' / 'pipe_body_yolo11n_seg_v1'
ENGINE_NAME = 'pipe_body_fp16.engine'
ENGINE_NAME_SM75 = 'pipe_body_fp16_sm75.engine'
TILE = 640
# Per image: xywh, confidence, and 160x160 logits of the highest-scoring instance.
VALUES = 5 + 160 * 160
MAX_TILES = 64


class BodyRunner:
    def __init__(self, backend):
        self.runner = None
        if backend == 'tensorrt':
            try:
                path, index, _ = select_tensorrt_engine(MODEL_DIR, ENGINE_NAME, ENGINE_NAME_SM75)
                self.runner = RtxRunner(path, device_index=index)
                self.backend = 'tensorrt'
                self._probe()
                with self.runner.current_device():
                    self.runner.runtime_cache.save_after_probe()
                return
            except Exception:
                LOG.warning('Pipe body TensorRT unavailable, using ONNX CPU', exc_info=True)
                self.close()
        self.backend = 'cpu'
        self.runner = OrtRunner(MODEL_DIR / 'pipe_body_fp32.onnx', gpu=False)
        self._probe()

    def _probe(self):
        # Pad partial tail batches to full batch_size on TensorRT-RTX so startup
        # compiles and caches only one batch shape.
        batch = self.runner.batch_size if isinstance(self.runner, RtxRunner) else 1
        x = np.zeros((batch, 3, TILE, TILE), dtype=np.float32)
        shapes = [a.shape for a in self.runner(x)]
        if shapes != [(batch, 8400, 4), (batch, 8400), (batch, 8400, 32), (batch, 32, 160, 160)]:
            raise RuntimeError('Unexpected pipe body segmentation output shapes')

    def close(self):
        if hasattr(self.runner, 'close'):
            self.runner.close()
        self.runner = None

    def predict(self, payload):
        images = np.frombuffer(payload, dtype=np.uint8).reshape(-1, TILE, TILE)
        result = np.empty((len(images), VALUES), dtype='<f4')
        step = self.runner.batch_size
        pad_tail = isinstance(self.runner, RtxRunner)
        for start in range(0, len(images), step):
            batch = images[start:start + step]
            n = len(batch)
            if pad_tail and n < step:
                padded = np.full((step, TILE, TILE), 114, dtype=np.uint8)
                padded[:n] = batch
                batch = padded
            mono = batch.astype(np.float32) * np.float32(1 / 255)
            boxes, scores, coefs, protos = self.runner(np.repeat(mono[:, None], 3, axis=1))
            for i, k in enumerate(scores[:n].argmax(axis=1)):
                row = result[start + i]
                row[:4] = boxes[i, k]
                row[4] = scores[i, k]
                # Copy out of this batch's reusable TRT buffers before the next enqueue.
                row[5:] = np.einsum('i,ijk->jk', coefs[i, k].astype(np.float32, copy=False),
                                     protos[i].astype(np.float32, copy=False)).ravel()
        if not np.isfinite(result).all():
            raise ValueError('Non-finite body mask')
        return result.tobytes()
