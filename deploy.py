# -*- coding: utf-8 -*-
"""Offline Windows launcher for the steel inspection workstation."""
from __future__ import annotations
import argparse
import ctypes
import functools
import hashlib
import http.client
import http.server
import json
import msvcrt
import os
from pathlib import Path
import socket
import tempfile
import shutil
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parent
APP = ROOT / 'app'
LOG = ROOT / 'logs'
DRIVERS = ROOT / 'drivers'
MODELS = APP / 'models' / 'pipe_hole_yolo_world_seg_m_v1' / 'ONNX_TensorRT_FP16'
SELF = Path(__file__).resolve()
LOCAL = '127.0.0.1'
# Preserve the two image processing versions used for capture and inference.
if sys.argv[1:2] != ['--worker']:
    sys.path.insert(0, str(ROOT / 'runtime' / 'capture'))
sys.path.insert(0, str(APP))
os.chdir(APP)
for stream in (sys.stdout, sys.stderr):
    if stream and hasattr(stream, 'reconfigure'):
        stream.reconfigure(encoding='utf8', errors='replace', line_buffering=True)


def worker(backend, portfile):
    """Use an independent process for native libraries, including incompatible GPU drivers."""
    os.environ['PIPE_INFERENCE_BACKENDS'] = backend
    os.environ['PIPE_INFERENCE_MODEL_DIR'] = str(MODELS)
    os.environ['PIPE_INFERENCE_CACHE_DIR'] = str(LOG / 'trt_runtime_cache')
    import logging
    logging.basicConfig(level=logging.INFO)
    import uvicorn
    from inference_service.app import app

    class WorkerServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            # Publish only after lifespan and listen(), avoiding Windows TCP retries during JIT.
            if self.started:
                portfile.write_text(str(sockets[0].getsockname()[1]), encoding='ascii')

    srv = WorkerServer(uvicorn.Config(app, host=LOCAL, port=0, workers=1,
                         access_log=False, log_level='info', loop='asyncio', http='h11'))

    def watch_parent():
        # Only the launcher holds the other end. Closing the window also signals EOF.
        try:
            sys.stdin.buffer.read(1)
        finally:
            srv.should_exit = True
            time.sleep(12)
            os._exit(0)

    threading.Thread(target=watch_parent, daemon=True).start()
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind((LOCAL, 8766))
        except OSError:
            sock.bind((LOCAL, 0))
        srv.run(sockets=[sock])


def query(port, path='/health'):
    # A direct loopback connection also works on hosts with a corporate HTTP proxy.
    conn = http.client.HTTPConnection(LOCAL, port, timeout=0.8)
    try:
        conn.request('GET', path)
        resp = conn.getresponse()
        return json.loads(resp.read(65536))
    finally:
        conn.close()


def check_files(full=False):
    started = time.monotonic()
    manifest = json.loads((ROOT / 'files.json').read_text('utf-8'))
    for name, sha in manifest.items():
        # Keep routine starts fast on machines with large models on HDDs.
        if not full and name.startswith('runtime/'):
            continue
        path = ROOT / name
        if not path.is_file():
            raise RuntimeError(f'缺少文件 {name}，请完整解压部署包。')
        with path.open('rb') as f:
            if hashlib.file_digest(f, 'sha256').hexdigest() != sha:
                raise RuntimeError(f'文件与发布版本不一致，请检查或重新解压 {name}')
    for config in ('settings.json', 'inspection_settings.json', 'voice_settings.json'):
        json.loads((APP / config).read_text(encoding='utf-8-sig'))
    cfg = json.loads((APP/'inspection_settings.json').read_text('utf-8-sig'))
    for t in cfg['templates']:
        if t.get('surface_image') and not (APP/'inspection_settings_images'/(t['id']+'.png')).is_file():
            raise RuntimeError('模板图片缺失，请恢复模板图片目录。')
    print(f'[检查] 发布文件及设置可读，已找到 {len(cfg["templates"])} 个样管模板和 1 个内置调试模板，耗时 {time.monotonic()-started:.1f} 秒。')


def install(filename):
    path = DRIVERS / filename
    print(f'[安装] 即将打开 {filename} 官方安装向导，请按提示确认。')
    env = dict(os.environ, STEEL_INSTALLER=str(path))
    ps = Path(os.environ['SystemRoot'])/'System32/WindowsPowerShell/v1.0/powershell.exe'
    prog = ("$ErrorActionPreference='Stop'; "
            "$p=Start-Process -FilePath $env:STEEL_INSTALLER -Wait -PassThru -Verb RunAs; "
            "exit $p.ExitCode")
    result = subprocess.run([str(ps), '-NoProfile', '-Command', prog], env=env, check=False)
    if result.returncode in (3010, 1641):
        raise RuntimeError('安装程序要求重启。重启 Windows 后请重新双击启动脚本。')
    if result.returncode:
        print(f'[提示] 安装程序返回 {result.returncode}，正在重新检查环境。')


def prerequisites(allow_install):
    def vc_ready():
        try:
            for dll in ('msvcp140.dll','msvcp140_1.dll','msvcp140_atomic_wait.dll'):
                ctypes.WinDLL(dll)
            return True
        except OSError:
            return False
    if not vc_ready() and allow_install:
        install('VC_redist.x64.exe')
    if not vc_ready():
        raise RuntimeError('缺少 Microsoft VC++ x64 运行库，请安装 drivers 目录中的 VC_redist.x64.exe。')
    from hikrobot_camera import _candidate_runtime_paths
    def mvs_ready():
        return any((path/'MvCameraControl.dll').is_file() for path in _candidate_runtime_paths())
    if not mvs_ready() and allow_install:
        install('MVS_SDK_4.9.0.3.exe')
    if not mvs_ready():
        print('[注意] 未检测到海康 MVS 运行库。当前仅可离线使用，请安装 drivers 中的海康 SDK。')


def has_cuda_device():
    try:
        cuda = ctypes.WinDLL('nvcuda.dll')
        count = ctypes.c_int(0)
        return cuda.cuInit(0) == 0 and cuda.cuDeviceGetCount(ctypes.byref(count)) == 0 and count.value > 0
    except (OSError, AttributeError):
        return False


@contextmanager
def worker_executable(backend):
    # TensorRT-RTX 1.7 can fail in Myelin on a non-ASCII process image path.
    # Only the interpreter bootstrap needs a short path. Keep all data in place.
    runtime = ROOT / 'runtime'
    if backend != 'tensorrt' or (str(runtime).isascii() and ' ' not in str(runtime)):
        yield sys.executable
        return
    with tempfile.TemporaryDirectory(prefix='steel-rtx-') as scratch:
        buf = ctypes.create_unicode_buffer(32768)
        n = ctypes.windll.kernel32.GetShortPathNameW(scratch, buf, len(buf))
        stage = Path(buf.value if 0 < n < len(buf) else scratch)
        if not str(stage).isascii():
            print('[提示] 临时目录含非英文字符。如 GPU 启动失败，请将安装包解压至纯英文短路径。')
        for name in ('python.exe', 'python311.dll', 'python3.dll', 'vcruntime140.dll', 'vcruntime140_1.dll'):
            shutil.copyfile(runtime/name,stage/name)
        roots = [runtime/'DLLs',runtime/'Lib',runtime,runtime/'Lib/site-packages']
        (stage/'python311._pth').write_text('\n'.join(map(str, roots))+'\nimport site\n',encoding='utf8')
        yield str(stage/'python.exe')


@contextmanager
def inference(backend, executable):
    started = time.monotonic()
    portfile = LOG / f'port-{os.getpid()}.txt'
    portfile.unlink(missing_ok=True)
    log = LOG / ('inference-'+backend+'.log')
    proc = None
    try:
        with log.open('w', encoding='utf-8') as stream:
            proc = subprocess.Popen([executable,'-I','-B','-u','-X','utf8',str(SELF),
                                     '--worker',backend,str(portfile)],cwd=APP,stdin=subprocess.PIPE,
                                    stdout=stream,stderr=subprocess.STDOUT,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
        deadline = time.monotonic()+300
        remaining_msg = time.monotonic()+15
        while time.monotonic()<deadline:
            if proc.poll() is not None:
                raise RuntimeError(f'{backend} 进程提前退出，详情见 {log}')
            try:
                port = int(portfile.read_text('ascii'))
                health = query(port)
            except (OSError, ValueError, http.client.HTTPException):
                if time.monotonic()>=remaining_msg:
                    hint = '首次编译或缓存重建需要较长时间，请勿关闭窗口。' if backend == 'tensorrt' else ''
                    print(f'[推理] 正在加载 {backend}，已等待 {time.monotonic()-started:.0f} 秒。{hint}')
                    remaining_msg += 15
                time.sleep(.1)
                continue
            info = health.get('backends',{}).get(backend,{})
            if not info.get('available'):
                raise RuntimeError(str(info.get('detail') or '孔洞模型不可用'))
            surface = info.get('surface_defects') or {}
            if not (surface.get('paint') and surface.get('detail')):
                raise RuntimeError(f'表面模型加载不完整，详情见 {log}')
            dev = f'（{info["device"]}）' if info.get('device') else ''
            print(f'[推理] {backend}{dev} 已就绪，孔洞、细节和白漆模型均加载成功，耗时 {time.monotonic()-started:.1f} 秒。')
            yield port, proc
            return
        raise RuntimeError(f'{backend} 模型加载超时，详情见 {log}')
    finally:
        if proc is not None:
            proc.stdin.close()
            try:
                proc.wait(8)
            except subprocess.TimeoutExpired:
                proc.terminate()
                proc.wait(5)
        portfile.unlink(missing_ok=True)


def run_console(args, backend, port, proc):
    os.environ['PIPE_INFERENCE_URL'] = f'http://{LOCAL}:{port}'
    import server
    service = server.SERVICE
    ctrl = server.INSPECTION
    try:
        if not service.unwrap_bridge:
            raise RuntimeError(service.unwrap_bridge_error)
        if ctrl.state()['error']:
            raise RuntimeError(ctrl.state()['error'])
        # Match this session to the worker that actually passed all probes.
        ctrl._backend = backend
        if service.sdk_ready:
            online = [cam.name for cam in service.cameras if cam.serial in service.devices]
            print(f'[海康] SDK 就绪，已找到 {len(online)}/4 台指定相机。')
            if len(online)<4:
                print('[提醒] 四台指定相机尚未全部在线，请核对供电、网段和序列号后刷新。')
        else:
            print('[注意] 海康 SDK 初始化失败，当前只能离线使用。',service.sdk_error)
        dest = service.output_dir(create=True)
        from tempfile import NamedTemporaryFile
        with NamedTemporaryFile(dir=dest, prefix='.write-probe-'):
            pass
        print(f'[保存] 已检查目录写入权限 {dest}')
        if args.check_only:
            if ctrl.state()['active_template']:
                warning = ctrl.check_inference_ready()
                if warning:
                    raise RuntimeError(warning)
                t = ctrl._templates[ctrl._active]
                if t.get('surface_image'):
                    png = ctrl._template_image_path(t['id']).read_bytes()
                    result = ctrl._segment(png, dict(t,panorama_seam={'cut_x':t.get('cut_x',0)}),backend)
                    print(f'[自检] 模板 {t["name"]} 的整图推理已完成，检测到 {len(result["holes"])} 个孔。')
                    if not result['holes']:
                        raise RuntimeError('模板推理没有检出孔，需检查部署文件和模板。')
            print('[完成] 离线自检结束。现场触发及实际生产速度需另行验证。')
            return
        www = server.find_available_port(8765)
        handler = functools.partial(server.CaptureHandler, directory=str(APP))
        with http.server.ThreadingHTTPServer((LOCAL,www),handler) as web:
            web.timeout = 1.0
            (LOG/'web.port').write_text(str(www),encoding='ascii')
            address = f'http://{LOCAL}:{www}/'
            print(f'[控制台] {address}')
            print('请保持窗口打开。退出前先停止采集并等待保存完成，然后在本窗口按 Ctrl+C。')
            if not args.no_browser:
                webbrowser.open(address)
            reported = False
            while True:
                web.handle_request()
                if not reported and proc.poll() is not None:
                    print('[警告] 推理进程已退出。请暂停送管，检查 logs 并重启程序。')
                    reported = True
    finally:
        server.shutdown_service()


def main():
    parser = argparse.ArgumentParser()
    for flag in ('cpu','no-browser','check-only','no-install'):
        parser.add_argument('--'+flag,action='store_true')
    args=parser.parse_args()
    LOG.mkdir(exist_ok=True)
    with (LOG/'run.lock').open('a+b') as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            try:
                port=int((LOG/'web.port').read_text('ascii'))
                health = query(port, '/api/health')
                if not health['ok']:
                    raise ValueError()
                if health.get('console_api') != 2:
                    raise RuntimeError('旧版控制台仍在运行。请停止检测和采集，等待保存完成，'
                                       '在原启动窗口按 Ctrl+C 退出，然后重新运行「一键部署启动.bat」。'
                                       '只关闭网页不会更新服务。')
                print(f'该目录的控制台已启动 http://{LOCAL}:{port}/')
                if not args.no_browser and not args.check_only:
                    webbrowser.open(f'http://{LOCAL}:{port}/')
            except (OSError,ValueError,KeyError,http.client.HTTPException):
                print('该目录的程序正在启动或退出，请稍候。')
            return
        (LOG/'web.port').unlink(missing_ok=True)
        check_files(args.check_only)
        prerequisites(not (args.no_install or args.check_only))
        prefer_rtx = not args.cpu and has_cuda_device()
        for backend in (('tensorrt','cpu') if prefer_rtx else ('cpu',)):
            if backend == 'cpu':
                print('[重要] 使用 CPU 模式，速度可能较慢。请实测单根处理时间后再连续送管。')
            print(f'[启动] 正在检测 {backend} 后端。')
            running=False
            try:
                with worker_executable(backend) as exe, inference(backend,exe) as (port,proc):
                    running=True
                    run_console(args,backend,port,proc)
                    return
            except (OSError,RuntimeError) as error:
                if backend!='tensorrt' or running:
                    raise
                print('[提醒] TensorRT 无法启动，将改用 CPU。',error)
            finally:
                (LOG/'web.port').unlink(missing_ok=True)


if __name__=='__main__':
    if len(sys.argv)==4 and sys.argv[1]=='--worker':
        worker(sys.argv[2],Path(sys.argv[3]))
    else:
        try:
            main()
        except KeyboardInterrupt:
            print('控制台已停止。')
        except Exception as exc:
            print('[启动失败]',exc)
            try:
                (LOG/'startup-error.log').write_text(traceback.format_exc(),encoding='utf8')
                print('详情请查看 logs\\startup-error.log')
            except OSError:
                print('请检查部署目录写入权限及磁盘空间。')
            sys.exit(1)
