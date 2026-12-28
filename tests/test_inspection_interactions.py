"""Exercise interactions between confidence filtering, template capture and seam selection."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from inference_service import pipeline
from pipe_inspection import PipeInspection, build_verdict_guidance
from tube_unwrap.panorama_seam import present_panorama
from tube_unwrap.tile_detection import TileBox


class InspectionInteractions(TestCase):
    def test_strong_edge_survives_weak_duplicate_with_real_mask_merging(self):
        class Runner:
            batch_size = 2

            def iter_batches(self, padded, batches, fill):
                yield [(0, 0), (512, 0)], ([0, 1],)

        def predictions(tile, index):
            left = 512 if index else 508
            key = TileBox(left, 100, 560, 150, .96 if index else full_score, tile, bool(index))
            mask = np.ones((50, 560-left), dtype=np.uint8)
            yield key, pipeline.PackedMask((left-tile[0], 100), mask.shape, np.packbits(mask))

        for full_score in (.89, .91):
            with self.subTest(full_score=full_score), patch.object(pipeline, 'tile_masks', predictions):
                candidates = pipeline.segment_padded(None, 1152, 7500, 0, Runner(), threshold=.25)
                self.assertEqual(len(pipeline.accepted_holes(candidates)), 1)

    def test_multiple_hidden_rims_are_checked_at_final_cut(self):
        image = np.full((1500, 1152), 106, np.uint8)
        centres = [0, 578, 290, 867, 146]
        for i, x in enumerate(centres):
            for offset in (0, 1152):
                cv2.circle(image, (x + offset, 150 + 240*i), 32, 240, 4)
        _, seam = present_panorama(image, [], 'auto')
        self.assertEqual(seam.crossing_candidates, 0)
        self.assertTrue(all(abs((seam.cut_x - x + 576) % 1152 - 576) > 34 for x in centres), seam)

    def test_reject_unusable_template_before_writing(self):
        for n, anomalies, reason in [(3, [{'kind': 'slug_retained'}], '孔皮未脱落'), (2, [], '3')]:
            with self.subTest(n=n), TemporaryDirectory() as tmp:
                path = Path(tmp) / 'settings.json'
                with PipeInspection(path) as ctrl:
                    with patch.object(ctrl, '_segment', return_value={'holes': [{}]*n, 'anomalies': anomalies}):
                        with self.assertRaisesRegex(RuntimeError, reason):
                            ctrl.record_template('sample', b'png', {'pipe_id':'tube'})
                    self.assertFalse(ctrl._recording)
                    self.assertFalse(list(Path(tmp).rglob('*.png')))

    def test_mismatch_with_retained_slug_never_recommends_template_recording(self):
        advice = build_verdict_guidance({'status': 'fail', 'failure_kind': 'mismatch',
                                        'findings': [{'kind': 'slug_retained'}]})
        self.assertIn('孔皮未脱落', advice)
        self.assertNotIn('录入当前样管', advice)

