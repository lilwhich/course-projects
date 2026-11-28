"""打包入口：等价于 ``python -m edge.camera_server --role out``。

用法：``ClassroomEdge.exe --role out``（参数由 camera_server.main() 自己解析）。
"""

from edge.camera_server import main

if __name__ == "__main__":
    main()
