"""Regression tests for the lighting changes in the Dec 28 and Nov 29 replays."""
import sys
from pathlib import Path
from types import SimpleNamespace
import unittest

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from inference_service.surface_defects import _closed_rims
from tube_unwrap.holes import HoleSettings, _raw_contours


class LightingRepeatability(unittest.TestCase):
    def test_oblique_bore_keeps_its_original_contour(self):
        frame = np.full((220, 220), 150, np.uint8)
        rng = np.random.default_rng(0)
        for y in range(51, 170):
            half = round(14 * np.sqrt(1 - ((y - 110) / 60) ** 2))
            left, right = rng.integers(-1, 2, 2)
            frame[y, 110 - half + left:111 + half + right] = 30
        body = SimpleNamespace(top=0, bottom=219, left=np.zeros(220), right=np.full(220, 219))
        expected = cv2.findContours((frame < 55).astype('uint8'), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0][0]
        self.assertLess(4 * np.pi * cv2.contourArea(expected) / cv2.arcLength(expected, True)**2, .25)
        result = _raw_contours(frame, body, HoleSettings())
        self.assertEqual(len(result), 1)
        self.assertTrue(np.array_equal(expected.reshape(-1, 2), result[0]))
        # A long narrow line still fails the compactness check.
        frame.fill(150)
        frame[10:210, 80:97] = 35
        self.assertFalse(_raw_contours(frame, body, HoleSettings()))

    def test_small_retained_disc_but_not_open_hole(self):
        for gain in (.97, 1., 1.03):
            im = np.full((7500, 1152), 105, np.uint8)
            cv2.circle(im, (601, 3001), 28, 220, 2, cv2.LINE_AA)
            self.assertTrue(_closed_rims(cv2.convertScaleAbs(im, alpha=gain)))
            cv2.circle(im, (601, 3001), 25, 8, -1)
            self.assertFalse(_closed_rims(cv2.convertScaleAbs(im, alpha=gain)))


if __name__ == '__main__':
    unittest.main()
