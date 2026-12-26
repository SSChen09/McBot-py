"""界面主题：配色常量与全局 QSS。

偏桌面工具的低饱和深灰主题：扁平面板、细边框、少量灰蓝色强调，
不使用高饱和渐变、发光和大面积装饰。
"""

# ---- 配色（深空蓝紫玻璃主题）----
C_BG = "#0d1017"
C_PANEL = "#151a24"
C_PANEL2 = "#1b2230"
C_CARD = "#151a24"
C_BORDER = "#2a3344"
C_BORDER_SOFT = "#202838"
C_TEXT = "#e8edf7"
C_DIM = "#b3bfd3"
C_MUTED = "#8b98ad"
C_BLUE = "#6ea8fe"
C_VIOLET = "#a78bfa"
C_CYAN = "#56d4dd"
C_GREEN = "#34d399"
C_YELLOW = "#fbbf24"
C_RED_FG = "#fb7185"
C_INPUT_BG = "#0f141e"
C_ROW_SEL = "#1e2b3f"
C_ROW_SEL_BD = "#3b5b82"

AVATAR_COLORS = [
    "#5b8def", "#8b5cf6", "#14b8a6", "#f59e0b",
    "#ec4899", "#06b6d4", "#84cc16", "#f97316",
]

STYLE = f"""
* {{ outline: 0; }}

QWidget {{
    color: {C_TEXT};
    font-family: "Microsoft YaHei UI", "Segoe UI", "PingFang SC", sans-serif;
    font-size: 12px;
}}
QWidget#root {{ background: {C_BG}; }}
QWidget#page {{ background: transparent; }}
QDialog {{ background: {C_BG}; }}
QLabel {{ background: transparent; }}

/* ---------- 侧边栏 ---------- */
QFrame#sidebar {{
    background: #191a1d;
    border: none;
    border-right: 1px solid #303237;
}}
QLabel#brandMark {{
    background: #33353b;
    border: 1px solid #41434a;
    border-radius: 6px;
    color: #d8dade;
    font-size: 12px;
    font-weight: 700;
}}
QLabel#brandName {{
    color: #ececef;
    font-size: 16px;
    font-weight: 600;
}}
QLabel#brandSub {{
    color: #7f828a;
    font-size: 9px;
}}
QFrame#navGroup {{
    background: transparent;
    border: none;
    border-radius: 0;
}}
QLabel#navHint {{
    color: #71747c;
    font-size: 10px;
    font-weight: 500;
}}

QPushButton#nav {{
    background: transparent;
    border: none;
    border-left: 2px solid transparent;
    border-radius: 0;
    color: #a8abb2;
    text-align: left;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 500;
}}
QPushButton#nav:hover {{
    background: #232428;
    color: #e2e3e6;
}}
QPushButton#nav:checked {{
    background: #2b3138;
    border-left: 2px solid {C_BLUE};
    color: #eef0f3;
    font-weight: 600;
}}

QFrame#sideFoot {{
    background: #202124;
    border: 1px solid #303237;
    border-radius: 4px;
}}
QLabel#sideMini {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#sideValue {{ color: #d9dbdf; font-size: 11px; font-weight: 600; }}

/* ---------- 顶栏 ---------- */
QFrame#topbar {{
    background: transparent;
    border: none;
    border-bottom: 1px solid #303237;
    border-radius: 0;
}}
QLabel#pageTitle {{ color: #eceef1; font-size: 17px; font-weight: 600; }}
QLabel#pageSub {{ color: {C_MUTED}; font-size: 11px; }}
QLabel#chipText {{ color: {C_DIM}; font-size: 11px; }}

QFrame#chip {{
    background: #232428;
    border: 1px solid #35373d;
    border-radius: 3px;
}}
QFrame#chip[online="yes"] {{
    background: #232a25;
    border: 1px solid #3d4a40;
}}
QLabel#pillOnline {{
    color: {C_DIM};
    font-size: 10px;
    font-weight: 500;
    padding: 1px 6px 1px 1px;
}}
QFrame#chip[online="yes"] QLabel#pillOnline {{ color: #9db6a2; }}

/* ---------- 按钮 ---------- */
QPushButton {{
    background: #2c2d32;
    color: #dedfe2;
    border: 1px solid #3d3f46;
    border-radius: 4px;
    padding: 6px 12px;
    min-height: 18px;
}}
QPushButton:hover {{ background: #34363c; border-color: #4a4d55; }}
QPushButton:pressed {{ background: #28292e; }}
QPushButton:disabled {{
    color: #686b72;
    background: #25262a;
    border-color: #303238;
}}
QPushButton#primary {{
    background: #3f6685;
    border: 1px solid #4d7897;
    color: #f2f5f8;
    font-weight: 600;
}}
QPushButton#primary:hover {{ background: #476f8f; border-color: #5a87a6; }}
QPushButton#primary:pressed {{ background: #385b78; }}
QPushButton#primary:disabled {{
    background: #2d3b47;
    border-color: #354553;
    color: #78858f;
}}
QPushButton#violet {{
    background: #51545f;
    border: 1px solid #5e626e;
    color: #eceef1;
}}
QPushButton#violet:hover {{ background: #5b5f6a; }}
QPushButton#danger {{
    background: transparent;
    border: 1px solid #5a4144;
    color: #c99a9a;
}}
QPushButton#danger:hover {{
    background: #35282a;
    border-color: #735054;
}}
QPushButton#ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: {C_DIM};
}}
QPushButton#ghost:hover {{ background: #2a2b30; color: #e4e5e8; }}

QPushButton#line-btn {{
    background: #2a2b2f;
    border: 1px solid #3b3d44;
    border-radius: 3px;
    padding: 3px 0;
    min-width: 30px;
    font-weight: 500;
    color: {C_DIM};
}}
QPushButton#line-btn:hover {{ border-color: #555963; color: #e4e5e8; }}
QPushButton#line-btn:checked {{
    background: #3f6685;
    border-color: #527e9e;
    color: #f2f5f8;
}}
QPushButton#line-btn[lineOk="true"] {{ border-bottom: 2px solid {C_GREEN}; }}

QPushButton#mode {{
    background: transparent;
    border: 1px solid transparent;
    color: {C_DIM};
    padding: 3px 9px;
    font-size: 10px;
    min-height: 14px;
}}
QPushButton#mode:hover {{ color: #e4e5e8; background: #2a2b30; }}
QPushButton#mode-checked {{
    background: #303b44;
    border: 1px solid #465866;
    color: #dbe4ea;
    padding: 3px 9px;
    font-size: 10px;
    min-height: 14px;
}}

/* ---------- 输入 ---------- */
QLineEdit, QSpinBox, QComboBox {{
    background: {C_INPUT_BG};
    border: 1px solid #3b3d44;
    border-radius: 4px;
    padding: 6px 8px;
    color: {C_TEXT};
    selection-background-color: #465d70;
    selection-color: #f2f5f8;
    min-height: 18px;
}}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover {{ border-color: #4b4e57; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-color: {C_BLUE};
    background: #232428;
}}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: #65686f; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {C_CARD};
    border: 1px solid #4b4e57;
    border-radius: 3px;
    padding: 3px;
    color: {C_TEXT};
    selection-background-color: {C_ROW_SEL};
    outline: 0;
}}
QComboBox QAbstractItemView::item {{
    min-height: 24px;
    padding: 2px 7px;
    border-radius: 2px;
}}

/* ---------- 复选 ---------- */
QCheckBox {{ background: transparent; spacing: 7px; color: {C_TEXT}; }}
QCheckBox::indicator {{
    width: 15px; height: 15px;
    border-radius: 3px;
    border: 1px solid #4b4e57;
    background: {C_INPUT_BG};
}}
QCheckBox::indicator:hover {{ border-color: {C_BLUE}; }}
QCheckBox::indicator:checked {{
    background: {C_BLUE};
    border-color: {C_BLUE};
}}
QCheckBox::indicator:disabled {{ border-color: #33353a; background: #25262a; }}
QTableView::indicator {{
    width: 14px; height: 14px;
    border-radius: 3px;
    border: 1px solid #4b4e57;
    background: {C_INPUT_BG};
}}
QTableView::indicator:checked {{ background: {C_BLUE}; border-color: {C_BLUE}; }}

/* ---------- 卡片 ---------- */
QFrame#panel {{
    background: {C_PANEL};
    border: 1px solid {C_BORDER_SOFT};
    border-radius: 6px;
}}
QFrame#card {{
    background: {C_CARD};
    border: 1px solid {C_BORDER_SOFT};
    border-radius: 6px;
}}
QFrame#cmdbar {{
    background: {C_PANEL};
    border: 1px solid {C_BORDER_SOFT};
    border-radius: 4px;
}}
QFrame#divider {{
    background: {C_BORDER_SOFT};
    min-height: 1px;
    max-height: 1px;
    border: none;
}}
QLabel#cardTitle {{ font-size: 13px; font-weight: 600; color: #e6e7ea; }}
QLabel#cardHint {{ font-size: 10px; color: {C_MUTED}; }}
QLabel#formLabel {{ color: {C_DIM}; font-size: 10px; }}
QLabel#section {{ color: {C_MUTED}; font-size: 10px; font-weight: 500; }}
QLabel#lineHint {{ color: #91a897; font-size: 10px; }}
QLabel#countChip {{
    color: #b9c2c9;
    background: #2d343a;
    border: 1px solid #3a444c;
    border-radius: 3px;
    padding: 1px 6px;
    font-size: 10px;
}}

/* ---------- 概览 / 统计 ---------- */
QFrame#hero {{
    background: {C_PANEL};
    border: 1px solid {C_BORDER_SOFT};
    border-radius: 6px;
}}
QLabel#heroKicker {{
    color: {C_MUTED};
    font-size: 9px;
    font-weight: 500;
}}
QLabel#heroTitle {{ color: #eceef1; font-size: 16px; font-weight: 600; }}
QLabel#heroSub {{ color: {C_MUTED}; font-size: 11px; }}
QFrame#statCard {{
    background: {C_PANEL};
    border: 1px solid {C_BORDER_SOFT};
    border-radius: 6px;
}}
QLabel#statValue {{ color: #eceef1; font-size: 21px; font-weight: 600; }}
QLabel#statLabel {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#statFoot {{ color: #7e848c; font-size: 10px; }}
QLabel#statIcon {{ border-radius: 4px; font-size: 13px; }}

/* ---------- 账号行 ---------- */
QFrame#row {{
    background: #2a2b30;
    border: 1px solid transparent;
    border-radius: 4px;
}}
QFrame#row:hover {{ background: #2f3136; border-color: #3d4047; }}
QFrame#row-checked {{
    background: #313942;
    border: 1px solid {C_ROW_SEL_BD};
    border-radius: 4px;
}}
QFrame#row-checked:hover {{ border-color: #60788d; }}
QLabel#name {{ color: #e8e9ec; font-size: 13px; font-weight: 600; }}
QLabel#rowSub {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#avatar {{ color: #f0f1f3; font-weight: 600; }}
QLabel#tag {{
    color: #a9bcae;
    background: #2d352f;
    border: 1px solid #3b473e;
    border-radius: 3px;
    padding: 1px 6px;
    font-size: 9px;
}}
QLabel#tag-gray {{
    color: {C_MUTED};
    background: #2b2c31;
    border: 1px solid #393b41;
    border-radius: 3px;
    padding: 1px 6px;
    font-size: 9px;
}}
QLabel#dot {{ background: transparent; }}

/* ---------- 空状态 ---------- */
QFrame#empty {{
    background: transparent;
    border: 1px dashed #3a3d44;
    border-radius: 4px;
}}
QLabel#emptyIcon {{ font-size: 22px; }}
QLabel#emptyTitle {{ color: #c8cbd1; font-size: 12px; font-weight: 600; }}
QLabel#emptyHint {{ color: {C_MUTED}; font-size: 10px; }}

/* ---------- 控制台 ---------- */
QPlainTextEdit#console {{
    background: #17181b;
    border: 1px solid #303237;
    border-radius: 4px;
    padding: 8px;
    color: #d9dbdf;
    selection-background-color: #3d4d5a;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
}}
QPlainTextEdit#consoleMini {{
    background: #1b1c1f;
    border: 1px solid #303237;
    border-radius: 4px;
    padding: 7px;
    color: #c9cbd0;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
}}

/* ---------- 表格 ---------- */
QTableWidget {{
    background: {C_INPUT_BG};
    alternate-background-color: #232428;
    border: 1px solid #303237;
    border-radius: 4px;
    gridline-color: transparent;
    color: {C_TEXT};
    selection-background-color: {C_ROW_SEL};
    selection-color: {C_TEXT};
}}
QTableWidget::item {{ padding: 4px 6px; border: none; }}
QTableWidget::item:selected {{ background: {C_ROW_SEL}; }}
QHeaderView::section {{
    background: #252629;
    color: {C_MUTED};
    border: none;
    border-bottom: 1px solid #34363b;
    padding: 6px 7px;
    font-size: 10px;
}}
QTableCornerButton::section {{ background: #252629; border: none; }}

/* ---------- 滚动条 ---------- */
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: #3b3d44;
    border-radius: 3px;
    min-height: 26px;
}}
QScrollBar::handle:vertical:hover {{ background: #4b4e57; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: #3b3d44;
    border-radius: 3px;
    min-width: 26px;
}}
QScrollBar::handle:horizontal:hover {{ background: #4b4e57; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QAbstractScrollArea::corner {{ background: transparent; }}

/* ---------- 更新 ---------- */
QFrame#updateHero {{
    background: {C_PANEL};
    border: 1px solid {C_BORDER_SOFT};
    border-radius: 6px;
}}
QLabel#updateTitle {{ color: #eceef1; font-size: 16px; font-weight: 600; }}
QLabel#updateSub {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#updateBig {{ color: #bfcbd4; font-size: 22px; font-weight: 600; }}
QProgressBar {{
    background: #1b1c1f;
    border: 1px solid #35373d;
    border-radius: 3px;
    height: 10px;
    text-align: center;
    color: #d9dbdf;
    font-size: 9px;
}}
QProgressBar::chunk {{
    background: #527e9e;
    border-radius: 2px;
}}
QLabel#updateNote {{ color: #9aa0a8; font-size: 10px; }}

/* ---------- 状态栏 ---------- */
QFrame#statusbar {{
    background: transparent;
    border: none;
    border-top: 1px solid #303237;
}}
QLabel#statusText {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#statusGame {{ color: #b8bbc1; font-size: 10px; }}
QLabel#statusPing {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#statusSys {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#statusChecked {{ color: {C_MUTED}; font-size: 10px; }}
QFrame#vsep {{ background: #34363b; border: none; }}

QToolTip {{
    background: #2d2e33;
    color: #e6e7ea;
    border: 1px solid #474a52;
    padding: 5px 7px;
    border-radius: 3px;
}}

/* ============================================================
   Aurora Glass Refresh (2026)
   深空蓝紫玻璃质感：渐变强调、圆角卡片与柔光层次
   ============================================================ */
QWidget#root {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #0b0e15, stop:0.55 #0d1119, stop:1 #0b0e14);
}}
QWidget#page {{ background: transparent; }}

QFrame#sidebar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #121823, stop:1 #0a0d15);
    border: none;
    border-right: 1px solid #1e2736;
}}
QLabel#brandMark {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #5b8def, stop:1 #8b5cf6);
    border: 1px solid rgba(255, 255, 255, 48);
    border-radius: 10px;
    color: #f6f9ff;
    font-size: 12px;
    font-weight: 700;
}}
QLabel#brandName {{ color: #f2f6ff; font-size: 17px; font-weight: 700; }}
QLabel#brandSub {{ color: #7d8ba3; font-size: 9px; }}
QLabel#navHint {{ color: #6f7d93; font-size: 10px; font-weight: 600; }}

QPushButton#nav {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: #9dabc0;
    text-align: left;
    padding: 9px 12px;
    font-size: 12.5px;
    font-weight: 500;
}}
QPushButton#nav:hover {{
    background: rgba(255, 255, 255, 14);
    color: #edf3fc;
}}
QPushButton#nav:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 rgba(110, 168, 254, 56), stop:1 rgba(139, 92, 246, 24));
    border: 1px solid rgba(110, 168, 254, 84);
    color: #f5f8ff;
    font-weight: 600;
}}
QFrame#sideFoot {{
    background: rgba(255, 255, 255, 10);
    border: 1px solid #202838;
    border-radius: 10px;
}}
QLabel#sideMini {{ color: #7f8da3; font-size: 10px; }}
QLabel#sideValue {{ color: #e3eaf6; font-size: 12px; font-weight: 600; }}

QFrame#topbar {{
    background: transparent;
    border: none;
    border-bottom: 1px solid #1e2736;
    border-radius: 0;
}}
QLabel#pageTitle {{ color: #f2f6ff; font-size: 20px; font-weight: 700; }}
QLabel#pageSub {{ color: #8d9bb0; font-size: 11px; }}
QLabel#chipText {{ color: #b3bfd3; font-size: 11px; }}
QFrame#chip {{
    background: rgba(255, 255, 255, 10);
    border: 1px solid rgba(148, 163, 184, 42);
    border-radius: 999px;
}}
QFrame#chip[online="yes"] {{
    background: rgba(52, 211, 153, 22);
    border: 1px solid rgba(52, 211, 153, 70);
}}
QLabel#pillOnline {{ color: #b6c3d7; font-size: 10px; font-weight: 500; padding: 1px 6px 1px 1px; }}
QFrame#chip[online="yes"] QLabel#pillOnline {{ color: #86efac; }}

QPushButton {{
    background: rgba(255, 255, 255, 12);
    color: #dbe5f4;
    border: 1px solid rgba(148, 163, 184, 52);
    border-radius: 8px;
    padding: 7px 14px;
    min-height: 18px;
    font-weight: 500;
}}
QPushButton:hover {{
    background: rgba(255, 255, 255, 24);
    border-color: rgba(148, 163, 184, 86);
}}
QPushButton:pressed {{ background: rgba(255, 255, 255, 10); }}
QPushButton:disabled {{
    color: #5f6c80;
    background: rgba(255, 255, 255, 5);
    border-color: #1e2736;
}}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #5b8def, stop:1 #7c6cf0);
    border: 1px solid rgba(255, 255, 255, 52);
    color: #f8fbff;
    font-weight: 600;
}}
QPushButton#primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #6b9af5, stop:1 #8d7ef7);
    border-color: rgba(255, 255, 255, 76);
}}
QPushButton#primary:pressed {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #4c7de0, stop:1 #6d5ee2);
}}
QPushButton#primary:disabled {{
    background: #253247;
    border-color: #2d3d55;
    color: #6f7f94;
}}
QPushButton#violet {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #5b5f8f, stop:1 #7c5fa8);
    border: 1px solid rgba(255, 255, 255, 40);
    color: #f2f5ff;
}}
QPushButton#violet:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #6a6fa3, stop:1 #8d6fbc);
}}
QPushButton#danger {{
    background: rgba(251, 113, 133, 10);
    border: 1px solid rgba(251, 113, 133, 90);
    color: #fda4af;
}}
QPushButton#danger:hover {{
    background: rgba(251, 113, 133, 32);
    border-color: rgba(251, 113, 133, 140);
}}
QPushButton#ghost {{
    background: transparent;
    border: 1px solid transparent;
    color: #a9b6ca;
}}
QPushButton#ghost:hover {{ background: rgba(255, 255, 255, 14); color: #f1f6fd; }}

QPushButton#line-btn {{
    background: rgba(255, 255, 255, 10);
    border: 1px solid rgba(148, 163, 184, 46);
    border-radius: 9px;
    padding: 3px 0;
    min-width: 30px;
    font-weight: 600;
    color: #9dabc0;
}}
QPushButton#line-btn:hover {{ border-color: rgba(110, 168, 254, 128); color: #f1f6fd; }}
QPushButton#line-btn:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #5b8def, stop:1 #7c6cf0);
    border-color: rgba(255, 255, 255, 52);
    color: #f8fbff;
}}
QPushButton#line-btn[lineOk="true"] {{ border-bottom: 2px solid {C_GREEN}; }}

QPushButton#mode {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: #9dabc0;
    padding: 3px 9px;
    font-size: 10px;
    min-height: 14px;
}}
QPushButton#mode:hover {{ color: #f1f6fd; background: rgba(255, 255, 255, 14); }}
QPushButton#mode-checked {{
    background: rgba(110, 168, 254, 50);
    border: 1px solid rgba(110, 168, 254, 90);
    border-radius: 8px;
    color: #dbeafe;
    padding: 3px 9px;
    font-size: 10px;
    min-height: 14px;
}}

QLineEdit, QSpinBox, QComboBox {{
    background: rgba(8, 11, 17, 190);
    border: 1px solid #2a3548;
    border-radius: 8px;
    padding: 7px 10px;
    color: {C_TEXT};
    selection-background-color: #3b5b82;
    selection-color: #f8fbff;
    min-height: 18px;
}}
QLineEdit:hover, QSpinBox:hover, QComboBox:hover {{ border-color: #3a4a63; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{
    border-color: {C_BLUE};
    background: rgba(10, 14, 22, 230);
}}
QLineEdit:disabled, QSpinBox:disabled, QComboBox:disabled {{ color: #5f6c80; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox QAbstractItemView {{
    background: {C_CARD};
    border: 1px solid #3a4a63;
    border-radius: 8px;
    padding: 4px;
    color: {C_TEXT};
    selection-background-color: {C_ROW_SEL};
    outline: 0;
}}
QComboBox QAbstractItemView::item {{
    min-height: 26px;
    padding: 2px 8px;
    border-radius: 4px;
}}

QCheckBox {{ background: transparent; spacing: 7px; color: {C_TEXT}; }}
QCheckBox::indicator {{
    width: 15px; height: 15px;
    border-radius: 4px;
    border: 1px solid #3a4a63;
    background: {C_INPUT_BG};
}}
QCheckBox::indicator:hover {{ border-color: {C_BLUE}; }}
QCheckBox::indicator:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #5b8def, stop:1 #7c6cf0);
    border-color: #7c9bf5;
}}
QCheckBox::indicator:disabled {{ border-color: #253247; background: #131923; }}
QTableView::indicator {{
    width: 14px; height: 14px;
    border-radius: 4px;
    border: 1px solid #3a4a63;
    background: {C_INPUT_BG};
}}
QTableView::indicator:checked {{ background: {C_BLUE}; border-color: {C_BLUE}; }}

QFrame#panel, QFrame#card {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #19202d, stop:0.5 #141a25, stop:1 #121720);
    border: 1px solid #222c3d;
    border-radius: 14px;
}}
QFrame#cmdbar {{
    background: rgba(255, 255, 255, 8);
    border: 1px solid #202838;
    border-radius: 10px;
}}
QFrame#divider {{ background: #222c3d; min-height: 1px; max-height: 1px; border: none; }}
QLabel#cardTitle {{ font-size: 14px; font-weight: 600; color: #eef3fc; }}
QLabel#cardHint {{ font-size: 11px; color: {C_MUTED}; }}
QLabel#formLabel {{ color: {C_DIM}; font-size: 11px; }}
QLabel#section {{ color: {C_MUTED}; font-size: 10px; font-weight: 600; }}
QLabel#lineHint {{ color: #86efac; font-size: 10px; }}
QLabel#countChip {{
    color: #c7d8f0;
    background: rgba(110, 168, 254, 30);
    border: 1px solid rgba(110, 168, 254, 60);
    border-radius: 999px;
    padding: 2px 9px;
    font-size: 10px;
}}

QFrame#hero {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #1b2a41, stop:0.42 #161e2e, stop:1 #121721);
    border: 1px solid #283850;
    border-radius: 16px;
}}
QLabel#heroKicker {{ color: #8fa3bf; font-size: 9px; font-weight: 600; }}
QLabel#heroTitle {{ color: #f2f6ff; font-size: 19px; font-weight: 700; }}
QLabel#heroSub {{ color: #93a3ba; font-size: 11px; }}
QFrame#statCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #1a2232, stop:1 #131923);
    border: 1px solid #232e40;
    border-radius: 12px;
}}
QFrame#statCard[accent="blue"] {{ border-top: 2px solid #6ea8fe; }}
QFrame#statCard[accent="violet"] {{ border-top: 2px solid #a78bfa; }}
QFrame#statCard[accent="amber"] {{ border-top: 2px solid #fbbf24; }}
QFrame#statCard[accent="green"] {{ border-top: 2px solid #34d399; }}
QFrame#statCard[accent="cyan"] {{ border-top: 2px solid #56d4dd; }}
QFrame#statCard[accent="rose"] {{ border-top: 2px solid #fb7185; }}
QLabel#statValue {{ color: #f1f5fd; font-size: 23px; font-weight: 700; }}
QLabel#statLabel {{ color: {C_MUTED}; font-size: 11px; }}
QLabel#statFoot {{ color: #7f8da3; font-size: 10px; }}
QLabel#statIcon {{ border-radius: 8px; font-size: 13px; }}

QFrame#row {{
    background: #1a2230;
    border: 1px solid #222c3d;
    border-radius: 10px;
}}
QFrame#row:hover {{ background: #1f2a3b; border-color: #30405a; }}
QFrame#row-checked {{
    background: #1e2b3f;
    border: 1px solid {C_ROW_SEL_BD};
    border-radius: 10px;
}}
QFrame#row-checked:hover {{ border-color: #4d74a0; }}
QLabel#name {{ color: #eef3fc; font-size: 13px; font-weight: 600; }}
QLabel#rowSub {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#avatar {{ color: #f4f8ff; font-weight: 700; }}
QLabel#tag {{
    color: #86efac;
    background: rgba(52, 211, 153, 26);
    border: 1px solid rgba(52, 211, 153, 70);
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 9px;
}}
QLabel#tag-gray {{
    color: {C_MUTED};
    background: rgba(148, 163, 184, 20);
    border: 1px solid rgba(148, 163, 184, 42);
    border-radius: 6px;
    padding: 2px 7px;
    font-size: 9px;
}}
QLabel#dot {{ background: transparent; }}

QFrame#empty {{
    background: rgba(255, 255, 255, 5);
    border: 1px dashed #2c3a50;
    border-radius: 12px;
}}
QLabel#emptyIcon {{ font-size: 22px; }}
QLabel#emptyTitle {{ color: #dbe5f4; font-size: 13px; font-weight: 600; }}
QLabel#emptyHint {{ color: {C_MUTED}; font-size: 11px; }}

QPlainTextEdit#console {{
    background: #0b0f17;
    border: 1px solid #202838;
    border-radius: 10px;
    padding: 10px;
    color: #d5e0ef;
    selection-background-color: #2f4a68;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px;
}}
QPlainTextEdit#consoleMini {{
    background: #0d1119;
    border: 1px solid #202838;
    border-radius: 10px;
    padding: 8px;
    color: #c7d4e6;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 10px;
}}

QTableWidget {{
    background: #0f141e;
    alternate-background-color: #131a26;
    border: 1px solid #202838;
    border-radius: 10px;
    gridline-color: transparent;
    color: {C_TEXT};
    selection-background-color: {C_ROW_SEL};
    selection-color: #f4f8ff;
}}
QTableWidget::item {{ padding: 5px 8px; border: none; }}
QTableWidget::item:selected {{ background: {C_ROW_SEL}; }}
QHeaderView::section {{
    background: #141b28;
    color: #8b98ad;
    border: none;
    border-bottom: 1px solid #202838;
    padding: 8px 10px;
    font-size: 10px;
    font-weight: 600;
}}
QTableCornerButton::section {{ background: #141b28; border: none; }}

QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{
    background: rgba(148, 163, 184, 60);
    border-radius: 4px;
    min-height: 28px;
}}
QScrollBar::handle:vertical:hover {{ background: rgba(148, 163, 184, 100); }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{
    background: rgba(148, 163, 184, 60);
    border-radius: 4px;
    min-width: 28px;
}}
QScrollBar::handle:horizontal:hover {{ background: rgba(148, 163, 184, 100); }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
QAbstractScrollArea::corner {{ background: transparent; }}

QFrame#updateHero {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
        stop:0 #1b2a41, stop:0.5 #161e2e, stop:1 #121721);
    border: 1px solid #283850;
    border-radius: 14px;
}}
QLabel#updateTitle {{ color: #f2f6ff; font-size: 18px; font-weight: 700; }}
QLabel#updateSub {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#updateBig {{ color: #cfe0f5; font-size: 24px; font-weight: 700; }}
QProgressBar {{
    background: #0b0f17;
    border: 1px solid #253247;
    border-radius: 6px;
    height: 12px;
    text-align: center;
    color: #dbe5f4;
    font-size: 9px;
}}
QProgressBar::chunk {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #5b8def, stop:1 #8b5cf6);
    border-radius: 5px;
}}
QLabel#updateNote {{ color: #9aa8bd; font-size: 10px; }}

QFrame#statusbar {{
    background: transparent;
    border: none;
    border-top: 1px solid #1e2736;
}}
QLabel#statusText {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#statusGame {{ color: #c5d2e5; font-size: 10px; }}
QLabel#statusPing {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#statusSys {{ color: {C_MUTED}; font-size: 10px; }}
QLabel#statusChecked {{ color: {C_MUTED}; font-size: 10px; }}
QFrame#vsep {{ background: #2a3548; border: none; }}

QToolTip {{
    background: #1b2230;
    color: #e8edf7;
    border: 1px solid #3a4a63;
    padding: 6px 8px;
    border-radius: 6px;
}}
"""
