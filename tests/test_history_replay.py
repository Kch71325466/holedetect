"""Read-only trials and explicit acceptance on a classified batch without hardware."""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from hikrobot_camera import HikRobotService
from pipe_inspection import PipeInspection
from tube_unwrap.panorama_seam import PanoramaSeam
from tube_unwrap_bridge import BridgeResult
from unwrap_output import CLIPPED_FACES_ID


class HistoryReplayTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch('hikrobot_camera.ROOT', base))
        self.enterContext(patch.object(HikRobotService, '_initialize_sdk'))
        self.camera = HikRobotService()
        self.addCleanup(self.camera.shutdown)
        self.root = self.camera.output_dir(create=False)
        self.folder = self.root / '2026-12-28' / '样管' / '不通过' / 'pipe_20261228_160407_388'
        self.folder.mkdir(parents=True)
        self.name = self.folder.name
        capture = dict(pipe_id=self.name, captured_at='2026-12-28T16:04:07.388', complete=True,
                       unwrapped=dict(phase_calibration_id='old', panorama_seam=dict(cut_x=0)))
        (self.folder / 'capture.json').write_text(json.dumps(capture), encoding='utf8')
        (self.folder / 'inspection.json').write_text(json.dumps(dict(
            pipe_id=self.name, template_name='old', status='fail', reason='old verdict')), encoding='utf8')
        for i, angle in enumerate((0, 90, 180, 270)):
            raw = np.full((48, 32), 20 + i, np.uint8)
            (self.folder / f'cam_{angle}.png').write_bytes(cv2.imencode('.png', raw)[1].tobytes())

        holes = [dict(center=[x, y], score=.95, area=100,
                      contours=[[[x-5, y-5], [x+5, y-5], [x+5, y+5], [x-5, y+5]]])
                 for x, y in [(40, 52), (123, 150), (191, 264), (100, 430)]]
        self.sample = dict(width=256, height=512, holes=holes)
        template = dict(self.sample, id='reference', name='current', pipe_id='ref', phase_calibration_id='new')
        self.index = base / 'inspection_settings.json'
        self.index.write_text(json.dumps(dict(templates=[template], active_template='reference',
                                              backend='cpu', tolerances={})), encoding='utf8')
        self.check = self.enterContext(PipeInspection(self.index))
        self.check.on_result_ready = Mock()
        self.bridge = self.enterContext(patch.object(self.camera.unwrap_bridge, 'process_packets'))
        self.segment = self.enterContext(patch('pipe_inspection.segment_panorama', return_value=self.sample))
        self.bridge.return_value = self.panorama()

    @staticmethod
    def panorama(phase='new'):
        return BridgeResult('ok', np.full((512, 256), 75, np.uint8), '', 42, 0, (), (),
                            PanoramaSeam(10, 'shifted', 12, 0), phase)

    def replay(self, **kwargs):
        return self.check.replay_history(self.root, self.name, self.camera.unwrap_history, **kwargs)

    def preview(self, trial):
        token = parse_qs(urlsplit(trial['image_url']).query)['replay'][0]
        return self.check.get_history_image(self.root, self.name, replay_id=token)[0]

    def test_trials_use_raw_views_new_seam_current_template_and_unsaved_limits_only(self):
        (self.folder / 'unwrapped.png').write_bytes(b'old panorama')
        before = {f: f.read_bytes() for f in self.folder.iterdir()}
        saved = self.index.read_bytes()
        default_size = self.camera.unwrap_size
        size = dict(width=256, height=512)
        first = self.replay(unwrap_size=size, tolerances={'max_rotation_deg': 0})
        frames = self.bridge.call_args.args[0]
        self.assertEqual([(frames[i].width, frames[i].height, frames[i].data[0]) for i in range(4)],
                         [(32, 48, 20), (32, 48, 21), (32, 48, 22), (32, 48, 23)])
        self.assertEqual(self.bridge.call_args.kwargs['output_size'], (256, 512))
        self.assertEqual(self.segment.call_args.args[2:], ('cpu', 10, 256, 512))
        self.assertEqual(self.segment.call_args.kwargs['raw_image'][0, 0], 75)
        self.assertEqual(first['result']['template_name'], 'current')
        self.assertEqual(first['result']['reason_code'], 'pose_out_of_bounds')
        self.assertEqual(cv2.imdecode(np.frombuffer(self.preview(first), np.uint8), 0)[0, 0], 75)
        second = self.replay(unwrap_size=size)
        self.assertEqual(second['result']['status'], 'pass')
        self.assertEqual(second['result']['hole_count'], 4)
        self.assertEqual((self.bridge.call_count, self.segment.call_count), (2, 2))
        with self.assertRaises(FileNotFoundError):
            self.preview(first)
        self.assertEqual(self.check.get_history_image(self.root, self.name)[0], b'old panorama')
        self.assertEqual({f: f.read_bytes() for f in self.folder.iterdir()}, before)
        self.assertEqual(self.index.read_bytes(), saved)
        self.assertEqual(self.camera.unwrap_size, default_size)
        self.assertIsNone(self.camera.wait_for_unwrapped('', timeout=0))
        self.check.on_result_ready.assert_not_called()
        self.assertIsNone(self.check.wait_result(self.name))
        self.assertEqual(self.check.daily_stats(self.root, '2026-12-28')['summary']['counts'], {'pass': 0, 'fail': 1})

    def test_no_old_panorama_required_but_live_calibration_gates_still_apply(self):
        for phase, reason in [('old', 'phase_calibration_mismatch'), (CLIPPED_FACES_ID, 'clipped_tail')]:
            self.bridge.return_value = self.panorama(phase)
            trial = self.replay()
            self.assertEqual(self.bridge.call_args.kwargs['output_size'], self.camera.unwrap_size)
            self.assertEqual(trial['result']['reason_code'], reason)
            self.assertTrue(self.preview(trial))
            with self.assertRaisesRegex(RuntimeError, '未完成检测'):
                self.check.apply_history_replay(self.root, self.name, trial['replay_id'])
        self.segment.assert_not_called()
        self.assertFalse((self.folder / 'unwrapped.png').exists())

    def test_accept_one_server_trial_with_backup_geometry_and_reclassification(self):
        (self.folder / 'unwrapped.png').write_bytes(b'old panorama')
        before = {f.name: f.read_bytes() for f in self.folder.iterdir()}
        capture_time = (self.folder / 'capture.json').stat().st_mtime_ns
        settings = self.index.read_bytes()
        self.assertEqual(self.check.list_history(self.root)['counts']['fail'], 1)
        trial = self.replay(tolerances={'position_pct': 1.25})
        expected_png = self.preview(trial)
        trial['result']['status'] = 'fail'  # Posted/displayed fields are not the authoritative result.
        accepted, old, info = self.check.apply_history_replay(self.root, self.name, trial['replay_id'])
        self.assertEqual(old, self.folder)
        self.assertEqual(accepted['category_dir'], '2026-12-28/current/通过')
        target = self.root / accepted['relative_path']
        self.assertEqual(accepted['result']['status'], 'pass')
        self.assertEqual(self.check.get_history_image(self.root, self.name)[0], expected_png)
        self.assertEqual(info['panorama_seam']['cut_x'], 10)
        self.assertEqual(json.loads((target / 'capture.json').read_bytes())['unwrapped']['phase_calibration_id'], 'new')
        self.assertEqual((target / 'capture.json').stat().st_mtime_ns, capture_time)
        audit = accepted['result']['replay_override']
        self.assertEqual(audit['previous_status'], 'fail')
        self.assertEqual(audit['tolerances']['position_pct'], 1.25)
        for name, data in before.items():
            directory = target if name.startswith('cam_') else target / audit['backup_dir']
            self.assertEqual((directory / name).read_bytes(), data)
        self.assertEqual(self.check.list_history(self.root)['total'], 1)
        self.assertEqual(self.check.daily_stats(self.root, '2026-12-28')['summary']['counts'], {'pass': 1, 'fail': 0})
        self.assertEqual(self.index.read_bytes(), settings)
        self.check.on_result_ready.assert_not_called()
        self.segment.assert_called_once()
        with self.assertRaisesRegex(RuntimeError, '已失效'):
            self.check.apply_history_replay(self.root, self.name, trial['replay_id'])
        with self.assertRaises(FileNotFoundError):
            self.preview(trial)

    def test_reject_expired_changed_or_busy_batch(self):
        old, last = self.replay(), self.replay()
        apply = self.check.apply_history_replay
        with self.assertRaisesRegex(RuntimeError, '已失效'):
            apply(self.root, self.name, old['replay_id'])
        with self.assertRaisesRegex(RuntimeError, '已失效'):
            apply(self.root, 'other', last['replay_id'])
        self.check.set_enabled(True)
        with self.assertRaisesRegex(RuntimeError, '停止流水线'):
            apply(self.root, self.name, last['replay_id'])
        self.check.set_enabled(False)
        new_bytes = b'{"status":"pass"}'
        (self.folder / 'inspection.json').write_bytes(new_bytes)
        with self.assertRaisesRegex(RuntimeError, '已变化'):
            apply(self.root, self.name, last['replay_id'])
        self.assertEqual((self.folder / 'inspection.json').read_bytes(), new_bytes)

    def test_failed_move_restores_files_including_absent_panorama(self):
        before = {f.name: f.read_bytes() for f in self.folder.iterdir()}
        trial = self.replay()
        with patch.object(self.check, 'classify_archive_folder', side_effect=PermissionError('locked')):
            with self.assertRaises(PermissionError):
                self.check.apply_history_replay(self.root, self.name, trial['replay_id'])
        self.assertEqual({f.name: f.read_bytes() for f in self.folder.iterdir()}, before)
        self.assertEqual(self.check.list_history(self.root)['counts'], {'pass': 0, 'fail': 1})

    def test_repeated_acceptance_keeps_previous_versions_and_single_daily_entry(self):
        self.check.configure_storage(enabled=False)
        first = self.replay()
        initial, _, _ = self.check.apply_history_replay(self.root, self.name, first['replay_id'])
        self.assertEqual(initial['relative_path'], self.name)
        self.assertEqual(self.check.list_history(self.root)['counts']['pass'], 1)
        second = self.replay(tolerances={'max_rotation_deg': 0})
        final, _, _ = self.check.apply_history_replay(self.root, self.name, second['replay_id'])
        self.assertEqual(final['result']['status'], 'fail')
        self.assertEqual(len(list((self.root / self.name).glob('判定备份_*'))), 2)
        self.assertEqual(self.check.list_history(self.root)['counts'], {'pass': 0, 'fail': 1})

    def test_reject_missing_corrupt_incomplete_or_stale_sources(self):
        with self.assertRaisesRegex(RuntimeError, '采集时间'):
            self.replay(captured_at='another batch')
        with self.assertRaises(ValueError):
            self.replay(tolerances={'position_pct': -1})
        with self.assertRaises(ValueError):
            self.replay(unwrap_size={'width': 0, 'height': 128})
        raw = self.folder / 'cam_180.png'
        raw.unlink()
        self.assertIn('cam_180', self.check.get_history_detail(self.root, self.name)['replay_blocked'])
        with self.assertRaisesRegex(ValueError, 'cam_180'):
            self.replay()
        raw.write_bytes(b'broken')
        with self.assertRaisesRegex(ValueError, 'cam_180'):
            self.replay()
        (self.folder / 'capture.json').write_text('{"complete":false}', encoding='utf8')
        with self.assertRaisesRegex(ValueError, '不完整'):
            self.replay()
        self.bridge.assert_not_called()
        self.assertFalse(self.check.is_busy())

    def test_replay_excludes_live_detection_and_pins_batch_until_failure(self):
        self.check.set_enabled(True)
        with self.assertRaises(RuntimeError):
            self.replay()
        self.check.set_enabled(False)

        def interrupted(*args, **kwargs):
            with self.assertRaises(RuntimeError):
                self.check.set_enabled(True)
            with self.assertRaises(RuntimeError):
                self.check.delete_history(self.root, self.name)
            with self.assertRaises(RuntimeError):
                self.replay()
            raise RuntimeError('unwrap failed')

        self.bridge.side_effect = interrupted
        with self.assertRaisesRegex(RuntimeError, 'unwrap failed'):
            self.replay()
        self.assertFalse(self.check.is_busy())
        self.check.delete_history(self.root, self.name)
        self.assertFalse(self.folder.exists())
