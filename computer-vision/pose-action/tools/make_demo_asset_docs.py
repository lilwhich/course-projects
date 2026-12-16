# -*- coding: utf-8 -*-
"""由 manifest.json + validation.json 生成演示素材库的三份说明文档：
    demo_assets/ASSET_SOURCES.md
    demo_assets/VALIDATION_REPORT.md
    demo_assets/README.md

用法： .venv\\Scripts\\python.exe tools/make_demo_asset_docs.py
先跑 tools/check_demo_assets.py 更新 validation.json，再跑本脚本。
"""
from __future__ import annotations

import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "demo_assets")
ACTS = ("squat", "pushup", "pullup")
ACT_ZH = {"squat": "深蹲", "pushup": "俯卧撑", "pullup": "引体向上"}
CAT_ZH = {
    "squat": "深蹲（squat）", "pushup": "俯卧撑（pushup）",
    "crunch": "卷腹（crunch，非本项目动作）",
    "lunge": "弓步（lunge，非本项目动作）",
    "idle": "静止站立（idle，负样本）",
    "other": "其他动作（other，负样本）",
    "no_person": "无人体空镜（no_person）",
}
STATUS_ZH = {"pass": "通过", "warn": "通过但有注意事项", "fail": "不通过"}


def load():
    manifest = json.load(open(os.path.join(ASSETS, "manifest.json"), encoding="utf-8"))
    validation = json.load(open(os.path.join(ASSETS, "validation.json"), encoding="utf-8"))
    vmap = {r["file"]: r for r in validation["results"]}
    return manifest, validation, vmap


def realtime_text(a: dict, r: dict) -> str:
    cat, rec, st = a["category"], a["recommended"], r["status"]
    if rec and cat in ("squat", "pushup"):
        return "适合（主线演示）"
    if rec and cat in ("crunch", "lunge", "idle", "other"):
        return "适合（负样本演示，固定阈值）"
    if cat == "no_person":
        return "适合（空态演示，备用）" if st == "pass" else "备用（有瞬时误检）"
    return "备用 / 不建议主线"


def md_escape(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


# ===================================================================== ASSET_SOURCES

EXCLUDED = [
    ("Mixkit", "52116 等多条深蹲/俯卧撑/弓步候选", "页面标注 Mixkit Stock Video Free License（免费）",
     "素材 CDN assets.mixkit.co 在当前网络 TLS 握手失败，无法下载/实测，故不纳入；许可页规则另注：部分 Mixkit 视频为 Restricted License（仅个人使用），不能仅凭站内免费标签混用"),
    ("Coverr", "twilight-stretching-routine（A Young Woman in Sportswear Performing Squats at the Park）",
     "Free Commercial Rights", "筛选实测：14 个使用点平均可见度 0.26，膝角全程不可测，深蹲计数 0；画面偏剪影/远景，不适合骨架演示"),
    ("Coverr", "a-man-squatting-in-the-gym-mmuaegbtg2", "页面带 AI 生成标记", "为避免 AI 生成画面混入“真实人体关键点”演示，不纳入"),
    ("Coverr", "a-topless-man-does-pull-ups", "页面带 AI 生成标记", "AI 生成标记；且不在要求的七类目录中，不纳入"),
    ("Coverr", "empty-spanish-playground-e9viweftkc", "页面带 AI 生成标记", "AI 生成标记，不纳入"),
    ("Pexels", "5319755 Man Doing barbell Squats（Tima Miroshnichenko）", "Free / Pexels License",
     "筛选实测：检出率 100% 但 14 个使用点平均可见度 0.58，膝角全程不可测、深蹲计数 0（杠铃片/杠架遮挡膝踝）"),
    ("Pexels", "6326764 Man Doing Squats（Pavel Danilyuk）", "Free / Pexels License",
     "标题写 Squats，逐帧检查实际是开合跳/原地摆臂；深蹲配置 0 次而俯卧撑/引体配置各误计 5 次——标题与内容不符，剔除"),
    ("Pexels", "5837701（RDNE Stock project）", "Free / Pexels License",
     "筛选实测：膝角不可测，深蹲计数 0，自适应下有误计；不适合"),
    ("Pexels", "32067859 Outdoor Fitness Training on Basketball Court（Airam Dato-on）", "Free / Pexels License",
     "两个人在球场做俯卧撑；实测肘角 134°~180°，俯卧撑配置 0 次（人物远、双人/机位造成肘角失真）"),
    ("Pexels", "7680350 Focused Exercise by Sunlit Window（Mikhail Nilov）", "Free / Pexels License",
     "天台逆光仰卧起坐；检出率仅 50.0%，俯卧撑/引体配置各误计 2 次，不能作稳定素材"),
    ("Pexels", "4767084 Woman Doing Jumping Jacks Outdoors（Gustavo Fring）", "Free / Pexels License",
     "筛选实测：固定阈值俯卧撑配置误计 2 次、自适应深蹲 5 次，负样本不够干净，剔除"),
    ("Pexels", "6326809 Man Jumping Rope（Pavel Danilyuk）", "Free / Pexels License",
     "检出率 49.3%（跳绳时四肢快速运动+竖屏小目标），不适合"),
    ("Pexels", "7671778 A Man Crossing His Arms（cottonbro studio）", "Free / Pexels License",
     "镜头持续推进到近景；14 个使用点平均可见度 0.38，固定俯卧撑/引体各误计 1 次，剔除"),
    ("Pexels", "8470507 Woman in Boxing Ring Stretching（Yaroslav Shuraev）", "Free / Pexels License",
     "看似站立空闲，但手臂动作使固定阈值俯卧撑误计 10 次、引体 6 次（自适应 11/7），不能作 idle 素材"),
    ("Pexels", "4752964 A man with long hair standing in a gym", "Free / Pexels License",
     "只有胸部以上近景，下肢完全不可见，无法做全身骨架演示"),
    ("Pexels", "16220914 Strong shredded guy workout pull ups in the gym（Markofit Production）", "Free / Pexels License",
     "引体向上：检出 100%，但固定引体配置仅 2 次、俯卧撑 3 次；且引体不在要求目录中，未纳入"),
    ("Pexels", "31622700 Outdoor Pull-up Exercise Routine on Sunny Day（Logan Voss）", "Free / Pexels License",
     "引体向上：检出 99.8%，但固定引体配置仅 1 次（俯卧撑 2 次），计数效果不佳，未纳入"),
    ("Pexels", "37536668 Modern Fitness Studio with Exercise Bikes（Dishant Babariya）", "Free / Pexels License",
     "画面确无真人，但 MediaPipe 将动感单车误检成人体达 80.8% 帧（骨架幻觉），固定阈值下俯卧撑 7/引体 2、自适应更多；不能作干净空镜"),
    ("Pexels", "5747988 Indoor Gym（Natasha Filippovskaya）", "Free / Pexels License",
     "画面无人，但 9.8% 帧误检出人体，固定俯卧撑误计 1 次；剔除"),
    ("Pexels", "28436805 A gym with a row of machines and weights（Адам Аушев）", "Free / Pexels License",
     "画面无人，但 19.0% 帧误检出人体（动感单车/器械），剔除"),
    ("Coverr", "sports-equipment-in-a-gym-6ygnaefy2n", "Free Commercial Rights",
     "画面无人，但 41.6% 帧误检出骨架（黄色器械区域），自适应俯卧撑误计 4 次；剔除"),
    ("Coverr", "a-man-does-push-ups", "Free Commercial Rights",
     "镜头过近只拍到上半身，检出率 83.3%，固定俯卧撑/引体各 2 次，骨架不完整；剔除"),
    ("Coverr", "crunches-in-the-gym-hcehxve70q 等 3 条健身房卷腹/仰卧起坐特写", "Free Commercial Rights",
     "画面只有躯干/腿部特写，人物不完整；筛选实测检出率 86.6%，俯卧撑/引体有误计，未纳入"),
]


def write_asset_sources(manifest, vmap):
    lines = []
    lines.append("# 演示素材来源与授权清单（ASSET_SOURCES.md）\n")
    lines.append("> 生成日期：2026-12-16。本目录为课程演示与测试用的独立素材库，**全部素材来自公开素材站 Pexels / Coverr 的免费许可视频**；未使用用户个人视频、自录素材、摄像头画面或任何本机个人文件。新增/替换素材前请保留本页的授权核实记录。\n")
    lines.append("## 1. 授权核实方式\n")
    lines.append("- **Pexels License（https://www.pexels.com/license/ ）**：视频页授权区标注 `Free` 并链接该许可页。许可页（2026-12-16 查阅）写明：所有照片与视频可免费下载和使用，可用于个人与商业项目；无需署名（注明作者是加分项）；允许修改；禁止把未修改的原片原样转售/再分发到其他素材平台、暗示人物或品牌背书、作商标/图标/商号、以冒犯方式呈现可识别人物。\n")
    lines.append("- **Coverr License（https://coverr.co/license ）**：视频页标注 `Free Commercial Rights`，并写明 royalty free (for personal and commercial use)、No attribution required。Coverr License 页（2026-12-16 查阅）写明任何项目（含商业）均可免费使用，下载自官网的视频无需署名。\n")
    lines.append("- **逐条核实流程**：① 打开原始视频页；② 记录标题、作者/发布方、License 区块、分辨率、时长；③ 只选授权明确为 Free / Free Commercial Rights 且页面未见 AI 生成标记的视频；④ 通过官方下载地址取得文件并实测。Mixkit 虽也查到若干 Free License 候选，但其素材 CDN 在当前网络无法下载与验证，故不纳入；其站内另有 Restricted License（仅个人使用）视频，未混用。\n")
    lines.append("- **库内文件说明**：原片多为 4K/竖屏大文件；为控制仓库体积，库内文件统一转码为**长边 1280、H.264（libx264 CRF 25）、yuv420p、去除音轨**的 MP4。Pexels / Coverr 许可均允许修改；原始规格与时长见下表，原片可在来源页重新下载。转码不改变画面内容，仅影响体积与编码。\n")
    lines.append("- **素材命名**：`<类别>/<动作>_<序号>_<人物/场景/机位>.mp4`，例如 `squat/squat_01_woman_outdoor_side.mp4`。编号与下表、`manifest.json`、`validation.csv` 一一对应。\n")

    lines.append("## 2. 素材总表（按目录，共 %d 条）\n" % len(manifest["assets"]))
    order = ["squat", "pushup", "crunch", "lunge", "idle", "other", "no_person"]
    for cat in order:
        items = [a for a in manifest["assets"] if a["category"] == cat]
        lines.append("### 2.%d %s — %d 条\n" % (order.index(cat) + 1, CAT_ZH[cat], len(items)))
        lines.append("| 文件 | 原始标题 / 作者 | 授权及核实依据 | 原片来源页 | 动作与时长 / 分辨率（原片 → 库内） | 适合实时演示 | 已发现问题 / 备注 |")
        lines.append("|---|---|---|---|---|---|---|")
        for a in items:
            r = vmap[a["file"]]
            lic = "Pexels License（页面标 Free）" if a["platform"] == "Pexels" else "Coverr License（Free Commercial Rights）"
            title = "%s / %s（%s，%s）" % (a["title"], a["author"], a["platform"], a["published"])
            specs = "%s；原片 %s，%s s → 库内 %sx%s，%s s，%s fps" % (
                ACT_ZH.get(cat, cat), a["original_resolution"], a["original_duration_s"],
                r["library_width"], r["library_height"], r["duration_s"], r["fps"])
            lines.append("| `%s` | %s | %s；[核实记录](#1-授权核实方式) | %s | %s | %s | %s |" % (
                a["file"], md_escape(title), lic, a["page"], md_escape(specs),
                realtime_text(a, r), md_escape(a["notes"])))
        lines.append("")

    lines.append("## 3. 下载方式与可复现性\n")
    lines.append("- 每条素材的下载地址保存在 `manifest.json` 的 `download_url` 字段：Pexels 为官方下载跳转 `https://www.pexels.com/download/video/<id>/`（302 到 CDN 文件），Coverr 为视频页 JSON-LD 的 `contentUrl`（`https://cdn.coverr.co/videos/.../1080p.mp4`）。\n")
    lines.append("- 原先筛选过的原始下载文件不在仓库中；`demo_assets/` 内即库内转码副本。逐条技术验证（解码、MediaPipe 检出、骨架、计数）见 `VALIDATION_REPORT.md` 与 `validation.csv`。\n")

    lines.append("## 4. 未纳入素材库的候选与原因\n")
    lines.append("筛选阶段实际打开并（在可下载时）做过抽帧/视频检查；下列候选因授权不明、AI 生成标记、画面不完整、动作与标题不符或实测效果差而**未放入 `demo_assets/`**。这保证库内文件都经过“授权核实 + 实测”两道关。\n")
    lines.append("| 来源 | 候选（ID / 标题） | 页面授权 | 未纳入原因 |")
    lines.append("|---|---|---|---|")
    for plat, name, lic, why in EXCLUDED:
        lines.append("| %s | %s | %s | %s |" % (plat, md_escape(name), md_escape(lic), md_escape(why)))
    lines.append("")
    lines.append("**关于“无法确认授权”的处理**：Mixkit 候选页均能从 JSON-LD 的 `license` 字段看到 `mixkit.co/license/#videoFree` 或 Restricted，但无法下载验证，因此没有“先收进来再说”；任何未核清授权或带 AI 生成标记的视频都没有进入素材库。\n")

    with open(os.path.join(ASSETS, "ASSET_SOURCES.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


# ===================================================================== VALIDATION_REPORT

def write_validation_report(manifest, validation, vmap):
    results = validation["results"]
    n = len(results)
    decode_all = all(r["decode_ok"] for r in results)
    persons = [r for r in results if r["category"] != "no_person"]
    det_min = min(r["det_rate_pct"] for r in persons)
    skel_min = min(r["skeleton_frame_rate_pct"] for r in persons)
    fixed_exact = all(r["decoded"] == r["reported_frames"] for r in results)
    positives = [r for r in results if r["category"] in ("squat", "pushup")]
    neg = [r for r in results if r["category"] in ("crunch", "lunge", "idle", "other")]
    empties = [r for r in results if r["category"] == "no_person"]
    zero_fixed_negs = [r["file"] for r in neg if all(r["fixed_counts"][a] == 0 for a in ACTS)]
    false_fixed_negs = [r for r in neg if any(r["fixed_counts"][a] > 0 for a in ACTS)]
    clean_empty = [r["file"] for r in empties if r["det_rate_pct"] == 0.0
                   and all(r["fixed_counts"][a] == 0 and r["adaptive_counts"][a] == 0 for a in ACTS)]
    pass_n = sum(1 for r in results if r["status"] == "pass")
    warn_n = sum(1 for r in results if r["status"] == "warn")
    fail_n = sum(1 for r in results if r["status"] == "fail")

    lines = []
    lines.append("# 演示素材库验证报告（VALIDATION_REPORT.md）\n")
    lines.append("> 生成时间：%s（由 `tools/check_demo_assets.py` 实测、`tools/make_demo_asset_docs.py` 排版）。" % validation["generated"])
    lines.append("> 被测对象：`demo_assets/` 内 **%d 条转码后的库内文件**。数据源：`demo_assets/validation.json`、`validation.csv`。\n" % n)
    lines.append("## 1. 结论摘要\n")
    lines.append("- **解码**：%d/%d 条全部可正常打开并解码；%s（逐条 `decoded == reported_frames`）。" % (
        sum(1 for r in results if r["decode_ok"]), n,
        "解码帧数与容器标称完全一致" if fixed_exact else "其中个别条目解码帧数与标称有细微差异，见 CSV"))
    lines.append("- **人体检出与骨架**：%d 条含人物的素材检出率 %.1f%%~%.1f%%，可绘制骨架帧占比（至少 1 条可见骨线）%.1f%%~%.1f%%；骨架均可由 MediaPipe 真实关键点绘制。" % (
        len(persons), det_min, max(r["det_rate_pct"] for r in persons), skel_min,
        max(r["skeleton_frame_rate_pct"] for r in persons)))
    lines.append("- **正样本（深蹲 3 条、俯卧撑 3 条）**：固定阈值计数分别为深蹲 3 / 3 / 4 次、俯卧撑 7 / 17 / 5 次；三套配置的固定/自适应结果、分段与评分见表 3、表 4。")
    lines.append("- **负样本（crunch / lunge / idle / other 共 9 条）**：固定阈值下 %d 条三套配置全部 0 次，%d 条存在跨配置误计（%s）。**自适应阈值在负样本上误计明显**，见第 5 节。" % (
        len(zero_fixed_negs), len(false_fixed_negs),
        "、".join(os.path.basename(r["file"]) for r in false_fixed_negs) or "无"))
    lines.append("- **无人体空镜（3 条）**：%d 条做到检出率 0.0%% 且固定/自适应计数全 0；`empty_01` 在 5/208 帧出现 MediaPipe 骨架幻觉（2.4%%），自适应下俯卧撑/引体各误计 1 次。" % len(clean_empty))
    lines.append("- **自动判定**：pass %d / warn %d / fail %d。判定规则是工程自检规则（见第 2 节），**不是识别准确率或人工点数真值评估**；本报告不计算 MAE，也不把少量公开素材的结果宣称为模型泛化能力。\n" % (pass_n, warn_n, fail_n))

    lines.append("## 2. 验证方法与判定口径\n")
    lines.append("复跑命令（项目根目录）：`.venv\\Scripts\\python.exe tools\\check_demo_assets.py`（约 3 分钟，CPU）。\n")
    lines.append("- **链路**：`analysis.landmarks_from_video(path, pose_config)` 逐帧跑 MediaPipe Pose（`configs/pose.json`，与界面单段分析/实时分析停表复算同源），再对每条素材分别用 `configs/squat.json`、`configs/pushup.json`、`configs/pullup.json` 调用 `analysis.analyse()`，得到角度、平滑、双阈值计数、分段与评分。\n")
    lines.append("- **骨架可绘制性**：按 `src/skeleton.py` 的 `POSE_CONNECTIONS`，每帧统计两端可见度 ≥ 0.5 且坐标有限、可绘制的骨线数；`skeleton_frame_rate_pct` 为至少有 1 条可见骨线的帧占比。\n")
    lines.append("- **口径**：`fixed` = 固定阈值；`adaptive` = 自适应阈值。计数取 `HysteresisCounter.count`，分段取 `report.count`，`valid_reps` 为分数非空（未判不可测）的次数，均分为有效次总分均值。\n")
    lines.append("- **动作期望**：本项目目前没有自动动作分类器，只有三套手动选择的动作配置。因此：`squat/` 用深蹲配置测正样本，`pushup/` 用俯卧撑配置；`crunch/lunge/idle/other` 为“非支持动作/静止”负样本，期望三套配置都尽量不计次；`no_person/` 期望 0 检出、0 计数。\n")
    lines.append("- **状态判定**：`pass` = 解码正常，人物类检出率与骨架帧占比 ≥ 90% 且（正样本主配置固定阈值计数 > 0；负样本固定阈值三配置计数全 0；空镜无计数且误检 ≤ 5%）；`warn` = 主流程可用但存在误计/误检/评分异常等待注意项；`fail` = 解码/检出/正样本计数失败。\n")

    lines.append("## 3. 逐条结果总表\n")
    lines.append("| 类别 | 文件（库内） | 规格 / 时长 | 解码/标称帧 | 检出率 | 骨架帧占比 | 固定阈值 深蹲/俯卧撑/引体 | 自适应 深蹲/俯卧撑/引体 | 判定 | 自动提示的问题 |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    cat_order = ["squat", "pushup", "crunch", "lunge", "idle", "other", "no_person"]
    for cat in cat_order:
        for r in sorted([x for x in results if x["category"] == cat], key=lambda x: x["file"]):
            f = [r["actions"][a]["fixed"]["count"] for a in ACTS]
            ad = [r["actions"][a]["adaptive"]["count"] for a in ACTS]
            lines.append("| %s | `%s` | %sx%s / %.2f s | %d/%d | %.1f%% | %.1f%% | %d / %d / %d | %d / %d / %d | %s | %s |" % (
                cat, r["file"], r["library_width"], r["library_height"], r["duration_s"],
                r["decoded"], r["reported_frames"], r["det_rate_pct"],
                r["skeleton_frame_rate_pct"], f[0], f[1], f[2], ad[0], ad[1], ad[2],
                STATUS_ZH[r["status"]], "；".join(r["issues"]) if r["issues"] else "—"))
    lines.append("")

    lines.append("## 4. 正样本动作明细（深蹲 / 俯卧撑）\n")
    lines.append("| 文件 | 主测动作（测点） | 主测侧 | 固定次数 | 自适应次数 | 分段数 | 有效评分次数 | 均分 | 主测角范围 | 计次时刻（固定） |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|")
    for r in positives:
        a = r["actions"][r["category"]]
        fx, ad = a["fixed"], a["adaptive"]
        lines.append("| `%s` | %s（%s） | %s | %d | %d | %d | %d | %s | %.1f°~%.1f° | %s |" % (
            r["file"], ACT_ZH[r["category"]], fx["primary_angle"], fx["side"],
            fx["count"], ad["count"], fx["segments"], fx["valid_reps"],
            "—" if fx["mean_score"] is None else f"{fx['mean_score']:.1f}",
            fx["angle_min"], fx["angle_max"],
            ", ".join(f"{t:.2f}s" for t in fx["event_times_s"]) or "—"))
    lines.append("")
    lines.append("- 深蹲三段的固定阈值计数为 3 / 3 / 4，最低膝角约 57° / 52° / 74°；`squat_03` 手持球+弹力带使肘部同时弯曲，**同段用俯卧撑/引体配置也会各计 4 次**（自适应亦然）。\n")
    lines.append("- 俯卧撑三段的固定计数为 7 / 17 / 5。`pushup_02` 是手撑长凳的上斜变式，肘角最低 28°、1 次因低于生理下界 35° 判不可测、均分 16.9，**只适合计数演示，不代表标准俯卧撑质量评分**；`pushup_01/03` 的均分 58.7 / 86.7。\n")
    lines.append("- `squat_01`、`squat_03` 的分段数比计数多 1（4 对 3、5 对 4），对应段首/段尾未完整或起手已在途中的动作，未计次；这与项目“段首起手已在途中由停留闸门驳回”的既有设计一致。\n")
    lines.append("- **俯卧撑与引体向上共用肘角三点、阈值接近**：`pushup_01/02/03` 用引体配置固定阈值也会分别计 6 / 9 / 5 次（自适应 6 / 16 / 5 次）；跨动作误计在同一素材上清晰可见，见第 5 节。\n")

    lines.append("## 5. 负样本、空镜与跨配置误计\n")
    lines.append("### 5.1 负样本固定 vs 自适应计数\n")
    lines.append("| 文件 | 动作类型 | 固定阈值 深蹲/俯卧撑/引体 | 自适应 深蹲/俯卧撑/引体 | 检出率 | 判定 |")
    lines.append("|---|---|---|---|---|---|")
    for r in neg:
        f = [r["actions"][a]["fixed"]["count"] for a in ACTS]
        ad = [r["actions"][a]["adaptive"]["count"] for a in ACTS]
        lines.append("| `%s` | %s | %d / %d / %d | %d / %d / %d | %.1f%% | %s |" % (
            r["file"], r["category"], f[0], f[1], f[2], ad[0], ad[1], ad[2],
            r["det_rate_pct"], STATUS_ZH[r["status"]]))
    lines.append("")
    lines.append("- **固定阈值下**：9 条负样本中 `idle_01`、`idle_02` 全部 0 次；`crunch_01`、`crunch_02`、`lunge_01`、`other_01/02/03` 三配置全 0；仅 `lunge_02` 在俯卧撑/引体配置各误计 1 次（双臂摆动造成肘角短暂越过阈值）。\n")
    lines.append("- **自适应阈值下**：`crunch_01` 三配置各误计 2 次；`other_01/02/03` 的俯卧撑/引体各误计 8/8、6/5、10/10 次；`lunge_01` 深蹲 2、俯卧撑/引体 1；`lunge_02` 俯卧撑/引体各 1；`crunch_02` 俯卧撑/引体各 1。原因是自适应阈值按“本段活动范围”缩放后，非目标动作的关节起伏也能落进迟滞带——**负样本演示必须关闭自适应阈值**，且自适应只应在正确动作配置下使用。\n")
    lines.append("- `other_03` 固定阈值下虽计数为 0，但残留 1 个未计次分段（低肘角 21.8°、未完成整次），说明状态机识别到姿态变化但没有形成完整计次。\n")

    lines.append("### 5.2 无人体空镜\n")
    lines.append("| 文件 | 画面内容 | 检出帧数/总帧 | 检出率 | 固定 深蹲/俯卧撑/引体 | 自适应 深蹲/俯卧撑/引体 | 判定 |")
    lines.append("|---|---|---|---|---|---|---|")
    for r in empties:
        f = [r["actions"][a]["fixed"]["count"] for a in ACTS]
        ad = [r["actions"][a]["adaptive"]["count"] for a in ACTS]
        lines.append("| `%s` | %s | %d/%d | %.1f%% | %d / %d / %d | %d / %d / %d | %s |" % (
            r["file"], CAT_ZH["no_person"].split("（")[0], r["det_frames"], r["decoded"],
            r["det_rate_pct"], f[0], f[1], f[2], ad[0], ad[1], ad[2], STATUS_ZH[r["status"]]))
    lines.append("")
    lines.append("- `empty_02`（空跑步机排）与 `empty_03`（空篮球场）实测 0 检出、0 计数，是最干净的空态素材。\n")
    lines.append("- `empty_01`（空健身房）在 5/208 帧被 MediaPipe 误检出骨架（2.4%），并让自适应俯卧撑/引体各计 1 次。**“画面里没人”不等于“模型不会误检”**；筛选时还有 4 条视觉无人的候选（`pexels_37536668` 80.8%、`coverr_sports-equipment-in-a-gym` 41.6%、`pexels_28436805` 19.0%、`pexels_5747988` 9.8% 误检）因此被剔除，详见 `ASSET_SOURCES.md` 第 4 节。\n")

    lines.append("## 6. 无法识别或效果不佳的素材说明\n")
    lines.append("以下问题在筛选阶段被发现，相应素材未纳入库（完整列表与来源见 `ASSET_SOURCES.md` 第 4 节）：\n")
    lines.append("1. **标题与动作不符**：Pexels `6326764` 标题为 *Man Doing Squats*，实际是开合跳/摆臂；深蹲 0 次而跨配置误计 5 次。素材标题不能当作内容真值，必须抽帧/逐帧确认。\n")
    lines.append("2. **机位/器械遮挡导致主测角不可测**：Pexels `5319755`（杠铃深蹲）膝角全程不可测、计数 0；`5837701`、Coverr `twilight-stretching-routine` 同类。\n")
    lines.append("3. **双人/远景/逆光导致检出或角度失真**：Pexels `32067859`（两人球场俯卧撑，肘角 134°~180°，计数 0）；`7680350`（逆光仰卧起坐，检出率 50%）；`6326809`（跳绳，检出 49.3%）。\n")
    lines.append("4. **近景/半身画面**：Pexels `4752964`、Coverr `a-man-does-push-ups` 只拍到上半身或过近，下肢/骨架不完整，检出率不足 90%。\n")
    lines.append("5. **看起来像 idle/空镜但实测误计**：Pexels `8470507`（拳击台边站立，俯卧撑固定计 10 次）；`37536668`（空动感单车房，80.8% 帧误检骨架）；`28436805`、`5747988`、Coverr `sports-equipment-in-a-gym`（空器械误检 10%~42%）。\n")
    lines.append("6. **AI 生成或授权无法验证**：Coverr 的 `a-man-squatting-in-the-gym`、`a-topless-man-does-pull-ups`、`empty-spanish-playground` 带 AI 生成标记；Mixkit 候选因 CDN 下载通道不通未完成实测，均未纳入。\n")
    lines.append("7. **引体向上公开素材可用性差**：Pexels `16220914`、`31622700` 虽检出率 99.8%~100%，但固定引体计数仅 2 次与 1 次，计数不可靠；且 `demo_assets/` 七类目录未要求 pullup，故未纳入。项目现有引体演示仍依赖原有自采素材，不混入本公开素材库。\n")
    lines.append("8. **库内需注意的素材**：`squat_03`（跨配置各计 4 次）、`pushup_02`（上斜变式、评分低且 1 次不可测）、`lunge_02`（固定误计 1 次）、`other_*`/`lunge_*`/`crunch_01`（自适应误计）、`empty_01`（2.4% 瞬时误检）。它们保留在库中是为了展示边界，不作为“无瑕疵素材”宣传。\n")

    lines.append("## 7. 推荐用于答辩现场展示的视频清单\n")
    lines.append("**演示顺序（固定阈值；单段分析页或实时分析切到“视频文件”）**：\n")
    lines.append("| 顺序 | 文件 | 选择动作 | 阈值 | 时长 | 预期结果与看点 |")
    lines.append("|---|---|---|---|---|---|")
    rec_rows = [
        ("squat/squat_01_woman_outdoor_side.mp4", "深蹲", "固定", "16.3 s", "3 次，均分 91.4，检出 100%，骨架 100%——主线正样本（户外女性）"),
        ("squat/squat_02_woman_gym_medicine_ball_side.mp4", "深蹲", "固定", "15.1 s", "3 次，均分 69.9——不同体型、健身房、持药球正样本"),
        ("pushup/pushup_01_man_beach_side.mp4", "俯卧撑", "固定", "7.4 s", "7 次，均分 58.7，检出 100%——短平快俯卧撑主线"),
        ("pushup/pushup_03_man_outdoor_frontish.mp4", "俯卧撑", "固定", "17.3 s", "5 次，均分 86.7——不同场景/人物；注意引体配置也会计 5 次"),
        ("idle/idle_01_woman_gym_standing.mp4", "任意（如深蹲）", "固定", "16.0 s", "站立 16 s，三配置计数全 0、检出 100%——“站着不计数”对照"),
        ("crunch/crunch_01_woman_outdoor_mat.mp4", "任意（如深蹲）", "固定", "17.1 s", "不支持动作：固定三配置 0 次；若勾选自适应会误计 2 次（不要勾）"),
        ("no_person/empty_03_basketball_court_outdoor.mp4", "任意", "固定", "19.0 s", "空场：0 检出、0 计数，展示无人/空态稳定性（短版可用 empty_02，2.9 s）"),
    ]
    for i, (f, act, thr, dur, exp) in enumerate(rec_rows, 1):
        lines.append("| %d | `%s` | %s | %s | %s | %s |" % (i, f, act, thr, dur, exp))
    lines.append("")
    lines.append("**备用素材**：`squat_03`（讲“配置选错会跨动作误计”的反例，固定/自适应俯卧撑与引体各 4 次）；`pushup_02`（只讲计数 17 次，不展示评分）；`other_03`（老年男性开合跳：固定 0 次、自适应误计 10 次，可说明自适应边界）；`lunge_01`（固定 0 次）；`idle_02`（另一处站立 0 次，但下肢可见度 0.57）；`empty_02`（2.9 s 空态快切）。\n")
    lines.append("**答辩口径提醒**：① 先选对动作再开始；负样本/空镜必须用固定阈值；② 本库共 %d 条，只用于功能演示与早期多人物/多场景检查，**不能据此宣称模型泛化能力**；③ 所有素材为公开许可（Pexels / Coverr），不是本组拍摄；不得作为训练数据直接入库，除非另行记录授权与用途。\n" % n)

    lines.append("## 8. 可复现命令\n")
    lines.append("```\n# 全量验证（约 3 分钟，CPU；输出 validation.json / validation.csv）\n.venv\\Scripts\\python.exe tools\\check_demo_assets.py\n\n# 只验证某类\n.venv\\Scripts\\python.exe tools\\check_demo_assets.py --only squat pushup\n\n# 重新生成本报告与来源清单\n.venv\\Scripts\\python.exe tools/make_demo_asset_docs.py\n```\n")

    with open(os.path.join(ASSETS, "VALIDATION_REPORT.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


# ===================================================================== README

def write_readme(manifest, vmap):
    lines = []
    lines.append("# demo_assets — 课程演示素材库\n")
    lines.append("本项目自带的一套**合法公开健身演示素材**，用于功能演示、自动动作识别测试与答辩备用。**不依赖任何个人视频、自录素材或摄像头画面**；把项目克隆下来即可用它跑完整算法链路。\n")
    lines.append("## 目录\n")
    lines.append("```")
    lines.append("demo_assets/")
    lines.append("├── squat/       3 条：深蹲（女性户外、加大码女性健身房持药球、戴口罩女性健身房持球）")
    lines.append("├── pushup/      3 条：俯卧撑（海滩侧面、健身房上斜侧面、户外正前方略偏侧）")
    lines.append("├── crunch/      2 条：卷腹（非本项目动作，负样本）")
    lines.append("├── lunge/       2 条：弓步（非本项目动作，负样本）")
    lines.append("├── idle/        2 条：静止站立（负样本，应 0 计数）")
    lines.append("├── other/       3 条：开合跳（其他动作负样本）")
    lines.append("├── no_person/   3 条：空健身房/空跑步机/空篮球场（无人体空镜）")
    lines.append("├── manifest.json        每条素材的来源、授权、原片规格、说明")
    lines.append("├── validation.json/csv  逐条实测结果（解码/检出/骨架/三配置计数/判定）")
    lines.append("├── ASSET_SOURCES.md     来源与授权清单（含未纳入候选与原因）")
    lines.append("└── VALIDATION_REPORT.md 实测报告、问题说明与答辩推荐清单")
    lines.append("```\n")
    lines.append("共 %d 条，库内体积约 52 MB（长边 1280 的 H.264 转码副本，无音轨）。全部素材来自 Pexels / Coverr 的免费许可，逐条授权证据见 `ASSET_SOURCES.md`。\n" % len(manifest["assets"]))
    lines.append("## 怎么用\n")
    lines.append("### 界面（推荐）\n")
    lines.append("1. 双击项目根 `启动界面.bat`（或桌面 `健身动作识别.bat`）打开六页界面。\n")
    lines.append("2. **素材管理页**已接入 `demo_assets/`：筛选「来源 → 演示库」即可看到这 18 条，标了「演示库」。`squat/`、`pushup/` 行会自动匹配动作配置，**双击直接分析**；`crunch/lunge/idle/other/no_person` 行显示「未识别」，双击会载入单段分析页，手动选择动作即可（负样本请用**固定阈值**）。\n")
    lines.append("3. 也可以走**单段分析页**（浏览选择文件）或**实时分析页**（来源选「视频文件」）。做负样本/空镜对照时，**不要勾选自适应阈值**。\n")
    lines.append("4. **批量处理页**选择 `demo_assets/squat` 或 `demo_assets/pushup` 目录，选对应动作，一次跑完整组。\n")
    lines.append("### 命令行验证\n")
    lines.append("```\n.venv\\Scripts\\python.exe tools\\check_demo_assets.py\n```\n")
    lines.append("会对 18 条逐条跑 `MediaPipe → 角度 → 平滑 → 双阈值计数 → 分段评分`，写出 `validation.json` / `validation.csv`。\n")
    lines.append("## 使用原则（必须遵守）\n")
    lines.append("- 本库素材只用于**演示、测试与早期多人物/多场景检查**；不代表本项目拥有泛化能力，也不能把结果说成“准确率”。\n")
    lines.append("- **先选对动作配置**再分析；`crunch`/`lunge`/`idle`/`other` 是负样本，期望值见 `VALIDATION_REPORT.md`。\n")
    lines.append("- **负样本与空镜只用固定阈值**：自适应阈值在卷腹、开合跳、弓步、空健身房上都会误计（实测最高 10 次）。\n")
    lines.append("- 俯卧撑与引体向上共用肘角，互为跨配置误计（俯卧撑素材用引体配置也会计数）；演示时明确说明这是“手动选动作”的工具，不是自动分类器。\n")
    lines.append("- 不得把这些网络素材**直接当训练集**使用；若未来确需用于训练/微调，须单独评估授权、人物肖像与数据偏差，并记录来源。\n")
    lines.append("- 不得声称素材中人物/品牌为项目背书；不得将未修改的素材单独再分发到其他素材平台。\n")
    lines.append("## 答辩现场推荐\n")
    lines.append("见 `VALIDATION_REPORT.md` 第 7 节。最省事的 5 分钟主线：\n")
    lines.append("1. `squat/squat_01_woman_outdoor_side.mp4`（深蹲，固定阈值）→ 3 次，均分 91.4")
    lines.append("2. `pushup/pushup_01_man_beach_side.mp4`（俯卧撑，固定阈值）→ 7 次")
    lines.append("3. `idle/idle_01_woman_gym_standing.mp4`（任意配置，固定阈值）→ 0 次")
    lines.append("4. `crunch/crunch_01_woman_outdoor_mat.mp4`（任意配置，固定阈值）→ 0 次")
    lines.append("5. `no_person/empty_03_basketball_court_outdoor.mp4`（任意）→ 0 检出 0 计数\n")
    lines.append("需要换人/换场景时用 `squat_02`、`pushup_02/03`、`other_03`、`idle_02` 备份。\n")
    with open(os.path.join(ASSETS, "README.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines))


def main():
    manifest, validation, vmap = load()
    write_asset_sources(manifest, vmap)
    write_validation_report(manifest, validation, vmap)
    write_readme(manifest, vmap)
    print("written ASSET_SOURCES.md / VALIDATION_REPORT.md / README.md")


if __name__ == "__main__":
    main()
