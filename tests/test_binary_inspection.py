"""Operator verdict, legacy archives and independent hole-confidence policy."""
import csv
import io
import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'app'))
from inference_service import app as worker, pipeline
from pipe_alignment import _result
from pipe_inspection import (
    PipeInspection, _normalize_archived_result, category_subparts_for_result,
    OUTLINE_REVIEW_ID, CLIPPED_FACES_ID,
)
from voice_announcer import phrase_for_result


class HoleThreshold(unittest.TestCase):
    def test_confidence_inclusive_and_independent(self):
        holes = [{'score': n} for n in (.29, .614, .70, .865, .889, .8999, .90, .95)]
        self.assertEqual(pipeline.accepted_holes(holes), holes[-2:])
        self.assertEqual(len(holes), 8)

    def test_filter_after_surface_fusion(self):
        holes = [{'score': .62}, {'score': .95}]
        anomaly = {'kind': 'slug_retained', 'score': .47}
        bundle = SimpleNamespace(detail_runner=object(), paint_runner=None)
        with patch.object(worker, 'prepare_canonical_padded', return_value=np.zeros((8,8))), \
             patch.object(worker, 'segment_padded', return_value=holes), \
             patch.object(worker, 'detect_detail_defects', return_value=[anomaly]) as detail, \
             patch.object(worker, 'suppress_paint_blob_slugs', side_effect=lambda d,*_: d):
            r = worker.infer(bytes(64), 'cpu', 0, Mock(), media_type='application/octet-stream',
                             raw_dims=(8,8), surface_bundle=bundle)
        self.assertIs(detail.call_args.args[2], holes)
        self.assertEqual(r['holes'], holes[1:])
        self.assertEqual(r['filtered_hole_count'], 1)
        self.assertEqual(r['anomalies'], [anomaly])


class BinaryVerdict(unittest.TestCase):
    def test_status_and_diagnostics(self):
        self.assertEqual(_result('pass', 'ok')['status'], 'pass')
        for kind in ('review', 'mismatch', 'fail', 'error'):
            result = _result(kind, 'details', reason_code='details')
            self.assertEqual(result['status'], 'fail')
            self.assertEqual(result['reason'], 'details')
            self.assertEqual(phrase_for_result(result), '检测不通过')
            self.assertEqual(phrase_for_result({'status':kind}), '检测不通过')
            record = dict(status=kind, pipe_id='pipe_20261228_160416_747', template_name='1228')
            self.assertEqual(category_subparts_for_result(record, {}), ('2026-12-28', '1228', '不通过'))
        self.assertEqual(phrase_for_result({'status':'pending'}), '')
        self.assertEqual(phrase_for_result({'status':'pass'}), '检测通过')
        self.assertEqual(_normalize_archived_result({})['status'], 'fail')

    def test_failure_and_incomplete_images_do_not_pass(self):
        with TemporaryDirectory() as d, PipeInspection(Path(d)/'none.json') as check:
            check.set_enabled(True)
            for i, (phase, code) in enumerate([(None,'unwrap_failed'), (OUTLINE_REVIEW_ID,'unverified_outline'),
                                               (CLIPPED_FACES_ID, 'clipped_tail')]):
                info = {'pipe_id':str(i),'phase_calibration_id':phase}
                self.assertTrue(check.submit(None if not phase else b'png', info, Path(d)))
                r = check.wait_result(str(i))
                self.assertEqual((r['status'],r['reason_code']), ('fail',code))
                self.assertTrue(r['action'])
                self.assertEqual(json.loads((Path(d)/'inspection.json').read_text('utf8'))['status'],'fail')
            with patch.object(check, '_segment', side_effect=RuntimeError('无法连接推理服务')):
                check.submit(b'png', {'pipe_id':'inference'}, Path(d))
                r=check.wait_result('inference',timeout=4)
                self.assertEqual((r['status'], r['failure_kind']),('fail','error'))
                self.assertIn('无法连接',r['reason'])

    def test_legacy_classification_daily_csv_and_history(self):
        with TemporaryDirectory() as d, PipeInspection(Path(d)/'none.json') as check:
            root = Path(d)
            for i, (kind, name) in enumerate((('pass','通过'),('fail','不通过'),('review','待复核'),
                                               ('mismatch','模板未匹配'),('error','检测失败'))):
                folder = root/name/f'pipe_20261228_12500{i}_123'
                folder.mkdir(parents=True)
                data={'pipe_id':folder.name,'status':kind,'reason':'原始说明','findings':[]}
                (folder/'inspection.json').write_text(json.dumps(data),encoding='utf8')
            listing=check.list_history(root, status='fail')
            self.assertEqual(listing['counts'],{'pass':1,'fail':4})
            self.assertEqual(len(listing['items']),4)
            self.assertEqual({x['status'] for x in listing['items']},{'fail'})
            self.assertEqual(check.daily_stats(root,'2026-12-28')['summary']['counts'],listing['counts'])
            buf,_=check.export_daily_csv(root,'2026-12-28')
            values=list(csv.reader(io.StringIO(buf.decode('utf-8-sig'))))[1:]
            self.assertEqual(sorted(a[2] for a in values),sorted(['通过']+['不通过']*4))
            self.assertEqual(json.loads((folder/'inspection.json').read_text('utf8'))['status'],'error')


if __name__=='__main__':
    unittest.main()
