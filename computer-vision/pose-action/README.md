# 健身动作识别与质量分析

基于 MediaPipe Pose 的本地健身动作识别软件。支持**深蹲、俯卧撑、引体向上**三个动作的动作计数、质量评分与可视化：可选摄像头或视频文件做实时分析，也可对录制好的视频做完整离线分析。

## 获取与安装

仓库不包含 `.venv`。克隆后先创建 Python 3.12 虚拟环境并安装依赖（Windows，在项目根目录执行）：

```bat
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

依赖清单见 `requirements.txt`（MediaPipe 0.10.21、NumPy 1.26.4、OpenCV 4.11、PySide6 6.8.0、scikit-learn 1.9.1 等）。
动作分类模型权重 `data/models/exercise_knn.pkl` 与公开姿态特征数据集 `data/public_sets/` 已随仓库提供，无需额外下载模型。

## 启动

**双击项目根目录下的 `双击这里启动程序.bat`。**

首次双击会自动检查运行环境与界面依赖，缺失时给出提示。界面启动后该窗口自动关闭。
需要查看控制台报错时，可改用 `启动界面.bat`。

命令行方式（在项目根目录执行）：

```
.venv\Scripts\python.exe app.py
```

## 功能与页面

- **单段分析**：对视频做离线关键点提取、动作计数、质量评分与逐次记录。
- **实时分析**：左右双视图（左侧原始画面、右侧深色纯骨架），同帧同步；信息条外置显示动作、次数、状态、角度与置信度。
- **批量处理 / 素材管理 / 参数配置 / 历史记录**：批量分析、素材库浏览与配置、动作阈值配置、历史结果查询（SQLite）。

实时分析说明：

- 来源可选摄像头、视频文件、手机摄像头网络流（网络流为实验功能，需可访问的 MJPEG/RTSP 地址；本地未完成端到端验证）。
- 运行中的分数为**在线估计**：平滑只用了已到达的帧，且末尾动作尚未完成，数字会随动作进行变化。
- 点「停止」后用缓存的关键点走离线链路复算，最终结果与「单段分析」页一致。
- 勾「录像」会把带骨架与计数的画面存到 `data/processed/gui/live-时间戳.mp4`。
- 摄像头打不开时把来源切到「视频文件」即可，其余功能不受影响。

实测 640×480、`model_complexity=1` 下单帧 21~22 ms，加读帧约 32 fps。

## 目录

| 路径 | 内容 |
|---|---|
| `双击这里启动程序.bat` | 界面启动入口（无控制台窗口） |
| `启动界面.bat` | 带控制台的排障启动入口 |
| `app.py` | 程序入口（PySide6 桌面界面） |
| `src/` | 分析源码：关键点与特征、角度计算、计数、质量评分、自适应阈值、实时分析、批量处理、存储 |
| `src/gui/` | 桌面界面六页：单段分析、实时分析、批量处理、素材管理、参数配置、历史记录 |
| `源代码/` | **带讲解注释的代码副本**，12 个核心文件，供逐行阅读与答辩准备。正式运行仍用 `src/` |
| `configs/` | 动作配置：`squat.json`、`pushup.json`、`pullup.json` |
| `tools/` | 验证、报告与图表生成脚本 |
| `data/` | `README.md`、`SOURCES.md`、模型权重 `models/exercise_knn.pkl`、公开姿态数据集 `public_sets/` |
| `docs/` | 项目文档、课程报告、原理说明、配图（`docs/figures/`）与 Word 文档 |
| `demo_assets/` | **公开许可演示素材库**（7 类 18 条，Pexels / Coverr，不依赖个人素材）；说明见 `demo_assets/README.md` |
| `PROJECT_NOTES.md` | 开发与实验记录（含参数标定、验证数据与踩坑记录） |

仓库**不包含**用户个人自采视频、`data/raw/`、`data/raw_multi/`、`data/processed/` 与 `data/records.db`；这些路径已由 `.gitignore` 排除，演示与验证直接使用 `demo_assets/` 的公开素材。文档中部分原理配图来自开发期自采素材；如需完全使用公开素材重生成，请使用 `demo_assets/` 替换素材后重跑 `tools/make_principle_figures.py`。

## 演示素材库（demo_assets/）

不依赖任何个人视频或摄像头：`demo_assets/` 内置 18 条来自 Pexels / Coverr 免费许可的公开视频，覆盖
`squat/`、`pushup/`、`crunch/`、`lunge/`、`idle/`、`other/`、`no_person/` 七类（每类 2~3 条），
可直接用于单段分析、批量分析、实时分析（选「视频文件」）与界面演示。

- 来源、作者与授权核实：`demo_assets/ASSET_SOURCES.md`（含未纳入候选与原因）
- 逐条实测结果与答辩推荐清单：`demo_assets/VALIDATION_REPORT.md`
- 使用说明：`demo_assets/README.md`

```bat
.venv\Scripts\python.exe tools\check_demo_assets.py      # 复跑 18 条全链路验证（约 3 分钟）
.venv\Scripts\python.exe tools\make_demo_asset_docs.py    # 重新生成素材库文档
```

注意：负样本（crunch / lunge / idle / other）与空镜演示请用**固定阈值**；素材库只用于演示与初步检查，
不能据此宣称模型泛化能力，也不能直接当训练集使用。

## 环境

- Python 3.12（`mediapipe 0.10.21` 无 3.13 轮子）
- 虚拟环境 `.venv`，依赖见 `requirements.txt`
- 界面依赖 `PySide6 6.8.0`，启动器会在缺失时提示安装

## 验证

```bat
.venv\Scripts\python.exe tools\check_gui.py
```

检查界面能否构造、页面是否齐全。

```bat
.venv\Scripts\python.exe tools\verify_self_counts.py
```

核对自采三段视频的算法计数与人工真值；该脚本依赖本地自采素材，公开仓库未包含视频文件，需自备素材后才能复跑。
