"""Local tests for the pipe-body path, without camera SDK, GPU or network."""
from pathlib import Path
from types import SimpleNamespace
import os
import sys
import unittest
from unittest.mock import patch, Mock

import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from inference_service.body import BodyRunner
from tube_unwrap import body_locator as loc
from tube_unwrap.geometry import CameraCalibration, source_coordinates
import tube_unwrap_bridge as bridge


class BodyTests(unittest.TestCase):
    def test_tiles_use_training_grid(self):
        self.assertEqual(loc.tile_starts(2048), [0])
        self.assertEqual(loc.tile_starts(14080), [0, 1719, 3438, 5157, 6875, 8594, 10313, 12032])
        with self.assertRaises(ValueError):
            loc.tile_starts(1024)

    def test_instance_decode_and_worker_batches(self):
        runner = BodyRunner.__new__(BodyRunner)
        def fake(x):
            n = len(x)
            boxes = np.zeros((n, 2, 4), np.float32)
            boxes[:, 1] = [320, 320, 160, 500]
            scores = np.tile(np.array([.05, .95], np.float32), (n, 1))
            coeff = np.ones((n, 2, 1), np.float16)
            return boxes, scores, coeff, np.ones((n, 1, 160, 160), np.float16)
        runner.runner = Mock(batch_size=2, side_effect=fake)
        result = np.frombuffer(runner.predict(bytes(640*640*3)), dtype='<f4').reshape(3, loc.VALUES)
        self.assertEqual(runner.runner.call_count, 2)
        tile = loc._decode(result[2])
        self.assertEqual(tile.shape, (2048, 1792))
        self.assertEqual(int(tile.sum()), 512*1600)
        self.assertTrue(tile[224:1824, 640:1152].all())
        with self.assertRaises(ValueError):
            loc._decode(np.zeros(loc.VALUES))

    def test_rtx_runner_pads_partial_tail_batch(self):
        from inference_service.backends import RtxRunner
        seen = []
        class FakeRtx(RtxRunner):
            batch_size = 4
            def __init__(self):
                pass
            def __call__(self, x):
                seen.append(x.shape)
                n = len(x)
                boxes = np.zeros((n, 2, 4), np.float32)
                boxes[:, 1] = [320, 320, 160, 500]
                scores = np.tile(np.array([.05, .95], np.float32), (n, 1))
                coeff = np.ones((n, 2, 1), np.float16)
                return boxes, scores, coeff, np.ones((n, 1, 160, 160), np.float16)
        runner = BodyRunner.__new__(BodyRunner)
        runner.runner = FakeRtx()
        result = np.frombuffer(runner.predict(bytes(640*640*5)), dtype='<f4').reshape(5, loc.VALUES)
        self.assertEqual(seen, [(4, 3, 640, 640), (4, 3, 640, 640)])
        self.assertAlmostEqual(float(result[4, 4]), 0.95, places=5)

    def test_profile_remap_and_weak_edge(self):
        camera = CameraCalibration(640, 1152, 224, 1824, 0)
        result = np.ones((1, loc.VALUES), np.float32)
        result[0, :5] = [320, 320, 160, 500, .9]
        with patch.object(loc, 'locate_body', side_effect=ValueError('weak edge')):
            body, cal, mode = loc._locate_view((np.empty((2048, 1792), np.uint8), camera, [0], result, 'hybrid'))
        self.assertEqual(mode, 'mask')
        self.assertAlmostEqual(body.top, 224, delta=.01)
        self.assertAlmostEqual(body.bottom, 1823, delta=.01)
        xx, yy = source_coordinates(body, cal, np.array([-.5, 0, .5]), np.array([0, 1]), 5)
        self.assertEqual(xx.dtype, np.float32)
        self.assertEqual(yy.dtype, np.float32)
        self.assertTrue(np.allclose(yy[:, 1], [229, 1818], atol=.01))

    def test_remote_endpoint_is_not_used(self):
        with self.assertRaises(ValueError):
            loc._request('http://server.invalid', np.empty((1,640,640), np.uint8))

    def test_failure_keep_classic_and_clipping_guard(self):
        packets = dict.fromkeys(range(4), SimpleNamespace(width=1792, height=2048, data=bytes(1792*2048)))
        service = bridge.TubeUnwrapBridge()
        service.locator = 'hybrid'
        with patch.dict(os.environ, PIPE_INFERENCE_URL='http://127.0.0.1:8766'), \
             patch.object(bridge, 'locate_views', side_effect=TimeoutError('timeout')) as model, \
             patch.object(bridge, '_estimate_vertical_bounds', return_value=(224,1824)), \
             patch.object(bridge, '_reconcile_vertical_bounds', side_effect=lambda frames, bounds: bounds), \
             patch.object(bridge.TubeUnwrapper,'process') as classic, \
             patch.object(bridge,'present_panorama',return_value=(np.zeros((10,10)),None)):
            classic.return_value = SimpleNamespace(status=bridge.UnwrapStatus.OK, image=np.zeros((10,10)), holes=[],
                                                   message='', camera_bounds=(),phase_calibration_id=None)
            with self.assertLogs('tube_unwrap_bridge',level='WARNING'):
                res = service.process_packets(packets)
            self.assertTrue(res.ok)
            self.assertEqual(res.body_localization, {'mode':'classic','fallback':'timeout'})
            model.reset_mock()
            with patch.object(bridge, '_textured_span',return_value=(400,900)), \
                 patch.object(bridge, '_flat_faces',return_value=(np.zeros((10,10)),())):
                res = service.process_packets(packets)
                self.assertEqual(res.phase_calibration_id,bridge.CLIPPED_FACES_ID)
            model.assert_not_called()
            service.locator = 'classic'
            self.assertTrue(service.process_packets(packets).ok)
            model.assert_not_called()

if __name__ == '__main__':
    unittest.main()

