"""Offline station checks. Use --full for the 191-case historical replay."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
TESTS = ROOT / 'tests'


def fault_checks():
    # Import the capture OpenCV build in the same order as the deployment.
    sys.path[:0] = [str(ROOT), str(TESTS)]
    import deploy
    from replay_repeatability import load_frames, TubeUnwrapBridge, ThreadPoolExecutor, cv2
    deploy.check_files(full=True)
    cv2.setNumThreads(2)
    source = next((ROOT / 'app/captures').rglob('pipe_20261228_160243_896'))
    original = load_frames(source)
    camera = original[3]
    results = {}
    with ThreadPoolExecutor(3) as pool:
        bridge = TubeUnwrapBridge(localization_executor=pool)
        for kind in ('control', 'missing', 'duplicate', 'swapped', 'flat', 'truncated', 'black', 'white'):
            packets = original.copy()
            if kind == 'missing':
                del packets[3]
            elif kind == 'duplicate':
                packets[3] = packets[0]
            elif kind == 'swapped':
                packets[2], packets[3] = packets[3], packets[2]
            elif kind != 'control':
                raw = bytearray(camera.data)
                width = camera.width
                if kind == 'truncated':
                    del raw[-2400 * width:]
                elif kind == 'flat':
                    raw[:] = bytes([120]) * len(raw)
                else:
                    value = 255 if kind == 'white' else 0
                    raw[5000*width:5256*width] = bytes([value]) * (256 * width)
                packets[3] = SimpleNamespace(data=bytes(raw), width=width, height=len(raw)//width)
            result = bridge.process_packets(packets, output_size=(1152, 7500))
            results[kind] = dict(status=result.status, message=result.message)
            print(' ', kind, result.status, result.message, flush=True)
            if kind == 'control':
                if not result.ok or not result.body_localization['projection']['applied']:
                    raise RuntimeError('正常对照未通过定位')
            elif result.ok or result.image is not None or result.phase_calibration_id:
                raise RuntimeError(f'相机异常未拦截 {kind}')
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--full', action='store_true')
    parser.add_argument('--cpu', action='store_true', help='Use CPU for the 11 station samples')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.full and args.cpu:
        parser.error('全量基线使用 TensorRT，请单独运行 CPU 复测')
    out = (args.output or ROOT/'_fusion_guard'/datetime.now().strftime('check_%Y%m%d_%H%M%S')).resolve()
    out.mkdir(parents=True, exist_ok=False)
    print('输出目录', out, flush=True)
    env = dict(os.environ, PIPE_BODY_LOCATOR='hybrid')
    # A fresh process per replay keeps the two OpenCV builds isolated.
    def run(*command, mode='hybrid'):
        subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', '-u', *command],
                       env=dict(env, PIPE_BODY_LOCATOR=mode), cwd=ROOT, check=True)

    print('检查部署文件和相机故障处理', flush=True)
    os.environ['PIPE_BODY_LOCATOR'] = 'classic'
    faults = fault_checks()
    (out/'faults.json').write_text(json.dumps(faults, ensure_ascii=False, indent=2), encoding='utf8')
    run('-m', 'unittest', 'discover', '-s', TESTS)
    for mode in ('hybrid', 'classic'):
        print('检查定位模式', mode, flush=True)
        folder = out/mode
        flags = ['--cpu'] if args.cpu else []
        run(TESTS/'replay_repeatability.py', folder, '--all', *flags, mode=mode)
        run(TESTS/'check_fusion_replay.py', folder)
        for info in folder.glob('*/geometry.json'):
            body = json.loads(info.read_bytes())['body_localization']
            if body['mode'] != mode:
                raise RuntimeError(f'{info.parent.name} 未使用指定定位模式 {mode}')
    print('检查真实检测链路中的缺孔、多孔和孔位偏移', flush=True)
    run(TESTS/'check_fusion_defects.py', out, 'cpu' if args.cpu else 'tensorrt')
    if args.full:
        run(TESTS/'check_regression.py', out/'full', '--run')
    print('展开与检孔自检通过', out, flush=True)


if __name__ == '__main__':
    main()
