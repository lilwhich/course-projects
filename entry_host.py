"""RPS-Host.exe 的入口：固定以主机身份启动，直接开界面。"""

import sys

from main import launch

if __name__ == "__main__":
    sys.exit(launch("host"))
