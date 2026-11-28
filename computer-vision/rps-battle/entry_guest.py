"""RPS-Guest.exe 的入口：先弹地址输入框，填完直接进对战。"""

import sys

from main import launch

if __name__ == "__main__":
    sys.exit(launch("guest"))
