"""健身动作识别 — 源码包。

模块划分（一文件一职责）：
    config           参数加载，阈值与关键点索引外置到 configs/*.json
    video_source     视频源抽象层，摄像头与视频文件对上层等价
    pose_estimator   姿态估计封装，对外只暴露 (33,4) numpy 关键点数组
    skeleton         33 点骨架拓扑与绘制
    landmarks_io     关键点序列的 CSV 落盘与回读
    pipeline         串起 源 → 估计 → 可视化 的处理管线
"""

__version__ = "0.2.0"
