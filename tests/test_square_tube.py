"""Unit and real-capture regression tests for square/flat-face tube stitching and template enrollment."""
from __future__ import annotations

import json
import os
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

import tube_unwrap_bridge as bridge
from pipe_inspection import PipeInspection, PipelineCoordinator
from tube_unwrap import TubeUnwrapper, UnwrapStatus
from tube_unwrap.geometry import BodyGeometry


def _make_synthetic_square_packets(height: int = 2048, width: int = 1792, *, notch_cam1: bool = True):
    """Synthesize four distinct orthogonal flat faces with optional deep end notches on cam_90."""
    rng = np.random.default_rng(20261229)
    top, bottom = 220, height - 220
    # Four distinct face spans narrower than the 442..468 px round-tube reference.
    spans = [(815, 1165), (755, 1105), (690, 1080), (945, 1335)]
    packets = {}
    for slot, (xl, xr) in enumerate(spans):
        bg = np.clip(60 + 25 * np.sin(np.linspace(0, 3 * np.pi, width) + slot), 20, 120).astype(np.uint8)
        frame = np.tile(bg, (height, 1))
        # Add realistic moving surface texture on each flat face.
        face_w = xr - xl
        face_h = bottom - top
        tex = rng.normal(205.0, 14.0, size=(face_h // 4, face_w // 4)).astype(np.float32)
        tex = cv2.resize(tex, (face_w, face_h), interpolation=cv2.INTER_LINEAR)
        frame[top:bottom, xl:xr] = np.clip(tex, 130, 250).astype(np.uint8)
        # Put distinct dark holes per face so faces are genuinely different and non-overlapping.
        for k in range(2 + slot):
            cy = top + 250 + k * 260
            cx = xl + 80 + ((slot * 53 + k * 71) % max(40, face_w - 160))
            cv2.circle(frame, (cx, cy), 22, 18, -1)
        if notch_cam1 and slot == 1:
            # Deep U-notches at both ends covering >60% of the face width (like cam_90).
            nl, nr = xl + 55, xr - 55
            frame[top:top + 140, nl:nr] = bg[nl:nr]
            frame[bottom - 140:bottom, nl:nr] = bg[nl:nr]
        packets[slot] = SimpleNamespace(width=width, height=height, data=frame.tobytes())
    return packets


def _load_capture_packets(folder: Path):
    packets = {}
    for slot, angle in enumerate((0, 90, 180, 270)):
        img = cv2.imdecode(np.fromfile(str(folder / f"cam_{angle}.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        packets[slot] = SimpleNamespace(width=img.shape[1], height=img.shape[0], data=img.tobytes())
    return packets


class SyntheticSquareTubeTests(unittest.TestCase):
    def test_synthetic_square_tube_with_and_without_end_notches_uses_flat_faces(self):
        with patch.dict(os.environ, PIPE_BODY_LOCATOR="classic"):
            svc = bridge.TubeUnwrapBridge()
        for notch in (True, False):
            with self.subTest(notch=notch):
                pkts = _make_synthetic_square_packets(notch_cam1=notch)
                res = svc.process_packets(pkts, output_size=(384, 1000))
                self.assertTrue(res.ok, res.message)
                self.assertEqual(res.phase_calibration_id, "flat-faces-v1")
                self.assertEqual(res.image.shape, (1000, 384))
                self.assertEqual(res.panorama_seam.cut_x, 0)

    def test_synthetic_square_tube_rejects_duplicate_flat_truncated_and_lost_rows(self):
        with patch.dict(os.environ, PIPE_BODY_LOCATOR="classic"):
            svc = bridge.TubeUnwrapBridge()
        base = _make_synthetic_square_packets(notch_cam1=True)
        for kind in ("duplicate", "flat", "truncated", "black", "white"):
            with self.subTest(kind=kind):
                pkts = dict(base)
                cam = base[3]
                if kind == "duplicate":
                    pkts[3] = base[0]
                else:
                    raw = bytearray(cam.data)
                    w = cam.width
                    if kind == "flat":
                        raw[:] = bytes([120]) * len(raw)
                    elif kind == "truncated":
                        del raw[-400 * w:]
                    else:
                        v = 255 if kind == "white" else 0
                        raw[900 * w:940 * w] = bytes([v]) * (40 * w)
                    pkts[3] = SimpleNamespace(width=w, height=len(raw) // w, data=bytes(raw))
                res = svc.process_packets(pkts, output_size=(384, 1000))
                self.assertFalse(res.ok, f"Fault {kind} should be rejected")
                self.assertIsNone(res.image)
                self.assertIsNone(res.phase_calibration_id)

    def test_non_reference_cylindrical_overlap_blocks_flat_face_fallback(self):
        # If a non-reference tube still shows cylindrical pair overlap (e.g. swapped round pipe),
        # TubeUnwrapper must NOT grant allow_face_fallback.
        with patch.dict(os.environ, PIPE_BODY_LOCATOR="classic"):
            svc = bridge.TubeUnwrapBridge()
        frames = [np.full((1024, 1792), 115, np.uint8) for _ in range(4)]
        recipe = svc._build_recipe(frames, [(100, 924)] * 4, (384, 640))
        profiles = []
        for cam in recipe.cameras:
            left = np.full(1024, cam.center - 170.0, np.float32)
            body = BodyGeometry(
                left, left + 340.0, 100.0, 924.0,
                np.array([100.0, 0.0, 0.0, 0.0], np.float32),
                np.array([924.0, 0.0, 0.0, 0.0], np.float32),
            )
            profiles.append((body, cam))
        engine = TubeUnwrapper(recipe)
        with patch("tube_unwrap.estimate_ring_alignment", return_value=None), \
             patch("tube_unwrap.has_cylindrical_pair_overlap", return_value=True):
            res_swapped = engine.process(frames, body_profiles=profiles)
        self.assertEqual(res_swapped.status, UnwrapStatus.REVIEW)
        self.assertFalse(res_swapped.allow_face_fallback)

        with patch("tube_unwrap.estimate_ring_alignment", return_value=None), \
             patch("tube_unwrap.has_cylindrical_pair_overlap", return_value=False):
            res_flat = engine.process(frames, body_profiles=profiles)
        self.assertEqual(res_flat.status, UnwrapStatus.REVIEW)
        self.assertTrue(res_flat.allow_face_fallback)

    def test_flat_faces_template_enrollment_and_round_phase_isolation(self):
        fake_holes = [
            {"center": [120.0, 1200.0 + i * 900.0], "area": 3000.0, "score": 0.95,
             "contours": [[[100.0, 1180.0 + i * 900.0], [140.0, 1180.0 + i * 900.0],
                           [140.0, 1220.0 + i * 900.0], [100.0, 1220.0 + i * 900.0]]]}
            for i in range(5)
        ]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with PipeInspection(root / "settings.json") as insp:
                fake_svc = SimpleNamespace(
                    mode="idle",
                    start_acquisition=lambda: setattr(fake_svc, "mode", "acquisition"),
                    stop_acquisition=lambda: setattr(fake_svc, "mode", "idle"),
                )
                coord = PipelineCoordinator(insp, fake_svc)
                info = {
                    "pipe_id": "pipe_sq_001",
                    "width": 1152,
                    "height": 7500,
                    "panorama_seam": {"cut_x": 0, "status": "fixed"},
                    "phase_calibration_id": "flat-faces-v1",
                }
                coord.start_sample_capture()
                coord.on_panorama_ready(b"fake-png", info)
                self.assertEqual(coord.sample_capture_state()["status"], "captured")
                with patch.object(insp, "_segment", return_value={
                    "width": 1152, "height": 7500, "cut_x": 0,
                    "phase_calibration_id": "flat-faces-v1",
                    "holes": fake_holes, "anomalies": [],
                }):
                    state = insp.record_template("方管样管", b"fake-png", info)
                self.assertTrue(any(t["name"] == "方管样管" for t in state["templates"]))

                # A round-tube capture (auto-ring-v1) against a square-tube template must not pass.
                insp.set_enabled(True)
                round_info = dict(info, pipe_id="pipe_rd_001", phase_calibration_id="auto-ring-v1")
                insp.submit(b"round-png", round_info, root)
                verdict = insp.wait_result("pipe_rd_001", timeout=4)
                self.assertEqual(verdict["status"], "fail")
                self.assertEqual(verdict["reason_code"], "phase_calibration_mismatch")


class RealSquareTubeCaptureTests(unittest.TestCase):
    SQ_DIRS = (
        ROOT / "app/captures/2026-12-29/1229/不通过/pipe_20261229_120541_476",
        ROOT / "app/captures/pipe_20261229_115535_476",
        ROOT / "app/captures/pipe_20261229_115423_841",
        ROOT / "app/captures/2026-12-29/1229/不通过/pipe_20261229_124319_011",
        ROOT / "app/captures/2026-12-29/1229/不通过/pipe_20261229_121604_420",
    )
    EMPTY_DIR = ROOT / "app/captures/2026-12-29/1229/不通过/pipe_20261229_122015_795"

    def test_real_square_tube_captures_unwrap_cleanly_in_classic_mode(self):
        present = [d for d in self.SQ_DIRS if d.is_dir()]
        if not present:
            self.skipTest("Site square-tube captures not present")
        with patch.dict(os.environ, PIPE_BODY_LOCATOR="classic"), ThreadPoolExecutor(3) as pool:
            svc = bridge.TubeUnwrapBridge(localization_executor=pool)
            for folder in present:
                with self.subTest(pipe_id=folder.name):
                    res = svc.process_packets(_load_capture_packets(folder), output_size=(1152, 7500))
                    self.assertTrue(res.ok, res.message)
                    self.assertEqual(res.phase_calibration_id, "flat-faces-v1")
                    self.assertEqual(res.image.shape, (7500, 1152))
                    self.assertEqual(res.panorama_seam.cut_x, 0)
                    # Verify each face quadrant matches expected physical width range (~280..420 px).
                    widths = [b[1] - b[0] for b in res.bounds]
                    self.assertTrue(all(280.0 <= w <= 420.0 for w in widths), f"Unexpected widths: {widths}")

    def test_real_empty_or_partial_capture_remains_rejected(self):
        if not self.EMPTY_DIR.is_dir():
            self.skipTest("Site empty capture not present")
        with patch.dict(os.environ, PIPE_BODY_LOCATOR="classic"), ThreadPoolExecutor(3) as pool:
            svc = bridge.TubeUnwrapBridge(localization_executor=pool)
            res = svc.process_packets(_load_capture_packets(self.EMPTY_DIR), output_size=(1152, 7500))
            self.assertFalse(res.ok)
            self.assertIsNone(res.image)
            self.assertIsNone(res.phase_calibration_id)

    def test_real_round_tube_still_uses_cylindrical_auto_ring_and_rejects_faults(self):
        matches = list((ROOT / "app/captures").rglob("pipe_20261228_160243_896"))
        if not matches:
            self.skipTest("Site round-tube capture not present")
        orig = _load_capture_packets(matches[0])
        with patch.dict(os.environ, PIPE_BODY_LOCATOR="classic"), ThreadPoolExecutor(3) as pool:
            svc = bridge.TubeUnwrapBridge(localization_executor=pool)
            ok_res = svc.process_packets(orig, output_size=(1152, 7500))
            self.assertTrue(ok_res.ok, ok_res.message)
            self.assertEqual(ok_res.phase_calibration_id, "auto-ring-v1")
            self.assertTrue((ok_res.body_localization or {}).get("projection", {}).get("applied"))

            swapped = dict(orig)
            swapped[2], swapped[3] = swapped[3], swapped[2]
            bad_swap = svc.process_packets(swapped, output_size=(1152, 7500))
            self.assertFalse(bad_swap.ok)
            self.assertIsNone(bad_swap.image)

            dup = dict(orig)
            dup[3] = dup[0]
            bad_dup = svc.process_packets(dup, output_size=(1152, 7500))
            self.assertFalse(bad_dup.ok)
            self.assertIsNone(bad_dup.image)


if __name__ == "__main__":
    unittest.main()
