"""游戏内私聊内置命令（get / xy / creat / listkey / help / info / ping）的共享逻辑。

桌面端与 Web 服务都可能持有在线账号，两边收到的私聊都要能处理，
因此把解析、主人校验、冷却和回复文案集中在这里，避免行为不一致。
"""
from __future__ import annotations

import time
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from . import messages, webauth

GET = "get"
XY = "xy"
CREAT = "creat"
CREATE_ALIAS = "create"
LISTKEY = "listkey"
HELP = "help"
INFO = "info"
PING = "ping"
COOLDOWN_SECONDS = 2.0


def is_master(sender: str, masters: Iterable[str]) -> bool:
    """主人名单非空且大小写不敏感匹配时才允许游戏内命令。"""
    wanted = {str(m).strip().lower() for m in masters if str(m).strip()}
    return bool(wanted) and str(sender).strip().lower() in wanted


def parse_command(content: str) -> Optional[Tuple[str, str]]:
    """把私聊内容解析成内置命令，返回 (命令, 参数)；其它内容返回 None。

    支持 get / creat / listkey / help / info（均可带前导 `/`）、xy <密钥>
    与 ping [玩家]；creat 也接受 create 写法，其余命令的多余参数会被忽略。
    """
    text = (content or "").strip()
    if text.startswith("/"):
        text = text[1:].lstrip()
    low = text.lower()
    if low == GET or low.startswith(GET + " "):
        return GET, ""
    if low.startswith(XY + " "):
        return XY, text[3:].strip()
    if low == PING or low.startswith(PING + " "):
        parts = text.split()
        return PING, parts[1] if len(parts) > 1 else ""
    words = low.split()
    if words and words[0] in (CREAT, CREATE_ALIAS):
        return CREAT, ""
    if words and words[0] == LISTKEY:
        return LISTKEY, ""
    if words and words[0] == HELP:
        return HELP, ""
    if words and words[0] == INFO:
        return INFO, ""
    return None


def _ping_text(ping: Any) -> str:
    """把服务器上报的延迟毫秒数格式化为文本，未知时显示“未知”。"""
    if ping is None:
        return "未知"
    try:
        return f"{int(ping)}ms"
    except (TypeError, ValueError):
        return str(ping)


class KeyCommandHandler:
    """处理游戏内 get/xy/creat/listkey/help/info/ping，按发送者做冷却。"""

    def __init__(self, cooldown: float = COOLDOWN_SECONDS) -> None:
        self.cooldown = cooldown
        self._last: Dict[str, float] = {}

    def handle(
        self,
        sender: str,
        content: str,
        masters: Iterable[str],
        reply: Callable[[str, str], None],
        log: Optional[Callable[[str], None]] = None,
        status_provider: Optional[Callable[[], str]] = None,
        ping_provider: Optional[Callable[[], List[Dict[str, Any]]]] = None,
    ) -> bool:
        """返回是否消费了这条私聊。

        reply(text, log_text)：以私聊发送并记录日志。
        log(text)：仅本地日志（不会发到游戏）。
        status_provider()：info 指令的状态文本；为空时提示暂不可用。
        ping_provider()：ping 指令的玩家延迟列表；为空时提示暂不可用。
        """
        parsed = parse_command(content)
        if parsed is None:
            return False

        if not is_master(sender, masters):
            if not any(str(m).strip() for m in masters):
                if log:
                    log("未配置主人名单，游戏内密钥命令已忽略")
                reply(messages.text("keycmd.no_masters"),
                      "未配置主人名单提示已通过私聊发送")
            return False

        now = time.monotonic()
        if now - self._last.get(sender.lower(), 0.0) < self.cooldown:
            return True
        self._last[sender.lower()] = now

        kind, key = parsed
        if kind == CREAT:
            record = webauth.generate()
            left = webauth.remaining(record)
            minutes, seconds = divmod(left, 60)
            reply(
                messages.text(
                    "keycmd.created", key=record["key"], minutes=minutes,
                    seconds=seconds, time=webauth.expiry_text(record)),
                "新密钥已通过私聊发送",
            )
            return True

        if kind == LISTKEY:
            perm = webauth.permanent()
            record = webauth.current()
            items = []
            if record:
                left = webauth.remaining(record)
                minutes, seconds = divmod(left, 60)
                items.append(messages.text(
                    "keycmd.list_temp", key=record["key"],
                    minutes=minutes, seconds=seconds))
            if perm:
                items.append(messages.text("keycmd.list_perm", perm=perm))
            if not items:
                reply(messages.text("keycmd.list_none"),
                      "无可用密钥提示已通过私聊发送")
            else:
                reply(messages.text("keycmd.list", items="；".join(items)),
                      "密钥列表已通过私聊发送")
            return True

        if kind == HELP:
            # 三段帮助合并为一条私聊：Minecraft 聊天会自动折行，避免连续刷屏
            reply(" ".join((
                messages.text("keycmd.help_keys"),
                messages.text("keycmd.help_teleport"),
                messages.text("keycmd.help_other"),
            )), "内置命令帮助已通过私聊发送")
            return True

        if kind == INFO:
            if status_provider is None:
                reply(messages.text("keycmd.info_unavailable"),
                      "状态查询不可用提示已通过私聊发送")
                return True
            try:
                text = status_provider()
            except Exception as exc:
                if log:
                    log(f"状态查询失败：{exc}")
                reply(messages.text("keycmd.info_unavailable"),
                      "状态查询失败提示已通过私聊发送")
                return True
            reply(text, "运行状态已通过私聊发送")
            return True

        if kind == PING:
            if ping_provider is None:
                reply(messages.text("keycmd.ping_unavailable"),
                      "玩家延迟不可用提示已通过私聊发送")
                return True
            try:
                players = list(ping_provider() or [])
            except Exception as exc:
                if log:
                    log(f"玩家延迟查询失败：{exc}")
                reply(messages.text("keycmd.ping_unavailable"),
                      "玩家延迟查询失败提示已通过私聊发送")
                return True
            if key:
                target = key.strip()
                found = next(
                    (p for p in players
                     if str(p.get("name", "")).casefold() == target.casefold()),
                    None)
                if found is None:
                    reply(messages.text("keycmd.ping_player_missing", name=target),
                          "玩家不在列表提示已通过私聊发送")
                else:
                    reply(messages.text(
                        "keycmd.ping_player",
                        name=found.get("name", target),
                        ping=_ping_text(found.get("ping"))),
                        "玩家延迟已通过私聊发送")
                return True
            if not players:
                reply(messages.text("keycmd.ping_empty"),
                      "无玩家延迟数据提示已通过私聊发送")
                return True
            items = [
                messages.text("keycmd.ping_item",
                              name=p.get("name", "?"),
                              ping=_ping_text(p.get("ping")))
                for p in players
            ]
            reply(messages.text("keycmd.ping_list", count=len(players),
                                items="；".join(items)),
                  f"玩家延迟列表（{len(players)} 人）已通过私聊发送")
            return True

        if kind == GET:
            perm = webauth.permanent()
            record = webauth.current()
            if perm:
                text = messages.text("keycmd.permanent", perm=perm)
                if record:
                    left = webauth.remaining(record)
                    minutes, seconds = divmod(left, 60)
                    text += messages.text(
                        "keycmd.temporary_suffix", key=record["key"],
                        minutes=minutes, seconds=seconds)
                else:
                    text += messages.text("keycmd.no_temporary_suffix")
                reply(text, "密钥已通过私聊发送")
                return True
            if not record:
                reply(messages.text("keycmd.none"),
                      "无有效密钥提示已通过私聊发送")
                return True
            left = webauth.remaining(record)
            minutes, seconds = divmod(left, 60)
            reply(
                messages.text("keycmd.current", key=record["key"],
                              minutes=minutes, seconds=seconds),
                "当前密钥已通过私聊发送",
            )
            return True

        if webauth.is_permanent(key):
            reply(messages.text("keycmd.permanent_renew"),
                  "永久密钥续约提示已通过私聊发送")
            return True

        record = webauth.renew(key)
        if record:
            reply(
                messages.text("keycmd.renew_ok", key=record["key"],
                              time=webauth.expiry_text(record)),
                "续约结果已通过私聊发送",
            )
        else:
            reply(messages.text("keycmd.renew_failed"),
                  "续约失败结果已通过私聊发送")
        return True
