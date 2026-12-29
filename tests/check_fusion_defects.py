"""Exercise true missing, extra and shifted openings in memory on a replayed image."""
from pathlib import Path
import json
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import deploy
import cv2
import numpy as np
from pipe_inspection import PipeInspection


def check(station, backend):
    folder = station / 'hybrid/pipe_20261228_160416_747'
    meta = json.loads((folder / 'geometry.json').read_bytes())
    image = cv2.imdecode(np.fromfile(folder / 'unwrapped.png', np.uint8), 0)
    cut = meta['panorama_seam']['cut_x']
    raw = np.roll(image, cut, axis=1)
    out = station / 'defect_checks'
    out.mkdir(exist_ok=True)
    deploy.LOG = out
    expected_counts = {'control': 6, 'missing': 5, 'extra': 7, 'shifted': 6}
    results = {}
    with deploy.worker_executable(backend) as exe, deploy.inference(backend, exe) as (port, _), \
            PipeInspection(ROOT / 'app/inspection_settings.json', f'http://127.0.0.1:{port}') as service:
        service._backend = backend
        service.set_enabled(True)
        for case in expected_counts:
            changed = raw.copy()
            # Replace one bore with a patch of adjacent solid wall, or transfer
            # the original rim and opening to a clear location at the same angle.
            if case in ('missing', 'shifted'):
                changed[3974:4094, 982:1094] = raw[4144:4264, 982:1094]
            if case == 'extra':
                changed[2900:3020, 982:1094] = raw[3974:4094, 982:1094]
            if case == 'shifted':
                changed[3974:4094, 1006:1118] = raw[3974:4094, 982:1094]
            key = 'fusion_check_' + case
            picture = np.ascontiguousarray(np.roll(changed, -cut, axis=1))
            if not service.submit(None, dict(meta, pipe_id=key), None, image=picture):
                raise RuntimeError('回放提交失败')
            result = service.wait_result(key, timeout=180)
            if not result:
                raise RuntimeError('推理超时')
            record = {k: result.get(k) for k in ('status', 'reason_code', 'hole_count')}
            record['findings'] = [f['kind'] for f in result.get('findings', []) if f['kind'] != 'ok']
            results[case] = record
            print(case, record, flush=True)
    (out / 'results.json').write_text(json.dumps(results, indent=2), encoding='utf8')
    for case, count in expected_counts.items():
        expected = 'pass' if case == 'control' else 'fail'
        kinds = [] if case == 'control' else [case]
        if (results[case]['status'] != expected or results[case]['hole_count'] != count
                or results[case]['findings'] != kinds):
            raise RuntimeError(f'缺陷对照结果与预期不符 {case}')


if __name__ == '__main__':
    check(Path(sys.argv[1]), sys.argv[2])
