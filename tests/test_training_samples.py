"""Operator-reviewed training samples use the selected capture disk."""
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from hikrobot_camera import HikRobotService
from pipe_inspection import PipeInspection


class TrainingSamples(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory()))
        self.root = self.base / 'captures'

    def test_default_and_changed_output_are_ready_before_first_capture(self):
        self.enterContext(patch('hikrobot_camera.ROOT', self.base))
        self.enterContext(patch.object(HikRobotService, '_initialize_sdk'))
        camera = HikRobotService()
        self.addCleanup(camera.shutdown)
        for root in (self.root, self.base / '现场 数据'):
            if root != self.root:
                camera.set_output_dir(str(root))
            self.assertEqual(camera.output_dir(create=False), root)
            for label in ('通过', '不通过'):
                self.assertTrue((root / '训练样本' / label).is_dir())
        blocked = self.base / 'blocked'
        blocked.mkdir()
        (blocked / '训练样本').write_bytes(b'not a directory')
        with self.assertRaises(OSError):
            camera.set_output_dir(str(blocked))
        self.assertEqual(camera.output_dir(create=False), self.base / '现场 数据')

    def make_capture(self, classified=True):
        name = 'pipe_20261228_160407_388'
        folder = (self.root / '2026-12-28' / '1228' / '不通过' if classified else self.root) / name
        folder.mkdir(parents=True)
        for image in ('cam_0', 'cam_90', 'cam_180', 'cam_270', 'unwrapped'):
            (folder / (image + '.png')).write_bytes(image.encode())
        capture = dict(pipe_id=name, complete=True, captured_at='2026-12-28T16:04:07.388')
        (folder / 'capture.json').write_text(json.dumps(capture), encoding='utf8')
        if classified:
            result = dict(pipe_id=name, status='fail', template_name='1228')
            (folder / 'inspection.json').write_text(json.dumps(result), encoding='utf8')
        return folder

    def test_review_copies_capture_without_changing_verdict_history_or_daily_counts(self):
        folder = self.make_capture()
        with PipeInspection(self.base / 'settings.json') as service:
            saved = service.save_training_sample(self.root, folder.name, 'pass')
            target = self.root / '训练样本' / '通过' / folder.name
            self.assertEqual(Path(saved['path']), target)
            for file in folder.iterdir():
                self.assertEqual((target / file.name).read_bytes(), file.read_bytes())
            review = json.loads((target / 'review.json').read_text('utf8'))
            self.assertEqual(review['verdict'], 'pass')
            self.assertEqual(review['pipe_id'], folder.name)
            self.assertEqual(review['source'], f'2026-12-28/1228/不通过/{folder.name}')
            self.assertTrue(review['reviewed_at'])
            detail = service.get_history_detail(self.root, folder.name)
            self.assertEqual(detail['training_label'], '通过')
            self.assertEqual(detail['result']['status'], 'fail')
            self.assertEqual(service.list_history(self.root)['counts'], {'pass': 0, 'fail': 1})
            stats = service.daily_stats(self.root, '2026-12-28')
            self.assertEqual(stats['summary']['counts'], {'pass': 0, 'fail': 1})
            service.delete_history(self.root, folder.name)
            self.assertEqual(service.list_history(self.root)['total'], 0)
            self.assertEqual((target / 'cam_90.png').read_bytes(), b'cam_90')
            with self.assertRaises(FileNotFoundError):
                service.get_history_detail(self.root, folder.name)

    def test_capture_only_can_be_saved_once_even_after_reopening(self):
        folder = self.make_capture(classified=False)
        index = self.base / 'settings.json'
        with PipeInspection(index) as service:
            first = service.save_training_sample(self.root, folder.name, 'fail')
        target = self.root / '训练样本' / '不通过' / folder.name
        self.assertEqual(Path(first['path']), target)
        self.assertFalse((target / 'inspection.json').exists())
        (folder / 'unwrapped.png').write_bytes(b'later edit')
        with PipeInspection(index) as service:
            repeat = service.save_training_sample(self.root, folder.name, 'fail')
            self.assertTrue(repeat['already_saved'])
            self.assertEqual((target / 'unwrapped.png').read_bytes(), b'unwrapped')
            with self.assertRaisesRegex(RuntimeError, '已.*不通过'):
                service.save_training_sample(self.root, folder.name, 'pass')
            self.assertFalse((self.root / '训练样本' / '通过' / folder.name).exists())

    def test_unfinished_missing_or_stale_capture_is_never_published(self):
        folder = self.make_capture()
        with PipeInspection(self.base / 'settings.json') as service:
            save = service.save_training_sample
            with self.assertRaises(ValueError):
                save(self.root, '../' + folder.name, 'pass')
            with self.assertRaises(ValueError):
                save(self.root, folder.name, 'unknown')
            with self.assertRaisesRegex(RuntimeError, '采集时间'):
                save(self.root, folder.name, 'pass', captured_at='2026-12-28T17:04:07.388')
            raw = folder / 'cam_270.png'
            raw.unlink()
            with self.assertRaisesRegex(RuntimeError, 'cam_270'):
                save(self.root, folder.name, 'pass')
            raw.write_bytes(b'raw')
            (folder / 'capture.json').write_text('{"complete":false}', encoding='utf8')
            with self.assertRaisesRegex(RuntimeError, '不完整'):
                save(self.root, folder.name, 'fail')
            self.assertFalse(list((self.root / '训练样本').rglob('*.png')))

    def test_template_name_cannot_turn_production_archives_into_samples(self):
        folder = self.make_capture(classified=False)
        result = dict(status='pass', pipe_id=folder.name, template_name='训练样本')
        (folder / 'inspection.json').write_text(json.dumps(result), encoding='utf8')
        with PipeInspection(self.base / 'settings.json') as service:
            service.configure_storage(enabled=True, group_by_date=False, group_by_template=True)
            target, _ = service.classify_archive_folder(self.root, folder, result)
            self.assertFalse(target.is_relative_to(self.root / '训练样本'))
            self.assertEqual(service.list_history(self.root)['total'], 1)
