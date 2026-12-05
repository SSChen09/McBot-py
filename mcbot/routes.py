"""服务器线路管理：地址解析与线路自动切换。

桌面端（gui.py）与 Web 端（webui.py）共用：某个账号连续连接失败（连接异常
或掉线后重连）超过 ``MAX_LINE_FAILURES`` 次，就认为当前线路不通，自动切换
到下一条已保存的线路，避免在坏线路上无限重试。
"""

from typing import Dict, Optional, Tuple

# 连续失败多少次后切换线路（"重连超过 5 次" → 第 6 次失败时切换）
MAX_LINE_FAILURES = 5
# 界面上一共提供 4 条可保存的线路
LINE_SLOTS = 4


def parse_addr(addr: str) -> Tuple[str, int]:
    """把 "host:port" 解析成 (host, port)；缺省端口 25565。"""
    addr = (addr or "").strip()
    host, _, port = addr.partition(":")
    try:
        port_n = int(port) if port else 25565
    except ValueError:
        port_n = 25565
    return (host or addr, port_n)


def line_address(lines: Dict[object, str], line_no: int) -> str:
    """取某条线路保存的地址；兼容键为 int 或 str 的字典，空串表示未保存。"""
    value = lines.get(line_no)
    if value is None:
        value = lines.get(str(line_no))
    return str(value or "").strip()


def next_line(current: int, lines: Dict[object, str]) -> Optional[int]:
    """按 1..4 循环，返回 ``current`` 之后第一条有地址的线路；没有则 None。"""
    try:
        cur = int(current)
    except (TypeError, ValueError):
        cur = 1
    if not 1 <= cur <= LINE_SLOTS:
        cur = 1
    for offset in range(1, LINE_SLOTS):
        candidate = (cur - 1 + offset) % LINE_SLOTS + 1
        if line_address(lines, candidate):
            return candidate
    return None


def describe_failure(failures: int, limit: int = MAX_LINE_FAILURES) -> str:
    """统一的失败计数日志文案，桌面端与 Web 端保持一致。"""
    return f"连续失败 {failures} 次（阈值 {limit} 次）"
