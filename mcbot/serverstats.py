"""服务器性能估算与系统资源采样。

Minecraft 协议没有直接暴露 TPS/MSPT：
- TPS 用服务器下发的 UpdateTime（世界时间）增量估算；
- MSPT 只能按 1000 / TPS 得到平均 tick 间隔，界面上标注为估算值；
- 延迟使用连接时 status ping 的往返时间（缓存，避免 info 指令阻塞游戏线程）。
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, Iterable, List, Optional

try:
    import psutil
except ImportError:  # pragma: no cover - requirements 已声明 psutil
    psutil = None

from . import messages


class ServerStats:
    """线程安全的服务器时间采样器（recv 线程写，GUI/Web 线程读）。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._last_age: Optional[int] = None
        self._last_at: Optional[float] = None
        self._tps: Optional[float] = None

    def reset(self) -> None:
        with self._lock:
            self._last_age = None
            self._last_at = None
            self._tps = None

    def update_time(self, world_age: int) -> None:
        """收到 UpdateTime：用世界时间增量 / 真实经过时间估算 TPS。"""
        now = time.monotonic()
        with self._lock:
            if self._last_age is not None and self._last_at is not None:
                age_delta = int(world_age) - self._last_age
                wall_delta = now - self._last_at
                # 时间包通常每秒一次；过短的间隔容易受抖动影响，忽略
                if wall_delta >= 0.25 and age_delta >= 0:
                    sample = age_delta / wall_delta
                    sample = max(0.0, min(20.0, sample))
                    self._tps = sample if self._tps is None else (
                        self._tps * 0.65 + sample * 0.35)
            self._last_age = int(world_age)
            self._last_at = now

    def snapshot(self) -> Dict[str, Optional[float]]:
        with self._lock:
            tps = self._tps
        if tps is None:
            return {"tps": None, "mspt": None}
        return {
            "tps": round(tps, 1),
            "mspt": round(1000.0 / tps, 1) if tps > 0.05 else None,
        }


class SystemStats:
    """CPU / 内存采样；psutil 不可用时返回空值而不是拖垮客户端。"""

    def __init__(self) -> None:
        self._last = 0.0
        self._cpu: Optional[float] = None
        if psutil is not None:
            try:
                psutil.cpu_percent(interval=None)  # 预热，避免首次恒为 0
            except Exception:
                pass

    def snapshot(self, min_interval: float = 1.0) -> Dict[str, Any]:
        if psutil is None:
            return {"cpu": None, "mem_used": None, "mem_total": None}
        now = time.monotonic()
        if self._cpu is None or now - self._last >= min_interval:
            try:
                self._cpu = float(psutil.cpu_percent(interval=None))
                self._last = now
            except Exception:
                self._cpu = None
        try:
            mem = psutil.virtual_memory()
            used = round(mem.used / (1024 ** 3), 1)
            total = round(mem.total / (1024 ** 3), 1)
        except Exception:
            used = total = None
        return {"cpu": self._cpu, "mem_used": used, "mem_total": total}


_SYSTEM = SystemStats()


def system_snapshot() -> Dict[str, Any]:
    return _SYSTEM.snapshot()


def summarize_player_pings(players: Optional[Iterable[Dict[str, Any]]]) -> Dict[str, Any]:
    """汇总玩家延迟快照：玩家列表、最高 / 最低 / 平均值。

    未知延迟（None 或非数字）不参与最高 / 最低 / 平均值计算。
    """
    items: List[Dict[str, Any]] = []
    for raw in players or []:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("name", "") or "")
        if not name:
            continue
        ping = raw.get("ping")
        try:
            ping = int(ping) if ping is not None else None
        except (TypeError, ValueError):
            ping = None
        items.append({"name": name, "ping": ping})
    known = [p for p in items if p["ping"] is not None]
    highest = max(known, key=lambda p: p["ping"]) if known else None
    lowest = min(known, key=lambda p: p["ping"]) if known else None
    avg = round(sum(p["ping"] for p in known) / len(known), 1) if known else None
    return {
        "players": items,
        "count": len(items),
        "known": len(known),
        "max": ({"name": highest["name"], "ping": highest["ping"]}
                if highest is not None else None),
        "min": ({"name": lowest["name"], "ping": lowest["ping"]}
                if lowest is not None else None),
        "avg": avg,
    }


def format_info(client: Any) -> str:
    """生成 info 私聊的一行状态：延迟 / TPS / MSPT / 生命 / 饥饿 / 系统资源。"""
    latency = getattr(client, "latency_ms", None)
    stats = getattr(client, "server_stats", None)
    perf = stats.snapshot() if stats is not None else {"tps": None, "mspt": None}
    tps = perf.get("tps")
    mspt = perf.get("mspt")
    health = getattr(client, "health", 20.0)
    food = getattr(client, "food", 20.0)
    sysinfo = system_snapshot()
    cpu = sysinfo.get("cpu")
    used = sysinfo.get("mem_used")
    total = sysinfo.get("mem_total")
    return messages.text(
        "keycmd.info",
        latency=f"{latency}ms" if latency is not None else "—",
        tps=f"{tps:.1f}" if tps is not None else "—",
        mspt=f"{mspt:.0f}" if mspt is not None else "—",
        health=f"{max(0.0, float(health or 0.0)):.0f}",
        food=f"{max(0.0, float(food or 0.0)):.0f}",
        cpu=f"{cpu:.0f}" if cpu is not None else "—",
        mem_used=f"{used:.1f}" if used is not None else "—",
        mem_total=f"{total:.1f}" if total is not None else "—",
    )
