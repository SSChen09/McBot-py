"""界面主题：配色常量与全局 QSS。

偏桌面工具的低饱和深灰主题：扁平面板、细边框、少量灰蓝色强调，
不使用高饱和渐变、发光和大面积装饰。
"""

# ---- 配色 ----
C_BG = "#1e1f22"
C_PANEL = "#26272b"
C_PANEL2 = "#2c2d32"
C_CARD = "#26272b"
C_BORDER = "#3a3c42"
C_BORDER_SOFT = "#33353a"
C_TEXT = "#e6e7ea"
C_DIM = "#b0b3ba"
C_MUTED = "#85888f"
C_BLUE = "#7c9bb5"
C_VIOLET = "#8d8fa0"
C_CYAN = "#7c9bb5"
C_GREEN = "#7d9b84"
C_YELLOW = "#b0a071"
C_RED_FG = "#c08080"
C_INPUT_BG = "#202125"
C_ROW_SEL = "#343a42"
C_ROW_SEL_BD = "#52667a"

AVATAR_COLORS = [
    "#6f7f8c", "#7d7a8a", "#71807a", "#8a8068",
    "#6f8585", "#87747a", "#8a7b6b", "#74798a",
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
"""
