"""Local administrator credentials and single-workstation, in-memory session."""

from __future__ import annotations

import getpass
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import threading
import time


# The credential file is deliberately outside the HTTP document root.
PASSWORD_FILE = Path(__file__).resolve().parents[1] / ".admin-password.json"
IDLE_SECONDS = 15 * 60
MAX_PASSWORD_LENGTH = 10


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 600_000)


def _matches(path: Path, password: str, *, for_change: bool = False) -> bool:
    # Only the local change prompt needs to accept passwords from older deployments.
    limit = 128 if for_change else MAX_PASSWORD_LENGTH
    if not isinstance(password, str) or not 1 <= len(password) <= limit:
        return False
    record = json.loads(path.read_text(encoding="utf-8"))
    actual = _derive(password, bytes.fromhex(record["salt"]))
    return hmac.compare_digest(actual, bytes.fromhex(record["digest"]))


def set_password(path: Path, password: str, current: str = "") -> None:
    if path.exists() and not _matches(path, current, for_change=True):
        raise ValueError("原密码不正确")
    if not isinstance(password, str) or not 1 <= len(password) <= MAX_PASSWORD_LENGTH or not password.strip():
        raise ValueError(f"密码需为 1 至 {MAX_PASSWORD_LENGTH} 个字符，不能全为空格")
    salt = secrets.token_bytes(16)
    record = {"salt": salt.hex(), "digest": _derive(password, salt).hex()}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(record), encoding="utf-8")
    tmp.replace(path)


class AdminAccess:
    def __init__(self, path: Path = PASSWORD_FILE):
        self.path = path
        self._lock = threading.Lock()
        self._token = ""
        self._expires = 0.0
        self._failures = 0
        self._retry_at = 0.0

    def login(self, password: str) -> str:
        with self._lock:
            if time.monotonic() < self._retry_at:
                raise PermissionError("密码错误次数过多，请稍后重试")
            try:
                version = self.path.stat().st_mtime_ns
                valid = _matches(self.path, password)
            except FileNotFoundError:
                raise PermissionError("尚未设置密码，请先在部署目录运行「设置管理员密码.bat」") from None
            except (OSError, ValueError, TypeError, KeyError):
                raise PermissionError("无法读取管理员密码配置，请联系现场负责人") from None
            if not valid:
                self._failures += 1
                if self._failures >= 5:
                    self._failures = 0
                    self._retry_at = time.monotonic() + 30
                    raise PermissionError("密码连续错误 5 次，请在 30 秒后重试")
                raise PermissionError("管理员密码不正确")
            self._failures = 0
            self._version = version
            self._token = secrets.token_urlsafe(32)
            self._expires = time.monotonic() + IDLE_SECONDS
            return self._token

    def authorized(self, token: str, *, active: bool = False) -> bool:
        if not token or not token.isascii():
            return False
        with self._lock:
            if not hmac.compare_digest(token, self._token):
                return False
            now = time.monotonic()
            try:
                valid = now < self._expires and self.path.stat().st_mtime_ns == self._version
            except OSError:
                valid = False
            if not valid:
                self._token = ""
                return False
            # Camera, status and history polling must not keep an unattended session alive.
            if active:
                self._expires = now + IDLE_SECONDS
            return True

    def logout(self, token: str) -> None:
        with self._lock:
            if token and token.isascii() and hmac.compare_digest(token, self._token):
                self._token = ""


if __name__ == "__main__":
    try:
        current = getpass.getpass("原管理员密码：") if PASSWORD_FILE.exists() else ""
        new = getpass.getpass(f"新管理员密码（1 至 {MAX_PASSWORD_LENGTH} 个字符）：")
        if new != getpass.getpass("再次输入新密码："):
            raise ValueError("两次输入的密码不一致")
        set_password(PASSWORD_FILE, new, current)
        print("管理员密码已设置，请在控制台点击「管理员调试」登录。")
    except (EOFError, KeyboardInterrupt):
        raise SystemExit("已取消设置。")
    except (OSError, ValueError, TypeError, KeyError) as exc:
        raise SystemExit(f"设置失败：{exc}")
