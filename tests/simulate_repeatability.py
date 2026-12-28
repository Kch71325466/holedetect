"""Read-only production replay on the December 28 captures and selected older recordings."""
from pathlib import Path
import argparse,sys,os,random,hashlib,json,time
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from contextlib import ExitStack
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import deploy
import cv2,numpy as np
from pipe_inspection import PipeInspection
from tube_unwrap_bridge import TubeUnwrapBridge


def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def digest(b):return hashlib.sha256(b).hexdigest()
def signature(x):return digest(json.dumps(x,sort_keys=True,separators=(',',':')).encode())
MODES=('repeat1','repeat2','repeat3','light97','light103','shiftL','shiftR','scale995','scale1005')

def frames(folder, mode):
    packets={};finger=hashlib.sha256()
    for i,d in enumerate((0,90,180,270)):
        blob=(folder/f'cam_{d}.png').read_bytes();finger.update(blob)
        a=cv2.imdecode(np.frombuffer(blob,np.uint8),cv2.IMREAD_GRAYSCALE);h,w=a.shape
        if mode.startswith('light'):
            a=cv2.convertScaleAbs(a,alpha=int(mode[5:])/100.)
        elif mode in ('shiftL','shiftR'):
            delta=(5,3,-5,-3)[i]*(1 if mode=='shiftR' else -1)
            a=cv2.warpAffine(a,np.array([[1,0,delta],[0,1,0]],np.float32),(w,h),borderMode=cv2.BORDER_REPLICATE)
        elif mode.startswith('scale'):
            k=int(mode[5:])/1000.
            a=cv2.warpAffine(a,np.array([[1,0,0],[0,k,(1-k)*(h-1)/2]],np.float32),(w,h),flags=cv2.INTER_LINEAR,borderMode=cv2.BORDER_REPLICATE)
        elif not mode.startswith('repeat'):
            raise ValueError(mode)
        packets[i]=SimpleNamespace(data=a.tobytes(),width=w,height=h)
    return packets,finger.hexdigest()

def sample_list():
    site=sorted([p.parent for p in (ROOT/'app/captures').rglob('capture.json') if p.parent.name.startswith('pipe_20261228_')],key=lambda f:f.name)
    assert len(site)==11
    olds=[]
    for f in sorted(Path('D:/钢管拼接/steel/captures').rglob('inspection.json')):
        name=f.parent.name;old=read(f);t=old.get('template_name')
        if not (f.parent/'unwrapped.png').exists() or t not in ('1','2'):continue
        if (name.startswith('pipe_20261129_') and t=='1') or (name.startswith('pipe_20261203_') and t=='2' and old['status']=='pass') or (name.startswith('pipe_20261221_') and name[14:20] in ('192153','192159','192203','192352','192356','192401','192511','192516')):
            olds.append((f.parent,t,old['status']))
    return site,olds

def main():
    ap=argparse.ArgumentParser();ap.add_argument('output',type=Path);ap.add_argument('--suite',choices=['site','old','all'],default='all');ap.add_argument('--modes',nargs='+',choices=MODES,default=list(MODES));ap.add_argument('--ids',nargs='+');ap.add_argument('--save-images',action='store_true');ap.add_argument('--cpu',action='store_true');args=ap.parse_args()
    out=args.output.resolve();out.mkdir(exist_ok=True,parents=True);deploy.LOG=out;log=out/'results.jsonl'
    if log.exists():raise FileExistsError('Use a fresh output directory')
    cv2.setNumThreads(2);backend='cpu' if args.cpu else 'tensorrt';site,olds=sample_list();queue=[];rng=random.Random(1228)
    for mode in args.modes:
        group=[]
        if args.suite!='old':group.extend(('site',p,'1228','',mode) for p in site)
        if args.suite!='site' and mode in ['repeat1','repeat2','light97','light103']:group.extend(('old',p,t,old,mode) for p,t,old in olds)
        rng.shuffle(group);queue.extend(group)
    if args.ids:queue=[g for g in queue if g[1].name[14:20] in args.ids]
    assert queue
    cfg=ROOT/'app/inspection_settings.json';config=read(cfg);expected={t['name']:t for t in config['templates']};print('Tests',len(queue),'old groups',len(olds),flush=True)
    with deploy.worker_executable(backend) as exe,deploy.inference(backend,exe) as (port,proc),ThreadPoolExecutor(3) as pool, ExitStack() as stack:
        url=f'http://127.0.0.1:{port}';os.environ['PIPE_INFERENCE_URL']=url;bridge=TubeUnwrapBridge(localization_executor=pool);state=deploy.query(port);assert state['hole_min_confidence']==.9 and state['body_locator']==backend and bridge.locator=='hybrid'
        ctrls={}
        for name in set(j[2] for j in queue):
            c=stack.enter_context(PipeInspection(cfg,url));c._backend=backend;c._active=expected[name]['id'];assert c._templates[c._active]['name']==name;c.set_enabled(True);ctrls[name]=c
        spec=dict(health=state,tolerances=config['tolerances'],modes=args.modes,shape=[1152,7500],version=digest((ROOT/'files.json').read_bytes()),settings=digest(cfg.read_bytes()),recipe=digest((ROOT/'app/tube_unwrap_recipe.json').read_bytes()),seed=1228,tests=len(queue));assert spec['tolerances']['position_pct']==.5
        (out/'config.json').write_text(json.dumps(spec,ensure_ascii=False,indent=2),encoding='utf-8')
        for seq,(kind,p,template,old,mode) in enumerate(queue,1):
            ctrl=ctrls[template];name=p.name;key=f'sim_{seq:03}_{name}_{mode}';packets,sha=frames(p,mode);start=time.perf_counter();b=bridge.process_packets(packets,output_size=(1152,7500));del packets
            cut=b.panorama_seam.cut_x if b.panorama_seam else 0;info=dict(pipe_id=key,width=1152,height=7500,panorama_seam={'cut_x':cut},phase_calibration_id=b.phase_calibration_id,body_localization=b.body_localization,failure_reason=b.message if not b.ok else '')
            image=np.ascontiguousarray(b.image) if b.ok else None
            assert ctrl.submit(None,info,None,image=image);r=ctrl.wait_result(key,timeout=200);elapsed=1000*(time.perf_counter()-start);assert r and r['status'] in ('pass','fail') and r['pipe_id']==key and r['template_name']==template
            findings=r.get('findings') or [];errors=[f['position_diff_pct'] for f in findings if 'position_diff_pct' in f];proj=(b.body_localization or {}).get('projection',{})
            rec=dict(seq=seq,group=kind,id=name,template=template,old_status=old,mode=mode,source_hash=sha,panorama_hash=digest(image) if b.ok else None,findings_hash=signature(findings),status=r['status'],reason=r['reason_code'],description=r.get('reason'),holes=r.get('hole_count'),slugs=sum(f['kind']=='slug_retained' for f in findings),peak=max(errors,default=None),angle=(r.get('alignment') or {}).get('rotation_deg'),flipped=(r.get('alignment') or {}).get('flipped'),cut=cut,phase=b.phase_calibration_id,projection=proj.get('applied',False),locator=(b.body_localization or {}).get('mode'),ms=round(elapsed,1),filtered=r.get('filtered_hole_count'),views=(b.body_localization or {}).get('views'),anomalies=[{k:f[k] for k in ('kind','template_index','position_diff_pct','area_diff_pct','shape_iou','center','score') if k in f} for f in findings if f['kind']!='ok'])
            with log.open('a',encoding='utf8') as file:file.write(json.dumps(rec,ensure_ascii=False)+'\n')
            if (kind=='site' and (r['status']!='pass' or r.get('hole_count')!=6 or max(errors,default=0)>.47)) or (kind=='old' and mode=='repeat1' and old=='pass' and r['status']!='pass') or args.save_images:
                (out/(key+'.json')).write_text(json.dumps(dict(result=r,meta=info),ensure_ascii=False),encoding='utf8')
                if b.ok:cv2.imencode('.png',image,[cv2.IMWRITE_PNG_COMPRESSION,1])[1].tofile(out/(key+'.png'))
            if seq%10==0 or (kind=='site' and r['status']!='pass'):print(seq,name,mode,r['status'],r['reason_code'],rec['peak'],flush=True)
            del image,b
    print('Complete',len(queue),flush=True)
if __name__=='__main__':main()
