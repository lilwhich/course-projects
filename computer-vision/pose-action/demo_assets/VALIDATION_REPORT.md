# 演示素材库验证报告（VALIDATION_REPORT.md）

> 生成时间：2026-12-16 11:23:27（由 `tools/check_demo_assets.py` 实测、`tools/make_demo_asset_docs.py` 排版）。
> 被测对象：`demo_assets/` 内 **18 条转码后的库内文件**。数据源：`demo_assets/validation.json`、`validation.csv`。

## 1. 结论摘要

- **解码**：18/18 条全部可正常打开并解码；解码帧数与容器标称完全一致（逐条 `decoded == reported_frames`）。
- **人体检出与骨架**：15 条含人物的素材检出率 99.4%~100.0%，可绘制骨架帧占比（至少 1 条可见骨线）99.4%~100.0%；骨架均可由 MediaPipe 真实关键点绘制。
- **正样本（深蹲 3 条、俯卧撑 3 条）**：固定阈值计数分别为深蹲 3 / 3 / 4 次、俯卧撑 7 / 17 / 5 次；三套配置的固定/自适应结果、分段与评分见表 3、表 4。
- **负样本（crunch / lunge / idle / other 共 9 条）**：固定阈值下 8 条三套配置全部 0 次，1 条存在跨配置误计（lunge_02_woman_park_side.mp4）。**自适应阈值在负样本上误计明显**，见第 5 节。
- **无人体空镜（3 条）**：2 条做到检出率 0.0% 且固定/自适应计数全 0；`empty_01` 在 5/208 帧出现 MediaPipe 骨架幻觉（2.4%），自适应下俯卧撑/引体各误计 1 次。
- **自动判定**：pass 10 / warn 8 / fail 0。判定规则是工程自检规则（见第 2 节），**不是识别准确率或人工点数真值评估**；本报告不计算 MAE，也不把少量公开素材的结果宣称为模型泛化能力。

## 2. 验证方法与判定口径

复跑命令（项目根目录）：`.venv\Scripts\python.exe tools\check_demo_assets.py`（约 3 分钟，CPU）。

- **链路**：`analysis.landmarks_from_video(path, pose_config)` 逐帧跑 MediaPipe Pose（`configs/pose.json`，与界面单段分析/实时分析停表复算同源），再对每条素材分别用 `configs/squat.json`、`configs/pushup.json`、`configs/pullup.json` 调用 `analysis.analyse()`，得到角度、平滑、双阈值计数、分段与评分。

- **骨架可绘制性**：按 `src/skeleton.py` 的 `POSE_CONNECTIONS`，每帧统计两端可见度 ≥ 0.5 且坐标有限、可绘制的骨线数；`skeleton_frame_rate_pct` 为至少有 1 条可见骨线的帧占比。

- **口径**：`fixed` = 固定阈值；`adaptive` = 自适应阈值。计数取 `HysteresisCounter.count`，分段取 `report.count`，`valid_reps` 为分数非空（未判不可测）的次数，均分为有效次总分均值。

- **动作期望**：本项目目前没有自动动作分类器，只有三套手动选择的动作配置。因此：`squat/` 用深蹲配置测正样本，`pushup/` 用俯卧撑配置；`crunch/lunge/idle/other` 为“非支持动作/静止”负样本，期望三套配置都尽量不计次；`no_person/` 期望 0 检出、0 计数。

- **状态判定**：`pass` = 解码正常，人物类检出率与骨架帧占比 ≥ 90% 且（正样本主配置固定阈值计数 > 0；负样本固定阈值三配置计数全 0；空镜无计数且误检 ≤ 5%）；`warn` = 主流程可用但存在误计/误检/评分异常等待注意项；`fail` = 解码/检出/正样本计数失败。

## 3. 逐条结果总表

| 类别 | 文件（库内） | 规格 / 时长 | 解码/标称帧 | 检出率 | 骨架帧占比 | 固定阈值 深蹲/俯卧撑/引体 | 自适应 深蹲/俯卧撑/引体 | 判定 | 自动提示的问题 |
|---|---|---|---|---|---|---|---|---|---|
| squat | `squat/squat_01_woman_outdoor_side.mp4` | 720x1280 / 16.33 s | 491/491 | 100.0% | 100.0% | 3 / 0 / 0 | 3 / 3 / 3 | 通过 | — |
| squat | `squat/squat_02_woman_gym_medicine_ball_side.mp4` | 676x1280 / 15.12 s | 379/379 | 100.0% | 100.0% | 3 / 0 / 0 | 3 / 0 / 0 | 通过 | — |
| squat | `squat/squat_03_woman_gym_mask_ball_side.mp4` | 1280x676 / 20.57 s | 618/618 | 100.0% | 100.0% | 4 / 4 / 4 | 4 / 4 / 4 | 通过 | — |
| pushup | `pushup/pushup_01_man_beach_side.mp4` | 1280x720 / 7.38 s | 178/178 | 100.0% | 100.0% | 0 / 7 / 6 | 0 / 7 / 6 | 通过 | — |
| pushup | `pushup/pushup_02_man_gym_incline_side.mp4` | 1280x720 / 31.80 s | 796/796 | 99.4% | 99.4% | 0 / 17 / 9 | 1 / 17 / 16 | 通过 | — |
| pushup | `pushup/pushup_03_man_outdoor_frontish.mp4` | 1280x720 / 17.29 s | 416/416 | 100.0% | 100.0% | 0 / 5 / 5 | 0 / 5 / 5 | 通过 | — |
| crunch | `crunch/crunch_01_woman_outdoor_mat.mp4` | 1280x720 / 17.12 s | 429/429 | 100.0% | 100.0% | 0 / 0 / 0 | 2 / 2 / 2 | 通过但有注意事项 | 自适应阈值下 squat 配置误计 2 次；自适应阈值下 pushup 配置误计 2 次；自适应阈值下 pullup 配置误计 2 次 |
| crunch | `crunch/crunch_02_woman_outdoor_mat.mp4` | 1280x720 / 19.96 s | 500/500 | 100.0% | 100.0% | 0 / 0 / 0 | 0 / 1 / 1 | 通过但有注意事项 | 自适应阈值下 pushup 配置误计 1 次；自适应阈值下 pullup 配置误计 1 次 |
| lunge | `lunge/lunge_01_woman_outdoor_front.mp4` | 720x1280 / 7.68 s | 193/193 | 100.0% | 100.0% | 0 / 0 / 0 | 2 / 1 / 1 | 通过但有注意事项 | 自适应阈值下 squat 配置误计 2 次；自适应阈值下 pushup 配置误计 1 次；自适应阈值下 pullup 配置误计 1 次 |
| lunge | `lunge/lunge_02_woman_park_side.mp4` | 720x1280 / 9.97 s | 240/240 | 100.0% | 100.0% | 0 / 1 / 1 | 0 / 1 / 1 | 通过但有注意事项 | 固定阈值下 pushup 配置误计 1 次；自适应阈值下 pushup 配置误计 1 次；固定阈值下 pullup 配置误计 1 次；自适应阈值下 pullup 配置误计 1 次 |
| idle | `idle/idle_01_woman_gym_standing.mp4` | 1280x720 / 16.04 s | 402/402 | 100.0% | 100.0% | 0 / 0 / 0 | 0 / 0 / 0 | 通过 | — |
| idle | `idle/idle_02_woman_park_phone.mp4` | 1280x720 / 23.16 s | 580/580 | 100.0% | 100.0% | 0 / 0 / 0 | 0 / 0 / 0 | 通过 | — |
| other | `other/other_01_man_jumping_jacks_outdoor.mp4` | 1280x720 / 19.58 s | 471/471 | 100.0% | 100.0% | 0 / 0 / 0 | 0 / 8 / 8 | 通过但有注意事项 | 自适应阈值下 pushup 配置误计 8 次；自适应阈值下 pullup 配置误计 8 次 |
| other | `other/other_02_man_jumping_jacks_outdoor.mp4` | 1280x720 / 17.46 s | 420/420 | 100.0% | 100.0% | 0 / 0 / 0 | 0 / 6 / 5 | 通过但有注意事项 | 自适应阈值下 pushup 配置误计 6 次；自适应阈值下 pullup 配置误计 5 次 |
| other | `other/other_03_elderly_man_jumping_jacks.mp4` | 720x1280 / 10.37 s | 312/312 | 100.0% | 100.0% | 0 / 0 / 0 | 0 / 10 / 10 | 通过但有注意事项 | 自适应阈值下 pushup 配置误计 10 次；自适应阈值下 pullup 配置误计 10 次 |
| no_person | `no_person/empty_01_gym_bright_vertical.mp4` | 720x1280 / 6.90 s | 208/208 | 2.4% | 2.4% | 0 / 0 / 0 | 0 / 1 / 1 | 通过但有注意事项 | 自适应阈值下 pushup 配置误计 1 次；自适应阈值下 pullup 配置误计 1 次 |
| no_person | `no_person/empty_02_treadmill_row_vertical.mp4` | 720x1280 / 2.87 s | 87/87 | 0.0% | 0.0% | 0 / 0 / 0 | 0 / 0 / 0 | 通过 | — |
| no_person | `no_person/empty_03_basketball_court_outdoor.mp4` | 1280x720 / 19.04 s | 477/477 | 0.0% | 0.0% | 0 / 0 / 0 | 0 / 0 / 0 | 通过 | — |

## 4. 正样本动作明细（深蹲 / 俯卧撑）

| 文件 | 主测动作（测点） | 主测侧 | 固定次数 | 自适应次数 | 分段数 | 有效评分次数 | 均分 | 主测角范围 | 计次时刻（固定） |
|---|---|---|---|---|---|---|---|---|---|
| `squat/squat_01_woman_outdoor_side.mp4` | 深蹲（knee） | left | 3 | 3 | 4 | 4 | 91.4 | 57.4°~174.6° | 4.07s, 9.63s, 15.37s |
| `squat/squat_02_woman_gym_medicine_ball_side.mp4` | 深蹲（knee） | left | 3 | 3 | 3 | 3 | 69.9 | 51.7°~178.7° | 2.64s, 7.16s, 11.60s |
| `squat/squat_03_woman_gym_mask_ball_side.mp4` | 深蹲（knee） | left | 4 | 4 | 5 | 5 | 62.7 | 73.7°~179.9° | 3.60s, 8.73s, 14.43s, 19.93s |
| `pushup/pushup_01_man_beach_side.mp4` | 俯卧撑（elbow） | left | 7 | 7 | 7 | 7 | 58.7 | 76.7°~173.6° | 0.50s, 1.79s, 2.79s, 3.88s, 4.96s, 6.09s, 7.22s |
| `pushup/pushup_02_man_gym_incline_side.mp4` | 俯卧撑（elbow） | right | 17 | 17 | 17 | 16 | 16.9 | 28.0°~166.4° | 0.24s, 2.28s, 4.16s, 6.04s, 7.96s, 9.52s, 10.96s, 12.60s, 14.44s, 16.32s, 18.20s, 20.36s, 22.20s, 24.24s, 26.52s, 28.48s, 30.28s |
| `pushup/pushup_03_man_outdoor_frontish.mp4` | 俯卧撑（elbow） | left | 5 | 5 | 5 | 5 | 86.7 | 53.6°~173.1° | 1.38s, 4.50s, 7.62s, 10.96s, 14.25s |

- 深蹲三段的固定阈值计数为 3 / 3 / 4，最低膝角约 57° / 52° / 74°；`squat_03` 手持球+弹力带使肘部同时弯曲，**同段用俯卧撑/引体配置也会各计 4 次**（自适应亦然）。

- 俯卧撑三段的固定计数为 7 / 17 / 5。`pushup_02` 是手撑长凳的上斜变式，肘角最低 28°、1 次因低于生理下界 35° 判不可测、均分 16.9，**只适合计数演示，不代表标准俯卧撑质量评分**；`pushup_01/03` 的均分 58.7 / 86.7。

- `squat_01`、`squat_03` 的分段数比计数多 1（4 对 3、5 对 4），对应段首/段尾未完整或起手已在途中的动作，未计次；这与项目“段首起手已在途中由停留闸门驳回”的既有设计一致。

- **俯卧撑与引体向上共用肘角三点、阈值接近**：`pushup_01/02/03` 用引体配置固定阈值也会分别计 6 / 9 / 5 次（自适应 6 / 16 / 5 次）；跨动作误计在同一素材上清晰可见，见第 5 节。

## 5. 负样本、空镜与跨配置误计

### 5.1 负样本固定 vs 自适应计数

| 文件 | 动作类型 | 固定阈值 深蹲/俯卧撑/引体 | 自适应 深蹲/俯卧撑/引体 | 检出率 | 判定 |
|---|---|---|---|---|---|
| `crunch/crunch_01_woman_outdoor_mat.mp4` | crunch | 0 / 0 / 0 | 2 / 2 / 2 | 100.0% | 通过但有注意事项 |
| `crunch/crunch_02_woman_outdoor_mat.mp4` | crunch | 0 / 0 / 0 | 0 / 1 / 1 | 100.0% | 通过但有注意事项 |
| `lunge/lunge_01_woman_outdoor_front.mp4` | lunge | 0 / 0 / 0 | 2 / 1 / 1 | 100.0% | 通过但有注意事项 |
| `lunge/lunge_02_woman_park_side.mp4` | lunge | 0 / 1 / 1 | 0 / 1 / 1 | 100.0% | 通过但有注意事项 |
| `idle/idle_01_woman_gym_standing.mp4` | idle | 0 / 0 / 0 | 0 / 0 / 0 | 100.0% | 通过 |
| `idle/idle_02_woman_park_phone.mp4` | idle | 0 / 0 / 0 | 0 / 0 / 0 | 100.0% | 通过 |
| `other/other_01_man_jumping_jacks_outdoor.mp4` | other | 0 / 0 / 0 | 0 / 8 / 8 | 100.0% | 通过但有注意事项 |
| `other/other_02_man_jumping_jacks_outdoor.mp4` | other | 0 / 0 / 0 | 0 / 6 / 5 | 100.0% | 通过但有注意事项 |
| `other/other_03_elderly_man_jumping_jacks.mp4` | other | 0 / 0 / 0 | 0 / 10 / 10 | 100.0% | 通过但有注意事项 |

- **固定阈值下**：9 条负样本中 `idle_01`、`idle_02` 全部 0 次；`crunch_01`、`crunch_02`、`lunge_01`、`other_01/02/03` 三配置全 0；仅 `lunge_02` 在俯卧撑/引体配置各误计 1 次（双臂摆动造成肘角短暂越过阈值）。

- **自适应阈值下**：`crunch_01` 三配置各误计 2 次；`other_01/02/03` 的俯卧撑/引体各误计 8/8、6/5、10/10 次；`lunge_01` 深蹲 2、俯卧撑/引体 1；`lunge_02` 俯卧撑/引体各 1；`crunch_02` 俯卧撑/引体各 1。原因是自适应阈值按“本段活动范围”缩放后，非目标动作的关节起伏也能落进迟滞带——**负样本演示必须关闭自适应阈值**，且自适应只应在正确动作配置下使用。

- `other_03` 固定阈值下虽计数为 0，但残留 1 个未计次分段（低肘角 21.8°、未完成整次），说明状态机识别到姿态变化但没有形成完整计次。

### 5.2 无人体空镜

| 文件 | 画面内容 | 检出帧数/总帧 | 检出率 | 固定 深蹲/俯卧撑/引体 | 自适应 深蹲/俯卧撑/引体 | 判定 |
|---|---|---|---|---|---|---|
| `no_person/empty_01_gym_bright_vertical.mp4` | 无人体空镜 | 5/208 | 2.4% | 0 / 0 / 0 | 0 / 1 / 1 | 通过但有注意事项 |
| `no_person/empty_02_treadmill_row_vertical.mp4` | 无人体空镜 | 0/87 | 0.0% | 0 / 0 / 0 | 0 / 0 / 0 | 通过 |
| `no_person/empty_03_basketball_court_outdoor.mp4` | 无人体空镜 | 0/477 | 0.0% | 0 / 0 / 0 | 0 / 0 / 0 | 通过 |

- `empty_02`（空跑步机排）与 `empty_03`（空篮球场）实测 0 检出、0 计数，是最干净的空态素材。

- `empty_01`（空健身房）在 5/208 帧被 MediaPipe 误检出骨架（2.4%），并让自适应俯卧撑/引体各计 1 次。**“画面里没人”不等于“模型不会误检”**；筛选时还有 4 条视觉无人的候选（`pexels_37536668` 80.8%、`coverr_sports-equipment-in-a-gym` 41.6%、`pexels_28436805` 19.0%、`pexels_5747988` 9.8% 误检）因此被剔除，详见 `ASSET_SOURCES.md` 第 4 节。

## 6. 无法识别或效果不佳的素材说明

以下问题在筛选阶段被发现，相应素材未纳入库（完整列表与来源见 `ASSET_SOURCES.md` 第 4 节）：

1. **标题与动作不符**：Pexels `6326764` 标题为 *Man Doing Squats*，实际是开合跳/摆臂；深蹲 0 次而跨配置误计 5 次。素材标题不能当作内容真值，必须抽帧/逐帧确认。

2. **机位/器械遮挡导致主测角不可测**：Pexels `5319755`（杠铃深蹲）膝角全程不可测、计数 0；`5837701`、Coverr `twilight-stretching-routine` 同类。

3. **双人/远景/逆光导致检出或角度失真**：Pexels `32067859`（两人球场俯卧撑，肘角 134°~180°，计数 0）；`7680350`（逆光仰卧起坐，检出率 50%）；`6326809`（跳绳，检出 49.3%）。

4. **近景/半身画面**：Pexels `4752964`、Coverr `a-man-does-push-ups` 只拍到上半身或过近，下肢/骨架不完整，检出率不足 90%。

5. **看起来像 idle/空镜但实测误计**：Pexels `8470507`（拳击台边站立，俯卧撑固定计 10 次）；`37536668`（空动感单车房，80.8% 帧误检骨架）；`28436805`、`5747988`、Coverr `sports-equipment-in-a-gym`（空器械误检 10%~42%）。

6. **AI 生成或授权无法验证**：Coverr 的 `a-man-squatting-in-the-gym`、`a-topless-man-does-pull-ups`、`empty-spanish-playground` 带 AI 生成标记；Mixkit 候选因 CDN 下载通道不通未完成实测，均未纳入。

7. **引体向上公开素材可用性差**：Pexels `16220914`、`31622700` 虽检出率 99.8%~100%，但固定引体计数仅 2 次与 1 次，计数不可靠；且 `demo_assets/` 七类目录未要求 pullup，故未纳入。项目现有引体演示仍依赖原有自采素材，不混入本公开素材库。

8. **库内需注意的素材**：`squat_03`（跨配置各计 4 次）、`pushup_02`（上斜变式、评分低且 1 次不可测）、`lunge_02`（固定误计 1 次）、`other_*`/`lunge_*`/`crunch_01`（自适应误计）、`empty_01`（2.4% 瞬时误检）。它们保留在库中是为了展示边界，不作为“无瑕疵素材”宣传。

## 7. 推荐用于答辩现场展示的视频清单

**演示顺序（固定阈值；单段分析页或实时分析切到“视频文件”）**：

| 顺序 | 文件 | 选择动作 | 阈值 | 时长 | 预期结果与看点 |
|---|---|---|---|---|---|
| 1 | `squat/squat_01_woman_outdoor_side.mp4` | 深蹲 | 固定 | 16.3 s | 3 次，均分 91.4，检出 100%，骨架 100%——主线正样本（户外女性） |
| 2 | `squat/squat_02_woman_gym_medicine_ball_side.mp4` | 深蹲 | 固定 | 15.1 s | 3 次，均分 69.9——不同体型、健身房、持药球正样本 |
| 3 | `pushup/pushup_01_man_beach_side.mp4` | 俯卧撑 | 固定 | 7.4 s | 7 次，均分 58.7，检出 100%——短平快俯卧撑主线 |
| 4 | `pushup/pushup_03_man_outdoor_frontish.mp4` | 俯卧撑 | 固定 | 17.3 s | 5 次，均分 86.7——不同场景/人物；注意引体配置也会计 5 次 |
| 5 | `idle/idle_01_woman_gym_standing.mp4` | 任意（如深蹲） | 固定 | 16.0 s | 站立 16 s，三配置计数全 0、检出 100%——“站着不计数”对照 |
| 6 | `crunch/crunch_01_woman_outdoor_mat.mp4` | 任意（如深蹲） | 固定 | 17.1 s | 不支持动作：固定三配置 0 次；若勾选自适应会误计 2 次（不要勾） |
| 7 | `no_person/empty_03_basketball_court_outdoor.mp4` | 任意 | 固定 | 19.0 s | 空场：0 检出、0 计数，展示无人/空态稳定性（短版可用 empty_02，2.9 s） |

**备用素材**：`squat_03`（讲“配置选错会跨动作误计”的反例，固定/自适应俯卧撑与引体各 4 次）；`pushup_02`（只讲计数 17 次，不展示评分）；`other_03`（老年男性开合跳：固定 0 次、自适应误计 10 次，可说明自适应边界）；`lunge_01`（固定 0 次）；`idle_02`（另一处站立 0 次，但下肢可见度 0.57）；`empty_02`（2.9 s 空态快切）。

**答辩口径提醒**：① 先选对动作再开始；负样本/空镜必须用固定阈值；② 本库共 18 条，只用于功能演示与早期多人物/多场景检查，**不能据此宣称模型泛化能力**；③ 所有素材为公开许可（Pexels / Coverr），不是本组拍摄；不得作为训练数据直接入库，除非另行记录授权与用途。

## 8. 可复现命令

```
# 全量验证（约 3 分钟，CPU；输出 validation.json / validation.csv）
.venv\Scripts\python.exe tools\check_demo_assets.py

# 只验证某类
.venv\Scripts\python.exe tools\check_demo_assets.py --only squat pushup

# 重新生成本报告与来源清单
.venv\Scripts\python.exe tools/make_demo_asset_docs.py
```
