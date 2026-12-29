"""Offline regression: replay the December 28 acquisition sequence through the deployed worker."""
from pathlib import Path
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import deploy
import cv2
import numpy as np
from tube_unwrap_bridge import TubeUnwrapBridge
from pipe_inspection import PipeInspection


def load_frames(folder):
    frames = {}
    for i in range(4):
        raw = cv2.imdecode(np.fromfile(folder / f'cam_{90*i}.png', np.uint8), cv2.IMREAD_GRAYSCALE)
        frames[i] = SimpleNamespace(width=raw.shape[1], height=raw.shape[0], data=raw.tobytes())
    return frames


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('output', type=Path)
    cli.add_argument('--all', action='store_true')
    cli.add_argument('--cpu', action='store_true')
    args=cli.parse_args()
    out = args.output.resolve()
    out.mkdir(exist_ok=True, parents=True)
    deploy.LOG = out
    backend = 'cpu' if args.cpu else 'tensorrt'
    folders = sorted((p.parent for p in (ROOT/'app/captures').rglob('capture.json')
                      if p.parent.name.startswith('pipe_20261228_')), key=lambda p:p.name)
    final_six = ['160407_388', '160412_065', '160416_747', '160423_990', '160428_212', '160434_106']
    if not args.all:
        folders = [p for p in folders if p.name[14:] in final_six]
    assert len(folders) >= 6
    cv2.setNumThreads(2)
    summary=[]
    with deploy.worker_executable(backend) as exe, deploy.inference(backend,exe) as (port,_), \
         ThreadPoolExecutor(3) as pool, PipeInspection(ROOT/'app/inspection_settings.json',f'http://127.0.0.1:{port}') as inspection:
        os.environ['PIPE_INFERENCE_URL']=inspection.url
        inspection._backend=backend
        assert inspection._templates[inspection._active]['name']=='1228'
        inspection.set_enabled(True)
        bridge=TubeUnwrapBridge(localization_executor=pool)
        for folder in folders:
            key=folder.name
            result=bridge.process_packets(load_frames(folder),output_size=(1152,7500))
            assert result.ok,(key,result.message)
            dst=out/key
            dst.mkdir(exist_ok=True)
            image=np.ascontiguousarray(result.image)
            info={'pipe_id':key,'width':1152,'height':7500,'panorama_seam':vars(result.panorama_seam),
                  'phase_calibration_id':result.phase_calibration_id,'body_localization':result.body_localization}
            assert inspection.submit(None,info,dst,image=image)
            verdict=inspection.wait_result(key, timeout=200)
            assert verdict and verdict['status'] in ('pass','fail')
            cv2.imencode('.png',image,[cv2.IMWRITE_PNG_COMPRESSION,1])[1].tofile(dst/'unwrapped.png')
            (dst/'geometry.json').write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
            diffs=[hit['position_diff_pct'] for hit in verdict.get('findings',[]) if 'position_diff_pct' in hit]
            rec=dict(id=key,phase=result.phase_calibration_id,cut=result.panorama_seam.cut_x,
                     status=verdict['status'],reason=verdict['reason_code'],holes=verdict.get('hole_count'),
                     peak_pct=max(diffs,default=None),elapsed_ms=round(result.elapsed_ms,2))
            print(key[14:],rec['phase'],rec['holes'],rec['status'],rec['reason'],rec['peak_pct'],flush=True)
            summary.append(rec)
    (out/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf8')
    repeated=[r for r in summary if r['id'][14:] in final_six]
    assert len(repeated)==6 and all(r['status']=='pass' and r['holes']==6 for r in repeated), 'repeatability regression'


if __name__=='__main__':
    main()
