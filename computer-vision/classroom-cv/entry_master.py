"""打包入口：等价于 ``python -m master.app``。

PyInstaller 不支持 ``-m 模块`` 的写法，因此用这个壳脚本静态导入，
让打包器能顺着 import 找到 master 与 common 下的全部模块。
"""

from master.app import main

if __name__ == "__main__":
    main()
