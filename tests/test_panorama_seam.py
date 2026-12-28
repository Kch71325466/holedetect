"""The display cut must preserve the calibrated panorama and its hole locations."""
from pathlib import Path
import sys
import unittest

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from inference_service.pipeline import prepare_canonical_padded
from tube_unwrap.holes import Hole
from tube_unwrap.panorama_seam import choose_seam, present_panorama


class PanoramaSeamTests(unittest.TestCase):
    @staticmethod
    def aperture(width=1152, *, ring=False):
        canvas = np.full((width//2, width), 134, np.uint8)
        center = (width//2, width//4)
        cv2.circle(canvas, center, width//32, 255 if ring else 27, 3 if ring else -1)
        return np.roll(canvas, -width//2, axis=1)

    def test_missed_bore_rechecked_at_native_and_scaled_sizes(self):
        for width in (576, 1152, 1536):
            with self.subTest(width=width):
                img = self.aperture(width)
                source = img.copy()
                shown, seam = present_panorama(img, [], 'auto')
                self.assertEqual(seam.status, 'shifted')
                self.assertEqual(seam.crossing_candidates, 0)
                self.assertGreater(seam.cut_x, width//32)
                self.assertTrue((shown[:, [0, -1]] == 134).all())
                self.assertTrue(np.array_equal(np.roll(shown, seam.cut_x, axis=1), source))
                self.assertTrue(np.array_equal(img, source))

    def test_bright_closed_rim_protected_without_changing_candidates(self):
        img = self.aperture(ring=True)
        holes = []
        shown, seam = present_panorama(img, holes, 'auto')
        self.assertNotEqual(seam.cut_x, 0)
        self.assertTrue((shown[:, [0, -1]] == 134).all())
        self.assertEqual(holes, [])

    def test_recheck_shifted_cut_and_keep_original_hole_whole(self):
        img = np.roll(self.aperture(), 576, axis=1)
        wrapped = Hole(0, 50, 60, 40, 1, ((1122, 30), (30, 30), (30, 70), (1122, 70)))
        shown, seam = present_panorama(img, [wrapped], 'auto')
        self.assertGreater(min(seam.cut_x, 1152-seam.cut_x), 30)
        self.assertGreater(abs(seam.cut_x-576), 36)
        self.assertEqual(seam.crossing_candidates, 0)
        self.assertTrue(np.array_equal(prepare_canonical_padded(shown, seam.cut_x),
                                       prepare_canonical_padded(img, 0)))

    def test_plain_weld_and_fixed_mode(self):
        weld = np.full((768, 1152), 135, np.uint8)
        weld[:, :20] = weld[:, -20:] = 10
        shown, seam = present_panorama(weld, [], 'auto')
        self.assertIs(shown, weld)
        self.assertEqual(seam.status, 'no_candidates')
        img = self.aperture()
        shown, seam = present_panorama(img, [], 'fixed')
        self.assertIs(shown, img)
        self.assertEqual((seam.cut_x, seam.status), (0, 'fixed'))

    def test_unavoidable_cut_is_reported(self):
        seam = choose_seam(100, [(-5, 58), (50, 98)], margin_px=2)
        self.assertEqual((seam.status, seam.crossing_candidates), ('no_clear_column', 1))


if __name__ == '__main__':
    unittest.main()
