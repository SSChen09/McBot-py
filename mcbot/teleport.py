"""私聊传送点命令：sethome / goto / delhome / listhome / guard / unguard。

传送点不再保存在本地文件：家列表以服务器为准，私聊 listhome 时机器人执行
`/home`，收集服务器返回的家列表并转述给主人。

listhome 流程：
  1. 发送 /home，不执行任何传送；
  2. 在随后的一小段时间内收集服务器返回的系统聊天行；
  3. 解析出家名称后私聊回复（不显示序号）；解析失败时原样转发服务器的文字。

sethome 流程：
  1. 私聊回复，确认开始保存；
  2. /tpa <发送者>，等待服务器把机器人传送到发送者身边；
  3. 到达后 /sethome <名称>，并检查服务器是否返回错误
     （LiteTeleport 等插件会拒绝纯数字名称“无效的家名称”）；
  4. 确认没有报错后 /home home 回到出生点。

goto 流程：
  1. /home <名称>，等待机器人到达该传送点；
  2. /tpahere <发送者>，邀请发送者传送到机器人身边；
  3. 收到对方接受传送的提示后 /home home 回到出生点。

delhome 流程：直接把 /delhome <名称> 交给服务器，不在本地记录任何内容。

guard 流程（定点守护）：
  1. `guard <名称>`：执行 /home <名称>，到达后把落点记成守护坐标；
     也可以 `guard <x> <y> <z> <名称>` 直接指定守护坐标（不先传送）。
  2. 之后每次收到服务器同步的位置，只要离守护坐标超过 64 格，就自动执行
     `/home <名称>` 回去；`unguard` 取消。
  3. 守护状态只保存在内存里：本次运行期间有效，断线重连后仍会生效，程序
     重启后需要重新发 guard。sethome/goto/listhome 流程进行期间暂停判断，
     流程结束后再恢复。

仅主人名单内的玩家可以触发；sethome / goto 流程以 /home home 收尾。
桌面端与 Web 端共用本模块，避免两边行为不一致。
"""
from __future__ import annotations

import math
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Tuple

from . import messages
from .chat_command import clean_text
from .keycmd import is_master

SET_HOME = "sethome"
GOTO = "goto"
DEL_HOME = "delhome"
LIST_HOME = "listhome"
GUARD = "guard"
UNGUARD = "unguard"

MAX_NAME_LENGTH = 32
_COOLDOWN_SECONDS = 2.0
# 定点守护：离守护坐标超过多少格就自动 /home 回去。
_GUARD_RADIUS = 64.0
# 偏离后等多久再发 /home（留出自动登录、服务器同步的时间）。
_GUARD_DELAY = 5.0
# 两次自动返回之间的最小间隔，避免服务器拒绝时刷屏。
_GUARD_COOLDOWN = 15.0
# 传送流程结束后，等这么久再恢复守护判断。
_GUARD_RESUME_DELAY = 3.0
# listhome 一次最多列出多少个家，避免私聊文本过长。
_MAX_LISTED_HOMES = 8
# 私聊单条消息的安全长度（原版 /tell 上限 256 字符）。
_MAX_CHAT_CHARS = 220

_COMMAND_RE = re.compile(
    r"^(sethome|goto|delhome|listhome|guard|unguard)(?:\s+(.+))?$",
    re.IGNORECASE | re.DOTALL)

# 服务器家列表常见的“标签：列表”前缀，例如“你的家：…”。
_LIST_LABEL_RE = re.compile(
    r"^[^:：]{0,40}(?:家|home|homes|传送点|列表)[^:：]{0,20}[:：]\s*",
    re.IGNORECASE)
# 列表项前常见的序号/项目符号，例如“1.”“2、”“(3)”“- ”。
_LIST_MARK_RE = re.compile(
    r"^\s*(?:\(\d{1,3}\)|\d{1,3}[.)、:：]|[-*•·>]+)\s*")
_LIST_SPLIT_RE = re.compile(r"[,，、;；|/]|\s+")
_LIST_TRIM = " \t[]()（）{}<>《》\"'“”‘’：:。.,，、;；!！?？"
# 这些词是列表里的说明文字，不是家名称。
_LIST_NOISE = frozenset({
    "家列表", "传送点", "传送点列表", "列表", "当前", "以下",
    "个", "只", "条", "名", "先", "请", "可以", "使用", "输入",
    "吧", "呢", "哦", "呀", "啦", "嘛", "的", "了", "在", "是", "有",
    "homes", "home list", "list", "current", "your", "your homes",
    "none", "and", "or",
})
_EMPTY_MARKERS = ("还没有", "没有家", "没有传送点", "无家", "空列表",
                  "no homes", "no home", "none")

# 服务器在“别人请求传送到你这里”时给出的提示，不能当成对方接受了邀请。
_TPA_PROMPT_MARKERS = (
    "输入/tpaccept",
    "若想接受",
    "请求传送到你这里",
    "请求传送到你这",
    "想传送到你这里",
)


def parse_command(content: str) -> Optional[Tuple[str, str]]:
    """解析私聊内容，返回 ('sethome'|'goto'|'delhome'|'listhome', 名称)。

    listhome 不需要名称，此时名称为空串；不匹配返回 None。
    """
    text = (content or "").strip()
    if text.startswith("/"):
        text = text[1:].lstrip()
    match = _COMMAND_RE.match(text)
    if not match:
        return None
    kind = match.group(1).lower()
    name = " ".join(match.group(2).split()) if match.group(2) else ""
    return kind, name


def _is_self_echo(text: str, account: str) -> bool:
    """判断是否为机器人自己发出的聊天回显（不能用来判断对方接受）。"""
    stripped = text.lstrip()
    if stripped.startswith("你悄悄对"):
        return True
    low = stripped.lower()
    prefixes = ["[我 ->", "[我->"]
    if account:
        prefixes.append(f"[{account.lower()} ->")
        prefixes.append(f"[{account.lower()}->")
    return any(low.startswith(prefix) for prefix in prefixes)


def _mentions_teleport(text: str, low: str) -> bool:
    return "传送" in text or "teleport" in low or "tpa" in low


def _mentions_accept(text: str, low: str) -> bool:
    return "接受" in text or "accept" in low


def _mentions_deny(text: str, low: str) -> bool:
    return ("拒绝" in text or "denied" in low or "declined" in low
            or "refused" in low)


def _looks_accepted(text: str, sender: str, account: str) -> bool:
    if _is_self_echo(text, account):
        return False
    stripped = text.strip()
    low = stripped.lower()
    if not (_mentions_teleport(stripped, low) and _mentions_accept(stripped, low)):
        return False
    # 别人向机器人发起的 tpa 提示（含“接受”字样），不是对 goto 邀请的回应。
    if any(marker in stripped for marker in _TPA_PROMPT_MARKERS):
        return False
    # 机器人自己作为接受方时，服务器回显“已接受传送请求。”。
    if re.match(r"^(已|成功)?接受了?传送请求", stripped):
        return False
    sender = (sender or "").strip()
    if "你的" in stripped or "您的" in stripped or "你发送的" in stripped:
        return True
    if sender and sender.lower() in low:
        return True
    if "your" in low:
        return True
    return False


def _looks_denied(text: str, sender: str, account: str) -> bool:
    if _is_self_echo(text, account):
        return False
    stripped = text.strip()
    low = stripped.lower()
    if not _mentions_deny(stripped, low):
        return False
    if not _mentions_teleport(stripped, low) and "请求" not in stripped:
        return False
    sender = (sender or "").strip()
    if sender and sender.lower() in low:
        return True
    return ("你的" in stripped or "您的" in stripped or "你发送的" in stripped
            or "your" in low or "你" in stripped)


def _looks_home_set_ok(text: str, account: str) -> bool:
    """服务器对 /sethome 的成功回执。"""
    if _is_self_echo(text, account):
        return False
    stripped = text.strip()
    low = stripped.lower()
    if any(marker in stripped for marker in
           ("已设置", "设置成功", "成功设置", "已创建", "家已保存")):
        return True
    return "home" in low and ("set" in low or "created" in low)


def _looks_home_set_failed(text: str, account: str) -> bool:
    """服务器对 /sethome 的失败回执（无效名称、已存在、花费不足等）。"""
    if _is_self_echo(text, account):
        return False
    stripped = text.strip()
    low = stripped.lower()
    if "无效的家名称" in stripped or "家名称已存在" in stripped:
        return True
    return "错误" in stripped or "error" in low or "invalid" in low


def _looks_home_missing(text: str) -> bool:
    """服务器提示“家不存在”，说明该名称在服务器上不存在。"""
    low = text.lower()
    has_missing = ("不存在" in text or "找不到" in text or "未找到" in text
                   or "没有名为" in text or "没有叫" in text
                   or "does not exist" in low or "doesn't exist" in low
                   or "dont exist" in low or "unknown home" in low)
    return has_missing and ("家" in text or "home" in low or "传送点" in text)


# 服务器“传送成功”的提示，不能被当成家列表/家不存在。
_TELEPORT_OK_MARKERS = (
    "传送到", "传送至", "正在传送", "已传送", "已将你传送", "传送成功",
)


def _looks_like_home_list(text: str, account: str) -> bool:
    """判断一行是否是服务器返回的家列表（如“家：home, du, dongbu”）。

    有些服务器 /home <不存在的名称> 不直接说“不存在”，而是把家列表发出来；
    此时列表里没有目标名称，同样可以判定该传送点不存在。
    """
    if _is_self_echo(text, account):
        return False
    if "悄悄对" in text or "悄悄话" in text:
        return False
    stripped = text.strip()
    if not stripped:
        return False
    low = stripped.lower()
    if not ("家" in stripped or "home" in low or "传送点" in stripped):
        return False
    if any(marker in stripped for marker in
           ("接受", "拒绝", "请求", "tpahere", "/tpa")):
        return False
    if any(marker in stripped for marker in _TELEPORT_OK_MARKERS):
        return False
    if _LIST_LABEL_RE.match(stripped) or _LIST_MARK_RE.match(stripped):
        return True
    parts = [part for part in _LIST_SPLIT_RE.split(stripped) if part.strip()]
    return len(parts) >= 2


def _is_home_missing_reply(text: str, account: str, target: str) -> bool:
    """服务器回执是否表明 target 这个家不存在。"""
    if _looks_home_missing(text):
        return True
    if not _looks_like_home_list(text, account):
        return False
    names = parse_home_names([text])
    if not names:
        return False
    wanted = (target or "").strip().casefold()
    return all(name.casefold() != wanted for name in names)


def _fmt_coord(value: float) -> str:
    """坐标显示：整数不带小数点，其余保留一位小数。"""
    number = float(value)
    return f"{number:.0f}" if number.is_integer() else f"{number:.1f}"


def _distance_to(guard: "_Guard", x: float, y: float, z: float) -> float:
    dx, dy, dz = guard.x - x, guard.y - y, guard.z - z
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def _split_guard_target(
    text: str,
) -> Tuple[Optional[Tuple[float, float, float]], str, str]:
    """解析 guard 的参数。

    返回 ``(坐标或 None, 家名称, 错误码)``；错误码为空表示成功，
    ``coords`` 表示坐标不是数字，``usage`` 表示参数个数不对。
    """
    tokens = text.split()
    if len(tokens) >= 4:
        try:
            numbers = [float(token) for token in tokens[:3]]
        except ValueError:
            return None, "", "coords"
        if len(tokens) != 4:
            return None, "", "usage"
        if not all(math.isfinite(value) for value in numbers):
            return None, "", "coords"
        return (numbers[0], numbers[1], numbers[2]), tokens[3], ""
    if len(tokens) == 3:
        try:
            numbers = [float(token) for token in tokens]
        except ValueError:
            pass
        else:
            if all(math.isfinite(value) for value in numbers):
                return None, "", "usage"
    return None, text, ""


def _looks_like_home_line(
    text: str, account: str, continuation: bool = False
) -> bool:
    """判断一行系统消息是否可能是服务器返回的家列表。

    continuation=True 表示列表已经开始了，此时像“2. 矿洞”这种不带
    “家”字样的后续行也要收进来。
    """
    if _is_self_echo(text, account):
        return False
    if "悄悄对" in text or "悄悄话" in text:
        return False
    stripped = text.lstrip()
    if stripped.startswith("<") or "»" in text:
        return False
    low = text.lower()
    if not ("家" in text or "home" in low or "传送点" in text):
        if not (continuation and _LIST_MARK_RE.match(stripped)):
            return False
    # 传送请求/接受/拒绝之类的提示不是家列表。
    if any(marker in text for marker in
           ("接受", "拒绝", "请求", "tpahere", "/tpa")):
        return False
    return True


def _clean_name(token: str) -> str:
    token = token.strip(_LIST_TRIM)
    token = _LIST_MARK_RE.sub("", token).strip(_LIST_TRIM)
    return token


def _is_home_name(token: str) -> bool:
    if not token or len(token) > MAX_NAME_LENGTH:
        return False
    if token.isdigit():
        return False
    low = token.lower()
    if low in _LIST_NOISE or token in _LIST_NOISE:
        return False
    # 句子语气词/说明性文字（“设置一个吧”“共 2 个”）不是家名称。
    if token[-1] in "吧呢哦呀啦嘛":
        return False
    if any(word in token for word in
           ("列表", "没有", "不存在", "错误", "失败", "成功", "设置",
            "传送点", "当前", "共", "先", "请", "使用", "输入")):
        return False
    if not any(ch.isalnum() or ord(ch) > 127 for ch in token):
        return False
    return True


def parse_home_names(lines: Iterable[str]) -> List[str]:
    """从服务器回执中解析家名称，保持出现顺序并去重。

    兼容常见格式：
      - ``你的家：家，矿洞，农场``
      - ``你的家列表: 1. 家 2. 矿洞``
      - ``Homes: home, mine``
      - 多行列表 ``1. 家`` / ``2. 矿洞``
    """
    names: List[str] = []
    seen = set()
    for raw in lines:
        line = clean_text(raw)
        if not line:
            continue
        body = _LIST_LABEL_RE.sub("", line, count=1)
        body = body.strip().strip("[]()（）{}<>《》")
        for part in _LIST_SPLIT_RE.split(body):
            token = _clean_name(part)
            if not _is_home_name(token):
                continue
            key = token.casefold()
            if key in seen:
                continue
            seen.add(key)
            names.append(token)
    return names


def format_home_list(names: Iterable[str], limit: int = _MAX_LISTED_HOMES) -> str:
    """把服务器家名称格式化成一条便于私聊阅读的列表（不显示序号）。"""
    ordered: List[str] = []
    seen = set()
    for name in names:
        key = str(name).casefold()
        if key in seen:
            continue
        seen.add(key)
        ordered.append(str(name))
    if not ordered:
        return messages.text("teleport.home_empty")
    shown = ordered[:limit]
    parts = "、".join(shown)
    if len(ordered) > limit:
        parts += messages.text("teleport.home_list_more", count=len(ordered))
    return _fit_chat(messages.text(
        "teleport.home_list", count=len(ordered), items=parts))


def _fit_chat(text: str, limit: int = _MAX_CHAT_CHARS) -> str:
    """保证私聊文本不超过服务器的长度上限。"""
    return text if len(text) <= limit else text[: limit - 1] + "…"


@dataclass
class _Job:
    kind: str
    sender: str
    name: str
    stage: str
    token: int
    send_command: Callable[[str], None]
    reply: Callable[[str, str], None]
    log: Callable[[str], None]
    timer: Optional[threading.Timer] = None
    lines: List[str] = field(default_factory=list)


@dataclass
class _Guard:
    """一个账号的定点守护状态（只保存在内存里）。"""

    name: str
    x: float
    y: float
    z: float
    send_command: Callable[[str], None]
    log: Callable[[str], None]
    radius: float
    delay: float
    cooldown: float
    returning: bool = False
    last_attempt: float = 0.0
    token: int = 0
    timer: Optional[threading.Timer] = None


class TeleportService:
    """按账号维护一条传送流程的状态机，可被多个线程安全调用。"""

    def __init__(
        self,
        *,
        timeout_tpa: float = 60.0,
        timeout_home: float = 30.0,
        timeout_accept: float = 90.0,
        timeout_saving: float = 3.0,
        timeout_list: float = 3.0,
        list_quiet: float = 0.6,
        return_delay: float = 1.0,
        cooldown: float = _COOLDOWN_SECONDS,
        guard_radius: float = _GUARD_RADIUS,
        guard_delay: float = _GUARD_DELAY,
        guard_cooldown: float = _GUARD_COOLDOWN,
        guard_resume_delay: float = _GUARD_RESUME_DELAY,
    ) -> None:
        self.timeout_tpa = timeout_tpa
        self.timeout_home = timeout_home
        self.timeout_accept = timeout_accept
        self.timeout_saving = timeout_saving
        self.timeout_list = timeout_list
        self.list_quiet = list_quiet
        self.return_delay = return_delay
        self.cooldown = cooldown
        self.guard_radius = guard_radius
        self.guard_delay = guard_delay
        self.guard_cooldown = guard_cooldown
        self.guard_resume_delay = guard_resume_delay
        self._jobs: Dict[str, _Job] = {}
        self._guards: Dict[str, _Guard] = {}
        self._last_pos: Dict[str, Tuple[float, float, float]] = {}
        self._last: Dict[str, float] = {}
        self._token = 0
        self._lock = threading.RLock()

    # ---- 私聊命令入口 ----

    def handle(
        self,
        account: str,
        sender: str,
        content: str,
        masters: Iterable[str],
        send_command: Callable[[str], None],
        reply: Optional[Callable[[str, str], None]] = None,
        log: Optional[Callable[[str], None]] = None,
    ) -> bool:
        """返回是否消费了这条私聊（与 KeyCommandHandler 约定一致）。"""
        parsed = parse_command(content)
        if parsed is None:
            return False

        def _reply(text: str, log_text: str = "") -> None:
            if reply:
                try:
                    reply(text, log_text or text)
                except Exception:
                    pass

        def _log(text: str) -> None:
            if log:
                try:
                    log(text)
                except Exception:
                    pass

        if not is_master(sender, masters):
            if not any(str(m).strip() for m in masters):
                _log("未配置主人名单，传送点命令已忽略")
            return False

        kind, name = parsed

        if kind == UNGUARD:
            return self._stop_guard(account, _reply, _log)
        if kind == GUARD:
            return self._start_guard(
                account, sender, name or "", send_command, _reply, _log)

        # listhome 向服务器要家列表；不占用冷却，但要等服务器回执。
        if kind == LIST_HOME:
            with self._lock:
                if account in self._jobs:
                    _reply(messages.text("teleport.busy"),
                           "传送流程占用提示已通过私聊发送")
                    return True
                job = self._new_job(
                    account, LIST_HOME, sender, "", "wait_list",
                    send_command, reply, log)
            if not self._send(job, "home"):
                self._drop(account, job)
                _reply(messages.text("teleport.home_failed"),
                       "home 发送失败提示已通过私聊发送")
                return True
            _log("🧭 listhome：已执行 /home 获取服务器家列表")
            self._arm(account, job, self.timeout_list, "wait_list")
            return True

        if not name:
            _reply(messages.text("teleport.usage"),
                   "用法提示已通过私聊发送")
            return True
        if len(name) > MAX_NAME_LENGTH:
            _reply(messages.text("teleport.name_too_long", limit=MAX_NAME_LENGTH),
                   "名称过长提示已通过私聊发送")
            return True
        if any(ch.isspace() for ch in name):
            _reply(messages.text("teleport.name_space"),
                   "名称包含空格提示已通过私聊发送")
            return True

        sender = str(sender).strip()
        now = time.monotonic()
        if now - self._last.get(sender.lower(), 0.0) < self.cooldown:
            return True
        self._last[sender.lower()] = now

        with self._lock:
            if account in self._jobs:
                _reply(messages.text("teleport.busy"),
                       "传送流程占用提示已通过私聊发送")
                return True

            if kind == DEL_HOME:
                return self._delete_home(name, send_command, _reply, _log)

            if kind == SET_HOME:
                job = self._new_job(
                    account, SET_HOME, sender, name, "wait_tpa",
                    send_command, reply, log)
                if not self._send(job, f"tpa {sender}"):
                    self._drop(account, job)
                    _reply(messages.text("teleport.tpa_failed"),
                           "tpa 发送失败提示已通过私聊发送")
                    return True
                _log(f"🧭 保存传送点「{name}」：已向 {sender} 发送 tpa")
                _reply(messages.text("teleport.sethome_started", name=name),
                       f"已开始保存传送点「{name}」")
                self._arm(account, job, self.timeout_tpa, "wait_tpa")
                return True

            job = self._new_job(
                account, GOTO, sender, name, "wait_home",
                send_command, reply, log)
            if not self._send(job, f"home {name}"):
                self._drop(account, job)
                _reply(messages.text("teleport.home_failed"),
                       "home 发送失败提示已通过私聊发送")
                return True
            _log(f"🧭 前往传送点「{name}」：已向 {sender} 发送 home {name}")
            _reply(messages.text("teleport.goto_started", name=name),
                   f"已开始前往传送点「{name}」")
            self._arm(account, job, self.timeout_home, "wait_home")
            return True

    def _start_guard(
        self,
        account: str,
        sender: str,
        text: str,
        send_command: Callable[[str], None],
        reply: Callable[[str, str], None],
        log: Callable[[str], None],
    ) -> bool:
        """guard 命令：前往某个家并在那里定点守护，或直接绑定坐标。"""
        text = text.strip()
        if not text:
            return self._show_guard(account, reply)
        coords, target, error = _split_guard_target(text)
        if error:
            key = ("teleport.guard_usage" if error == "usage"
                   else "teleport.guard_bad_coords")
            reply(messages.text(key), "guard 用法提示已通过私聊发送")
            return True
        target = target.strip()
        if not target:
            reply(messages.text("teleport.guard_usage"),
                  "guard 用法提示已通过私聊发送")
            return True
        if len(target) > MAX_NAME_LENGTH:
            reply(messages.text("teleport.name_too_long", limit=MAX_NAME_LENGTH),
                  "名称过长提示已通过私聊发送")
            return True
        if any(ch.isspace() for ch in target):
            reply(messages.text("teleport.name_space"),
                  "名称包含空格提示已通过私聊发送")
            return True

        with self._lock:
            guard = self._guards.get(account)
            if guard is not None:
                reply(messages.text("teleport.guard_already", name=guard.name),
                      "已在定点守护提示已通过私聊发送")
                return True
            if account in self._jobs:
                reply(messages.text("teleport.busy"),
                      "传送流程占用提示已通过私聊发送")
                return True

            if coords is None:
                # 先去这个家，到达后用落点当守护坐标。
                job = self._new_job(
                    account, GUARD, sender, target, "wait_guard",
                    send_command, reply, log)
                if not self._send(job, f"home {target}"):
                    self._drop(account, job)
                    reply(messages.text("teleport.home_failed"),
                          "home 发送失败提示已通过私聊发送")
                    return True
                log(f"🧭 定点守护：先前往传送点「{target}」")
                reply(messages.text("teleport.guard_going", name=target),
                      f"正在前往传送点「{target}」")
                self._arm(account, job, self.timeout_home, "wait_guard")
                return True

            guard = _Guard(
                name=target, x=coords[0], y=coords[1], z=coords[2],
                send_command=send_command, log=log,
                radius=self.guard_radius, delay=self.guard_delay,
                cooldown=self.guard_cooldown)
            self._guards[account] = guard
            log(f"🧭 定点守护：已绑定传送点「{target}」坐标 "
                f"({_fmt_coord(coords[0])}, {_fmt_coord(coords[1])}, "
                f"{_fmt_coord(coords[2])})")
            reply(messages.text(
                      "teleport.guard_armed", name=target,
                      x=_fmt_coord(coords[0]), y=_fmt_coord(coords[1]),
                      z=_fmt_coord(coords[2]),
                      radius=_fmt_coord(self.guard_radius)),
                  f"已绑定传送点「{target}」的守护坐标")
            self._evaluate_guard(account)
            return True

    def _stop_guard(
        self,
        account: str,
        reply: Callable[[str, str], None],
        log: Callable[[str], None],
    ) -> bool:
        """unguard：取消守护，也取消尚未到达的 guard 流程。"""
        with self._lock:
            guard = self._guards.pop(account, None)
            job = self._jobs.get(account)
            pending = job is not None and job.kind == GUARD
            if pending:
                self._drop(account, job)
            if guard is not None:
                self._cancel_guard_timer(guard)
                log(f"🧭 已取消传送点「{guard.name}」的定点守护")
                reply(messages.text("teleport.unguard_done"),
                      "已取消定点守护")
            elif pending:
                log("🧭 已取消尚未开始的定点守护")
                reply(messages.text("teleport.unguard_done"),
                      "已取消尚未开始的定点守护")
            else:
                reply(messages.text("teleport.unguard_none"),
                      "没有定点守护提示已通过私聊发送")
            return True

    def _show_guard(
        self,
        account: str,
        reply: Callable[[str, str], None],
    ) -> bool:
        with self._lock:
            guard = self._guards.get(account)
            if guard is None:
                reply(messages.text("teleport.guard_status_none"),
                      "定点守护状态已通过私聊发送")
                return True
            pos = self._last_pos.get(account)
            distance = ("未知" if pos is None
                        else f"{_distance_to(guard, *pos):.0f}")
            reply(_fit_chat(messages.text(
                      "teleport.guard_status", name=guard.name,
                      x=_fmt_coord(guard.x), y=_fmt_coord(guard.y),
                      z=_fmt_coord(guard.z),
                      radius=_fmt_coord(guard.radius), distance=distance)),
                  "定点守护状态已通过私聊发送")
            return True

    def _delete_home(
        self,
        name: str,
        send_command: Callable[[str], None],
        reply: Callable[[str, str], None],
        log: Callable[[str], None],
    ) -> bool:
        """让服务器删除家：本地不保存任何记录，删除失败由服务器提示。"""
        try:
            send_command(f"delhome {name}")
        except Exception as exc:  # send_command 由 GUI/Web 注入，可能抛异常
            log(f"❌ 删除传送点「{name}」失败：{exc}")
            reply(messages.text("teleport.delhome_failed"),
                  "delhome 发送失败提示已通过私聊发送")
            return True
        log(f"🧭 已让服务器删除传送点「{name}」")
        reply(_fit_chat(messages.text("teleport.delhome_done", name=name)),
              f"已删除传送点「{name}」")
        return True

    # ---- 客户端事件 ----

    def on_teleport(self, account: str, x: float, y: float, z: float) -> None:
        """客户端位置被服务器同步（/tpa 或 /home 生效）时调用。"""
        with self._lock:
            self._last_pos[account] = (x, y, z)
            job = self._jobs.get(account)
            if job is None:
                self._evaluate_guard(account)
                return
            if job.kind == SET_HOME and job.stage == "wait_tpa":
                job.stage = "saving"
                self._cancel_timer(job)
                if not self._send(job, f"sethome {job.name}"):
                    self._drop(account, job)
                    job.reply(messages.text("teleport.sethome_send_failed"),
                              "sethome 发送失败提示已通过私聊发送")
                    self._home_now(job)
                    return
                job.log(f"📍 已到达 {job.sender} 的位置，执行 sethome {job.name}")
                # 等服务器的回执：失败（如“无效的家名称”）时如实告知，
                # 成功或没有报错时才确认保存并返回出生点。
                self._arm(account, job, self.timeout_saving, "saving")
            elif job.kind == GOTO and job.stage == "wait_home":
                job.stage = "wait_accept"
                self._cancel_timer(job)
                if not self._send(job, f"tpahere {job.sender}"):
                    self._drop(account, job)
                    job.reply(messages.text("teleport.tpahere_failed"),
                              "tpahere 发送失败提示已通过私聊发送")
                    self._home_now(job)
                    return
                job.log(f"📍 已到达传送点「{job.name}」，已向 {job.sender} 发送 tpahere")
                job.reply(messages.text(
                              "teleport.invite_sent", name=job.name),
                          f"已向 {job.sender} 发送传送邀请")
                self._arm(account, job, self.timeout_accept, "wait_accept")
            elif job.kind == GUARD and job.stage == "wait_guard":
                self._activate_guard(account, job, x, y, z)

    def _activate_guard(
        self,
        account: str,
        job: _Job,
        x: float,
        y: float,
        z: float,
    ) -> None:
        """guard 流程到达目标家：把落点记成守护坐标并开始守护。"""
        self._drop(account, job)
        self._guards[account] = _Guard(
            name=job.name, x=x, y=y, z=z,
            send_command=job.send_command, log=job.log,
            radius=self.guard_radius, delay=self.guard_delay,
            cooldown=self.guard_cooldown)
        job.log(f"🛡 已到达传送点「{job.name}」，坐标 "
                f"({_fmt_coord(x)}, {_fmt_coord(y)}, {_fmt_coord(z)})，开始定点守护")
        job.reply(messages.text(
                      "teleport.guard_started", name=job.name,
                      radius=_fmt_coord(self.guard_radius)),
                  f"已开始守护传送点「{job.name}」")

    def on_chat(self, account: str, text: str) -> None:
        """所有聊天行都会经过这里，用于识别服务器回执与传送邀请的回应。"""
        with self._lock:
            job = self._jobs.get(account)
            if job is None:
                return
            if job.kind == LIST_HOME and job.stage == "wait_list":
                line = clean_text(text)
                if not line or not _looks_like_home_line(
                        line, account, continuation=bool(job.lines)):
                    return
                if not job.lines or job.lines[-1] != line:
                    job.lines.append(line)
                # 每收到一行就顺延静默计时，等服务器把列表发完。
                self._arm(account, job, self.list_quiet, "wait_list")
                return
            if job.kind == SET_HOME and job.stage == "saving":
                if _looks_home_set_failed(text, account):
                    reason = " ".join(text.split())
                    self._drop(account, job)
                    job.log(f"❌ 保存传送点「{job.name}」失败：{reason}")
                    job.reply(messages.text(
                                  "teleport.save_rejected",
                                  name=job.name, reason=reason),
                              "保存失败提示已通过私聊发送")
                    self._home_now(job)
                    return
                if _looks_home_set_ok(text, account):
                    self._confirm_saved(account, job)
                return
            if job.kind == GUARD and job.stage == "wait_guard":
                if _is_home_missing_reply(text, account, job.name):
                    self._drop(account, job)
                    job.log(f"❌ 服务器上不存在传送点「{job.name}」")
                    job.reply(messages.text(
                                  "teleport.server_missing", name=job.name),
                              "服务器缺少传送点提示已通过私聊发送")
                return
            if job.kind != GOTO:
                return
            if job.stage == "wait_home":
                if _is_home_missing_reply(text, account, job.name):
                    self._drop(account, job)
                    job.log(f"❌ 服务器上不存在传送点「{job.name}」")
                    job.reply(messages.text(
                                  "teleport.server_missing", name=job.name),
                              "服务器缺少传送点提示已通过私聊发送")
                    self._home_now(job)
                return
            if job.stage != "wait_accept":
                return
            if _looks_denied(text, job.sender, account):
                self._drop(account, job)
                job.log(f"🚫 {job.sender} 拒绝了传送邀请")
                job.reply(messages.text("teleport.invite_denied"),
                          "拒绝结果已通过私聊发送")
                self._home_now(job)
                return
            if _looks_accepted(text, job.sender, account):
                job.stage = "return_home"
                self._cancel_timer(job)
                job.log(f"✅ {job.sender} 已接受传送邀请")
                job.reply(messages.text("teleport.invite_accepted"),
                          "接受结果已通过私聊发送")
                self._arm(account, job, self.return_delay, "return_home")

    def cancel(self, account: str, reason: str = "") -> None:
        """账号断开或主动取消时清理流程（不发送任何游戏命令）。

        定点守护本身保留：重连后仍会生效，只暂停它的定时器。
        """
        with self._lock:
            job = self._jobs.pop(account, None)
            if job is not None:
                self._cancel_timer(job)
                if reason:
                    job.log(f"传送流程已取消：{reason}")
            guard = self._guards.get(account)
            if guard is not None:
                self._cancel_guard_timer(guard)
                guard.returning = False
                guard.last_attempt = 0.0

    def shutdown(self) -> None:
        """停止所有定时器（主要用于测试与进程退出）。"""
        with self._lock:
            for job in list(self._jobs.values()):
                self._cancel_timer(job)
            for guard in list(self._guards.values()):
                self._cancel_guard_timer(guard)
            self._jobs.clear()
            self._guards.clear()
            self._last_pos.clear()

    # ---- 内部实现 ----

    def _new_job(
        self,
        account: str,
        kind: str,
        sender: str,
        name: str,
        stage: str,
        send_command: Callable[[str], None],
        reply: Optional[Callable[[str, str], None]],
        log: Optional[Callable[[str], None]],
    ) -> _Job:
        self._token += 1
        job = _Job(
            kind=kind,
            sender=sender,
            name=name,
            stage=stage,
            token=self._token,
            send_command=send_command,
            reply=reply if reply is not None else (lambda text, log_text="": None),
            log=log if log is not None else (lambda text: None),
        )
        self._jobs[account] = job
        return job

    def _send(self, job: _Job, command: str) -> bool:
        try:
            job.send_command(command)
            return True
        except Exception as exc:
            job.log(f"❌ 发送 /{command} 失败：{exc}")
            return False

    def _home_now(self, job: _Job) -> None:
        if self._send(job, "home home"):
            job.log("🏠 已执行 home home 回到出生点")

    def _confirm_saved(self, account: str, job: _Job) -> None:
        """确认传送点已保存，并安排回出生点。"""
        job.stage = "return_home"
        self._cancel_timer(job)
        job.log(f"✅ 传送点「{job.name}」已保存")
        job.reply(messages.text("teleport.saved_done", name=job.name),
                  f"传送点「{job.name}」已保存")
        self._arm(account, job, self.return_delay, "return_home")

    def _finish_list(self, account: str, job: _Job) -> None:
        """把收集到的服务器回执解析成家列表并私聊回复。"""
        self._drop(account, job)
        joined = "；".join(job.lines)
        # 先识别“你还没有家”这类空列表提示，避免把整句话当成家名称。
        if any(marker in joined.lower() for marker in _EMPTY_MARKERS):
            text = messages.text("teleport.home_empty")
            job.log("🧭 listhome：服务器上没有家")
        else:
            names = parse_home_names(job.lines)
            if names:
                text = format_home_list(names)
                job.log(f"🧭 listhome：服务器返回 {len(names)} 个家")
            elif job.lines:
                text = messages.text("teleport.home_list_raw", items=joined)
                job.log("🧭 listhome：未能解析家列表，已原样转发服务器回执")
            else:
                text = messages.text("teleport.home_list_timeout")
                job.log("⌛ listhome：未收到服务器家列表")
        job.reply(_fit_chat(text), "服务器家列表已通过私聊发送")

    def _arm(self, account: str, job: _Job, seconds: float, stage: str) -> None:
        self._cancel_timer(job)
        timer = threading.Timer(
            max(0.0, seconds), self._on_timeout, args=(account, job.token, stage))
        timer.daemon = True
        job.timer = timer
        timer.start()

    @staticmethod
    def _cancel_timer(job: _Job) -> None:
        if job.timer is not None:
            job.timer.cancel()
            job.timer = None

    def _drop(self, account: str, job: _Job) -> None:
        self._cancel_timer(job)
        if self._jobs.get(account) is job:
            self._jobs.pop(account, None)
        # 传送流程结束后再恢复定点守护判断，避免流程中途被自动返回打断。
        if self._guards.get(account) is not None:
            self._schedule_guard_check(account, self.guard_resume_delay)

    # ---- 定点守护内部实现 ----

    def _evaluate_guard(self, account: str) -> None:
        """按最近一次服务器同步的位置，判断是否需要自动返回守护点。"""
        guard = self._guards.get(account)
        pos = self._last_pos.get(account)
        if guard is None or pos is None:
            return
        distance = _distance_to(guard, *pos)
        if distance <= guard.radius:
            if guard.returning:
                guard.returning = False
                guard.log(f"✅ 已回到传送点「{guard.name}」附近"
                          f"（{distance:.0f} 格）")
            return
        now = time.monotonic()
        if now - guard.last_attempt < guard.cooldown:
            return
        guard.returning = True
        guard.last_attempt = now
        guard.log(f"⚠ 离传送点「{guard.name}」{distance:.0f} 格，"
                  f"超过 {guard.radius:.0f} 格，准备自动返回")
        self._schedule_guard_return(account, guard)

    def _schedule_guard_check(self, account: str, seconds: float) -> None:
        guard = self._guards.get(account)
        if guard is None:
            return
        self._cancel_guard_timer(guard)
        guard.token += 1
        token = guard.token
        timer = threading.Timer(
            max(0.0, seconds), self._guard_tick, args=(account, token))
        timer.daemon = True
        guard.timer = timer
        timer.start()

    def _schedule_guard_return(self, account: str, guard: _Guard) -> None:
        self._cancel_guard_timer(guard)
        guard.token += 1
        token = guard.token
        timer = threading.Timer(
            max(0.0, guard.delay), self._guard_return, args=(account, token))
        timer.daemon = True
        guard.timer = timer
        timer.start()

    def _guard_tick(self, account: str, token: int) -> None:
        with self._lock:
            guard = self._guards.get(account)
            if guard is None or guard.token != token:
                return
            guard.timer = None
            if account in self._jobs:
                return
            self._evaluate_guard(account)

    def _guard_return(self, account: str, token: int) -> None:
        with self._lock:
            guard = self._guards.get(account)
            if guard is None or guard.token != token:
                return
            guard.timer = None
            if account in self._jobs:
                self._schedule_guard_check(account, self.guard_resume_delay)
                return
            pos = self._last_pos.get(account)
            if pos is not None and _distance_to(guard, *pos) <= guard.radius:
                guard.returning = False
                return
            try:
                guard.send_command(f"home {guard.name}")
            except Exception as exc:  # 发送通道可能已随断线失效
                guard.returning = False
                guard.log(f"❌ 自动返回传送点「{guard.name}」失败：{exc}")
                return
            guard.last_attempt = time.monotonic()
            guard.log(f"🏠 离传送点「{guard.name}」过远，"
                      f"已执行 home {guard.name}")

    @staticmethod
    def _cancel_guard_timer(guard: _Guard) -> None:
        if guard.timer is not None:
            guard.timer.cancel()
            guard.timer = None

    def _on_timeout(self, account: str, token: int, stage: str) -> None:
        with self._lock:
            job = self._jobs.get(account)
            if job is None or job.token != token or job.stage != stage:
                return
            self._cancel_timer(job)
            if stage == "return_home":
                self._drop(account, job)
                self._home_now(job)
                return
            if stage == "saving":
                self._confirm_saved(account, job)
                return
            if stage == "wait_list":
                self._finish_list(account, job)
                return
            if stage == "wait_guard":
                self._drop(account, job)
                job.log(f"⌛ 前往守护传送点「{job.name}」超时")
                job.reply(messages.text(
                              "teleport.timeout_home", name=job.name),
                          "定点守护前往超时提示已通过私聊发送")
                self._home_now(job)
                return
            if stage == "wait_tpa":
                self._drop(account, job)
                job.log(f"⌛ 等待 /tpa 生效超时（{job.name}）")
                job.reply(messages.text(
                              "teleport.timeout_tpa", name=job.name),
                          "保存传送点超时提示已通过私聊发送")
            elif stage == "wait_home":
                self._drop(account, job)
                job.log(f"⌛ 等待 /home 生效超时（{job.name}）")
                job.reply(messages.text(
                              "teleport.timeout_home", name=job.name),
                          "传送点到达超时提示已通过私聊发送")
                self._home_now(job)
            elif stage == "wait_accept":
                self._drop(account, job)
                job.log(f"⌛ 等待 {job.sender} 接受传送邀请超时")
                job.reply(messages.text("teleport.timeout_accept"),
                          "等待接受超时提示已通过私聊发送")
                self._home_now(job)
