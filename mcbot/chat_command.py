"""私聊 command 指令：主人私聊 `command <指令>`，机器人执行并把回执转发回来。

桌面端与 Web 端共用这一份逻辑：

1. 收到私聊后解析出 `command` 后面的指令原文（可带或不带前导 `/`）；
2. 校验发送者在自动回复主人名单（masters）内；
3. 由该账号发送指令，并在随后的一小段时间内收集服务器回执
   （系统聊天行，过滤掉公共聊天与玩家私聊）；
4. 用 `/tell` 把 `/<指令> → <回执>` 私聊回发送者；没有回执时告知已执行。

回执收集是异步的（服务器回执晚于发包到达），所以需要 GUI / Web 端把
所有聊天行都喂给 `on_chat()`；定时器到期后自动回复。
"""
from __future__ import annotations

import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional

from . import messages
from .auto_reply import parse_private_chat
from .keycmd import is_master

# 指令发出后等待服务器回执的时长（秒）
CAPTURE_SECONDS = 1.6
# 单次最多转发几条回执行、整条回复的最大字符数（tell 命令有长度限制）
MAX_LINES = 6
MAX_CHARS = 220
# 同一发送者的最小间隔（秒），防止刷屏
COOLDOWN_SECONDS = 1.0
# 会再次产生私聊的指令，禁止通过 command 递归执行
BLOCKED_COMMANDS = frozenset({"tell", "msg", "w", "r", "reply", "whisper"})

USAGE = messages.text("command.usage")

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_CODE_RE = re.compile(r"§[0-9a-fk-or]", re.I)
_DISGUISED_RE = re.compile(r"^[A-Za-z0-9_]{1,16}\s+>\s")


def clean_text(text: str) -> str:
    """去掉终端 ANSI 与 Minecraft § 颜色码，并折叠换行/连续空白。"""
    plain = _CODE_RE.sub("", _ANSI_RE.sub("", text or ""))
    return re.sub(r"\s+", " ", plain).strip()


def parse_command(content: str) -> Optional[str]:
    """解析私聊内容。

    返回 None 表示不是 command 请求；返回空字符串表示只有 `command`
    （需要提示用法）；其余返回要执行的指令原文（可能带前导 `/`）。
    """
    text = (content or "").strip()
    if text.startswith("/"):
        text = text[1:].lstrip()
    if text[:7].lower() != "command":
        return None
    rest = text[7:]
    if rest and rest[0] not in " \t:：":
        return None
    return rest.lstrip(" \t:：").strip()


@dataclass
class _Pending:
    """一次等待回执的指令。"""

    command: str
    sender: str
    reply: Callable[[str, str], None]
    lines: List[str] = field(default_factory=list)
    timer: Optional[threading.Timer] = None


class ChatCommandService:
    """处理私聊 command，按账号收集回执后私聊回复。"""

    def __init__(
        self,
        capture_seconds: float = CAPTURE_SECONDS,
        auto_flush: bool = True,
        cooldown: float = COOLDOWN_SECONDS,
        max_lines: int = MAX_LINES,
        max_chars: int = MAX_CHARS,
    ) -> None:
        self.capture_seconds = capture_seconds
        self.auto_flush = auto_flush
        self.cooldown = cooldown
        self.max_lines = max_lines
        self.max_chars = max_chars
        self._lock = threading.RLock()
        self._pending: Dict[str, _Pending] = {}
        self._last: Dict[str, float] = {}

    # -- 入口 --

    def handle(
        self,
        account: str,
        sender: str,
        content: str,
        masters: Iterable[str],
        send_command: Callable[[str], None],
        reply: Callable[[str, str], None],
        log: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """处理一条私聊；返回是否消费了它。

        send_command(command)：由该账号发送指令（不带前导 `/`）。
        reply(text, log_text)：以私聊回复发送者并记录日志。
        """
        command = parse_command(content)
        if command is None:
            return False
        if not is_master(sender, masters):
            if log:
                log(f"忽略非主人 {sender} 的 command 请求")
            return False

        key = sender.strip().lower()
        now = time.monotonic()
        if now - self._last.get(key, 0.0) < self.cooldown:
            return True
        self._last[key] = now

        if not command:
            reply(USAGE, "command 用法已通过私聊发送")
            return True

        command = command.lstrip("/").strip()
        head = command.split()[0].lower() if command.split() else ""
        if head in BLOCKED_COMMANDS:
            reply(messages.text("command.blocked"), "已拒绝私聊类指令")
            return True

        try:
            send_command(command)
        except Exception as exc:  # 账号已下线等
            reply(messages.text("command.send_failed",
                                command=command, error=exc),
                  "command 发送失败")
            if log:
                log(f"执行 /{command} 失败：{exc}")
            return True

        # 同账号上一条还没回完的指令，先把它回掉再开始新的
        with self._lock:
            old = self._pending.pop(account, None)
        if old is not None:
            self._finish(account, old)

        pending = _Pending(command=command, sender=sender, reply=reply)
        with self._lock:
            self._pending[account] = pending
        if self.auto_flush:
            timer = threading.Timer(
                self.capture_seconds, self._flush, args=(account,))
            timer.daemon = True
            pending.timer = timer
            timer.start()
        if log:
            log(f"执行指令 /{command}，等待服务器回执")
        return True

    def on_chat(self, account: str, text: str) -> None:
        """接收所有聊天行；只在有等待回执的指令时收集系统消息。"""
        with self._lock:
            pending = self._pending.get(account)
            if pending is None:
                return
            line = clean_text(text)
            if not line or not self._looks_like_feedback(line, account):
                return
            if pending.lines and pending.lines[-1] == line:
                return
            pending.lines.append(line)
            if len(pending.lines) > self.max_lines:
                del pending.lines[:-self.max_lines]

    def cancel(self, account: str) -> None:
        """账号断开时丢弃未完成的回执收集。"""
        with self._lock:
            pending = self._pending.pop(account, None)
        if pending is not None and pending.timer is not None:
            pending.timer.cancel()

    def pending_count(self, account: str) -> int:
        """该账号是否有等待回执的指令（0/1）。"""
        with self._lock:
            return 1 if account in self._pending else 0

    # -- 内部 --

    def _flush(self, account: str) -> None:
        with self._lock:
            pending = self._pending.pop(account, None)
        if pending is None:
            return
        self._finish(account, pending)

    def _finish(self, account: str, pending: _Pending) -> None:
        if pending.timer is not None:
            pending.timer.cancel()
            pending.timer = None
        if pending.lines:
            text = messages.text("command.done", command=pending.command,
                                 lines=" | ".join(pending.lines))
        else:
            text = messages.text("command.no_feedback",
                                 command=pending.command)
        if len(text) > self.max_chars:
            text = text[: self.max_chars - 1] + "…"
        try:
            pending.reply(text, f"command 回执已通过私聊发送：{text[:80]}")
        except Exception:
            pass

    def _looks_like_feedback(self, line: str, account: str) -> bool:
        """过滤公共聊天与玩家私聊，只留下服务器回执类文本。"""
        if "悄悄对" in line or "悄悄话" in line:
            return False
        if line.startswith("<"):          # 公共聊天：<玩家> 内容
            return False
        if _DISGUISED_RE.match(line):     # 聊天类型装饰：玩家 > 内容
            return False
        if parse_private_chat(line, account) is not None:
            return False
        return True
