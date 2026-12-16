"""桌面界面自检：不用人工点击，构造主窗口并检查各页面是否就绪。

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\check_gui.py

退出码：0 通过；1 构造失败；2 未安装 PySide6。
"""

from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
sys.path.insert(0, os.path.join(ROOT, "tools"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("GLOG_minloglevel", "2")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

EXPECTED_PAGES = ["单段分析", "实时分析", "批量处理", "素材管理", "参数配置", "历史记录"]


def main() -> int:
    try:
        from PySide6.QtWidgets import QApplication
    except ImportError as exc:  # pragma: no cover - 环境缺失时的提示
        print(f"未安装 PySide6：{exc}")
        print(r"安装： .venv\Scripts\python.exe -m pip install PySide6==6.8.0")
        return 2

    import PySide6

    print(f"PySide6 {PySide6.__version__}")
    from gui.main_window import MainWindow

    app = QApplication.instance() or QApplication([])
    try:
        window = MainWindow(ROOT)
    except Exception as exc:
        print(f"主窗口构造失败：{type(exc).__name__}: {exc}")
        return 1

    pages = [window.stack.widget(i).accessibleName() for i in range(window.stack.count())]
    print(f"主窗口构造成功，共 {len(pages)} 页")
    for index, name in enumerate(pages):
        mark = "OK" if name in EXPECTED_PAGES else "??"
        print(f"  [{index}] {name}  {mark}")

    missing = [name for name in EXPECTED_PAGES if name not in pages]
    if missing:
        print("缺少页面：" + "、".join(missing))
        return 1

    analyse = window.stack.widget(0)
    print(f"动作下拉项：{analyse.exercise_combo.count()} 个")
    print(f"记录库：{window.ctx.store.path}")

    materials = window.materials_page
    runnable = sum(1 for row in materials.rows if row["config"])
    print(f"素材清单：{len(materials.rows)} 个视频，可直接分析 {runnable} 个")
    print(f"素材页分析入口：{'可用' if hasattr(materials, 'analyse_requested') else '缺失'}")
    if not materials.rows:
        print("素材清单为空，检查扫描目录")
        return 1
    if not hasattr(materials, "analyse_requested"):
        print("素材页缺少分析入口信号")
        return 1

    print("自检通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
