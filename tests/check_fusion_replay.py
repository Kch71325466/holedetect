"""Check the six archived views in 问题.docx after replay_repeatability.py --all."""
import json
from pathlib import Path
import sys
import unittest

import cv2
import numpy as np


class FusionReplay(unittest.TestCase):
    def replay(self, key):
        folder = output / ('pipe_20261228_' + key)
        info = json.loads((folder / 'geometry.json').read_text(encoding='utf8'))
        result = json.loads((folder / 'inspection.json').read_text(encoding='utf8'))
        self.assertEqual(info['phase_calibration_id'], 'auto-ring-v1')
        projection = info['body_localization']['projection']
        self.assertTrue(projection['applied'])
        self.assertTrue(projection['raw_surface'])
        self.assertEqual(info['panorama_seam']['crossing_candidates'], 0)
        self.assertIn(info['panorama_seam']['status'], ('kept', 'shifted'))
        self.assertEqual(result['hole_count'], 6)
        self.assertEqual(result['status'], 'pass')
        published = cv2.imdecode(np.fromfile(folder / 'unwrapped.png', np.uint8), 0)
        cut = info['panorama_seam']['cut_x']
        return np.roll(published, cut, axis=1), result, cut

    def test_all_acquisitions_use_raw_surface(self):
        keys = ('155905_252', '155946_401', '155950_525', '155954_207', '160243_896',
                '160407_388', '160412_065', '160416_747', '160423_990', '160428_212', '160434_106')
        for key in keys:
            with self.subTest(pipe=key):
                image, result, _ = self.replay(key)
                head = image[20:280, 210:380]
                self.assertLess(np.mean(head == 255), .95)
                self.assertGreater(np.std(head), 2)
                self.assertEqual(result['template_name'], '1228')
                self.assertLessEqual(max(f['position_diff_pct'] for f in result['findings']), .5)

    def test_weld_edge_stability(self):
        image, _, _ = self.replay('160434_106')
        # Follow the falling edge of the weld in calibrated panorama coordinates.
        strip = cv2.blur(image[5300:6350, 358:509], (7, 23)).astype(np.int16)
        edge = np.argmin((strip[:, 5:] - strip[:, :-5])[:, 51:100], axis=1)
        self.assertLess(np.ptp(np.percentile(edge, [1, 99])), 6)
        self.replay('160407_388')

    def test_complete_panorama(self):
        self.replay('160423_990')

    def test_seam_holes(self):
        image, result, cut = self.replay('160416_747')
        for cx, cy in ((1027, 1954), (1038, 4034)):
            self.assertTrue(any(abs((x + cut) % 1152 - cx) < 8 and abs(y - cy) < 8
                                for x, y in (f['center'] for f in result['findings'])))
            self.assertLess(np.mean(image[cy-15:cy+15, cx-15:cx+15]), 55)

    def test_no_duplicate_openings(self):
        _, result, cut = self.replay('155950_525')
        for x, y in (hit['center'] for hit in result['findings']):
            self.assertFalse(abs((x + cut) % 1152 - 409) < 35 and abs(y - 6555) < 45)

    def test_head_highlights(self):
        image, _, _ = self.replay('155946_401')
        head = image[20:280, 210:380]
        self.assertLess(np.mean(head == 255), .95)
        self.assertGreater(np.std(head), 2)

    def test_oblique_hole_donor(self):
        # A change of camera at the lip of this hole displaces its centre by 11 px.
        self.replay('155905_252')


if __name__ == '__main__':
    output = Path(sys.argv.pop(1))
    unittest.main()
