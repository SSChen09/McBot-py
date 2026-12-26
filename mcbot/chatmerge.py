"""多账号聊天合并：短时间窗口内相同聊天内容合并为一行。

多个账号在同一服务器时会收到同一份广播聊天。这里按聊天内容是否相同
来判断是否为同一服务器消息，并把接收账号合并显示，例如 ``[A, B] 文本``。
"""
from __future__ import annotations

import threading
from typing import Callable, Dict, List

# 合并窗口（秒）：同一段聊天内容在窗口内被其他账号收到则合并
CHAT_MERGE_WINDOW = 0.5


def format_chat_line(text: str, accounts: List[str],
                     online_count: int = 1) -> str:
    """生成聊天日志的显示文本。"""
    names = [a for a in accounts if a]
    if len(names) >= 2:
        return f"[{', '.join(names)}] {text}"
    if names and online_count >= 2:
        return f"[{names[0]}] {text}"
    return text


class ChatMerger:
    """收集窗口内相同聊天文本的账号，超时后通过回调合并输出。

    ``schedule(delay, callback)`` 由调用方提供（GUI 使用 QTimer，
    Web 独立模式使用 threading.Timer），以适配各自的线程模型。
    """

    def __init__(self, on_flush: Callable[[str, List[str]], None],
                 schedule: Callable[[float, Callable[[], None]], None],
                 window: float = CHAT_MERGE_WINDOW) -> None:
        self._on_flush = on_flush
        self._schedule = schedule
        self._window = window
        self._lock = threading.Lock()
        self._pending: Dict[str, dict] = {}

    def add(self, text: str, account: str) -> None:
        """记录一条聊天；相同文本的不同账号会合并，同账号重复则先输出旧行。"""
        old_accounts: List[str] = []
        with self._lock:
            pending = self._pending.get(text)
            if pending is not None and account in pending["accounts"]:
                old_accounts = list(pending["accounts"])
                self._pending.pop(text, None)
                pending = None
            if pending is None:
                token = object()
                self._pending[text] = {
                    "accounts": [account],
                    "token": token,
                }
                self._schedule(
                    self._window,
                    lambda t=text, tok=token: self._flush(t, tok))
            elif account not in pending["accounts"]:
                pending["accounts"].append(account)
        if old_accounts:
            self._on_flush(text, old_accounts)

    def _flush(self, text: str, token: object) -> None:
        with self._lock:
            pending = self._pending.get(text)
            if pending is None or pending.get("token") is not token:
                return
            accounts = list(pending["accounts"])
            self._pending.pop(text, None)
        self._on_flush(text, accounts)
