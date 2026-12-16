"""主窗口：左侧导航 + 右侧页面栈。"""

from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup, QHBoxLayout, QLabel, QMainWindow, QPushButton,
    QSizePolicy, QStackedWidget, QVBoxLayout, QWidget,
)

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

import gui.theme as theme  # noqa: E402
import store as store_module  # noqa: E402
from gui.page_analyse import AnalysePage  # noqa: E402
from gui.page_batch import BatchPage  # noqa: E402
from gui.page_config import ConfigPage  # noqa: E402
from gui.page_history import HistoryPage  # noqa: E402
from gui.page_live import LivePage  # noqa: E402
from gui.page_materials import MaterialsPage  # noqa: E402


class AppContext:
    """界面各页共用的一份运行环境。"""

    def __init__(self, root: str) -> None:
        self.root = root
        self.configs_dir = os.path.join(root, "configs")
        self.out_dir = os.path.join(root, "data", "processed", "gui")
        os.makedirs(self.out_dir, exist_ok=True)
        self.pose_config_path = os.path.join(self.configs_dir, "pose.json")
        self._pose_config: dict | None = None
        self.store = store_module.Store(os.path.join(root, "data", "records.db"))

    def pose_config(self) -> dict:
        """姿态参数，首次使用时才读盘，避免启动即加载模型配置。"""
        if self._pose_config is None:
            import config as config_module
            self._pose_config = config_module.load_json(self.pose_config_path)
        return self._pose_config

    def default_config_path(self) -> str:
        """默认选中的动作：深蹲（本项目的首个动作）；缺位时取第一个可用配置。"""
        preferred = os.path.join(self.configs_dir, "squat.json")
        if os.path.isfile(preferred):
            return preferred
        items = self.exercise_configs()
        return items[0][1] if items else ""

    def exercise_configs(self) -> list[tuple[str, str]]:
        """返回 [(显示名, 配置文件路径)]，跳过非动作配置。"""
        import json
        items: list[tuple[str, str]] = []
        for name in sorted(os.listdir(self.configs_dir)):
            if not name.endswith(".json"):
                continue
            if name in ("pose.json", "report_manifest.json"):
                continue
            path = os.path.join(self.configs_dir, name)
            try:
                with open(path, encoding="utf-8") as handle:
                    data = json.load(handle)
            except Exception:
                continue
            if "counter" not in data:
                continue
            items.append((str(data.get("display_name") or data.get("exercise") or name),
                          path))
        return items


class MainWindow(QMainWindow):
    """主窗口。"""

    def __init__(self, root: str) -> None:
        super().__init__()
        self.ctx = AppContext(root)
        self.setWindowTitle("健身动作识别与质量分析")
        self.resize(1180, 760)
        self.setMinimumSize(980, 640)
        self.setStyleSheet(theme.stylesheet())

        central = QWidget()
        layout = QHBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._build_nav())

        self.stack = QStackedWidget()
        self.stack.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout.addWidget(self.stack, 1)

        self.analyse_page = AnalysePage(self.ctx)
        self._add_page(self.analyse_page, "单段分析")

        self.live_page = LivePage(self.ctx)
        self._add_page(self.live_page, "实时分析")

        self._add_page(BatchPage(self.ctx), "批量处理")

        self.materials_page = MaterialsPage(self.ctx)
        self.materials_page.analyse_requested.connect(self._analyse_from_materials)
        self._add_page(self.materials_page, "素材管理")

        self._add_page(ConfigPage(self.ctx), "参数配置")
        self._add_page(HistoryPage(self.ctx), "历史记录")

        self.setCentralWidget(central)
        self._nav_buttons[0].setChecked(True)
        self.stack.setCurrentIndex(0)

    # ---------- 左侧导航 ----------

    def _build_nav(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("NavBar")
        bar.setFixedWidth(190)
        box = QVBoxLayout(bar)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)

        title = QLabel("健身动作识别")
        title.setObjectName("NavTitle")
        box.addWidget(title)
        subtitle = QLabel("MediaPipe · 本地运行")
        subtitle.setObjectName("NavSubtitle")
        box.addWidget(subtitle)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: list[QPushButton] = []
        for index, label in enumerate(["单段分析", "实时分析", "批量处理", "素材管理",
                                        "参数配置", "历史记录"]):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, i=index: self._goto(i))
            box.addWidget(button)
            self._nav_group.addButton(button, index)
            self._nav_buttons.append(button)

        box.addStretch(1)
        version = QLabel("离线运行 · 不联网")
        version.setObjectName("NavSubtitle")
        box.addWidget(version)
        return bar

    def _add_page(self, widget: QWidget, label: str) -> None:
        widget.setAccessibleName(label)
        self.stack.addWidget(widget)

    def _goto(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self._nav_buttons[index].setChecked(True)
        page = self.stack.widget(index)
        # 切到页面时刷新它关心的数据（素材列表、历史记录等）
        if hasattr(page, "on_show"):
            page.on_show()

    def _analyse_from_materials(self, path: str, config_path: str, auto_start: bool) -> None:
        """素材管理页发起分析：切到单段分析页，填好路径与动作。"""
        self._goto(0)
        self.analyse_page.load_video(path, config_path or None, auto_start)
