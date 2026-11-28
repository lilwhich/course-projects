# 变更记录

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-11-28

首个入库版本。

### 新增

- 主从分布式架构：从机 edge 在 8767 端口打开摄像头、做检测跟踪与投票，主机 master 在 8765 端口汇总。
- UDP 8766 广播发现：从机上电后自动找到主机并注册，不需要手填主机 IP。
- 人脸检测与识别只用 OpenCV 自带的 YuNet + SFace，不引入 insightface / dlib，免去 Windows 上的 MSVC 编译链。
- 缺 YuNet 模型时自动降级到 OpenCV Haar 级联，能跑通但精度低一档。
- SQLite 事件账本：记录每次进出事件，据此计算在室名单与停留时长。
- Web 统计看板：双画面实时预览（MJPEG 推流）、在室名单、停留时长、CSV 导出。
- 身份库可自建；不建时所有人计为「陌生人」，只统计人数、不区分身份。
- Windows 批处理入口：`setup_edge.bat`、`run_all.bat`、`run_master.bat`、`run_camera.bat`、`run_probe.bat`。
- 自检脚本：`selftest.py`、`selftest_cam.py`、`test_both.py`、`check_env.bat`。

### 已知限制

- 无活体检测：2D 特征比对，照片对着镜头理论上能骗过。只适合「统计在室人数」这类低风险场景，不能用于门禁。
- 遮挡会断轨：跟踪依赖帧间位置连续性，被桌椅或路过的人挡住后轨迹断开，表现为一次多余的进出。
- 陌生人无法跨机位关联：不知道身份就无法判断「入口进去的」与「出口出来的」是否同一人，只能按先进先出配对。
- 明文 HTTP：局域网内通信不加密，只适合可信内网。
- 仅在 Windows 上验证：批处理脚本与摄像头打开方式都是 Windows 路径，Linux 需自行修改。
- 光照敏感：逆光、侧光下人脸特征会漂移，识别率下降；代码中未做光照归一化。

### 隐私

仓库不包含任何人脸图片、姓名、人脸特征库或运行截图。`data/` 与 `models/` 均在 `.gitignore` 中，身份库需使用者自行建立。
