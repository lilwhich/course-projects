"""单段分析页：选一段视频，跑完整链路，看次数与逐次评分。"""

from __future__ import annotations

import csv
import os
import sys

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QPixmap
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import config as config_module  # noqa: E402
import quality as quality_module  # noqa: E402
from gui import theme  # noqa: E402
from gui.worker import AnalyseWorker  # noqa: E402

VIDEO_FILTER = "视频文件 (*.mp4 *.mov *.avi *.mkv);;全部文件 (*.*)"
DEPTH_MODES = [("绝对关节角", None), ("相对活动幅度", "rom")]


def _card(title: str) -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("Card")
    box = QVBoxLayout(frame)
    box.setContentsMargins(14, 12, 14, 12)
    box.setSpacing(8)
    label = QLabel(title)
    label.setObjectName("CardTitle")
    box.addWidget(label)
    return frame, box


class AnalysePage(QWidget):
    """一段视频的完整分析。"""

    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.worker: AnalyseWorker | None = None
        self.info: dict | None = None
        self._build()

    # ---------------------------------------------------------------- 布局

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        title = QLabel("单段分析")
        title.setObjectName("PageTitle")
        outer.addWidget(title)
        hint = QLabel("选一段录制好的视频，程序自动数出次数并对每一次动作评分。全程本地运行。")
        hint.setObjectName("PageHint")
        outer.addWidget(hint)

        outer.addWidget(self._input_card())
        outer.addWidget(self._result_card(), 1)

    def _input_card(self) -> QFrame:
        frame, box = _card("输入")

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("视频文件"))
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("选择一段视频（文件名需为英文，中文路径 OpenCV 读不了）")
        row1.addWidget(self.path_edit, 1)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._pick_file)
        row1.addWidget(browse)
        box.addLayout(row1)

        row2 = QHBoxLayout()
        row2.addWidget(QLabel("动作类型"))
        self.exercise_combo = QComboBox()
        for display, path in self.ctx.exercise_configs():
            self.exercise_combo.addItem(display, path)
        self.exercise_combo.setMinimumWidth(140)
        self._select_default_exercise()
        row2.addWidget(self.exercise_combo)

        row2.addWidget(QLabel("深度口径"))
        self.depth_combo = QComboBox()
        for label, value in DEPTH_MODES:
            self.depth_combo.addItem(label, value)
        self.depth_combo.setMinimumWidth(130)
        row2.addWidget(self.depth_combo)

        self.adaptive_check = QCheckBox("自适应阈值")
        self.adaptive_check.setToolTip("勾选后，判定阈值由这段视频自身的数据估计，不用配置里的固定值")
        row2.addWidget(self.adaptive_check)

        row2.addStretch(1)

        self.start_button = QPushButton("开始分析")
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
        self.progress.setValue(0)
        box.addWidget(self.progress)
        self.status = QLabel("就绪")
        self.status.setObjectName("StatusLine")
        box.addWidget(self.status)
        return frame

    def _result_card(self) -> QFrame:
        frame, box = _card("结果")
        body = QHBoxLayout()
        body.setSpacing(14)

        preview_col = QVBoxLayout()
        preview_col.setSpacing(6)
        self.view = QLabel("分析时在这里显示画面")
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setFixedSize(320, 240)
        self.view.setStyleSheet(
            "background:#11161d; color:#8a93a0; border-radius:6px; font-size:13px;"
        )
        preview_col.addWidget(self.view)
        self.view_hint = QLabel("画面随分析逐帧刷新")
        self.view_hint.setObjectName("StatusLine")
        self.view_hint.setWordWrap(True)
        self.view_hint.setFixedWidth(320)
        preview_col.addWidget(self.view_hint)
        preview_col.addStretch(1)
        body.addLayout(preview_col)

        right = QVBoxLayout()
        right.setSpacing(8)
        grid = QGridLayout()
        grid.setHorizontalSpacing(28)
        grid.setVerticalSpacing(2)

        self.big_value = QLabel("—")
        self.big_value.setObjectName("BigNumber")
        self.big_label = QLabel("动作次数")
        self.big_label.setObjectName("MetricLabel")
        grid.addWidget(self.big_value, 0, 0)
        grid.addWidget(self.big_label, 1, 0)

        self.stats: dict[str, QLabel] = {}
        for column, key in enumerate(["分段数", "有效次数", "平均分"], start=1):
            value = QLabel("—")
            value.setStyleSheet(f"font-size:17px; font-weight:600; color:{theme.PRIMARY_DARK};")
            caption = QLabel(key)
            caption.setObjectName("MetricLabel")
            grid.addWidget(value, 0, column)
            grid.addWidget(caption, 1, column)
            self.stats[key] = value
        grid.setColumnStretch(4, 1)
        right.addLayout(grid)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["次", "底部时刻(s)", "总分", "等级"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        right.addWidget(self.table, 1)

        row = QHBoxLayout()
        self.export_button = QPushButton("导出逐次表 CSV")
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self._export_csv)
        row.addWidget(self.export_button)
        row.addStretch(1)
        self.grade_label = QLabel("")
        self.grade_label.setObjectName("StatusLine")
        row.addWidget(self.grade_label)
        right.addLayout(row)

        body.addLayout(right, 1)
        box.addLayout(body)
        return frame

    # ---------------------------------------------------------------- 交互

    def _pick_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "选择视频", self.ctx.root, VIDEO_FILTER)
        if path:
            self.path_edit.setText(path)

    def load_video(self, path: str, config_path: str | None = None,
                   auto_start: bool = False) -> None:
        """由外部入口（素材管理）载入一段视频。

        config_path 为空时保持当前动作选择，只填路径；auto_start 为真则立即开跑。
        动作配置缺失时不开跑，只提示在页面上手选。
        """
        self.path_edit.setText(path)
        if config_path:
            index = self.exercise_combo.findData(config_path)
            if index >= 0:
                self.exercise_combo.setCurrentIndex(index)

        name = os.path.basename(path)
        if not self.exercise_combo.currentData():
            self.status.setText(f"已载入：{name}　无可用动作配置")
            return

        self.status.setText(
            f"已载入：{name}　动作 {self.exercise_combo.currentText()}　即将开始"
            if auto_start else
            f"已载入：{name}　动作 {self.exercise_combo.currentText()}　点「开始分析」运行"
        )
        if auto_start and os.path.isfile(path):
            self._start()

    def _select_default_exercise(self) -> None:
        index = self.exercise_combo.findData(self.ctx.default_config_path())
        if index >= 0:
            self.exercise_combo.setCurrentIndex(index)

    def on_show(self) -> None:
        """切到本页时刷新动作下拉（配置可能刚被改过）。"""
        current = self.exercise_combo.currentData()
        self.exercise_combo.clear()
        for display, path in self.ctx.exercise_configs():
            self.exercise_combo.addItem(display, path)
        if current:
            index = self.exercise_combo.findData(current)
            if index >= 0:
                self.exercise_combo.setCurrentIndex(index)

    def _start(self) -> None:
        path = self.path_edit.text().strip()
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "无法开始", "请先选择一段存在的视频文件。")
            return
        config_path = self.exercise_combo.currentData()
        if not config_path:
            QMessageBox.warning(self, "无法开始", "没有可用的动作配置。")
            return

        try:
            action_config = config_module.load_json(config_path)
        except Exception as exc:
            QMessageBox.critical(self, "配置读取失败", f"{type(exc).__name__}: {exc}")
            return
        self.action_config = action_config

        self.start_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        self.export_button.setEnabled(False)
        self.progress.setValue(0)
        self.status.setText("正在提取人体关键点…")
        self._show_view_text("正在提取人体关键点…")
        self.view_hint.setText("画面随分析逐帧刷新")

        self.worker = AnalyseWorker(
            path, self.ctx.pose_config(), action_config,
            depth_mode=self.depth_combo.currentData(),
            adaptive=self.adaptive_check.isChecked(),
            preview=True,
            parent=self,
        )
        self.worker.progressed.connect(self._on_progress)
        self.worker.frame_ready.connect(self._on_frame)
        self.worker.succeeded.connect(self._on_success)
        self.worker.failed.connect(self._on_failure)
        self.worker.aborted.connect(self._on_abort)
        self.worker.start()

    def _cancel(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            self.status.setText("正在取消…")
            self.worker.cancel()

    def _finish(self) -> None:
        self.start_button.setEnabled(True)
        self.cancel_button.setEnabled(False)

    # ---------------------------------------------------------------- 回调

    def _on_progress(self, done: int, total: int) -> None:
        if total > 0:
            self.progress.setValue(min(100, int(done * 100 / total)))
            self.status.setText(f"正在提取人体关键点… {done}/{total} 帧")
        else:
            self.status.setText(f"正在提取人体关键点… 已处理 {done} 帧")

    def _on_frame(self, image) -> None:
        """分析中的画面：缩放到预览框，保持比例。"""
        pixmap = QPixmap.fromImage(image)
        self.view.setPixmap(
            pixmap.scaled(self.view.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
        )

    def _show_view_text(self, text: str) -> None:
        self.view.clear()
        self.view.setText(text)

    def _on_success(self, info: dict) -> None:
        self.info = info
        report = info["report"]
        counted = int(info["counted"].count)
        segments = int(report.count)
        valid = len(report.valid_reps)
        scores = [r.score for r in report.valid_reps if np.isfinite(r.score)]
        mean_score = float(np.mean(scores)) if scores else float("nan")

        self.progress.setValue(100)
        self.big_value.setText(str(counted))
        self.stats["分段数"].setText(str(segments))
        self.stats["有效次数"].setText(str(valid))
        self.stats["平均分"].setText("—" if not scores else f"{mean_score:.1f}")
        self._fill_table(report)
        self.export_button.setEnabled(bool(report.reps))

        mode = "自适应阈值" if self.adaptive_check.isChecked() else "固定阈值"
        self.status.setText(
            f"完成：{os.path.basename(self.path_edit.text())}　{mode}　"
            f"{info['width']}×{info['height']}"
        )
        self._save_record(counted, segments, valid, mean_score)
        self.view_hint.setText("画面已定格在最后一帧")
        self._finish()

    def _on_failure(self, message: str) -> None:
        self.status.setText("分析失败")
        self.progress.setValue(0)
        self._show_view_text("分析失败")
        self.view_hint.setText("")
        QMessageBox.critical(self, "分析失败", message)
        self._finish()

    def _on_abort(self) -> None:
        self.status.setText("已取消")
        self.progress.setValue(0)
        self._show_view_text("已取消")
        self.view_hint.setText("")
        self._finish()

    # ---------------------------------------------------------------- 结果

    def _fill_table(self, report) -> None:
        labels = report.labels()
        metric_names = list(report.metrics.keys())
        headers = ["次", "底部时刻(s)", "总分", "等级"] + [
            labels.get(n, n) for n in metric_names
        ]
        self.table.clear()
        self.table.setColumnCount(len(headers))
        self.table.setHorizontalHeaderLabels(headers)
        self.table.setRowCount(len(report.reps))

        for row_index, rep in enumerate(report.reps):
            flat = rep.as_row()
            cells = [
                str(flat.get("rep", "")),
                _fmt(flat.get("bottom_s"), 2),
                _fmt(flat.get("score"), 1),
                quality_module.GRADE_LABELS_ZH.get(rep.grade, rep.grade),
            ] + [_fmt(flat.get(f"score_{n}"), 1) for n in metric_names]

            for column, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignCenter)
                if rep.flags:
                    item.setForeground(QColor(theme.WARN))
                    item.setToolTip("可疑：" + "、".join(rep.flags))
                self.table.setItem(row_index, column, item)

        self.grade_label.setText(
            "　".join(
                f"{quality_module.GRADE_LABELS_ZH.get(g, g)} {report.grade_counts().get(g, 0)}"
                for g in ["good", "fair", "marginal", "poor", "na"]
                if report.grade_counts().get(g)
            )
        )

    def _export_csv(self) -> None:
        if not self.info:
            return
        report = self.info["report"]
        default = os.path.splitext(os.path.basename(self.path_edit.text()))[0] + "_reps.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "导出逐次表", os.path.join(self.ctx.out_dir, default), "CSV (*.csv)"
        )
        if not path:
            return
        rows = [rep.as_row(report.config) for rep in report.reps]
        columns: list[str] = []
        for row in rows:
            for key in row:
                if key not in columns:
                    columns.append(key)
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.DictWriter(handle, fieldnames=columns)
            writer.writeheader()
            writer.writerows(rows)
        self.status.setText(f"已导出：{path}")

    def _save_record(self, counted: int, segments: int, valid: int, mean_score: float) -> None:
        """写入训练记录库；失败只提示，不打断分析结果展示。"""
        try:
            report = self.info["report"]
            rows = [rep.as_row() for rep in report.reps]
            self.ctx.store.add_session(
                video_name=os.path.basename(self.path_edit.text()),
                video_path=self.path_edit.text(),
                exercise=str(self.action_config.get("exercise", "")),
                display_name=self.exercise_combo.currentText(),
                adaptive=self.adaptive_check.isChecked(),
                count=counted, segments=segments, valid_reps=valid,
                mean_score=None if not np.isfinite(mean_score) else float(mean_score),
                fps=None, frames=len(self.info["times"]),
                reps=rows,
            )
        except Exception as exc:
            self.status.setText(f"结果已显示，但写入训练记录失败：{type(exc).__name__}: {exc}")


def _fmt(value, nd: int) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return "—" if number != number else f"{number:.{nd}f}"
