"""参数配置页：直接改动作配置文件里的关键参数。

只改这几项：计数阈值、最短停留、两次之间的最短间隔、各项评分权重。
其余字段原样保留。保存即写回 configs/<动作>.json。
"""

from __future__ import annotations

import json
import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QHBoxLayout, QHeaderView,
    QLabel, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout,
    QWidget,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

from gui import theme  # noqa: E402
from gui.page_analyse import _card  # noqa: E402

COUNTER_FIELDS = [
    ("down_threshold", "进入判定阈值（度）"),
    ("up_threshold", "退出判定阈值（度）"),
    ("min_low_dwell_s", "低位最短停留（秒）"),
    ("min_high_dwell_s", "高位最短停留（秒）"),
    ("min_rep_interval_s", "两次之间最短间隔（秒）"),
]


class ConfigPage(QWidget):
    """动作参数的查看与修改。"""

    def __init__(self, ctx, parent=None) -> None:
        super().__init__(parent)
        self.ctx = ctx
        self.config_path: str | None = None
        self.data: dict = {}
        self._build()
        self._load_current()

    def _build(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 16, 20, 16)
        outer.setSpacing(12)

        title = QLabel("参数配置")
        title.setObjectName("PageTitle")
        outer.addWidget(title)
        hint = QLabel("动作之间的差异全部在配置文件里，改参数不需要改程序。保存后立即生效。")
        hint.setObjectName("PageHint")
        outer.addWidget(hint)

        picker_card, picker_box = _card("选择动作")
        row = QHBoxLayout()
        self.exercise_combo = QComboBox()
        for display, path in self.ctx.exercise_configs():
            self.exercise_combo.addItem(display, path)
        self.exercise_combo.setMinimumWidth(160)
        index = self.exercise_combo.findData(self.ctx.default_config_path())
        if index >= 0:
            self.exercise_combo.setCurrentIndex(index)
        self.exercise_combo.currentIndexChanged.connect(self._load_current)
        row.addWidget(QLabel("动作"))
        row.addWidget(self.exercise_combo)
        row.addStretch(1)
        self.main_angle = QLabel("")
        self.main_angle.setObjectName("StatusLine")
        row.addWidget(self.main_angle)
        picker_box.addLayout(row)
        outer.addWidget(picker_card)

        counter_card, counter_box = _card("计数参数")
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignLeft)
        self.spins: dict[str, QDoubleSpinBox] = {}
        for key, label in COUNTER_FIELDS:
            spin = QDoubleSpinBox()
            spin.setRange(0.0, 1000.0)
            spin.setDecimals(3)
            spin.setSingleStep(0.01)
            spin.setMinimumWidth(120)
            form.addRow(label, spin)
            self.spins[key] = spin
        counter_box.addLayout(form)
        outer.addWidget(counter_card)

        weight_card, weight_box = _card("评分权重")
        self.weight_table = QTableWidget(0, 2)
        self.weight_table.setHorizontalHeaderLabels(["评分项", "权重"])
        self.weight_table.verticalHeader().setVisible(False)
        self.weight_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        weight_box.addWidget(self.weight_table, 1)
        outer.addWidget(weight_card, 1)

        footer = QHBoxLayout()
        self.status = QLabel("")
        self.status.setObjectName("StatusLine")
        footer.addWidget(self.status, 1)
        reload_button = QPushButton("放弃修改")
        reload_button.clicked.connect(self._load_current)
        footer.addWidget(reload_button)
        save_button = QPushButton("保存")
        save_button.setObjectName("Primary")
        save_button.clicked.connect(self._save)
        footer.addWidget(save_button)
        outer.addLayout(footer)

    # ---------------------------------------------------------------- 读写

    def on_show(self) -> None:
        self._reload_combo()

    def _reload_combo(self) -> None:
        current = self.exercise_combo.currentData()
        self.exercise_combo.blockSignals(True)
        self.exercise_combo.clear()
        for display, path in self.ctx.exercise_configs():
            self.exercise_combo.addItem(display, path)
        index = self.exercise_combo.findData(current) if current else -1
        self.exercise_combo.setCurrentIndex(index if index >= 0 else 0)
        self.exercise_combo.blockSignals(False)
        self._load_current()

    def _load_current(self) -> None:
        path = self.exercise_combo.currentData()
        if not path or not os.path.isfile(path):
            self.status.setText("没有可读取的配置文件")
            return
        try:
            with open(path, encoding="utf-8") as handle:
                self.data = json.load(handle)
        except Exception as exc:
            self.status.setText(f"读取失败：{type(exc).__name__}: {exc}")
            return
        self.config_path = path

        counter = self.data.get("counter", {}) or {}
        for key, _label in COUNTER_FIELDS:
            spin = self.spins[key]
            value = counter.get(key)
            spin.setValue(float(value) if isinstance(value, (int, float)) else 0.0)

        primary = str(self.data.get("primary_angle", ""))
        angle_zh = {"knee": "膝角", "elbow": "肘角", "hip": "髋角", "ankle": "踝角"}
        self.main_angle.setText(f"主测关节角：{angle_zh.get(primary, primary)}")

        quality = self.data.get("quality", {}) or {}
        weights = quality.get("weights", {}) or {}
        metrics = quality.get("metrics", {}) or {}
        names = list(weights.keys()) or list(metrics.keys())
        self.weight_table.setRowCount(len(names))
        for row_index, name in enumerate(names):
            label = str((metrics.get(name) or {}).get("label_zh", name))
            name_item = QTableWidgetItem(f"{label}（{name}）")
            name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
            self.weight_table.setItem(row_index, 0, name_item)
            value = weights.get(name, (metrics.get(name) or {}).get("weight", 0.0))
            self.weight_table.setItem(row_index, 1, QTableWidgetItem(f"{float(value):.2f}"))
        self.status.setText(f"已读取 {os.path.basename(path)}")

    def _save(self) -> None:
        if not self.config_path:
            return
        try:
            counter = self.data.setdefault("counter", {})
            for key, _label in COUNTER_FIELDS:
                if key in counter or self.spins[key].value() > 0:
                    counter[key] = round(float(self.spins[key].value()), 4)

            quality = self.data.setdefault("quality", {})
            weights = quality.setdefault("weights", {})
            for row_index in range(self.weight_table.rowCount()):
                name_item = self.weight_table.item(row_index, 0)
                value_item = self.weight_table.item(row_index, 1)
                if not name_item or not value_item:
                    continue
                name = name_item.text().split("（")[-1].rstrip("）")
                try:
                    weights[name] = round(float(value_item.text()), 4)
                except ValueError:
                    QMessageBox.warning(self, "权重格式不对",
                                        f"「{name_item.text()}」的权重不是数字，已跳过。")

            with open(self.config_path, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
        except Exception as exc:
            QMessageBox.critical(self, "保存失败", f"{type(exc).__name__}: {exc}")
            return
        self.status.setText(f"已保存 {os.path.basename(self.config_path)}")
