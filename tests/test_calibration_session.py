"""Independent, linked, manual and multi-capture calibration through the public controller."""
from dataclasses import asdict, replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'app'))
from pipe_inspection import PipeInspection, PipelineCoordinator, RAW_CAMERA_FILES
from tube_unwrap.calibration_draft import STATION_PROFILE_PREFIX, consensus
from tube_unwrap.ring_alignment import AUTO_RING_CALIBRATION_ID, ProjectionReference
from unwrap_output import CLIPPED_FACES_ID, OUTLINE_REVIEW_ID


class CalibrationSessionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.index = self.root / 'settings.json'
        self.inspection = self.enterContext(PipeInspection(self.index))
        self.ref = ProjectionReference(**json.loads((ROOT / 'app/tube_unwrap_recipe.json').read_bytes())['projection_reference'])
        self.service = SimpleNamespace(mode='idle', unwrap_bridge=SimpleNamespace(projection_reference=self.ref),
            output_dir=lambda **kw: self.root, get_latest_unwrapped=Mock(),
            start_acquisition=Mock(side_effect=lambda: setattr(self.service, 'mode', 'acquisition')),
            stop_acquisition=Mock(side_effect=lambda: setattr(self.service, 'mode', 'idle')))
        self.co = PipelineCoordinator(self.inspection, self.service)
        self.seg = self.enterContext(patch('pipe_inspection.segment_panorama', return_value={
            'width': 1152, 'height': 7500, 'holes': [{'center': [k, 40]} for k in (10, 50, 90)]}))

    def call(self, action, **fields):
        state = self.co.calibration_action({})
        return self.co.calibration_action(dict(revision=state['revision'], action=action, **fields))

    def info(self, key, ref=None):
        return dict(pipe_id=key, width=1152, height=7500, phase_calibration_id=AUTO_RING_CALIBRATION_ID,
                    body_localization={'projection': {'strategy': 'live', 'sample': asdict(ref or self.ref)}})

    def add(self, key, ref=None):
        self.service.get_latest_unwrapped.return_value = b'image', self.info(key, ref)
        return self.call('add', pipe_id=key)

    def archive(self, key, phase=None, *, complete=True, raw=RAW_CAMERA_FILES):
        folder = self.root / key
        folder.mkdir()
        meta = dict(pipe_id=key, complete=complete, unwrapped={'phase_calibration_id': phase})
        (folder / 'capture.json').write_text(json.dumps(meta), encoding='utf8')
        for filename in ('unwrapped.png', *raw):
            (folder / filename).write_bytes(b'old')
        return folder

    def test_restored_current_and_history_remeasure_legacy_round_before_linking(self):
        latest = self.archive('pipe_latest')
        old = self.archive('pipe_old', OUTLINE_REVIEW_ID)
        self.service.get_latest_unwrapped.return_value = b'old', dict(pipe_id=latest.name, phase_calibration_id=None)

        def rebuild(folder):
            info = dict(self.info(folder.name), width=80, height=64)
            return np.full((64, 80), 120, np.uint8), info

        self.inspection.unwrap_sample = Mock(side_effect=rebuild)
        self.assertEqual(self.call('add', pipe_id=latest.name)['used'], 1)
        self.assertEqual(self.call('add', pipe_id=old.name, folder_name=old.name)['used'], 2)
        png, source = self.co.calibration_preview(dict(scope='sample', pipe_id=old.name))
        self.assertEqual(source, 'rebuilt')
        self.assertTrue(png.startswith(b'\x89PNG'))
        self.assertEqual(self.co.calibration_preview(dict(scope='archive', pipe_id=old.name)), (b'old', 'archive'))
        self.seg.assert_not_called()
        saved = self.call('save', method='median', mode='both', name='optics',
                          template_source=old.name, template_name='six')
        self.assertEqual(saved['profiles'][0]['templates'], ['six'])
        self.assertEqual(self.seg.call_args.args[1], png)
        with self.assertRaisesRegex(ValueError, '移出本轮'):
            self.co.calibration_preview(dict(scope='sample', pipe_id=old.name))
        self.assertEqual((old / 'unwrapped.png').read_bytes(), b'old')
        self.assertFalse((old / 'inspection.json').exists())
        self.assertEqual([c.args[0] for c in self.inspection.unwrap_sample.call_args_list], [latest, old, old])

    def test_legacy_retry_requires_full_raw_and_a_new_verified_ring(self):
        unwrap = self.inspection.unwrap_sample = Mock()
        for f in (self.archive('pipe_square', 'flat-faces-v1'), self.archive('pipe_clip', CLIPPED_FACES_ID),
                  self.archive('pipe_incomplete', complete=False)):
            with self.assertRaises(ValueError):
                self.call('add', pipe_id=f.name, folder_name=f.name)
        missing = self.archive('pipe_missing', raw=RAW_CAMERA_FILES[:-1])
        with self.assertRaisesRegex(ValueError, '四路原图'):
            self.call('add', pipe_id=missing.name, folder_name=missing.name)
        unwrap.assert_not_called()
        f = self.archive('pipe_unverified')
        for info in (dict(self.info(f.name), phase_calibration_id=OUTLINE_REVIEW_ID),
                     dict(self.info(f.name), body_localization={})):
            unwrap.return_value = None, info
            with self.assertRaises(ValueError):
                self.call('add', pipe_id=f.name, folder_name=f.name)
        self.assertEqual(unwrap.call_count, 2)
        self.assertFalse(self.co.calibration_action({})['rows'])
        self.assertFalse(self.index.exists())

    def test_calibration_can_find_uninspected_captures_without_adding_them_to_history(self):
        capture = self.archive('pipe_capture')
        self.archive('pipe_incomplete', complete=False)
        self.archive('pipe_square', 'flat-faces-v1')
        inspected = self.archive('pipe_inspected')
        (inspected / 'inspection.json').write_text('{}', encoding='utf8')
        status = self.call('status', include_sources=True)
        self.assertEqual(status['captures'], [{'pipe_id': capture.name, 'folder_name': capture.name}])
        self.assertNotIn('captures', self.co.calibration_action({}))
        self.assertEqual(self.inspection.list_history(self.root)['total'], 1)

    def test_preview_follows_batch_during_capture_and_is_read_only(self):
        import cv2
        folder = self.archive('pipe_one')
        self.call('start', count=2)
        frame = np.full((50, 30), 99, np.uint8)
        self.co.on_panorama_ready(None, self.info(folder.name), folder, image=frame)
        sample = dict(scope='sample', pipe_id=folder.name)
        before = self.co.calibration_action({})
        image, kind = self.co.calibration_preview(sample)
        self.assertEqual(kind, 'capture')
        self.assertTrue(np.array_equal(cv2.imdecode(np.frombuffer(image, np.uint8), 0), frame))
        self.assertEqual(self.co.calibration_action({}), before)
        self.co.on_panorama_ready(b'next', self.info('pipe_two'))
        self.co.wait_sample_stop()
        self.assertEqual(self.co.calibration_preview(dict(scope='sample', pipe_id='pipe_two')), (b'next', 'capture'))
        self.assertEqual(self.co.calibration_preview(sample), (b'old', 'archive'))
        (folder / 'cam_90.png').write_bytes(b'angle90')
        self.assertEqual(self.co.calibration_preview(dict(sample, view='90')), (b'angle90', 'camera'))
        self.call('remove', pipe_id=folder.name)
        with self.assertRaises(ValueError):
            self.co.calibration_preview(sample)
        self.call('reset')
        with self.assertRaises(ValueError):
            self.co.calibration_preview(dict(scope='sample', pipe_id='pipe_two'))
        self.seg.assert_not_called()
        self.assertFalse(self.index.exists())

    def test_preview_does_not_substitute_a_different_capture_or_unrelated_file(self):
        self.service.get_latest_unwrapped.return_value = b'new', self.info('pipe_new')
        folder = self.archive('pipe_a', raw=())
        with self.assertRaises(ValueError):
            self.co.calibration_preview(dict(scope='current', pipe_id='pipe_old'))
        with self.assertRaises(ValueError):
            self.co.calibration_preview(dict(scope='archive', pipe_id='pipe_old', folder_name=folder.name))
        with self.assertRaises(ValueError):
            self.co.calibration_preview(dict(scope='archive', pipe_id=folder.name, view='capture.json'))
        with self.assertRaises(FileNotFoundError):
            self.co.calibration_preview(dict(scope='archive', pipe_id=folder.name, view='270'))

    def test_station_snapshot_is_listed_and_linkable_without_an_extra_vote(self):
        key = STATION_PROFILE_PREFIX + self.ref.id
        self.inspection.change_profile(create=dict(id=key, name='station baseline', method='station',
                                                   sample_ids=['pipe_station'], reference=asdict(self.ref)))
        with PipeInspection(self.index) as reopened:
            self.assertEqual(reopened.calibration_catalog()[0]['sample_ids'], ['pipe_station'])
            self.assertEqual(reopened.round_references(), ())
            reopened.record_template('linked', b'img', self.info('pipe_new'), calibration=key)
            reopened.set_enabled(True)
            self.assertEqual(reopened.round_references(), ((key, self.ref),))

    def test_manual_without_holes_or_template_survives_configuration_and_restart(self):
        before = self.inspection.state()['active_template']
        result = self.call('save', mode='calibration', name='thin', method='manual',
                           values=asdict(self.ref), diameter_mm=30.5)
        saved = result['profiles'][0]
        self.assertEqual((saved['diameter_mm'], saved['sample_ids']), (30.5, []))
        self.assertEqual(self.inspection.state()['active_template'], before)
        self.assertEqual(len(self.inspection.state()['templates']), 1)
        self.seg.assert_not_called()
        self.inspection.configure(tolerances={'position_pct': .7})
        with PipeInspection(self.index) as reopened:
            self.assertEqual(reopened.round_references(), ((saved['id'], self.ref),))
            self.assertEqual(reopened.state()['round_profiles'], [{'id': saved['id'], 'name': 'thin'}])
            reopened.change_profile(remove=saved['id'])
        with PipeInspection(self.index) as reopened:
            self.assertEqual(reopened.round_references(), ())

    def test_manual_invalid_inputs_and_busy_do_not_write(self):
        for patch_values in [dict(perspective=float('nan')), dict(perspective=False), dict(diameters=[450]*3),
                             dict(diameters=[0]*4), dict(phases=[0]*4), dict(phases=[1532, 360, 755, 1130]),
                             dict(phases=[1350, 965, 585, 205]), dict(raw_surface='false')]:
            with self.subTest(patch=patch_values), self.assertRaises(ValueError):
                self.call('save', mode='calibration', name='bad', method='manual', values={**asdict(self.ref), **patch_values})
        self.inspection.set_enabled(True)
        with self.assertRaises(RuntimeError):
            self.call('save', mode='calibration', name='bad', method='manual', values=asdict(self.ref))
        self.assertFalse(self.index.exists())

    def test_continuous_batch_stops_and_excludes_outlier_without_publishing(self):
        self.call('start', count=4)
        self.assertTrue(self.co.sample_capture_state()['calibrating'])
        with self.assertRaises(RuntimeError):
            self.co.set_enabled(True)
        for i, delta in enumerate((0, 1, -2, 70)):
            optical = replace(self.ref, diameters=tuple(d + delta for d in self.ref.diameters))
            self.assertFalse(self.co.on_panorama_ready(b'png', self.info(f'pipe_{i}', optical)))
            self.assertEqual(self.co.calibration_action({})['remaining'], 3 - i)
        self.co.wait_sample_stop()
        self.service.start_acquisition.assert_called_once()
        self.service.stop_acquisition.assert_called_once()
        status = self.co.calibration_action({})
        self.assertEqual(status['used'], 3)
        self.assertEqual(status['recommended']['diameters'], self.ref.diameters)
        self.assertFalse(status['rows'][-1]['used'])
        self.assertFalse(self.index.exists())
        with self.assertRaisesRegex(ValueError, '确认排除'):
            self.call('save', mode='calibration', name='batch', method='median')
        result = self.call('save', mode='calibration', name='batch', method='median', accept_exclusions=True)
        self.assertEqual(result['profiles'][0]['sample_ids'], ['pipe_0','pipe_1','pipe_2'])
        self.assertEqual(len(self.inspection.round_references()), 1)
        self.seg.assert_not_called()

    def test_abort_invalid_samples_ambiguity_duplicate_and_stale_draft(self):
        self.call('start', count=5)
        self.co.on_panorama_ready(None, {'pipe_id':'incomplete_1'})
        self.co.on_panorama_ready(b'png', dict(self.info('square'), phase_calibration_id='flat-faces-v1'))
        self.co.on_panorama_ready(b'png', self.info('pipe_ok'))
        result = self.call('stop')
        self.service.stop_acquisition.assert_called_once()
        self.assertEqual((len(result['rows']), result['used']), (3,1))
        with self.assertRaises(ValueError):
            self.add('pipe_ok')
        mixed = self.add('pipe_thin', replace(self.ref, diameters=(201., 200., 221., 223.)))
        self.assertIsNone(mixed['recommended'])
        with self.assertRaises(RuntimeError):
            self.co.calibration_action(dict(action='reset', revision=result['revision']))
        corrected = self.call('remove', pipe_id='pipe_thin')
        self.assertEqual(corrected['used'], 1)
        self.assertEqual(self.call('reset')['rows'], [])
        self.assertFalse(self.index.exists())

    def test_phase_median_wraps_across_zero(self):
        refs = {str(n):replace(self.ref, phases=(phase, *self.ref.phases[1:]))
                for n,phase in enumerate((1535., 1., 2.))}
        optimum, used = consensus(refs)
        self.assertEqual((optimum.phases[0], len(used)), (1., 3))

    def test_both_is_atomic_and_bound_profile_outlives_its_template(self):
        self.add('pipe_a')
        self.add('pipe_b', replace(self.ref, perspective=.096))
        params = dict(mode='both', method='median', name='pipe optics', template_source='pipe_b', template_name='six')
        self.seg.return_value['holes'] = [{}] * 2
        with self.assertRaisesRegex(RuntimeError,'3 个孔'):
            self.call('save', **params)
        self.assertFalse(self.inspection.calibration_catalog())
        self.seg.return_value['holes'] = [{}] * 6
        with patch('pipe_inspection._write_json', side_effect=OSError('full')), self.assertRaises(RuntimeError):
            self.call('save', **params)
        self.assertFalse(self.inspection.round_references())
        self.assertFalse(list(self.root.rglob('*.png')))
        done = self.call('save', **params)
        self.assertEqual(done['profiles'][0]['templates'], ['six'])
        self.assertEqual(done['rows'], [])
        self.assertEqual(len(self.inspection.round_references()), 1)
        with self.assertRaisesRegex(ValueError,'关联'):
            self.call('delete', id=done['profiles'][0]['id'])
        active = self.inspection.state()['active_template']
        self.inspection.delete_template(active)
        self.assertEqual(len(self.inspection.round_references()), 1)
        self.call('delete', id=done['profiles'][0]['id'])
        self.assertFalse(self.inspection.round_references())

    def test_template_only_and_selecting_existing_plan(self):
        self.inspection.record_template('off', b'img', self.info('pipe_a'), calibration='off')
        self.assertFalse(self.inspection.round_references())
        self.add('a')
        saved = self.call('save', mode='calibration', method='median', name='from A')['profiles'][0]
        other = replace(self.ref, diameters=(310., 311., 322., 320.))
        self.add('b', other)
        self.call('save', mode='calibration', method='median', name='from B')
        with self.assertRaisesRegex(ValueError,'不能关联'):
            self.inspection.record_template('bad', b'img', self.info('pipe_b',other), calibration=saved['id'])
        self.inspection.record_template('bound', b'img', self.info('pipe_c'), calibration=saved['id'])
        self.assertEqual(len(self.inspection.round_references()), 2)
        self.inspection.set_enabled(True)
        self.assertEqual([key for key, _ in self.inspection.round_references()], [saved['id']])
        self.inspection.submit(b'png', self.info('no_matching_ref'))
        self.assertEqual(self.inspection.wait_result('no_matching_ref', timeout=1)['reason_code'], 'round_calibration_mismatch')


if __name__ == '__main__':
    unittest.main()
