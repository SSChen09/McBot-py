"""MC 多开机器人 —— Qt6 图形界面（PySide6），真实连接逻辑。

界面：左侧导航 + 页面栈（总览 / 账号 / 控制台 / 自动回复 / 文案 / 更新 /
设置），底部固定命令条与状态栏；总览展示在线统计、服务器线路与实时动态。

连接：每个账号对应一个 McBotClient（离线模式），上线所选按上号间隔
逐个连接；聊天实时进入控制台；掉线可自动重连；密码非空时连接成功后
自动发送 /login。

启动：默认同时启动桌面窗口与 Web 控制台（`web_bridge.DesktopWebManager`
把浏览器操作投递到本进程的账号，见 `webui.start`）；`--no-web` 可只开桌面端。
"""
import argparse
import base64
import json
import os
import platform
import socket
import sys
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

import psutil
from PySide6.QtCore import QObject, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPalette,
    QPen,
    QPixmap,
    QTextCharFormat,
    QTextCursor,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QStyle,
    QStyleOptionButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from mcbot import __version__ as _APP_VERSION
from mcbot import chat_text
from mcbot.chatmerge import ChatMerger, format_chat_line
from mcbot import serverstats
from mcbot import updater as update_service
from mcbot.client import McBotClient
from mcbot import webauth, webui
from mcbot.auto_reply import AutoReplyEngine, ReplyRule, parse_private_chat
from mcbot.chat_command import ChatCommandService
from mcbot.keycmd import KeyCommandHandler
from mcbot import messages as message_table
from mcbot.routes import (
    MAX_LINE_FAILURES, describe_failure, line_address, next_line, parse_addr)
from mcbot.teleport import TeleportService
from mcbot.web_bridge import DesktopWebManager

from mcbot.theme import (
    AVATAR_COLORS,
    C_BG,
    C_BLUE,
    C_CYAN,
    C_DIM,
    C_GREEN,
    C_INPUT_BG,
    C_MUTED,
    C_PANEL,
    C_PANEL2,
    C_RED_FG,
    C_TEXT,
    C_YELLOW,
    STYLE,
)

# 状态 → 圆点颜色 / 文字颜色
STATUS_DOT = {
    "离线": "#6e7681",
    "连接中": C_YELLOW,
    "在线": C_GREEN,
    "断开": C_RED_FG,
}

LOG_DIR = Path(__file__).resolve().parent.parent / "logs"
LOG_FILE = LOG_DIR / "gui.log"
CHAT_DIR = LOG_DIR / "chats"   # 每个账号独立聊天记录目录
CONFIG_FILE = Path(__file__).resolve().parent.parent / "config.json"

LOG_MAX_BYTES = 16 * 1024 * 1024  # 日志文件上限：超过则舍弃最早的记录


def _rotate_log(path: Path) -> None:
    """日志超过上限时截去开头（最早的记录），保留末尾约一半继续写入。"""
    try:
        if path.stat().st_size <= LOG_MAX_BYTES:
            return
        data = path.read_bytes()
        keep = data[-(LOG_MAX_BYTES // 2):]
        nl = keep.find(b"\n")
        if nl >= 0:            # 丢弃第一个不完整行
            keep = keep[nl + 1:]
        path.write_bytes(keep)
    except OSError:
        pass


def make_dot(color: str, size: int = 10) -> QLabel:
    dot = QLabel()
    dot.setObjectName("dot")
    dot.setFixedSize(size, size)
    dot.setStyleSheet(f"QLabel#dot {{ background: {color}; border-radius: {size // 2}px; }}")
    return dot


def make_avatar(name: str, size: int = 36) -> QLabel:
    """按账号名生成首字母圆形头像，颜色由名字稳定散列。"""
    text = name[:1].upper() if name else "?"
    avatar = QLabel(text)
    avatar.setObjectName("avatar")
    avatar.setFixedSize(size, size)
    avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
    color = AVATAR_COLORS[sum(ord(c) for c in name) % len(AVATAR_COLORS)]
    avatar.setStyleSheet(
        f"QLabel#avatar {{ background: {color}; border-radius: {size // 2}px;"
        f" color: white; font-size: 15px; font-weight: 700; }}")
    return avatar


def make_vsep(height: int = 14) -> QFrame:
    """状态栏里的细竖线分隔符。"""
    line = QFrame()
    line.setObjectName("vsep")
    line.setFixedSize(1, height)
    return line


def make_app_icon(size: int = 64) -> QIcon:
    """用纯色圆角方块 + MC 字样生成窗口图标，避免额外图片资源。"""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    grad = QLinearGradient(0, 0, size, size)
    grad.setColorAt(0.0, QColor("#5b8def"))
    grad.setColorAt(1.0, QColor("#8b5cf6"))
    painter.setBrush(grad)
    painter.setPen(Qt.PenStyle.NoPen)
    radius = size * 0.16
    painter.drawRoundedRect(0, 0, size, size, radius, radius)
    painter.setPen(QColor("#f2f5f8"))
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(int(size * 0.34))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "MC")
    painter.end()
    return QIcon(pixmap)


# 白色对勾 PNG（24x24，抗锯齿圆角线）：QSS 的 image 不支持 data URI，
# 且 PySide6 常缺 SVG 插件，故在子类 paintEvent 中直接绘制。
_CHECK_PNG_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAYAAADgdz34AAAACXBIWXMAAA7EAAAOxAGVKw4b"
    "AAAA8ElEQVRIie3SsS5EQRQG4N0tiI5ELRFvwHoIjWdQaRQSQaEQJFtItlFItBqNZ5CoVquQ"
    "KDQ6Ue/qyKe5iXHcvZfsUMj+yVQz5/vn5k6jMc6/CtpY+i38yEe2cuPrPqeXE1/BayjYzYUv"
    "YhDwC7Ry4HN4Cvg1JquG2sVq1uDTuAv4PWaqhraTw91hJZjAVcCfMV/3yTdh6CSWoInzcO4F"
    "y5V4Mbzja07TH4aDsP+G1Vo8ud1xSckZWlgr2dv4Fh5KOiXQY3HbNN0f4aHksKQkzaVR3zr2"
    "h+A9TI2EJyV7AX/AbBY8KdlEH7dYyIqP8yd5B2n/7zDNteDzAAAAAElFTkSuQmCC"
)


class CheckableBox(QCheckBox):
    """选中态在蓝底上叠加白色对勾（普通复选框观感）的复选框。"""

    _check_pixmap: Optional[QPixmap] = None

    @classmethod
    def _pixmap(cls) -> QPixmap:
        if cls._check_pixmap is None or cls._check_pixmap.isNull():
            pm = QPixmap()
            pm.loadFromData(base64.b64decode(_CHECK_PNG_B64), "PNG")
            cls._check_pixmap = pm
        return cls._check_pixmap

    def paintEvent(self, event) -> None:  # noqa: N802（Qt 命名约定）
        super().paintEvent(event)
        if not self.isChecked():
            return
        opt = QStyleOptionButton()
        self.initStyleOption(opt)
        rect = self.style().subElementRect(
            QStyle.SubElement.SE_CheckBoxIndicator, opt, self)
        if rect.isValid():
            painter = QPainter(self)
            painter.drawPixmap(rect, self._pixmap())


class Bridge(QObject):
    """后台线程 → 主线程的信号桥（Qt 信号跨线程自动走队列连接）。"""

    log = Signal(str, str, str)  # (kind: system|chat, text, 账号名—聊天用)
    status = Signal(str, str)    # (账号, 状态)
    disconnected = Signal(str)   # 账号意外断开（主线程决定是否重连）
    failed = Signal(str)         # 账号连接失败（主线程累计次数并决定切换线路）
    private = Signal(str, str)   # (账号, 聊天原文) → 私聊检测/自动回复
    teleported = Signal(str, float, float, float)  # (账号, x, y, z) → 传送点流程
    chat = Signal(str, str)      # (账号, 聊天原文) → 传送点流程读取服务器回执
    teleport_wake = Signal(str)  # (账号) → 主线程唤醒离线的子账号
    teleport_offline = Signal(str)  # (账号) → 主线程把任务结束的子账号自动下线


class PingChart(QWidget):
    """全服平均延迟折线图（自绘，不依赖 QtCharts）。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._points: List[tuple] = []
        self.setMinimumHeight(110)
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Preferred)

    def set_points(self, points) -> None:
        self._points = list(points)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802（Qt 命名约定）
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        left, right, top, bottom = 10, 10, 18, 10
        plot_w = max(1, w - left - right)
        plot_h = max(1, h - top - bottom)

        painter.setPen(QPen(QColor(C_PANEL2), 1))
        for i in range(4):
            y = top + plot_h * i / 3
            painter.drawLine(left, int(y), w - right, int(y))

        if not self._points:
            painter.setPen(QColor(C_MUTED))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter,
                             "暂无平均延迟数据")
            painter.end()
            return

        values = [float(p[1]) for p in self._points]
        peak = max(values)
        scale = max(peak * 1.15, 10.0)
        n = len(values)
        coords = []
        for i, value in enumerate(values):
            x = left + (plot_w * i / (n - 1) if n > 1 else plot_w / 2)
            y = top + plot_h * (1.0 - value / scale)
            coords.append(QPointF(x, y))

        area = QPainterPath()
        area.moveTo(coords[0].x(), top + plot_h)
        for pt in coords:
            area.lineTo(pt)
        area.lineTo(coords[-1].x(), top + plot_h)
        area.closeSubpath()
        fill = QColor(C_CYAN)
        fill.setAlpha(48)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill)
        painter.drawPath(area)

        line = QPainterPath(coords[0])
        for pt in coords[1:]:
            line.lineTo(pt)
        painter.setPen(QPen(QColor(C_CYAN), 2.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(line)
        painter.setPen(Qt.PenStyle.NoPen)
        halo = QColor(C_CYAN)
        halo.setAlpha(60)
        painter.setBrush(halo)
        painter.drawEllipse(coords[-1], 7, 7)
        painter.setBrush(QColor(C_CYAN))
        painter.drawEllipse(coords[-1], 3.5, 3.5)

        painter.setPen(QColor(C_MUTED))
        font = QFont(self.font())
        font.setPointSize(8)
        painter.setFont(font)
        painter.drawText(left, 13, f"最高 {peak:.0f}ms")
        painter.drawText(
            w - right - 100, 0, 100, 16,
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            f"最新 {values[-1]:.1f}ms")
        painter.end()


STATUS_TEXT = {
    "离线": "离线",
    "连接中": "正在连接…",
    "在线": "在线",
    "断开": "连接已断开",
}


class AccountRow(QFrame):
    """单个账号行：勾选框 + 头像 + 名称/状态 + 密码标签。"""

    def __init__(self, name: str, tag: str = "空", password: str = "",
                 on_change=None) -> None:
        super().__init__()
        self._name = name
        self.password = password
        self.status = "离线"
        self.client: Optional[McBotClient] = None
        self.manual_stop = False   # 主动下线标志（抑制自动重连）
        self.fail_count = 0        # 连续失败次数（成功在线一段时间后清零）
        self.line_no: Optional[int] = None   # 该账号当前使用的线路（None=跟随界面）
        self._on_change = on_change
        self.setObjectName("row")
        # 固定行高，避免单个账号被垂直拉伸占满整个列表
        self.setSizePolicy(QSizePolicy.Policy.Expanding,
                           QSizePolicy.Policy.Fixed)
        if tag == "空":
            tag = "已设密码" if password else "无密码"

        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(10)

        self.check = CheckableBox()
        self.check.setChecked(True)
        self.check.stateChanged.connect(self._on_check)
        lay.addWidget(self.check)

        self.avatar = make_avatar(name)
        lay.addWidget(self.avatar)

        info = QVBoxLayout()
        info.setContentsMargins(0, 0, 0, 0)
        info.setSpacing(2)
        self.name_label = QLabel(name)
        self.name_label.setObjectName("name")
        info.addWidget(self.name_label)

        sub = QHBoxLayout()
        sub.setContentsMargins(0, 0, 0, 0)
        sub.setSpacing(6)
        self.dot = make_dot(STATUS_DOT["离线"], 7)
        sub.addWidget(self.dot)
        self.sub_label = QLabel(STATUS_TEXT["离线"])
        self.sub_label.setObjectName("rowSub")
        sub.addWidget(self.sub_label)
        sub.addStretch(1)
        info.addLayout(sub)
        lay.addLayout(info, 1)

        self.tag_label = QLabel(tag)
        self.tag_label.setObjectName("tag-gray" if tag == "无密码" else "tag")
        lay.addWidget(self.tag_label)

        self._refresh_style()

    @property
    def account_name(self) -> str:
        return self._name

    @property
    def online(self) -> bool:
        return self.status == "在线"

    def is_checked(self) -> bool:
        return self.check.isChecked()

    def set_checked(self, checked: bool) -> None:
        self.check.setChecked(checked)

    def set_status(self, status: str) -> None:
        self.status = status
        color = STATUS_DOT.get(status, "#6e7681")
        self.dot.setStyleSheet(
            f"QLabel#dot {{ background: {color}; border-radius: 3px; }}")
        self.sub_label.setText(STATUS_TEXT.get(status, status))
        self.sub_label.setStyleSheet(
            f"color: {color};" if status != "离线" else "")
        self.setToolTip(f"{self._name}：{status}")

    def _on_check(self) -> None:
        self._refresh_style()
        if self._on_change:
            self._on_change()

    def _refresh_style(self) -> None:
        self.setObjectName("row-checked" if self.check.isChecked() else "row")
        self.style().unpolish(self)
        self.style().polish(self)


class MainWindow(QWidget):
    """MC 多开机器人主窗口。"""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("MC 多开机器人")
        self.setWindowIcon(make_app_icon())
        self.resize(1400, 900)
        self.setMinimumSize(1120, 720)

        self.rows: List[AccountRow] = []
        self.row_index: Dict[str, AccountRow] = {}
        self.line_addresses: Dict[int, str] = {}   # 线路号(1-4) → 地址
        self.current_line = 2
        self._log_lines: List[tuple] = []          # (seq, kind, text, 时间戳, 账号)
        self._log_seq = 0                          # 单调递增日志序号（Web 增量拉取）
        self._console_mode = "console"             # console=全部 | monitor=聊天
        self.web_url = ""                          # 本地 Web 控制台地址（启动后填充）

        # 自动回复引擎（私聊检测 + 规则执行 + 主人权限）
        self.auto_reply = AutoReplyEngine()
        # 游戏内 get/xy 命令（与 Web 端共用同一套逻辑）
        self.key_commands = KeyCommandHandler()
        # 私聊 sethome/goto 传送点流程（与 Web 端共用同一套逻辑）
        self.teleport = TeleportService(
            table_path=CONFIG_FILE.parent / "teleport_table.json",
            is_online=self._teleport_is_online,
            wake=self._teleport_wake,
            send_to=self._send_command_to,
            offline=self._teleport_offline,
        )
        # 私聊 command <指令>：执行并把服务器回执转发给发送者（与 Web 端共用）
        self.chat_commands = ChatCommandService()

        # 状态栏：游戏状态 / 延迟 / 系统信息
        self._sys_version = platform.platform()
        self._latency_ms: Optional[int] = None   # 服务器延迟（状态 ping 测得）
        self._latency_busy = False
        self._latency_err = ""                    # 最近一次测速失败原因
        self._status_tick = 0
        self._ping_updated_at = 0.0               # 玩家延迟卡片上次刷新时间
        self._ping_history: List[tuple] = []      # (monotonic 时间, 全服平均延迟)
        self._chat_merger = ChatMerger(
            on_flush=self._flush_chat_line,
            schedule=lambda delay, fn: QTimer.singleShot(
                int(delay * 1000), fn))
        self._net_prev: Optional[tuple] = None    # (monotonic 时间, rx, tx)
        self._net_down = 0.0                      # 下行 B/s
        self._net_up = 0.0                        # 上行 B/s

        # 后台线程信号桥
        self.bridge = Bridge()
        self.bridge.log.connect(self._on_log)
        self.bridge.status.connect(self._on_status)
        self.bridge.disconnected.connect(self._on_disconnected)
        self.bridge.failed.connect(self._on_connect_failed)
        self.bridge.private.connect(self._on_private)
        self.bridge.chat.connect(self.teleport.on_chat, Qt.QueuedConnection)
        self.bridge.chat.connect(
            self.chat_commands.on_chat, Qt.QueuedConnection)
        self.bridge.teleported.connect(
            self.teleport.on_teleport, Qt.QueuedConnection)
        self.bridge.teleport_wake.connect(
            self._teleport_wake_slot, Qt.QueuedConnection)
        self.bridge.teleport_offline.connect(
            self._teleport_offline_slot, Qt.QueuedConnection)

        # 在线更新 / 热重载服务：网络请求全部在后台线程，界面只轮询状态
        self.updater = update_service.UpdateService(
            Path(__file__).resolve().parent.parent,
            _APP_VERSION,
            auto_check=True,
            on_log=lambda text: self.bridge.log.emit("system", text, ""),
            restart_callback=self._restart_app,
        )

        self._build_ui()
        self.setStyleSheet(STYLE)
        self._refresh_counters()
        self.load_config()

        # 状态栏定时刷新：游戏状态 / 系统信息 / 服务器延迟
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(500)
        self._status_timer.timeout.connect(self._refresh_status)
        self._status_timer.start()
        self._refresh_status()

        # 更新状态轮询：进度、按钮可用性与检查结果
        self._update_timer = QTimer(self)
        self._update_timer.setInterval(800)
        self._update_timer.timeout.connect(self._refresh_update_page)
        self._update_timer.start()
        self._refresh_update_page()

    # ---- UI 搭建 ----------------------------------------------------------
    def _build_ui(self) -> None:
        """侧边导航 + 页面栈 + 全局命令条，替换原先的单页三栏布局。"""
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        root.addWidget(self._build_sidebar())

        content = QWidget()
        content.setObjectName("page")
        cl = QVBoxLayout(content)
        cl.setContentsMargins(18, 14, 18, 10)
        cl.setSpacing(12)

        cl.addWidget(self._build_topbar())

        self.stack = QStackedWidget()
        self.pages: Dict[str, QWidget] = {}
        self._add_page("dashboard", "总览", "在线状态、服务器线路与实时动态",
                       self._build_dashboard())
        self._add_page("accounts", "账号", "添加账号、批量上下线与运行参数",
                       self._build_accounts_page())
        self._add_page("console", "控制台", "全部日志与聊天监控",
                       self._build_console_page())
        self._add_page("auto", "自动回复", "私聊关键词、主人名单与回复规则",
                       self._build_auto_page())
        self._add_page("messages", "文案", "机器人游戏内回复文案的下载、上传与恢复",
                       self._build_messages_page())
        self._add_page("update", "更新", "从 GitHub 检测、下载、安装并热重载",
                       self._build_update_page())
        self._add_page("settings", "设置", "Web 入口、配置、日志与更新选项",
                       self._build_settings_page())
        cl.addWidget(self.stack, 1)

        cl.addWidget(self._build_cmdbar())
        cl.addWidget(self._build_statusbar())
        root.addWidget(content, 1)

        self._go_page("dashboard")

    def _build_sidebar(self) -> QFrame:
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(226)
        lay = QVBoxLayout(side)
        lay.setContentsMargins(14, 18, 14, 14)
        lay.setSpacing(14)

        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        mark = QLabel("MC")
        mark.setObjectName("brandMark")
        mark.setFixedSize(36, 36)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_row.addWidget(mark)
        names = QVBoxLayout()
        names.setSpacing(1)
        name = QLabel("McBot")
        name.setObjectName("brandName")
        names.addWidget(name)
        sub = QLabel("Minecraft 多账号控制台")
        sub.setObjectName("brandSub")
        names.addWidget(sub)
        brand_row.addLayout(names)
        brand_row.addStretch(1)
        lay.addLayout(brand_row)

        hint = QLabel("导航")
        hint.setObjectName("navHint")
        lay.addWidget(hint)

        nav_group = QFrame()
        nav_group.setObjectName("navGroup")
        nav_lay = QVBoxLayout(nav_group)
        nav_lay.setContentsMargins(6, 6, 6, 6)
        nav_lay.setSpacing(2)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self.nav_buttons: Dict[str, QPushButton] = {}
        entries = [
            ("dashboard", "◈  总览", "运行概览与实时动态"),
            ("accounts", "◉  账号", "账号列表与运行参数"),
            ("console", "▤  控制台", "完整日志与聊天监控"),
            ("auto", "⚡  自动回复", "私聊回复与主人名单"),
            ("messages", "✎  文案", "游戏内回复文案管理"),
            ("update", "↻  更新", "检查、下载与热重载"),
            ("settings", "⚙  设置", "Web 入口与保存配置"),
        ]
        for key, text, tip in entries:
            btn = QPushButton(text)
            btn.setObjectName("nav")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _=False, k=key: self._go_page(k))
            self._nav_group.addButton(btn)
            self.nav_buttons[key] = btn
            nav_lay.addWidget(btn)
        lay.addWidget(nav_group)

        lay.addStretch(1)

        foot = QFrame()
        foot.setObjectName("sideFoot")
        fl = QVBoxLayout(foot)
        fl.setContentsMargins(11, 9, 11, 9)
        fl.setSpacing(5)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.side_dot = make_dot("#4c5a6d", 7)
        row.addWidget(self.side_dot)
        self.side_online = QLabel("在线 0 / 0")
        self.side_online.setObjectName("sideValue")
        row.addWidget(self.side_online)
        row.addStretch(1)
        fl.addLayout(row)
        mini = QLabel("多账号 · 自动重连 · Web 控制")
        mini.setObjectName("sideMini")
        fl.addWidget(mini)
        fl.addWidget(self._divider())
        self.side_version = QLabel(f"版本 {_APP_VERSION}")
        self.side_version.setObjectName("sideMini")
        fl.addWidget(self.side_version)
        lay.addWidget(foot)

        return side

    def _build_topbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("topbar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(18, 10, 12, 10)
        lay.setSpacing(10)

        titles = QVBoxLayout()
        titles.setSpacing(1)
        self.page_title = QLabel("总览")
        self.page_title.setObjectName("pageTitle")
        titles.addWidget(self.page_title)
        self.page_sub = QLabel("在线状态、服务器线路与实时动态")
        self.page_sub.setObjectName("pageSub")
        titles.addWidget(self.page_sub)
        lay.addLayout(titles)
        lay.addStretch(1)

        self.header_addr = QLabel("未连接服务器 · 离线模式")
        self.header_addr.setObjectName("cardHint")
        lay.addWidget(self.header_addr)

        self.status_chip = QFrame()
        self.status_chip.setObjectName("chip")
        chip_lay = QHBoxLayout(self.status_chip)
        chip_lay.setContentsMargins(10, 4, 12, 4)
        chip_lay.setSpacing(6)
        self.header_dot = make_dot("#4c5a6d", 7)
        self.pill_online = QLabel("在线 0/0")
        self.pill_online.setObjectName("pillOnline")
        chip_lay.addWidget(self.header_dot)
        chip_lay.addWidget(self.pill_online)
        lay.addWidget(self.status_chip)

        btn_web = QPushButton("Web")
        btn_web.setObjectName("ghost")
        btn_web.setToolTip("在浏览器中打开 Web 控制台")
        btn_web.clicked.connect(self._open_web)
        lay.addWidget(btn_web)

        btn_stop = QPushButton("停止")
        btn_stop.setObjectName("danger")
        btn_stop.setToolTip("断开所有在线账号")
        btn_stop.clicked.connect(self.stop_all)
        lay.addWidget(btn_stop)

        btn_refresh = QPushButton("刷新")
        btn_refresh.setToolTip("刷新账号、勾选与在线统计")
        btn_refresh.clicked.connect(self.refresh_status)
        lay.addWidget(btn_refresh)
        return bar

    def _add_page(self, key: str, title: str, subtitle: str,
                  widget: QWidget) -> None:
        widget.setObjectName("page")
        self.pages[key] = widget
        self.stack.addWidget(widget)

    def _go_page(self, key: str) -> None:
        widget = self.pages.get(key)
        if widget is None:
            return
        self.stack.setCurrentWidget(widget)
        if key in self.nav_buttons:
            self.nav_buttons[key].setChecked(True)
        titles = {
            "dashboard": ("总览", "在线状态、服务器线路与实时动态"),
            "accounts": ("账号", "添加账号、批量上下线与运行参数"),
            "console": ("控制台", "全部日志与聊天监控"),
            "auto": ("自动回复", "私聊关键词、主人名单与回复规则"),
            "messages": ("文案", "游戏端回复文案的下载、上传与恢复"),
            "update": ("更新", "从 GitHub 检测、下载、安装并热重载"),
            "settings": ("设置", "Web 入口、配置、日志与更新选项"),
        }
        title, sub = titles.get(key, ("", ""))
        self.page_title.setText(title)
        self.page_sub.setText(sub)
        if key == "update":
            self._refresh_update_page()

    def _open_web(self) -> None:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        url = self.web_url.strip()
        if not url:
            QMessageBox.information(self, "Web 控制台", "Web 控制台未启动，请用 --no-web 以外的参数启动。")
            return
        QDesktopServices.openUrl(QUrl(url))

    def _scroll_page(self, inner: QWidget) -> QScrollArea:
        view = QScrollArea()
        view.setWidgetResizable(True)
        view.setFrameShape(QFrame.Shape.NoFrame)
        view.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        view.setWidget(inner)
        return view

    def _build_dashboard(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        hero = QFrame()
        hero.setObjectName("hero")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(24, 20, 24, 20)
        hl.setSpacing(20)

        left = QVBoxLayout()
        left.setSpacing(5)
        title = QLabel("账号运行概览")
        title.setObjectName("heroTitle")
        left.addWidget(title)
        sub = QLabel("在线状态、服务器线路与最近活动集中显示。")
        sub.setObjectName("heroSub")
        sub.setWordWrap(True)
        left.addWidget(sub)
        left.addSpacing(4)

        actions = QHBoxLayout()
        actions.setSpacing(8)
        btn_online = QPushButton("上线所选")
        btn_online.setObjectName("primary")
        btn_online.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_online.clicked.connect(self.online_selected)
        actions.addWidget(btn_online)
        btn_accounts = QPushButton("管理账号")
        btn_accounts.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_accounts.clicked.connect(lambda: self._go_page("accounts"))
        actions.addWidget(btn_accounts)
        btn_stop = QPushButton("全部停止")
        btn_stop.setObjectName("danger")
        btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_stop.clicked.connect(self.stop_all)
        actions.addWidget(btn_stop)
        actions.addStretch(1)
        left.addLayout(actions)
        hl.addLayout(left, 3)

        right = QVBoxLayout()
        right.setSpacing(0)
        right.addStretch(1)
        self.hero_online = QLabel("0")
        self.hero_online.setObjectName("updateBig")
        self.hero_online.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.hero_online)
        cap = QLabel("当前在线 / 全部账号")
        cap.setObjectName("heroSub")
        cap.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(cap)
        right.addStretch(1)
        hl.addLayout(right, 1)
        lay.addWidget(hero)

        stats = QHBoxLayout()
        stats.setSpacing(10)
        self.stat_online = self._build_stat_card("在线账号", "0", "实时连接")
        self.stat_total = self._build_stat_card("账号总数", "0", "本地配置")
        self.stat_checked = self._build_stat_card("已勾选", "0", "待批量操作")
        self.stat_ping = self._build_stat_card("延迟", "--", "线路 RTT")
        self.stat_tps = self._build_stat_card("服务器 TPS", "--", "世界时间估算")
        self.stat_mspt = self._build_stat_card("服务器 MSPT", "--", "按 TPS 估算")
        accents = ("blue", "violet", "amber", "green", "cyan", "rose")
        for card, accent in zip(
                (self.stat_online, self.stat_total, self.stat_checked,
                 self.stat_ping, self.stat_tps, self.stat_mspt), accents):
            card.setProperty("accent", accent)
            stats.addWidget(card)
        lay.addLayout(stats)

        lower = QHBoxLayout()
        lower.setSpacing(12)
        lower.addWidget(self._build_line_card(), 3)
        lower.addWidget(self._build_activity_card(), 4)
        lay.addLayout(lower, 1)
        lay.addWidget(self._build_ping_card())
        return page

    def _build_ping_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("panel")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(self._card_title("玩家延迟"))
        head.addWidget(self._card_hint("服务器玩家列表 · 服务器测得"))
        head.addStretch(1)
        btn_refresh = QPushButton("刷新")
        btn_refresh.setObjectName("ghost")
        btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_refresh.setToolTip("立即刷新玩家延迟")
        btn_refresh.clicked.connect(self._manual_refresh_ping)
        head.addWidget(btn_refresh)
        lay.addLayout(head)

        self.ping_summary = QLabel("最高 -- · 最低 -- · 平均 --")
        self.ping_summary.setObjectName("cardHint")
        self.ping_summary.setWordWrap(True)
        lay.addWidget(self.ping_summary)

        body = QHBoxLayout()
        body.setSpacing(12)

        self.ping_table = QTableWidget(0, 2)
        self.ping_table.setObjectName("pingTable")
        self.ping_table.setHorizontalHeaderLabels(["玩家", "延迟"])
        self.ping_table.verticalHeader().setVisible(False)
        self.ping_table.verticalHeader().setDefaultSectionSize(26)
        self.ping_table.setEditTriggers(
            QAbstractItemView.EditTrigger.NoEditTriggers)
        self.ping_table.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectRows)
        self.ping_table.setSelectionMode(
            QAbstractItemView.SelectionMode.SingleSelection)
        self.ping_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.ping_table.setShowGrid(False)
        self.ping_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.Stretch)
        self.ping_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.ResizeToContents)
        self.ping_table.setMinimumHeight(112)
        self.ping_table.setMaximumHeight(180)
        body.addWidget(self.ping_table, 2)

        chart_box = QVBoxLayout()
        chart_box.setSpacing(4)
        chart_box.addWidget(self._card_hint("全服平均延迟趋势（最近 60 次采样）"))
        self.ping_chart = PingChart()
        chart_box.addWidget(self.ping_chart, 1)
        body.addLayout(chart_box, 3)
        lay.addLayout(body)
        return card

    def _build_stat_card(self, label: str, value: str, foot: str) -> QFrame:
        card = QFrame()
        card.setObjectName("statCard")
        card.setMinimumHeight(82)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 10, 14, 10)
        lay.setSpacing(1)
        label_label = QLabel(label)
        label_label.setObjectName("statLabel")
        lay.addWidget(label_label)
        value_label = QLabel(value)
        value_label.setObjectName("statValue")
        lay.addWidget(value_label)
        foot_label = QLabel(foot)
        foot_label.setObjectName("statFoot")
        lay.addWidget(foot_label)
        lay.addStretch(1)
        card.value_label = value_label
        return card

    def _build_line_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("panel")
        lc = QVBoxLayout(card)
        lc.setContentsMargins(16, 14, 16, 14)
        lc.setSpacing(10)

        lh = QHBoxLayout()
        lh.setSpacing(8)
        lh.addWidget(self._card_title("服务器线路"))
        lh.addWidget(self._card_hint("保存 4 条线路，测速后再上线"))
        lh.addStretch(1)
        self.line_hint = QLabel("")
        self.line_hint.setObjectName("lineHint")
        lh.addWidget(self.line_hint)
        lc.addLayout(lh)

        line_row = QHBoxLayout()
        line_row.setSpacing(6)
        line_row.addWidget(self._form_label("线路"))
        self.line_buttons: List[QPushButton] = []
        for i in range(1, 5):
            btn = QPushButton(str(i))
            btn.setObjectName("line-btn")
            btn.setCheckable(True)
            btn.setFixedSize(32, 32)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, idx=i: self._select_line(idx))
            self.line_buttons.append(btn)
            line_row.addWidget(btn)
        self.input_addr = QLineEdit()
        self.input_addr.setPlaceholderText("服务器地址，如 mc.example.com:25565")
        self.input_addr.setMinimumWidth(160)
        line_row.addWidget(self.input_addr, 1)
        lc.addLayout(line_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_ping = QPushButton("测速")
        btn_ping.setObjectName("primary")
        btn_ping.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ping.clicked.connect(self.ping_line)
        btn_row.addWidget(btn_ping)
        btn_save = QPushButton("保存线路")
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.clicked.connect(self.save_line)
        btn_row.addWidget(btn_save)
        btn_row.addStretch(1)
        lc.addLayout(btn_row)
        lc.addStretch(1)
        self.line_buttons[self.current_line - 1].setChecked(True)
        return card

    def _build_activity_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("panel")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(self._card_title("实时动态"))
        head.addWidget(self._card_hint("最近日志与聊天"))
        head.addStretch(1)
        btn_console = QPushButton("打开控制台")
        btn_console.setObjectName("ghost")
        btn_console.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_console.clicked.connect(lambda: self._go_page("console"))
        head.addWidget(btn_console)
        lay.addLayout(head)

        self.console_mini = QPlainTextEdit()
        self.console_mini.setObjectName("consoleMini")
        self.console_mini.setReadOnly(True)
        self.console_mini.setMaximumBlockCount(400)
        self.console_mini.setMinimumHeight(160)
        lay.addWidget(self.console_mini, 1)
        return card

    def _build_accounts_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(self._build_account_panel(), 3)

        right = QVBoxLayout()
        right.setSpacing(12)
        right.addWidget(self._build_run_card())
        right.addWidget(self._build_tips_card(), 1)
        lay.addLayout(right, 2)
        return page

    def _build_run_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("panel")
        ac = QVBoxLayout(card)
        ac.setContentsMargins(16, 14, 16, 14)
        ac.setSpacing(10)

        ah = QHBoxLayout()
        ah.addWidget(self._card_title("账号与运行"))
        ah.addWidget(self._card_hint("点选立即生效"))
        ah.addStretch(1)
        ac.addLayout(ah)

        add_row = QHBoxLayout()
        add_row.setSpacing(8)
        self.input_name = QLineEdit()
        self.input_name.setPlaceholderText("账号名")
        add_row.addWidget(self.input_name, 1)
        self.input_pwd = QLineEdit()
        self.input_pwd.setPlaceholderText("密码（可留空）")
        self.input_pwd.setEchoMode(QLineEdit.Password)
        add_row.addWidget(self.input_pwd, 1)
        ac.addLayout(add_row)
        btn_add = QPushButton("＋ 添加账号")
        btn_add.setObjectName("primary")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.clicked.connect(self.add_account)
        ac.addWidget(btn_add)

        ac.addWidget(self._divider())

        opt_row = QHBoxLayout()
        opt_row.setSpacing(10)
        self.cb_reconnect = CheckableBox("自动重连")
        self.cb_reconnect.setChecked(True)
        self.cb_reconnect.setToolTip("账号意外断开后，5 秒后自动重新连接")
        opt_row.addWidget(self.cb_reconnect)
        self.cb_login = CheckableBox("自动 /login")
        self.cb_login.setChecked(True)
        self.cb_login.setToolTip("进入服务器 3 秒后，用该账号密码自动发送 /login")
        opt_row.addWidget(self.cb_login)
        self.cb_respawn = CheckableBox("自动重生")
        self.cb_respawn.setChecked(True)
        self.cb_respawn.setToolTip("死亡后自动发送重生请求")
        self.cb_respawn.toggled.connect(self._on_respawn_toggle)
        opt_row.addWidget(self.cb_respawn)
        ac.addLayout(opt_row)

        gap_row = QHBoxLayout()
        gap_row.setSpacing(8)
        gap_row.addWidget(self._form_label("上号间隔"))
        self.spin_gap = QSpinBox()
        self.spin_gap.setRange(1, 300)
        self.spin_gap.setSuffix(" 秒")
        self.spin_gap.setFixedWidth(96)
        gap_row.addWidget(self.spin_gap)
        btn_gap = QPushButton("应用")
        btn_gap.setObjectName("ghost")
        btn_gap.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_gap.clicked.connect(
            lambda: self.bridge.log.emit(
                "system", f"[系统] 上号间隔已设为 {self.spin_gap.value()} 秒", ""))
        gap_row.addWidget(btn_gap)
        gap_row.addStretch(1)
        ac.addLayout(gap_row)

        tp_row = QHBoxLayout()
        tp_row.setSpacing(8)
        tp_row.addWidget(self._form_label("主账号"))
        self.input_main = QLineEdit()
        self.input_main.setPlaceholderText("主 bot 账号名（可选）")
        self.input_main.setMinimumWidth(130)
        tp_row.addWidget(self.input_main, 1)
        tp_row.addWidget(self._form_label("传送点上限"))
        self.spin_home_limit = QSpinBox()
        self.spin_home_limit.setRange(1, 200)
        self.spin_home_limit.setValue(20)
        self.spin_home_limit.setFixedWidth(80)
        tp_row.addWidget(self.spin_home_limit)
        self.cb_auto_offline = QCheckBox("任务后自动下线")
        self.cb_auto_offline.setChecked(True)
        self.cb_auto_offline.setToolTip(
            "被唤醒的子账号完成传送任务后自动下线（守护任务除外）")
        self.cb_auto_offline.toggled.connect(lambda _=False: self._sync_teleport())
        tp_row.addWidget(self.cb_auto_offline)
        tp_row.addStretch(1)
        ac.addLayout(tp_row)
        return card

    def _build_tips_card(self) -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        lay = QVBoxLayout(card)
        lay.setContentsMargins(16, 14, 16, 14)
        lay.setSpacing(6)
        lay.addWidget(self._card_title("小提示"))
        tips = [
            "勾选账号后可批量上线 / 下线 / 删除。",
            "连续失败会自动切换下一条线路，成功稳定后计数清零。",
            "密码非空时，进入服务器 3 秒后自动发送 /login。",
            "配置只会在点击「保存配置」后写入 config.json。",
        ]
        for tip in tips:
            label = QLabel("·  " + tip)
            label.setObjectName("cardHint")
            label.setWordWrap(True)
            lay.addWidget(label)
        lay.addStretch(1)
        return card

    def _build_console_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(self._build_console_box(), 4)

        side = QFrame()
        side.setObjectName("panel")
        sl = QVBoxLayout(side)
        sl.setContentsMargins(16, 14, 16, 14)
        sl.setSpacing(8)
        sl.addWidget(self._card_title("快捷指令"))
        sl.addWidget(self._card_hint("点击填入底部命令条，再按回车发送"))
        commands = [
            ("/list", "查看在线玩家"),
            ("/tps", "查看服务器 TPS"),
            ("/spawn", "回到出生点"),
            ("/home", "返回家"),
            ("get", "读取脚下坐标（私聊）"),
            ("sethome", "设置传送点（私聊）"),
        ]
        for cmd, desc in commands:
            btn = QPushButton(f"{cmd}    {desc}")
            btn.setObjectName("ghost")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setStyleSheet("text-align: left; padding: 7px 10px;")
            btn.clicked.connect(
                lambda _=False, c=cmd: (self.input_cmd.setText(c),
                                        self.input_cmd.setFocus()))
            sl.addWidget(btn)
        sl.addStretch(1)
        note = QLabel("聊天监控只显示聊天与私聊，不显示系统连接日志。")
        note.setObjectName("cardHint")
        note.setWordWrap(True)
        sl.addWidget(note)
        lay.addWidget(side, 1)
        return page

    def _build_console_box(self) -> QFrame:
        box = QFrame()
        box.setObjectName("panel")
        v = QVBoxLayout(box)
        v.setContentsMargins(16, 14, 16, 14)
        v.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(self._card_title("控制台"))
        self.console_count = QLabel("0 条")
        self.console_count.setObjectName("countChip")
        head.addWidget(self.console_count)
        head.addStretch(1)
        self.btn_mode_all = QPushButton("全部日志")
        self.btn_mode_all.setObjectName("mode-checked")
        self.btn_mode_all.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mode_chat = QPushButton("聊天监控")
        self.btn_mode_chat.setObjectName("mode")
        self.btn_mode_chat.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mode_all.clicked.connect(
            lambda: self._switch_mode("console", self.btn_mode_all,
                                      self.btn_mode_chat))
        self.btn_mode_chat.clicked.connect(
            lambda: self._switch_mode("monitor", self.btn_mode_chat,
                                      self.btn_mode_all))
        head.addWidget(self.btn_mode_all)
        head.addWidget(self.btn_mode_chat)
        v.addLayout(head)

        self.console = QPlainTextEdit()
        self.console.setObjectName("console")
        self.console.setReadOnly(True)
        self.console.setMaximumBlockCount(3000)
        self.console.setMinimumHeight(200)
        v.addWidget(self.console, 1)
        return box

    def _build_auto_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)
        lay.addWidget(self._build_auto_reply(), 1)
        return page

    def _build_messages_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        head = QFrame()
        head.setObjectName("panel")
        hl = QVBoxLayout(head)
        hl.setContentsMargins(18, 16, 18, 16)
        hl.setSpacing(6)
        hl.addWidget(self._card_title("游戏内回复文案"))
        desc = QLabel(
            "文案集中在 mcbot/messages.py 的文案表。先下载 JSON 编辑，再上传即可"
            "立即生效；恢复默认会删除自定义覆盖。键名不能改，含换行的文案会被拒绝。")
        desc.setObjectName("cardHint")
        desc.setWordWrap(True)
        hl.addWidget(desc)
        self.message_status = QLabel("")
        self.message_status.setObjectName("cardHint")
        hl.addWidget(self.message_status)
        row = QHBoxLayout()
        for text, obj in (("下载文案", "primary"), ("上传文案", ""),
                          ("恢复默认", "ghost")):
            btn = QPushButton(text)
            if obj:
                btn.setObjectName(obj)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(self.show_message_editor)
            row.addWidget(btn)
        row.addStretch(1)
        hl.addLayout(row)
        lay.addWidget(head)

        table_card = QFrame()
        table_card.setObjectName("panel")
        tl = QVBoxLayout(table_card)
        tl.setContentsMargins(18, 14, 18, 14)
        tl.setSpacing(8)
        tl.addWidget(self._card_title("文案预览"))
        self.message_table = QTableWidget(0, 2)
        self.message_table.setHorizontalHeaderLabels(["键名", "当前内容"])
        self.message_table.verticalHeader().setVisible(False)
        self.message_table.setEditTriggers(
            QTableWidget.EditTrigger.NoEditTriggers)
        self.message_table.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self.message_table.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents)
        self.message_table.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch)
        tl.addWidget(self.message_table, 1)
        lay.addWidget(table_card, 1)
        self._refresh_message_table()
        return page

    def _refresh_message_table(self) -> None:
        if not hasattr(self, "message_table"):
            return
        texts = message_table.effective()
        self.message_table.setRowCount(len(texts))
        for row, (key, value) in enumerate(texts.items()):
            self.message_table.setItem(row, 0, QTableWidgetItem(str(key)))
            self.message_table.setItem(row, 1, QTableWidgetItem(str(value)))
        total = len(texts)
        if message_table.has_override():
            self.message_status.setText(
                f"共 {total} 条 · 已启用自定义文案（{message_table.OVERRIDE_FILE.name}）")
        else:
            self.message_status.setText(f"共 {total} 条 · 当前使用默认文案")

    def _build_update_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        lay = QVBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        hero = QFrame()
        hero.setObjectName("updateHero")
        hl = QHBoxLayout(hero)
        hl.setContentsMargins(24, 20, 24, 18)
        hl.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(4)
        kicker = QLabel("更新源：GitHub · SSChen09/McBot-py")
        kicker.setObjectName("heroKicker")
        left.addWidget(kicker)
        title = QLabel("在线更新与热重载")
        title.setObjectName("updateTitle")
        left.addWidget(title)
        sub = QLabel("先检测最新提交，再下载安装；仅改动可热更模块时无需重启。")
        sub.setObjectName("updateSub")
        sub.setWordWrap(True)
        left.addWidget(sub)
        hl.addLayout(left, 3)

        right = QVBoxLayout()
        right.setSpacing(2)
        right.addStretch(1)
        self.upd_status = QLabel("尚未检查")
        self.upd_status.setObjectName("updateTitle")
        self.upd_status.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.upd_status)
        self.upd_via = QLabel("")
        self.upd_via.setObjectName("updateSub")
        self.upd_via.setAlignment(Qt.AlignmentFlag.AlignRight)
        right.addWidget(self.upd_via)
        right.addStretch(1)
        hl.addLayout(right, 2)
        lay.addWidget(hero)

        body = QHBoxLayout()
        body.setSpacing(12)

        info = QFrame()
        info.setObjectName("panel")
        il = QVBoxLayout(info)
        il.setContentsMargins(18, 16, 18, 16)
        il.setSpacing(9)
        il.addWidget(self._card_title("版本信息"))
        self.upd_current = QLabel("")
        self.upd_latest = QLabel("")
        self.upd_date = QLabel("")
        self.upd_notes = QPlainTextEdit()
        self.upd_notes.setObjectName("consoleMini")
        self.upd_notes.setReadOnly(True)
        self.upd_notes.setMaximumBlockCount(200)
        self.upd_notes.setMinimumHeight(90)
        self.upd_notes.setPlaceholderText(
            "点击「检查更新」后，这里会显示最新提交的更新说明。")
        for label in (self.upd_current, self.upd_latest, self.upd_date):
            label.setObjectName("updateNote")
            label.setWordWrap(True)
            il.addWidget(label)
        il.addWidget(self._form_label("更新说明"))
        il.addWidget(self.upd_notes, 1)
        self.upd_progress = QProgressBar()
        self.upd_progress.setRange(0, 100)
        self.upd_progress.setValue(0)
        self.upd_progress.setFormat("%p%")
        il.addWidget(self.upd_progress)
        body.addWidget(info, 3)

        actions = QFrame()
        actions.setObjectName("panel")
        al = QVBoxLayout(actions)
        al.setContentsMargins(18, 16, 18, 16)
        al.setSpacing(8)
        al.addWidget(self._card_title("操作"))
        self.btn_upd_check = QPushButton("检查更新")
        self.btn_upd_check.setObjectName("primary")
        self.btn_upd_download = QPushButton("⇩  下载更新包")
        self.btn_upd_install = QPushButton("安装并热重载")
        self.btn_upd_install.setObjectName("violet")
        self.btn_upd_reload = QPushButton("♻  仅热重载模块")
        self.btn_upd_restart = QPushButton("⟳  重启程序")
        self.btn_upd_restart.setObjectName("danger")
        for btn in (self.btn_upd_check, self.btn_upd_download,
                    self.btn_upd_install, self.btn_upd_reload,
                    self.btn_upd_restart):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            al.addWidget(btn)
        self.btn_upd_check.clicked.connect(lambda: self._check_update(True))
        self.btn_upd_download.clicked.connect(self._download_update)
        self.btn_upd_install.clicked.connect(self._install_update)
        self.btn_upd_reload.clicked.connect(self._reload_update)
        self.btn_upd_restart.clicked.connect(self._restart_update)
        al.addStretch(1)
        note = QLabel(
            "下载优先直连 GitHub，失败后自动尝试 ghfast.top 等加速站点。"
            "安装会先备份到 backups/，并保留 config.json、logs 与 .git。")
        note.setObjectName("cardHint")
        note.setWordWrap(True)
        al.addWidget(note)
        body.addWidget(actions, 2)
        lay.addLayout(body, 1)
        return page

    def _build_settings_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        lay = QHBoxLayout(page)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(12)

        general = QFrame()
        general.setObjectName("panel")
        gl = QVBoxLayout(general)
        gl.setContentsMargins(18, 16, 18, 16)
        gl.setSpacing(10)
        gl.addWidget(self._card_title("常规"))
        gl.addWidget(self._card_hint("Web 登录密钥、配置保存与日志"))

        btn_key = QPushButton("🔑  Web 登录密钥")
        btn_key.clicked.connect(self.show_web_key)
        gl.addWidget(btn_key)
        btn_msg = QPushButton("文案管理器")
        btn_msg.clicked.connect(self.show_message_editor)
        gl.addWidget(btn_msg)
        btn_save = QPushButton("保存配置")
        btn_save.setObjectName("primary")
        btn_save.clicked.connect(self.save_config)
        gl.addWidget(btn_save)
        btn_log = QPushButton("📂  打开日志文件夹")
        btn_log.setObjectName("ghost")
        btn_log.clicked.connect(self.open_log_dir)
        gl.addWidget(btn_log)
        gl.addStretch(1)
        about = QLabel(f"McBot {_APP_VERSION}  ·  多账号 Minecraft 机器人\n"
                       "Web 控制台与桌面端共享同一套账号状态。")
        about.setObjectName("cardHint")
        about.setWordWrap(True)
        gl.addWidget(about)
        lay.addWidget(general, 1)

        upd = QFrame()
        upd.setObjectName("panel")
        ul = QVBoxLayout(upd)
        ul.setContentsMargins(18, 16, 18, 16)
        ul.setSpacing(10)
        ul.addWidget(self._card_title("更新选项"))
        ul.addWidget(self._card_hint("启动时自动检查，或手动填写加速代理"))
        self.cb_update_auto = CheckableBox("启动时自动检查更新")
        self.cb_update_auto.setChecked(True)
        self.cb_update_auto.toggled.connect(self._on_update_auto_toggle)
        ul.addWidget(self.cb_update_auto)
        ul.addWidget(self._form_label("自定义加速前缀（可选）"))
        self.input_proxy = QLineEdit()
        self.input_proxy.setPlaceholderText("如 https://ghfast.top/{url}")
        ul.addWidget(self.input_proxy)
        btn_apply_proxy = QPushButton("应用更新设置")
        btn_apply_proxy.clicked.connect(self._apply_update_settings)
        ul.addWidget(btn_apply_proxy)
        ul.addWidget(self._divider())
        repo = QLabel(
            '<a href="https://github.com/SSChen09/McBot-py" '
            'style="color:#67e8f9;">github.com/SSChen09/McBot-py</a>')
        repo.setOpenExternalLinks(True)
        ul.addWidget(repo)
        ul.addStretch(1)
        lay.addWidget(upd, 1)
        return page

    def _build_account_panel(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("panel")
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(16, 16, 16, 16)
        lay.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(self._card_title("账号列表"))
        head.addWidget(self._card_hint("勾选后批量操作"))
        head.addStretch(1)
        self.selected_label = QLabel("已选 0 / 0")
        self.selected_label.setObjectName("countChip")
        head.addWidget(self.selected_label)
        lay.addLayout(head)

        self.list_lay = QVBoxLayout()
        self.list_lay.setSpacing(6)
        self.list_lay.setContentsMargins(0, 0, 4, 0)
        self.empty_state = self._build_empty_state()
        self.list_lay.addWidget(self.empty_state)
        self.list_lay.addStretch(1)
        list_host = QWidget()
        list_host.setLayout(self.list_lay)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(list_host)
        lay.addWidget(scroll, 1)

        lay.addLayout(self._build_action_grid())
        return panel

    def _build_empty_state(self) -> QFrame:
        box = QFrame()
        box.setObjectName("empty")
        box.setMinimumHeight(240)
        v = QVBoxLayout(box)
        v.setContentsMargins(20, 24, 20, 24)
        v.setSpacing(6)
        v.addStretch(1)
        icon = QLabel("🎮")
        icon.setObjectName("emptyIcon")
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(icon)
        title = QLabel("还没有账号")
        title.setObjectName("emptyTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(title)
        hint = QLabel("在右侧填写账号名并添加，或从 Web 控制台导入")
        hint.setObjectName("emptyHint")
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        v.addWidget(hint)
        v.addStretch(1)
        return box

    def _build_action_grid(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(6)
        specs = [
            ("全选", "ghost", self.select_all),
            ("反选", "ghost", self.invert_select),
            ("清空", "ghost", self.clear_select),
            ("上线所选", "primary", self.online_selected),
            ("下线所选", None, self.offline_selected),
            ("重置重连", None, self.reset_reconnect),
            ("删除所选", "danger", self.delete_selected),
            ("日志文件夹", "ghost", self.open_log_dir),
        ]
        for i, (text, obj, slot) in enumerate(specs):
            btn = QPushButton(text)
            if obj:
                btn.setObjectName(obj)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding,
                              QSizePolicy.Policy.Fixed)
            btn.clicked.connect(slot)
            grid.addWidget(btn, i // 4, i % 4)
        for col in range(4):
            grid.setColumnStretch(col, 1)
        return grid

    def _build_cmdbar(self) -> QFrame:
        cmd_bar = QFrame()
        cmd_bar.setObjectName("cmdbar")
        cmd_row = QHBoxLayout(cmd_bar)
        cmd_row.setContentsMargins(12, 8, 12, 8)
        cmd_row.setSpacing(8)
        self.combo_cmd = QComboBox()
        self.combo_cmd.addItems(["发送到所选"])
        self.combo_cmd.setMinimumWidth(140)
        cmd_row.addWidget(self.combo_cmd)
        self.input_cmd = QLineEdit()
        self.input_cmd.setPlaceholderText("输入聊天内容或 /命令，回车发送给勾选的在线账号")
        cmd_row.addWidget(self.input_cmd, 1)
        btn_send = QPushButton("发送  ⏎")
        btn_send.setObjectName("primary")
        btn_send.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_send.clicked.connect(self.send_command)
        cmd_row.addWidget(btn_send)
        self.input_cmd.returnPressed.connect(self.send_command)
        return cmd_bar

    @staticmethod
    def _card_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("cardTitle")
        return label

    @staticmethod
    def _card_hint(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("cardHint")
        return label

    @staticmethod
    def _form_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("formLabel")
        return label

    @staticmethod
    def _divider() -> QFrame:
        line = QFrame()
        line.setObjectName("divider")
        line.setFixedHeight(1)
        return line

    # ---- 更新页逻辑 ----
    def _refresh_update_page(self) -> None:
        if not hasattr(self, "upd_status"):
            return
        state = self.updater.state()
        self.upd_status.setText(state.get("message") or "尚未检查")
        via = state.get("via") or state.get("source") or ""
        self.upd_via.setText(("来源：" + via) if via else "")
        current = state.get("current_sha") or ""
        latest = state.get("latest_sha") or ""
        self.upd_current.setText(
            f"当前版本：v{state.get('current', _APP_VERSION)}"
            + (f"  ·  {current[:7]}" if current else "  ·  本地源码"))
        self.upd_latest.setText(
            "最新提交：" + (latest[:7] if latest else "尚未获取"))
        checked = state.get("last_check_text") or "从未"
        self.upd_date.setText(f"最近检查：{checked}")
        notes = state.get("notes") or ""
        if self.upd_notes.toPlainText() != notes:
            self.upd_notes.setPlainText(notes)
        self.upd_progress.setValue(int(state.get("progress") or 0))
        busy = bool(state.get("busy"))
        available = bool(state.get("available"))
        installed = bool(state.get("installing"))
        self.btn_upd_check.setEnabled(not busy)
        self.btn_upd_download.setEnabled(not busy and available)
        self.btn_upd_install.setEnabled(not busy and available)
        self.btn_upd_reload.setEnabled(not busy and not installed)
        self.btn_upd_restart.setEnabled(not busy)

    def _on_update_auto_toggle(self, on: bool) -> None:
        self.updater.configure(auto_check=bool(on))
        self.log("system", "[更新] 启动自动检查已" + ("开启" if on else "关闭"))

    def _apply_update_settings(self) -> None:
        proxy = self.input_proxy.text().strip()
        self.updater.configure(proxy=proxy,
                               auto_check=self.cb_update_auto.isChecked())
        self.save_config()
        self.log("system", "[更新] 更新设置已保存"
                  + (f"，代理：{proxy}" if proxy else ""))

    def _check_update(self, force: bool = True) -> None:
        if not self.updater.check_async(force=force):
            self.log("system", "[更新] 当前有任务在进行，请稍后再试")
        else:
            self._go_page("update")

    def _download_update(self) -> None:
        if not self.updater.download_async():
            self.log("system", "[更新] 当前没有可下载的更新，或已有任务在进行")

    def _install_update(self) -> None:
        state = self.updater.state()
        if state.get("restart_required"):
            pass
        answer = QMessageBox.question(
            self, "安装更新",
            "将下载并覆盖源码（会先自动备份），是否继续？\n"
            "若改动包含 GUI/Web 文件，安装后需要重启程序。")
        if answer != QMessageBox.StandardButton.Yes:
            return
        if not self.updater.install_async():
            self.log("system", "[更新] 当前无法安装，请先检查更新")

    def _reload_update(self) -> None:
        if not self.updater.reload_async():
            self.log("system", "[更新] 当前有任务在进行，请稍后再试")

    def _restart_update(self) -> None:
        answer = QMessageBox.question(
            self, "重启程序", "重启会断开全部账号，是否继续？")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.save_config()
        self._restart_app()

    def _restart_app(self) -> None:
        from PySide6.QtCore import QProcess
        self.save_config()
        argv = ([sys.executable] if getattr(sys, "frozen", False)
                else [sys.executable] + sys.argv)
        ok, _ = QProcess.startDetached(argv[0], argv[1:])
        if not ok:
            QMessageBox.warning(self, "重启失败", "无法启动新的程序进程。")
            return
        QApplication.quit()

    def _build_auto_reply(self) -> QFrame:
        """自动回复面板：总开关 + 主人名单 + 规则表（增删）。"""
        box = QFrame()
        box.setObjectName("panel")
        v = QVBoxLayout(box)
        v.setContentsMargins(14, 10, 14, 10)
        v.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(self._card_title("自动回复"))
        head.addWidget(self._card_hint("检测私聊 → 回复 / 执行命令 / 传送点"))
        head.addStretch(1)
        self.cb_auto_reply = CheckableBox("启用")
        self.cb_auto_reply.setChecked(False)
        self.cb_auto_reply.toggled.connect(self._on_auto_reply_toggle)
        head.addWidget(self.cb_auto_reply)
        v.addLayout(head)

        masters_row = QHBoxLayout()
        masters_row.setSpacing(8)
        masters_row.addWidget(self._form_label("主人名单"))
        self.input_masters = QLineEdit()
        self.input_masters.setPlaceholderText(
            "逗号分隔，如 Steve, Alex；仅名单内玩家可触发「仅主人」规则与传送点命令")
        self.input_masters.editingFinished.connect(self._sync_auto_reply)
        masters_row.addWidget(self.input_masters, 1)
        v.addLayout(masters_row)

        # 规则表：触发词 / 回复 / 执行命令 / 仅主人
        # 列宽交互式（可拖动表头分隔线调整），初始按比例分配
        self.table_rules = QTableWidget(0, 4)
        self.table_rules.setHorizontalHeaderLabels(
            ["触发词", "回复内容", "执行命令", "仅主人"])
        tips = [
            "留空表示任意私聊都触发",
            "支持 {name} / {msg} 占位符",
            "不带 / 也可以，发送时自动作为命令",
            "仅「主人名单」内的玩家可触发",
        ]
        for col, tip in enumerate(tips):
            self.table_rules.horizontalHeaderItem(col).setToolTip(tip)
        header = self.table_rules.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.ResizeToContents)
        header.setMinimumSectionSize(80)
        header.setStretchLastSection(False)
        self.table_rules.verticalHeader().setVisible(False)
        self.table_rules.verticalHeader().setDefaultSectionSize(30)
        self.table_rules.setAlternatingRowColors(True)
        self.table_rules.setSelectionBehavior(
            QTableWidget.SelectionBehavior.SelectRows)
        self.table_rules.setMinimumHeight(108)
        self.table_rules.itemChanged.connect(lambda _: self._sync_auto_reply())
        v.addWidget(self.table_rules, 1)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        btn_add = QPushButton("＋ 添加规则")
        btn_add.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_add.clicked.connect(self._add_rule_row)
        btns.addWidget(btn_add)
        btn_del = QPushButton("删除所选")
        btn_del.setObjectName("danger")
        btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_del.clicked.connect(self._del_rule_row)
        btns.addWidget(btn_del)
        btns.addStretch(1)
        btns.addWidget(self._card_hint("触发词留空 = 任意私聊"))
        v.addLayout(btns)
        return box

    # ---- 自动回复 ----
    def _on_auto_reply_toggle(self, on: bool) -> None:
        self._sync_auto_reply()
        self.log("system", f"[系统] 自动回复已{'启用' if on else '关闭'}")

    def _add_rule_row(self) -> None:
        r = self.table_rules.rowCount()
        self.table_rules.insertRow(r)
        for c, val in enumerate(("", "", "", "")):
            self.table_rules.setItem(r, c, QTableWidgetItem(val))
        # 仅主人列用复选框样式
        item = self.table_rules.item(r, 3)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        item.setCheckState(Qt.CheckState.Unchecked)

    def _del_rule_row(self) -> None:
        rows = sorted({i.row() for i in self.table_rules.selectedIndexes()},
                      reverse=True)
        for r in rows:
            self.table_rules.removeRow(r)
        self._sync_auto_reply()

    def _sync_auto_reply(self) -> None:
        """表格/UI → 引擎。"""
        eng = self.auto_reply
        eng.enabled = self.cb_auto_reply.isChecked()
        eng.masters = [s.strip() for s in
                       self.input_masters.text().split(",") if s.strip()]
        eng.rules = []
        for r in range(self.table_rules.rowCount()):
            def cell(c: int) -> str:
                it = self.table_rules.item(r, c)
                return it.text().strip() if it else ""
            owner_item = self.table_rules.item(r, 3)
            eng.rules.append(ReplyRule(
                trigger=cell(0), reply=cell(1), command=cell(2),
                owner_only=(owner_item is not None
                            and owner_item.checkState() == Qt.CheckState.Checked)))

    def _load_rules_to_table(self) -> None:
        """引擎 → 表格（启动加载配置时用）。"""
        self.table_rules.blockSignals(True)
        self.table_rules.setRowCount(0)
        for rule in self.auto_reply.rules:
            r = self.table_rules.rowCount()
            self.table_rules.insertRow(r)
            self.table_rules.setItem(r, 0, QTableWidgetItem(rule.trigger))
            self.table_rules.setItem(r, 1, QTableWidgetItem(rule.reply))
            self.table_rules.setItem(r, 2, QTableWidgetItem(rule.command))
            owner = QTableWidgetItem("仅主人" if rule.owner_only else "")
            owner.setFlags(owner.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            owner.setCheckState(
                Qt.CheckState.Checked if rule.owner_only
                else Qt.CheckState.Unchecked)
            self.table_rules.setItem(r, 3, owner)
        self.input_masters.setText(", ".join(self.auto_reply.masters))
        self.cb_auto_reply.setChecked(self.auto_reply.enabled)
        self.table_rules.blockSignals(False)

    def _emit_chat(self, text: str, name: str) -> None:
        """recv 线程聊天回调：入信号桥（日志 + 私聊检测）。"""
        # 服务器回执（保存成功/失败、家不存在）由主线程的传送流程读取
        self.bridge.chat.emit(name, text)
        self.bridge.log.emit("chat", text, name)
        self.bridge.private.emit(name, text)

    def _on_private(self, name: str, text: str) -> None:
        """主线程：私聊检测 + 自动回复执行。"""
        row = self.row_index.get(name)
        if row is None or row.client is None or not row.client.running:
            return
        self.handle_private_chat(row.client, name, text)

    def handle_private_chat(self, client: McBotClient, name: str,
                            text: str) -> None:
        """检测私聊 → 命中规则 → 回复/执行命令。"""
        sender = content = None
        try:
            parsed = parse_private_chat(text, name)
            if parsed is None:
                return
            sender, content = parsed
            self.log("system", f"[{name}] 📩 私聊来自 {sender}: {content}")
            if self.key_commands.handle(
                    sender, content, self.auto_reply.masters,
                    reply=lambda text, log_text="": self._reply_key(
                        client, name, sender, text, log_text),
                    log=lambda text: self.log("system", f"[{name}] {text}"),
                    status_provider=lambda: serverstats.format_info(client),
                    ping_provider=lambda: client.get_player_pings()):
                return
            if self.teleport.handle(
                    name, sender, content, self.auto_reply.masters,
                    send_command=lambda command, n=name: self._send_command_to(
                        n, command),
                    reply=lambda text, log_text="": self._reply_teleport(
                        name, sender, text, log_text),
                    log=lambda text: self.bridge.log.emit(
                        "system", f"[{name}] {text}", "")):
                return
            if self.chat_commands.handle(
                    name, sender, content, self.auto_reply.masters,
                    send_command=lambda command, n=name: self._send_command_to(
                        n, command),
                    reply=lambda text, log_text="": self._reply_teleport(
                        name, sender, text, log_text),
                    log=lambda text: self.bridge.log.emit(
                        "system", f"[{name}] {text}", "")):
                return
            hits = self.auto_reply.match(sender, content)
            for rule in hits:
                reply = self.auto_reply.render(rule.reply, sender, content)
                cmd = self.auto_reply.render(rule.command, sender, content)
                if reply:
                    client.send_chat(reply)
                    self.log("system", f"[{name}] 💬 自动回复 {sender}: {reply}")
                if cmd:
                    client.send_command(cmd)
                    self.log("system", f"[{name}] ⚙️ 自动执行: {cmd}")
        except Exception as exc:
            if sender is not None:
                self.log("system", f"[{name}] 自动回复出错: {exc}")

    def _reply_key(self, client: McBotClient, name: str, sender: str,
                   text: str, log_text: str = "") -> None:
        """以 /tell 私聊回复密钥命令，避免密钥进入公屏。"""
        if not client.running:
            return
        commands = chat_text.private_commands(sender, text)
        for command in commands:
            client.send_command(command)
        shown = log_text or text
        if len(commands) > 1:
            shown += f"（分 {len(commands)} 条发送）"
        self.log("system", f"[{name}] 🔏 私聊回复 {sender}: {shown}")

    def _send_command_to(self, name: str, command: str) -> None:
        """按账号名取当前客户端发送命令；定时器线程也会调用，失败抛异常。"""
        row = self.row_index.get(name)
        client = row.client if row is not None else None
        if client is None or not client.running:
            raise RuntimeError("账号未在线")
        client.send_command(command)

    # ---- 传送路由（主账号 + 子账号共享传送点） ----

    def _teleport_is_online(self, name: str) -> bool:
        row = self.row_index.get(name)
        if row is None:
            return False
        client = row.client
        return bool(row.status == "在线" and client is not None
                    and getattr(client, "running", False))

    def _teleport_wake(self, name: str) -> None:
        """后台线程调用：通过 Qt 信号切回主线程启动账号。"""
        self.bridge.teleport_wake.emit(name)

    def _teleport_wake_slot(self, name: str) -> None:
        row = self.row_index.get(name)
        if row is None:
            self.log("system", f"[{name}] ⚠ 传送路由失败：账号不存在")
            return
        self._start_account(name)

    def _teleport_offline(self, name: str) -> None:
        """后台线程调用：任务结束，把被唤醒的子账号切回主线程下线。"""
        self.bridge.teleport_offline.emit(name)

    def _teleport_offline_slot(self, name: str) -> None:
        row = self.row_index.get(name)
        if row is None or row.status not in ("在线", "连接中"):
            return
        row.manual_stop = True
        row.fail_count = 0
        if row.client is not None:
            try:
                row.client.disconnect()
            except Exception:
                pass
            row.client = None
        row.set_status("离线")
        self.log("system", f"[{name}] ⛔ 传送任务结束，自动下线")
        self._refresh_counters()

    def _sync_teleport(self) -> None:
        names = [r.account_name for r in self.rows]
        main_account = self.input_main.text().strip() if hasattr(
            self, "input_main") else ""
        try:
            home_limit = int(self.spin_home_limit.value()) if hasattr(
                self, "spin_home_limit") else 20
        except (TypeError, ValueError):
            home_limit = 20
        auto_offline = (self.cb_auto_offline.isChecked()
                        if hasattr(self, "cb_auto_offline") else True)
        self.teleport.configure(
            main_account=main_account,
            home_limit=max(1, min(200, home_limit)),
            accounts=names,
            auto_offline=auto_offline)

    def _reply_teleport(self, name: str, sender: str, text: str,
                        log_text: str = "") -> None:
        """传送流程的私聊回复：可能在定时器线程执行，日志走信号桥。"""
        try:
            commands = chat_text.private_commands(sender, text)
            for command in commands:
                self._send_command_to(name, command)
        except Exception as exc:
            self.bridge.log.emit(
                "system", f"[{name}] 私聊回复失败: {exc}", "")
            return
        shown = log_text or text
        if len(commands) > 1:
            shown += f"（分 {len(commands)} 条发送）"
        self.bridge.log.emit(
            "system", f"[{name}] 🔏 私聊回复 {sender}: {shown}", "")

    def _build_statusbar(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("statusbar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(14, 7, 14, 7)
        lay.setSpacing(10)

        self.status_left = QLabel("McBot 离线模式 · 未连接服务器")
        self.status_left.setObjectName("statusText")
        lay.addWidget(self.status_left)
        lay.addStretch(1)

        # 游戏状态：生命 / 饥饿 / 坐标（取第一个在线账号）
        self.status_game = QLabel("❤ --  🍗 --  XYZ --")
        self.status_game.setObjectName("statusGame")
        lay.addWidget(self.status_game)
        lay.addWidget(make_vsep())

        # 服务器延迟
        self.status_ping = QLabel("延迟 --")
        self.status_ping.setObjectName("statusPing")
        self.status_ping.setToolTip("当前线路延迟，每 5 秒测一次")
        lay.addWidget(self.status_ping)
        lay.addWidget(make_vsep())

        # 服务器性能（世界时间估算）
        self.status_perf = QLabel("TPS -- · MSPT --")
        self.status_perf.setObjectName("statusPerf")
        self.status_perf.setToolTip(
            "TPS 由服务器 UpdateTime 世界时间估算；MSPT 按 1000/TPS 估算")
        lay.addWidget(self.status_perf)
        lay.addWidget(make_vsep())

        # 系统信息：内存 / 网络上下行（系统版本放 tooltip）
        self.status_sys = QLabel("内存 -- · ↓ -- ↑ --")
        self.status_sys.setObjectName("statusSys")
        self.status_sys.setToolTip(
            f"{self._sys_version} · 内存已用/总量 · 网络下行/上行速率")
        lay.addWidget(self.status_sys)
        lay.addWidget(make_vsep())

        self.checked_label = QLabel("已勾选 0")
        self.checked_label.setObjectName("statusChecked")
        lay.addWidget(self.checked_label)
        return bar

    # ---- 状态栏定时刷新 ----
    def _status_client(self) -> Optional[McBotClient]:
        """取第一个在线的客户端用于展示游戏状态。"""
        for r in self.rows:
            if r.online and r.client is not None:
                return r.client
        return None

    def _refresh_status(self) -> None:
        """每 500ms tick：游戏状态；分频 1s 刷系统信息、5s 测延迟。"""
        self._status_tick += 1

        # 游戏状态（生命/饥饿/坐标）
        client = self._status_client()
        if client is not None:
            hp = max(client.health, 0.0)
            food = int(max(client.food, 0.0))
            self.status_game.setText(
                f"❤ {hp:.1f}  🍗 {food}  "
                f"XYZ {client.x:.1f} / {client.y:.1f} / {client.z:.1f}")
            perf = client.server_stats.snapshot()
            self.status_perf.setText(
                "TPS {tps} · MSPT {mspt}".format(
                    tps=f"{perf['tps']:.1f}" if perf["tps"] is not None else "--",
                    mspt=f"{perf['mspt']:.0f}ms" if perf["mspt"] is not None else "--"))
        else:
            self.status_game.setText("❤ --  🍗 --  XYZ --")
            self.status_perf.setText("TPS -- · MSPT --")

        # 延迟显示（按高低着色）
        if self._latency_ms is None:
            if self._latency_err:
                text = self._latency_err
            elif self._status_tick > 2:
                text = "延迟 超时"
            else:
                text = "延迟 --"
            color = C_RED_FG if text == "延迟 超时" or self._latency_err else C_MUTED
            self.status_ping.setText(text)
            self.status_ping.setStyleSheet(f"color: {color};")
        else:
            ms = self._latency_ms
            color = C_GREEN if ms < 80 else (C_YELLOW if ms < 160 else C_RED_FG)
            self.status_ping.setText(f"延迟 {ms} ms")
            self.status_ping.setStyleSheet(f"color: {color};")

        # 每 2 tick（~1s）：内存 + 网络速率
        if self._status_tick % 2 == 0:
            # 同时刷新账号计数、TPS 与玩家延迟卡片（延迟卡片内部按 3 秒节流）
            self._refresh_counters()
            try:
                mem = psutil.virtual_memory()
                self.status_sys.setText(
                    f"内存 {mem.used / 2**30:.1f}/{mem.total / 2**30:.1f}GiB "
                    f"({mem.percent:.0f}%) · "
                    f"↓ {self._fmt_rate(self._net_down)} ↑ {self._fmt_rate(self._net_up)}")
                io = psutil.net_io_counters()
                now = time.monotonic()
                if self._net_prev is not None:
                    t0, rx0, tx0 = self._net_prev
                    dt = now - t0
                    if dt > 0:
                        self._net_down = max((io.bytes_recv - rx0) / dt, 0.0)
                        self._net_up = max((io.bytes_sent - tx0) / dt, 0.0)
                self._net_prev = (now, io.bytes_recv, io.bytes_sent)
            except Exception:
                pass

        # 每 10 tick（~5s）：后台测一次服务器延迟
        if (self._status_tick % 10 == 0 and not self._latency_busy
                and self.input_addr.text().strip()):
            self._ping_latency()

    @staticmethod
    def _fmt_rate(bps: float) -> str:
        if bps >= 2**20:
            return f"{bps / 2**20:.1f}MiB/s"
        if bps >= 2**10:
            return f"{bps / 2**10:.1f}KiB/s"
        return f"{bps:.0f}B/s"

    def _ping_latency(self) -> None:
        """后台线程做 status ping 计时，不阻塞 UI。"""
        host, port = self._parse_addr()
        self._latency_busy = True

        def worker() -> None:
            t0 = time.monotonic()
            try:
                McBotClient.ping_server(host, port, timeout=3.0)
                ms = int((time.monotonic() - t0) * 1000)
                self._latency_ms = ms
                self._latency_err = ""
            except socket.gaierror:
                self._latency_ms = None
                self._latency_err = "解析失败"
            except Exception:
                self._latency_ms = None
                self._latency_err = "超时"
            finally:
                self._latency_busy = False

        threading.Thread(target=worker, daemon=True).start()

    # ---- 日志 ----
    def log(self, kind: str, text: str, account: str = "") -> None:
        """主线程直接写日志（后台线程请用 bridge.log.emit）。"""
        self._on_log(kind, text, account)

    def _online_count(self) -> int:
        return sum(1 for r in self.rows if r.online)

    def _console_visible(self, kind: str, text: str) -> bool:
        """全部日志 = 全部；聊天监控 = 聊天与私聊/回复相关记录。"""
        if self._console_mode == "console":
            return True
        return kind == "chat" or any(
            t in text for t in ("📩", "💬", "⚙️", "🔏"))

    def _on_log(self, kind: str, text: str, account: str = "") -> None:
        if kind == "chat" and account:
            self._write_chat_file(account, text)
            self._chat_merger.add(text, account)
            return
        self._commit_log(kind, text, account)

    def _flush_chat_line(self, text: str, accounts: List[str]) -> None:
        """合并窗口到期：把多账号收到的相同聊天输出为一行。"""
        account = accounts[0] if accounts else ""
        show = format_chat_line(text, accounts, self._online_count())
        self._commit_log("chat", text, account, show)

    def _write_chat_file(self, account: str, text: str) -> None:
        """每个账号独立聊天记录：logs/chats/<账号>.log。"""
        ts = time.strftime('%Y-%m-%d %H:%M:%S')
        try:
            CHAT_DIR.mkdir(parents=True, exist_ok=True)
            safe = "".join(c for c in account
                           if c not in '\\/:*?"<>|').strip() or "unknown"
            chat_file = CHAT_DIR / f"{safe}.log"
            _rotate_log(chat_file)
            with open(chat_file, "a", encoding="utf-8") as f:
                f.write(f"{ts} {text}\n")
        except OSError:
            pass

    def _commit_log(self, kind: str, text: str, account: str = "",
                    show: Optional[str] = None) -> None:
        # 多账号（≥2 在线）时聊天按账号区分显示；单账号时原样显示
        if show is None:
            show = text
            if kind == "chat" and account and self._online_count() >= 2:
                show = f"[{account}] {text}"
        ts = time.strftime('%Y-%m-%d %H:%M:%S')
        self._log_seq += 1
        self._log_lines.append((self._log_seq, kind, show, ts, account))
        if len(self._log_lines) > 2000:
            self._log_lines = self._log_lines[-1500:]
        if self._console_visible(kind, show):
            self._append_console(kind, show, ts)
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            _rotate_log(LOG_FILE)
            with open(LOG_FILE, "a", encoding="utf-8") as f:
                f.write(f"{ts} {show}\n")
        except OSError:
            pass

    def _append_console(self, kind: str, text: str, ts: str) -> None:
        """按类别着色写入控制台：时间戳灰、系统暗、聊天亮、错误红、成功绿。"""
        color = C_DIM if kind == "system" else "#d6e2f0"
        if any(t in text for t in ("❌", "⛔", "⚠", "失败", "错误", "超时")):
            color = C_RED_FG
        elif any(t in text for t in ("✅", "✔", "成功")):
            color = "#56d364"
        elif any(t in text for t in ("📩", "💬", "⚙️", "🔏")):
            color = C_CYAN

        cur = self.console.textCursor()
        cur.movePosition(QTextCursor.MoveOperation.End)
        ts_fmt = QTextCharFormat()
        ts_fmt.setForeground(QColor("#4d5a6c"))
        cur.insertText(f"{ts} ", ts_fmt)
        body_fmt = QTextCharFormat()
        body_fmt.setForeground(QColor(color))
        cur.insertText(text + "\n", body_fmt)
        self.console.setTextCursor(cur)
        self.console.ensureCursorVisible()
        if hasattr(self, "console_mini"):
            self.console_mini.appendPlainText(f"{ts}  {text}")
        count = max(self.console.blockCount() - 1, 0)
        self.console_count.setText(f"{count} 条")

    def _switch_mode(self, mode: str, active: QPushButton, other: QPushButton) -> None:
        self._console_mode = mode
        active.setObjectName("mode-checked")
        other.setObjectName("mode")
        for w in (active, other):
            w.style().unpolish(w)
            w.style().polish(w)
        # 重建显示：重放日志并按类别着色
        self.console.clear()
        for _seq, kind, text, ts, _account in self._log_lines:
            if self._console_visible(kind, text):
                self._append_console(kind, text, ts)

    def open_log_dir(self) -> None:
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(str(LOG_DIR))

    # ---- 连接逻辑 ----
    def _parse_addr(self, addr: Optional[str] = None) -> tuple:
        text = self.input_addr.text() if addr is None else addr
        return parse_addr(text)

    def _line_addr(self, line_no: int) -> str:
        """某条线路的地址：优先取已保存的，否则用输入框里的当前地址。"""
        saved = line_address(self.line_addresses, line_no)
        return saved or self.input_addr.text().strip()

    def _apply_line(self, idx: int) -> None:
        """把界面切到某条线路（不回写输入框里的旧地址）。"""
        self.current_line = idx
        for i, btn in enumerate(self.line_buttons):
            btn.setChecked(i == idx - 1)
        saved = self.line_addresses.get(idx, "")
        if saved:
            self.input_addr.setText(saved)
        self.line_hint.setText("已保存" if saved else "")
        self.line_hint.setToolTip(saved)

    def online_selected(self) -> None:
        targets = [r for r in self.rows if r.is_checked() and r.status != "在线"]
        if not targets:
            self.log("system", "[系统] 没有可上线的勾选账号")
            return
        self.header_addr.setText(
            f"{self.input_addr.text()}  ·  离线模式")
        # 按上号间隔逐个连接
        delay = self.spin_gap.value() * 1000
        for i, row in enumerate(targets):
            QTimer.singleShot(i * delay, lambda name=row.account_name:
                              self._start_account(name))
        self.log("system", f"[系统] 开始上线 {len(targets)} 个账号，"
                           f"间隔 {self.spin_gap.value()} 秒")

    def _start_account(self, name: str) -> None:
        row = self.row_index.get(name)
        if row is None or row.status == "在线" or row.status == "连接中":
            return
        row.manual_stop = False
        line_no = row.line_no or self.current_line
        addr = self._line_addr(line_no)
        if not addr:
            self.log("system", f"[{name}] ⚠ 线路 {line_no} 没有地址，请先填写或保存")
            return
        host, port = self._parse_addr(addr)
        threading.Thread(target=self._connect_worker,
                         args=(row, host, port, line_no),
                         daemon=True).start()

    def _connect_worker(self, row: AccountRow, host: str, port: int,
                        line_no: int) -> None:
        name = row.account_name
        self.bridge.status.emit(name, "连接中")
        self.bridge.log.emit("system", f"[{name}] 线路 {line_no}: {host}:{port}", "")
        try:
            client = McBotClient(
                host, port=port, username=name,
                on_chat=lambda text, n=name: self._emit_chat(text, n),
                on_disconnect=lambda reason, n=name: self._cb_disconnect(n, reason),
                on_teleport=lambda x, y, z, n=name: self.bridge.teleported.emit(
                    n, x, y, z),
                auto_respawn=self.cb_respawn.isChecked(),
            )
            client.connect()
            row.client = client
            row.line_no = line_no
            self.bridge.status.emit(name, "在线")
            self.bridge.log.emit("system", f"[{name}] ✅ 进入服务器", "")
            # 服务器要求 /login 时（如 zhaomc），密码非空则延迟自动登录
            if self.cb_login.isChecked() and row.password:
                time.sleep(3)
                if client.running:
                    client.send_command(f"/login {row.password}")
                    self.bridge.log.emit("system", f"[{name}] 🔏 已发送 /login ******", "")
        except Exception as exc:
            self.bridge.status.emit(name, "断开")
            self.bridge.log.emit("system", f"[{name}] ❌ 连接失败: {exc}", "")
            self.bridge.failed.emit(name)

    def _on_respawn_toggle(self, on: bool) -> None:
        """勾选变化时实时同步到所有在线账号（运行选项区标注"立即生效"）。"""
        for row in self.rows:
            if row.client is not None:
                row.client.auto_respawn = on

    def _cb_disconnect(self, name: str, reason: str) -> None:
        """recv 线程回调：更新状态并询问主线程是否自动重连。"""
        self.teleport.cancel(name, "连接已断开")
        self.bridge.status.emit(name, "断开")
        self.bridge.log.emit("system", f"[{name}] ⛔ 已断开: {reason}", "")
        self.bridge.disconnected.emit(name)

    def _on_disconnected(self, name: str) -> None:
        row = self.row_index.get(name)
        if row is None or row.manual_stop:
            return
        self._after_failure(row)

    def _on_connect_failed(self, name: str) -> None:
        """连接线程报错：累计失败次数（与掉线共用同一套切换线路逻辑）。"""
        row = self.row_index.get(name)
        if row is None or row.manual_stop:
            return
        self._after_failure(row)

    def _after_failure(self, row: AccountRow) -> None:
        name = row.account_name
        line_no = row.line_no or self.current_line
        row.fail_count += 1
        self.log("system", f"[{name}] ⚠ 线路 {line_no} "
                           f"{describe_failure(row.fail_count)}")
        if row.fail_count > MAX_LINE_FAILURES:
            self._switch_line(row)
        if self.cb_reconnect.isChecked():
            self.log("system", f"[{name}] 🔄 5 秒后自动重连…")
            QTimer.singleShot(5000, lambda n=name: self._start_account(n))

    def _switch_line(self, row: AccountRow) -> bool:
        """当前线路连续失败超过阈值：切到下一条已保存的线路。"""
        name = row.account_name
        current = row.line_no or self.current_line
        next_no = next_line(current, self.line_addresses)
        row.fail_count = 0
        if next_no is None:
            self.log("system", f"[{name}] ⚠ 线路 {current} 不通，"
                               f"但没有其他已保存的线路可切换")
            return False
        row.line_no = next_no
        self._apply_line(next_no)
        self.log("system", f"[{name}] 🔁 线路 {current} 连续失败 "
                           f"{MAX_LINE_FAILURES + 1} 次，自动切换到线路 "
                           f"{next_no}: {line_address(self.line_addresses, next_no)}")
        return True

    def _stable_session(self, name: str, client: McBotClient) -> None:
        """连接稳定在线一段时间后清零失败计数，避免偶发掉线累积到切换阈值。"""
        row = self.row_index.get(name)
        if row is None or row.client is not client or not row.online:
            return
        row.fail_count = 0

    def offline_selected(self) -> None:
        n = 0
        for row in self.rows:
            if row.is_checked() and row.status in ("在线", "连接中"):
                row.manual_stop = True
                row.fail_count = 0
                if row.client:
                    row.client.disconnect()
                    row.client = None
                row.set_status("离线")
                self.log("system", f"[{row.account_name}] ⛔ 手动下线")
                n += 1
        if n == 0:
            self.log("system", "[系统] 没有在线的勾选账号")
        self._refresh_counters()

    def stop_all(self) -> None:
        for row in self.rows:
            if row.status in ("在线", "连接中"):
                row.manual_stop = True
                row.fail_count = 0
                if row.client:
                    row.client.disconnect()
                    row.client = None
                row.set_status("离线")
        self.log("system", "[系统] 已停止全部连接")
        self._refresh_counters()

    def reset_reconnect(self) -> None:
        """断开并立即重连所选账号（换线路/换地址后使用）。"""
        targets = [r for r in self.rows if r.is_checked()]
        for row in targets:
            row.manual_stop = True
            row.fail_count = 0
            if row.client:
                row.client.disconnect()
                row.client = None
            row.set_status("离线")
        for i, row in enumerate(targets):
            QTimer.singleShot(i * 1000, lambda n=row.account_name:
                              self._start_account(n))
        self.log("system", f"[系统] 重置重连 {len(targets)} 个账号")

    def _on_status(self, name: str, status: str) -> None:
        row = self.row_index.get(name)
        if row:
            row.set_status(status)
            if status == "在线" and row.client is not None:
                client = row.client
                QTimer.singleShot(
                    15000, lambda n=name, c=client: self._stable_session(n, c))
        self._refresh_counters()

    def send_command(self) -> None:
        text = self.input_cmd.text().strip()
        prefix = self.combo_cmd.currentText()
        # 第一项「发送到所选」原样发送；其余作为命令前缀拼接
        if prefix != "发送到所选" and not text:
            text = prefix.split(" ", 1)[0]
        elif prefix != "发送到所选" and text:
            text = prefix.split(" ", 1)[0] + " " + text
        if not text:
            return
        sent = 0
        for row in self.rows:
            if not row.is_checked() or not row.client or not row.client.running:
                continue
            try:
                if text.startswith("/"):
                    row.client.send_command(text)
                else:
                    row.client.send_chat(text)
                sent += 1
            except Exception as exc:
                self.log("system", f"[{row.account_name}] 发送失败: {exc}")
        if sent:
            self.log("system", f"[系统] 已发送给 {sent} 个账号: {text}")
            self.input_cmd.clear()
        else:
            self.log("system", "[系统] 没有在线的勾选账号")

    # ---- 线路 ----
    def _select_line(self, idx: int) -> None:
        self.line_addresses[self.current_line] = self.input_addr.text()
        self._apply_line(idx)
        # 手动选线路后账号跟随新线路（清除自动切换留下的绑定）
        for row in self.rows:
            row.line_no = None
            row.fail_count = 0

    def save_line(self) -> None:
        addr = self.input_addr.text().strip()
        self.line_addresses[self.current_line] = addr
        self.line_hint.setText("已保存" if addr else "")
        self.line_hint.setToolTip(addr)
        self.log("system", f"[系统] 线路 {self.current_line} 已保存: {addr}")

    def ping_line(self) -> None:
        host, port = self._parse_addr()
        self.log("system", f"[系统] 测速 {host}:{port} …")

        def worker() -> None:
            t0 = time.perf_counter()
            try:
                McBotClient.ping_server(host, port)
                ms = int((time.perf_counter() - t0) * 1000)
                self.bridge.log.emit("system", f"[系统] {host}:{port} 延迟 {ms} ms", "")
            except socket.gaierror:
                self.bridge.log.emit(
                    "system",
                    f"[系统] 测速失败: 域名解析失败 {host} "
                    f"（请检查地址拼写，或改用服务器 IP）", "")
            except Exception as exc:
                self.bridge.log.emit("system", f"[系统] 测速失败: {exc}", "")

        threading.Thread(target=worker, daemon=True).start()

    # ---- 账号管理 ----
    def _add_row(self, name: str, tag: str = "空", password: str = "") -> None:
        row = AccountRow(name, tag, password, on_change=self._refresh_counters)
        self.rows.append(row)
        self.row_index[name] = row
        # 插到末尾 stretch 之前
        self.list_lay.insertWidget(self.list_lay.count() - 1, row)
        self._sync_teleport()

    def add_account(self) -> None:
        name = self.input_name.text().strip()
        if not name:
            self.log("system", "[系统] 请输入账号名")
            return
        if name in self.row_index:
            self.log("system", f"[系统] 账号 {name} 已存在")
            return
        self._add_row(name, password=self.input_pwd.text())
        self.input_name.clear()
        self.input_pwd.clear()
        self.log("system", f"[系统] 已添加账号 {name}")
        self._refresh_counters()

    def select_all(self) -> None:
        for r in self.rows:
            r.set_checked(True)

    def invert_select(self) -> None:
        for r in self.rows:
            r.set_checked(not r.is_checked())

    def clear_select(self) -> None:
        for r in self.rows:
            r.set_checked(False)

    def delete_selected(self) -> None:
        for row in [r for r in self.rows if r.is_checked()]:
            row.manual_stop = True
            if row.client:
                row.client.disconnect()
            self.rows.remove(row)
            self.row_index.pop(row.account_name, None)
            self.list_lay.removeWidget(row)
            row.deleteLater()
            self.log("system", f"[系统] 已删除账号 {row.account_name}")
        self._sync_teleport()
        self._refresh_counters()

    def _refresh_counters(self) -> None:
        total = len(self.rows)
        checked = sum(1 for r in self.rows if r.is_checked())
        online = sum(1 for r in self.rows if r.online)
        self.selected_label.setText(f"已选 {checked} / {total}")
        self.pill_online.setText(f"在线 {online}/{total}")
        self.checked_label.setText(f"已勾选 {checked}")
        if hasattr(self, "side_online"):
            self.side_online.setText(f"在线 {online} / {total}")
            self.side_dot.setStyleSheet(
                f"background: {C_GREEN if online else C_MUTED};"
                " border-radius: 3px;")
        if hasattr(self, "stat_online"):
            self.stat_online.value_label.setText(str(online))
            self.stat_total.value_label.setText(str(total))
            self.stat_checked.value_label.setText(str(checked))
            client = self._status_client()
            perf = (client.server_stats.snapshot()
                    if client is not None else {"tps": None, "mspt": None})
            tps = perf.get("tps")
            mspt = perf.get("mspt")
            self.stat_tps.value_label.setText(
                f"{tps:.1f}" if tps is not None else "--")
            self.stat_mspt.value_label.setText(
                f"{mspt:.0f}ms" if mspt is not None else "--")
            latency = self._latency_ms
            if latency is None and client is not None:
                latency = client.latency_ms
            self.stat_ping.value_label.setText(
                f"{latency}ms" if latency is not None else "--")
            addr = self.input_addr.text().strip()
            self.stat_ping.setToolTip(addr or "尚未设置服务器地址")
            self.hero_online.setText(str(online))
            self._refresh_ping_card(client)
        addr = self.input_addr.text().strip() or "未设置服务器"
        self.status_left.setText(f"McBot 离线模式 · {addr}")
        # 顶部状态胶囊：有账号在线时点亮
        dot_color = C_GREEN if online else C_MUTED
        self.header_dot.setStyleSheet(
            f"background: {dot_color}; border-radius: 6px;")
        self.status_chip.setProperty("online", "yes" if online else "no")
        for w in (self.status_chip, self.pill_online):
            w.style().unpolish(w)
            w.style().polish(w)
        self.empty_state.setVisible(total == 0)

    def _refresh_ping_card(self, client: Optional[McBotClient],
                           force: bool = False) -> None:
        """刷新总览页的玩家延迟卡片：全部玩家 + 最高 / 最低 / 平均。

        自动刷新间隔 3 秒，force=True 时立即刷新（手动点刷新按钮）。
        """
        if not hasattr(self, "ping_summary"):
            return
        now = time.monotonic()
        if not force and now - self._ping_updated_at < 3.0:
            return
        self._ping_updated_at = now
        players = client.get_player_pings() if client is not None else []
        summary = serverstats.summarize_player_pings(players)
        top = summary.get("max")
        low = summary.get("min")
        avg = summary.get("avg")
        if top is not None and low is not None and avg is not None:
            self.ping_summary.setText(
                f"最高 {top['name']} {top['ping']}ms · "
                f"最低 {low['name']} {low['ping']}ms · "
                f"平均 {avg:.1f}ms")
        else:
            self.ping_summary.setText("最高 -- · 最低 -- · 平均 --")

        if avg is not None:
            self._ping_history.append((now, float(avg)))
            if len(self._ping_history) > 60:
                del self._ping_history[:-60]
        self.ping_chart.set_points(self._ping_history)

        players = summary["players"]
        self.ping_table.clearSpans()
        if players:
            self.ping_table.setRowCount(len(players))
            for row, p in enumerate(players):
                name_item = QTableWidgetItem(p["name"])
                ping_text = (f"{p['ping']}ms"
                             if p["ping"] is not None else "未知")
                ping_item = QTableWidgetItem(ping_text)
                ping_item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight |
                    Qt.AlignmentFlag.AlignVCenter)
                self.ping_table.setItem(row, 0, name_item)
                self.ping_table.setItem(row, 1, ping_item)
        else:
            self.ping_table.setRowCount(1)
            empty = QTableWidgetItem("暂无在线玩家延迟数据")
            empty.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            empty.setForeground(QColor(C_MUTED))
            self.ping_table.setItem(0, 0, empty)
            self.ping_table.setSpan(0, 0, 1, 2)

    def refresh_status(self) -> None:
        self._refresh_counters()
        self._refresh_ping_card(self._status_client(), force=True)
        self.log("system", "[系统] 状态已刷新")

    def _manual_refresh_ping(self) -> None:
        """玩家延迟卡片的刷新按钮：跳过 3 秒间隔立即刷新。"""
        self._refresh_ping_card(self._status_client(), force=True)

    # ---- Web 登录密钥 ----
    def show_web_key(self) -> None:
        """生成/查看 Web 控制台登录密钥。"""
        if webauth.current() is None:
            webauth.generate()
            self.log("system", "[系统] 🔑 已生成 Web 登录密钥（临时密钥，10 分钟有效）")

        dlg = QDialog(self)
        dlg.setWindowTitle("Web 访问密钥")
        dlg.setObjectName("webKeyDialog")
        dlg.setMinimumWidth(460)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)

        title = QLabel("Web 控制台登录密钥")
        title.setStyleSheet("font-size: 16px; font-weight: 600; color: #e6edf3;")
        lay.addWidget(title)

        sub = QLabel("浏览器打开 http://<本机IP>:6099/，输入下面的密钥登录。")
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #8b98a9; font-size: 12.5px;")
        lay.addWidget(sub)

        key_label = QLabel()
        key_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        key_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        key_label.setFont(QFont("Consolas", 16, QFont.Weight.Bold))
        key_label.setStyleSheet(
            "background: #0e131b; border: 1px solid #2a3547; border-radius: 10px;"
            " padding: 14px; color: #9dc0ff; letter-spacing: 2px;")
        lay.addWidget(key_label)

        expiry = QLabel()
        expiry.setAlignment(Qt.AlignmentFlag.AlignCenter)
        expiry.setStyleSheet("color: #8b98a9; font-size: 12.5px;")
        lay.addWidget(expiry)

        lay.addSpacing(4)

        perm_title = QLabel("永久密钥（自定义，永不过期）")
        perm_title.setStyleSheet(
            "font-size: 13.5px; font-weight: 600; color: #c9d6e6;")
        lay.addWidget(perm_title)

        perm_row = QHBoxLayout()
        perm_row.setSpacing(8)
        perm_input = QLineEdit()
        perm_input.setPlaceholderText("例如 Home-Key-2026（至少 4 位，可含中文）")
        perm_input.setMaxLength(64)
        perm_save = QPushButton("保存")
        perm_save.setObjectName("primary")
        perm_clear = QPushButton("清除")
        perm_clear.setObjectName("ghost")
        perm_row.addWidget(perm_input, 1)
        perm_row.addWidget(perm_save)
        perm_row.addWidget(perm_clear)
        lay.addLayout(perm_row)

        perm_status = QLabel()
        perm_status.setWordWrap(True)
        perm_status.setStyleSheet("color: #627086; font-size: 12px;")
        lay.addWidget(perm_status)

        note = QLabel(
            "临时密钥有效期 10 分钟，游戏内私聊 get 可获取、creat 可重新生成、"
            "listkey 可列出全部可用密钥（仅主人名单），私聊 xy <密钥> 可续约；"
            "私聊 help 可查看全部内置命令；"
            "永久密钥不会过期，可直接用于登录，无需续约。"
            "网页面板右上角也能续约临时密钥。")
        note.setWordWrap(True)
        note.setStyleSheet("color: #627086; font-size: 12px;")
        lay.addWidget(note)

        if not self.auto_reply.masters:
            warn = QLabel(
                "尚未配置「主人名单」：游戏内 get/xy 会被忽略。"
                "请先在「自动回复 → 主人名单」填写你的游戏名（逗号分隔）。")
            warn.setWordWrap(True)
            warn.setStyleSheet("color: #d9a441; font-size: 12px;")
            lay.addWidget(warn)

        row = QHBoxLayout()
        row.setSpacing(8)
        copy_btn = QPushButton("复制密钥")
        copy_btn.setObjectName("primary")
        regen_btn = QPushButton("重新生成")
        regen_btn.setObjectName("ghost")
        close_btn = QPushButton("关闭")
        close_btn.setObjectName("ghost")
        row.addWidget(copy_btn)
        row.addWidget(regen_btn)
        row.addStretch(1)
        row.addWidget(close_btn)
        lay.addLayout(row)

        def refresh() -> None:
            refresh_perm()
            record = webauth.current()
            if record is None:
                key_label.setText("密钥已过期")
                key_label.setStyleSheet(
                    "background: #0e131b; border: 1px solid #2a3547;"
                    " border-radius: 10px; padding: 14px; color: #627086;"
                    " letter-spacing: 2px;")
                expiry.setText("请点“重新生成”获取新的密钥")
                copy_btn.setEnabled(False)
                return
            left = webauth.remaining(record)
            minutes, seconds = divmod(left, 60)
            key_label.setText(record["key"])
            key_label.setStyleSheet(
                "background: #0e131b; border: 1px solid #2a3547;"
                " border-radius: 10px; padding: 14px; color: #9dc0ff;"
                " letter-spacing: 2px;")
            expiry.setText(
                f"剩余 {minutes:02d}:{seconds:02d} · "
                f"{webauth.expiry_text(record)} 到期")
            copy_btn.setEnabled(True)

        def copy_key() -> None:
            record = webauth.current()
            if record is None:
                return
            QApplication.clipboard().setText(record["key"])
            copy_btn.setText("已复制")
            QTimer.singleShot(1400, lambda: copy_btn.setText("复制密钥"))

        def regenerate() -> None:
            answer = QMessageBox.question(
                dlg, "重新生成密钥",
                "重新生成只会更换临时密钥（永久密钥不受影响），"
                "用临时密钥登录的网页会立即失效，是否继续？")
            if answer != QMessageBox.StandardButton.Yes:
                return
            webauth.generate()
            refresh()
            self.log("system", "[系统] 🔑 已重新生成 Web 登录密钥")

        def refresh_perm() -> None:
            perm = webauth.permanent()
            if perm:
                if perm_input.text().strip() != perm:
                    perm_input.setText(perm)
                perm_status.setText(
                    f"当前永久密钥：{perm}（永不过期，可直接用于登录）")
                perm_status.setStyleSheet("color: #7ad1a0; font-size: 12px;")
                perm_clear.setEnabled(True)
            else:
                perm_status.setText(
                    "未设置永久密钥。设置后不会过期，可替代临时密钥登录。")
                perm_status.setStyleSheet("color: #627086; font-size: 12px;")
                perm_clear.setEnabled(False)

        def save_perm() -> None:
            try:
                perm = webauth.set_permanent(perm_input.text())
            except ValueError as exc:
                QMessageBox.warning(dlg, "永久密钥", str(exc))
                perm_input.setFocus()
                return
            refresh_perm()
            self.log("system", f"[系统] 🔒 已设置永久 Web 登录密钥：{perm}")

        def clear_perm() -> None:
            if not webauth.permanent():
                return
            answer = QMessageBox.question(
                dlg, "清除永久密钥",
                "清除后该永久密钥立即失效，用它登录的网页也会退出，是否继续？")
            if answer != QMessageBox.StandardButton.Yes:
                return
            webauth.clear_permanent()
            perm_input.clear()
            refresh_perm()
            self.log("system", "[系统] 已清除永久 Web 登录密钥")

        copy_btn.clicked.connect(copy_key)
        regen_btn.clicked.connect(regenerate)
        perm_save.clicked.connect(save_perm)
        perm_clear.clicked.connect(clear_perm)
        close_btn.clicked.connect(dlg.accept)

        refresh()
        timer = QTimer(dlg)
        timer.setInterval(1000)
        timer.timeout.connect(refresh)
        timer.start()
        dlg.exec()

    def show_message_editor(self) -> None:
        """下载 / 上传 / 恢复机器人游戏内回复文案。"""
        dlg = QDialog(self)
        dlg.setWindowTitle("游戏内回复文案")
        dlg.setMinimumWidth(520)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)

        title = QLabel("游戏内回复文案")
        title.setStyleSheet("font-size: 16px; font-weight: 600; color: #e6edf3;")
        lay.addWidget(title)

        sub = QLabel(
            "机器人私聊说出去的话都集中在 mcbot/messages.py 的文案表里。"
            "先「下载文案」得到 JSON，用任意文本编辑器改好后再「上传文案」，"
            "保存后立即生效、无需重启。")
        sub.setWordWrap(True)
        sub.setStyleSheet("color: #8b98a9; font-size: 12.5px;")
        lay.addWidget(sub)

        status = QLabel()
        status.setWordWrap(True)
        status.setStyleSheet("color: #9dc0ff; font-size: 12.5px;")
        lay.addWidget(status)

        def refresh_status() -> None:
            total = len(message_table.TEXTS)
            if message_table.has_override():
                status.setText(
                    f"共 {total} 条 · 已启用自定义文案（{message_table.OVERRIDE_FILE.name}）")
                status.setStyleSheet("color: #7ad1a0; font-size: 12.5px;")
            else:
                status.setText(f"共 {total} 条 · 当前使用默认文案")
                status.setStyleSheet("color: #9dc0ff; font-size: 12.5px;")

        def download() -> None:
            path, _ = QFileDialog.getSaveFileName(
                dlg, "保存文案表", str(Path.home() / "mcbot-messages.json"),
                "JSON 文件 (*.json)")
            if not path:
                return
            data = {"version": 1, "texts": message_table.effective()}
            try:
                Path(path).write_text(
                    json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
            except OSError as exc:
                QMessageBox.warning(dlg, "下载文案", f"写入失败：{exc}")
                return
            self.log("system", f"[系统] 📄 文案表已导出：{path}")
            QMessageBox.information(dlg, "下载文案", f"已保存到：\n{path}")

        def upload() -> None:
            path, _ = QFileDialog.getOpenFileName(
                dlg, "选择文案表", str(Path.home()),
                "JSON 文件 (*.json);;所有文件 (*)")
            if not path:
                return
            try:
                raw = json.loads(Path(path).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                QMessageBox.warning(dlg, "上传文案", f"读取失败：{exc}")
                return
            try:
                warnings = message_table.save(raw)
            except ValueError as exc:
                QMessageBox.warning(dlg, "上传文案", str(exc))
                return
            refresh_status()
            message = "文案已保存并立即生效。"
            if warnings:
                message += "\n" + "\n".join(warnings)
            self.log("system", "[系统] ✏️ 已更新游戏内回复文案")
            QMessageBox.information(dlg, "上传文案", message)

        def restore() -> None:
            if not message_table.has_override():
                QMessageBox.information(dlg, "恢复默认", "当前没有自定义文案。")
                return
            answer = QMessageBox.question(
                dlg, "恢复默认", "删除自定义文案并恢复默认表，是否继续？")
            if answer != QMessageBox.StandardButton.Yes:
                return
            message_table.reset()
            refresh_status()
            self.log("system", "[系统] ↩️ 已恢复默认游戏内回复文案")
            QMessageBox.information(dlg, "恢复默认", "已恢复默认文案。")

        row = QHBoxLayout()
        row.setSpacing(8)
        btn_download = QPushButton("下载文案")
        btn_download.setObjectName("primary")
        btn_upload = QPushButton("上传文案")
        btn_restore = QPushButton("恢复默认")
        btn_restore.setObjectName("ghost")
        btn_close = QPushButton("关闭")
        btn_close.setObjectName("ghost")
        row.addWidget(btn_download)
        row.addWidget(btn_upload)
        row.addWidget(btn_restore)
        row.addStretch(1)
        row.addWidget(btn_close)
        lay.addLayout(row)

        note = QLabel(
            "键名不能改；{name}、{command} 等是占位符，可保留或删除，"
            "但写错花括号时该句会原样发出。未知键名、空文案或含换行的文案会被拒绝。")
        note.setWordWrap(True)
        note.setStyleSheet("color: #627086; font-size: 12px;")
        lay.addWidget(note)

        btn_download.clicked.connect(download)
        btn_upload.clicked.connect(upload)
        btn_restore.clicked.connect(restore)
        btn_close.clicked.connect(dlg.accept)
        refresh_status()
        dlg.exec()

    # ---- 配置保存/加载 ----
    def save_config(self) -> None:
        cfg = {
            "current_line": self.current_line,
            "lines": {str(k): v for k, v in self.line_addresses.items()},
            "addr": self.input_addr.text(),
            "gap": self.spin_gap.value(),
            "auto_reconnect": self.cb_reconnect.isChecked(),
            "auto_login": self.cb_login.isChecked(),
            "auto_respawn": self.cb_respawn.isChecked(),
            "accounts": [
                {"name": r.account_name, "password": r.password}
                for r in self.rows
            ],
            "auto_reply": self.auto_reply.to_dict(),
            "teleport": {
                "main_account": self.input_main.text().strip(),
                "home_limit": int(self.spin_home_limit.value()),
                "auto_offline": self.cb_auto_offline.isChecked(),
            },
            "update_auto_check": self.cb_update_auto.isChecked(),
            "update_proxy": self.input_proxy.text().strip(),
        }
        try:
            CONFIG_FILE.write_text(
                json.dumps(cfg, ensure_ascii=False, indent=2),
                encoding="utf-8")
            self.log("system", f"[系统] ✅ 配置已保存到 {CONFIG_FILE.name}")
        except OSError as exc:
            self.log("system", f"[系统] ❌ 保存配置失败: {exc}")

    def load_config(self) -> None:
        if not CONFIG_FILE.exists():
            self._sync_teleport()
            return
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._sync_teleport()
            return
        for key, addr in (cfg.get("lines") or {}).items():
            try:
                self.line_addresses[int(key)] = str(addr)
            except ValueError:
                continue
        addr = str(cfg.get("addr", "")).strip()
        if addr:
            self.input_addr.setText(addr)
            self.line_hint.setText("已保存")
            self.line_hint.setToolTip(addr)
        line = int(cfg.get("current_line", self.current_line))
        if 1 <= line <= 4:
            self.current_line = line
            for i, btn in enumerate(self.line_buttons):
                btn.setChecked(i == line - 1)
        self.spin_gap.setValue(int(cfg.get("gap", self.spin_gap.value())))
        self.cb_reconnect.setChecked(bool(cfg.get("auto_reconnect", True)))
        self.cb_login.setChecked(bool(cfg.get("auto_login", True)))
        self.cb_respawn.setChecked(bool(cfg.get("auto_respawn", True)))
        for acc in cfg.get("accounts") or []:
            name = str(acc.get("name", "")).strip()
            if name and name not in self.row_index:
                self._add_row(name, password=str(acc.get("password", "")))
        if "auto_reply" in cfg:
            self.auto_reply.load(cfg["auto_reply"])
            self._load_rules_to_table()
        tcfg = cfg.get("teleport")
        if isinstance(tcfg, dict):
            self.input_main.setText(str(tcfg.get("main_account") or "").strip())
            try:
                self.spin_home_limit.setValue(
                    max(1, min(200, int(tcfg.get("home_limit") or 20))))
            except (TypeError, ValueError):
                pass
            if "auto_offline" in tcfg:
                self.cb_auto_offline.setChecked(bool(tcfg.get("auto_offline")))
        self._sync_teleport()
        if "update_auto_check" in cfg:
            self.cb_update_auto.setChecked(bool(cfg["update_auto_check"]))
        if "update_proxy" in cfg:
            self.input_proxy.setText(str(cfg.get("update_proxy") or ""))
        self.updater.configure(
            auto_check=self.cb_update_auto.isChecked(),
            proxy=self.input_proxy.text().strip())
        self._refresh_counters()
        if self.rows:
            self.log("system",
                     f"[系统] 已加载配置：{len(self.rows)} 个账号")

    # ---- Web 控制台桥接（只由 GUI 线程调用；接口名与 webui.BotManager 对齐） ----
    def web_addr(self) -> str:
        return self.input_addr.text().strip()

    def web_snapshot(self, since: int = 0) -> dict:
        """给 Web 面板的状态快照：账号 / 配置 / 自动回复 / 增量日志。"""
        accounts = []
        online = 0
        first_client = None
        for row in self.rows:
            c = row.client
            live = row.online and c is not None
            if live and first_client is None:
                first_client = c
            if row.online:
                online += 1
            accounts.append({
                "name": row.account_name,
                "status": row.status,
                "online": row.online,
                "has_password": bool(row.password),
                "error": "",
                "hp": round(float(c.health), 1) if live else None,
                "food": int(c.food) if live else None,
                "x": round(c.x, 2) if live else None,
                "y": round(c.y, 2) if live else None,
                "z": round(c.z, 2) if live else None,
            })
        logs = [
            {"seq": seq, "ts": ts, "kind": kind, "text": text, "account": account}
            for seq, kind, text, ts, account in self._log_lines
            if seq > since
        ][-400:]
        perf = (first_client.server_stats.snapshot()
                if first_client is not None else {"tps": None, "mspt": None})
        player_pings = serverstats.summarize_player_pings(
            first_client.get_player_pings() if first_client is not None else [])
        return {
            "ok": True,
            "stats": {
                "online": online, "total": len(self.rows),
                "addr": self.web_addr(), "seq": self._log_seq,
                "latency": (self._latency_ms
                            if self._latency_ms is not None
                            else (first_client.latency_ms
                                  if first_client else None)),
                "tps": perf.get("tps"), "mspt": perf.get("mspt"),
                "player_pings": player_pings,
            },
            "accounts": accounts,
            "config": {
                "addr": self.web_addr(),
                "gap": int(self.spin_gap.value()),
                "current_line": int(self.current_line),
                "lines": {str(k): v for k, v in self.line_addresses.items()},
                "auto_reconnect": self.cb_reconnect.isChecked(),
                "auto_login": self.cb_login.isChecked(),
                "auto_respawn": self.cb_respawn.isChecked(),
                "teleport": {
                    "main_account": self.input_main.text().strip(),
                    "home_limit": int(self.spin_home_limit.value()),
                },
            },
            "auto_reply": self.auto_reply.to_dict(),
            "logs": logs,
        }

    def web_add_account(self, name: str, password: str) -> dict:
        name = (name or "").strip()
        if not name:
            return {"error": "账号名不能为空"}
        if name in self.row_index:
            return {"error": f"账号 {name} 已存在"}
        self._add_row(name, password=password or "")
        self.log("system", f"[系统] 已添加账号 {name}（来自 Web）")
        self._refresh_counters()
        self.save_config()
        return {"ok": True}

    def web_remove_accounts(self, names: list) -> dict:
        removed = 0
        for name in names or []:
            row = self.row_index.get(str(name))
            if row is None:
                continue
            row.manual_stop = True
            if row.client:
                row.client.disconnect()
            self.rows.remove(row)
            self.row_index.pop(row.account_name, None)
            self.list_lay.removeWidget(row)
            row.deleteLater()
            self.log("system", f"[系统] 已删除账号 {row.account_name}（来自 Web）")
            removed += 1
        if removed:
            self._sync_teleport()
            self._refresh_counters()
            self.save_config()
        return {"ok": True, "removed": removed}

    def web_connect_many(self, names: list) -> dict:
        if not self.web_addr():
            return {"error": "请先填写服务器地址"}
        targets = [self.row_index[n] for n in (names or [])
                   if n in self.row_index]
        if not targets:
            return {"error": "没有可上线的账号"}
        delay = self.spin_gap.value() * 1000   # 与桌面端一致：按上号间隔逐个连接
        for i, row in enumerate(targets):
            QTimer.singleShot(
                i * delay,
                lambda name=row.account_name: self._start_account(name))
        self.log("system", f"[系统] 开始上线 {len(targets)} 个账号，"
                           f"间隔 {self.spin_gap.value()} 秒（来自 Web）")
        return {"ok": True, "queued": [r.account_name for r in targets]}

    def web_disconnect(self, names: list, quiet: bool = False) -> dict:
        offline = 0
        for name in names or []:
            row = self.row_index.get(str(name))
            if row is None or row.status not in ("在线", "连接中"):
                continue
            row.manual_stop = True
            if row.client:
                row.client.disconnect()
                row.client = None
            row.set_status("离线")
            offline += 1
            if not quiet:
                self.log("system", f"[{row.account_name}] ⛔ 手动下线（来自 Web）")
        if offline:
            self._refresh_counters()
        return {"ok": True, "offline": offline}

    def web_send_command(self, text: str, names: list) -> dict:
        text = (text or "").strip()
        if not text:
            return {"error": "内容不能为空"}
        targets = ([self.row_index[n] for n in (names or [])
                    if n in self.row_index] if names else list(self.rows))
        sent = 0
        for row in targets:
            client = row.client
            if client is None or not client.running:
                continue
            try:
                if text.startswith("/"):
                    client.send_command(text)
                else:
                    client.send_chat(text)
                sent += 1
            except Exception as exc:  # noqa: BLE001
                self.log("system", f"[{row.account_name}] 发送失败: {exc}")
        if sent:
            self.log("system", f"[系统] 已发送给 {sent} 个账号: {text}（来自 Web）")
            return {"ok": True, "sent": sent}
        return {"error": "没有在线的目标账号"}

    def web_update_config(self, data: dict) -> dict:
        if "addr" in data:
            addr = str(data.get("addr") or "").strip()
            self.input_addr.setText(addr)
            self.line_addresses[self.current_line] = addr
            self.line_hint.setText("已保存" if addr else "")
            self.line_hint.setToolTip(addr)
        if "gap" in data:
            try:
                self.spin_gap.setValue(max(1, min(300, int(data["gap"]))))
            except (TypeError, ValueError):
                pass
        for key, box in (("auto_reconnect", self.cb_reconnect),
                         ("auto_login", self.cb_login),
                         ("auto_respawn", self.cb_respawn)):
            if key in data:
                box.setChecked(bool(data[key]))
        lines = data.get("lines")
        if isinstance(lines, dict):
            for key, value in lines.items():
                try:
                    self.line_addresses[int(key)] = str(value)
                except (TypeError, ValueError):
                    continue
        if "current_line" in data:
            try:
                line = max(1, min(4, int(data["current_line"])))
            except (TypeError, ValueError):
                line = 1
            self.current_line = line
            for i, btn in enumerate(self.line_buttons):
                btn.setChecked(i == line - 1)
        for row in self.rows:   # 自动重生开关立即生效
            if row.client is not None:
                row.client.auto_respawn = self.cb_respawn.isChecked()
        tcfg = data.get("teleport")
        if isinstance(tcfg, dict):
            if "main_account" in tcfg:
                self.input_main.setText(
                    str(tcfg.get("main_account") or "").strip())
            if "home_limit" in tcfg:
                try:
                    self.spin_home_limit.setValue(
                        max(1, min(200, int(tcfg.get("home_limit") or 20))))
                except (TypeError, ValueError):
                    pass
            if "auto_offline" in tcfg:
                self.cb_auto_offline.setChecked(bool(tcfg.get("auto_offline")))
            self._sync_teleport()
        self._refresh_counters()
        self.save_config()
        return {"ok": True}

    def web_update_auto_reply(self, data: dict) -> dict:
        self.auto_reply.load(data or {})
        self._load_rules_to_table()
        self.save_config()
        self.log("system", "[系统] 自动回复已"
                           + ("启用" if self.auto_reply.enabled else "停用")
                           + "（来自 Web）")
        return {"ok": True}

    # ---- 退出 ----
    def closeEvent(self, event) -> None:  # noqa: N802
        self.save_config()
        for row in self.rows:
            row.manual_stop = True
            if row.client:
                row.client.disconnect()
        super().closeEvent(event)


def _parse_args(argv: Optional[List[str]] = None):
    parser = argparse.ArgumentParser(
        description="MC 多开机器人：桌面端 + Web 控制台（默认同时启动）")
    parser.add_argument("--web-host", default="0.0.0.0",
                        help="Web 监听地址（默认 0.0.0.0，局域网可访问）")
    parser.add_argument("--web-port", type=int, default=6099,
                        help="Web 监听端口（默认 6099）")
    parser.add_argument("--no-web", action="store_true",
                        help="只启动桌面端，不启动 Web 控制台")
    # 其余参数（如 Qt 的 -platform）原样交给 QApplication
    return parser.parse_known_args(argv)


def main(argv: Optional[List[str]] = None) -> None:
    args, qt_args = _parse_args(argv)
    app = QApplication([sys.argv[0]] + list(qt_args))
    app.setStyle("Fusion")
    app.setFont(QFont("Microsoft YaHei UI", 10))
    # 调色板兜底：原生控件（占位文字/选择高亮/输入底色）与主题一致
    pal = app.palette()
    pal.setColor(QPalette.ColorRole.PlaceholderText, QColor("#5b6879"))
    pal.setColor(QPalette.ColorRole.Window, QColor(C_BG))
    pal.setColor(QPalette.ColorRole.Base, QColor(C_INPUT_BG))
    pal.setColor(QPalette.ColorRole.AlternateBase, QColor(C_PANEL2))
    pal.setColor(QPalette.ColorRole.Text, QColor(C_TEXT))
    pal.setColor(QPalette.ColorRole.WindowText, QColor(C_TEXT))
    pal.setColor(QPalette.ColorRole.Button, QColor(C_PANEL))
    pal.setColor(QPalette.ColorRole.ButtonText, QColor(C_TEXT))
    pal.setColor(QPalette.ColorRole.Highlight, QColor(C_BLUE))
    pal.setColor(QPalette.ColorRole.HighlightedText, QColor("#0b1018"))
    pal.setColor(QPalette.ColorRole.ToolTipBase, QColor(C_PANEL2))
    pal.setColor(QPalette.ColorRole.ToolTipText, QColor(C_TEXT))
    app.setPalette(pal)
    win = MainWindow()
    if not args.no_web:
        # Web 面板与桌面端共用同一批机器人：浏览器里的操作直接驱动本窗口
        try:
            httpd, url = webui.start(args.web_host, args.web_port,
                                     manager=DesktopWebManager(win))
        except OSError as exc:
            win.log("system",
                    f"[系统] ❌ Web 控制台启动失败（{args.web_host}:"
                    f"{args.web_port}）：{exc}")
        else:
            win.web_url = url
            win.log("system", f"[系统] 🌐 Web 控制台已启动：{url}")
            app.aboutToQuit.connect(lambda: webui.stop(httpd))
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
