"""机器人游戏内回复文案（默认文案表 + 可自定义覆盖）。

这里是机器人通过私聊「说」出去的全部默认句子。三种改法任选：
1. 桌面端顶栏「文案」→ 下载文案 / 上传文案（推荐，保存即生效、无需重启）；
2. Web 控制台「游戏内回复文案」卡片 → 下载 / 上传 / 恢复默认；
3. 直接改本文件的 TEXTS（改完重启），或手工编辑根目录的 messages.json。

自定义只覆盖改过的键，保存在项目根目录的 messages.json，
删除该文件即可恢复默认；未知键名、空文案、含换行的文案会被拒绝。
日志、GUI/Web 界面文案不在此文件内。

写法说明：
- 每行是 "键": "文案"，键名不要改（代码靠它取句子）。
- 文案里的 {name}、{command} 等是占位符，会被替换成实际内容；
  删除占位符可以，但不要写错花括号，否则这一句会原样发出。
- 想换措辞、加颜文字、改成别的语言都可以，只要保留必要的占位符。

占位符一览：
  {name}    传送点名称 / 玩家名
  {reason}  服务器返回的失败原因
  {command} 执行的指令
  {error}   发送指令时的异常信息
  {lines}   服务器回执（多行用 | 连接）
  {perm}    永久密钥
  {key}     临时密钥
  {minutes} {seconds} 剩余时间
  {time}    到期时间文本
  {count}   数量
  {items}   传送点列表文本
  {limit}   名称长度上限
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
from pathlib import Path
from typing import Any, Dict, List, Tuple


BASE_DIR = Path(__file__).resolve().parent.parent
OVERRIDE_FILE = BASE_DIR / "messages.json"
_LOCK = threading.RLock()
_current: Dict[str, str] = {}


TEXTS: Dict[str, str] = {
    # ---- 传送点：sethome / goto / delhome / listhome / guard ----
    "teleport.usage": (
        "喵？用法：sethome <名称>、goto <名称>、delhome <名称>、"
        "listhome 看家列表、guard <名称> 定点守护、unguard 取消～"
    ),
    "teleport.name_too_long": "喵呜，名字太长啦（最多 {limit} 个字符），本喵记不住！",
    "teleport.name_space": "喵？名字里不能带空格，换一个吧（例如 sethome 家）。",
    "teleport.busy": "喵…上一个传送流程还在进行中呢，稍等一下再叫本喵嘛。",
    "teleport.tpa_failed": "喵呜，/tpa 发送失败，过一会儿再试试吧。",
    "teleport.sethome_started": (
        "喵～本喵正跑向主人，去保存传送点「{name}」，"
        "快接受传送请求嘛 (｡･ω･｡)ﾉ"
    ),
    "teleport.home_failed": "喵呜，/home 发送失败，稍后再试试喵。",
    "teleport.goto_started": (
        "喵～本喵出发去传送点「{name}」啦，跟紧本喵！"
    ),
    "teleport.delhome_failed": "喵呜，/delhome 发送失败，稍后再试试喵。",
    "teleport.delhome_done": (
        "喵！已经让服务器删除传送点「{name}」啦～"
        "发送 listhome 可以看看还剩哪些喵。"
    ),
    "teleport.sethome_send_failed": "喵呜，/sethome 发送失败，这次保存取消啦。",
    "teleport.tpahere_failed": "喵呜，/tpahere 发送失败，本喵先回出生点啦。",
    "teleport.invite_sent": (
        "喵！本喵到传送点「{name}」啦，"
        "传送邀请已经发出，主人快接受 (ฅ^•ﻌ•^ฅ)"
    ),
    "teleport.save_rejected": "呜…保存传送点「{name}」失败喵：{reason}",
    "teleport.server_missing": (
        "喵？服务器上没有名为「{name}」的传送点，"
        "主人重新私聊 sethome {name} 存一下吧。"
    ),
    "teleport.invite_denied": "喵…传送邀请被拒绝啦，本喵先回出生点 (´･ω･`)",
    "teleport.invite_accepted": "喵～已收到你的回应，本喵这就回出生点啦 (｡•ᴗ•｡)",
    "teleport.saved_done": (
        "喵！本喵到你身边啦，传送点「{name}」已保存，现在回出生点～"
    ),
    "teleport.timeout_tpa": "喵…没等到传送确认，保存传送点「{name}」已取消啦。",
    "teleport.timeout_home": "喵…没到达传送点「{name}」，这次传送取消啦。",
    "teleport.timeout_accept": "喵…等待回应超时啦，本喵先回出生点 (｡•́︿•̀｡)",
    "teleport.home_empty": (
        "喵…服务器上说本喵还没有家呢，主人先私聊 sethome <名称> 存一个吧 (=^･ω･^=)"
    ),
    "teleport.home_list": "本喵在服务器上看到 {count} 个家：{items} 喵～",
    "teleport.home_list_more": "；…等 {count} 个",
    "teleport.home_list_raw": "喵，服务器说：{items}",
    "teleport.home_list_timeout": "喵…本喵问了服务器，但没等到家列表回应，晚点再试试吧。",
    "teleport.guard_going": (
        "喵～本喵先去传送点「{name}」，到了就在那里守着，"
        "离远了会自己回来 (ฅ^•ﻌ•^ฅ)"
    ),
    "teleport.guard_started": (
        "喵！本喵已在传送点「{name}」守着了，"
        "偏离超过 {radius} 格就会自动 /home 回来～"
    ),
    "teleport.guard_armed": (
        "喵～已把坐标 ({x}, {y}, {z}) 设为传送点「{name}」的守护点，"
        "偏离超过 {radius} 格就自动回去～"
    ),
    "teleport.guard_already": (
        "喵？本喵已经在守护「{name}」啦，先发 unguard 再换地方喵。"
    ),
    "teleport.guard_status": (
        "本喵正在守护传送点「{name}」：坐标 ({x}, {y}, {z})，"
        "范围 {radius} 格，现在距离 {distance} 格喵。"
    ),
    "teleport.guard_status_none": (
        "喵…本喵现在没有在定点守护；发 guard <家名称> 让本喵去守着吧。"
    ),
    "teleport.guard_usage": (
        "喵？guard 用法：guard <家名称>，或 guard <x> <y> <z> <家名称>；"
        "unguard 取消。"
    ),
    "teleport.guard_bad_coords": (
        "喵…坐标要写成数字喵，例如 guard 100 64 200 家。"
    ),
    "teleport.unguard_done": "喵～已经取消定点守护啦，本喵自由了！",
    "teleport.unguard_none": "喵？本喵现在没有在定点守护呢。",
    "teleport.route_wake": (
        "喵～传送点「{name}」在子账号 {account} 上，本喵先唤醒它上线，稍等一下～"
    ),
    "teleport.route_offline": (
        "喵…传送点「{name}」在子账号 {account} 上，但它不在线，本喵也叫不醒它。"
    ),
    "teleport.wake_failed": "喵呜，唤醒子账号 {account} 失败，传送点「{name}」暂时处理不了。",
    "teleport.wake_timeout": "喵…子账号 {account} 迟迟没有上线，传送点「{name}」这次取消啦。",
    "teleport.homes_full": (
        "喵呜，本喵和子账号的传送点都存满啦，没有位置保存「{name}」了。"
    ),
    "teleport.sethome_routed": (
        "喵～本喵的传送点已满，这次交给子账号 {account} 去保存「{name}」啦。"
    ),
    "teleport.sethome_retry": (
        "喵，账号 {account} 的传送点已满，改由 {next} 保存「{name}」～"
    ),
    "teleport.route_unknown": "喵？没有名为 {account} 的子账号可以处理这个传送点。",

    # ---- 网页密钥：get / xy / creat / listkey / help ----
    "keycmd.no_masters": "喵？主人名单还没配置，本喵不能把密钥交给任何人哦。",
    "keycmd.permanent": "喵～当前永久密钥是 {perm}（永不过期）(ฅ^•ﻌ•^ฅ)",
    "keycmd.temporary_suffix": " 临时密钥：{key}，还剩 {minutes} 分 {seconds} 秒喵。",
    "keycmd.no_temporary_suffix": " 临时密钥现在不可用喵。",
    "keycmd.none": (
        "喵…现在没有有效密钥，主人先在桌面端生成一个（有效 10 分钟），"
        "或者设一个永久密钥吧。"
    ),
    "keycmd.current": (
        "喵～当前密钥：{key}，还剩 {minutes} 分 {seconds} 秒。"
        "私聊 xy {key} 就能续 10 分钟喵。"
    ),
    "keycmd.permanent_renew": "喵，这是永久密钥，不用续约啦～",
    "keycmd.renew_ok": (
        "喵！续约成功，密钥 {key} 又续了 10 分钟（到 {time}）(｡•ᴗ•｡)"
    ),
    "keycmd.renew_failed": "呜…密钥无效或过期了，续不上喵，主人重新获取一个吧。",
    "keycmd.created": (
        "喵！新的临时密钥：{key}，{minutes} 分 {seconds} 秒内有效（到 {time}）；"
        "旧的临时密钥已失效喵。"
    ),
    "keycmd.list": "喵～当前可用密钥：{items}。",
    "keycmd.list_temp": "临时 {key}（剩 {minutes} 分 {seconds} 秒）",
    "keycmd.list_perm": "永久 {perm}（永不过期）",
    "keycmd.list_none": "喵…现在没有任何可用密钥，私聊 creat 生成一个临时密钥吧。",
    "keycmd.help_keys": (
        "喵～密钥命令：get（取当前密钥）、xy <密钥>（续 10 分钟）、"
        "creat（生成新临时密钥）、listkey（列出全部可用密钥）。"
    ),
    "keycmd.help_teleport": (
        "传送点命令：sethome <名称>、goto <名称>、delhome <名称>、listhome；"
        "定点守护：guard <名称> 或 guard <x> <y> <z> <名称>，unguard 取消。"
    ),
    "keycmd.help_other": (
        "其他命令：info（运行状态）、ping [玩家]（查看在线玩家延迟）、"
        "command <指令>（执行服务器指令）、help（显示本帮助）。"
    ),
    "keycmd.info": (
        "状态 延迟 {latency} · TPS {tps} · MSPT≈{mspt}ms · 生命 {health}/20 · 饥饿 {food}/20 · "
        "CPU {cpu}% · 内存 {mem_used}/{mem_total}GB"
    ),
    "keycmd.info_unavailable": "呜…现在取不到运行状态，等机器人连上服务器再试试喵。",
    "keycmd.ping_list": "喵～在线玩家延迟（{count} 人）：{items}。",
    "keycmd.ping_item": "{name} {ping}",
    "keycmd.ping_player": "喵～{name} 的延迟是 {ping}。",
    "keycmd.ping_player_missing": "喵？列表里没有叫「{name}」的玩家喵。",
    "keycmd.ping_empty": "喵…还没收到服务器的玩家列表，等一会儿再试试喵。",
    "keycmd.ping_unavailable": "呜…现在取不到玩家延迟，等机器人连上服务器再试试喵。",

    # ---- 私聊 command 指令 ----
    "command.usage": "喵？用法是这样的：command <指令>，比如私聊 command list 试试～",
    "command.blocked": "喵！command 不能执行私聊类指令（tell/msg/w/r 这些）哦。",
    "command.send_failed": "喵呜，/{command} 执行失败啦：{error}",
    "command.done": "喵～/{command} → {lines}",
    "command.no_feedback": "喵～/{command} 已执行，不过服务器没有回话喵。",
}


def _unpack(payload: Any) -> Dict[str, Any]:
    """兼容 {"version":1,"texts":{...}} 与直接 {键: 文案} 两种格式。"""
    if isinstance(payload, dict):
        inner = payload.get("texts")
        if isinstance(inner, dict):
            return inner
    return payload if isinstance(payload, dict) else {}


def validate(payload: Any) -> Tuple[Dict[str, str], List[str]]:
    """校验上传的文案表，返回 (可用文案, 警告列表)。

    未知键、空文案、含换行的文案都会被拒绝（抛 ValueError），
    缺少的键不算错误——会回退到默认文案，只给出警告。
    """
    source = _unpack(payload)
    if not source:
        raise ValueError("文案文件里没有找到任何条目（应为 JSON 对象）")
    unknown = sorted(k for k in source if k not in TEXTS)
    if unknown:
        shown = "、".join(unknown[:5])
        more = f" 等 {len(unknown)} 个" if len(unknown) > 5 else ""
        raise ValueError(f"存在未知文案键：{shown}{more}（键名不能改）")
    clean: Dict[str, str] = {}
    bad: List[str] = []
    for key, value in source.items():
        if not isinstance(value, str):
            bad.append(key)
        elif not value.strip():
            bad.append(key)
        elif "\n" in value or "\r" in value:
            bad.append(key)
        else:
            clean[key] = value
    if bad:
        shown = "、".join(bad[:5])
        more = f" 等 {len(bad)} 个" if len(bad) > 5 else ""
        raise ValueError(f"以下文案为空或含换行：{shown}{more}")
    missing = [k for k in TEXTS if k not in clean]
    warnings: List[str] = []
    if missing:
        warnings.append(f"有 {len(missing)} 条文案未包含，将使用默认文案")
    return clean, warnings


def reload() -> str:
    """重新从 messages.json 读取自定义文案，返回读取错误（无错误时为空串）。"""
    global _current
    with _LOCK:
        merged = dict(TEXTS)
        error = ""
        if OVERRIDE_FILE.exists():
            try:
                raw = json.loads(OVERRIDE_FILE.read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                error = f"自定义文案读取失败：{exc}"
            else:
                for key, value in _unpack(raw).items():
                    if key in TEXTS and isinstance(value, str) and value.strip():
                        merged[key] = value
        _current = merged
        return error


def save(payload: Any) -> List[str]:
    """校验并保存文案到 messages.json，随后立即生效。返回警告列表。"""
    clean, warnings = validate(payload)
    data = {"version": 1, "texts": clean}
    with _LOCK:
        OVERRIDE_FILE.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            dir=str(OVERRIDE_FILE.parent), prefix=".messages-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, ensure_ascii=False, indent=2)
                fh.write("\n")
            os.replace(tmp, OVERRIDE_FILE)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        reload()
    return warnings


def reset() -> bool:
    """删除自定义文案，恢复默认表；返回是否真的删掉了文件。"""
    with _LOCK:
        existed = OVERRIDE_FILE.exists()
        if existed:
            OVERRIDE_FILE.unlink()
        reload()
        return existed


def has_override() -> bool:
    return OVERRIDE_FILE.exists()


def effective() -> Dict[str, str]:
    """返回当前生效的文案（默认表 + 自定义覆盖）。"""
    with _LOCK:
        return dict(_current)


def text(_key: str, **values: Any) -> str:
    """取出文案并填充占位符。

    找不到键时返回可见的提示，方便发现文案表少了一行；
    占位符写错时原样返回，避免机器人因为一句文案报错。
    """
    with _LOCK:
        template = _current.get(_key, TEXTS.get(_key))
    if template is None:
        return f"[文案缺失：{_key}]"
    try:
        return template.format(**values)
    except (KeyError, IndexError, ValueError):
        return template


def keys():
    """返回全部文案键（测试与排查用）。"""
    return tuple(TEXTS)


reload()
