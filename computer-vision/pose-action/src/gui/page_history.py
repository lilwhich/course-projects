"""历史记录页：查看以往的分析结果。

数据来自 src/store.py 的 SQLite 库（data/records.db）。
左侧为每次分析，右侧为该次的逐次明细。
"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLabel, QMessageBox, QPushButton, QSplitter,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from gui import theme  # noqa: E402
from gui.page_analyse import _card, _fmt  # noqa: E402

SESSION_HEADERS = ["时间", "视频", "动作", "计数", "平均分", "阈值"]
REP_HEADERS = ["次", "底部时刻(s)", "分数", "等级", "标记"]


class HistoryPage(QWidget):
    """训练记录浏览。"""

    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.session_ids: list[int] = []
        self._build()
        self.refresh()

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        title = QLabel("历史记录")
        title.setObjectName("PageTitle")
        outer.addWidget(title)
        hint = QLabel("每次分析完成后自动记一条，包含汇总与逐次明细。数据保存在本机。")
        hint.setObjectName("PageHint")
        outer.addWidget(hint)

        summary_card, summary_box = _card("总览")
        row = QHBoxLayout()
        self.summary_label = QLabel("—")
        summary_box.addWidget(self.summary_label)
        row.addStretch(1)
        refresh = QPushButton("刷新")
        refresh.clicked.connect(self.refresh)
        row.addWidget(refresh)
        remove = QPushButton("删除选中")
        remove.clicked.connect(self._delete_selected)
        row.addWidget(remove)
        remove_all = QPushButton("清空全部")
        remove_all.clicked.connect(self._clear_all)
        row.addWidget(remove_all)
        summary_box.addLayout(row)
        outer.addWidget(summary_card)

        splitter = QSplitter(Qt.Horizontal)
        left_card, left_box = _card("分析记录")
        self.session_table = QTableWidget(0, len(SESSION_HEADERS))
        self.session_table.setHorizontalHeaderLabels(SESSION_HEADERS)
        self.session_table.verticalHeader().setVisible(False)
        self.session_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.session_table.setSelectionBehavior(QTableWidget.SelectRows)
        self.session_table.setSelectionMode(QTableWidget.ExtendedSelection)
        self.session_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.session_table.itemSelectionChanged.connect(self._on_select)
        left_box.addWidget(self.session_table, 1)
        splitter.addWidget(left_card)

        right_card, right_box = _card("逐次明细")
        self.rep_table = QTableWidget(0, len(REP_HEADERS))
        self.rep_table.setHorizontalHeaderLabels(REP_HEADERS)
        self.rep_table.verticalHeader().setVisible(False)
        self.rep_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.rep_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        right_box.addWidget(self.rep_table, 1)
        splitter.addWidget(right_card)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)
        outer.addWidget(splitter, 1)

        self.status = QLabel("")
        self.status.setObjectName("StatusLine")
        outer.addWidget(self.status)

    # ---------------------------------------------------------------- 数据

    def on_show(self) -> None:
        self.refresh()

    def refresh(self) -> None:
        try:
            sessions = self.ctx.store.list_sessions()
            summary = self.ctx.store.summary()
        except Exception as exc:
            self.status.setText(f"读取失败：{type(exc).__name__}: {exc}")
            return

        self.session_ids = [int(row["id"]) for row in sessions]
        self.session_table.setRowCount(len(sessions))
        for row_index, row in enumerate(sessions):
            cells = [
                str(row["created_at"]),
                str(row["video_name"]),
                str(row["display_name"] or row["exercise"]),
                str(row["count"]),
                _fmt(row["mean_score"], 1) if row["mean_score"] is not None else "—",
                "自适应" if row["adaptive"] else "固定",
            ]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if column != 1:
                    item.setTextAlignment(Qt.AlignCenter)
                self.session_table.setItem(row_index, column, item)

        parts = [f"共 {summary['sessions']} 次分析，累计 {summary['reps']} 次动作"]
        for row in summary["by_exercise"]:
            name = row["display_name"] or row["exercise"]
            parts.append(f"{name} {row['sessions']} 次分析")
        self.summary_label.setText("　·　".join(parts) if parts else "—")
        self.rep_table.setRowCount(0)
        self.status.setText(f"库文件：{self.ctx.store.path}")

    def _on_select(self) -> None:
        rows = sorted({index.row() for index in self.session_table.selectedIndexes()})
        if not rows:
            self.rep_table.setRowCount(0)
            return
        session_id = self.session_ids[rows[0]]
        try:
            reps = self.ctx.store.list_reps(session_id)
        except Exception as exc:
            self.status.setText(f"读取明细失败：{type(exc).__name__}: {exc}")
            return
        self.rep_table.setRowCount(len(reps))
        for row_index, rep in enumerate(reps):
            cells = [
                str(rep["rep_no"]),
                _fmt(rep["bottom_s"], 2) if rep["bottom_s"] is not None else "—",
                _fmt(rep["score"], 1) if rep["score"] is not None else "—",
                str(rep["grade"] or "").replace("good", "优").replace("fair", "良")
                    .replace("marginal", "及格").replace("poor", "待改进").replace("na", "不可测"),
                str(rep["flags"] or ""),
            ]
            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                self.rep_table.setItem(row_index, column, item)
        self.status.setText(f"第 {session_id} 条记录，共 {len(reps)} 次动作")

    def _delete_selected(self) -> None:
        rows = sorted({index.row() for index in self.session_table.selectedIndexes()})
        if not rows:
            QMessageBox.information(self, "未选中", "请先在左表选中要删除的记录。")
            return
        ids = [self.session_ids[row] for row in rows]
        answer = QMessageBox.question(
            self, "确认删除",
            f"将删除 {len(ids)} 条分析记录及其明细，不可恢复。继续？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        removed = self.ctx.store.delete_sessions(ids)
        self.status.setText(f"已删除 {removed} 条记录")
        self.refresh()

    def _clear_all(self) -> None:
        ids = list(self.session_ids)
        if not ids:
            return
        answer = QMessageBox.question(
            self, "确认清空",
            f"将清空全部 {len(ids)} 条分析记录，不可恢复。继续？",
            QMessageBox.Yes | QMessageBox.No, QMessageBox.No,
        )
        if answer != QMessageBox.Yes:
            return
        removed = self.ctx.store.delete_sessions(ids)
        self.status.setText(f"已清空 {removed} 条记录")
        self.refresh()
