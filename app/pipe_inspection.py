"""Local controller between panorama publication and the segmentation service."""

from __future__ import annotations

import csv
import http.client
import io
import json
import math
import os
import re
import select
import shutil
import socket
import struct
import threading
import time
import uuid
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from tube_unwrap.calibration_draft import (
    MAX_SAMPLES, STATION_PROFILE_PREFIX, CalibrationDraft, compatible, observation, profile_history, read_reference,
)
from tube_unwrap.ring_alignment import AUTO_RING_CALIBRATION_ID, ProjectionReference
from tube_unwrap.round_calibration import RoundHistory, enrolled_references
from unwrap_output import CLIPPED_FACES_ID, OUTLINE_REVIEW_ID, OUTLINE_REVIEW_MESSAGE


DEFAULT_URL = "http://127.0.0.1:8766"
BACKEND_TIMEOUTS = {"cpu": 180, "gpu": 30, "tensorrt": 30}
BACKENDS = frozenset(BACKEND_TIMEOUTS)
DEBUG_TEMPLATE_ID = "builtin-debug"
HISTORY_STATUSES = frozenset({"pass", "fail"})
_DIAGNOSTIC_KINDS = frozenset({"mismatch", "review", "error"})
CLASSIFIED_STORAGE_MODES = frozenset({"status", "status_defect"})
VERDICT_CATEGORY_DIRS = (
    ("pass", "通过"),
    ("fail", "不通过"),
)
_STATUS_TO_CATEGORY_DIR = dict(VERDICT_CATEGORY_DIRS)
TRAINING_DIR = "训练样本"
RAW_CAMERA_FILES = ("cam_0.png", "cam_90.png", "cam_180.png", "cam_270.png")
# Read old category trees in place. New archives use the two verdict directories.
_CATEGORY_DIR_NAMES = frozenset(_STATUS_TO_CATEGORY_DIR.values()) | {"模板未匹配", "待复核", "检测失败"}
_DEFECT_LABELS = (
    ("missing", "漏孔"),
    ("extra", "多孔"),
    ("shifted", "孔位偏移"),
    ("size", "面积异常"),
    ("shape", "形状异常"),
    ("slug_retained", "孔皮未脱落"),
    ("white_paint", "白漆字"),
    ("cut_mark", "切割痕迹"),
    ("scratch", "划痕"),
    ("weld", "焊接"),
)
_DEFECT_SUBDIR_NAMES = frozenset(label for _, label in _DEFECT_LABELS) | frozenset({"多项异常", "其他异常", "孔片未脱落"})
_SURFACE_DEFECT_KEYS = frozenset({"slug_retained", "white_paint", "cut_mark", "scratch", "weld"})
_DATE_DIR_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_WIN_RESERVED_NAMES = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{i}" for i in range(1, 10)}
    | {f"LPT{i}" for i in range(1, 10)}
)
DEFAULT_CLASSIFIED_STORAGE = {
    "enabled": True,
    "mode": "status",
    "group_by_date": True,
    "group_by_template": True,
}


def _round_pct(part: int | float, whole: int | float) -> float | None:
    if not whole:
        return None
    return math.floor((float(part) / float(whole)) * 1000.0 + 0.5) / 10.0


def _is_legacy_mismatch_reason(reason: str) -> bool:
    return (
        "能一致支持同一对齐位置的孔洞不足" in reason
        or "明显少于模板" in reason
    )


def _infer_reason_code(status: str, reason: str) -> str:
    text = reason or ""
    lower = text.lower()
    if status == "pass":
        return "ok"
    if status == "mismatch":
        if "完全吻合" in text or "更匹配模板" in text:
            return "wrong_template"
        return "template_mismatch"
    if status == "fail":
        has_surface = any(tok in text for tok in ("孔片未脱落", "孔皮未脱落", "白漆字", "切割痕迹", "划痕", "焊接"))
        has_hole = "孔洞异常" in text
        if has_surface and has_hole:
            return "hole_and_surface_defect"
        if has_surface:
            return "surface_defect"
        return "hole_defect"
    if status == "review":
        if "相位标定" in text:
            return "phase_calibration_mismatch"
        if "仍在检测" in text:
            return "queue_busy"
        if "检测阈值无效" in text:
            return "invalid_tolerances"
        if "数据无效" in text:
            return "invalid_input"
        if "模板孔洞数量不足" in text:
            return "insufficient_template_holes"
        if "孔洞数量不足" in text:
            return "insufficient_holes"
        if "高置信度孔洞不足" in text:
            return "low_confidence_anchors"
        if "无法确定唯一" in text:
            return "ambiguous_pose"
        if "超出允许范围" in text:
            return "pose_out_of_bounds"
        if "对应关系" in text:
            return "ambiguous_match"
        if "未覆盖预期孔洞" in text:
            return "axial_out_of_range"
        if "疑似异常孔洞的置信度不足" in text:
            return "low_confidence_defect"
        if "未匹配孔洞的置信度不足" in text:
            return "low_confidence_extra"
        if _is_legacy_mismatch_reason(text):
            return "template_mismatch"
        return "review_required"
    if status == "error":
        if "推理模型已变更" in text:
            return "model_changed"
        if "展开图生成失败" in text or "未生成可检测的展开图" in text or "原图不完整" in text:
            return "unwrap_failed"
        if "超时" in text or "timeout" in lower:
            return "inference_timeout"
        if "无法连接推理服务" in text or "connection" in lower or "10053" in text or "离线" in text:
            return "inference_connection"
        return "inspection_error"
    return ""


def _diagnostic_status(result: dict) -> str:
    status = str(result.get("status") or "error")
    if status == "fail" and result.get("failure_kind") in _DIAGNOSTIC_KINDS:
        return result["failure_kind"]
    return status


def _finalize_verdict(result: dict) -> None:
    """Only an explicit positive verdict may release a pipe. Keep diagnostics separate."""
    status = _diagnostic_status(result)
    result["status"] = "pass" if status == "pass" else "fail"
    if status not in HISTORY_STATUSES:
        result["failure_kind"] = status if status in _DIAGNOSTIC_KINDS else "error"
    else:
        result.pop("failure_kind", None)


def build_verdict_guidance(result: dict) -> str:
    """Return a concise operator remediation step for any non-pass verdict."""
    status = _diagnostic_status(result)
    if status not in ("fail", "mismatch", "review", "error"):
        return ""
    reason = str(result.get("reason") or "")
    code = str(result.get("reason_code") or "") or _infer_reason_code(status, reason)
    matched_name = str(result.get("matched_template_name") or "").strip()

    if status == "fail":
        if code == "debug_detections":
            return "调试模式将所有检出物判为非法。请核对图上标记，生产检测前切换到对应的样管模板。"
        findings = result.get("findings") if isinstance(result.get("findings"), list) else []
        counts: dict[str, int] = {}
        valid_keys = {key for key, _ in _DEFECT_LABELS}
        for item in findings:
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or "")
            if kind in valid_keys:
                counts[kind] = counts.get(kind, 0) + 1
        parts = [f"{label} {counts[key]}" for key, label in _DEFECT_LABELS if counts.get(key)]
        has_count_defect = bool(counts.get("missing") or counts.get("extra"))
        has_geom_defect = bool(counts.get("shifted") or counts.get("size") or counts.get("shape"))
        has_hole_defect = has_count_defect or has_geom_defect
        has_slug = bool(counts.get("slug_retained"))
        has_paint = bool(counts.get("white_paint"))
        has_cut = bool(counts.get("cut_mark"))
        has_scratch = bool(counts.get("scratch"))
        has_weld = bool(counts.get("weld"))
        surface_kinds_present = [
            key for key in ("slug_retained", "white_paint", "cut_mark", "scratch", "weld") if counts.get(key)
        ]
        has_surface_defect = bool(surface_kinds_present)
        if parts:
            summary = "、".join(parts)
            if has_surface_defect and not has_hole_defect:
                if surface_kinds_present == ["slug_retained"]:
                    advice = (
                        f"隔离该根钢管并核验未脱落孔位（{summary}），手工敲除残留孔皮后可复检放行；"
                        "若连续出现请排查激光切割功率、焦距或辅助气压。"
                    )
                elif surface_kinds_present == ["white_paint"]:
                    advice = (
                        f"隔离该根钢管并核查表面白漆标记（{summary}），确认是否为不良品/留样标识或待返工管件。"
                    )
                elif surface_kinds_present == ["cut_mark"]:
                    advice = (
                        f"隔离该根钢管并核验表面切割痕迹（{summary}），排查激光误切、未切断或引线残留，"
                        "确认异常后按不合格品处理。"
                    )
                elif surface_kinds_present == ["scratch"]:
                    advice = (
                        f"隔离该根钢管并核验表面划痕区域（{summary}），排查输送滚轮、导轨或装夹刮伤，"
                        "确认伤损深度后按返工或不合格品处理。"
                    )
                elif surface_kinds_present == ["weld"]:
                    advice = (
                        f"隔离该根钢管并核验环向焊接接头（{summary}），确认是否为拼接焊管或异常补焊，"
                        "按不合格品隔离处理。"
                    )
                else:
                    advice = (
                        f"隔离该根钢管并核验表面异常区域（{summary}），排查残留孔皮、白漆标识、激光切痕、表面划痕及焊接接头，"
                        "确认后按返工或不合格品流程处理。"
                    )
            elif has_surface_defect and has_hole_defect:
                advice = (
                    f"隔离该根钢管并对照「模板对比」逐项核验（{summary}），"
                    "同步排查冲孔/激光切割工艺、管表划伤及来料拼接情况，确认后按不合格品处理。"
                )
            elif has_count_defect and not has_geom_defect:
                advice = (
                    f"隔离该根钢管并对照「模板对比」核验异常孔位（{summary}），"
                    "确认是漏冲/多冲还是异物油污遮挡；若连续出现请排查冲孔设备与来料批次。"
                )
            elif has_geom_defect and not has_count_defect:
                advice = (
                    f"隔离该根钢管并核验异常孔位（{summary}），"
                    "检查工装定位、冲头磨损或管材展开形变；若实物确认合格，可酌情复核孔洞公差。"
                )
            else:
                advice = (
                    f"隔离该根钢管并对照「模板对比」逐孔核验（{summary}），"
                    "排查冲孔设备、异物遮挡及来料批次，确认异常后按不合格品处理。"
                )
        else:
            advice = "隔离该根钢管，在「模板对比」视图中人工核验异常位置，确认后按不合格品处理。"
        if matched_name:
            advice += f" 另：当前孔位与已录入模板「{matched_name}」完全吻合，请同步核对是否混料或忘切模板。"
        return advice

    if status == "mismatch":
        mismatch_findings = result.get("findings") or ()
        if any(isinstance(f, dict) and f.get("kind") == "slug_retained" for f in mismatch_findings):
            return "检出孔皮未脱落，且孔位与模板不匹配。请隔离该管，核验伤损和管型，另选合格样管。"
        surface_labels = [
            label
            for key, label in (("weld", "焊接"), ("scratch", "划痕"))
            if any(isinstance(f, dict) and f.get("kind") == key for f in mismatch_findings)
        ]
        if surface_labels:
            return f"检出{'、'.join(surface_labels)}，且孔位与模板不匹配。请隔离该管，核验伤损和管型，另选合格样管。"
        if code == "wrong_template" and matched_name:
            return (
                f"拦停该根钢管并核对是否混料；当前孔位与模板「{matched_name}」完全吻合。"
                f"如已换产，请停止流水线并在右侧切换为模板「{matched_name}」后继续检测。"
            )
        return (
            "拦停该根钢管，确认是否混入其他型号或换产未切换模板；"
            "如为未录入的新管型，请先停止流水线并「录入当前样管」；"
            "若确认属于当前模板，请排查是否大面积漏孔/错位或孔位偏差公差过严。"
        )

    if status == "review":
        review_guides = {
            "clipped_tail": "四路画面未完整拍到管尾。请检查采集结束时机和尾部延时，重新采集整管。",
            "phase_calibration_mismatch": "请停止流水线，使用当前相机相位标定重新采集一根合格样管并录入模板。",
            "round_calibration_mismatch": "请核对管径和所选模板。新规格请先用合格样管录入圆管标定；同规格请检查相机位置与轮廓。",
            "queue_busy": "检测排队繁忙导致该批次跳过自动判定；请人工核验展开图，若频繁出现请拉大送管间隔或改用 GPU / TensorRT 推理。",
            "insufficient_template_holes": "当前模板少于 3 个孔洞无法可靠对齐，请核查样管分割结果并重新录入合格模板。",
            "insufficient_holes": "检出孔洞少于 3 个；请排查是否为空管、严重漏冲、光照/曝光异常导致漏检，或送入了少孔型号钢管。",
            "low_confidence_anchors": "高置信度孔洞不足；请检查钢管表面油污、反光、曝光增益及展开清晰度，并对该管人工复判。",
            "ambiguous_pose": "孔位呈对称或近似重复分布，无法唯一确定方向；请人工对照「模板对比」视图确认掉头方向与各孔状态。",
            "pose_out_of_bounds": "孔位已对齐但转角或轴向偏移超出限位；请检查送管定位/光电触发延时，或在「对齐限位与孔洞公差」中适当放宽限位。",
            "ambiguous_match": "预期孔位附近存在多个候选目标；请点击下方孔洞明细放大查看，排查污渍或重影误检后人工确认。",
            "axial_out_of_range": "展开图未完整覆盖预期孔洞的轴向范围；请检查光电触发头尾延时及采集是否截断，并对该管复检。",
            "low_confidence_defect": "存在低置信度疑似异常孔；请点击下方孔洞明细放大查看，排查阴影、反光或边缘毛刺后人工确认。",
            "low_confidence_extra": "存在低置信度未匹配目标；请点击下方孔洞明细放大查看，确认是油污/反光误检还是真实多孔。",
            "invalid_tolerances": "请展开右侧「对齐限位与孔洞公差」，检查并重新保存合法的公差数值。",
            "invalid_input": "检测输入数据异常，请重新采集该根钢管或重新录入模板；如持续出现请检查推理服务输出。",
        }
        return review_guides.get(code, "请结合「模板对比」视图与孔洞明细人工复核该根钢管，确认无异常后再放行。")

    error_guides = {
        "capture_incomplete": "本批次采集不完整，请核对光电触发、四路取流和丢帧记录后重新送检。",
        "unwrap_failed": "展开图生成失败；请检查报错对应的相机画面、钢管是否跑偏出视野、光源亮度及四路采集完整性，排除后重新送检。",
        "inference_connection": "无法连接推理服务；请确认推理服务容器或进程正在运行且端口可访问，恢复后重新检测。",
        "inference_timeout": "推理请求超时；请检查 GPU/CPU 负载与推理服务状态，必要时重启服务或切换至 TensorRT 后端。",
        "model_changed": "推理模型版本已变更；请停止流水线，重新采集合格样管并录入新模板后再开启检测。",
    }
    return error_guides.get(code, "请查看上方报错详情及运行日志，排查相机采集与推理服务状态后重新检测该根钢管。")


def _normalize_archived_result(data: dict) -> dict:
    """Normalize legacy inspection.json payloads on read without mutating disk files."""
    normalized = dict(data)
    status = _diagnostic_status(normalized)
    reason = str(normalized.get("reason") or "")
    has_code = bool(normalized.get("reason_code"))
    if status == "review" and not has_code and _is_legacy_mismatch_reason(reason):
        status = "mismatch"
        normalized["status"] = status
        normalized["reason_code"] = "template_mismatch"
    elif not has_code and (status in HISTORY_STATUSES or status in _DIAGNOSTIC_KINDS):
        normalized["reason_code"] = _infer_reason_code(status, reason)
    if status in ("fail", "mismatch", "review", "error") and not normalized.get("action"):
        normalized["action"] = build_verdict_guidance(normalized)
    _finalize_verdict(normalized)
    return normalized


def _debug_verdict(detection: dict) -> dict:
    """Show every validated detection, including weak or unaligned ones, without a reference."""
    findings = [dict(hole, kind="extra") for hole in detection["holes"]]
    findings.extend(dict(item, surface_defect=True) for item in detection.get("anomalies") or ())
    return {
        "status": "fail" if findings else "pass",
        "reason_code": "debug_detections" if findings else "debug_clear",
        "reason": f"调试模板检出 {len(findings)} 处非法目标" if findings else "调试模板未检出目标",
        "findings": findings,
        "alignment": None,
    }


def _round_projection(info: dict) -> dict:
    if info.get("phase_calibration_id") != AUTO_RING_CALIBRATION_ID:
        return {}
    localization = info.get("body_localization")
    projection = localization.get("projection") if isinstance(localization, dict) else None
    return projection if isinstance(projection, dict) else {}


def _needs_round_rebuild(info: dict, *, require_round: bool) -> bool:
    phase = info.get("phase_calibration_id")
    if phase == AUTO_RING_CALIBRATION_ID:
        return not _round_projection(info).get("strategy")
    # Old captures may have no phase or just a review image. Only an explicit
    # round calibration may try the raw frames; never trust that old panorama.
    return require_round and phase in (None, "", OUTLINE_REVIEW_ID)


def _round_compatible(template: dict, info: dict) -> bool:
    # auto-ring-v1 describes the coordinate convention, NOT a diameter.
    projection = _round_projection(info)
    if profile_id := template.get("round_profile_id"):
        return projection.get("applied") is True and profile_id in projection.get("history_sources", ())
    if template.get("round_calibration"):
        return (projection.get("applied") is True
                and projection.get("reference") == template["round_calibration"]["id"]
                and template["pipe_id"] in projection.get("history_sources", ()))
    # A size previously rejected by the station can be viewed/enrolled but
    # must not be released under an unverified legacy template.
    return not projection.get("requires_round_template", False)


def _find_matching_template(detection: dict, active_template: dict, other_templates: list[dict], limits: dict) -> dict | None:
    """Pure geometric cross-check against other enrolled templates when active fails or mismatches."""
    if not other_templates:
        return None
    from pipe_alignment import inspect_pipe

    active_phase = active_template.get("phase_calibration_id")
    det_model = detection.get("model_id")
    matches: list[tuple[int, float, dict]] = []
    for candidate in other_templates:
        if candidate.get("id") == active_template.get("id"):
            continue
        if candidate.get("phase_calibration_id") != active_phase:
            continue
        cand_model = candidate.get("model_id")
        if cand_model and det_model and cand_model != det_model:
            continue
        verdict = inspect_pipe(candidate, detection, limits)
        if verdict.get("status") != "pass":
            continue
        align = verdict.get("alignment") or {}
        inliers = int(align.get("inliers") or len(candidate.get("holes") or ()))
        rms = float(align.get("rms_position_pct") if align.get("rms_position_pct") is not None else 999.0)
        matches.append((inliers, rms, candidate))
    if not matches:
        return None
    matches.sort(key=lambda item: (-item[0], item[1]))
    best_inliers, best_rms, best_tpl = matches[0]
    if len(matches) > 1:
        second_inliers, second_rms, _ = matches[1]
        if second_inliers == best_inliers and abs(second_rms - best_rms) <= 0.05:
            return None
    return {
        "id": str(best_tpl["id"]),
        "name": str(best_tpl["name"]),
        "hole_count": len(best_tpl.get("holes") or ()),
        "inliers": best_inliers,
        "rms_position_pct": round(best_rms, 3),
    }
_PIPE_TIMESTAMP_RE = re.compile(r"(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})(?:_(\d{3}))?")
TOLERANCE_LIMITS = {
    "max_rotation_deg": (180, 0, 180),
    "max_axial_pct": (5, 0, 25),
    "position_pct": (1.0, 0.01, 5),
    "size_pct": (35, 0, 100),
    "shape_iou": (0.55, 0, 1),
}


def _tolerances(values):
    if not isinstance(values, dict) or values.keys() - TOLERANCE_LIMITS.keys():
        raise ValueError("检测阈值格式错误")
    result = {}
    for key, (default, low, high) in TOLERANCE_LIMITS.items():
        value = values.get(key, default)
        if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"{key} 必须在 {low} 至 {high} 之间")
        result[key] = float(value)
    return result


def _write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            scratch = Path(handle.name)
            json.dump(value, handle, ensure_ascii=False, allow_nan=False, indent=2)
        scratch.replace(path)
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)


_HTTP_POOL_LOCK = threading.Lock()
_HTTP_CONNS: dict[tuple[str, int], tuple[threading.Lock, list]] = {}
_HTTP_KEEPALIVE_MAX_IDLE = 3.5
_RAW_UNSUPPORTED_URLS: set[str] = set()
_WARMUP_UNSUPPORTED_URLS: set[str] = set()
_MAX_RESPONSE_BYTES = 8 * 1024 * 1024


def _close_conn(conn: http.client.HTTPConnection | None) -> None:
    if conn is not None:
        try:
            conn.close()
        except OSError:
            pass


def _is_connection_stale(conn: http.client.HTTPConnection | None, last_used: float) -> bool:
    if conn is None:
        return True
    if time.monotonic() - last_used >= _HTTP_KEEPALIVE_MAX_IDLE:
        return True
    sock = getattr(conn, "sock", None)
    if sock is not None:
        try:
            readable, _, _ = select.select([sock], [], [], 0.0)
            if readable:
                return True
        except (OSError, ValueError, TypeError):
            return True
    return False


def _http_post_keepalive(url: str, path_with_query: str, body, content_type: str, timeout: float) -> tuple[int, bytes]:
    parsed = urlsplit(url)
    if parsed.scheme != "http" or not parsed.hostname:
        full_url = f"{url.rstrip('/')}{path_with_query}"
        data = bytes(body) if isinstance(body, memoryview) else body
        request = Request(
            full_url,
            data=data,
            headers={"Content-Type": content_type, "Accept": "application/json"},
        )
        try:
            with urlopen(request, timeout=timeout) as response:
                return response.status, response.read(_MAX_RESPONSE_BYTES + 1)
        except HTTPError as exc:
            with exc:
                return exc.code, exc.read(4096)

    host = parsed.hostname
    port = parsed.port or 80
    base_path = parsed.path.rstrip("/")
    target = f"{base_path}{path_with_query}"
    key = (host, port)
    with _HTTP_POOL_LOCK:
        entry = _HTTP_CONNS.get(key)
        if entry is None:
            entry = (threading.Lock(), [None, 0.0])
            _HTTP_CONNS[key] = entry
    lock, slot = entry
    headers = {
        "Content-Type": content_type,
        "Accept": "application/json",
        "Connection": "keep-alive",
    }
    with lock:
        for attempt in range(2):
            conn, last_used = slot[0], slot[1]
            if conn is not None and _is_connection_stale(conn, last_used):
                _close_conn(conn)
                conn = None
                slot[0] = None
                slot[1] = 0.0
            reused = conn is not None
            try:
                if conn is None:
                    conn = http.client.HTTPConnection(host, port, timeout=timeout)
                    conn.connect()
                    if getattr(conn, "sock", None) is not None:
                        try:
                            conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                        except OSError:
                            pass
                    slot[0] = conn
                else:
                    conn.timeout = timeout
                    if getattr(conn, "sock", None) is not None:
                        conn.sock.settimeout(timeout)
                conn.request("POST", target, body=body, headers=headers)
                response = conn.getresponse()
                status = response.status
                raw = response.read(_MAX_RESPONSE_BYTES + 1 if status == 200 else 4096)
                if response.will_close:
                    _close_conn(conn)
                    slot[0] = None
                    slot[1] = 0.0
                else:
                    slot[1] = time.monotonic()
                return status, raw
            except (http.client.HTTPException, ConnectionError):
                _close_conn(conn)
                slot[0] = None
                slot[1] = 0.0
                if reused and attempt == 0:
                    continue
                raise
            except (TimeoutError, OSError):
                _close_conn(conn)
                slot[0] = None
                slot[1] = 0.0
                raise
    raise OSError("HTTP request failed")


def segment_panorama(url, png, backend, cut_x, width, height, *, raw_image=None):
    timeout = BACKEND_TIMEOUTS[backend]
    use_raw = (
        raw_image is not None
        and url not in _RAW_UNSUPPORTED_URLS
        and getattr(raw_image, "ndim", 0) == 2
        and getattr(raw_image, "shape", None) == (height, width)
    )
    try:
        if use_raw:
            import numpy as np

            contig = np.ascontiguousarray(raw_image, dtype=np.uint8)
            query = urlencode({"backend": backend, "cut_x": cut_x, "width": width, "height": height})
            status, raw = _http_post_keepalive(
                url, f"/v1/segment?{query}", memoryview(contig).cast("B"), "application/octet-stream", timeout,
            )
            if status == 415:
                _RAW_UNSUPPORTED_URLS.add(url)
                use_raw = False
        if not use_raw:
            payload_png = png
            if payload_png is None and raw_image is not None:
                from image_codec import encode_mono8_png
                import numpy as np

                contig = np.ascontiguousarray(raw_image, dtype=np.uint8)
                payload_png = encode_mono8_png(width, height, memoryview(contig).cast("B"))
            query = urlencode({"backend": backend, "cut_x": cut_x})
            status, raw = _http_post_keepalive(
                url, f"/v1/segment?{query}", payload_png, "image/png", timeout,
            )
    except TimeoutError as exc:
        raise RuntimeError(f"推理服务在 {timeout} 秒内未返回结果，请检查服务日志") from exc
    except (URLError, OSError, http.client.HTTPException) as exc:
        raise RuntimeError(f"无法连接推理服务 {url}，{exc}") from exc

    if status != 200:
        try:
            error_body = json.loads(raw)
            message = error_body.get("error") or error_body.get("detail")
        except (ValueError, AttributeError):
            message = None
        raise RuntimeError(f"推理服务 HTTP {status}，{message or '请查看推理服务日志'}")

    try:
        if len(raw) > _MAX_RESPONSE_BYTES:
            raise ValueError("响应过大")
        result = json.loads(raw)
        if (result["width"], result["height"], result["backend"]) != (width, height, backend):
            raise ValueError("推理后端或图像尺寸不一致")
        holes = result["holes"]
        if not isinstance(holes, list):
            raise ValueError("掩膜列表格式错误")
        for hole in holes:
            x, y = hole["center"]
            if not (0 <= x < width and 0 <= y < height and 0 < hole["area"] <= width * height
                    and 0 <= hole["score"] <= 1 and hole["contours"]):
                raise ValueError("孔洞坐标或掩膜无效")
        anomalies = result.get("anomalies")
        if anomalies is not None:
            if not isinstance(anomalies, list):
                raise ValueError("表面异常列表格式错误")
            for item in anomalies:
                x, y = item["center"]
                if not (item.get("kind") in _SURFACE_DEFECT_KEYS
                        and 0 <= x < width and 0 <= y < height
                        and 0 < item["area"] <= width * height
                        and 0 <= item["score"] <= 1 and item["contours"]):
                    raise ValueError("表面异常坐标或轮廓无效")
    except (ValueError, KeyError, TypeError, OverflowError) as exc:
        raise RuntimeError(f"推理服务返回无效结果，{exc}") from exc
    return result


def _format_epoch_iso(epoch: float) -> str:
    return datetime.fromtimestamp(epoch).isoformat(timespec="seconds")


def _timestamp_from_name(name: str) -> str:
    match = _PIPE_TIMESTAMP_RE.search(name)
    if not match:
        return ""
    year, month, day, hour, minute, second, ms = match.groups()
    base = f"{year}-{month}-{day}T{hour}:{minute}:{second}"
    return f"{base}.{ms}" if ms else base


def _validate_classified_storage(raw) -> dict:
    if raw is None:
        return dict(DEFAULT_CLASSIFIED_STORAGE)
    if not isinstance(raw, dict):
        raise ValueError("分类存储设置格式错误")
    merged = {**DEFAULT_CLASSIFIED_STORAGE, **raw}
    for key in ("enabled", "group_by_date", "group_by_template"):
        if type(merged[key]) is not bool:
            raise ValueError(f"分类存储选项 {key} 必须为布尔值")
    mode = merged["mode"]
    if not isinstance(mode, str) or mode not in CLASSIFIED_STORAGE_MODES:
        raise ValueError("分类规则无效，请选择按判别结果或按缺陷细类")
    return {
        "enabled": merged["enabled"],
        "mode": mode,
        "group_by_date": merged["group_by_date"],
        "group_by_template": merged["group_by_template"],
    }


def _sanitize_folder_segment(text: str, *, fallback: str = "未命名模板", max_len: int = 60) -> str:
    cleaned = str(text or "").strip()
    cleaned = "".join("_" if (ch in '<>:"/\\|?*' or ord(ch) < 32) else ch for ch in cleaned)
    cleaned = cleaned.strip(" .")
    if not cleaned or cleaned in (".", ".."):
        return fallback
    if cleaned.upper() in _WIN_RESERVED_NAMES:
        cleaned = f"_{cleaned}"
    cleaned = cleaned[:max_len].rstrip(" .")
    return cleaned or fallback


def ensure_training_dirs(archive_root: Path) -> Path:
    """Create the operator review folders on the selected capture disk."""
    root = Path(archive_root).resolve()
    samples = root / TRAINING_DIR
    for directory in (samples, *(samples / label for _, label in VERDICT_CATEGORY_DIRS)):
        if directory.is_symlink() or directory.resolve() != directory:
            raise ValueError(f"训练样本目录不能使用链接：{directory}")
        directory.mkdir(parents=True, exist_ok=True)
    return samples


def training_sample_label(archive_root: Path, folder_name: str) -> str:
    for _, label in VERDICT_CATEGORY_DIRS:
        if (archive_root / TRAINING_DIR / label / folder_name / "review.json").is_file():
            return label
    return ""


def _is_leaf_capture_dir(path: Path) -> bool:
    return (path / "inspection.json").is_file() or (path / "capture.json").is_file()


def _matches_batch_dir(path: Path, require_inspection: bool) -> bool:
    if require_inspection:
        return (path / "inspection.json").is_file()
    return (path / "capture.json").is_file() and (path / "unwrapped.png").is_file()


def _scandir_real_dirs(parent: Path) -> list[Path]:
    result: list[Path] = []
    try:
        with os.scandir(parent) as it:
            for entry in it:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        result.append(Path(entry.path))
                except OSError:
                    continue
    except OSError:
        pass
    return result


def iter_managed_batch_dirs(archive_root: Path, *, require_inspection: bool = True) -> list[Path]:
    """Return flat and verdict-classified batch directories under archive_root without traversing symlinks."""
    root = Path(archive_root)
    if not root.is_dir():
        return []
    found: list[Path] = []

    def walk_status(status_dir: Path, allow_nested_status: bool = False) -> None:
        is_fail_dir = status_dir.name == _STATUS_TO_CATEGORY_DIR["fail"]
        for child in _scandir_real_dirs(status_dir):
            if _matches_batch_dir(child, require_inspection):
                found.append(child)
            elif _is_leaf_capture_dir(child):
                continue
            elif is_fail_dir and child.name in _DEFECT_SUBDIR_NAMES:
                for grandchild in _scandir_real_dirs(child):
                    if _matches_batch_dir(grandchild, require_inspection):
                        found.append(grandchild)
            elif allow_nested_status and child.name in _CATEGORY_DIR_NAMES:
                walk_status(child, allow_nested_status=False)

    def walk_template(tpl_dir: Path) -> None:
        for child in _scandir_real_dirs(tpl_dir):
            if child.name in _CATEGORY_DIR_NAMES and not _is_leaf_capture_dir(child):
                walk_status(child, allow_nested_status=False)

    def walk_date(date_dir: Path) -> None:
        for child in _scandir_real_dirs(date_dir):
            if _is_leaf_capture_dir(child):
                continue
            if child.name in _CATEGORY_DIR_NAMES:
                walk_status(child, allow_nested_status=True)
            else:
                walk_template(child)

    for entry in _scandir_real_dirs(root):
        if entry.name == TRAINING_DIR:
            continue  # Copies are not new production batches, even after the original is deleted.
        if _matches_batch_dir(entry, require_inspection):
            found.append(entry)
        elif _is_leaf_capture_dir(entry):
            continue
        elif entry.name in _CATEGORY_DIR_NAMES:
            walk_status(entry, allow_nested_status=True)
        elif _DATE_DIR_RE.match(entry.name):
            walk_date(entry)
        else:
            walk_template(entry)
    return found


def _has_symlink_component(root: Path, target: Path) -> bool:
    try:
        rel_parts = target.relative_to(root).parts
    except ValueError:
        return True
    cur = Path(root)
    for part in rel_parts:
        cur = cur / part
        if cur.is_symlink():
            return True
    return False


def _relative_category_dir(archive_root: Path, folder: Path) -> str:
    try:
        rel_parent = folder.resolve().parent.relative_to(Path(archive_root).resolve())
    except ValueError:
        return ""
    if rel_parent == Path("."):
        return ""
    return rel_parent.as_posix()


def category_subparts_for_result(result: dict, storage_cfg: dict, *, folder: Path | None = None) -> tuple[str, ...]:
    """Compute relative subdirectory path segments under archive_root for a completed verdict."""
    cfg = _validate_classified_storage(storage_cfg)
    if not cfg["enabled"]:
        return ()
    normalized = _normalize_archived_result(result or {})
    status = str(normalized.get("status") or "error")
    parts: list[str] = []

    if cfg["group_by_date"]:
        date_str = ""
        if folder is not None:
            capture_meta = _read_capture_meta(folder)
            cap_ts = str(capture_meta.get("captured_at") or "").strip()
            if len(cap_ts) >= 10 and cap_ts[4] == "-" and cap_ts[7] == "-":
                date_str = cap_ts[:10]
            if not date_str:
                from_name = _timestamp_from_name(folder.name)
                if len(from_name) >= 10:
                    date_str = from_name[:10]
        if not date_str:
            from_pipe = _timestamp_from_name(str(normalized.get("pipe_id") or ""))
            if len(from_pipe) >= 10:
                date_str = from_pipe[:10]
        if not date_str:
            date_str = datetime.now().strftime("%Y-%m-%d")
        parts.append(date_str)

    if cfg["group_by_template"]:
        tpl_name = str(normalized.get("template_name") or "").strip()
        template_dir = _sanitize_folder_segment(tpl_name, fallback="未命名模板")
        if not parts and template_dir == TRAINING_DIR:
            template_dir = f"模板_{template_dir}"
        parts.append(template_dir)

    status_dir = _STATUS_TO_CATEGORY_DIR[status]
    parts.append(status_dir)

    if cfg["mode"] == "status_defect" and status == "fail":
        defect_label_map = dict(_DEFECT_LABELS)
        findings = normalized.get("findings") if isinstance(normalized.get("findings"), list) else []
        seen_kinds: list[str] = []
        for item in findings:
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind") or "")
            if kind in defect_label_map and kind not in seen_kinds:
                seen_kinds.append(kind)
        if len(seen_kinds) == 1:
            parts.append(defect_label_map[seen_kinds[0]])
        elif len(seen_kinds) > 1:
            parts.append("多项异常")
        else:
            parts.append("其他异常")

    return tuple(parts)


def _resolve_history_dir(archive_root: Path, folder_name: str, *, cached_path: Path | None = None) -> Path:
    if (
        not isinstance(folder_name, str)
        or not folder_name
        or folder_name in (".", "..", TRAINING_DIR)
        or "/" in folder_name
        or "\\" in folder_name
        or "\x00" in folder_name
        or Path(folder_name).name != folder_name
    ):
        raise ValueError("无效的历史记录编号")
    root_raw = Path(archive_root)
    root = root_raw.resolve()

    if cached_path is not None and cached_path.name == folder_name:
        if cached_path.is_dir() and not _has_symlink_component(root_raw, cached_path):
            resolved = cached_path.resolve()
            if resolved != root and resolved.is_relative_to(root) and _is_leaf_capture_dir(resolved):
                return resolved

    direct_raw = root_raw / folder_name
    if direct_raw.is_symlink():
        raise ValueError("不允许访问符号链接目录")
    fallback_direct: Path | None = None
    if direct_raw.is_dir():
        direct = direct_raw.resolve()
        if direct.parent == root:
            if _is_leaf_capture_dir(direct) or (direct / "unwrapped.png").is_file():
                return direct
            fallback_direct = direct

    for candidate in iter_managed_batch_dirs(root_raw, require_inspection=True):
        if candidate.name == folder_name and not _has_symlink_component(root_raw, candidate):
            resolved = candidate.resolve()
            if resolved != root and resolved.is_relative_to(root):
                return resolved

    for candidate in iter_managed_batch_dirs(root_raw, require_inspection=False):
        if candidate.name == folder_name and not _has_symlink_component(root_raw, candidate):
            resolved = candidate.resolve()
            if resolved != root and resolved.is_relative_to(root):
                return resolved

    if fallback_direct is not None:
        return fallback_direct
    raise FileNotFoundError("未找到对应的历史检测记录")


def _read_capture_meta(folder: Path) -> dict:
    capture_path = folder / "capture.json"
    if not capture_path.is_file():
        return {}
    try:
        data = json.loads(capture_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _uninspected_round_sources(root: Path) -> list[dict]:
    """Include sample captures that intentionally have no production verdict."""
    folders = iter_managed_batch_dirs(root, require_inspection=False)
    sources = []
    for folder in sorted(folders, key=lambda f: f.name, reverse=True):
        if folder.name.startswith("incomplete_") or (folder / "inspection.json").is_file():
            continue
        meta = _read_capture_meta(folder)
        if not meta or meta.get("complete") is False or meta.get("failure_reason"):
            continue
        info = meta.get("unwrapped")
        if not isinstance(info, dict) or info.get("phase_calibration_id") not in (
                AUTO_RING_CALIBRATION_ID, None, "", OUTLINE_REVIEW_ID):
            continue
        sources.append({"pipe_id": meta.get("pipe_id") or folder.name, "folder_name": folder.name})
        if len(sources) >= 300:
            break
    return sources


def _png_dimensions(png: bytes) -> tuple[int | None, int | None]:
    if len(png) >= 24 and png[:8] == b"\x89PNG\r\n\x1a\n" and png[12:16] == b"IHDR":
        width, height = struct.unpack(">II", png[16:24])
        if width > 0 and height > 0:
            return int(width), int(height)
    return None, None


def _extract_timestamps(folder: Path, insp_mtime: float, capture_meta: dict) -> tuple[str, str]:
    captured_at = str(capture_meta.get("captured_at") or "").strip()
    if not captured_at:
        captured_at = _timestamp_from_name(folder.name)
    inspected_at = _format_epoch_iso(insp_mtime)
    if not captured_at:
        captured_at = inspected_at
    return captured_at, inspected_at


def _summarize_inspection(folder: Path, data: dict, captured_at: str, inspected_at: str, has_image: bool) -> dict:
    data = _normalize_archived_result(data)
    findings = data.get("findings") if isinstance(data.get("findings"), list) else []
    ok_count = 0
    review_count = 0
    defect_counts: dict[str, int] = {}
    for item in findings:
        if not isinstance(item, dict):
            continue
        kind = str(item.get("kind") or "")
        if kind == "ok":
            ok_count += 1
        elif kind == "review":
            review_count += 1
        elif kind:
            defect_counts[kind] = defect_counts.get(kind, 0) + 1
    defect_count = sum(defect_counts.values())
    alignment = data.get("alignment") if isinstance(data.get("alignment"), dict) else None
    folder_name = folder.name
    pipe_id = str(data.get("pipe_id") or folder_name)
    status = str(data.get("status") or "error")
    hole_count = data.get("hole_count")
    if hole_count is None and findings:
        hole_count = len([
            f for f in findings
            if isinstance(f, dict)
            and f.get("kind") != "missing"
            and f.get("kind") not in _SURFACE_DEFECT_KEYS
            and not (f.get("kind") == "review" and f.get("area") is None)
        ])
    return {
        "folder_name": folder_name,
        "pipe_id": pipe_id,
        "status": status,
        "failure_kind": data.get("failure_kind"),
        "reason_code": str(data.get("reason_code") or ""),
        "template_id": str(data.get("template_id") or ""),
        "template_name": str(data.get("template_name") or ""),
        "matched_template_id": str(data.get("matched_template_id") or ""),
        "matched_template_name": str(data.get("matched_template_name") or ""),
        "backend": str(data.get("backend") or ""),
        "reason": str(data.get("reason") or ""),
        "action": str(data.get("action") or ""),
        "hole_count": hole_count,
        "ok_count": ok_count,
        "review_count": review_count,
        "defect_count": defect_count,
        "defect_counts": defect_counts,
        "width": data.get("width"),
        "height": data.get("height"),
        "inspection_ms": data.get("inspection_ms"),
        "inference_ms": data.get("inference_ms"),
        "after_last_frame_ms": data.get("after_last_frame_ms"),
        "flipped": alignment.get("flipped") if alignment is not None else None,
        "captured_at": captured_at,
        "inspected_at": inspected_at,
        "has_image": has_image,
        "image_url": f"/api/inspection/history/{quote(folder_name, safe='')}/image.png" if has_image else "",
    }


@dataclass(frozen=True)
class _ReplayPreview:
    token: str
    folder: Path
    signature: tuple
    png: bytes
    info: dict
    result: dict
    tolerances: dict


def _replay_signature(folder: Path) -> tuple:
    """Detect a changed/replaced batch between reading the frames and operator confirmation."""
    stamps = []
    for name in ("inspection.json", "capture.json", "unwrapped.png", *RAW_CAMERA_FILES):
        path = folder / name
        if path.is_symlink():
            raise ValueError(f"{name} 不能使用符号链接")
        try:
            stat = path.stat()
        except FileNotFoundError:
            stamps.append(None)
        else:
            stamps.append((stat.st_ino, stat.st_size, stat.st_mtime_ns))
    return tuple(stamps)


class PipeInspection:
    def __init__(self, index: Path, url: str | None = None):
        self.index = index
        self.url = (url or os.environ.get("PIPE_INFERENCE_URL") or DEFAULT_URL).rstrip("/")
        self._condition = threading.Condition()
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pipe-inspection")
        self._surface_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pipe-surface-prep")
        self._prewarm_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="pipe-prewarm")
        self._last_prewarm = 0.0
        self._running = 0
        self._closed = False
        self._recording = False
        self._replaying = False
        self._replay: _ReplayPreview | None = None
        self._results = OrderedDict()
        self._history_lock = threading.Lock()
        self._history_cache: OrderedDict[str, tuple[tuple[int, int, int, bool], dict]] = OrderedDict()
        self._folder_path_index: OrderedDict[str, Path] = OrderedDict()
        self._archive_move_lock = threading.Condition()
        self._archive_readers: set[Path] = set()
        self.on_result_ready = None
        self.unwrap_sample = None
        # This virtual template has no image, fixed dimensions or phase calibration.
        self._templates = {DEBUG_TEMPLATE_ID: {
            "id": DEBUG_TEMPLATE_ID, "name": "默认调试模板", "pipe_id": "",
            "width": None, "height": None, "holes": [],
        }}
        self._round_history: RoundHistory = ()
        self._round_profiles = {}
        self._active = DEBUG_TEMPLATE_ID
        self._backend = "cpu"
        self._limits = _tolerances({})
        self._storage = dict(DEFAULT_CLASSIFIED_STORAGE)
        self._enabled = False
        self._load_error = ""
        try:
            saved = json.loads(index.read_text(encoding="utf-8"))
            templates = {item["id"]: item for item in saved["templates"]}
            active = saved["active_template"]
            backend = saved["backend"]
            limits = _tolerances(saved["tolerances"])
            storage = _validate_classified_storage(saved.get("classified_storage"))
            if (backend not in BACKENDS or DEBUG_TEMPLATE_ID in templates
                    or (active and active != DEBUG_TEMPLATE_ID and active not in templates)):
                raise ValueError("设置内容无效")
            if any(not isinstance(item["name"], str) or not isinstance(item["pipe_id"], str)
                   or not isinstance(item["holes"], list) or not item["holes"]
                   for item in templates.values()):
                raise ValueError("模板内容无效")
            profiles = saved.get("round_profiles", {})
            if not isinstance(profiles, dict) or not all(isinstance(v, dict) for v in profiles.values()):
                raise ValueError("圆管标定库格式无效")
            self._round_history = profile_history(profiles, templates.values()) + enrolled_references(templates.values())
            self._round_profiles = profiles
            self._templates.update(templates)
            self._active = active if templates else DEBUG_TEMPLATE_ID
            self._backend, self._limits = backend, limits
            self._storage = storage
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as exc:
            self._load_error = f"模板文件无法读取，{exc}"

    def close(self):
        with self._condition:
            self._closed = True
            self._enabled = False
            self._condition.notify_all()
        self._executor.shutdown(wait=True)
        self._surface_executor.shutdown(wait=True)
        self._prewarm_executor.shutdown(wait=False)

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        self.close()

    def _storage_state_locked(self) -> dict:
        return {
            **dict(self._storage),
            "categories": [
                {"status": status_key, "label": label, "dir": label}
                for status_key, label in VERDICT_CATEGORY_DIRS
            ],
        }

    def storage_state(self) -> dict:
        with self._condition:
            return self._storage_state_locked()

    def state(self):
        with self._condition:
            return {
                "enabled": self._enabled,
                "recording": self._recording,
                "backend": self._backend,
                "tolerances": dict(self._limits),
                "classified_storage": self._storage_state_locked(),
                "active_template": self._active,
                "round_profiles": [{"id": k, "name": v["name"]} for k, v in self._round_profiles.items()],
                "templates": [
                    {
                        **{key: item[key] for key in ("id", "name", "pipe_id")},
                        "builtin": item["id"] == DEBUG_TEMPLATE_ID,
                        "hole_count": len(item["holes"]),
                        "has_round_calibration": bool(item.get("round_calibration") or item.get("round_profile_id")),
                        "round_profile_id": item.get("round_profile_id"),
                        "width": item.get("width"),
                        "height": item.get("height"),
                        "cut_x": item.get("cut_x", 0),
                        "backend": item.get("backend", ""),
                        "surface_image": bool(item.get("surface_image"))
                        and self._template_image_path(item["id"]).is_file(),
                    }
                    for item in sorted(self._templates.values(), key=lambda t: t["id"] == DEBUG_TEMPLATE_ID)
                ],
                "error": self._load_error,
            }

    def round_references(self) -> RoundHistory:
        # Immutable snapshot. The capture thread never reads settings from disk
        # or waits on the inspection lock while holding the camera's unwrap lock.
        history = self._round_history
        if self._enabled or self._replaying:
            bound = self._templates.get(self._active, {}).get("round_profile_id")
            if bound:
                return tuple(row for row in history if row[0] == bound)
        # The named archive of the optical recipe is not an independent vote.
        return tuple(row for row in history if not row[0].startswith(STATION_PROFILE_PREFIX))

    def calibration_catalog(self):
        with self._condition:
            return [dict(deepcopy(item), templates=[t["name"] for t in self._templates.values()
                                                   if t.get("round_profile_id") == key])
                    for key, item in self._round_profiles.items()]

    def _with_profile(self, profile):
        if any(row["name"] == profile["name"] for row in self._round_profiles.values()):
            raise ValueError("标定名称已存在，请更换名称")
        return {**self._round_profiles, profile["id"]: deepcopy(profile)}

    def change_profile(self, *, create=None, remove=None):
        with self._condition:
            if self._enabled or self.is_busy():
                raise RuntimeError("请先停止检测并等当前任务完成后再修改标定")
            if create is not None:
                profiles = self._with_profile(create)
            else:
                if not isinstance(remove, str) or remove not in self._round_profiles:
                    raise ValueError("所选标定不存在")
                if any(t.get("round_profile_id") == remove for t in self._templates.values()):
                    raise ValueError("仍有模板关联此标定，不能删除")
                profiles = {k: v for k, v in self._round_profiles.items() if k != remove}
            self._save_settings(self._templates, self._active, self._backend, self._limits, profiles=profiles)

    def _save_settings(self, templates, active, backend, limits, storage=None, *, profiles=None):
        if self._load_error:
            raise RuntimeError(self._load_error)
        profiles = self._round_profiles if profiles is None else profiles
        history = profile_history(profiles, templates.values()) + enrolled_references(templates.values())
        next_storage = dict(self._storage if storage is None else storage)
        try:
            _write_json(
                self.index,
                {
                    "templates": [item for tid, item in templates.items() if tid != DEBUG_TEMPLATE_ID],
                    "active_template": active,
                    "backend": backend,
                    "tolerances": limits,
                    "classified_storage": next_storage,
                    "round_profiles": profiles,
                },
            )
        except OSError as exc:
            raise RuntimeError(f"保存模板或检测设置失败，{exc}") from exc
        self._templates, self._active, self._backend, self._limits = templates, active, backend, limits
        self._storage = next_storage
        self._round_profiles, self._round_history = profiles, history

    def configure_storage(
        self,
        *,
        enabled=None,
        mode=None,
        group_by_date=None,
        group_by_template=None,
    ) -> dict:
        with self._condition:
            if self._load_error:
                raise RuntimeError(self._load_error)
            if self._closed:
                raise RuntimeError("检测服务已关闭")
            patch = dict(self._storage)
            if enabled is not None:
                patch["enabled"] = enabled
            if mode is not None:
                patch["mode"] = mode
            if group_by_date is not None:
                patch["group_by_date"] = group_by_date
            if group_by_template is not None:
                patch["group_by_template"] = group_by_template
            next_storage = _validate_classified_storage(patch)
            self._save_settings(self._templates, self._active, self._backend, self._limits, next_storage)
            return self._storage_state_locked()

    def classify_archive_folder(self, archive_root: Path, folder: Path, result: dict, *,
                                reclassify: bool = False) -> tuple[Path, str]:
        """Move a completed pipe archive folder into its verdict category directory under archive_root."""
        with self._condition:
            storage_cfg = dict(self._storage)
        subparts = category_subparts_for_result(result, storage_cfg, folder=folder)
        if not subparts and not reclassify:
            return Path(folder), ""

        root = Path(archive_root)
        src = Path(folder)
        category_rel = "/".join(subparts)
        with self._archive_move_lock:
            if self._archive_readers:
                source = src.resolve()
                self._archive_move_lock.wait_for(lambda: source not in self._archive_readers)
            if not src.is_dir() or src.is_symlink():
                return src, ""
            target_parent = root.joinpath(*subparts)
            if reclassify and (target_parent.resolve() != target_parent or not target_parent.is_relative_to(root)):
                raise ValueError("归档目标目录无效，请检查分类设置")
            target = target_parent / src.name
            if reclassify and target != src and (target.exists() or target.is_symlink()):
                raise RuntimeError("目标分类目录已有同名批次，无法覆盖原判定")
            try:
                if src.resolve() == target.resolve():
                    self._remember_folder_path(target)
                    return target, category_rel
            except OSError:
                pass
            target_parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                index = 2
                while (target_parent / f"{src.name}_{index}").exists():
                    index += 1
                target = target_parent / f"{src.name}_{index}"

            old_insp_key = str(src / "inspection.json")
            last_error: OSError | None = None
            for delay in (0.0, 0.03, 0.06, 0.12, 0.25, 0.5):
                if delay:
                    time.sleep(delay)
                try:
                    src.rename(target)
                    last_error = None
                    break
                except PermissionError as exc:
                    last_error = exc
                except OSError as exc:
                    if getattr(exc, "winerror", None) in (5, 32):
                        last_error = exc
                        continue
                    raise
            if last_error is not None:
                raise last_error

            with self._history_lock:
                self._history_cache.pop(old_insp_key, None)
            self._remember_folder_path(target)
            return target, category_rel

    def _remember_folder_path(self, folder: Path) -> None:
        with self._history_lock:
            self._folder_path_index[folder.name] = folder
            self._folder_path_index.move_to_end(folder.name)
            while len(self._folder_path_index) > 10000:
                self._folder_path_index.popitem(last=False)

    def _resolve_folder(self, archive_root: Path, folder_name: str) -> Path:
        cached = None
        if isinstance(folder_name, str) and folder_name:
            with self._history_lock:
                cached = self._folder_path_index.get(folder_name)
        folder = _resolve_history_dir(archive_root, folder_name, cached_path=cached)
        if _is_leaf_capture_dir(folder):
            self._remember_folder_path(folder)
        return folder

    def configure(self, *, backend=None, tolerances=None, active_template=None):
        with self._condition:
            if self._replaying:
                raise RuntimeError("正在调试历史记录，请完成后再修改设置")
            if self._enabled or self._recording:
                raise RuntimeError("请在流水线停止且模板录入结束后修改设置")
            backend = self._backend if backend is None else backend
            active = self._active if active_template is None else active_template
            if not isinstance(backend, str) or backend not in BACKENDS:
                raise ValueError("请选择 CPU、GPU 或 TensorRT")
            if not isinstance(active, str) or (active and active not in self._templates):
                raise ValueError("所选模板不存在")
            if tolerances is not None and not isinstance(tolerances, dict):
                raise ValueError("检测阈值格式错误")
            limits = self._limits if tolerances is None else _tolerances({**self._limits, **tolerances})
            self._save_settings(self._templates, active, backend, limits)
            return self.state()

    def check_inference_ready(self) -> str:
        """Check the selected backend before the console starts the cameras."""
        with self._condition:
            if not self._active or self._load_error:
                raise RuntimeError(self._load_error or "请先录入并选择模板")
            backend = self._backend
            template = self._templates[self._active]
            if template.get("surface_image") and not self._template_image_path(self._active).is_file():
                raise RuntimeError("模板展开图缺失，请恢复模板图片或重新录入合格样管")
        try:
            with urlopen(f"{self.url}/health", timeout=3) as response:
                data = json.loads(response.read(65536))
        except (OSError, ValueError, http.client.HTTPException) as exc:
            raise RuntimeError(f"无法确认推理服务就绪，请检查服务后重试，{exc}") from exc
        backends = data.get("backends") if isinstance(data, dict) else None
        info = backends.get(backend) if isinstance(backends, dict) else None
        if not isinstance(info, dict) or info.get("available") is not True or data.get("status") != "ok":
            raise RuntimeError(f"推理后端 {backend} 不可用，请检查服务或切换至已就绪的后端")
        surface = info.get("surface_defects")
        if not isinstance(surface, dict) or not (surface.get("detail") and surface.get("paint")):
            return "未确认全部表面缺陷模型就绪，检测可能遗漏表面缺陷，请核对推理服务。"
        return ""

    def set_enabled(self, enabled, *, allow_debug=True):
        if type(enabled) is not bool:
            raise ValueError("流水线开关必须为布尔值")
        with self._condition:
            if enabled and not allow_debug and self._active == DEBUG_TEMPLATE_ID:
                raise RuntimeError("请先选择生产模板，调试模板仅限管理员使用")
            if enabled and self._replaying:
                raise RuntimeError("正在调试历史记录，请完成后再开启流水线检测")
            if enabled and (not self._active or self._load_error or self._recording or self._closed):
                raise RuntimeError(self._load_error or "请先录入并选择模板")
            self._enabled = enabled
            return self.state()

    def _segment(self, png, info, backend, *, raw_image=None):
        if not info.get("width") or not info.get("height"):
            raise ValueError("当前展开图缺少尺寸，请重新采集合格样管")
        seam = info.get("panorama_seam") or {}
        cut_x = int(seam.get("cut_x") or 0) % info["width"]
        if raw_image is not None:
            result = segment_panorama(self.url, png, backend, cut_x, info["width"], info["height"],
                                      raw_image=raw_image)
        else:
            result = segment_panorama(self.url, png, backend, cut_x, info["width"], info["height"])
        return dict(result, cut_x=cut_x, phase_calibration_id=info.get("phase_calibration_id"))

    def _template_image_path(self, template_id):
        return self.index.parent / (self.index.stem + "_images") / (uuid.UUID(template_id).hex + ".png")

    def get_template(self, template_id):
        if not isinstance(template_id, str) or not template_id:
            raise ValueError("请指定要查看的模板")
        with self._condition:
            template = self._templates.get(template_id)
            if template is None:
                raise ValueError("所选模板不存在")
            has_image = bool(template.get("surface_image")) and self._template_image_path(template_id).is_file()
            return {
                "id": template["id"],
                "builtin": template_id == DEBUG_TEMPLATE_ID,
                "name": template["name"],
                "pipe_id": template["pipe_id"],
                "width": template["width"],
                "height": template["height"],
                "cut_x": template.get("cut_x", 0),
                "backend": template.get("backend", ""),
                "hole_count": len(template["holes"]),
                "surface_image": has_image,
                "image_url": f"/api/inspection/templates/{template['id']}/image.png" if has_image else "",
                "holes": [
                    {
                        "index": index + 1,
                        "center": list(hole["center"]),
                        "contours": hole["contours"],
                        "area": hole["area"],
                        "score": hole["score"],
                    }
                    for index, hole in enumerate(template["holes"])
                ],
            }

    def get_template_image(self, template_id):
        if not isinstance(template_id, str) or not template_id:
            raise ValueError("请指定要查看的模板")
        if template_id == DEBUG_TEMPLATE_ID:
            raise FileNotFoundError("调试模板没有样管展开图")
        with self._condition:
            template = self._templates.get(template_id)
            if template is None:
                raise ValueError("所选模板不存在")
            path = self._template_image_path(template_id)
            meta = {"width": template["width"], "height": template["height"], "name": template["name"]}
        if not path.is_file():
            raise FileNotFoundError("该模板未保存展开原图")
        return path.read_bytes(), meta

    def delete_template(self, template_id):
        if not isinstance(template_id, str) or not template_id:
            raise ValueError("请选择要删除的模板")
        if template_id == DEBUG_TEMPLATE_ID:
            raise ValueError("内置调试模板不可删除")
        with self._condition:
            if self._load_error:
                raise RuntimeError(self._load_error)
            if self._enabled or self.is_busy():
                raise RuntimeError("请停止流水线并等待当前检测完成后删除模板")
            if template_id not in self._templates:
                raise ValueError("所选模板不存在")
            remaining = {key: value for key, value in self._templates.items() if key != template_id}
            next_active = self._active
            if next_active == template_id:
                next_active = next((tid for tid in remaining if tid != DEBUG_TEMPLATE_ID), DEBUG_TEMPLATE_ID)
            image_path = self._template_image_path(template_id)
            self._save_settings(remaining, next_active, self._backend, self._limits)
        image_path.unlink(missing_ok=True)
        return self.state()

    def is_busy(self) -> bool:
        with self._condition:
            return bool(self._running or self._recording or self._replaying or self._closed)

    def record_template(self, name, png, info, *, calibration="auto", new_profile=None):
        if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
            raise ValueError("模板名称需要 1 至 60 个字符")
        if not info.get("pipe_id") or info["pipe_id"].startswith("incomplete_"):
            raise ValueError("请先完整采集一根合格样管")
        if info.get("phase_calibration_id") == CLIPPED_FACES_ID:
            raise ValueError("管尾未拍全，不能将局部展开图录入为模板")
        if info.get("phase_calibration_id") == OUTLINE_REVIEW_ID:
            raise ValueError(OUTLINE_REVIEW_MESSAGE)
        with self._condition:
            if self._load_error:
                raise RuntimeError(self._load_error)
            if self._enabled or self.is_busy():
                raise RuntimeError("请停止流水线并等待当前检测完成后录入模板")
            if any(t["name"] == name.strip() for t in self._templates.values()):
                raise ValueError("模板名称已存在")
            profiles = self._round_profiles
            if new_profile is not None:
                profiles = self._with_profile(new_profile)
                calibration = new_profile["id"]
            projection = _round_projection(info)
            if calibration == "off" and projection.get("requires_round_template"):
                raise ValueError("此规格需先确认标定，请关联已有方案或同步录入")
            if calibration not in ("auto", "off"):
                if not isinstance(calibration, str) or calibration not in profiles:
                    raise ValueError("所选标定不存在，请刷新标定列表")
                if not compatible(observation(info), read_reference(profiles[calibration]["reference"])):
                    raise ValueError("当前样管与所选方案的管径或相位不一致，不能关联")
            backend = self._backend
            self._recording = True
        try:
            detection = self._segment(png, info, backend)
            anomalies = detection.get("anomalies") or ()
            if any(a["kind"] == "slug_retained" for a in anomalies):
                raise RuntimeError("样管检出孔皮未脱落，请核验后改用合格样管录入模板")
            if any(a["kind"] == "weld" for a in anomalies):
                raise RuntimeError("样管检出焊接接头，请核验后改用合格样管录入模板")
            if any(a["kind"] == "scratch" for a in anomalies):
                raise RuntimeError("样管检出表面划痕，请核验后改用合格样管录入模板")
            if len(detection["holes"]) < 3:
                raise RuntimeError("对齐模板至少需要 3 个孔洞，请核对样管与分割结果")
            template_id = uuid.uuid4().hex
            template = dict(detection, id=template_id, name=name.strip(), pipe_id=info["pipe_id"], surface_image=True)
            if calibration not in ("auto", "off"):
                template["round_profile_id"] = calibration
            elif calibration == "auto" and projection.get("strategy"):
                if not projection.get("sample"):
                    raise RuntimeError("圆管轮廓或相邻画面重叠不足，不能保存标定，请重新采集合格样管")
                template["round_calibration"] = deepcopy(projection["sample"])
            image_path = self._template_image_path(template_id)
            image_path.parent.mkdir(parents=True, exist_ok=True)
            handle = image_path.open("xb")
            try:
                with handle:
                    handle.write(png)
                with self._condition:
                    self._save_settings({**self._templates, template_id: template}, template_id, backend,
                                        self._limits, profiles=profiles)
                    self._results.pop(template["pipe_id"], None)
            except (OSError, RuntimeError, ValueError, TypeError):
                image_path.unlink(missing_ok=True)
                raise
        finally:
            with self._condition:
                self._recording = False
        return self.state()

    def record_template_from_history(self, name: str, archive_root: Path, folder_name: str, *, calibration="auto") -> dict:
        png, info = self.enrollment_source(archive_root, folder_name, remeasure=calibration != "off",
                                           require_round=calibration not in ("auto", "off"))
        return self.record_template(name, png, info, calibration=calibration)

    def enrollment_source(self, archive_root, folder_name, *, remeasure=True, optics_only=False, require_round=False):
        with self._archive_source(archive_root, folder_name) as folder:
            return self._archive_panorama(folder, self.unwrap_sample if remeasure else None, optics_only, require_round)

    def _archive_panorama(self, folder, unwrap, optics_only, require_round):
        if folder.name.startswith("incomplete_"):
            raise ValueError("该历史记录四路采集不完整，不能录入为模板")
        image_path = folder / "unwrapped.png"
        if not optics_only and not image_path.is_file():
            raise FileNotFoundError("该历史记录未保存展开图，无法录入为模板")
        capture_meta = _read_capture_meta(folder)
        if require_round and (not capture_meta or capture_meta.get("failure_reason")):
            raise ValueError("该批次缺少有效的采集信息或采集失败，请重新采集完整圆管")
        if capture_meta.get("complete") is False:
            raise ValueError("该历史记录四路采集不完整，不能录入为模板或标定")
        insp_meta: dict = {}
        insp_path = folder / "inspection.json"
        if insp_path.is_file():
            try:
                loaded = json.loads(insp_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    insp_meta = loaded
            except (OSError, ValueError):
                pass
        unwrapped_meta = capture_meta.get("unwrapped") if isinstance(capture_meta.get("unwrapped"), dict) else {}
        pipe_id = str(capture_meta.get("pipe_id") or insp_meta.get("pipe_id") or folder.name).strip()
        if not pipe_id or pipe_id.startswith("incomplete_"):
            raise ValueError("该历史记录四路采集不完整，不能录入为模板")
        # A pre-calibration archive has no actual measured widths. Never infer
        # them from camera_bounds (search windows) or use old PNGs with new geometry.
        rebuild = _needs_round_rebuild(unwrapped_meta, require_round=require_round)
        if rebuild and require_round and unwrap is None:
            raise ValueError("无法重新展开旧批次，请检查展开模块")
        if rebuild and unwrap is not None and all((folder / camera).is_file() for camera in RAW_CAMERA_FILES):
            from image_codec import encode_mono8_png
            image, info = unwrap(folder)
            if info.get("phase_calibration_id") != AUTO_RING_CALIBRATION_ID or not _round_projection(info).get("sample"):
                raise ValueError("旧样管原图无法确认圆管标定，请重新采集合格样管")
            # Preview the actual remeasurement, not the unrelated old archived panorama.
            png = encode_mono8_png(info["width"], info["height"], memoryview(image).cast("B"))
            return png, dict(info, pipe_id=pipe_id)
        if rebuild and require_round:
            raise ValueError("旧批次缺少完整的四路原图，无法重算标定，请更换样管")
        if optics_only:
            return None, dict(unwrapped_meta, pipe_id=pipe_id)
        png = image_path.read_bytes()
        width = unwrapped_meta.get("width") or insp_meta.get("width")
        height = unwrapped_meta.get("height") or insp_meta.get("height")
        if not width or not height:
            png_w, png_h = _png_dimensions(png)
            width = width or png_w
            height = height or png_h
        info = {
            "pipe_id": pipe_id,
            "width": int(width) if width else None,
            "height": int(height) if height else None,
            "panorama_seam": unwrapped_meta.get("panorama_seam"),
            "phase_calibration_id": unwrapped_meta.get("phase_calibration_id"),
            "body_localization": unwrapped_meta.get("body_localization"),
        }
        return png, info

    def calibration_archive_image(self, root, folder_name, pipe_id, filename):
        """Read only a known camera or panorama from this exact batch, even without a verdict."""
        if filename not in ("unwrapped.png", *RAW_CAMERA_FILES):
            raise ValueError("未知标定图像")
        with self._archive_source(root, folder_name) as folder:
            if (folder / "capture.json").is_symlink():
                raise ValueError("采集信息不能使用符号链接")
            capture = _read_capture_meta(folder)
            if not capture:
                raise FileNotFoundError("没有可用的采集信息，请等待归档完成后重试")
            if (capture.get("pipe_id") or folder.name) != pipe_id:
                raise ValueError("批次与所选样管不一致，请重新选择")
            path = folder / filename
            if path.is_symlink() or not path.is_file():
                raise FileNotFoundError("本批次没有保存这张图像")
            return path.read_bytes()

    def _prepare_result(self, info, template, *, has_image):
        """Apply the same acquisition and calibration gates to live and replayed panoramas."""
        pipe_id = info["pipe_id"]
        result = {
            "pipe_id": pipe_id, "template_id": template["id"], "template_name": template["name"],
            "backend": self._backend, "status": "pending", "findings": [],
            "width": info.get("width"), "height": info.get("height"),
        }
        phase = info.get("phase_calibration_id")
        if label := _round_projection(info).get("label"):
            result["round_calibration_label"] = label
        if not has_image:
            result.update(
                status="error",
                reason_code="capture_incomplete" if pipe_id.startswith("incomplete_") else "unwrap_failed",
                reason=info.get("failure_reason") or "未生成可检测的展开图",
            )
        elif phase == OUTLINE_REVIEW_ID:
            result.update(status="review", reason_code="unverified_outline", reason=OUTLINE_REVIEW_MESSAGE)
        elif phase == CLIPPED_FACES_ID:
            result.update(status="review", reason_code="clipped_tail",
                          reason="管尾未拍全，已生成四面局部展开图，请重新采集整管。")
        elif template["id"] != DEBUG_TEMPLATE_ID and template.get("phase_calibration_id") != phase:
            result.update(
                status="review",
                reason_code="phase_calibration_mismatch",
                reason="模板与当前展开图的相位标定不同，请使用当前标定重新录入模板",
            )
        elif template["id"] != DEBUG_TEMPLATE_ID and not _round_compatible(template, info):
            result.update(status="review", reason_code="round_calibration_mismatch",
                          reason="当前管径或工位与所选模板的圆管标定不匹配，请核对规格和标定")
        return result

    def submit(self, png, info, archive: Path | None = None, *, image=None, after_encode=None):
        """Called by the capture worker with the unwrapped image (or encoded PNG)."""
        pipe_id = info["pipe_id"]
        with self._condition:
            if not self._enabled or self._closed or pipe_id in self._results:
                return False
            template = self._templates[self._active]
            result = self._prepare_result(info, template, has_image=png is not None or image is not None)
            self._results[pipe_id] = result
            while len(self._results) > 32:
                self._results.popitem(last=False)
            if result["status"] == "pending" and self._running >= 2:
                result.update(
                    status="review",
                    reason_code="queue_busy",
                    reason="上一根钢管仍在检测，当前批次需要复核",
                )
            if result["status"] == "pending":
                self._running += 1
                self._executor.submit(
                    self._inspect, png, info, archive, template, self._limits, dict(result),
                    image=image, after_encode=after_encode,
                )
                return True
            self._finish_verdict(result)
            self._archive_result(archive, result)
            self._condition.notify_all()
            snapshot = dict(result)
        self._notify_result_ready(snapshot)
        return True

    def _notify_result_ready(self, result: dict) -> None:
        callback = self.on_result_ready
        if callback is None:
            return
        try:
            callback(dict(result))
        except Exception:
            pass

    def prewarm(self) -> None:
        """Asynchronously wake the GPU inference container and warm the keep-alive connection."""
        with self._condition:
            if not self._enabled or self._closed or self._backend not in ("tensorrt", "gpu"):
                return
            now = time.monotonic()
            if now - self._last_prewarm < 2.0:
                return
            self._last_prewarm = now
            backend = self._backend
            url = self.url
        if url in _WARMUP_UNSUPPORTED_URLS:
            return
        try:
            self._prewarm_executor.submit(self._run_prewarm, url, backend)
        except RuntimeError:
            pass

    @staticmethod
    def _run_prewarm(url: str, backend: str) -> None:
        try:
            query = urlencode({"backend": backend})
            status, _ = _http_post_keepalive(
                url, f"/v1/warmup?{query}", b"", "application/octet-stream", 2.0,
            )
            if status == 404:
                _WARMUP_UNSUPPORTED_URLS.add(url)
        except Exception:
            pass

    def wait_done(self, pipe_id, timeout=10.0) -> None:
        """Wait until an active inspection finishes (lets heavy raw disk archiving avoid competing with GPU/CPU)."""
        with self._condition:
            self._condition.wait_for(
                lambda: self._closed or pipe_id not in self._results or self._results[pipe_id]["status"] != "pending",
                timeout,
            )

    @staticmethod
    def _archive_result(archive, result):
        if archive is not None:
            try:
                _write_json(archive / "inspection.json", result)
            except (OSError, ValueError, TypeError) as exc:
                result["archive_error"] = str(exc)

    @staticmethod
    def _finish_verdict(result):
        _finalize_verdict(result)
        action = build_verdict_guidance(result)
        if action:
            result["action"] = action
        else:
            result.pop("action", None)

    def _evaluate(self, png, info, template, limits, result, *, image=None, after_encode=None):
        """Compute a verdict without publishing it to the line or the archive."""
        if result["status"] != "pending":
            self._finish_verdict(result)
            return
        started = time.perf_counter()
        prep_future = None
        try:
            from pipe_alignment import inspect_pipe

            surface_enabled = bool(template.get("surface_image"))
            ref_path = self._template_image_path(template["id"]) if surface_enabled else None
            if surface_enabled and info.get("width") and info.get("height"):
                seam = info.get("panorama_seam") or {}
                sample_cut_x = int(seam.get("cut_x") or 0) % info["width"]
                sample_source = image if image is not None else png
                template_cut = int(template.get("cut_x") or 0)

                def _prepare_surfaces():
                    if after_encode is not None:
                        after_encode.wait(timeout=0.35)
                    from pipe_surface import get_reference_surface, prepare_sample_surface

                    st = ref_path.stat()
                    ref_cache_key = (template["id"], st.st_mtime_ns, st.st_size)
                    sample_img, sample_tex = prepare_sample_surface(sample_source, sample_cut_x)
                    # Pre-warm unflipped reference surface concurrently with GPU inference.
                    get_reference_surface(ref_path.read_bytes, template_cut, False, cache_key=ref_cache_key)
                    return ref_path.read_bytes, ref_cache_key, sample_img, sample_tex

                try:
                    prep_future = self._surface_executor.submit(_prepare_surfaces)
                except RuntimeError:
                    prep_future = None

            detection = self._segment(png, info, result["backend"], raw_image=image)
            if template.get("model_id") and detection.get("model_id") != template["model_id"]:
                raise RuntimeError("推理模型已变更，请重新录入模板")
            surface_pngs = None
            surface_context = None
            if surface_enabled:
                if prep_future is not None:
                    surface_context = prep_future.result()
                    prep_future = None
                else:
                    reference = ref_path.read_bytes()
                    sample_source = image if image is not None else png
                    surface_pngs = (reference, sample_source)
            debug = template["id"] == DEBUG_TEMPLATE_ID
            if debug:
                result.update(_debug_verdict(detection))
            else:
                result.update(inspect_pipe(
                    template, detection, limits,
                    surface_pngs=surface_pngs, surface_context=surface_context,
                ))
            if not debug and _diagnostic_status(result) in ("mismatch", "fail"):
                with self._condition:
                    other_templates = [
                        item for tid, item in self._templates.items()
                        if tid not in (template["id"], DEBUG_TEMPLATE_ID) and _round_compatible(item, info)
                    ]
                matched = _find_matching_template(detection, template, other_templates, limits)
                if matched is not None:
                    result["matched_template_id"] = matched["id"]
                    result["matched_template_name"] = matched["name"]
                    if _diagnostic_status(result) == "mismatch":
                        result["reason_code"] = "wrong_template"
                        result["reason"] = (
                            f'与当前模板「{template["name"]}」不匹配，'
                            f'但与已录入模板「{matched["name"]}」完全吻合。'
                        )
                    else:
                        findings = result.get("findings") or []
                        has_extra = any(f.get("kind") == "extra" for f in findings)
                        if has_extra:
                            defect_count = sum(f.get("kind") != "ok" for f in findings)
                            result["failure_kind"] = "mismatch"
                            result["reason_code"] = "wrong_template"
                            result["reason"] = (
                                f'按当前模板「{template["name"]}」存在 {defect_count} 处异常，'
                                f'但与已录入模板「{matched["name"]}」完全吻合。'
                            )
            result["inference_ms"] = detection.get("elapsed_ms")
            result["hole_count"] = len(detection["holes"])
            if "hole_min_confidence" in detection:
                result["hole_min_confidence"] = detection["hole_min_confidence"]
                result["filtered_hole_count"] = detection.get("filtered_hole_count", 0)
        except Exception as exc:
            err_reason = str(exc)
            result.update(
                status="error",
                reason_code=_infer_reason_code("error", err_reason),
                reason=err_reason,
                findings=[],
            )
        finally:
            if prep_future is not None and not prep_future.done() and not prep_future.cancel():
                try:
                    prep_future.exception()
                except Exception:
                    pass
        self._finish_verdict(result)
        result["inspection_ms"] = round((time.perf_counter() - started) * 1000, 1)
        if info.get("last_frame_epoch") is not None:
            result["after_last_frame_ms"] = round((time.time() - info["last_frame_epoch"]) * 1000, 1)

    def _inspect(self, png, info, archive, template, limits, result, *, image=None, after_encode=None):
        self._evaluate(png, info, template, limits, result, image=image, after_encode=after_encode)
        self._archive_result(archive, result)
        with self._condition:
            self._running -= 1
            if result["pipe_id"] in self._results:
                self._results[result["pipe_id"]] = result
            self._condition.notify_all()
            snapshot = dict(result)
        self._notify_result_ready(snapshot)

    def wait_result(self, pipe_id, timeout=0):
        with self._condition:
            self._condition.wait_for(
                lambda: self._closed or pipe_id not in self._results or self._results[pipe_id]["status"] != "pending",
                timeout,
            )
            result = self._results.get(pipe_id)
            if result is None and self._active and self._active != DEBUG_TEMPLATE_ID:
                template = self._templates[self._active]
                if template["pipe_id"] == pipe_id:
                    return {
                        "pipe_id": pipe_id, "status": "template",
                        "template_id": template["id"], "template_name": template["name"],
                        "width": template["width"], "height": template["height"],
                        "hole_count": len(template["holes"]),
                        "findings": [
                            dict(hole, kind="ok", template_index=idx + 1, reference_area=round(float(hole["area"]), 1))
                            for idx, hole in enumerate(template["holes"])
                        ],
                    }
            return dict(result) if result else None

    def _load_history_summary(self, folder: Path) -> dict | None:
        insp_path = folder / "inspection.json"
        try:
            insp_stat = insp_path.stat()
        except OSError:
            return None
        cap_path = folder / "capture.json"
        try:
            cap_mtime_ns = cap_path.stat().st_mtime_ns
        except OSError:
            cap_mtime_ns = 0
        has_image = (folder / "unwrapped.png").is_file()
        signature = (insp_stat.st_mtime_ns, insp_stat.st_size, cap_mtime_ns, has_image)
        cache_key = str(insp_path)
        with self._history_lock:
            cached = self._history_cache.get(cache_key)
            if cached is not None and cached[0] == signature:
                self._history_cache.move_to_end(cache_key)
                return dict(cached[1])
        try:
            data = json.loads(insp_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        capture_meta = _read_capture_meta(folder) if cap_mtime_ns else {}
        captured_at, inspected_at = _extract_timestamps(folder, insp_stat.st_mtime, capture_meta)
        summary = _summarize_inspection(folder, data, captured_at, inspected_at, has_image)
        with self._history_lock:
            self._history_cache[cache_key] = (signature, summary)
            self._history_cache.move_to_end(cache_key)
            while len(self._history_cache) > 10000:
                self._history_cache.popitem(last=False)
        return dict(summary)

    def list_history(
        self,
        archive_root: Path,
        *,
        status: str = "",
        query: str = "",
        limit: int = 200,
        offset: int = 0,
    ) -> dict:
        root = Path(archive_root)
        status_filter = (status or "").strip().lower()
        if status_filter == "all":
            status_filter = ""
        if status_filter and status_filter not in HISTORY_STATUSES:
            raise ValueError("无效的状态筛选条件")
        limit = max(1, min(500, int(limit)))
        offset = max(0, int(offset))
        needle = (query or "").strip().lower()

        entries = self._collect_all_history(root)

        counts = {"pass": 0, "fail": 0}
        for item in entries:
            st = item["status"]
            if st in counts:
                counts[st] += 1

        latest_mismatch_folders: list[str] = []
        for item in entries:
            if item.get("failure_kind") == "mismatch":
                latest_mismatch_folders.append(item["folder_name"])
            else:
                break

        filtered = entries
        if status_filter:
            filtered = [item for item in filtered if item["status"] == status_filter]
        if needle:
            filtered = [
                item for item in filtered
                if needle in item["pipe_id"].lower()
                or needle in item["folder_name"].lower()
                or needle in item.get("category_dir", "").lower()
                or needle in item["template_name"].lower()
                or needle in item["matched_template_name"].lower()
                or needle in item["reason"].lower()
                or needle in item["action"].lower()
                or needle in item["captured_at"].lower()
                or needle in item["backend"].lower()
            ]

        return {
            "total": len(entries),
            "filtered": len(filtered),
            "counts": counts,
            "latest_mismatch_streak": len(latest_mismatch_folders),
            "latest_mismatch_folders": latest_mismatch_folders[:20],
            "items": filtered[offset:offset + limit],
            "output_dir": str(root),
        }

    def get_history_detail(self, archive_root: Path, folder_name: str) -> dict:
        folder = self._resolve_folder(archive_root, folder_name)
        return self._history_detail(archive_root, folder)

    def _history_detail(self, archive_root: Path, folder: Path) -> dict:
        insp_path = folder / "inspection.json"
        if not insp_path.is_file():
            raise FileNotFoundError("该批次未保存检测结果文件")
        try:
            insp_stat = insp_path.stat()
            data = json.loads(insp_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise ValueError(f"无法解析历史检测结果：{exc}") from exc
        if not isinstance(data, dict):
            raise ValueError("历史检测结果格式无效")
        data = _normalize_archived_result(data)
        capture_meta = _read_capture_meta(folder)
        captured_at, inspected_at = _extract_timestamps(folder, insp_stat.st_mtime, capture_meta)
        has_image = (folder / "unwrapped.png").is_file()
        pipe_id = str(data.get("pipe_id") or folder.name)
        complete = (
            not folder.name.startswith("incomplete_")
            and not pipe_id.startswith("incomplete_")
            and capture_meta.get("complete") is not False
        )
        replay_blocked = ""
        if not complete:
            replay_blocked = "该批次采集不完整，无法重新展开"
        elif (folder / "capture.json").is_file() and not capture_meta:
            replay_blocked = "采集信息损坏，无法重新展开"
        elif capture_meta.get("pipe_id") and capture_meta["pipe_id"] != pipe_id:
            replay_blocked = "采集编号与检测记录不一致，无法重新展开"
        else:
            missing = [name for name in RAW_CAMERA_FILES
                       if not (folder / name).is_file() or (folder / name).is_symlink()]
            if missing:
                replay_blocked = "缺少有效原图：" + "、".join(missing)
        category_dir = _relative_category_dir(archive_root, folder)
        relative_path = f"{category_dir}/{folder.name}" if category_dir else folder.name
        with self._condition:
            template_exists = bool(data.get("template_id") and data.get("template_id") in self._templates)
        return {
            "folder_name": folder.name,
            "category_dir": category_dir,
            "relative_path": relative_path,
            "pipe_id": pipe_id,
            "captured_at": captured_at,
            "inspected_at": inspected_at,
            "has_image": has_image,
            "complete": complete,
            "replay_blocked": replay_blocked,
            "image_url": f"/api/inspection/history/{quote(folder.name, safe='')}/image.png" if has_image else "",
            "template_exists": template_exists,
            "training_label": training_sample_label(archive_root, folder.name),
            "result": data,
        }

    def replay_history(
        self, archive_root: Path, folder_name: str, unwrap, *, captured_at: str = "",
        unwrap_size: dict | None = None, tolerances: dict | None = None,
    ) -> dict:
        """One read-only trial. Never submit to the live queue, callbacks or archive."""
        from image_codec import encode_mono8_png

        with self._condition:
            if self._enabled or self.is_busy():
                raise RuntimeError("请先停止流水线并等待当前检测、调试或模板录入完成")
            if self._load_error or not self._active:
                raise RuntimeError(self._load_error or "请先选择检测模板")
            if tolerances is not None and not isinstance(tolerances, dict):
                raise ValueError("检测阈值格式错误")
            limits = _tolerances({**self._limits, **(tolerances or {})})
            template = self._templates[self._active]
            self._replaying = True
        try:
            with self._archive_source(archive_root, folder_name) as folder:
                signature = _replay_signature(folder)
                record = self._history_detail(archive_root, folder)
                if captured_at and record["captured_at"] != captured_at:
                    raise RuntimeError("采集时间已变化，请重新选择历史记录")
                if record["replay_blocked"]:
                    raise ValueError(record["replay_blocked"])
                image, info = unwrap(folder, unwrap_size)
                info["pipe_id"] = record["pipe_id"]
                result = self._prepare_result(info, template, has_image=True)
                self._evaluate(None, info, template, limits, result, image=image)
                png = encode_mono8_png(info["width"], info["height"], memoryview(image).cast("B"))
                # Only the last server-computed trial can be accepted. Never trust a posted verdict.
                token = uuid.uuid4().hex
                with self._condition:
                    self._replay = _ReplayPreview(token, folder, signature, png, info, deepcopy(result), dict(limits))
                return {
                    "replay_id": token,
                    "result": result, "tolerances": limits, "unwrap_ms": info["elapsed_ms"],
                    "image_url": f"/api/inspection/history/{quote(folder.name, safe='')}/image.png?replay={token}",
                }
        finally:
            with self._condition:
                self._replaying = False

    def apply_history_replay(self, archive_root: Path, folder_name: str, replay_id: str) -> tuple[dict, Path, dict]:
        """Accept the displayed trial once, without running inference or publishing a new capture."""
        root = Path(archive_root).resolve()
        with self._archive_move_lock, self._condition:
            if self._enabled or self.is_busy():
                raise RuntimeError("请停止流水线并等待检测或调试完成后再覆盖原判定")
            trial = self._replay
            if not trial or trial.token != replay_id or trial.folder.name != folder_name:
                raise RuntimeError("调试结果已失效，请重新展开并检测")
            folder = self._resolve_folder(root, folder_name)
            if folder in self._archive_readers:
                raise RuntimeError("该批次正在保存训练样本，请稍后重试")
            if folder != trial.folder or _replay_signature(folder) != trial.signature:
                raise RuntimeError("原记录已变化，请重新选择该批次并调试")
            if trial.result.get("failure_kind") == "error" or "hole_count" not in trial.result:
                raise RuntimeError("本次调试未完成检测，不能覆盖原判定")

            old = self._history_detail(root, folder)
            now = datetime.now().astimezone()
            backup = folder / now.strftime("判定备份_%Y%m%d_%H%M%S_%f")
            result = dict(trial.result, replay_override={
                "at": now.isoformat(timespec="milliseconds"), "backup_dir": backup.name,
                "previous_status": old["result"]["status"], "tolerances": trial.tolerances,
            })
            # Findings and template enrollment must use the matching pixels, seam and calibration.
            info = dict(trial.info, file="unwrapped.png", archive_status="saved", revision=trial.token)
            capture = _read_capture_meta(folder)
            capture.update(pipe_id=old["pipe_id"], captured_at=old["captured_at"], unwrapped=info)
            capture.setdefault("complete", True)
            if isinstance(capture.get("中文摘要"), dict):
                capture["中文摘要"].update({
                    "展开状态": "成功", "展开图文件": "unwrapped.png", "展开图归档": "saved",
                    "展开图尺寸": f'{info["width"]} × {info["height"]}',
                })
            target = self._replace_history_files(root, folder, backup, trial.png, capture, result)
            self._replay = None
            if old["pipe_id"] in self._results:
                self._results[old["pipe_id"]] = result
            with self._history_lock:
                self._history_cache.pop(str(target / "inspection.json"), None)
            return self._history_detail(root, target), folder, info

    def _replace_history_files(self, root: Path, folder: Path, backup: Path,
                               png: bytes, capture: dict, result: dict) -> Path:
        """Stage complete replacements and restore the old files if publication or moving fails."""
        names = ("unwrapped.png", "capture.json", "inspection.json")
        replaced = []
        backup.mkdir()
        try:
            for name in names:
                if (folder / name).is_file():
                    shutil.copy2(folder / name, backup / name)
            (backup / "new-unwrapped.png").write_bytes(png)
            _write_json(backup / "new-capture.json", capture)
            _write_json(backup / "new-inspection.json", result)
            # The capture viewer uses this mtime to find the newest pipe across restarts.
            original = backup / "capture.json"
            stamp = (original if original.exists() else backup / "inspection.json").stat()
            os.utime(backup / "new-capture.json", ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
            for name in names:
                (backup / f"new-{name}").replace(folder / name)
                replaced.append(name)
            target, _ = self.classify_archive_folder(root, folder, result, reclassify=True)
            return target
        except Exception:
            for name in reversed(replaced):
                if (backup / name).exists():
                    (backup / name).replace(folder / name)
                else:
                    (folder / name).unlink(missing_ok=True)
            shutil.rmtree(backup, ignore_errors=True)
            raise

    def get_history_image(self, archive_root: Path, folder_name: str, *, replay_id: str | None = None) -> tuple[bytes, dict]:
        if replay_id is not None:
            with self._condition:
                preview = self._replay
                if not preview or (preview.folder.name, preview.token) != (folder_name, replay_id):
                    raise FileNotFoundError("调试展开图已失效，请重新展开并检测")
                return preview.png, preview.info
        folder = self._resolve_folder(archive_root, folder_name)
        image_path = folder / "unwrapped.png"
        if not image_path.is_file():
            raise FileNotFoundError("该历史记录未保存展开图")
        meta = {"width": "", "height": "", "pipe_id": folder.name}
        insp_path = folder / "inspection.json"
        if insp_path.is_file():
            try:
                data = json.loads(insp_path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    if data.get("width"):
                        meta["width"] = data["width"]
                    if data.get("height"):
                        meta["height"] = data["height"]
                    if data.get("pipe_id"):
                        meta["pipe_id"] = data["pipe_id"]
            except (OSError, ValueError):
                pass
        return image_path.read_bytes(), meta

    @contextmanager
    def _archive_source(self, root: Path, folder_name: str):
        # Pin only this batch while copying training data or replaying the raw frames.
        with self._archive_move_lock:
            folder = self._resolve_folder(root, folder_name)
            if folder in self._archive_readers:
                raise RuntimeError("该批次正在调试或保存训练样本，请稍后重试")
            self._archive_readers.add(folder)
        try:
            yield folder
        finally:
            with self._archive_move_lock:
                self._archive_readers.remove(folder)
                self._archive_move_lock.notify_all()

    def save_training_sample(
        self, archive_root: Path, folder_name: str, verdict: str, *, captured_at: str = "",
    ) -> dict:
        """Publish a separate, human-labelled copy without changing the inspection archive."""
        if not isinstance(verdict, str) or verdict not in _STATUS_TO_CATEGORY_DIR:
            raise ValueError("请选择人工审核结果：通过或不通过")
        root = Path(archive_root).resolve()
        with self._archive_source(root, folder_name) as folder:
            if (folder / "capture.json").is_symlink():
                raise ValueError("采集信息不能使用符号链接")
            capture = _read_capture_meta(folder)
            pipe_id = str(capture.get("pipe_id") or folder.name)
            if not capture or not capture.get("complete") or pipe_id.startswith("incomplete_"):
                raise RuntimeError("该批次采集不完整或仍在保存，请核对采集记录")
            if captured_at and capture.get("captured_at") != captured_at:
                raise RuntimeError("采集时间与当前记录不一致，请重新选择批次")
            with self._condition:
                if self._results.get(pipe_id, {}).get("status") == "pending":
                    raise RuntimeError("该批次正在检测，请稍后保存训练样本")
            label = _STATUS_TO_CATEGORY_DIR[verdict]
            samples = ensure_training_dirs(root)
            target = samples / label / folder.name
            for _, existing_label in VERDICT_CATEGORY_DIRS:
                existing = samples / existing_label / folder.name
                if not existing.exists() and not existing.is_symlink():
                    continue
                if existing.resolve() != existing or not (existing / "review.json").is_file():
                    raise RuntimeError(f"训练目录存在同名文件或未完成的样本，请检查：{existing}")
                if existing_label != label:
                    raise RuntimeError(f"该批次已按「{existing_label}」保存，请核对已有样本：{existing}")
                return {"path": str(target), "verdict": verdict, "label": label, "already_saved": True}
            review = {
                "pipe_id": pipe_id,
                "captured_at": capture.get("captured_at"),
                "source": folder.relative_to(root).as_posix(),
                "reviewed_at": datetime.now().astimezone().isoformat(timespec="seconds"),
                "verdict": verdict,
                "label": label,
            }
            with TemporaryDirectory(dir=samples, prefix=".saving-") as tmp:
                stage = Path(tmp) / "batch"
                stage.mkdir()
                files = ["capture.json", "unwrapped.png", *RAW_CAMERA_FILES]
                if (folder / "inspection.json").is_file():
                    files.append("inspection.json")
                for name in files:
                    source = folder / name
                    if source.is_symlink() or not source.is_file() or not source.stat().st_size:
                        raise RuntimeError(f"{name} 缺失或无效，无法保存完整训练样本")
                    shutil.copy2(source, stage / name)
                _write_json(stage / "review.json", review)
                stage.rename(target)
            return {"path": str(target), "verdict": verdict, "label": label, "already_saved": False}

    def delete_history(
        self,
        archive_root: Path,
        folder_name: str,
        *,
        active_save_pipe_id: str = "",
    ) -> dict:
        with self._archive_move_lock:
            folder = self._resolve_folder(archive_root, folder_name)
            if folder in self._archive_readers:
                raise RuntimeError("该批次正在调试或保存训练样本，请完成后再删除")
            if folder.is_symlink():
                raise ValueError("不允许删除符号链接目录")
            insp_path = folder / "inspection.json"
            if not insp_path.is_file():
                raise FileNotFoundError("该目录不是有效的历史检测记录")
            pipe_id = folder.name
            try:
                data = json.loads(insp_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data.get("pipe_id"):
                    pipe_id = str(data["pipe_id"])
            except (OSError, ValueError):
                pass
            if active_save_pipe_id and active_save_pipe_id in (folder.name, pipe_id):
                raise RuntimeError("该批次正在保存文件，请等待保存完成后再删除")
            with self._condition:
                for key in (pipe_id, folder.name):
                    existing = self._results.get(key)
                    if existing is not None and existing.get("status") == "pending":
                        raise RuntimeError("该批次正在检测中，请稍后再删除")
            try:
                shutil.rmtree(folder)
            except OSError as exc:
                raise RuntimeError(f"删除历史记录目录失败，可能有文件正被占用：{exc}") from exc
            with self._history_lock:
                self._history_cache.pop(str(insp_path), None)
                self._folder_path_index.pop(folder.name, None)
            with self._condition:
                if self._replay and self._replay.folder == folder:
                    self._replay = None
                for key in (pipe_id, folder.name):
                    existing = self._results.get(key)
                    if existing is not None and existing.get("status") != "pending":
                        self._results.pop(key, None)
            return {"folder_name": folder.name, "pipe_id": pipe_id}

    def delete_history_batch(
        self,
        archive_root: Path,
        folder_names,
        *,
        active_save_pipe_id: str = "",
    ) -> dict:
        if not isinstance(folder_names, list) or not folder_names:
            raise ValueError("请选择要删除的历史记录")
        if len(folder_names) > 500:
            raise ValueError("单次最多删除 500 条历史记录")
        unique_names: list[str] = []
        seen: set[str] = set()
        for item in folder_names:
            if not isinstance(item, str) or not item:
                raise ValueError("无效的历史记录编号")
            if item not in seen:
                seen.add(item)
                unique_names.append(item)
        deleted: list[dict] = []
        failed: list[dict] = []
        for name in unique_names:
            try:
                deleted.append(self.delete_history(archive_root, name, active_save_pipe_id=active_save_pipe_id))
            except (ValueError, FileNotFoundError, RuntimeError) as exc:
                failed.append({"folder_name": name, "error": str(exc)})
        if not deleted and failed:
            raise RuntimeError(failed[0]["error"])
        return {"deleted": deleted, "failed": failed}

    @staticmethod
    def resolve_history_folder(archive_root: Path, folder_name: str) -> Path:
        return _resolve_history_dir(archive_root, folder_name)

    def _collect_all_history(self, archive_root: Path) -> list[dict]:
        root = Path(archive_root)
        with self._condition:
            template_ids = set(self._templates.keys())
        by_folder_name: dict[str, dict] = {}
        if root.is_dir():
            folders = iter_managed_batch_dirs(root, require_inspection=True)
            for folder in folders:
                summary = self._load_history_summary(folder)
                if summary is None:
                    continue
                category_dir = _relative_category_dir(root, folder)
                summary["category_dir"] = category_dir
                summary["relative_path"] = f"{category_dir}/{folder.name}" if category_dir else folder.name
                summary["template_exists"] = bool(summary["template_id"] and summary["template_id"] in template_ids)
                self._remember_folder_path(folder)
                existing = by_folder_name.get(summary["folder_name"])
                if existing is None or (bool(category_dir) and not existing.get("category_dir")):
                    by_folder_name[summary["folder_name"]] = summary
        entries = list(by_folder_name.values())
        entries.sort(
            key=lambda item: (item["captured_at"], item["inspected_at"], item["folder_name"]),
            reverse=True,
        )
        return entries

    @staticmethod
    def _parse_date_arg(date_str: str = "") -> str:
        cleaned = (date_str or "").strip()
        if not cleaned:
            return datetime.now().strftime("%Y-%m-%d")
        try:
            parsed = datetime.strptime(cleaned, "%Y-%m-%d")
        except ValueError as exc:
            raise ValueError("日期格式无效，请使用 YYYY-MM-DD") from exc
        return parsed.strftime("%Y-%m-%d")

    @staticmethod
    def _entry_date(item: dict) -> str:
        for key in ("captured_at", "inspected_at"):
            val = str(item.get(key) or "").strip()
            if len(val) >= 10 and val[4] == "-" and val[7] == "-":
                return val[:10]
        return ""

    @staticmethod
    def _entry_hour(item: dict) -> int | None:
        for key in ("captured_at", "inspected_at"):
            val = str(item.get(key) or "").strip()
            if len(val) >= 13 and val[10] in ("T", " "):
                hh = val[11:13]
                if hh.isdigit():
                    hour = int(hh)
                    if 0 <= hour <= 23:
                        return hour
        return None

    @staticmethod
    def _entry_datetime(item: dict) -> datetime | None:
        for key in ("captured_at", "inspected_at"):
            val = str(item.get(key) or "").strip()
            if not val:
                continue
            try:
                return datetime.fromisoformat(val)
            except ValueError:
                continue
        return None

    def daily_stats(self, archive_root: Path, date_str: str = "") -> dict:
        """Aggregate full-day quality yield, hourly trend, defect breakdown, and per-template metrics."""
        target_date = self._parse_date_arg(date_str)
        today_str = datetime.now().strftime("%Y-%m-%d")
        root = Path(archive_root)
        all_entries = self._collect_all_history(root)

        # Group all records by date for available dates, recent trend, and previous-day comparison.
        by_date: dict[str, list[dict]] = {}
        for item in all_entries:
            d = self._entry_date(item)
            if not d:
                continue
            by_date.setdefault(d, []).append(item)

        available_dates: list[dict] = []
        for d in sorted(by_date.keys(), reverse=True):
            day_list = by_date[d]
            day_total = len(day_list)
            day_pass = sum(1 for it in day_list if it["status"] == "pass")
            day_fail = sum(1 for it in day_list if it["status"] == "fail")
            day_yield = _round_pct(day_pass, day_total)
            available_dates.append({
                "date": d,
                "total": day_total,
                "pass": day_pass,
                "fail": day_fail,
                "non_pass": day_total - day_pass,
                "yield_rate": day_yield,
            })

        day_entries_desc = by_date.get(target_date, [])
        day_entries_asc = list(reversed(day_entries_desc))

        counts = {"pass": 0, "fail": 0}
        hourly_buckets = [
            {
                "hour": h,
                "label": f"{h:02d}:00",
                "total": 0,
                "pass": 0,
                "fail": 0,
                "non_pass": 0,
                "yield_rate": None,
            }
            for h in range(24)
        ]

        defect_label_map = dict(_DEFECT_LABELS)
        defect_instance_counts: dict[str, int] = {}
        defect_pipe_counts: dict[str, int] = {}
        template_buckets: dict[str, dict] = {}
        insp_ms_vals: list[float] = []
        infer_ms_vals: list[float] = []
        after_ms_vals: list[float] = []
        total_holes_inspected = 0
        total_defects_found = 0
        timestamps: list[tuple[datetime, str]] = []

        # Chronological streak calculation
        longest_pass_streak = 0
        running_pass = 0
        current_streak_status = ""
        current_streak_count = 0

        diagnostic_counts = {k: 0 for k in _DIAGNOSTIC_KINDS}
        for item in day_entries_asc:
            st = item["status"]
            kind = item.get("failure_kind")
            if kind in diagnostic_counts:
                diagnostic_counts[kind] += 1
            if st in counts:
                counts[st] += 1
            if st == "pass":
                running_pass += 1
                if running_pass > longest_pass_streak:
                    longest_pass_streak = running_pass
            else:
                running_pass = 0
            if st == current_streak_status:
                current_streak_count += 1
            else:
                current_streak_status = st
                current_streak_count = 1

            hour = self._entry_hour(item)
            if hour is not None:
                hb = hourly_buckets[hour]
                hb["total"] += 1
                if st in hb:
                    hb[st] += 1
                if st != "pass":
                    hb["non_pass"] += 1

            dt = self._entry_datetime(item)
            if dt is not None:
                timestamps.append((dt, item["captured_at"] or item["inspected_at"]))

            if isinstance(item.get("hole_count"), (int, float)):
                total_holes_inspected += int(item["hole_count"])
            if isinstance(item.get("defect_count"), (int, float)):
                total_defects_found += int(item["defect_count"])

            for ms_val, target_list in (
                (item.get("inspection_ms"), insp_ms_vals),
                (item.get("inference_ms"), infer_ms_vals),
                (item.get("after_last_frame_ms"), after_ms_vals),
            ):
                if isinstance(ms_val, (int, float)) and math.isfinite(ms_val) and ms_val >= 0:
                    target_list.append(float(ms_val))

            item_defects = item.get("defect_counts") or {}
            if isinstance(item_defects, dict):
                for key, cnt in item_defects.items():
                    if not isinstance(cnt, (int, float)) or cnt <= 0:
                        continue
                    defect_instance_counts[key] = defect_instance_counts.get(key, 0) + int(cnt)
                    defect_pipe_counts[key] = defect_pipe_counts.get(key, 0) + 1

            tpl_id = str(item.get("template_id") or "")
            tpl_name = str(item.get("template_name") or "").strip() or "未命名模板"
            tpl_key = tpl_id or f"name:{tpl_name}"
            tb = template_buckets.get(tpl_key)
            if tb is None:
                tb = {
                    "template_id": tpl_id,
                    "template_name": tpl_name,
                    "template_exists": bool(item.get("template_exists")),
                    "total": 0,
                    "pass": 0,
                    "fail": 0,
                    "_diagnostics": {},
                    "_insp_ms": [],
                    "_defects": {},
                }
                template_buckets[tpl_key] = tb
            tb["total"] += 1
            if kind in diagnostic_counts:
                tb["_diagnostics"][kind] = tb["_diagnostics"].get(kind, 0) + 1
            if st in tb:
                tb[st] += 1
            if isinstance(item.get("inspection_ms"), (int, float)) and math.isfinite(item["inspection_ms"]):
                tb["_insp_ms"].append(float(item["inspection_ms"]))
            if isinstance(item_defects, dict):
                for key, cnt in item_defects.items():
                    if isinstance(cnt, (int, float)) and cnt > 0:
                        tb["_defects"][key] = tb["_defects"].get(key, 0) + int(cnt)

        total = len(day_entries_desc)
        non_pass = total - counts["pass"]
        yield_rate = _round_pct(counts["pass"], total)
        decided_total = total
        decided_yield_rate = _round_pct(counts["pass"], decided_total)

        active_hours = 0
        for hb in hourly_buckets:
            if hb["total"] > 0:
                active_hours += 1
                hb["yield_rate"] = _round_pct(hb["pass"], hb["total"])

        first_at = ""
        last_at = ""
        span_minutes = 0.0
        throughput_per_hour = None
        if timestamps:
            timestamps.sort(key=lambda pair: pair[0])
            first_dt, first_at = timestamps[0]
            last_dt, last_at = timestamps[-1]
            span_seconds = max(0.0, (last_dt - first_dt).total_seconds())
            span_minutes = round(span_seconds / 60.0, 1)
            if total >= 2 and span_seconds >= 300.0:
                throughput_per_hour = round(total / (span_seconds / 3600.0), 1)
            elif total >= 1 and active_hours >= 1:
                throughput_per_hour = round(total / active_hours, 1)

        # Previous active production day before target_date
        prev_day = next((d for d in available_dates if d["date"] < target_date), None)
        previous_day_info = None
        if prev_day is not None:
            delta = None
            if yield_rate is not None and prev_day["yield_rate"] is not None:
                delta = round(yield_rate - prev_day["yield_rate"], 1)
            previous_day_info = {
                "date": prev_day["date"],
                "total": prev_day["total"],
                "pass": prev_day["pass"],
                "yield_rate": prev_day["yield_rate"],
                "yield_delta": delta,
            }

        # Combined issue breakdown (defects + non-defect abnormal statuses)
        issue_items: list[dict] = []
        for key, label in _DEFECT_LABELS:
            cnt = defect_instance_counts.get(key, 0)
            pipes = defect_pipe_counts.get(key, 0)
            if cnt > 0:
                issue_items.append({
                    "key": key,
                    "label": label,
                    "category": "surface" if key in _SURFACE_DEFECT_KEYS else "hole",
                    "count": cnt,
                    "pipe_count": pipes,
                    "share_pct": _round_pct(pipes, non_pass) or 0.0,
                })
        # Include any unexpected defect keys present in historical archives
        known_keys = set(defect_label_map.keys())
        for key, cnt in defect_instance_counts.items():
            if key not in known_keys and cnt > 0:
                pipes = defect_pipe_counts.get(key, 0)
                issue_items.append({
                    "key": key,
                    "label": key,
                    "category": "hole",
                    "count": cnt,
                    "pipe_count": pipes,
                    "share_pct": _round_pct(pipes, non_pass) or 0.0,
                })
        for status_key, label in (
            ("mismatch", "模板不匹配"),
            ("review", "无法可靠判定"),
            ("error", "采集/推理失败"),
        ):
            sc = diagnostic_counts[status_key]
            if sc > 0:
                issue_items.append({
                    "key": status_key,
                    "label": label,
                    "category": status_key,
                    "count": sc,
                    "pipe_count": sc,
                    "share_pct": _round_pct(sc, non_pass) or 0.0,
                })
        issue_items.sort(key=lambda it: (-it["pipe_count"], -it["count"], it["key"]))

        templates_summary: list[dict] = []
        for tb in template_buckets.values():
            t_total = tb["total"]
            t_yield = _round_pct(tb["pass"], t_total)
            t_avg_ms = round(sum(tb["_insp_ms"]) / len(tb["_insp_ms"]), 1) if tb["_insp_ms"] else None
            top_defect_label = ""
            if tb["_defects"]:
                top_key, top_cnt = max(tb["_defects"].items(), key=lambda kv: kv[1])
                top_defect_label = f"{defect_label_map.get(top_key, top_key)} ({top_cnt})"
            elif tb["_diagnostics"]:
                key, count = max(tb["_diagnostics"].items(), key=lambda pair: pair[1])
                label = {"mismatch": "模板不匹配", "review": "无法可靠判定", "error": "采集/推理失败"}[key]
                top_defect_label = f"{label} ({count})"
            templates_summary.append({
                "template_id": tb["template_id"],
                "template_name": tb["template_name"],
                "template_exists": tb["template_exists"],
                "total": t_total,
                "pass": tb["pass"],
                "fail": tb["fail"],
                "non_pass": t_total - tb["pass"],
                "yield_rate": t_yield,
                "avg_inspection_ms": t_avg_ms,
                "top_issue": top_defect_label,
            })
        templates_summary.sort(key=lambda it: (-it["total"], it["template_name"]))

        recent_anomalies = [it for it in day_entries_desc if it["status"] != "pass"][:60]
        recent_records = day_entries_desc[:120]

        return {
            "date": target_date,
            "today": today_str,
            "is_today": target_date == today_str,
            "output_dir": str(root),
            "available_dates": available_dates[:60],
            "previous_day": previous_day_info,
            "summary": {
                "total": total,
                "counts": counts,
                "non_pass": non_pass,
                "yield_rate": yield_rate,
                "decided_total": decided_total,
                "decided_yield_rate": decided_yield_rate,
                "first_at": first_at,
                "last_at": last_at,
                "span_minutes": span_minutes,
                "active_hours": active_hours,
                "avg_inspection_ms": round(sum(insp_ms_vals) / len(insp_ms_vals), 1) if insp_ms_vals else None,
                "avg_inference_ms": round(sum(infer_ms_vals) / len(infer_ms_vals), 1) if infer_ms_vals else None,
                "avg_after_last_frame_ms": round(sum(after_ms_vals) / len(after_ms_vals), 1) if after_ms_vals else None,
                "throughput_per_hour": throughput_per_hour,
                "longest_pass_streak": longest_pass_streak,
                "current_streak": {
                    "status": current_streak_status,
                    "count": current_streak_count,
                } if total else None,
                "total_holes_inspected": total_holes_inspected,
                "total_defects_found": total_defects_found,
            },
            "hourly": hourly_buckets,
            "issues": issue_items,
            "templates": templates_summary,
            "recent_anomalies": recent_anomalies,
            "recent_records": recent_records,
        }

    def export_daily_csv(self, archive_root: Path, date_str: str = "") -> tuple[bytes, str]:
        """Export all archived inspection records of a given date as UTF-8 BOM CSV."""
        target_date = self._parse_date_arg(date_str)
        all_entries = self._collect_all_history(Path(archive_root))
        day_entries = [item for item in all_entries if self._entry_date(item) == target_date]
        status_names = {
            "pass": "通过",
            "fail": "不通过",
        }
        defect_label_map = dict(_DEFECT_LABELS)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow([
            "检测时间",
            "批次号",
            "判定结果",
            "模板名称",
            "检出孔数",
            "合格孔数",
            "异常数",
            "缺陷明细",
            "原因说明",
            "推理设备",
            "检测耗时(ms)",
            "推理耗时(ms)",
        ])
        for item in day_entries:
            defects = item.get("defect_counts") or {}
            defect_text = "、".join(
                f"{defect_label_map.get(k, k)}×{v}"
                for k, v in defects.items()
                if isinstance(v, (int, float)) and v > 0
            )
            writer.writerow([
                (item.get("captured_at") or item.get("inspected_at") or "").replace("T", " "),
                item.get("pipe_id") or item.get("folder_name") or "",
                status_names.get(item.get("status") or "", item.get("status") or ""),
                item.get("template_name") or "",
                "" if item.get("hole_count") is None else item.get("hole_count"),
                item.get("ok_count", 0),
                item.get("defect_count", 0),
                defect_text,
                item.get("reason") or "",
                item.get("backend") or "",
                "" if item.get("inspection_ms") is None else item.get("inspection_ms"),
                "" if item.get("inference_ms") is None else item.get("inference_ms"),
            ])
        filename = f"daily-inspection-{target_date}.csv"
        return buf.getvalue().encode("utf-8-sig"), filename


class PipelineCoordinator:
    """Coordinate pipeline inspection and sample-template capture with camera trigger acquisition."""

    def __init__(self, inspection: PipeInspection, service):
        self.inspection = inspection
        self.service = service
        if getattr(service, "unwrap_bridge", None) is not None:
            service.unwrap_bridge.round_history = inspection.round_references
            inspection.unwrap_sample = getattr(service, "unwrap_history", None)
        self._lock = threading.RLock()
        self._reset_calibration()
        self._archive_lock = threading.Lock()
        self._pending_archives: OrderedDict[str, dict] = OrderedDict()
        self._owned_acquisition = False
        self._sample_capture = False
        self._owned_sample_acquisition = False
        self._sample_status = "idle"
        self._sample_pipe_id = ""
        self._sample_error = ""
        self._acquisition_epoch = 0
        self._stop_thread: threading.Thread | None = None

    def _sample_state_locked(self) -> dict:
        if self._sample_capture and self.service.mode != "acquisition":
            self._calibration.remaining = 0
            self._sample_capture = False
            self._owned_sample_acquisition = False
            if self._sample_status == "waiting":
                self._sample_status = "idle"
        return {
            "active": self._sample_capture,
            "calibrating": self._calibration.remaining > 0,
            "status": self._sample_status,
            "pipe_id": self._sample_pipe_id,
            "error": self._sample_error,
        }

    def sample_capture_state(self) -> dict:
        with self._lock:
            return self._sample_state_locked()

    def is_sample_capturing(self) -> bool:
        with self._lock:
            return bool(self._sample_state_locked()["active"])

    def _reset_calibration(self):
        self._calibration = CalibrationDraft()
        # Only the current live frame and remeasured legacy PNGs (at most MAX_SAMPLES).
        # No imagery goes into the settings, the polling JSON or the production verdict.
        self._calibration_frame = None
        self._calibration_images = {}

    def calibration_preview(self, body):
        key = body.get("pipe_id")
        view = body.get("view", "panorama")
        scope = body.get("scope")
        if not isinstance(key, str) or not key or scope not in ("current", "archive", "sample"):
            raise ValueError("请选择要预览的标定样管")
        if view not in ("panorama", "0", "90", "180", "270"):
            raise ValueError("请选择展开图或四路相机之一")
        filename = "unwrapped.png" if view == "panorama" else f"cam_{view}.png"
        folder = body.get("folder_name") if scope == "archive" else None
        if scope == "sample":
            with self._lock:
                row = self._calibration.rows.get(key)
                if row is None:
                    raise ValueError("样管已移出本轮，请重新选择")
                folder = row[1]
                cached = self._calibration_images.get(key)
                latest = self._calibration_frame
            if view == "panorama":
                if cached is not None:
                    return cached
                if latest and latest[0] == key:
                    _, png, image = latest
                    if png is not None:
                        return png, "capture"
                    if image is None:
                        raise FileNotFoundError("本次采集未生成展开图，请检查相机原图")
                    # The callback runs before archive encoding. Encode on the HTTP thread only.
                    from image_codec import encode_mono8_png
                    height, width = image.shape
                    encoded = encode_mono8_png(width, height, memoryview(image).cast("B"))
                    with self._lock:
                        if self._calibration_frame is latest:
                            self._calibration_frame = (key, encoded, None)
                    return encoded, "capture"
        if scope == "current" and view == "panorama":
            png, info = self.service.get_latest_unwrapped(key)
            if info.get("pipe_id") != key:
                raise ValueError("当前样管已更新，请重新选择")
            return png, "current"
        root = self.service.output_dir(create=False)
        png = self.inspection.calibration_archive_image(root, folder or key, key, filename)
        return png, "archive" if view == "panorama" else "camera"

    def calibration_source(self, pipe_id, folder=None, *, optics_only=False):
        if folder is None:
            if not isinstance(pipe_id, str) or not pipe_id:
                raise ValueError("请选择合格样管")
            png, info = self.service.get_latest_unwrapped(pipe_id)
            if info.get("failure_reason") or not _needs_round_rebuild(info, require_round=True):
                return png, info
            folder = pipe_id  # Previous-version live image restored from a capture on disk.
        png, info = self.inspection.enrollment_source(self.service.output_dir(create=False), folder,
                                                     optics_only=optics_only, require_round=True)
        if pipe_id and info["pipe_id"] != pipe_id:
            raise ValueError("历史批次已变化，请重新选择")
        if optics_only and png is not None:
            info = dict(info, preview_rebuilt=True)
        return png, info

    def calibration_action(self, body):
        """One bounded admin draft; only the explicit save action writes settings."""
        with self._lock:
            station = getattr(self.service.unwrap_bridge, "projection_reference", None)
            if not isinstance(station, ProjectionReference):
                raise RuntimeError("当前定位方式或工位缺少圆管光学参考，请检查展开配方")
            draft = self._calibration
            action = body.get("action", "status")
            active = self._sample_state_locked()["active"]
            if action == "stop":
                if draft.remaining:
                    self.stop_sample_capture()
            elif action != "status":
                if active or self.service.mode == "acquisition":
                    raise RuntimeError("请先完成或停止采集，再修改标定")
                if self.inspection.state()["enabled"] or self.inspection.is_busy():
                    raise RuntimeError("请先停止检测并等待当前任务完成")
                draft.check(body)
                if action == "start":
                    count = body.get("count")
                    if type(count) is not int or not 1 <= count <= MAX_SAMPLES - len(draft.rows):
                        raise ValueError(f"本轮还可采集 {MAX_SAMPLES - len(draft.rows)} 组")
                    self.start_sample_capture()
                    draft.remaining = count
                    draft.change()
                elif action == "add":
                    folder = body.get("folder_name")
                    png, info = self.calibration_source(body.get("pipe_id"), folder, optics_only=True)
                    # A restored current image may cease to be the latest before linked save.
                    if folder is None and info.get("preview_rebuilt"):
                        folder = info["pipe_id"]
                    draft.add(info, station, folder)
                    if png is not None:
                        kind = "rebuilt" if info.get("preview_rebuilt") else "current"
                        self._calibration_images[info["pipe_id"]] = (png, kind)
                elif action == "remove":
                    key = body.get("pipe_id")
                    if not isinstance(key, str) or key not in draft.rows:
                        raise ValueError("样本已不在本轮标定中")
                    del draft.rows[key]
                    self._calibration_images.pop(key, None)
                    if self._calibration_frame and self._calibration_frame[0] == key:
                        self._calibration_frame = None
                    draft.change()
                elif action == "reset":
                    self._reset_calibration()
                elif action == "delete":
                    self.inspection.change_profile(remove=body.get("id"))
                    draft.change()
                elif action == "save":
                    profile = draft.build(body, station)
                    if body.get("mode") == "calibration":
                        self.inspection.change_profile(create=profile)
                    elif body.get("mode") == "both":
                        key = body.get("template_source")
                        if key not in profile["sample_ids"]:
                            raise ValueError("请选择本轮参与计算的合格样管作为模板")
                        png, info = self.calibration_source(key, draft.rows[key][1])
                        if not compatible(observation(info), draft.rows[key][0]):
                            raise ValueError("模板样管数据已变化，请移除并重新加入")
                        self.inspection.record_template(body.get("template_name"), png, info, new_profile=profile)
                    else:
                        raise ValueError("请选择标定录入方式")
                    self._reset_calibration()
                else:
                    raise ValueError("未知标定操作")
            state = dict(self._calibration.view(station), profiles=self.inspection.calibration_catalog())
        # Enumerate once on dialog open, never on the capture polling path or under the camera lock.
        if action == "status" and body.get("include_sources") is True:
            state["captures"] = _uninspected_round_sources(self.service.output_dir(create=False))
        return state

    def start_sample_capture(self) -> dict:
        with self._lock:
            insp_state = self.inspection.state()
            if insp_state["error"]:
                raise RuntimeError(insp_state["error"])
            if insp_state["enabled"] or insp_state["recording"] or self.inspection.is_busy():
                raise RuntimeError("请先停止流水线检测并等待当前检测完成后再采集样管")
            if self._sample_capture and self.service.mode == "acquisition":
                return self._sample_state_locked()
            self._sample_capture = False
            self._owned_sample_acquisition = False
            self._acquisition_epoch += 1
            started_here = False
            if self.service.mode != "acquisition":
                self.service.start_acquisition()
                started_here = True
            self._sample_capture = True
            self._owned_sample_acquisition = started_here
            self._sample_status = "waiting"
            self._sample_pipe_id = ""
            self._sample_error = ""
            return self._sample_state_locked()

    def stop_sample_capture(self, *, clear_result: bool = True) -> dict:
        with self._lock:
            self._calibration.remaining = 0
            was_active = self._sample_capture
            owned = self._owned_sample_acquisition
            self._sample_capture = False
            self._owned_sample_acquisition = False
            if clear_result:
                self._sample_status = "idle"
                self._sample_pipe_id = ""
                self._sample_error = ""
            if was_active and owned and self.service.mode == "acquisition":
                self._acquisition_epoch += 1
                self.service.stop_acquisition()
            return self._sample_state_locked()

    def clear_sample_capture_result(self) -> None:
        with self._lock:
            if not self._sample_capture:
                self._sample_status = "idle"
                self._sample_pipe_id = ""
                self._sample_error = ""

    def _stop_camera_async(self, expected_epoch: int) -> None:
        def _stop():
            try:
                with self._lock:
                    if (
                        self._acquisition_epoch != expected_epoch
                        or self._sample_capture
                        or self.inspection.state()["enabled"]
                    ):
                        return
                    if self.service.mode != "acquisition":
                        return
                    self.service.stop_acquisition()
            except Exception:
                pass

        thread = threading.Thread(target=_stop, name="sample-capture-stop", daemon=True)
        with self._lock:
            self._stop_thread = thread
        thread.start()

    def wait_sample_stop(self, timeout: float = 2.0) -> None:
        with self._lock:
            thread = self._stop_thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)

    def on_panorama_ready(self, png, info, archive: Path | None = None, *, image=None, after_encode=None):
        stop_epoch = None
        with self._lock:
            if self._sample_capture and self._calibration.remaining:
                # Never submit calibration frames to the production verdict path.
                sample = dict(info or {})
                if image is None and png is None:
                    sample["failure_reason"] = "无展开图"
                self._calibration.add(sample, self.service.unwrap_bridge.projection_reference,
                                      Path(archive).name if archive else None, capture=True)
                self._calibration_frame = (sample.get("pipe_id"), png, image)
                self._calibration.remaining -= 1
                if self._calibration.remaining:
                    return False
                self._sample_capture = self._owned_sample_acquisition = False
                self._sample_status = "idle"
                stop_epoch = self._acquisition_epoch
            elif self._sample_capture:
                self._sample_capture = False
                self._owned_sample_acquisition = False
                stop_epoch = self._acquisition_epoch
                pipe_id = str((info or {}).get("pipe_id") or "")
                failure_reason = str((info or {}).get("failure_reason") or "").strip()
                if (info or {}).get("phase_calibration_id") == CLIPPED_FACES_ID:
                    failure_reason = "管尾未拍全，请重新采集一根完整样管"
                elif (info or {}).get("phase_calibration_id") == OUTLINE_REVIEW_ID:
                    failure_reason = OUTLINE_REVIEW_MESSAGE
                has_image = png is not None or image is not None
                if has_image and pipe_id and not pipe_id.startswith("incomplete_") and not failure_reason:
                    self._sample_status = "captured"
                    self._sample_pipe_id = pipe_id
                    self._sample_error = ""
                else:
                    self._sample_status = "failed"
                    self._sample_pipe_id = pipe_id
                    if failure_reason:
                        self._sample_error = failure_reason
                    elif pipe_id.startswith("incomplete_"):
                        self._sample_error = "样管四路采集不完整，请重新采集一根合格样管"
                    else:
                        self._sample_error = "未生成有效展开图，请重新采集样管"
        if stop_epoch is not None:
            self._stop_camera_async(stop_epoch)
            return False
        pipe_id = str((info or {}).get("pipe_id") or "")
        if archive is not None and pipe_id:
            with self._archive_lock:
                entry = self._pending_archives.get(pipe_id)
                if entry is None:
                    entry = {"folder": Path(archive), "capture_saved": False, "result": None}
                    self._pending_archives[pipe_id] = entry
                else:
                    entry["folder"] = Path(archive)
                self._pending_archives.move_to_end(pipe_id)
                while len(self._pending_archives) > 128:
                    self._pending_archives.popitem(last=False)
        queued = self.inspection.submit(png, info, archive, image=image, after_encode=after_encode)
        if not queued and archive is not None and pipe_id:
            with self._archive_lock:
                entry = self._pending_archives.get(pipe_id)
                if entry is not None and entry.get("result") is None:
                    self._pending_archives.pop(pipe_id, None)
        return queued

    def _apply_archive_classification(self, pipe_id: str, folder: Path, result: dict) -> dict:
        archive_root = folder.parent
        try:
            new_folder, category_dir = self.inspection.classify_archive_folder(archive_root, folder, result)
            return {"folder": new_folder, "category_dir": category_dir}
        except Exception as exc:
            log_fn = getattr(self.service, "_log", None)
            if callable(log_fn):
                try:
                    log_fn("WARN", f"批次按判别结果归类失败，保留在原目录 {pipe_id}: {exc}")
                except Exception:
                    pass
            return {"folder": folder, "category_dir": ""}

    def on_result_ready(self, result: dict) -> dict | None:
        """Called when inspection finishes; moves the archive immediately if capture saving already completed."""
        pipe_id = str((result or {}).get("pipe_id") or "")
        if not pipe_id:
            return None
        ready_to_move = None
        with self._archive_lock:
            entry = self._pending_archives.get(pipe_id)
            if entry is None:
                return None
            entry["result"] = dict(result)
            if entry.get("capture_saved"):
                ready_to_move = self._pending_archives.pop(pipe_id)
        if ready_to_move is None:
            return None
        old_folder = ready_to_move["folder"]
        outcome = self._apply_archive_classification(pipe_id, old_folder, ready_to_move["result"])
        if outcome["folder"] != old_folder:
            update_fn = getattr(self.service, "update_archived_folder", None)
            if callable(update_fn):
                try:
                    update_fn(pipe_id, old_folder, outcome["folder"], outcome["category_dir"])
                except Exception:
                    pass
            log_fn = getattr(self.service, "_log", None)
            if callable(log_fn):
                try:
                    log_fn("INFO", f"批次已按判别结果归类: {pipe_id} -> {outcome['category_dir']}")
                except Exception:
                    pass
        return outcome

    def on_capture_saved(self, pipe_id: str, folder: Path, *, failed: bool = False) -> dict:
        """Called by the capture worker after raw images and capture.json finish writing."""
        folder = Path(folder)
        ready_to_move = None
        with self._archive_lock:
            entry = self._pending_archives.get(pipe_id)
            if entry is None:
                return {"folder": folder, "category_dir": ""}
            entry["folder"] = folder
            entry["capture_saved"] = True
            if entry.get("result") is not None:
                ready_to_move = self._pending_archives.pop(pipe_id)
        if ready_to_move is not None:
            return self._apply_archive_classification(pipe_id, ready_to_move["folder"], ready_to_move["result"])
        return {"folder": folder, "category_dir": ""}

    def wait_done(self, pipe_id, timeout=10.0) -> None:
        self.inspection.wait_done(pipe_id, timeout=timeout)

    def set_enabled(self, enabled, *, allow_debug=True):
        if type(enabled) is not bool:
            raise ValueError("流水线开关必须为布尔值")
        with self._lock:
            if enabled:
                if self._sample_state_locked()["active"]:
                    raise RuntimeError("正在等待采集模板样管，请先取消采集后再开启流水线检测")
                self._acquisition_epoch += 1
                self._sample_status = "idle"
                self._sample_pipe_id = ""
                self._sample_error = ""
                state = self.inspection.set_enabled(True, allow_debug=allow_debug)
                if self.service.mode != "acquisition":
                    try:
                        self.service.start_acquisition()
                        self._owned_acquisition = True
                    except Exception:
                        self.inspection.set_enabled(False)
                        raise
                return state
            state = self.inspection.set_enabled(False)
            if self._owned_acquisition:
                self._owned_acquisition = False
                if self.service.mode == "acquisition":
                    self._acquisition_epoch += 1
                    self.service.stop_acquisition()
            return state

    def release_acquisition(self) -> None:
        with self._lock:
            self.inspection.set_enabled(False)
            self._acquisition_epoch += 1
            self._owned_acquisition = False
            self._calibration.remaining = 0
            self._sample_capture = False
            self._owned_sample_acquisition = False
            if self._sample_status == "waiting":
                self._sample_status = "idle"
