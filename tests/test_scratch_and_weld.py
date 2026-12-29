"""Unit and regression tests for surface scratch (`划痕`) and circumferential weld (`焊接`) detection & verdicts."""
from __future__ import annotations

import csv
import io
import json
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))

from inference_service import app as worker
from inference_service.pipeline import prepare_canonical_padded
from inference_service.surface_defects import (
    WORK_HEIGHT,
    WORK_WIDTH,
    detect_scratch_defects,
    detect_weld_defects,
    prepare_surface_features,
    suppress_weld_overlap_cuts,
)
from pipe_alignment import inspect_pipe
from pipe_inspection import (
    PipeInspection,
    build_verdict_guidance,
    category_subparts_for_result,
)


def _make_clean_pipe(seed: int = 7, wall_level: int = 108) -> np.ndarray:
    """Synthesize a realistic 7500x1152 unwrapped steel pipe with 4 lighting bands and ERW seam."""
    rng = np.random.default_rng(seed)
    xs = np.arange(WORK_WIDTH, dtype=np.float32)
    # 4 smooth camera illumination bands around circumference
    bands = 16.0 * np.sin(2.0 * np.pi * 4.0 * xs / WORK_WIDTH)
    base = np.full((WORK_HEIGHT, WORK_WIDTH), float(wall_level), dtype=np.float32) + bands[None, :]
    # Subtle fine mill-scale noise
    noise = rng.normal(0.0, 5.0, size=(WORK_HEIGHT // 2, WORK_WIDTH // 2)).astype(np.float32)
    noise = cv2.resize(noise, (WORK_WIDTH, WORK_HEIGHT), interpolation=cv2.INTER_LINEAR)
    img = base + noise
    # Continuous dark vertical ERW seam around x=260..284
    img[:, 262:282] -= 52.0
    return np.clip(img, 0, 255).astype(np.uint8)


def _paint_textured_scratch(
    img: np.ndarray,
    x1: int,
    y1: int,
    x2: int,
    y2: int,
    thickness: int = 18,
    seed: int = 11,
) -> None:
    """Render a realistic torn-metal bright scratch with micro-striations (wrapping cleanly in X)."""
    rng = np.random.default_rng(seed)
    mask = np.zeros((WORK_HEIGHT, WORK_WIDTH + 128), dtype=np.uint8)
    cv2.line(mask, (x1, y1), (x2, y2), 255, thickness, cv2.LINE_AA)
    # Fold horizontal wrap back into [0, WORK_WIDTH)
    wrap_mask = mask[:, :WORK_WIDTH].copy()
    wrap_mask[:, :128] = np.maximum(wrap_mask[:, :128], mask[:, WORK_WIDTH:])
    alpha = wrap_mask.astype(np.float32) / 255.0
    # Torn bare metal core (bright 225..255 with crisp internal striations)
    striations = rng.uniform(195.0, 255.0, size=(WORK_HEIGHT // 2, WORK_WIDTH // 2)).astype(np.float32)
    striations = cv2.resize(striations, (WORK_WIDTH, WORK_HEIGHT), interpolation=cv2.INTER_NEAREST)
    blended = img.astype(np.float32) * (1.0 - alpha) + striations * alpha
    img[:] = np.clip(blended, 0, 255).astype(np.uint8)


def _paint_circumferential_weld(
    img: np.ndarray,
    y_center: int,
    band_h: int = 160,
    wave_amp: float = 0.0,
    contrast: float = 1.0,
    seed: int = 23,
) -> None:
    """Render a realistic bumpy 2D circumferential butt-weld band with ripples and slag pits."""
    rng = np.random.default_rng(seed)
    # Multi-scale lumpy bead ripples (12..36 px blobs)
    coarse = rng.normal(0.0, 72.0 * contrast, size=(band_h // 10, WORK_WIDTH // 10)).astype(np.float32)
    fine = rng.normal(0.0, 48.0 * contrast, size=(band_h // 4, WORK_WIDTH // 4)).astype(np.float32)
    tex = (
        cv2.resize(coarse, (WORK_WIDTH, band_h), interpolation=cv2.INTER_CUBIC)
        + cv2.resize(fine, (WORK_WIDTH, band_h), interpolation=cv2.INTER_LINEAR)
    )
    # Horizontal bead ridges inside the band
    ys_local = np.linspace(-1.0, 1.0, band_h, dtype=np.float32)[:, None]
    env = np.clip(1.0 - (ys_local ** 4), 0.0, 1.0)
    ripple = 32.0 * contrast * np.sin(ys_local * 5.0 * np.pi)
    delta = (tex + ripple) * env
    half = band_h // 2
    for x in range(WORK_WIDTH):
        dy = int(round(wave_amp * np.sin(2.0 * np.pi * x / WORK_WIDTH)))
        y0 = max(0, y_center - half + dy)
        y1 = min(WORK_HEIGHT, y0 + band_h)
        h_eff = y1 - y0
        if h_eff > 0:
            col = img[y0:y1, x].astype(np.float32) + delta[:h_eff, x] + 22.0 * contrast * env[:h_eff, 0]
            img[y0:y1, x] = np.clip(col, 0, 255).astype(np.uint8)


def _hole_circle(cx: float, cy: float, r: float = 34.0) -> dict:
    angles = np.linspace(0.0, 2.0 * np.pi, 24, endpoint=False)
    pts = [[round(cx + r * float(np.cos(a)), 1), round(cy + r * float(np.sin(a)), 1)] for a in angles]
    return {
        "center": [cx, cy],
        "contours": [pts],
        "area": round(float(np.pi * r * r), 1),
        "score": 0.96,
    }


def _sample_template_and_detection(anomalies=()):
    holes = [
        _hole_circle(220.0, 1200.0),
        _hole_circle(620.0, 2600.0),
        _hole_circle(920.0, 4100.0),
        _hole_circle(340.0, 5600.0),
        _hole_circle(760.0, 6700.0),
    ]
    template = {"width": WORK_WIDTH, "height": WORK_HEIGHT, "cut_x": 0, "holes": holes}
    sample = {"width": WORK_WIDTH, "height": WORK_HEIGHT, "cut_x": 0, "holes": holes, "anomalies": list(anomalies)}
    return template, sample


class SyntheticScratchAndWeldTests(unittest.TestCase):
    def test_clean_pipe_has_zero_false_positives(self):
        img = _make_clean_pipe()
        features = prepare_surface_features(img)
        self.assertIsNotNone(features)
        welds = detect_weld_defects(img, [], WORK_WIDTH, WORK_HEIGHT, 0, features=features)
        scratches = detect_scratch_defects(img, [], welds, WORK_WIDTH, WORK_HEIGHT, 0, features=features)
        self.assertEqual(welds, [])
        self.assertEqual(scratches, [])

    def test_vertical_oblique_and_seam_wrapping_scratches(self):
        # 1) Vertical scratch + 2) Oblique scratch + 3) Seam-wrapping scratch across x=1145..15
        for name, coords in [
            ("vertical", (520, 2400, 524, 2720)),
            ("oblique", (420, 3200, 515, 3480)),
            ("seam_wrap", (1146, 4050, 1152, 4240)),
        ]:
            with self.subTest(name=name):
                img = _make_clean_pipe(seed=13)
                _paint_textured_scratch(img, *coords, thickness=20)
                features = prepare_surface_features(img)
                welds = detect_weld_defects(img, [], WORK_WIDTH, WORK_HEIGHT, 0, features=features)
                scratches = detect_scratch_defects(img, [], welds, WORK_WIDTH, WORK_HEIGHT, 0, features=features)
                self.assertEqual(welds, [])
                self.assertEqual(len(scratches), 1)
                self.assertEqual(scratches[0]["kind"], "scratch")
                self.assertGreaterEqual(scratches[0]["score"], 0.65)
                if name == "seam_wrap":
                    # Cut-x shift invariance for seam-crossing scratch
                    rolled = np.roll(img, -317, axis=1)
                    can2 = prepare_canonical_padded(rolled, 317)[:, :WORK_WIDTH]
                    s2 = detect_scratch_defects(can2, [], [], WORK_WIDTH, WORK_HEIGHT, 317)
                    self.assertEqual(len(s2), 1)

    def test_continuous_erw_grinding_strip_and_hole_rims_are_not_scratches(self):
        img = _make_clean_pipe(seed=19)
        rng = np.random.default_rng(19)
        # Full-pipe continuous rough bright grinding strip along x=284..314 (like TPL_1/TPL_2)
        strip = rng.uniform(165.0, 250.0, size=(WORK_HEIGHT, 30)).astype(np.uint8)
        img[:, 284:314] = strip
        # Bright hole rim around a detected hole
        cv2.circle(img, (720, 3000), 34, 15, -1)
        cv2.circle(img, (720, 3000), 37, 250, 6)
        holes = [_hole_circle(720.0, 3000.0, 34.0)]
        features = prepare_surface_features(img)
        welds = detect_weld_defects(img, holes, WORK_WIDTH, WORK_HEIGHT, 0, features=features)
        scratches = detect_scratch_defects(img, holes, welds, WORK_WIDTH, WORK_HEIGHT, 0, features=features)
        self.assertEqual(welds, [])
        self.assertEqual(scratches, [])

    def test_circumferential_and_wavy_weld_detection_and_cut_mark_rejection(self):
        for name, wave, contrast in [("straight", 0.0, 1.0), ("wavy", 42.0, 1.0), ("dim", 0.0, 0.72)]:
            with self.subTest(name=name):
                img = _make_clean_pipe(seed=29)
                _paint_circumferential_weld(img, 3600, band_h=160, wave_amp=wave, contrast=contrast)
                features = prepare_surface_features(img)
                welds = detect_weld_defects(img, [], WORK_WIDTH, WORK_HEIGHT, 0, features=features)
                scratches = detect_scratch_defects(img, [], welds, WORK_WIDTH, WORK_HEIGHT, 0, features=features)
                self.assertEqual(len(welds), 1)
                self.assertEqual(welds[0]["kind"], "weld")
                self.assertGreaterEqual(welds[0]["score"], 0.60)
                self.assertAlmostEqual(welds[0]["center"][1], 3600.0, delta=90.0)
                self.assertEqual(scratches, [])

        # Thin horizontal cut_mark (12px bright/dark) must NOT trigger weld
        img_cut = _make_clean_pipe(seed=31)
        img_cut[3600:3606, :] = 245
        img_cut[3606:3612, :] = 28
        welds_cut = detect_weld_defects(img_cut, [], WORK_WIDTH, WORK_HEIGHT, 0)
        self.assertEqual(welds_cut, [])

    def test_white_paint_and_weld_cross_suppression(self):
        img = _make_clean_pipe(seed=37)
        _paint_circumferential_weld(img, 3500, band_h=160)
        paint_covering = [{
            "kind": "white_paint",
            "score": 0.9,
            "center": [576.0, 3500.0],
            "contours": [[[0.0, 3400.0], [1151.0, 3400.0], [1151.0, 3600.0], [0.0, 3600.0]]],
            "area": 230200.0,
        }]
        # When white_paint covers >= 50% of circumference at the same band, suppress duplicate weld
        welds_sup = detect_weld_defects(img, [], WORK_WIDTH, WORK_HEIGHT, 0, paint_anomalies=paint_covering)
        self.assertEqual(welds_sup, [])

        # Cut mark strictly inside confirmed weld is suppressed; distant cut mark is preserved
        weld_box = {
            "kind": "weld",
            "score": 0.98,
            "center": [576.0, 3500.0],
            "contours": [[[0.0, 3410.0], [1151.0, 3410.0], [1151.0, 3590.0], [0.0, 3590.0]]],
            "area": 207180.0,
        }
        cuts = [
            {"kind": "cut_mark", "contours": [[[100.0, 3460.0], [900.0, 3460.0], [900.0, 3510.0], [100.0, 3510.0]]]},
            {"kind": "cut_mark", "contours": [[[100.0, 1200.0], [900.0, 1200.0], [900.0, 1240.0], [100.0, 1240.0]]]},
        ]
        kept = suppress_weld_overlap_cuts(cuts, [weld_box])
        self.assertEqual(len(kept), 1)
        self.assertEqual(kept[0]["contours"][0][0][1], 1200.0)

    def test_worker_infer_emits_scratch_and_weld_with_aux_executor(self):
        img = _make_clean_pipe(seed=41)
        _paint_circumferential_weld(img, 2400, band_h=160)
        _paint_textured_scratch(img, 600, 5200, 606, 5520, thickness=20)
        bundle = SimpleNamespace(detail_runner=object(), paint_runner=None)
        with ThreadPoolExecutor(max_workers=1) as aux_exec, \
             patch.object(worker, "segment_padded", return_value=[]), \
             patch.object(worker, "detect_detail_defects", return_value=[]):
            res = worker.infer(
                img.tobytes(),
                "cpu",
                0,
                Mock(),
                media_type="application/octet-stream",
                raw_dims=(WORK_WIDTH, WORK_HEIGHT),
                surface_bundle=bundle,
                aux_executor=aux_exec,
            )
        kinds = {a["kind"] for a in res["anomalies"]}
        self.assertEqual(kinds, {"weld", "scratch"})


class VerdictStorageAndTemplateGuardTests(unittest.TestCase):
    def _anomaly(self, kind: str, y: float = 3000.0) -> dict:
        if kind == "weld":
            return {
                "kind": "weld",
                "score": 0.96,
                "center": [576.0, y],
                "contours": [[[0.0, y - 80.0], [1151.9, y - 80.0], [1151.9, y + 80.0], [0.0, y + 80.0]]],
                "area": 184304.0,
            }
        return {
            "kind": "scratch",
            "score": 0.94,
            "center": [520.0, y],
            "contours": [[[500.0, y - 120.0], [540.0, y - 120.0], [540.0, y + 120.0], [500.0, y + 120.0]]],
            "area": 9600.0,
        }

    def test_alignment_verdict_and_guidance_for_scratch_and_weld(self):
        for kind, cn_label, keyword in [
            ("scratch", "划痕", "划痕"),
            ("weld", "焊接", "焊接"),
        ]:
            with self.subTest(kind=kind):
                tpl, sample = _sample_template_and_detection([self._anomaly(kind)])
                verdict = inspect_pipe(tpl, sample, {})
                self.assertEqual(verdict["status"], "fail")
                self.assertEqual(verdict["reason_code"], "surface_defect")
                self.assertIn(cn_label, verdict["reason"])
                surface = [f for f in verdict["findings"] if f.get("kind") == kind]
                self.assertEqual(len(surface), 1)
                self.assertTrue(surface[0]["surface_defect"])
                advice = build_verdict_guidance(verdict)
                self.assertIn(keyword, advice)

        # Combined scratch + weld + hole defect
        tpl, sample = _sample_template_and_detection([self._anomaly("scratch", 1600.0), self._anomaly("weld", 3500.0)])
        sample["holes"] = sample["holes"][:-1]  # introduce 1 missing hole
        verdict = inspect_pipe(tpl, sample, {})
        self.assertEqual(verdict["status"], "fail")
        self.assertEqual(verdict["reason_code"], "hole_and_surface_defect")
        self.assertIn("孔洞异常", verdict["reason"])
        self.assertIn("划痕", verdict["reason"])
        self.assertIn("焊接", verdict["reason"])

        # Mismatch with weld/scratch must not recommend enrolling as template
        for kind, label in (("weld", "焊接"), ("scratch", "划痕")):
            advice = build_verdict_guidance({
                "status": "fail",
                "failure_kind": "mismatch",
                "findings": [{"kind": kind}],
            })
            self.assertIn(label, advice)
            self.assertNotIn("录入当前样管", advice)

    def test_template_enrollment_rejects_scratch_and_weld(self):
        for kind, regex in (("weld", "焊接"), ("scratch", "划痕")):
            with self.subTest(kind=kind), TemporaryDirectory() as tmp:
                with PipeInspection(Path(tmp) / "settings.json") as ctrl:
                    det = {"holes": [_hole_circle(200, 1000 + i * 800) for i in range(4)], "anomalies": [self._anomaly(kind)]}
                    with patch.object(ctrl, "_segment", return_value=det):
                        with self.assertRaisesRegex(RuntimeError, regex):
                            ctrl.record_template("bad-sample", b"png", {"pipe_id": "pipe_test"})
                    self.assertFalse(list(Path(tmp).rglob("*.png")))

    def test_classified_storage_and_daily_stats_for_scratch_and_weld(self):
        cfg = {"enabled": True, "mode": "status_defect", "group_by_date": True, "group_by_template": True}
        r_scratch = {"status": "fail", "pipe_id": "pipe_20261229_100508_588", "template_name": "1228", "findings": [{"kind": "scratch"}]}
        r_weld = {"status": "fail", "pipe_id": "pipe_20261229_101437_004", "template_name": "1228", "findings": [{"kind": "weld"}]}
        r_both = {"status": "fail", "pipe_id": "pipe_20261229_101638_820", "template_name": "1228", "findings": [{"kind": "scratch"}, {"kind": "weld"}]}
        self.assertEqual(category_subparts_for_result(r_scratch, cfg), ("2026-12-29", "1228", "不通过", "划痕"))
        self.assertEqual(category_subparts_for_result(r_weld, cfg), ("2026-12-29", "1228", "不通过", "焊接"))
        self.assertEqual(category_subparts_for_result(r_both, cfg), ("2026-12-29", "1228", "不通过", "多项异常"))

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for rec, subdir in ((r_scratch, "划痕"), (r_weld, "焊接")):
                folder = root / "2026-12-29" / "1228" / "不通过" / subdir / rec["pipe_id"]
                folder.mkdir(parents=True)
                (folder / "inspection.json").write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            with PipeInspection(root / "settings.json") as ctrl:
                stats = ctrl.daily_stats(root, "2026-12-29")
                issues = {item["key"]: item for item in stats["issues"]}
                self.assertEqual(issues["scratch"]["label"], "划痕")
                self.assertEqual(issues["scratch"]["category"], "surface")
                self.assertEqual(issues["weld"]["label"], "焊接")
                self.assertEqual(issues["weld"]["category"], "surface")
                csv_bytes, _ = ctrl.export_daily_csv(root, "2026-12-29")
                rows = list(csv.reader(io.StringIO(csv_bytes.decode("utf-8-sig"))))
                flat = "\n".join(",".join(row) for row in rows)
                self.assertIn("划痕×1", flat)
                self.assertIn("焊接×1", flat)


class RealCaptureRegressionTests(unittest.TestCase):
    """Verify real production captures and enrolled templates when present on disk."""

    CAP_29 = ROOT / "app" / "captures" / "2026-12-29" / "1228" / "通过"
    TPL_DIR = ROOT / "app" / "inspection_settings_images"

    def _run_on_folder(self, folder: Path):
        img = cv2.imdecode(np.fromfile(str(folder / "unwrapped.png"), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
        cap = json.loads((folder / "capture.json").read_text(encoding="utf-8"))
        cut_x = int(((cap.get("unwrapped") or {}).get("panorama_seam") or {}).get("cut_x") or 0)
        holes = []
        insp_p = folder / "inspection.json"
        if insp_p.is_file():
            insp = json.loads(insp_p.read_text(encoding="utf-8"))
            holes = [
                f for f in insp.get("findings", [])
                if f.get("kind") in ("ok", "shifted", "size", "shape", "extra", "review")
                and f.get("contours") and f.get("area")
            ]
        canonical = prepare_canonical_padded(img, cut_x)[:, :WORK_WIDTH]
        features = prepare_surface_features(canonical)
        welds = detect_weld_defects(canonical, holes, img.shape[1], img.shape[0], cut_x, features=features)
        scratches = detect_scratch_defects(canonical, holes, welds, img.shape[1], img.shape[0], cut_x, features=features)
        return welds, scratches

    def test_real_scratch_weld_and_pass_captures(self):
        if not self.CAP_29.is_dir():
            self.skipTest("Site capture archive not present")
        scratch_pipes = [
            "pipe_20261229_100508_588",
            "pipe_20261229_100945_065",
            "pipe_20261229_101153_729",
        ]
        weld_pipes = [
            "pipe_20261229_101437_004",
            "pipe_20261229_101638_820",
        ]
        clean_pipes = [
            "pipe_20261229_094419_568",
            "pipe_20261229_094508_421",
            "pipe_20261229_100255_701",
            "pipe_20261229_100316_369",
            "pipe_20261229_100329_855",
        ]
        for pid in scratch_pipes:
            folder = self.CAP_29 / pid
            if not folder.is_dir():
                continue
            welds, scratches = self._run_on_folder(folder)
            self.assertEqual(welds, [], f"Unexpected weld on scratch pipe {pid}")
            self.assertGreaterEqual(len(scratches), 1, f"Missed scratch on {pid}")
        for pid in weld_pipes:
            folder = self.CAP_29 / pid
            if not folder.is_dir():
                continue
            welds, scratches = self._run_on_folder(folder)
            self.assertEqual(len(welds), 1, f"Missed weld on {pid}")
            self.assertEqual(scratches, [], f"Unexpected scratch on weld pipe {pid}")
        for pid in clean_pipes:
            folder = self.CAP_29 / pid
            if not folder.is_dir():
                continue
            welds, scratches = self._run_on_folder(folder)
            self.assertEqual(welds, [], f"False weld on clean pipe {pid}")
            self.assertEqual(scratches, [], f"False scratch on clean pipe {pid}")

    def test_enrolled_templates_have_zero_scratch_or_weld_false_positives(self):
        cfg_path = ROOT / "app" / "inspection_settings.json"
        if not cfg_path.is_file() or not self.TPL_DIR.is_dir():
            self.skipTest("Templates not present")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        for tpl in cfg.get("templates", []):
            img_path = self.TPL_DIR / f"{tpl['id']}.png"
            if not img_path.is_file():
                continue
            img = cv2.imdecode(np.fromfile(str(img_path), dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            cut_x = int(tpl.get("cut_x") or 0)
            canonical = prepare_canonical_padded(img, cut_x)[:, :WORK_WIDTH]
            features = prepare_surface_features(canonical)
            welds = detect_weld_defects(canonical, tpl.get("holes", []), img.shape[1], img.shape[0], cut_x, features=features)
            scratches = detect_scratch_defects(canonical, tpl.get("holes", []), welds, img.shape[1], img.shape[0], cut_x, features=features)
            self.assertEqual(welds, [], f"False weld on template {tpl['name']}")
            self.assertEqual(scratches, [], f"False scratch on template {tpl['name']}")


if __name__ == "__main__":
    unittest.main()
