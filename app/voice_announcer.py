# -*- coding: utf-8 -*-
"""Windows audio output enumeration and automatic inspection verdict voice announcer.

Uses Windows built-in SAPI5 (via a persistent hidden STA PowerShell helper) so
it requires zero third-party Python packages, enumerates real Windows audio
output devices with full friendly names, and routes Chinese TTS announcements
to the user-selected output device with minimal latency.
"""

from __future__ import annotations

import base64
import json
import os
import platform
import subprocess
import threading
import time
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any


VOICE_STATUS_PHRASES: dict[str, str] = {
    "pass": "检测通过",
    "fail": "检测不通过",
}

DEFAULT_TEST_PHRASE = "语音播报测试，检测通过"

_PS_WORKER_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
[Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)

function Send-Resp($obj) {
    $json = $obj | ConvertTo-Json -Compress -Depth 6
    $b64 = [Convert]::ToBase64String([System.Text.Encoding]::UTF8.GetBytes($json))
    [Console]::Out.WriteLine($b64)
    [Console]::Out.Flush()
}

function Select-PreferredVoice($voice) {
    try {
        $zh = $voice.GetVoices('Language=804')
        if ($zh.Count -gt 0) {
            $voice.Voice = $zh.Item(0)
            return [string]$zh.Item(0).GetDescription()
        }
    } catch {}
    try {
        $all = $voice.GetVoices()
        if ($all.Count -gt 0) {
            $voice.Voice = $all.Item(0)
            return [string]$all.Item(0).GetDescription()
        }
    } catch {}
    return ''
}

function New-VoiceInstance($targetId) {
    $v = New-Object -ComObject SAPI.SpVoice
    $vName = Select-PreferredVoice $v
    $fallback = $false
    $usedId = ''
    $usedName = ''
    if (-not [string]::IsNullOrEmpty($targetId)) {
        $outs = $v.GetAudioOutputs()
        $found = $null
        for ($i = 0; $i -lt $outs.Count; $i++) {
            $tok = $outs.Item($i)
            if ([string]$tok.Id -eq $targetId) {
                $found = $tok
                break
            }
        }
        if ($null -ne $found) {
            $v.AudioOutput = $found
            $usedId = [string]$found.Id
            $usedName = [string]$found.GetDescription()
        } else {
            $fallback = $true
        }
    }
    if ([string]::IsNullOrEmpty($usedName)) {
        try {
            if ($null -ne $v.AudioOutput) {
                $usedId = [string]$v.AudioOutput.Id
                $usedName = [string]$v.AudioOutput.GetDescription()
            }
        } catch {}
    }
    return @{
        voice = $v
        voice_name = $vName
        device_id = $usedId
        device_name = $usedName
        fallback = $fallback
    }
}

$state = New-VoiceInstance ''
$configuredTarget = ''

while ($null -ne ($line = [Console]::In.ReadLine())) {
    if ([string]::IsNullOrWhiteSpace($line)) { continue }
    try {
        $req = $line | ConvertFrom-Json
        $cmd = [string]$req.cmd
        if ($cmd -eq 'quit') {
            try { $state.voice.Speak('', 3) | Out-Null } catch {}
            Send-Resp @{ ok = $true }
            break
        } elseif ($cmd -eq 'stop') {
            try { $state.voice.Speak('', 3) | Out-Null } catch {}
            Send-Resp @{ ok = $true }
        } elseif ($cmd -eq 'list_devices') {
            $probe = New-Object -ComObject SAPI.SpVoice
            $defId = ''
            try {
                if ($null -ne $probe.AudioOutput) { $defId = [string]$probe.AudioOutput.Id }
            } catch {}
            $outs = $probe.GetAudioOutputs()
            $devices = New-Object System.Collections.ArrayList
            for ($i = 0; $i -lt $outs.Count; $i++) {
                $tok = $outs.Item($i)
                $tid = [string]$tok.Id
                [void]$devices.Add(@{
                    id = $tid
                    name = [string]$tok.GetDescription()
                    is_default = ($tid -eq $defId)
                })
            }
            $voiceDesc = Select-PreferredVoice $probe
            Send-Resp @{
                ok = $true
                devices = $devices
                default_id = $defId
                voice = $voiceDesc
            }
        } elseif ($cmd -eq 'speak') {
            $targetId = ''
            if ($null -ne $req.device_id) { $targetId = [string]$req.device_id }
            $vol = [Math]::Max(0, [Math]::Min(100, [int]$req.volume))
            $rate = [Math]::Max(-10, [Math]::Min(10, [int]$req.rate))
            $text = [string]$req.text
            $forceReopen = [bool]$req.force_reopen

            # Recreate SpVoice if the target device changed, if using default (in case Windows default changed),
            # or if the previous attempt fell back (device might have been reconnected).
            $needNew = $forceReopen -or ($targetId -ne $configuredTarget) -or [string]::IsNullOrEmpty($targetId) -or $state.fallback
            if ($needNew) {
                try { $state.voice.Speak('', 3) | Out-Null } catch {}
                $state = New-VoiceInstance $targetId
                $configuredTarget = $targetId
            }
            $state.voice.Volume = $vol
            $state.voice.Rate = $rate
            try {
                $state.voice.Speak($text, 3) | Out-Null
            } catch {
                # Device may have been unplugged; rebind cleanly once.
                $state = New-VoiceInstance $targetId
                $configuredTarget = $targetId
                $state.voice.Volume = $vol
                $state.voice.Rate = $rate
                $state.voice.Speak($text, 3) | Out-Null
            }
            Send-Resp @{
                ok = $true
                device_id = [string]$state.device_id
                device_name = [string]$state.device_name
                fallback = [bool]$state.fallback
                voice = [string]$state.voice_name
            }
        } else {
            Send-Resp @{ ok = $false; error = "Unknown command: $cmd" }
        }
    } catch {
        Send-Resp @{ ok = $false; error = $_.Exception.Message }
    }
}
"""


def _write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = None
    try:
        with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            scratch = Path(handle.name)
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        scratch.replace(path)
    finally:
        if scratch is not None:
            scratch.unlink(missing_ok=True)


def phrase_for_result(result: dict | None) -> str:
    """Map an inspection result dictionary to a concise Chinese broadcast phrase."""
    if not isinstance(result, dict):
        return ""
    status = str(result.get("status") or "").strip().lower()
    if status in ("mismatch", "review", "error"):
        status = "fail"
    return VOICE_STATUS_PHRASES.get(status, "")


class WindowsSapiBackend:
    """Persistent Windows PowerShell STA worker for low-latency SAPI5 audio output."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: subprocess.Popen[str] | None = None
        self._closed = False

    @property
    def supported(self) -> bool:
        return platform.system() == "Windows"

    def _ensure_process_locked(self) -> subprocess.Popen[str]:
        if self._closed:
            raise RuntimeError("语音服务已关闭")
        if not self.supported:
            raise RuntimeError("语音设备选择与播报仅支持 Windows 系统")
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        self._terminate_locked()
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self._proc = subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-STA",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                _PS_WORKER_SCRIPT,
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            creationflags=creationflags,
        )
        return self._proc

    def _terminate_locked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc is None:
            return
        try:
            if proc.stdin:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass

    def _request(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            last_error = ""
            for attempt in range(2):
                try:
                    proc = self._ensure_process_locked()
                    assert proc.stdin is not None and proc.stdout is not None
                    proc.stdin.write(json.dumps(payload, ensure_ascii=True) + "\n")
                    proc.stdin.flush()
                    raw = proc.stdout.readline()
                    if not raw:
                        stderr_text = ""
                        try:
                            if proc.stderr is not None and proc.poll() is not None:
                                stderr_text = proc.stderr.read().strip()
                        except OSError:
                            pass
                        raise RuntimeError(stderr_text or "语音播报后台进程已退出")
                    decoded = base64.b64decode(raw.strip()).decode("utf-8")
                    data = json.loads(decoded)
                    if not isinstance(data, dict):
                        raise RuntimeError("语音后台返回格式无效")
                    return data
                except Exception as exc:
                    last_error = str(exc)
                    self._terminate_locked()
                    if attempt == 0 and not self._closed:
                        continue
                    raise RuntimeError(last_error) from exc
            raise RuntimeError(last_error or "语音请求失败")

    def list_devices(self) -> dict[str, Any]:
        data = self._request({"cmd": "list_devices"})
        if not data.get("ok"):
            raise RuntimeError(str(data.get("error") or "无法读取电脑音频输出设备"))
        raw_devices = data.get("devices")
        if raw_devices is None:
            devices = []
        elif isinstance(raw_devices, dict):
            devices = [raw_devices]
        elif isinstance(raw_devices, list):
            devices = [item for item in raw_devices if isinstance(item, dict)]
        else:
            devices = []
        normalized = [
            {
                "id": str(item.get("id") or ""),
                "name": str(item.get("name") or "未知音频设备"),
                "is_default": bool(item.get("is_default")),
            }
            for item in devices
            if item.get("id")
        ]
        return {
            "devices": normalized,
            "default_id": str(data.get("default_id") or ""),
            "voice": str(data.get("voice") or ""),
        }

    def speak(self, text: str, *, device_id: str = "", volume: int = 100, rate: int = 1) -> dict[str, Any]:
        data = self._request({
            "cmd": "speak",
            "text": text,
            "device_id": device_id,
            "volume": int(volume),
            "rate": int(rate),
        })
        if not data.get("ok"):
            raise RuntimeError(str(data.get("error") or "语音播报失败"))
        return {
            "device_id": str(data.get("device_id") or ""),
            "device_name": str(data.get("device_name") or ""),
            "fallback": bool(data.get("fallback")),
            "voice": str(data.get("voice") or ""),
        }

    def stop(self) -> None:
        with self._lock:
            if self._proc is None or self._proc.poll() is not None:
                return
        try:
            self._request({"cmd": "stop"})
        except Exception:
            pass

    def close(self) -> None:
        with self._lock:
            self._closed = True
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                assert proc.stdin is not None and proc.stdout is not None
                proc.stdin.write(json.dumps({"cmd": "quit"}) + "\n")
                proc.stdin.flush()
                proc.wait(timeout=2)
            except Exception:
                pass
        with self._lock:
            self._terminate_locked()


class VoiceAnnouncer:
    """Manages audio output selection, persistence, and non-blocking verdict announcements."""

    def __init__(self, settings_path: Path, backend: Any | None = None) -> None:
        self.settings_path = Path(settings_path)
        self._backend = backend if backend is not None else WindowsSapiBackend()
        self._lock = threading.Lock()
        self._closed = False

        # Persisted user preferences
        self._enabled = True
        self._device_id = ""
        self._device_name = ""
        self._volume = 100
        self._rate = 1

        # Cached device probe & status
        self._devices: list[dict[str, Any]] = []
        self._default_device_id = ""
        self._voice_name = ""
        self._devices_loaded = False
        self._devices_loaded_at = 0.0
        self._device_error = ""
        self._last_announcement: dict[str, Any] | None = None

        # Coalescing async queue so announcements never stall inspection workers
        self._queue_cond = threading.Condition()
        self._pending_speech: dict[str, Any] | None = None
        self._worker_thread = threading.Thread(
            target=self._speech_worker_loop,
            name="voice-announcer",
            daemon=True,
        )
        self._load_settings()
        self._worker_thread.start()

    def _load_settings(self) -> None:
        try:
            raw = json.loads(self.settings_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, ValueError):
            return
        if not isinstance(raw, dict):
            return
        if isinstance(raw.get("enabled"), bool):
            self._enabled = raw["enabled"]
        if isinstance(raw.get("device_id"), str):
            self._device_id = raw["device_id"].strip()
        if isinstance(raw.get("device_name"), str):
            self._device_name = raw["device_name"].strip()
        vol = raw.get("volume")
        if isinstance(vol, (int, float)) and not isinstance(vol, bool):
            self._volume = max(0, min(100, int(round(vol))))
        rate = raw.get("rate")
        if isinstance(rate, (int, float)) and not isinstance(rate, bool):
            self._rate = max(-5, min(5, int(round(rate))))

    def _save_settings_locked(self) -> None:
        payload = {
            "enabled": self._enabled,
            "device_id": self._device_id,
            "device_name": self._device_name,
            "volume": self._volume,
            "rate": self._rate,
        }
        _write_json_atomic(self.settings_path, payload)

    def refresh_devices(self, *, force: bool = True) -> list[dict[str, Any]]:
        with self._lock:
            if (
                not force
                and self._devices_loaded
                and (time.monotonic() - self._devices_loaded_at) < 15.0
            ):
                return [dict(item) for item in self._devices]
        try:
            info = self._backend.list_devices()
            devices = list(info.get("devices") or [])
            default_id = str(info.get("default_id") or "")
            voice_name = str(info.get("voice") or "")
            with self._lock:
                self._devices = devices
                self._default_device_id = default_id
                self._voice_name = voice_name
                self._devices_loaded = True
                self._devices_loaded_at = time.monotonic()
                self._device_error = ""
                if self._device_id:
                    matched = next((d for d in devices if d["id"] == self._device_id), None)
                    if matched is not None:
                        self._device_name = matched["name"]
            return [dict(item) for item in devices]
        except Exception as exc:
            with self._lock:
                self._device_error = str(exc)
                self._devices_loaded = True
                self._devices_loaded_at = time.monotonic()
                return [dict(item) for item in self._devices]

    def state(self, *, refresh_devices: bool = False) -> dict[str, Any]:
        if refresh_devices or not self._devices_loaded:
            self.refresh_devices(force=refresh_devices)
        with self._lock:
            devices = [dict(item) for item in self._devices]
            selected_available = (
                not self._device_id
                or any(item["id"] == self._device_id for item in devices)
            )
            default_dev = next((item for item in devices if item.get("is_default")), None)
            active_name = ""
            if not self._device_id:
                active_name = default_dev["name"] if default_dev else "系统默认输出设备"
            else:
                matched = next((item for item in devices if item["id"] == self._device_id), None)
                active_name = matched["name"] if matched else (self._device_name or "已选设备")
            return {
                "supported": bool(getattr(self._backend, "supported", True)),
                "enabled": self._enabled,
                "device_id": self._device_id,
                "device_name": self._device_name,
                "active_device_name": active_name,
                "selected_device_available": selected_available,
                "default_device_id": self._default_device_id,
                "default_device_name": default_dev["name"] if default_dev else "",
                "volume": self._volume,
                "rate": self._rate,
                "voice": self._voice_name,
                "devices": devices,
                "error": self._device_error,
                "last_announcement": dict(self._last_announcement) if self._last_announcement else None,
            }

    def configure(
        self,
        *,
        enabled: bool | None = None,
        device_id: str | None = None,
        volume: int | float | None = None,
        rate: int | float | None = None,
    ) -> dict[str, Any]:
        if not self._devices_loaded:
            self.refresh_devices(force=False)
        stop_needed = False
        with self._lock:
            next_enabled = self._enabled
            next_device_id = self._device_id
            next_device_name = self._device_name
            next_volume = self._volume
            next_rate = self._rate

            if enabled is not None:
                if type(enabled) is not bool:
                    raise ValueError("语音播报开关必须为布尔值")
                if self._enabled and not enabled:
                    stop_needed = True
                next_enabled = enabled

            if device_id is not None:
                if not isinstance(device_id, str):
                    raise ValueError("音频输出设备标识格式无效")
                cleaned = device_id.strip()
                next_device_id = cleaned
                if not cleaned:
                    next_device_name = ""
                else:
                    matched = next((item for item in self._devices if item["id"] == cleaned), None)
                    if matched is not None:
                        next_device_name = matched["name"]

            if volume is not None:
                if isinstance(volume, bool) or not isinstance(volume, (int, float)):
                    raise ValueError("音量必须为 0 至 100 之间的数值")
                iv = int(round(volume))
                if not 0 <= iv <= 100:
                    raise ValueError("音量必须在 0 至 100 之间")
                next_volume = iv

            if rate is not None:
                if isinstance(rate, bool) or not isinstance(rate, (int, float)):
                    raise ValueError("语速必须为 -5 至 5 之间的整数")
                ir = int(round(rate))
                if not -5 <= ir <= 5:
                    raise ValueError("语速必须在 -5 至 5 之间")
                next_rate = ir

            self._enabled = next_enabled
            self._device_id = next_device_id
            self._device_name = next_device_name
            self._volume = next_volume
            self._rate = next_rate
            try:
                self._save_settings_locked()
            except OSError as exc:
                raise RuntimeError(f"保存语音播报设置失败：{exc}") from exc

        if stop_needed:
            with self._queue_cond:
                self._pending_speech = None
            try:
                self._backend.stop()
            except Exception:
                pass

        return self.state(refresh_devices=False)

    def announce_result(self, result: dict) -> bool:
        """Queue a non-blocking voice announcement for a completed live inspection verdict."""
        text = phrase_for_result(result)
        if not text:
            return False
        with self._lock:
            if self._closed or not self._enabled:
                return False
            job = {
                "pipe_id": str(result.get("pipe_id") or ""),
                "status": str(result.get("status") or ""),
                "text": text,
                "device_id": self._device_id,
                "volume": self._volume,
                "rate": self._rate,
            }
        with self._queue_cond:
            self._pending_speech = job
            self._queue_cond.notify()
        return True

    def test_speak(
        self,
        *,
        status: str = "",
        text: str = "",
        device_id: str | None = None,
        volume: int | float | None = None,
        rate: int | float | None = None,
    ) -> dict[str, Any]:
        """Synchronously trigger a test announcement on the chosen output device."""
        clean_text = (text or "").strip()
        if not clean_text:
            clean_status = (status or "").strip().lower()
            clean_text = VOICE_STATUS_PHRASES.get(clean_status, DEFAULT_TEST_PHRASE)
        if len(clean_text) > 120:
            raise ValueError("测试播报内容过长")
        with self._lock:
            if self._closed:
                raise RuntimeError("语音服务已关闭")
            target_device = self._device_id if device_id is None else str(device_id).strip()
            target_vol = self._volume if volume is None else max(0, min(100, int(round(volume))))
            target_rate = self._rate if rate is None else max(-5, min(5, int(round(rate))))
        outcome = self._backend.speak(
            clean_text,
            device_id=target_device,
            volume=target_vol,
            rate=target_rate,
        )
        record = {
            "pipe_id": "",
            "status": status or "test",
            "text": clean_text,
            "device_id": outcome.get("device_id", target_device),
            "device_name": outcome.get("device_name", ""),
            "fallback": bool(outcome.get("fallback")),
            "at": datetime.now().isoformat(timespec="seconds"),
            "error": "",
        }
        with self._lock:
            self._last_announcement = record
        return record

    def _speech_worker_loop(self) -> None:
        while True:
            with self._queue_cond:
                while not self._closed and self._pending_speech is None:
                    self._queue_cond.wait()
                if self._closed:
                    return
                job = self._pending_speech
                self._pending_speech = None
            if not job:
                continue
            try:
                outcome = self._backend.speak(
                    job["text"],
                    device_id=job["device_id"],
                    volume=job["volume"],
                    rate=job["rate"],
                )
                record = {
                    "pipe_id": job["pipe_id"],
                    "status": job["status"],
                    "text": job["text"],
                    "device_id": outcome.get("device_id", job["device_id"]),
                    "device_name": outcome.get("device_name", ""),
                    "fallback": bool(outcome.get("fallback")),
                    "at": datetime.now().isoformat(timespec="seconds"),
                    "error": "",
                }
            except Exception as exc:
                record = {
                    "pipe_id": job["pipe_id"],
                    "status": job["status"],
                    "text": job["text"],
                    "device_id": job["device_id"],
                    "device_name": "",
                    "fallback": False,
                    "at": datetime.now().isoformat(timespec="seconds"),
                    "error": str(exc),
                }
            with self._lock:
                self._last_announcement = record

    def close(self) -> None:
        with self._lock:
            self._closed = True
        with self._queue_cond:
            self._pending_speech = None
            self._queue_cond.notify_all()
        if self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)
        try:
            self._backend.close()
        except Exception:
            pass
