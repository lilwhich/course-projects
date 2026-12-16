# 演示素材来源与授权清单（ASSET_SOURCES.md）

> 生成日期：2026-12-16。本目录为课程演示与测试用的独立素材库，**全部素材来自公开素材站 Pexels / Coverr 的免费许可视频**；未使用用户个人视频、自录素材、摄像头画面或任何本机个人文件。新增/替换素材前请保留本页的授权核实记录。

## 1. 授权核实方式

- **Pexels License（https://www.pexels.com/license/ ）**：视频页授权区标注 `Free` 并链接该许可页。许可页（2026-12-16 查阅）写明：所有照片与视频可免费下载和使用，可用于个人与商业项目；无需署名（注明作者是加分项）；允许修改；禁止把未修改的原片原样转售/再分发到其他素材平台、暗示人物或品牌背书、作商标/图标/商号、以冒犯方式呈现可识别人物。

- **Coverr License（https://coverr.co/license ）**：视频页标注 `Free Commercial Rights`，并写明 royalty free (for personal and commercial use)、No attribution required。Coverr License 页（2026-12-16 查阅）写明任何项目（含商业）均可免费使用，下载自官网的视频无需署名。

- **逐条核实流程**：① 打开原始视频页；② 记录标题、作者/发布方、License 区块、分辨率、时长；③ 只选授权明确为 Free / Free Commercial Rights 且页面未见 AI 生成标记的视频；④ 通过官方下载地址取得文件并实测。Mixkit 虽也查到若干 Free License 候选，但其素材 CDN 在当前网络无法下载与验证，故不纳入；其站内另有 Restricted License（仅个人使用）视频，未混用。

- **库内文件说明**：原片多为 4K/竖屏大文件；为控制仓库体积，库内文件统一转码为**长边 1280、H.264（libx264 CRF 25）、yuv420p、去除音轨**的 MP4。Pexels / Coverr 许可均允许修改；原始规格与时长见下表，原片可在来源页重新下载。转码不改变画面内容，仅影响体积与编码。

- **素材命名**：`<类别>/<动作>_<序号>_<人物/场景/机位>.mp4`，例如 `squat/squat_01_woman_outdoor_side.mp4`。编号与下表、`manifest.json`、`validation.csv` 一一对应。

## 2. 素材总表（按目录，共 18 条）

### 2.1 深蹲（squat） — 3 条

| 文件 | 原始标题 / 作者 | 授权及核实依据 | 原片来源页 | 动作与时长 / 分辨率（原片 → 库内） | 适合实时演示 | 已发现问题 / 备注 |
|---|---|---|---|---|---|---|
| `squat/squat_01_woman_outdoor_side.mp4` | A Woman Doing Squats / RDNE Stock project（Pexels，2021-06-19） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/a-woman-doing-squats-8402111/ | 深蹲；原片 720x1280，16.37 s → 库内 720x1280，16.33 s，30.0 fps | 适合（主线演示） | 户外侧面，女性单人全身；检出 100%；固定/自适应深蹲均 3 次（最低膝角约 58°，偏浅蹲）。注意：自适应阈值下同一段用俯卧撑/引体配置也会各计 3 次（屈肘动作被自适应阈值捕捉），演示请用深蹲配置 + 固定阈值。 |
| `squat/squat_02_woman_gym_medicine_ball_side.mp4` | A Woman Squatting While Carrying A Fitness Ball / cottonbro studio（Pexels，2021-04-28） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/a-woman-squatting-while-carrying-a-fitness-ball-7690493/ | 深蹲；原片 2160x4096，15.16 s → 库内 676x1280，15.12 s，25.0 fps | 适合（主线演示） | 健身房侧面，加大码女性手持药球；检出 100%；固定/自适应深蹲均 3 次，最低膝角 52°；俯卧撑/引体配置固定与自适应均为 0 次。 |
| `squat/squat_03_woman_gym_mask_ball_side.mp4` | Woman Doing Squats in the Gym / Monstera Production（Pexels，2021-02-27） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/woman-doing-squats-in-the-gym-6980765/ | 深蹲；原片 4096x2160，20.6 s → 库内 1280x676，20.57 s，30.0 fps | 备用 / 不建议主线 | 健身房侧面，女性戴口罩持球/弹力带；检出 100%；深蹲固定/自适应均 4 次，最低膝角 74°（浅蹲）。同一段用俯卧撑或引体配置也会各计 4 次（持球屈肘被肘角阈值误触发），适合讲“必须选对动作配置”。 |

### 2.2 俯卧撑（pushup） — 3 条

| 文件 | 原始标题 / 作者 | 授权及核实依据 | 原片来源页 | 动作与时长 / 分辨率（原片 → 库内） | 适合实时演示 | 已发现问题 / 备注 |
|---|---|---|---|---|---|---|
| `pushup/pushup_01_man_beach_side.mp4` | Person Working Out on the Outdoors / Ketut Subiyanto（Pexels，2020-07-22） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/person-working-out-on-the-outdoors-4928042/ | 俯卧撑；原片 1920x1080，7.42 s → 库内 1280x720，7.38 s，23.98 fps | 适合（主线演示） | 海滩侧前方机位，男性单人；固定/自适应均计数 7 次，肘角最低 77°；检出 100%，时长 7.4 s。同段用引体配置也会计 6 次（俯卧撑/引体共用肘角三点、阈值接近），演示须选俯卧撑配置。 |
| `pushup/pushup_02_man_gym_incline_side.mp4` | Man Doing Incline Push-Ups / Tima Miroshnichenko（Pexels，2021-01-03） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/man-doing-incline-push-ups-6388865/ | 俯卧撑；原片 3840x2160，31.84 s → 库内 1280x720，31.8 s，25.0 fps | 适合（主线演示） | 健身房侧面，手撑长凳的上斜俯卧撑；固定/自适应均计数 17 次，肘角最低 28°；检出 99.4%，分段 17 但仅 16 次有有效评分（1 次肘角低于生理下界 35° 判不可测），均分仅 16.9（上斜变式+最低角过深）。只建议做计数演示，不适合代表“标准俯卧撑质量评分”；同段用引体配置会计 9 次（自适应 16 次）。 |
| `pushup/pushup_03_man_outdoor_frontish.mp4` | A man doing push-ups / Coverr（发布方，页面未署个人作者）（Coverr，2020-06-14） | Coverr License（Free Commercial Rights）；[核实记录](#1-授权核实方式) | https://coverr.co/videos/a-man-doing-push-ups-uxcb8cyu50 | 俯卧撑；原片 1920x1080，17.33 s → 库内 1280x720，17.29 s，24.0 fps | 适合（主线演示） | 户外草地正面略偏侧机位；固定/自适应均计数 5 次，肘角最低 54°；检出 100%。同段用引体配置也计 5 次；正面视角肘角在像平面有压缩，但状态机输出稳定。 |

### 2.3 卷腹（crunch，非本项目动作） — 2 条

| 文件 | 原始标题 / 作者 | 授权及核实依据 | 原片来源页 | 动作与时长 / 分辨率（原片 → 库内） | 适合实时演示 | 已发现问题 / 备注 |
|---|---|---|---|---|---|---|
| `crunch/crunch_01_woman_outdoor_mat.mp4` | Workout Enthusiast Doing Ab Crunches on Yoga Mat Outdoors / Coverr（发布方，页面未署个人作者）（Coverr，2024-05-06） | Coverr License（Free Commercial Rights）；[核实记录](#1-授权核实方式) | https://coverr.co/videos/outdoor-morning-crunch-workout | crunch；原片 1920x1080，17.16 s → 库内 1280x720，17.12 s，25.0 fps | 适合（负样本演示，固定阈值） | 户外垫上卷腹，女性单人；固定阈值三套配置全部 0 次；自适应阈值三套配置各误计 2 次（躯干起伏被当成周期性关节变化）。演示负样本时必须用固定阈值。 |
| `crunch/crunch_02_woman_outdoor_mat.mp4` | Slow-Mo of a Woman Performing Crunches on Exercise Mat / Coverr（发布方，页面未署个人作者）（Coverr，2024-05-06） | Coverr License（Free Commercial Rights）；[核实记录](#1-授权核实方式) | https://coverr.co/videos/outdoor-fitness-routine | crunch；原片 1920x1080，20.0 s → 库内 1280x720，19.96 s，25.0 fps | 备用 / 不建议主线 | 户外垫上卷腹（慢动作）；固定阈值三套配置全部 0 次；自适应阈值下俯卧撑、引体各误计 1 次。与 crunch_01 场景和人物相近，多样性有限。 |

### 2.4 弓步（lunge，非本项目动作） — 2 条

| 文件 | 原始标题 / 作者 | 授权及核实依据 | 原片来源页 | 动作与时长 / 分辨率（原片 → 库内） | 适合实时演示 | 已发现问题 / 备注 |
|---|---|---|---|---|---|---|
| `lunge/lunge_01_woman_outdoor_front.mp4` | Woman Doing Lunges Outdoors / cottonbro studio（Pexels，2019-08-11） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/woman-doing-lunges-outdoors-2785534/ | lunge；原片 2160x3840，7.72 s → 库内 720x1280，7.68 s，25.0 fps | 适合（负样本演示，固定阈值） | 户外正面弓步，女性单人；固定阈值三套配置全部 0 次；自适应阈值下深蹲误计 2 次、俯卧撑/引体各 1 次。 |
| `lunge/lunge_02_woman_park_side.mp4` | A Woman Stretching / Miriam Alonso（Pexels，2021-04-21） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/a-woman-stretching-7597237/ | lunge；原片 2160x3840，10.01 s → 库内 720x1280，9.97 s，23.98 fps | 备用 / 不建议主线 | 公园侧面弓步/拉伸；固定阈值下深蹲 0 次，但俯卧撑与引体各误计 1 次；自适应阈值下深蹲 0 次、俯卧撑与引体各 1 次。动作更接近拉伸，不是标准连续弓步。 |

### 2.5 静止站立（idle，负样本） — 2 条

| 文件 | 原始标题 / 作者 | 授权及核实依据 | 原片来源页 | 动作与时长 / 分辨率（原片 → 库内） | 适合实时演示 | 已发现问题 / 备注 |
|---|---|---|---|---|---|---|
| `idle/idle_01_woman_gym_standing.mp4` | Woman Standing in a Exercising Area / Tima Miroshnichenko（Pexels，2021-03-01） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/woman-standing-in-a-exercising-area-6389053/ | idle；原片 3840x2160，16.08 s → 库内 1280x720，16.04 s，25.0 fps | 适合（负样本演示，固定阈值） | 健身房全身站立 16 s，女性单人；检出 100%；固定与自适应阈值三套配置全部 0 次，肘/膝角稳定。最适合做“站着不计数”的对照。 |
| `idle/idle_02_woman_park_phone.mp4` | Active Lifestyle: Outdoor Dumbbell Strength Training / Coverr（发布方，页面未署个人作者）（Coverr，2024-05-12） | Coverr License（Free Commercial Rights）；[核实记录](#1-授权核实方式) | https://coverr.co/videos/active-lifestyle-outdoor-exercise | idle；原片 1920x1080，23.2 s → 库内 1280x720，23.16 s，25.0 fps | 备用 / 不建议主线 | 公园站立看手机；固定与自适应阈值全部 0 次，检出 100%。下蹲与踝部可见度偏低（14 个使用点平均可见度 0.57），骨架下半身稳定性一般；标题含 Dumbbell Strength Training 但画面是站立准备阶段，名实不完全相符。 |

### 2.6 其他动作（other，负样本） — 3 条

| 文件 | 原始标题 / 作者 | 授权及核实依据 | 原片来源页 | 动作与时长 / 分辨率（原片 → 库内） | 适合实时演示 | 已发现问题 / 备注 |
|---|---|---|---|---|---|---|
| `other/other_01_man_jumping_jacks_outdoor.mp4` | Man doing jumping jacks / Coverr（发布方，页面未署个人作者）（Coverr，2020-05-26） | Coverr License（Free Commercial Rights）；[核实记录](#1-授权核实方式) | https://coverr.co/videos/man-doing-jumping-jacks-6wqz2k7nap | other；原片 1920x1080，19.62 s → 库内 1280x720，19.58 s，24.0 fps | 备用 / 不建议主线 | 户外开合跳（慢动作）；固定阈值三套配置 0 次；自适应阈值下俯卧撑/引体各误计 8 次（双臂上举使肘角反复越过阈值）。只适合固定阈值负样本演示。 |
| `other/other_02_man_jumping_jacks_outdoor.mp4` | Jumping jacks / Coverr（发布方，页面未署个人作者）（Coverr，2020-05-25） | Coverr License（Free Commercial Rights）；[核实记录](#1-授权核实方式) | https://coverr.co/videos/jumping-jacks-ts0zfkd0xk | other；原片 1920x1080，17.5 s → 库内 1280x720，17.46 s，24.0 fps | 备用 / 不建议主线 | 户外开合跳；固定阈值三套配置 0 次；自适应阈值下俯卧撑 6 次、引体 5 次。与 other_01 人物/场景可能重复。 |
| `other/other_03_elderly_man_jumping_jacks.mp4` | Elderly Man Doing Jumping Jacks Outside / Pexels 页面未显示作者名（Pexels，2021-03-29） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/elderly-man-doing-jumping-jacks-outside-7299359/ | other；原片 2160x3840，10.4 s → 库内 720x1280，10.37 s，30.0 fps | 适合（负样本演示，固定阈值） | 户外老年男性开合跳（竖屏）；固定阈值三套配置计数均为 0，但残留 1 个未计次的未完成分段（低肘角 21.8°）；自适应阈值下俯卧撑/引体各误计 10 次。人物与场景和 other_01/02 明显不同；只适合固定阈值负样本演示。 |

### 2.7 无人体空镜（no_person） — 3 条

| 文件 | 原始标题 / 作者 | 授权及核实依据 | 原片来源页 | 动作与时长 / 分辨率（原片 → 库内） | 适合实时演示 | 已发现问题 / 备注 |
|---|---|---|---|---|---|---|
| `no_person/empty_01_gym_bright_vertical.mp4` | Indoor Gym / Natasha Filippovskaya（Pexels，2020-10-31） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/indoor-gym-5747991/ | no_person；原片 1440x2560，6.93 s → 库内 720x1280，6.9 s，30.0 fps | 备用（有瞬时误检） | 空健身房竖屏 7 s。画面确认无人；固定阈值三套配置 0 次；但 MediaPipe 在 5/208 帧误检出骨架（2.4%），自适应阈值下俯卧撑/引体由此各误计 1 次。属“视觉无人但管线有瞬时误检”的警示样本，不建议答辩主线演示。 |
| `no_person/empty_02_treadmill_row_vertical.mp4` | Empty Modern Gym with Row of Treadmills / Clément Proust（Pexels，2024-11-25） | Pexels License（页面标 Free）；[核实记录](#1-授权核实方式) | https://www.pexels.com/video/empty-modern-gym-with-row-of-treadmills-29532359/ | no_person；原片 2160x3840，2.9 s → 库内 720x1280，2.87 s，29.97 fps | 适合（空态演示，备用） | 空跑步机排竖屏 3 s。画面确认无人；0/87 帧误检（0.0%），固定/自适应三套配置全部 0 次。片段较短，适合界面空态/切换测试。 |
| `no_person/empty_03_basketball_court_outdoor.mp4` | Empty basketball court / Coverr（发布方，页面未署个人作者）（Coverr，2020-05-07） | Coverr License（Free Commercial Rights）；[核实记录](#1-授权核实方式) | https://coverr.co/videos/empty-basketball-court-qudmowscyp | no_person；原片 1920x1080，19.08 s → 库内 1280x720，19.04 s，25.0 fps | 适合（空态演示，备用） | 户外空篮球场，画面无人；0/477 帧误检（0.0%），固定/自适应三套配置全部 0 次。非健身房场景，可作运动场景空镜补充。 |

## 3. 下载方式与可复现性

- 每条素材的下载地址保存在 `manifest.json` 的 `download_url` 字段：Pexels 为官方下载跳转 `https://www.pexels.com/download/video/<id>/`（302 到 CDN 文件），Coverr 为视频页 JSON-LD 的 `contentUrl`（`https://cdn.coverr.co/videos/.../1080p.mp4`）。

- 原先筛选过的原始下载文件不在仓库中；`demo_assets/` 内即库内转码副本。逐条技术验证（解码、MediaPipe 检出、骨架、计数）见 `VALIDATION_REPORT.md` 与 `validation.csv`。

## 4. 未纳入素材库的候选与原因

筛选阶段实际打开并（在可下载时）做过抽帧/视频检查；下列候选因授权不明、AI 生成标记、画面不完整、动作与标题不符或实测效果差而**未放入 `demo_assets/`**。这保证库内文件都经过“授权核实 + 实测”两道关。

| 来源 | 候选（ID / 标题） | 页面授权 | 未纳入原因 |
|---|---|---|---|
| Mixkit | 52116 等多条深蹲/俯卧撑/弓步候选 | 页面标注 Mixkit Stock Video Free License（免费） | 素材 CDN assets.mixkit.co 在当前网络 TLS 握手失败，无法下载/实测，故不纳入；许可页规则另注：部分 Mixkit 视频为 Restricted License（仅个人使用），不能仅凭站内免费标签混用 |
| Coverr | twilight-stretching-routine（A Young Woman in Sportswear Performing Squats at the Park） | Free Commercial Rights | 筛选实测：14 个使用点平均可见度 0.26，膝角全程不可测，深蹲计数 0；画面偏剪影/远景，不适合骨架演示 |
| Coverr | a-man-squatting-in-the-gym-mmuaegbtg2 | 页面带 AI 生成标记 | 为避免 AI 生成画面混入“真实人体关键点”演示，不纳入 |
| Coverr | a-topless-man-does-pull-ups | 页面带 AI 生成标记 | AI 生成标记；且不在要求的七类目录中，不纳入 |
| Coverr | empty-spanish-playground-e9viweftkc | 页面带 AI 生成标记 | AI 生成标记，不纳入 |
| Pexels | 5319755 Man Doing barbell Squats（Tima Miroshnichenko） | Free / Pexels License | 筛选实测：检出率 100% 但 14 个使用点平均可见度 0.58，膝角全程不可测、深蹲计数 0（杠铃片/杠架遮挡膝踝） |
| Pexels | 6326764 Man Doing Squats（Pavel Danilyuk） | Free / Pexels License | 标题写 Squats，逐帧检查实际是开合跳/原地摆臂；深蹲配置 0 次而俯卧撑/引体配置各误计 5 次——标题与内容不符，剔除 |
| Pexels | 5837701（RDNE Stock project） | Free / Pexels License | 筛选实测：膝角不可测，深蹲计数 0，自适应下有误计；不适合 |
| Pexels | 32067859 Outdoor Fitness Training on Basketball Court（Airam Dato-on） | Free / Pexels License | 两个人在球场做俯卧撑；实测肘角 134°~180°，俯卧撑配置 0 次（人物远、双人/机位造成肘角失真） |
| Pexels | 7680350 Focused Exercise by Sunlit Window（Mikhail Nilov） | Free / Pexels License | 天台逆光仰卧起坐；检出率仅 50.0%，俯卧撑/引体配置各误计 2 次，不能作稳定素材 |
| Pexels | 4767084 Woman Doing Jumping Jacks Outdoors（Gustavo Fring） | Free / Pexels License | 筛选实测：固定阈值俯卧撑配置误计 2 次、自适应深蹲 5 次，负样本不够干净，剔除 |
| Pexels | 6326809 Man Jumping Rope（Pavel Danilyuk） | Free / Pexels License | 检出率 49.3%（跳绳时四肢快速运动+竖屏小目标），不适合 |
| Pexels | 7671778 A Man Crossing His Arms（cottonbro studio） | Free / Pexels License | 镜头持续推进到近景；14 个使用点平均可见度 0.38，固定俯卧撑/引体各误计 1 次，剔除 |
| Pexels | 8470507 Woman in Boxing Ring Stretching（Yaroslav Shuraev） | Free / Pexels License | 看似站立空闲，但手臂动作使固定阈值俯卧撑误计 10 次、引体 6 次（自适应 11/7），不能作 idle 素材 |
| Pexels | 4752964 A man with long hair standing in a gym | Free / Pexels License | 只有胸部以上近景，下肢完全不可见，无法做全身骨架演示 |
| Pexels | 16220914 Strong shredded guy workout pull ups in the gym（Markofit Production） | Free / Pexels License | 引体向上：检出 100%，但固定引体配置仅 2 次、俯卧撑 3 次；且引体不在要求目录中，未纳入 |
| Pexels | 31622700 Outdoor Pull-up Exercise Routine on Sunny Day（Logan Voss） | Free / Pexels License | 引体向上：检出 99.8%，但固定引体配置仅 1 次（俯卧撑 2 次），计数效果不佳，未纳入 |
| Pexels | 37536668 Modern Fitness Studio with Exercise Bikes（Dishant Babariya） | Free / Pexels License | 画面确无真人，但 MediaPipe 将动感单车误检成人体达 80.8% 帧（骨架幻觉），固定阈值下俯卧撑 7/引体 2、自适应更多；不能作干净空镜 |
| Pexels | 5747988 Indoor Gym（Natasha Filippovskaya） | Free / Pexels License | 画面无人，但 9.8% 帧误检出人体，固定俯卧撑误计 1 次；剔除 |
| Pexels | 28436805 A gym with a row of machines and weights（Адам Аушев） | Free / Pexels License | 画面无人，但 19.0% 帧误检出人体（动感单车/器械），剔除 |
| Coverr | sports-equipment-in-a-gym-6ygnaefy2n | Free Commercial Rights | 画面无人，但 41.6% 帧误检出骨架（黄色器械区域），自适应俯卧撑误计 4 次；剔除 |
| Coverr | a-man-does-push-ups | Free Commercial Rights | 镜头过近只拍到上半身，检出率 83.3%，固定俯卧撑/引体各 2 次，骨架不完整；剔除 |
| Coverr | crunches-in-the-gym-hcehxve70q 等 3 条健身房卷腹/仰卧起坐特写 | Free Commercial Rights | 画面只有躯干/腿部特写，人物不完整；筛选实测检出率 86.6%，俯卧撑/引体有误计，未纳入 |

**关于“无法确认授权”的处理**：Mixkit 候选页均能从 JSON-LD 的 `license` 字段看到 `mixkit.co/license/#videoFree` 或 Restricted，但无法下载验证，因此没有“先收进来再说”；任何未核清授权或带 AI 生成标记的视频都没有进入素材库。
