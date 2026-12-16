"""程序入口：启动桌面界面。

用法（项目根目录）：
    .venv\\Scripts\\python.exe app.py

界面与命令行脚本共用 src/analysis.py 的同一条分析链路，两者结果一致。
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)

os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")


def main() -> int:
    from PySide6.QtWidgets import QApplication

    from gui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("健身动作识别与质量分析")
    app.setApplicationDisplayName("健身动作识别与质量分析")
    window = MainWindow(ROOT)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
