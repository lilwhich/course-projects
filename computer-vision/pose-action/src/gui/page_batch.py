"""批量处理页：选一个目录，逐段跑完并汇总。"""

from __future__ import annotations

import csv
import os
import sys

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QHeaderView, QLabel,
    QLineEdit, QMessageBox, QProgressBar, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import config as config_module  # noqa: E402
import quality as quality_module  # noqa: E402
from gui import theme  # noqa: E402
from gui.page_analyse import _card, _fmt  # noqa: E402
from gui.worker import BatchWorker  # noqa: E402

EXTS = (".mp4", ".mov", ".avi", ".mkv")
HEADERS = ["文件名", "计数", "分段数", "有效次数", "平均分", "等级分布"]


class BatchPage(QWidget):
    """目录级批量分析。"""

    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.worker: BatchWorker | None = None
        self.rows: list[dict] = []
        self._build()

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        title = QLabel("批量处理")
        title.setObjectName("PageTitle")
        outer.addWidget(title)
        hint = QLabel("选一个素材目录，对其中全部视频跑同一动作的分析，并汇总成一张表。")
        hint.setObjectName("PageHint")
        outer.addWidget(hint)

        card, box = _card("输入")
        row = QHBoxLayout()
        row.addWidget(QLabel("素材目录"))
        self.dir_edit = QLineEdit()
        self.dir_edit.setPlaceholderText("选择包含视频的文件夹")
        row.addWidget(self.dir_edit, 1)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._pick_dir)
        row.addWidget(browse)
        box.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("动作类型"))
        self.exercise_combo = QComboBox()
        for display, path in self.ctx.exercise_configs():
            self.exercise_combo.addItem(display, path)
        self.exercise_combo.setMinimumWidth(140)
        index = self.exercise_combo.findData(self.ctx.default_config_path())
        if index >= 0:
            self.exercise_combo.setCurrentIndex(index)
        row2.addWidget(self.exercise_combo)
        self.adaptive_check = QCheckBox("自适应阈值")
        row2.addWidget(self.adaptive_check)
        row2.addStretch(1)
        self.start_button = QPushButton("开始批量分析")
        self.start_button.setObjectName("Primary")
        self.start_button.clicked.connect(self._start)
        row2.addWidget(self.start_button)
        self.cancel_button = QPushButton("取消")
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self._cancel)
        row2.addWidget(self.cancel_button)
        box.addLayout(row2)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        box.addWidget(self.progress)
        self.status = QLabel("就绪")
        self.status.setObjectName("StatusLine")
        box.addWidget(self.status)
        outer.addWidget(card)

        result_card, result_box = _card("汇总")
        self.table = QTableWidget(0, len(HEADERS))
        self.table.setHorizontalHeaderLabels(HEADERS)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        result_box.addWidget(self.table, 1)

        row3 = QHBoxLayout()
        self.export_button = QPushButton("导出汇总 CSV")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._export)
        row3.addWidget(self.export_button)
        row3.addStretch(1)
        result_box.addLayout(row3)
        outer.addWidget(result_card, 1)

    # ---------------------------------------------------------------- 交互

    def _pick_dir(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "选择素材目录", self.ctx.root)
        if path:
            self.dir_edit.setText(path)

    def on_show(self) -> None:
        current = self.exercise_combo.currentData()
        self.exercise_combo.clear()
        for display, path in self.ctx.exercise_configs():
            self.exercise_combo.addItem(display, path)
        if current:
            index = self.exercise_combo.findData(current)
            if index >= 0:
                self.exercise_combo.setCurrentIndex(index)

    def _collect(self, directory: str) -> list[str]:
        files = [
            os.path.join(directory, name) for name in sorted(os.listdir(directory))
            if name.lower().endswith(EXTS)
        ]
        return files

    def _start(self) -> None:
        directory = self.dir_edit.text().strip()
        if not os.path.isdir(directory):
            QMessageBox.warning(self, "无法开始", "请先选择一个存在的素材目录。")
            return
        paths = self._collect(directory)
        if not paths:
            QMessageBox.information(self, "没有可处理的视频", "该目录下没有找到 mp4/mov/avi/mkv 文件。")
            return
        config_path = self.exercise_combo.currentData()
        try:
            action_config = config_module.load_json(config_path)
        except Exception as exc:
            QMessageBox.critical(self, "配置读取失败", f"{type(exc).__name__}: {exc}")
            return

        self.rows = []
        self.table.setRowCount(0)
        self.start_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.export_button.setEnabled(False)
        self.progress.setValue(0)
        self.status.setText(f"共 {len(paths)} 段，开始处理…")

        self.worker = BatchWorker(
            paths, self.ctx.pose_config(), lambda _p: action_config,
            depth_mode=None, adaptive=self.adaptive_check.isChecked(), parent=self,
        )
        self.worker.item_done.connect(self._on_item)
        self.worker.failed.connect(self._on_failure)
        self.worker.aborted.connect(self._on_abort)
        self.worker.finished.connect(self._on_finished)
        self.worker.start()

    def _cancel(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.status.setText("正在取消…")
            self.worker.cancel()

    # ---------------------------------------------------------------- 回调

    def _on_item(self, index: int, total: int, name: str, info) -> None:
        self.progress.setValue(int(index * 100 / total))
        self.status.setText(f"已完成 {index}/{total}：{name}")
        if info is None:
            self.rows.append({"name": name, "count": "", "segments": "", "valid": "",
                              "mean": "", "grades": "读取失败"})
        else:
            report = info["report"]
            scores = [r.score for r in report.valid_reps if np.isfinite(r.score)]
            mean = float(np.mean(scores)) if scores else float("nan")
            counts = report.grade_counts()
            grades = "　".join(
                f"{quality_module.GRADE_LABELS_ZH.get(g, g)} {counts.get(g, 0)}"
                for g in ["good", "fair", "marginal", "poor", "na"] if counts.get(g)
            )
            self.rows.append({
                "name": name, "count": int(info["counted"].count),
                "segments": int(report.count), "valid": len(report.valid_reps),
                "mean": None if not np.isfinite(mean) else round(mean, 1),
                "grades": grades,
            })
        self._refresh_table()

    def _on_failure(self, message: str) -> None:
        self.status.setText(message)

    def _on_abort(self) -> None:
        self.status.setText("已取消")

    def _on_finished(self) -> None:
        self.start_button.setEnabled(True)
        self.cancel_button.setEnabled(False)
        self.export_button.setEnabled(bool(self.rows))
        done = [r for r in self.rows if isinstance(r["count"], int)]
        if done:
            total_reps = sum(r["count"] for r in done)
            self.status.setText(f"完成：成功 {len(done)} 段，合计 {total_reps} 次")

    def _refresh_table(self) -> None:
        self.table.setRowCount(len(self.rows))
        for row_index, row in enumerate(self.rows):
            for column, key in enumerate(["name", "count", "segments", "valid", "mean", "grades"]):
                value = row.get(key, "")
                text = _fmt(value, 1) if key == "mean" and value not in ("", None) else str(value)
                item = QTableWidgetItem(text)
                if column:
                    item.setTextAlignment(Qt.AlignCenter)
                self.table.setItem(row_index, column, item)

    def _export(self) -> None:
        if not self.rows:
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "导出汇总表", os.path.join(self.ctx.out_dir, "batch_summary.csv"), "CSV (*.csv)"
        )
        if not path:
            return
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=["name", "count", "segments", "valid", "mean", "grades"]
            )
            writer.writeheader()
            writer.writerows(self.rows)
        self.status.setText(f"已导出：{path}")
