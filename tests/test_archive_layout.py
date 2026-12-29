"""Exercise the deployed archive layout in isolated capture folders."""
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
import unittest

APP = Path(__file__).resolve().parents[1] / 'app'
sys.path.insert(0, str(APP))
from pipe_inspection import PipeInspection, category_subparts_for_result, iter_managed_batch_dirs


class ArchiveLayoutTests(unittest.TestCase):
    def test_new_station_defaults_and_explicit_legacy_options(self):
        result = dict(pipe_id='pipe_20261228_160416_747', template_name='1228', status='pass')
        self.assertEqual(category_subparts_for_result(result, {}), ('2026-12-28', '1228', '通过'))
        self.assertEqual(category_subparts_for_result(result, {'enabled': False}), ())
        self.assertEqual(category_subparts_for_result(result, {'group_by_date': False}), ('1228', '通过'))

    def test_archive_and_reload_mixed_history(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / 'captures'
            index = Path(tmp) / 'settings.json'
            index.write_bytes((APP / 'inspection_settings.json').read_bytes())
            expected = {}
            with PipeInspection(index) as service:
                for n, status in enumerate(('pass', 'fail')):
                    name = f'pipe_20261229_00000{n}_123'
                    src = root / name
                    src.mkdir(parents=True)
                    result = dict(pipe_id=name, status=status, template_name='1228', findings=[])
                    (src / 'capture.json').write_text('{"captured_at":"2026-12-28T23:59:59.900"}')
                    (src / 'inspection.json').write_text(json.dumps(result), encoding='utf8')
                    (src / 'unwrapped.png').write_bytes(b'panorama')
                    (src / 'cam_0.png').write_bytes(b'original')
                    target, category = service.classify_archive_folder(root, src, result)
                    verdict = '通过' if status == 'pass' else '不通过'
                    self.assertEqual(category, f'2026-12-28/1228/{verdict}')
                    self.assertEqual(target, root / '2026-12-28' / '1228' / verdict / name)
                    self.assertEqual((target / 'cam_0.png').read_bytes(), b'original')
                    expected[name] = target
            old = root / '1228' / '通过' / 'pipe_20261228_125000_001'
            old.mkdir(parents=True)
            (old / 'inspection.json').write_text(json.dumps(dict(pipe_id=old.name, status='pass')))
            with PipeInspection(index) as service:
                self.assertEqual(set(iter_managed_batch_dirs(root)), {*expected.values(), old})
                history = service.list_history(root)
                self.assertEqual(history['counts'], {'pass': 2, 'fail': 1})
                self.assertEqual(service.daily_stats(root, '2026-12-28')['summary']['counts'], history['counts'])
                for name, target in expected.items():
                    self.assertEqual(service._resolve_folder(root, name), target)
                    self.assertEqual(service.get_history_image(root, name)[0], b'panorama')


if __name__ == '__main__':
    unittest.main()
