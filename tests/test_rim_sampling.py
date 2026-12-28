"""Unretouched 144 px crops from the 2026-11-29 15:10:30 and 15:10:01 four-camera replay."""
from pathlib import Path
import sys
import unittest

import cv2
import numpy as np

TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / 'app'))
from inference_service.surface_defects import _closed_rims


class RimSamplingTests(unittest.TestCase):
    def test_closed_disc_survives_change_in_sampling_phase(self):
        for mode in ('repeat1', 'light97', 'light103', 'other'):
            with self.subTest(mode=mode):
                patch = cv2.imdecode(np.frombuffer((TESTS / 'fixtures' / f'rim_{mode}.png').read_bytes(), np.uint8), 0)
                image = np.full((7500, 1152), 105, np.uint8)
                image[957:1101, 57:201] = patch
                self.assertTrue(any(abs((b.left + b.right)/2 - 130) <= 4 and
                                    abs((b.top + b.bottom)/2 - 1030) <= 4 for b in _closed_rims(image)))
