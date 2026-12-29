"""Guardrails for the calibrated 1792-pixel station. No camera, server or GPU required."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from tube_unwrap import TubeUnwrapper, UnwrapStatus
from tube_unwrap.geometry import BodyGeometry
from tube_unwrap.ring_alignment import RingAlignment
from tube_unwrap_bridge import TubeUnwrapBridge


class FusionGuardTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ, PIPE_BODY_LOCATOR='classic'):
            self.bridge = TubeUnwrapBridge()
        self.frames = [np.full((2048, 1792), 115, np.uint8) for _ in range(4)]
        self.recipe = self.bridge._build_recipe(self.frames, [(150, 1900)] * 4, (384, 1000))
        ref = self.recipe.projection_reference
        self.ring = RingAlignment(ref.phases, ref.perspective, -1, 2.8, (.7,) * 4)
        self.profiles = []
        for cam, diameter in zip(self.recipe.cameras, ref.diameters):
            left = np.full(2048, cam.center - diameter / 2, np.float32)
            body = BodyGeometry(left, left + diameter, 150, 1900, np.array([150, 0, 0, 0], np.float32),
                                np.array([1900, 0, 0, 0], np.float32))
            self.profiles.append((body, cam))

    def run_station(self):
        with patch('tube_unwrap.estimate_ring_alignment', return_value=self.ring):
            return TubeUnwrapper(self.recipe).process(self.frames, body_profiles=self.profiles)

    def assert_held(self):
        result = self.run_station()
        self.assertEqual(result.status, UnwrapStatus.REVIEW)
        self.assertIsNone(result.image)
        self.assertIsNone(result.phase_calibration_id)

    def test_never_publish_narrow_tube_on_bad_reference(self):
        self.profiles[3][0].right[:] -= 30
        self.assert_held()

    def test_reject_drift_even_if_camera_order_is_correct(self):
        ref = self.recipe.projection_reference
        phases = list(ref.phases)
        phases[1] += 30
        self.ring = RingAlignment(tuple(phases), ref.perspective, -1, 2.8, (.7,) * 4)
        self.assert_held()

    def test_short_terminal_texture_error_does_not_hide_mid_body_drift(self):
        import copy
        candidate = copy.deepcopy(self.profiles[3])
        self.profiles[3][0].left[850:1080] += 70
        candidate[0].left[255:290] += 40
        with patch('tube_unwrap.locate_body_from_texture', return_value=candidate):
            result = self.run_station()
            self.assertEqual(result.status, UnwrapStatus.OK)
            self.assertTrue(result.projection_info['applied'])
            self.assertTrue(result.projection_info['raw_surface'])
            self.assertEqual(result.projection_info['texture_views'], ['cam_270'])
            candidate[0].left[1050:1100] += 40
            self.assert_held()

    def test_no_switch_between_two_usable_tip_measurements(self):
        # Avoid changing a calibrated fit just because a second uncertain tip
        # is a few pixels shorter under different illumination.
        import copy
        ref = self.recipe.projection_reference
        original = self.profiles[3][0]
        retry = copy.deepcopy(original)
        original.left[255:294] += 42
        retry.left[255:285] += 42
        self.assertFalse(ref.accepts_texture(retry, original, 3))

    def test_uniform_inward_flank_lock_triggers_texture_recovery(self):
        # A flank uniformly locked ~3% inward has zero internal width variance,
        # yet must still trigger independent texture recovery (e.g. cam_0 shadow).
        import copy
        candidate = copy.deepcopy(self.profiles[0])
        self.profiles[0][0].left[:] += 12.0
        self.assertTrue(self.recipe.projection_reference.unstable_sides(self.profiles[0][0], 0))
        with patch('tube_unwrap.locate_body_from_texture', return_value=candidate):
            result = self.run_station()
        self.assertEqual(result.status, UnwrapStatus.OK)
        self.assertTrue(result.projection_info['applied'])
        self.assertEqual(result.projection_info['texture_views'], ['cam_0'])

    def test_missing_scan_rows_in_one_camera(self):
        for level in (0, 255):
            with self.subTest(level=level):
                self.frames[2][825:1081] = level
                self.assert_held()

    def test_local_highlights_and_background_do_not_count_as_lost_scan(self):
        self.frames[3][:120] = 255
        self.frames[3][300:550, 780:1200] = 255
        self.assertEqual(self.run_station().status, UnwrapStatus.OK)


if __name__ == '__main__':
    unittest.main()
