# 课程项目合集

大学在读期间课程实践与实验项目的代码、结果图归档。

本仓库按学科分目录，每个项目自带 README、依赖清单和结果图。

## 项目索引

| 学科 | 项目 | 关键技术 | 目录 |
|---|---|---|---|
| 计算机视觉 / 视觉识别 | 多张图片合成全景图 | Python · OpenCV · SIFT · RANSAC · 柱面投影 · 接缝搜索 | [`computer-vision/panorama-stitching`](computer-vision/panorama-stitching) |
| 计算机视觉 / 人脸识别 | 教室在室人数统计（主从分布式） | Python · OpenCV · YuNet · SFace · FastAPI · SQLite · UDP 发现 | [`computer-vision/classroom-cv`](computer-vision/classroom-cv) |
| 计算机视觉 / 动作识别 | MediaPipe 健身动作识别与质量分析（深蹲 / 俯卧撑 / 引体向上） | Python · MediaPipe Pose · PySide6 · 阈值状态机 · 时序评分 | [`computer-vision/pose-action`](computer-vision/pose-action) |
| 计算机视觉 / 手势识别 | 石头剪刀布双人实时对战（局域网双机） | Python · MediaPipe · OpenCV · aiohttp WebSocket · PyInstaller | [`computer-vision/rps-battle`](computer-vision/rps-battle) |
| 语音识别 / 语音处理 | 录音转文字（离线字幕生成） | Python · faster-whisper · PyAV · VAD · ModelScope · SRT | [`speech-processing/audio-transcription`](speech-processing/audio-transcription) |

## 发布产物

可执行文件体积超过 GitHub 单文件上限，不入库，全部挂在 Releases：

| 项目 | 产物 | 体积 | 下载 |
|---|---|---|---|
| panorama-stitching | `PanoStitch.exe` | 59 MB | [v1.0.0](https://github.com/lilwhich/course-projects/releases/tag/panorama-stitching-v1.0.0) |
| classroom-cv | `ClassroomMaster.exe`、`ClassroomEdge.exe` | 各 98 MB | [v1.0.0](https://github.com/lilwhich/course-projects/releases/tag/classroom-cv-v1.0.0) |
| rps-battle | `RPS-Host.exe`、`RPS-Guest.exe` | 各 167 MB | [v1.0.0](https://github.com/lilwhich/course-projects/releases/tag/rps-battle-v1.0.0) |
| audio-transcription | `AudioTranscribe.exe` | 97 MB | [v1.0.0](https://github.com/lilwhich/course-projects/releases/tag/audio-transcription-v1.0.0) |

`pose-action` 基于 MediaPipe Pose 与 PySide6，需按 README 建立 Python 3.12 虚拟环境运行，未提供单文件 exe。动作分类模型权重（`data/models/exercise_knn.pkl`）与公开演示素材库（`demo_assets/`）已随仓库提供，个人自采视频、原始素材与处理缓存不入库，详见项目 README。

## 目录规范

```
<学科目录>/
└── <项目名>/
    ├── README.md          项目说明：背景、原理、用法、局限
    ├── requirements.txt   依赖
    ├── 源码               *.py，或按模块分包（如 common/ · edge/ · master/）
    └── assets/            结果图与中间产物（可选）
        ├── source/        输入素材
        ├── result/        最终结果 + 数值报告
        └── process/       中间过程图
```

体积大的第三方模型、运行时数据、原始素材原则上不进版本库，由各项目自己的 `.gitignore` 排除，README 里写下载或生成方式；随项目演示必需的公开授权素材由各项目 README 说明来源与许可。

## 环境约定

各项目独立建虚拟环境，互不干扰：

```bash
python -m venv .venv
.venv\Scripts\activate        # Windows
pip install -r requirements.txt
```

## 新增项目

```bash
# 1. 生成骨架（目录 + README + .gitignore + requirements.txt）
python _template/new_project.py --subject computer-vision --name my-demo --title "项目标题"

# 2. 放源码、填 README

# 3. 提交前检查
python scripts/check_repo.py --staged
```

检查脚本的检查项：个人敏感词（真实姓名等，按本地词表比对）、内网 IP、本机绝对路径、邮箱、手机号、班级编号、私有密钥、超过 5 MB 的文件、缺 README 或缺依赖清单。完整流程见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可

代码采用 [MIT 许可](LICENSE)。

第三方内容不适用本仓库的 MIT 条款：`computer-vision/classroom-cv` 的人脸模型来自 [OpenCV Zoo](https://github.com/opencv/opencv_zoo)，`speech-processing/audio-transcription` 使用的 faster-whisper 及其 Whisper 权重版权归各自作者，遵循其原始许可；`computer-vision/pose-action` 使用的 MediaPipe 遵循 Apache-2.0，演示视频来自 Pexels / Coverr，授权与作者信息见该项目 `demo_assets/ASSET_SOURCES.md`。

---

<sub>素材与结果图为降采样或裁切后的版本，原始高分辨率素材与第三方模型未入库（体积原因）。</sub>
