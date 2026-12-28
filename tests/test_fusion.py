"""Check calibrated seam handling independently of the production models."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from inference_service.surface_defects import _closed_rims
from tube_unwrap import TubeUnwrapper, UnwrapStatus
from tube_unwrap.geometry import BodyGeometry
from tube_unwrap.ring_alignment import RingAlignment
from tube_unwrap_bridge import TubeUnwrapBridge


class FusionTests(unittest.TestCase):
    def test_rim_sampling_in_both_axes(self):
        # Each 3x3 phase of a downsampled rim has the same physical outline.
        image = np.full((7500, 1152), 105, np.uint8)
        centres = []
        for col, mode in enumerate(('repeat1', 'light97', 'light103', 'other')):
            file = Path(__file__).parent / 'fixtures' / f'rim_{mode}.png'
            crop = cv2.imdecode(np.frombuffer(file.read_bytes(), np.uint8), 0)
            for dy in (-1, 0, 1):
                for dx in (-1, 0, 1):
                    x = 57 + 246 * col + dx
                    y = 957 + 216 * (3 * (dy + 1) + dx + 1) + dy
                    image[y:y+144, x:x+144] = crop
                    centres.append((x + 73, y + 73))
        boxes = _closed_rims(image)
        missed = [(x, y) for x, y in centres if not any(
            abs((b.left + b.right)/2 - x) <= 4 and abs((b.top + b.bottom)/2 - y) <= 4 for b in boxes)]
        self.assertEqual(missed, [])

    def test_surface_highlights_and_legacy_camera_contrast(self):
        recipe, frames, profiles = self._station()
        ref = recipe.projection_reference
        bridge = TubeUnwrapBridge()
        # These distinct raw highlights used to be clipped to the same white level.
        frames[3][120:340] = 214
        frames[3][340:600] = 239
        enhanced = [bridge._apply_contrast(i, frame) for i, frame in enumerate(frames)]
        self.assertEqual(int(enhanced[3][130, 900]), 255)
        ring = RingAlignment(ref.phases, ref.perspective, -1, 2.8, (.7,)*4)
        engine = TubeUnwrapper(recipe)
        column = round(ref.phases[3] * recipe.output_scale[0])
        with patch('tube_unwrap.estimate_ring_alignment', return_value=ring):
            current = engine.process(enhanced, localization_frames=frames, body_profiles=profiles)
            self.assertTrue(current.projection_info['raw_surface'])
            self.assertEqual(current.image[[150, 450], column].tolist(), [214, 239])
            # Other diameters retain the contrast used by their defect models.
            for body, _ in profiles:
                body.left[:] -= 55
                body.right[:] += 55
            legacy = engine.process(enhanced, localization_frames=frames, body_profiles=profiles)
            self.assertFalse(legacy.projection_info['applied'])
            self.assertFalse(legacy.projection_info['raw_surface'])
            self.assertEqual(legacy.image[[150, 450], column].tolist(), [255, 255])

    def _station(self):
        with patch.dict(os.environ, PIPE_BODY_LOCATOR='classic'):
            bridge = TubeUnwrapBridge()
        frames = [np.full((720, 1792), 120, np.uint8) for _ in range(4)]
        recipe = bridge._build_recipe(frames, [(80, 640)] * 4, (384, 640))
        profiles = []
        for cam, diameter in zip(recipe.cameras, bridge.config['projection_reference']['diameters']):
            left = np.full(720, cam.center - diameter / 2, np.float32)
            body = BodyGeometry(left, left + diameter, 80, 640, np.array([80, 0, 0, 0], np.float32),
                                np.array([640, 0, 0, 0], np.float32))
            profiles.append((body, cam))
        return recipe, frames, profiles

    def test_no_guess_when_legacy_order_conflicts_and_ring_is_unresolved(self):
        recipe, frames, profiles = self._station()
        res = TubeUnwrapper(recipe).process(frames, body_profiles=profiles)
        self.assertEqual(res.status, UnwrapStatus.REVIEW)
        self.assertIsNone(res.image)
        self.assertIsNone(res.phase_calibration_id)

    def test_retry_only_unstable_side_and_check_real_sensor_width(self):
        recipe, frames, profiles = self._station()
        ref = recipe.projection_reference
        # Uniform movement is real. A width jump on a single flank is suspect.
        body, cam = profiles[3]
        body.left[180:310] += 19
        body.right[180:310] += 19
        self.assertFalse(ref.unstable_sides(body, 3))
        body.left[280:410] += 42
        self.assertTrue(ref.unstable_sides(body, 3))
        corrected = self._station()[2][3]
        ring = RingAlignment(ref.phases, ref.perspective, -1, 2.8, (.7,)*4)
        with patch('tube_unwrap.locate_body_from_texture', return_value=corrected) as retry, \
             patch('tube_unwrap.estimate_ring_alignment', return_value=ring):
            res = TubeUnwrapper(recipe).process(frames, body_profiles=profiles)
        retry.assert_called_once_with(frames[3], cam, texture_only=True)
        self.assertEqual(res.status, UnwrapStatus.OK)
        self.assertEqual(res.projection_info['texture_views'], ['cam_270'])
        self.assertTrue(res.projection_info['applied'])


if __name__ == '__main__':
    unittest.main()
