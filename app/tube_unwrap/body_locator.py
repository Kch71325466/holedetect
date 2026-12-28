"""Translate tiled pipe-body predictions into camera-space profiles for tube_unwrap."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import http.client
import math
from time import perf_counter
from urllib.parse import urlsplit

import cv2
import numpy as np

from tube_unwrap.geometry import BodyGeometry, CameraCalibration, locate_body

HEIGHT = 2048
WIDTH = 1792
TILE = 640
OVERLAP = 256
VALUES = 5 + 160 * 160


def tile_starts(height: int) -> list[int]:
    if not HEIGHT <= height <= 28000:
        raise ValueError('图像高度超出钢管模型范围')
    count = math.ceil((height - HEIGHT) / (HEIGHT - OVERLAP)) + 1
    return np.linspace(0, height - HEIGHT, count).round().astype(int).tolist()


def _request(url, tiles):
    addr = urlsplit(url)
    if addr.scheme != 'http' or addr.hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise ValueError('钢管定位需要本机推理服务')
    conn = http.client.HTTPConnection(addr.hostname, addr.port, timeout=30)
    try:
        conn.request('POST', '/v1/pipe-body', memoryview(tiles).cast('B'),
                     {'Content-Type': 'application/octet-stream'})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f'钢管定位服务 HTTP {response.status}')
        expected = len(tiles) * VALUES * 4
        payload = response.read(expected + 1)
        if len(payload) != expected:
            raise ValueError('钢管预测数据长度不符')
        pred = np.frombuffer(payload, dtype='<f4').reshape(len(tiles), VALUES)
        if not np.isfinite(pred).all():
            raise ValueError('钢管模型输出非有限坐标')
        return pred, response.getheader('X-Body-Backend', 'unknown')
    finally:
        conn.close()


def _decode(row):
    cx, cy, bw, bh, score = map(float, row[:5])
    if not 0.25 <= score <= 1.0:
        raise ValueError('钢管切片置信度不足')
    # Training tiles are 1792x2048: the letterbox adds 40 pixels per side at 640.
    scale = HEIGHT / TILE
    x1, x2 = [min(WIDTH, max(0, round((cx - 40 + s * bw / 2) * scale))) for s in (-1, 1)]
    y1, y2 = [min(HEIGHT, max(0, round((cy + s * bh / 2) * scale))) for s in (-1, 1)]
    if x2 <= x1 or y2 <= y1:
        raise ValueError('钢管切片无有效区域')
    logits = row[5:].reshape(160, 160)[:, 10:-10]
    data = cv2.resize(logits, (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)
    mask = np.zeros((HEIGHT, WIDTH), dtype=np.uint8)
    mask[y1:y2, x1:x2] = data[y1:y2, x1:x2] > 0
    return mask


def _fit_end(z, values):
    good = np.ones(len(values), bool)
    for _ in range(3):
        if good.mean() < 0.5 or np.ptp(z[good]) < 0.9:
            raise ValueError('管端曲线支持不足')
        curve = np.polynomial.polynomial.polyfit(z[good], values[good], 3)
        delta = abs(np.polynomial.polynomial.polyval(z, curve) - values)
        good = delta < max(4, 3 * np.median(delta))
    # Both OpenCV remap grids must stay float32, including the polynomial terms.
    if np.ptp(np.polynomial.polynomial.polyval(np.linspace(-1, 1, 33), curve)) > 100:
        raise ValueError('管端变化异常')
    return curve.astype(np.float32)


def _profile(pred, starts, height, camera):
    mask = np.zeros((height, WIDTH), np.uint8)
    # The nearest tile centre wins in each overlap, equivalent to thresholding
    # a linear blend of two binary masks, with a union at an exact tie.
    for i, (start, row) in enumerate(zip(starts, pred, strict=True)):
        tile = _decode(row)
        overlap = starts[i - 1] + HEIGHT - start if i else 0
        cut = overlap // 2
        if overlap % 2:
            tile[cut] |= mask[start + cut]
        mask[start + cut:start + HEIGHT] = tile[cut:]
    left = mask.argmax(axis=1)
    right = WIDTH - 1 - cv2.flip(mask, 1).argmax(axis=1)
    right[~mask.any(axis=1)] = -1
    rows = np.flatnonzero(right - left > 50)
    if rows.size < 0.55 * height or np.diff(rows).max() > 25:
        raise ValueError('钢管主体缺失或断开')
    mid = rows[len(rows)//10:len(rows)*9//10]
    xl, xr = (float(np.median(side[mid])) for side in (left, right))
    center, radius = (xl+xr)/2, (xr-xl)/2
    if not 0.55 * camera.radius <= radius <= 1.5 * camera.radius or xl < 5 or xr > WIDTH-6:
        raise ValueError('钢管宽度或位置与标定不符')
    xs = np.arange(round(xl)+16, round(xr)-15)
    section = np.ascontiguousarray(mask[:, xs].T)
    first = section.argmax(1)
    last = height-1-section[:, ::-1].argmax(1)
    usable = section.any(1) & ((last-first) > height*0.45)
    if usable.mean() < 0.6:
        raise ValueError('管端可见范围不足')
    z = (xs[usable]-center)/radius
    tip, tail = (_fit_end(z, a[usable]) for a in (first, last))
    top, bottom = float(tip[0]), float(tail[0])
    sy = int(min(64, top-5, height-bottom-5))
    if sy < 16 or bottom-top < height*0.55:
        raise ValueError('管端未拍全')
    ys = np.arange(int(top)+70, int(bottom)-70)
    good = ys[(right-left)[ys] > radius]
    if len(good) < 0.97*len(ys) or np.mean(abs((right-left)[ys]-2*radius) > 0.4*radius) > 0.05:
        raise ValueError('钢管轮廓不连续')
    l, r = (np.interp(np.arange(height), good, v[good]).astype(np.float32) for v in (left, right))
    cal = replace(camera, left=xl, right=xr, top=top, bottom=bottom,
                  search_x=max(32, int(radius*0.22)), search_y=sy)
    return BodyGeometry(l, r, top, bottom, tip, tail, None), cal


def _locate_view(job):
    frame, camera, starts, pred, mode = job
    body, cal = _profile(pred, starts, frame.shape[0], camera)
    if mode == 'hybrid':
        for gain in (1.0, 2.0):
            try:
                fine = locate_body(frame, cal, edge_gain=gain)
            except ValueError:
                continue
            rows = slice(round(fine.top)+110, round(fine.bottom)-110)
            delta = np.maximum(abs(fine.left[rows]-body.left[rows]), abs(fine.right[rows]-body.right[rows]))
            if max(abs(fine.top-body.top), abs(fine.bottom-body.bottom)) <= 45 and np.percentile(delta, 95) <= 28:
                return fine, cal, 'refined'
    return body, cal, 'mask'


def locate_views(frames, cameras, mode, url, executor: ThreadPoolExecutor | None):
    start = perf_counter()
    if any(frame.shape[1] != WIDTH for frame in frames):
        raise ValueError('钢管模型只适用于 1792 像素宽的原图')
    positions = [tile_starts(frame.shape[0]) for frame in frames]
    tiles = np.full((sum(map(len, positions)), TILE, TILE), 114, dtype=np.uint8)
    n = 0
    for frame, offsets in zip(frames, positions):
        for y in offsets:
            cv2.resize(frame[y:y+HEIGHT], (560, TILE), dst=tiles[n, :, 40:600], interpolation=cv2.INTER_LINEAR)
            n += 1
    preds, backend = _request(url, tiles)
    del tiles
    jobs = []
    pos = 0
    for frame, cam, offsets in zip(frames, cameras, positions, strict=True):
        jobs.append((frame, cam, offsets, preds[pos:pos+len(offsets)], mode))
        pos += len(offsets)
    results = list(map(_locate_view, jobs) if executor is None else executor.map(_locate_view, jobs))
    lengths = [body.bottom - body.top for body, _, _ in results]
    if len(results) != 4 or np.ptp(lengths) > max(120, 0.04*np.median(lengths)):
        raise ValueError('四视角钢管长度不一致')
    return [(body, cam) for body, cam, _ in results], {
        'mode': mode, 'backend': backend, 'model': 'pipe_body_yolo11n_seg_v1',
        'views': [result[2] for result in results], 'tiles': n,
        'min_confidence': round(float(preds[:, 4].min()), 4),
        'elapsed_ms': round((perf_counter()-start)*1000, 1),
    }
