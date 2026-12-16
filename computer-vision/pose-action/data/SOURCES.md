# 外部素材与数据集来源说明

本文件记录项目中所有非自采素材的来源、规格与许可状态。正式实验以自行采集的数据为准，外部素材仅用于开发期联调与算法验证。

## 一、样本视频（`data/raw/`）

| 文件 | 规格 | 来源 | 许可 |
|---|---|---|---|
| `lilwhich-MPFIT-squat-pub-01.mp4` | 1080×1920 竖屏，25.00 fps，280 帧，11.2 s | GitHub `MichistaLin/mediapipe-Fitness-counter`（133★），路径 `code/video-sample/squat-sample.mp4` | 仓库**无 LICENSE 文件**，来源与许可需在报告中注明 |
| `lilwhich-MPFIT-pullup-pub-01.mp4` | 1080×1920 竖屏，29.92 fps，788 帧，26.3 s | 同上，`pullup-sample.mp4` | 同上 |
| `lilwhich-MPFIT-pushup-pub-01.mp4` | 1280×720 横屏，25.00 fps，444 帧，17.8 s | 同上，`pushup-sample.mp4` | 同上 |

实测结论：三个视频均可被 OpenCV 4.11 逐帧完整读出，元数据帧数与实读帧数一致。

## 二、公开姿态特征数据集（`data/public_sets/`）

来源同上，路径 `code/fitness_poses_csvs_out/`。每行 100 列：第 1 列为样本图片文件名，其余 99 列为一个 33 点姿态的 x,y,z 坐标。

| 文件 | 样本数 | 列数 |
|---|---|---|
| `squat_down.csv` | 225 | 100 |
| `squat_up.csv` | 191 | 100 |
| `push_up.csv` | 201 | 100 |
| `push_down.csv` | 195 | 100 |
| `pull_up.csv` | 25 | 100 |
| `pull_down.csv` | 25 | 100 |

用途：可作为「深蹲 / 俯卧撑」姿态阶段分类器的起步训练集（深蹲 416 例、俯卧撑 396 例），用于传统机器学习对比实验；引体两类的样本各仅 25 例，只够做演示，不足以支撑定量结论。

### 2.2 Kaggle Physical Exercise Recognition（`data/public_sets/exercise_recognition/`）

来源：Kaggle 数据集 `muhannadtuameh/exercise-recognition`，许可 **CC BY-NC-SA 4.0**（署名 · 非商业性使用 · 相同方式共享）。原始数据取自 Countix 数据集中的约 500 段运动视频，每段人工抽取终末姿态帧，再用 MediaPipe Pose 提取 33 点关键点。

| 文件 | 内容 | 行 × 列 |
|---|---|---|
| `landmarks.csv` | 33 点原始坐标 | 1372 × 100（`pose_id` + x,y,z × 33） |
| `angles.csv` | 7 个关节角 | 1372 × 8 |
| `3d_distances.csv` | 成对关节的 3D 距离 | 1372 × 17 |
| `xyz_distances.csv` | 成对关节距离的分轴分量 | 1372 × 49 |
| `labels.csv` | 类别标签 | 1372 × 2 |

类别 10 个，为 5 种动作 × 上下两个终末姿态：动作含俯卧撑、引体向上、仰卧起坐、开合跳、深蹲。

注意事项：非商业性使用条款对课程作业无碍，但报告中须写明许可。坐标空间为世界坐标（米制、原点在人体），与另两个来源不兼容，见 `docs/机器学习实验报告.md` 第二节。

### 2.3 vinvinz 数据集（`data/public_sets/vinvinz/`）

来源：GitHub `vinvinz/Machine-Learning-Exercise-Counting-Classification`（3★），**无 LICENSE 文件**。

| 文件 | 样本数 | 列数 | 说明 |
|---|---|---|---|
| `newdataset.csv` | 627 | 67 | `label` + 33 点 × (x, y) |
| `test_dataset.csv` | 565 | 67 | 同上，原作者划分的测试集 |

标签为数字 1~9，含义取自该仓库 README：1=仰卧起坐下、2=仰卧起坐上、3=俯卧撑下、4=俯卧撑上、5=平板支撑、6=深蹲上、7=深蹲下、8=开合跳上、9=开合跳下。

## 三、多动作训练视频（`data/raw_multi/`）

来源同上（vinvinz 仓库），路径 `training_videos/`。该目录原有 118 个视频共 1135 MB，本项目按用途选取子集。

| 目录 | 个数 | 大小 | 用途 |
|---|---|---|---|
| `squat/` | 12 | 258.1 MB | 跨人、跨机位的深蹲计数泛化实验 |
| `pushup/` | 60 | 154.7 MB | 非目标动作的误报对照 |
| `plank/` `jumpjack/` `situp/` | 各 3 | 37.3 MB | 干扰动作，验证膝角规则不误触发 |

全部 81 个视频已实测可读：合计 24440 帧、14.8 分钟；分辨率以 1920×1080 为主（62 个），另有 1088×614 一个、640×360 五个。

拍摄条件差异显著（横屏为主、24 fps 或 29.97 fps、单人固定机位），与 `data/raw/` 的竖屏素材形成对照，正可用于检验算法的跨画幅稳定性。

## 四、使用与合规约定

1. 上述素材与数据集**仅用于开发期联调、算法验证与教学研究**，不得作为自行采集的数据呈现。
2. 课程报告中引用时，须写明来源仓库与文件路径。
3. 上游仓库未声明许可，因此**不直接复制其代码**；仅借鉴算法思路，本项目代码自行实现。
4. 其核心三件套（姿态嵌入、分类结果平滑、双阈值计数）源自 MediaPipe 官方姿态分类示例（Apache-2.0），若在报告中描述算法来源，应以 Google MediaPipe 官方示例为准。
5. 正式的精度与计数误差实验，须以自行拍摄的视频与自行标注的数据为主体。
