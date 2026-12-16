"""界面配色与样式表。

集中一处，避免各页面各写一套颜色。色值与项目报告用色一致（主色 #1565C0）。
"""

PRIMARY = "#1565C0"
PRIMARY_DARK = "#0D47A1"
ACCENT = "#00897B"
TEXT = "#212121"
TEXT_MUTED = "#616161"
BORDER = "#D8DEE6"
SURFACE = "#F5F7FA"
WHITE = "#FFFFFF"
WARN = "#E65100"
ERROR = "#C62828"

# 等级配色（与 src/quality.py 的等级名对应）
GRADE_COLORS = {
    "优": "#0B8043",
    "良": "#1A73E8",
    "中": "#F9AB00",
    "差": "#D93025",
    "不可测": "#9AA0A6",
}

FONT_FAMILY = '"Microsoft YaHei", "微软雅黑", "PingFang SC", sans-serif'


def stylesheet() -> str:
    """整个应用共用的样式表。"""
    return f"""
    QWidget {{
        font-family: {FONT_FAMILY};
        font-size: 13px;
        color: {TEXT};
    }}
    QMainWindow, QDialog {{ background: {WHITE}; }}

    /* 左侧导航 */
    #NavBar {{
        background: {SURFACE};
        border-right: 1px solid {BORDER};
    }}
    #NavTitle {{
        font-size: 15px;
        font-weight: 700;
        color: {PRIMARY_DARK};
        padding: 18px 16px 6px 16px;
    }}
    #NavSubtitle {{
        font-size: 11px;
        color: {TEXT_MUTED};
        padding: 0 16px 14px 16px;
    }}
    #NavBar QPushButton {{
        text-align: left;
        padding: 10px 16px;
        border: none;
        background: transparent;
        color: {TEXT};
        font-size: 13px;
    }}
    #NavBar QPushButton:hover {{ background: #E8EDF3; }}
    #NavBar QPushButton:checked {{
        background: {WHITE};
        border-left: 3px solid {PRIMARY};
        font-weight: 600;
        color: {PRIMARY_DARK};
    }}

    /* 页面骨架 */
    #PageTitle {{
        font-size: 18px;
        font-weight: 700;
        color: {PRIMARY_DARK};
        padding-bottom: 2px;
    }}
    #PageHint {{
        font-size: 12px;
        color: {TEXT_MUTED};
        padding-bottom: 8px;
    }}
    #Card {{
        background: {WHITE};
        border: 1px solid {BORDER};
        border-radius: 6px;
    }}
    #CardTitle {{
        font-size: 13px;
        font-weight: 600;
        color: {PRIMARY_DARK};
    }}
    #BigNumber {{
        font-size: 40px;
        font-weight: 700;
        color: {PRIMARY};
    }}
    #MetricLabel {{
        font-size: 12px;
        color: {TEXT_MUTED};
    }}
    #StatusLine {{ color: {TEXT_MUTED}; font-size: 12px; }}

    /* 控件 */
    QPushButton {{
        background: {WHITE};
        border: 1px solid {BORDER};
        border-radius: 4px;
        padding: 6px 14px;
    }}
    QPushButton:hover {{ background: {SURFACE}; }}
    QPushButton:disabled {{ color: #AAB2BD; background: {SURFACE}; }}
    QPushButton#Primary {{
        background: {PRIMARY};
        border: 1px solid {PRIMARY};
        color: {WHITE};
        font-weight: 600;
    }}
    QPushButton#Primary:hover {{ background: {PRIMARY_DARK}; }}
    QPushButton#Primary:disabled {{ background: #B7C7DC; border-color: #B7C7DC; color: {WHITE}; }}

    QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QPlainTextEdit, QTextEdit {{
        border: 1px solid {BORDER};
        border-radius: 4px;
        padding: 5px 8px;
        background: {WHITE};
    }}
    QComboBox::drop-down {{ border: none; width: 20px; }}

    QTableWidget {{
        border: 1px solid {BORDER};
        gridline-color: #EDF1F5;
        background: {WHITE};
    }}
    QHeaderView::section {{
        background: {SURFACE};
        border: none;
        border-right: 1px solid {BORDER};
        border-bottom: 1px solid {BORDER};
        padding: 6px 8px;
        font-weight: 600;
        color: {PRIMARY_DARK};
    }}

    QProgressBar {{
        border: 1px solid {BORDER};
        border-radius: 4px;
        height: 16px;
        background: {SURFACE};
        text-align: center;
        font-size: 11px;
        color: {TEXT_MUTED};
    }}
    QProgressBar::chunk {{ background: {PRIMARY}; border-radius: 3px; }}

    QTabWidget::pane {{ border: 1px solid {BORDER}; border-radius: 6px; }}
    QTabBar::tab {{
        padding: 6px 16px;
        border: 1px solid {BORDER};
        border-bottom: none;
        background: {SURFACE};
    }}
    QTabBar::tab:selected {{ background: {WHITE}; color: {PRIMARY_DARK}; font-weight: 600; }}

    QCheckBox {{ spacing: 6px; }}
    QGroupBox {{
        border: 1px solid {BORDER};
        border-radius: 6px;
        margin-top: 12px;
        padding-top: 8px;
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 4px;
        color: {PRIMARY_DARK};
        font-weight: 600;
    }}
    """


# ---------------------------------------------------------------------------
# 实时识别页（左右双视图）深色主题
# 深色只作用于实时页自身，其余页面仍沿用上面的浅色样式，互不影响。
# ---------------------------------------------------------------------------

LIVE_BG = "#0A0F14"
LIVE_PANEL = "#0F161E"
LIVE_CANVAS = "#070C11"
LIVE_BORDER = "#1E2B38"
LIVE_BORDER_SOFT = "#172431"
LIVE_TEXT = "#E6EDF3"
LIVE_MUTED = "#8B9BB0"
LIVE_FAINT = "#5B7085"
LIVE_ACCENT = "#2DD4BF"
LIVE_ACCENT_DARK = "#0F766E"


def live_stylesheet() -> str:
    """实时识别页专用样式：深色背景、清晰面板边界、克制的青绿强调色。"""
    return f"""
    #LivePage {{
        background: {LIVE_BG};
    }}
    #LivePage QLabel {{
        color: {LIVE_TEXT};
        background: transparent;
    }}
    #LiveTitle {{
        font-size: 19px;
        font-weight: 700;
        color: {LIVE_TEXT};
    }}
    #LiveHint {{
        font-size: 12px;
        color: {LIVE_MUTED};
    }}
    /* 工具条：不用卡片堆叠，只用一条细分隔线 */
    #LiveBar {{
        background: transparent;
        border: none;
        border-bottom: 1px solid {LIVE_BORDER_SOFT};
    }}
    #LiveBar QLabel#ToolLabel {{
        color: {LIVE_MUTED};
        font-size: 12px;
    }}
    #LiveStatus {{
        color: {LIVE_MUTED};
        font-size: 12px;
        padding-top: 2px;
    }}
    /* 统一信息条 */
    #LiveInfo {{
        background: {LIVE_PANEL};
        border: 1px solid {LIVE_BORDER};
        border-radius: 8px;
    }}
    #LiveInfo QLabel#InfoLabel {{
        color: {LIVE_FAINT};
        font-size: 11px;
    }}
    #LiveInfo QLabel#InfoValue {{
        color: {LIVE_TEXT};
        font-size: 17px;
        font-weight: 600;
    }}
    #LiveInfo QLabel#InfoCount {{
        color: {LIVE_ACCENT};
        font-size: 19px;
        font-weight: 700;
    }}
    #LiveInfo QLabel#InfoValueSmall {{
        color: {LIVE_TEXT};
        font-size: 13px;
        font-weight: 500;
    }}
    #LiveInfo QLabel#InfoSep {{
        background: {LIVE_BORDER};
        max-width: 1px;
        min-width: 1px;
    }}
    /* 双视图面板 */
    QFrame#LivePanel {{
        background: {LIVE_PANEL};
        border: 1px solid {LIVE_BORDER};
        border-radius: 10px;
    }}
    QFrame#LivePanel QLabel#PanelTitle {{
        color: #C9D6E2;
        font-size: 12px;
        font-weight: 600;
        letter-spacing: 1px;
    }}
    QFrame#LivePanel QLabel#PanelMeta {{
        color: {LIVE_FAINT};
        font-size: 11px;
    }}
    /* 画面与骨骼画布本身无边框、深色底 */
    #FrameView, #SkeletonCanvas {{
        background: {LIVE_CANVAS};
        border: 1px solid {LIVE_BORDER_SOFT};
        border-radius: 6px;
    }}
    /* 底部逐次记录 */
    #LiveFoot {{
        background: {LIVE_PANEL};
        border: 1px solid {LIVE_BORDER};
        border-radius: 8px;
    }}
    #LiveFoot QLabel#FootTitle {{
        color: #A9BACB;
        font-size: 12px;
        font-weight: 600;
    }}
    #LiveFoot QLabel#LiveHint {{
        color: {LIVE_MUTED};
    }}
    /* 控件 */
    #LivePage QComboBox, #LivePage QLineEdit, #LivePage QSpinBox {{
        background: #0D1721;
        border: 1px solid #24364A;
        border-radius: 4px;
        padding: 4px 8px;
        color: {LIVE_TEXT};
        selection-background-color: {LIVE_ACCENT_DARK};
    }}
    #LivePage QComboBox:disabled, #LivePage QLineEdit:disabled,
    #LivePage QSpinBox:disabled {{
        background: #0B1219;
        border-color: #1A2633;
        color: #52667A;
    }}
    #LivePage QComboBox QAbstractItemView {{
        background: #0F1A24;
        border: 1px solid #24364A;
        color: {LIVE_TEXT};
        selection-background-color: {LIVE_ACCENT_DARK};
        selection-color: #FFFFFF;
        outline: 0;
    }}
    #LivePage QPushButton {{
        background: #111C26;
        border: 1px solid #24364A;
        border-radius: 4px;
        padding: 5px 14px;
        color: {LIVE_TEXT};
    }}
    #LivePage QPushButton:hover {{ background: #172633; }}
    #LivePage QPushButton:disabled {{
        background: #0C141C;
        border-color: #1A2633;
        color: #4E6073;
    }}
    #LivePage QPushButton#Primary {{
        background: #0E7490;
        border: 1px solid {LIVE_ACCENT};
        color: #FFFFFF;
        font-weight: 600;
    }}
    #LivePage QPushButton#Primary:hover {{ background: #0C647D; }}
    #LivePage QPushButton#Primary:disabled {{
        background: #123038;
        border-color: #1E4A55;
        color: #6E96A3;
    }}
    #LivePage QCheckBox {{
        color: {LIVE_MUTED};
        font-size: 12px;
        spacing: 6px;
    }}
    #LivePage QCheckBox::indicator {{
        width: 14px;
        height: 14px;
        border: 1px solid #3A4F63;
        border-radius: 3px;
        background: #0D1721;
    }}
    #LivePage QCheckBox::indicator:checked {{
        background: {LIVE_ACCENT};
        border-color: {LIVE_ACCENT};
    }}
    /* 底部表格：深色、细线 */
    #LivePage QTableWidget {{
        background: #0B131B;
        alternate-background-color: #0E1822;
        gridline-color: #1A2836;
        border: 1px solid {LIVE_BORDER_SOFT};
        border-radius: 4px;
        color: #D5E1EB;
        font-size: 12px;
        outline: 0;
    }}
    #LivePage QTableWidget::item {{ padding: 1px 4px; }}
    #LivePage QHeaderView::section {{
        background: #0D1720;
        color: {LIVE_MUTED};
        border: none;
        border-right: 1px solid #1A2836;
        border-bottom: 1px solid #1A2836;
        padding: 3px 6px;
        font-weight: 600;
    }}
    #LivePage QScrollBar:vertical {{
        background: #0B131B;
        width: 8px;
        margin: 0;
    }}
    #LivePage QScrollBar::handle:vertical {{
        background: #24374A;
        border-radius: 4px;
        min-height: 24px;
    }}
    #LivePage QScrollBar::add-line:vertical, #LivePage QScrollBar::sub-line:vertical {{
        height: 0;
    }}
    """
