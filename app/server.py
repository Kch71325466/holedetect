# -*- coding: utf-8 -*-
"""Local web service for the Hikrobot four-camera acquisition console."""

from __future__ import annotations

import argparse
import atexit
import functools
import http.server
import json
import os
import platform
import socket
import threading
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from admin_access import AdminAccess, IDLE_SECONDS
from hikrobot_camera import HikRobotService
from pipe_inspection import DEBUG_TEMPLATE_ID, PipeInspection, PipelineCoordinator, _normalize_archived_result
from voice_announcer import VoiceAnnouncer

try:
    import cv2 as _cv2
    _cv2.setNumThreads(2)
except Exception:
    pass

ROOT = Path(__file__).resolve().parent
ADMIN = AdminAccess()
CONSOLE_API = 2  # Checked before the launcher reuses an already-running console.
WEB_ASSETS = {
    "/", "/index.html", "/daily.html", "/inspection.html",
    "/app.js", "/pipe_inspection_ui.js", "/daily_stats_ui.js", "/round_calibration_ui.js", "/round_calibration.css",
    "/styles.css", "/inspection.css", "/daily_stats.css",
}
SERVICE = HikRobotService()
INSPECTION = PipeInspection(ROOT / "inspection_settings.json")
VOICE = VoiceAnnouncer(ROOT / "voice_settings.json")
COORDINATOR = PipelineCoordinator(INSPECTION, SERVICE)


def _on_inspection_result_ready(result: dict) -> None:
    VOICE.announce_result(result)
    COORDINATOR.on_result_ready(result)


INSPECTION.on_result_ready = _on_inspection_result_ready
SERVICE.on_panorama_ready = COORDINATOR.on_panorama_ready
SERVICE.on_capture_saved = COORDINATOR.on_capture_saved
SERVICE.on_pipe_leaving = INSPECTION.prewarm


def find_available_port(preferred: int, attempts: int = 20) -> int:
    for port in range(preferred, preferred + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    raise OSError(f"端口 {preferred}-{preferred + attempts - 1} 均被占用")


def _operator_write_allowed(path: str, body: dict) -> bool:
    # Config is shared with the admin backend selector: allow only one production
    # operation per request. PipeInspection.configure validates each tolerance.
    if path == "/api/inspection/config":
        if set(body) == {"tolerances"}:
            return isinstance(body["tolerances"], dict) and bool(body["tolerances"])
        template = body.get("active_template")
        return (set(body) == {"active_template"} and isinstance(template, str)
                and template not in ("", DEBUG_TEMPLATE_ID))
    return path in {
        "/api/inspection/enabled", "/api/inspection/templates",
        "/api/inspection/sample-capture/start", "/api/inspection/sample-capture/stop",
    }


class CaptureHandler(http.server.SimpleHTTPRequestHandler):
    server_version = "HikrobotCapture/1.0"

    def handle(self) -> None:
        try:
            super().handle()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            # Navigating away cancels long polls and in-flight image transfers.
            self.close_connection = True

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store, max-age=0")
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, fmt: str, *args) -> None:
        print("[HTTP] " + fmt % args)

    def send_json(self, data: object, status: int = 200) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True

    def send_error_json(self, message: str, status: int = 500) -> None:
        self.send_json({"ok": False, "error": message}, status=status)

    def read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        try:
            value = json.loads(raw.decode("utf-8"))
            return value if isinstance(value, dict) else {}
        except Exception:
            raise ValueError("请求 JSON 格式错误")

    def send_head(self):
        # SimpleHTTPRequestHandler otherwise exposes configs, source and archives (including HEAD).
        if self.path.split("?", 1)[0] not in WEB_ASSETS:
            self.send_error(404)
            return None
        return super().send_head()

    def _is_admin(self) -> bool:
        return ADMIN.authorized(self.headers.get("X-Admin-Token", ""),
                                active=self.headers.get("X-Admin-Active") == "1")

    def send_inspection_state(self, state: dict, admin: bool, **extra) -> None:
        if not admin:
            state = {key: state[key] for key in (
                "enabled", "recording", "active_template", "templates", "round_profiles", "tolerances", "error",
            )}
        self.send_json({"ok": True, "state": state, "mode": SERVICE.mode,
                        "sample_capture": COORDINATOR.sample_capture_state(), **extra})

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        admin = self._is_admin()
        if not admin and (self.headers.get("X-Admin-Token") or
                          path in ("/api/camera-mapping", "/api/inspection/storage", "/api/audio/settings") or
                          path.startswith(("/api/preview/", "/api/camera-xml/"))):
            self.send_error_json("请重新登录管理员调试", status=401)
            return
        if path == "/api/state":
            state = SERVICE.get_state()
            if not admin:
                # The line needs the result feed, not camera configs, device identities or logs.
                state = {key: state[key] for key in (
                    "mode", "sdk_ready", "line0_armed", "line0_capturing", "pipe_count", "latest_unwrapped",
                    "save_pipe_id", "save_phase", "output_path", "cameras",
                )}
                state["cameras"] = [{"status": cam["status"]} for cam in state["cameras"]]
                state["admin_configured"] = ADMIN.path.is_file()
            self.send_json({"ok": True, "console_api": CONSOLE_API, "state": state})
            return
        if path == "/api/camera-mapping":
            query = parse_qs(parsed.query)
            refresh = query.get("refresh", ["0"])[0].lower() in ("1", "true", "yes")
            try:
                mapping = SERVICE.get_camera_mapping(refresh=refresh)
                if not mapping.get("locked"):
                    if INSPECTION.state().get("enabled"):
                        mapping["locked"] = True
                        mapping["lock_reason"] = "流水线检测运行中，请先停止流水线检测后再修改序列号映射"
                    elif COORDINATOR.is_sample_capturing():
                        mapping["locked"] = True
                        mapping["lock_reason"] = "正在等待采集模板样管，请先取消采集后再修改序列号映射"
                self.send_json({"ok": True, "mapping": mapping, "state": SERVICE.get_state()})
            except Exception as exc:
                self.send_error_json(str(exc), status=500)
            return
        if path == "/api/inspection":
            self.send_inspection_state(INSPECTION.state(), admin)
            return
        if path == "/api/inspection/storage":
            self.send_json({"ok": True, "storage": INSPECTION.storage_state()})
            return
        if path == "/api/inspection/daily-stats":
            query = parse_qs(parsed.query)
            try:
                payload = INSPECTION.daily_stats(
                    SERVICE.output_dir(create=False),
                    date_str=query.get("date", [""])[0],
                )
                self.send_json({"ok": True, **payload})
            except ValueError as exc:
                self.send_error_json(str(exc), status=400)
            except Exception as exc:
                self.send_error_json(str(exc), status=500)
            return
        if path == "/api/inspection/daily-stats/export":
            query = parse_qs(parsed.query)
            try:
                payload, filename = INSPECTION.export_daily_csv(
                    SERVICE.output_dir(create=False),
                    date_str=query.get("date", [""])[0],
                )
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
            except ValueError as exc:
                self.send_error_json(str(exc), status=400)
            except Exception as exc:
                self.send_error_json(str(exc), status=500)
            return
        if path == "/api/audio/settings":
            query = parse_qs(parsed.query)
            refresh = query.get("refresh", ["0"])[0].lower() in ("1", "true", "yes")
            try:
                self.send_json({"ok": True, "audio": VOICE.state(refresh_devices=refresh)})
            except Exception as exc:
                self.send_error_json(str(exc), status=500)
            return
        if path == "/api/inspection/history":
            query = parse_qs(parsed.query)
            try:
                limit = int(query.get("limit", ["200"])[0])
                offset = int(query.get("offset", ["0"])[0])
                payload = INSPECTION.list_history(
                    SERVICE.output_dir(create=False),
                    status=query.get("status", [""])[0],
                    query=query.get("q", [""])[0],
                    limit=limit,
                    offset=offset,
                )
                self.send_json({"ok": True, **payload})
            except ValueError as exc:
                self.send_error_json(str(exc), status=400)
            except Exception as exc:
                self.send_error_json(str(exc), status=500)
            return
        if path.startswith("/api/inspection/history/"):
            suffix = path[len("/api/inspection/history/"):].strip("/")
            parts = [part for part in suffix.split("/") if part]
            try:
                if len(parts) == 1:
                    folder_name = unquote(parts[0])
                    record = INSPECTION.get_history_detail(SERVICE.output_dir(create=False), folder_name)
                    self.send_json({"ok": True, "record": record})
                    return
                if len(parts) == 2 and parts[1] == "image.png":
                    folder_name = unquote(parts[0])
                    replay_id = parse_qs(parsed.query, keep_blank_values=True).get("replay", [None])[0]
                    payload, meta = INSPECTION.get_history_image(
                        SERVICE.output_dir(create=False), folder_name, replay_id=replay_id,
                    )
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("X-Unwrapped-Width", str(meta.get("width", "")))
                    self.send_header("X-Unwrapped-Height", str(meta.get("height", "")))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_error_json("接口不存在", status=404)
            except ValueError as exc:
                self.send_error_json(str(exc), status=400)
            except FileNotFoundError as exc:
                self.send_error_json(str(exc), status=404)
            except Exception as exc:
                self.send_error_json(str(exc), status=500)
            return
        if path.startswith("/api/inspection/templates/"):
            suffix = path[len("/api/inspection/templates/"):].strip("/")
            parts = [part for part in suffix.split("/") if part]
            try:
                if len(parts) == 1:
                    self.send_json({"ok": True, "template": INSPECTION.get_template(parts[0])})
                    return
                if len(parts) == 2 and parts[1] == "image.png":
                    payload, meta = INSPECTION.get_template_image(parts[0])
                    self.send_response(200)
                    self.send_header("Content-Type", "image/png")
                    self.send_header("Content-Length", str(len(payload)))
                    self.send_header("X-Template-Width", str(meta.get("width", "")))
                    self.send_header("X-Template-Height", str(meta.get("height", "")))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                self.send_error_json("接口不存在", status=404)
            except ValueError as exc:
                self.send_error_json(str(exc), status=404)
            except FileNotFoundError as exc:
                self.send_error_json(str(exc), status=404)
            except Exception as exc:
                self.send_error_json(str(exc), status=500)
            return
        if path == "/api/inspection/result":
            query = parse_qs(parsed.query)
            pipe_id = query.get("pipe", [""])[0]
            timeout = 10 if query.get("wait") == ["1"] else 0
            try:
                result = INSPECTION.wait_result(pipe_id, timeout)
                if result is None and pipe_id:
                    latest = SERVICE.wait_for_unwrapped("", timeout=0)
                    candidates = []
                    if latest and latest["pipe_id"] == pipe_id and latest.get("file"):
                        candidates.append(Path(latest["file"]).with_name("inspection.json"))
                    for insp_path in candidates:
                        try:
                            archived = json.loads(insp_path.read_text(encoding="utf-8"))
                            if isinstance(archived, dict) and archived.get("pipe_id") == pipe_id:
                                result = _normalize_archived_result(archived)
                                break
                        except (OSError, ValueError):
                            pass
                    if result is None:
                        try:
                            folder = INSPECTION.resolve_history_folder(SERVICE.output_dir(create=False), pipe_id)
                            archived = json.loads((folder / "inspection.json").read_text(encoding="utf-8"))
                            if isinstance(archived, dict) and archived.get("pipe_id") == pipe_id:
                                result = _normalize_archived_result(archived)
                        except (OSError, ValueError, FileNotFoundError):
                            pass
                self.send_json({"ok": True, "result": result})
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass
            return
        if path.startswith("/api/camera-xml/"):
            try:
                slot = int(path.split("/")[-1])
                xml = SERVICE.get_gencim_xml(slot)
            except Exception as exc:
                self.send_error_json(str(exc), status=409)
                return
            payload = xml.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/xml; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
            return
        if path == "/api/health":
            state = SERVICE.get_state()
            self.send_json({
                "ok": True,
                "console_api": CONSOLE_API,
                "sdk_ready": state["sdk_ready"],
                "sdk_version": state["sdk_version"],
                "camera_count": len([camera for camera in state["cameras"] if camera["status"] == "online"]),
            })
            return
        if path == "/api/unwrapped/wait":
            after = parse_qs(parsed.query).get("after", [""])[0]
            try:
                self.send_json({"result": SERVICE.wait_for_unwrapped(after)})
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                pass  # The tab closed during the bounded wait.
            return
        if path == "/api/unwrapped/latest.png":
            try:
                expected = parse_qs(parsed.query).get("pipe", [""])[0]
                payload, info = SERVICE.get_latest_unwrapped(expected)
            except Exception as exc:
                self.send_error_json(str(exc), status=404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/png")
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("X-Unwrapped-Width", str(info.get("width", "")))
            self.send_header("X-Unwrapped-Height", str(info.get("height", "")))
            self.end_headers()
            self.wfile.write(payload)
            return
        if path.startswith("/api/preview/") and path.endswith(".bmp"):
            try:
                slot = int(path.split("/")[-1].split(".")[0])
                data, info = SERVICE.get_preview(slot)
            except Exception:
                data, info = None, {}
            if not data:
                self.send_error_json("当前没有可用预览帧", status=404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "image/bmp")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Frame-Width", str(info.get("width", "")))
            self.send_header("X-Frame-Height", str(info.get("height", "")))
            self.send_header("X-Frame-Captured-At", str(info.get("captured_at") or 0))
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            body = self.read_json()
            if path == "/api/admin/login":
                password = body.get("password")
                if not isinstance(password, str) or not password:
                    raise ValueError("请输入管理员密码")
                try:
                    token = ADMIN.login(password)
                except PermissionError as exc:
                    self.send_error_json(str(exc), status=401)
                    return
                self.send_json({"ok": True, "token": token, "idle_seconds": IDLE_SECONDS})
                return
            if path == "/api/admin/logout":
                ADMIN.logout(self.headers.get("X-Admin-Token", ""))
                self.send_json({"ok": True})
                return

            admin = self._is_admin()
            if not admin and not _operator_write_allowed(path, body):
                self.send_error_json("请先登录管理员调试", status=401)
                return
            if path == "/api/audio/settings":
                audio_state = VOICE.configure(
                    enabled=body.get("enabled"),
                    device_id=body.get("device_id"),
                    volume=body.get("volume"),
                    rate=body.get("rate"),
                )
                self.send_json({"ok": True, "audio": audio_state})
                return
            if path == "/api/audio/test":
                announcement = VOICE.test_speak(
                    status=str(body.get("status") or ""),
                    text=str(body.get("text") or ""),
                    device_id=body.get("device_id"),
                    volume=body.get("volume"),
                    rate=body.get("rate"),
                )
                self.send_json({
                    "ok": True,
                    "announcement": announcement,
                    "audio": VOICE.state(refresh_devices=False),
                })
                return
            if path == "/api/inspection/config":
                if COORDINATOR.is_sample_capturing():
                    raise RuntimeError("正在等待采集模板样管，请先取消采集后再修改设置")
                state = INSPECTION.configure(backend=body.get("backend"), tolerances=body.get("tolerances"),
                                             active_template=body.get("active_template"))
                self.send_inspection_state(state, admin)
                return
            if path == "/api/inspection/storage":
                storage = INSPECTION.configure_storage(
                    enabled=body.get("enabled"),
                    mode=body.get("mode"),
                    group_by_date=body.get("group_by_date"),
                    group_by_template=body.get("group_by_template"),
                )
                self.send_json({
                    "ok": True,
                    "storage": storage,
                })
                return
            if path == "/api/inspection/enabled":
                enabled = body.get("enabled")
                warning = INSPECTION.check_inference_ready() if enabled is True else ""
                state = COORDINATOR.set_enabled(enabled, allow_debug=admin)
                self.send_inspection_state(state, admin, warning=warning)
                return
            if path in ("/api/inspection/sample-capture/start", "/api/inspection/sample-capture/stop"):
                if path.endswith("/start"):
                    COORDINATOR.start_sample_capture()
                else:
                    COORDINATOR.stop_sample_capture()
                self.send_inspection_state(INSPECTION.state(), admin)
                return
            if path == "/api/inspection/round-calibration/preview":
                png, source = COORDINATOR.calibration_preview(body)
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("X-Calibration-Source", source)
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                self.wfile.write(png)
                return
            if path == "/api/inspection/round-calibration":
                calibration = COORDINATOR.calibration_action(body)
                self.send_inspection_state(INSPECTION.state(), admin, calibration=calibration)
                return
            if path == "/api/inspection/templates":
                if COORDINATOR.is_sample_capturing():
                    raise RuntimeError("正在等待采集模板样管，请等待采图完成或先取消采集")
                link = body.get("calibration", "auto")
                options = {} if link == "auto" else {"calibration": link}
                folder_name = body.get("folder_name")
                if isinstance(folder_name, str) and folder_name:
                    state = INSPECTION.record_template_from_history(
                        body.get("name"), SERVICE.output_dir(create=False), folder_name, **options
                    )
                else:
                    pipe_id = body.get("pipe_id")
                    if not isinstance(pipe_id, str) or not pipe_id:
                        raise ValueError("请先采集样管或选择一条历史记录")
                    if link not in ("auto", "off"):
                        png, info = COORDINATOR.calibration_source(pipe_id)
                    else:
                        try:
                            png, info = SERVICE.get_latest_unwrapped(pipe_id)
                        except (RuntimeError, FileNotFoundError) as exc:
                            raise RuntimeError("当前展开图已更新，请重新确认样管") from exc
                    state = INSPECTION.record_template(body.get("name"), png, info, **options)
                COORDINATOR.clear_sample_capture_result()
                self.send_inspection_state(state, admin)
                return
            if path == "/api/inspection/templates/delete":
                if COORDINATOR.is_sample_capturing():
                    raise RuntimeError("正在等待采集模板样管，请先取消采集后再删除模板")
                state = INSPECTION.delete_template(body.get("template_id"))
                self.send_inspection_state(state, admin)
                return
            if path == "/api/inspection/training-samples":
                state = SERVICE.get_state()
                if body.get("output_path") != state["output_path"]:
                    raise RuntimeError("保存目录已更改，请重新选择要审核的采集记录")
                name = body.get("folder_name")
                stamp = body.get("captured_at")
                if not isinstance(stamp, str) or not stamp:
                    raise ValueError("请先选择要审核的采集记录")
                if name == state["save_pipe_id"] and state["save_phase"] != "completed":
                    raise RuntimeError("该批次尚未完成归档，请等待原图保存完成后重试")
                for item in reversed(state["capture_history"]):
                    if item.get("文件夹") == name and item.get("采集时间") == stamp:
                        if item.get("保存状态") != "completed" or item.get("归档失败"):
                            raise RuntimeError("该批次尚未完成归档，请核对采集记录")
                        name = Path(item["文件夹路径"]).name
                        break
                sample = INSPECTION.save_training_sample(
                    Path(state["output_path"]), name, body.get("verdict"), captured_at=stamp,
                )
                self.send_json({"ok": True, **sample})
                return
            if path == "/api/inspection/history/replay":
                if COORDINATOR.is_sample_capturing():
                    raise RuntimeError("请先完成或取消样管采集，再调试历史记录")
                trial = INSPECTION.replay_history(
                    SERVICE.output_dir(create=False), body.get("folder_name"), SERVICE.unwrap_history,
                    captured_at=body.get("captured_at"), unwrap_size=body.get("unwrap_size"),
                    tolerances=body.get("tolerances"),
                )
                self.send_json({"ok": True, "replay": trial})
                return
            if path == "/api/inspection/history/replay/apply":
                if body.get("confirmed") is not True:
                    raise ValueError("请先确认是否覆盖原判定")
                if (COORDINATOR.is_sample_capturing() or SERVICE.mode == "acquisition"
                        or SERVICE.save_phase not in ("idle", "completed", "failed")):
                    raise RuntimeError("请先停止采集并等待归档完成，再覆盖原判定")
                root = SERVICE.output_dir(create=False)
                record, old_folder, info = INSPECTION.apply_history_replay(
                    root, body.get("folder_name"), body.get("replay_id"),
                )
                SERVICE.update_archived_folder(
                    record["pipe_id"], old_folder, root / record["relative_path"], record["category_dir"],
                    revised_unwrapped=info,
                )
                self.send_json({"ok": True, "record": record})
                return
            if path == "/api/inspection/history/open-folder":
                folder_name = body.get("folder_name") or body.get("pipe_id") or ""
                folder = INSPECTION.resolve_history_folder(SERVICE.output_dir(create=False), folder_name)
                if platform.system() == "Windows":
                    os.startfile(str(folder))  # type: ignore[attr-defined]
                else:
                    raise RuntimeError("打开目录仅支持 Windows")
                self.send_json({"ok": True, "path": str(folder)})
                return
            if path == "/api/inspection/history/delete":
                service_state = SERVICE.get_state()
                save_phase = str(service_state.get("save_phase") or "")
                active_save = (
                    str(service_state.get("save_pipe_id") or "")
                    if save_phase not in ("", "idle", "completed", "failed")
                    else ""
                )
                output_dir = SERVICE.output_dir(create=False)
                folder_names = body.get("folder_names")
                if folder_names is not None:
                    outcome = INSPECTION.delete_history_batch(
                        output_dir, folder_names, active_save_pipe_id=active_save
                    )
                    self.send_json({"ok": True, **outcome})
                else:
                    folder_name = body.get("folder_name") or body.get("pipe_id") or ""
                    removed = INSPECTION.delete_history(
                        output_dir, folder_name, active_save_pipe_id=active_save
                    )
                    self.send_json({"ok": True, "deleted": [removed], "failed": []})
                return
            if path == "/api/refresh":
                count = SERVICE.refresh_devices(quiet=False)
                self.send_json({"ok": True, "device_count": count, "state": SERVICE.get_state()})
                return
            if path == "/api/connect":
                self.send_json({"ok": True, "state": SERVICE.connect_all()})
                return
            if path == "/api/connect/one":
                self.send_json({"ok": True, "state": SERVICE.connect_one(int(body.get("slot", -1)))})
                return
            if path == "/api/disconnect":
                COORDINATOR.release_acquisition()
                self.send_json({"ok": True, "state": SERVICE.disconnect_all()})
                return
            if path == "/api/disconnect/one":
                state = SERVICE.disconnect_one(int(body.get("slot", -1)))
                if SERVICE.mode != "acquisition":
                    COORDINATOR.release_acquisition()
                self.send_json({"ok": True, "state": state})
                return
            if path == "/api/preview/start":
                COORDINATOR.release_acquisition()
                self.send_json({"ok": True, "state": SERVICE.start_preview()})
                return
            if path == "/api/preview/stop":
                self.send_json({"ok": True, "state": SERVICE.stop_preview()})
                return
            if path == "/api/acquisition/start":
                if SERVICE.mode != "acquisition":
                    COORDINATOR.release_acquisition()
                self.send_json({"ok": True, "state": SERVICE.start_acquisition()})
                return
            if path == "/api/acquisition/stop":
                COORDINATOR.release_acquisition()
                self.send_json({"ok": True, "state": SERVICE.stop_acquisition()})
                return
            if path == "/api/acquisition/trigger":
                self.send_json({"ok": True, "state": SERVICE.trigger_once()})
                return
            if path == "/api/config":
                self.send_json({"ok": True, "state": SERVICE.apply_config(body)})
                return
            if path == "/api/unwrap-size":
                self.send_json({"ok": True, "state": SERVICE.set_unwrap_size(body.get("width"), body.get("height"))})
                return
            if path == "/api/camera-mapping":
                if INSPECTION.state().get("enabled"):
                    raise RuntimeError("流水线检测运行中，请先停止流水线检测后再修改序列号映射")
                if COORDINATOR.is_sample_capturing():
                    raise RuntimeError("正在等待采集模板样管，请先取消采集后再修改序列号映射")
                result = SERVICE.bind_camera_serials(
                    mapping=body.get("mapping"),
                    angle=body.get("angle"),
                    slot=body.get("slot"),
                    serial=body.get("serial"),
                    allow_offline=body.get("allow_offline", False),
                    refresh=body.get("refresh", True),
                )
                self.send_json({"ok": True, **result})
                return
            if path == "/api/open-output":
                output = SERVICE.open_output_dir()
                self.send_json({"ok": True, "path": output})
                return
            if path == "/api/select-output-dir":
                selected = SERVICE.select_output_dir_dialog()
                self.send_json({"ok": True, "path": selected, "state": SERVICE.get_state()})
                return
            self.send_error_json("接口不存在", status=404)
        except ValueError as exc:
            self.send_error_json(str(exc), status=400)
        except FileNotFoundError as exc:
            self.send_error_json(str(exc), status=404)
        except RuntimeError as exc:
            self.send_error_json(str(exc), status=409)
        except Exception as exc:
            self.send_error_json(str(exc), status=500)


def shutdown_service() -> None:
    try:
        SERVICE.shutdown()
    except Exception:
        pass
    try:
        VOICE.close()
    except Exception:
        pass
    INSPECTION.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="海康四相机图像采集控制台")
    parser.add_argument("--port", type=int, default=8765, help="首选端口，默认 8765")
    parser.add_argument("--no-browser", action="store_true", help="不自动打开浏览器")
    args = parser.parse_args()

    atexit.register(shutdown_service)
    port = find_available_port(args.port)
    handler = functools.partial(CaptureHandler, directory=str(ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    url = f"http://127.0.0.1:{port}"

    print("=" * 68)
    print("四相机钢管图像采集控制台")
    print(f"访问地址: {url}")
    state = SERVICE.get_state()
    print(f"MVS SDK: {'就绪' if state['sdk_ready'] else '不可用'}  {state['sdk_version']}")
    print("关闭此窗口即可停止采集服务")
    print("=" * 68)

    if not args.no_browser:
        threading.Timer(0.45, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
    finally:
        server.server_close()
        shutdown_service()


if __name__ == "__main__":
    main()
