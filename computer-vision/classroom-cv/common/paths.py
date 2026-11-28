"""路径解析：区分「项目根目录」与「打包后的可执行文件所在目录」。

源码运行时两者相同；打包成单文件 exe 后不同：

- 模型等只读资源被 PyInstaller 解包到临时目录（``sys._MEIPASS``），
  程序退出即删除，只能读、不能存。
- SQLite 账本、身份库、发现缓存必须落在 exe 旁边，否则每次重启都丢数据。

因此这里给出两个常量：

- ``BUNDLE``：只读资源根（模型），打包后指向临时解包目录。
- ``APP_ROOT``：可写数据根，打包后指向 exe 所在目录。

其余模块一律从本文件取路径，不再各自用 ``__file__`` 推算。
"""

import sys
from pathlib import Path

if getattr(sys, "frozen", False):          # PyInstaller 单文件运行
    BUNDLE = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    APP_ROOT = Path(sys.executable).resolve().parent
else:                                       # 源码运行
    BUNDLE = Path(__file__).resolve().parent.parent
    APP_ROOT = BUNDLE

MODEL_DIR = BUNDLE / "models"
DATA_DIR = APP_ROOT / "data"

DATA_DIR.mkdir(parents=True, exist_ok=True)
