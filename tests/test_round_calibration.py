"""Round-only optical history. No hardware, network, or production settings writes."""
from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from pipe_inspection import PipeInspection, PipelineCoordinator
from tube_unwrap import TubeUnwrapper, UnwrapStatus
from tube_unwrap.geometry import BodyGeometry
from tube_unwrap.ring_alignment import ProjectionReference, RingAlignment
from tube_unwrap_bridge import TubeUnwrapBridge


class RoundCalibrationTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, PIPE_BODY_LOCATOR='classic'):
            self.bridge = TubeUnwrapBridge()
        self.station = self.bridge.projection_reference
        self.frames = [np.full((1024, 1792), 115, np.uint8) for _ in range(4)]
        self.ring = RingAlignment(self.station.phases, .09, -1, 2.8, (.7,) * 4)
        self.bounds = [(120, 904)] * 4
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.png = cv2.imencode('.png', np.full((640, 384), 100, np.uint8))[1].tobytes()
        self.index = self.root / 'templates.json'

    def unwrap(self, ratio, *, history=None, ring='normal'):
        recipe = self.bridge._build_recipe(self.frames, self.bounds, (384, 640))
        if history is not None:
            recipe = replace(recipe, round_history=tuple(history))
        widths = np.asarray(self.station.diameters) * ratio
        profiles = []
        for cam, width in zip(recipe.cameras, widths):
            left = np.full(1024, cam.center - width / 2, np.float32)
            body = BodyGeometry(left, left + float(width), 120, 904, np.array([120, 0, 0, 0], np.float32),
                                np.array([904, 0, 0, 0], np.float32))
            profiles.append((body, cam))
        with patch('tube_unwrap.estimate_ring_alignment', return_value=self.ring if ring == 'normal' else ring):
            return TubeUnwrapper(recipe).process(self.frames, body_profiles=profiles)

    def info(self, result, key='pipe_round_a'):
        self.assertEqual(result.status, UnwrapStatus.OK, result.message)
        return dict(pipe_id=key, width=384, height=640, phase_calibration_id=result.phase_calibration_id,
                    body_localization={'projection': result.projection_info})

    @staticmethod
    def segmentation():
        return dict(width=384, height=640, holes=[dict(center=[x, y], score=.99, area=100,
                           contours=[[[x-5,y-5],[x+5,y-5],[x+5,y+5],[x-5,y+5]]])
                           for x, y in [(40, 130), (120, 230), (90, 540)]], anomalies=[])

    def test_enroll_then_blend_on_next_capture_persist_and_remove(self):
        with PipeInspection(self.index) as ctl:
            PipelineCoordinator(ctl, SimpleNamespace(unwrap_bridge=self.bridge))
            first = self.unwrap(.94)
            info = self.info(first)
            self.assertEqual(first.projection_info['strategy'], 'station_scaled')
            self.assertFalse(ctl.round_references())
            with patch('pipe_inspection.segment_panorama', return_value=self.segmentation()):
                status = ctl.record_template('round-a', self.png, info)
            self.assertTrue(status['templates'][0]['has_round_calibration'])
            key = status['active_template']
            self.assertEqual(len(ctl.round_references()), 1)
            # Register the raw measurement, not the station-corrected perspective.
            self.assertAlmostEqual(ctl.round_references()[0][1].perspective, .09)
            self.assertNotEqual(first.projection_info['perspective'], .09)
            before = self.index.read_bytes()
            live = replace(self.ring, perspective=.096)
            shifted = self.unwrap(.95, ring=live).projection_info
            self.assertEqual(shifted['strategy'], 'history_blend')
            self.assertEqual(shifted['history_sources'], ['pipe_round_a'])
            self.assertAlmostEqual(shifted['perspective'], .093)
            self.assertAlmostEqual(shifted['sample']['perspective'], .096)
            self.assertAlmostEqual(shifted['diameters'][0], self.station.diameters[0] * .945, places=3)
            self.assertEqual(before, self.index.read_bytes())
        with PipeInspection(self.index) as reopened:
            self.assertEqual(len(reopened.round_references()), 1)
            reopened.delete_template(key)
            self.assertFalse(reopened.round_references())

    def test_no_bad_view_or_phase_can_be_rescued_by_history(self):
        observed = self.unwrap(.48).projection_info['sample']
        history = [('a', ProjectionReference(**observed))]
        phases = list(self.ring.phases)
        phases[1] += 25
        for ratios, ring in [([.48, .48, .48, .61], self.ring), (.48, replace(self.ring, phases=tuple(phases))),
                             (.48, replace(self.ring, perspective=.17)), (.48, None),
                             ([1, 1, 1, .94], self.ring), (.94, replace(self.ring, pair_correlations=(.27,) * 4))]:
            with self.subTest(ratios=ratios, ring=ring):
                result = self.unwrap(ratios, history=history, ring=ring)
                self.assertEqual(result.status, UnwrapStatus.REVIEW)
                self.assertIsNone(result.image)
                self.assertIsNone(result.phase_calibration_id)

    def test_repeatability_of_verified_station_is_not_replaced_by_single_frame_noise(self):
        ref = ProjectionReference(**self.unwrap(1.0).projection_info['sample'])
        current = replace(self.ring, perspective=.094)
        result = self.unwrap(1.01, ring=current, history=[('station-a', ref)])
        self.assertEqual(result.projection_info['strategy'], 'station_checked')
        self.assertEqual(result.projection_info['history_sources'], ['station-a'])
        self.assertEqual(result.projection_info['diameters'], list(self.station.diameters))
        self.assertEqual(result.projection_info['perspective'], self.station.perspective)
        self.assertAlmostEqual(result.projection_info['sample']['perspective'], .094)

    def test_bound_station_snapshot_uses_fixed_projection_not_a_new_blend(self):
        from tube_unwrap.calibration_draft import STATION_PROFILE_PREFIX
        key = STATION_PROFILE_PREFIX + self.station.id
        current = replace(self.ring, perspective=.094)
        info = self.unwrap(1.01, history=[(key, self.station)], ring=current).projection_info
        self.assertEqual(info['history_sources'], [key])
        self.assertEqual(info['strategy'], 'station_checked')
        self.assertEqual(info['history_weight'], 0.)
        self.assertEqual(info['diameters'], list(self.station.diameters))
        stale = replace(self.station, perspective=.093)
        self.assertFalse(self.unwrap(1.01, history=[(key, stale)], ring=current).projection_info['history_sources'])

    def test_other_sizes_and_incompatible_stations_not_used_and_phase_wrap(self):
        ref = ProjectionReference(**self.unwrap(.48).projection_info['sample'])
        wrap = (2., *ref.phases[1:])
        history = [('wide', self.station), ('wrong-grid', replace(ref, input_width=2048)),
                   ('renovated', replace(ref, id='other')), ('close', replace(ref, phases=wrap))]
        info = self.unwrap(.48, history=history).projection_info
        self.assertEqual(info['history_sources'], ['close'])
        self.assertAlmostEqual(info['phases'][0], 1535.)
        self.assertEqual(self.unwrap(.70, history=history).projection_info['strategy'], 'live')
        self.bridge.round_history = lambda: tuple(history)
        recipe = self.bridge._build_recipe(self.frames, self.bounds)
        self.assertTrue(recipe.cameras[0].supports_width(212))
        self.assertFalse(recipe.cameras[0].supports_width(105))

    def test_duplicate_captures_do_not_gain_votes_and_diameter_mismatch_blocks_inspection(self):
        with PipeInspection(self.index) as ctl, patch('pipe_inspection.segment_panorama', return_value=self.segmentation()) as infer:
            PipelineCoordinator(ctl, SimpleNamespace(unwrap_bridge=self.bridge))
            info = self.info(self.unwrap(.5))
            ctl.record_template('a', self.png, info)
            ctl.record_template('a-copy', self.png, info)
            self.assertEqual(len(ctl.round_references()), 1)
            ctl.set_enabled(True)
            ctl.submit(self.png, self.info(self.unwrap(.8), 'pipe_wrong'))
            result = ctl.wait_result('pipe_wrong', timeout=3)
            self.assertEqual(result['reason_code'], 'round_calibration_mismatch')
            self.assertEqual(result['status'], 'fail')
            self.assertEqual(infer.call_count, 2)
            ctl.submit(self.png, self.info(self.unwrap(.5), 'pipe_right'))
            result = ctl.wait_result('pipe_right', timeout=3)
            self.assertEqual(result['status'], 'pass', result.get('reason'))

    def test_only_confirmed_good_round_enrollment_publishes_history(self):
        with PipeInspection(self.index) as ctl, patch('pipe_inspection.segment_panorama', return_value=self.segmentation()) as infer:
            info = self.info(self.unwrap(.5))
            ctl.record_template('square', self.png, dict(info, phase_calibration_id='flat-faces-v1'))
            self.assertFalse(ctl.round_references())
            infer.return_value = dict(self.segmentation(), anomalies=[{'kind':'scratch'}])
            with self.assertRaises(RuntimeError):
                ctl.record_template('defective', self.png, info)
            self.assertFalse(ctl.round_references())
            infer.return_value = self.segmentation()
            with patch('pipe_inspection._write_json', side_effect=OSError('disk full')):
                with self.assertRaises(RuntimeError):
                    ctl.record_template('unsaved', self.png, info)
            self.assertFalse(ctl.round_references())
            self.assertEqual(len(json.loads(self.index.read_bytes())['templates']), 1)

    def test_legacy_archived_round_is_rebuilt_without_modifying_original(self):
        folder = self.root / 'pipe_archived'
        folder.mkdir()
        info = self.info(self.unwrap(.48))
        meta = dict(complete=True, pipe_id=folder.name, unwrapped=dict(phase_calibration_id='auto-ring-v1'))
        (folder / 'capture.json').write_text(json.dumps(meta), encoding='utf8')
        for name in ['unwrapped.png', 'cam_0.png', 'cam_90.png', 'cam_180.png', 'cam_270.png']:
            (folder / name).write_bytes(b'old')
        before = {p.name:p.read_bytes() for p in folder.iterdir()}
        with PipeInspection(self.index) as ctl, patch('pipe_inspection.segment_panorama', return_value=self.segmentation()):
            PipelineCoordinator(ctl, SimpleNamespace(unwrap_bridge=self.bridge,
                                unwrap_history=lambda path: (np.full((640, 384), 80, np.uint8), info)))
            state = ctl.record_template_from_history('old', self.root, folder.name)
            self.assertEqual(ctl.round_references()[0][0],folder.name)
            self.assertNotEqual(ctl.get_template_image(state['active_template'])[0],b'old')
        self.assertEqual(before, {p.name:p.read_bytes() for p in folder.iterdir()})

    def test_only_actually_measured_history_can_restrict_the_production_template(self):
        with PipeInspection(self.index) as ctl, patch('pipe_inspection.segment_panorama', return_value=self.segmentation()):
            # Old records without measured optics can still be used as legacy templates.
            info = self.info(self.unwrap(1.0))
            info.pop('body_localization')
            ctl.record_template('legacy', self.png, info)
            self.assertFalse(ctl.round_references())
            ctl.set_enabled(True)
            ctl.submit(self.png, self.info(self.unwrap(.94), 'pipe_adjacent'))
            result = ctl.wait_result('pipe_adjacent', timeout=3)
            self.assertEqual(result['reason_code'], 'round_calibration_mismatch')
            ctl.submit(self.png, self.info(self.unwrap(1.0), 'pipe_station'))
            self.assertEqual(ctl.wait_result('pipe_station', timeout=3)['status'], 'pass')

    def test_multiple_samples_median_and_incompatible_history(self):
        ref = ProjectionReference(**self.unwrap(.5).projection_info['sample'])
        history = [('ref1', replace(ref, perspective=.082)), ('ref2', replace(ref, perspective=.084)),
                   ('ref3', replace(ref, perspective=.10))]
        result = self.unwrap(.5, history=history)
        self.assertEqual(result.projection_info['history_weight'], .75)
        self.assertAlmostEqual(result.projection_info['perspective'], .0855)
        conflict = history + [('ref4', replace(ref, raw_surface=not ref.raw_surface))]
        self.assertEqual(self.unwrap(.5, history=conflict).status, UnwrapStatus.REVIEW)

    def scaled_packets(self, key, factor):
        # This is a width perturbation of stored camera images, not a new physical pipe.
        folder = next((ROOT / 'app/captures').rglob('pipe_20261228_' + key), None)
        if not folder or not (folder / 'cam_0.png').exists():
            self.skipTest('Site round-tube capture not present')
        packets = {}
        for i, center in enumerate([949, 984, 924, 1073]):
            image = cv2.imdecode(np.fromfile(folder / f'cam_{90*i}.png', np.uint8), 0)
            h, w = image.shape
            transform = np.array([[factor, 0, (1 - factor) * center], [0, 1, 0]], float)
            shifted = cv2.warpAffine(image, transform, (w, h), borderMode=cv2.BORDER_REPLICATE)
            packets[i] = SimpleNamespace(width=w, height=h, data=shifted.tobytes())
        return packets

    def test_real_images_rescaled_to_neighbor_size(self):
        packets = self.scaled_packets('160243_896', .94)
        first = self.bridge.process_packets(packets, output_size=(384, 1000))
        self.assertTrue(first.ok, first.message)
        self.assertEqual(first.phase_calibration_id, 'auto-ring-v1')
        ref = ProjectionReference(**first.body_localization['projection']['sample'])
        self.bridge.round_history = lambda: (('test', ref),)
        second = self.bridge.process_packets(packets, output_size=(576, 1500))
        self.assertTrue(second.ok, second.message)
        self.assertEqual(second.body_localization['projection']['strategy'], 'history_blend')
        self.assertEqual(second.image.shape, (1500, 576))

    def test_thin_reference_recovers_a_weak_flank_on_another_capture(self):
        first = self.bridge.process_packets(self.scaled_packets('160243_896', .48), output_size=(384, 1000))
        self.assertTrue(first.ok, first.message)
        ref = ProjectionReference(**first.body_localization['projection']['sample'])
        self.bridge.round_history = lambda: (('thin', ref),)
        second = self.bridge.process_packets(self.scaled_packets('160412_065', .484), output_size=(384, 1000))
        self.assertTrue(second.ok, second.message)
        self.assertEqual(second.phase_calibration_id, 'auto-ring-v1')
        proj = second.body_localization['projection']
        self.assertEqual(proj['history_sources'], ['thin'])
        self.assertEqual(proj['strategy'], 'history_blend')
        self.assertTrue(all(200 < width < 235 for width in proj['measured_diameters']))


if __name__ == '__main__':
    unittest.main()
