"""素材管理页：清点项目里的视频素材，并可直接送去分析。

清单只读：本页不移动、不改名、不删除任何文件。
双击一行 → 跳到「单段分析」页并立即开始；也可选中后点按钮先载入、再手动开始。
"""

from __future__ import annotations

import os
import re
import sys

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QHeaderView, QLabel, QMenu,
    QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from gui.page_analyse import _card  # noqa: E402

EXTS = (".mp4", ".mov", ".avi", ".mkv")
NAME_RE = re.compile(r"lilwhich-MPFIT-(?P<exercise>[a-z]+)-(?P<source>self|pub)-(?P<index>\d+)")
EXERCISE_ZH = {"squat": "深蹲", "pushup": "俯卧撑", "pullup": "引体向上"}
SOURCE_ZH = {"self": "自录", "pub": "公开", "demo": "演示库"}
# 文件名或目录名里可能出现的写法，用于在无规范命名时推断动作
EXERCISE_ALIASES = {
    "squat": ("squat", "squats"),
    "pushup": ("pushup", "pushups", "push-up", "push_up", "pressup"),
    "pullup": ("pullup", "pullups", "pull-up", "pull_up", "chinup", "chin-up"),
}
HEADERS = ["文件名", "动作", "来源", "序号", "大小(MB)", "位置"]


def _guess_exercise(name: str, directory: str) -> str:
    """先看文件名，再看所在目录名，都没有就返回空。"""
    match = NAME_RE.search(name)
    if match:
        return match.group("exercise")

    lowered = name.lower()
    for key, aliases in EXERCISE_ALIASES.items():
        if any(alias in lowered for alias in aliases):
            return key

    parts = os.path.normpath(directory).split(os.sep)
    for part in reversed(parts):
        low = part.lower()
        for key, aliases in EXERCISE_ALIASES.items():
            if any(alias in low for alias in aliases):
                return key
    return ""


class MaterialsPage(QWidget):
    """素材清点，兼作分析入口。"""

    # (视频绝对路径, 动作配置文件路径或空串, 是否立即开始分析)
    analyse_requested = Signal(str, str, bool)

    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.rows: list[dict] = []
        self._shown: list[dict] = []
        self._build()
        self.refresh()

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        title = QLabel("素材管理")
        title.setObjectName("PageTitle")
        outer.addWidget(title)
        hint = QLabel(
            "项目里现有的视频素材清点。双击任意一行即可直接分析，"
            "也可选中后点下方按钮。本页不改动文件。"
        )
        hint.setObjectName("PageHint")
        outer.addWidget(hint)

        card, box = _card("筛选")
        row = QHBoxLayout()
        row.addWidget(QLabel("动作"))
        self.exercise_filter = QComboBox()
        self.exercise_filter.addItem("全部", None)
        for key, label in EXERCISE_ZH.items():
            self.exercise_filter.addItem(label, key)
        self.exercise_filter.currentIndexChanged.connect(self._refresh_table)
        row.addWidget(self.exercise_filter)

        row.addWidget(QLabel("来源"))
        self.source_filter = QComboBox()
        self.source_filter.addItem("全部", None)
        for key, label in SOURCE_ZH.items():
            self.source_filter.addItem(label, key)
        self.source_filter.currentIndexChanged.connect(self._refresh_table)
        row.addWidget(self.source_filter)

        row.addStretch(1)
        refresh = QPushButton("重新扫描")
        refresh.clicked.connect(self.refresh)
        row.addWidget(refresh)
        box.addLayout(row)
        outer.addWidget(card)

        table_card, table_box = _card("素材清单")
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.setSelectionMode(QTableWidget.SingleSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        self.table.cellDoubleClicked.connect(lambda *_: self._request(True))
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_menu)
        table_box.addWidget(self.table, 1)

        actions = QHBoxLayout()
        self.analyse_button = QPushButton("分析选中素材")
        self.analyse_button.setObjectName("Primary")
        self.analyse_button.clicked.connect(lambda: self._request(True))
        actions.addWidget(self.analyse_button)

        self.load_button = QPushButton("载入分析页")
        self.load_button.setToolTip("只把路径和动作填进分析页，不自动开始")
        self.load_button.clicked.connect(lambda: self._request(False))
        actions.addWidget(self.load_button)

        self.open_button = QPushButton("打开所在文件夹")
        self.open_button.clicked.connect(self._open_folder)
        actions.addWidget(self.open_button)

        self.copy_button = QPushButton("复制路径")
        self.copy_button.clicked.connect(self._copy_path)
        actions.addWidget(self.copy_button)
        actions.addStretch(1)
        table_box.addLayout(actions)

        self.summary = QLabel("")
        self.summary.setObjectName("StatusLine")
        table_box.addWidget(self.summary)
        outer.addWidget(table_card, 1)

    # ---------------------------------------------------------------- 扫描

    def _iter_files(self) -> list[tuple[str, str, list[str]]]:
        """返回 [(目录, 位置说明, 该目录下待检文件)]。

        项目根只取顶层文件——原件就放在根目录，递归会把 data/ 下的副本
        与报告成片再算一遍，造成重复条目与错误的位置标签。
        """
        entries: list[tuple[str, str, list[str]]] = []
        root = self.ctx.root
        try:
            top = [name for name in os.listdir(root)
                   if os.path.isfile(os.path.join(root, name))]
        except OSError:
            top = []
        entries.append((root, "项目根", top))

        for relative, label in (("data/raw", "raw（副本）"),
                                ("data/raw_multi", "raw_multi"),
                                ("demo_assets", "demo_assets（演示库）")):
            path = os.path.join(root, *relative.split("/"))
            if not os.path.isdir(path):
                continue
            for current, _dirs, files in os.walk(path):
                entries.append((current, label, files))
        return entries

    def _config_for(self, exercise: str) -> str:
        if not exercise:
            return ""
        target = f"{exercise}.json"
        for _display, path in self.ctx.exercise_configs():
            if os.path.basename(path) == target:
                return path
        return ""

    def refresh(self) -> None:
        self.rows = []
        for current, label, files in self._iter_files():
            for name in sorted(files):
                if not name.lower().endswith(EXTS):
                    continue
                full = os.path.normpath(os.path.join(current, name))
                try:
                    size_mb = os.path.getsize(full) / (1024 * 1024)
                except OSError:
                    continue
                match = NAME_RE.search(name)
                if match:
                    exercise = match.group("exercise")
                    source = match.group("source")
                    index = match.group("index")
                else:
                    exercise = _guess_exercise(name, current)
                    demo_root = os.path.join(self.ctx.root, "demo_assets")
                    try:
                        in_demo = os.path.commonpath(
                            [os.path.abspath(current), os.path.abspath(demo_root)]
                        ) == os.path.abspath(demo_root)
                    except ValueError:
                        in_demo = False
                    source, index = ("demo", "") if in_demo else ("", "")
                self.rows.append({
                    "name": name,
                    "path": full,
                    "exercise": exercise,
                    "source": source,
                    "index": index,
                    "size": size_mb,
                    "where": label,
                    "config": self._config_for(exercise),
                })
        # 按项目既定的动作顺序排（深蹲 → 俯卧撑 → 引体），未识别的沉底；序号按数值排
        order = {"squat": 0, "pushup": 1, "pullup": 2}

        def index_key(value: str) -> tuple[int, int]:
            return (0, int(value)) if value.isdigit() else (1, 0)

        def natural_key(text: str) -> tuple:
            return tuple(int(part) if part.isdigit() else part
                         for part in re.split(r"(\d+)", text.lower()))

        self.rows.sort(key=lambda r: (order.get(r["exercise"], 9), r["exercise"],
                                      r["source"], index_key(r["index"]),
                                      natural_key(r["name"])))
        self._refresh_table()

    def on_show(self) -> None:
        self.refresh()

    def _refresh_table(self) -> None:
        exercise_filter = self.exercise_filter.currentData()
        source_filter = self.source_filter.currentData()
        shown = [
            row for row in self.rows
            if (exercise_filter is None or row["exercise"] == exercise_filter)
            and (source_filter is None or row["source"] == source_filter)
        ]
        self._shown = shown
        self.table.setRowCount(len(shown))
        for row_index, row in enumerate(shown):
            exercise_text = EXERCISE_ZH.get(row["exercise"], row["exercise"] or "")
            if not exercise_text:
                exercise_text = "未识别"
            cells = [
                row["name"],
                exercise_text,
                SOURCE_ZH.get(row["source"], row["source"] or "—"),
                row["index"] or "—",
                f"{row['size']:.2f}",
                row["where"],
            ]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if column:
                    item.setTextAlignment(Qt.AlignCenter)
                if not row["config"]:
                    item.setToolTip("未能确定动作配置，可载入分析页后手动选择动作类型")
                    if column == 1:
                        item.setForeground(Qt.gray)
                else:
                    item.setToolTip("双击可直接分析：" + row["path"])
                self.table.setItem(row_index, column, item)

        runnable = sum(1 for row in shown if row["config"])
        total_mb = sum(row["size"] for row in shown)
        self.summary.setText(
            f"共 {len(shown)} 个视频文件，合计 {total_mb:.1f} MB，"
            f"其中 {runnable} 个可直接分析（全部素材 {len(self.rows)} 个）"
        )

    # ---------------------------------------------------------------- 入口

    def _selected(self) -> dict | None:
        indexes = self.table.selectionModel().selectedRows()
        if not indexes:
            return None
        row_index = indexes[0].row()
        if 0 <= row_index < len(self._shown):
            return self._shown[row_index]
        return None

    def _request(self, auto_start: bool) -> None:
        row = self._selected()
        if row is None:
            self.summary.setText("请先在表格里点选一行。")
            return
        if not row["config"]:
            self.summary.setText(
                f"「{row['name']}」未识别动作，已载入分析页，请手动选择动作类型后再开始。"
            )
            self.analyse_requested.emit(row["path"], "", False)
            return
        self.analyse_requested.emit(row["path"], row["config"], auto_start)

    def _open_folder(self) -> None:
        row = self._selected()
        if row is None:
            self.summary.setText("请先在表格里点选一行。")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(row["path"])))

    def _copy_path(self) -> None:
        row = self._selected()
        if row is None:
            self.summary.setText("请先在表格里点选一行。")
            return
        QApplication.clipboard().setText(row["path"])
        self.summary.setText(f"已复制路径：{row['path']}")

    def _show_menu(self, position) -> None:
        row = self._selected()
        if row is None:
            return
        menu = QMenu(self)
        act_analyse = menu.addAction("分析这一段")
        act_load = menu.addAction("载入分析页")
        menu.addSeparator()
        act_folder = menu.addAction("打开所在文件夹")
        act_copy = menu.addAction("复制路径")
        chosen = menu.exec(self.table.viewport().mapToGlobal(position))
        if chosen is act_analyse:
            self._request(True)
        elif chosen is act_load:
            self._request(False)
        elif chosen is act_folder:
            self._open_folder()
        elif chosen is act_copy:
            self._copy_path()
