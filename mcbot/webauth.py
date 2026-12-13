"""Web 控制台访问密钥。

规则：
- 临时密钥：同一时间只有一个，有效期 10 分钟；
- 永久密钥：可选，由用户自定义，永不过期；与临时密钥同时有效；
- 两种密钥都可以登录 Web 面板；临时密钥可续约，永久密钥无需续约；
- 游戏内私聊 get 可取回当前密钥，xy <密钥> 可再延长临时密钥 10 分钟，
  creat 生成新的临时密钥，listkey 列出当前全部可用密钥，help 查看全部内置命令；
- 桌面端「Web 密钥」对话框可生成/查看临时密钥，并设置或清除永久密钥。

密钥保存在项目根目录的 web_auth.json，桌面端与 Web 服务两个进程共用。
"""
from __future__ import annotations

import json
import os
import secrets
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

BASE_DIR = Path(__file__).resolve().parent.parent      # McBot-py/
AUTH_FILE = BASE_DIR / "web_auth.json"

KEY_TTL = 10 * 60          # 秒
PERMANENT_MIN = 4          # 永久密钥最少字符数（忽略空格/连字符后）
PERMANENT_MAX = 32         # 永久密钥最多字符数
_KEY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"   # 去掉 I/O/0/1
_GROUPS = 3
_GROUP_LEN = 4

_lock = threading.RLock()


def _normalize(key: str) -> str:
    """忽略大小写、空格和连字符后比较。"""
    return "".join(ch for ch in str(key or "").upper() if ch.isalnum())


def _same(left: str, right: str) -> bool:
    return secrets.compare_digest(left.encode("utf-8"), right.encode("utf-8"))


def _make_key() -> str:
    groups = []
    for _ in range(_GROUPS):
        groups.append("".join(secrets.choice(_KEY_ALPHABET) for _ in range(_GROUP_LEN)))
    return "-".join(groups)


def _write(record: Dict[str, Any]) -> None:
    payload = json.dumps(record, ensure_ascii=False, indent=2).encode("utf-8")
    AUTH_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(AUTH_FILE.parent), prefix=".web_auth.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, AUTH_FILE)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def read() -> Optional[Dict[str, Any]]:
    """读取密钥记录（不判断是否过期）。

    记录里至少要有临时密钥或永久密钥之一，否则视为没有记录。
    """
    with _lock:
        if not AUTH_FILE.is_file():
            return None
        try:
            data = json.loads(AUTH_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(data, dict):
            return None
        key = str(data.get("key") or "").strip()
        permanent = str(data.get("permanent") or "").strip()
        if not key and not permanent:
            return None
        data["key"] = key
        data["permanent"] = permanent
        try:
            data["expires_at"] = float(data.get("expires_at", 0))
            data["created_at"] = float(data.get("created_at", 0))
        except (TypeError, ValueError):
            return None
        return data


def remaining(record: Optional[Dict[str, Any]] = None) -> int:
    """临时密钥剩余有效秒数（向上取整，最小 0）。"""
    record = record or read()
    if not record:
        return 0
    left = float(record.get("expires_at", 0)) - time.time()
    return max(0, int(left + 0.999))


def permanent() -> Optional[str]:
    """返回自定义永久密钥（用户输入的原始形式）；未设置返回 None。"""
    record = read()
    if not record:
        return None
    return record.get("permanent") or None


def is_permanent(key: str) -> bool:
    """判断给定密钥是否与永久密钥匹配。"""
    norm = _normalize(key)
    if not norm:
        return False
    saved = permanent()
    return bool(saved) and _same(_normalize(saved), norm)


def set_permanent(key: str) -> str:
    """设置（或替换）永久密钥，返回保存后的字符串。

    会保留当前临时密钥；密钥忽略大小写、空格和连字符，至少 4 位、最多 32 位。
    """
    text = str(key or "").strip()
    norm = _normalize(text)
    if len(norm) < PERMANENT_MIN:
        raise ValueError(f"永久密钥至少需要 {PERMANENT_MIN} 位字母、数字或中文")
    if len(norm) > PERMANENT_MAX:
        raise ValueError(f"永久密钥最多 {PERMANENT_MAX} 位")
    with _lock:
        record = read() or {
            "key": "",
            "created_at": 0.0,
            "expires_at": 0.0,
            "ttl": KEY_TTL,
        }
        record["permanent"] = text
        _write(record)
    return text


def clear_permanent() -> bool:
    """清除永久密钥；返回是否真的清除了。临时密钥保持不变。"""
    with _lock:
        record = read()
        if not record or not record.get("permanent"):
            return False
        record["permanent"] = ""
        if record.get("key"):
            _write(record)
        else:
            try:
                AUTH_FILE.unlink()
            except FileNotFoundError:
                pass
        return True


def current() -> Optional[Dict[str, Any]]:
    """返回仍然有效的临时密钥记录；没有或已过期返回 None。"""
    record = read()
    if not record or not record.get("key") or remaining(record) <= 0:
        return None
    return record


def generate() -> Dict[str, Any]:
    """生成新的临时密钥，旧临时密钥立即失效；永久密钥会保留。"""
    now = time.time()
    with _lock:
        old = read() or {}
        record = {
            "key": _make_key(),
            "created_at": now,
            "expires_at": now + KEY_TTL,
            "ttl": KEY_TTL,
        }
        if old.get("permanent"):
            record["permanent"] = old["permanent"]
        _write(record)
    return record


def revoke() -> None:
    """撤销所有密钥（包括永久密钥）。"""
    with _lock:
        try:
            AUTH_FILE.unlink()
        except FileNotFoundError:
            pass


def validate(key: str) -> bool:
    """校验密钥是否有效：匹配永久密钥，或匹配未过期的临时密钥。"""
    norm = _normalize(key)
    if not norm:
        return False
    record = read()
    if not record:
        return False
    saved = record.get("permanent") or ""
    if saved and _same(_normalize(saved), norm):
        return True
    temp = record.get("key") or ""
    if not temp or remaining(record) <= 0:
        return False
    return _same(_normalize(temp), norm)


def renew(key: str) -> Optional[Dict[str, Any]]:
    """把有效临时密钥再延长 10 分钟；密钥无效、已过期或是永久密钥返回 None。"""
    with _lock:
        record = current()
        if not record:
            return None
        if not _same(_normalize(record["key"]), _normalize(key)):
            return None
        record["expires_at"] = time.time() + KEY_TTL
        record["ttl"] = KEY_TTL
        _write(record)
        return record


def mask(key: str) -> str:
    """用于日志的脱敏形式：只保留前 4 位。"""
    key = str(key or "")
    return (key[:4] + "…") if len(key) > 5 else "…"


def expiry_text(record: Optional[Dict[str, Any]] = None) -> str:
    """临时密钥到期时间（本地时间 HH:MM:SS）。"""
    record = record or read()
    if not record:
        return "—"
    return time.strftime("%H:%M:%S", time.localtime(float(record.get("expires_at", 0))))
