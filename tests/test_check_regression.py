"""The replay guard must catch wrong outcomes, missing runs and changed settings."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_regression import FIELDS, differences, load_run


class RegressionGuard(unittest.TestCase):
    def setUp(self):
        config = dict(tests=1, modes=['repeat1'], shape=[1152, 7500], recipe='r', settings='s',
                      tolerances={'position_pct': .5},
                      health={'body_locator': 'tensorrt', 'hole_min_confidence': .9})
        row = dict.fromkeys(FIELDS)
        row.update(id='pipe1', mode='repeat1', group='site', status='pass', holes=6, slugs=0,
                   cut=135, phase='auto-ring-v1', locator='hybrid', projection=True,
                   source_hash='source', panorama_hash='image', findings_hash='findings')
        self.key = (row['id'], row['mode'])
        self.expected = config, {self.key: row}

    def test_changed_key_outputs_are_rejected(self):
        for field, value in dict(status='fail', holes=5, slugs=1, projection=False,
                                 cut=0, phase=None, locator='classic', panorama_hash='new',
                                 source_hash='different', findings_hash='changed').items():
            with self.subTest(field=field):
                trial = copy.deepcopy(self.expected)
                trial[1][self.key][field] = value
                self.assertIn(field, next(differences(self.expected, trial)))

    def test_timing_and_sequence_can_change_but_threshold_cannot(self):
        trial = copy.deepcopy(self.expected)
        trial[1][self.key].update(seq=40, ms=4289)
        self.assertEqual(list(differences(self.expected, trial)), [])
        trial[0]['health']['hole_min_confidence'] = .8
        self.assertIn('hole_min_confidence', next(differences(self.expected, trial)))

    def test_wrong_case_is_not_silently_paired_by_position(self):
        trial = copy.deepcopy(self.expected)
        trial[1][('pipe2', 'repeat1')] = trial[1].pop(self.key)
        self.assertEqual(len(list(differences(self.expected, trial))), 2)

    def test_duplicate_and_incomplete_runs_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / 'config.json').write_text(json.dumps(self.expected[0]), encoding='utf8')
            result = json.dumps(self.expected[1][self.key]) + '\n'
            for count in (0, 2):
                (folder / 'results.jsonl').write_text(count * result, encoding='utf8')
                with self.assertRaises(ValueError):
                    load_run(folder)
