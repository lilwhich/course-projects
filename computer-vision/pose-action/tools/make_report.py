"""一键出报告：按清单把整条交付流水线跑完，产出一个自包含的交付目录。

清单为 JSON，列出要跑的素材与要生成的内容。设计成清单驱动，是为了让「报告是
怎么生成的」本身可复现、可审阅，而不是散落在一串手敲命令里。

清单字段：
    title        报告标题
    out_dir      交付目录（所有产物写到这里）
    batches[]    批量素材组：name / dir / config / cache / exclude? / adaptive?
    clips[]      单段素材：name / config / cache? / adaptive? / raw_dir? / truth?
    steps        开关：batch / clip / video / heatmap / compare / fatigue /
                       dashboard / visual / overview

产生的目录结构：
    <out_dir>/
      batches/<name>/            批量汇总表、网格图、逐次表目录
      clips/<name>/              单段逐次表、评分曲线、成片、证据图、对比卡、疲劳趋势
      actions_overview.html      动作总览（已接入动作的参数、成绩与局限）
      dashboard.html             汇总看板（表）
      visual_report.html         可视化报告（图）
      index.md                   交付说明与产物索引
      run.log                    完整运行日志

用法（项目根目录）：
    .venv\\Scripts\\python.exe tools\\make_report.py --manifest configs/report_manifest.json
    .venv\\Scripts\\python.exe tools\\make_report.py --manifest <清单> --only video,heatmap
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = sys.executable
ALL_STEPS = ("batch", "clip", "video", "heatmap", "compare", "fatigue",
             "dashboard", "visual", "overview")


class Runner:
    def __init__(self, log_path: str) -> None:
        self.log = open(log_path, "w", encoding="utf-8")
        self.failures: list[tuple[str, str]] = []

    def run(self, tag: str, args: list[str], cwd: str = ROOT) -> bool:
        line = f"\n$ {' '.join(args)}"
        print(f"[{tag}] {' '.join(os.path.basename(a) for a in args)}", flush=True)
        self.log.write(line + "\n")
        self.log.flush()
        proc = subprocess.run(args, cwd=cwd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace")
        out = (proc.stdout or "") + (proc.stderr or "")
        self.log.write(out + "\n")
        self.log.flush()
        if proc.returncode != 0:
            tail = "\n".join(out.strip().splitlines()[-6:])
            print(f"  ! 失败（exit {proc.returncode}）：{tail}")
            self.failures.append((tag, tail))
            return False
        tail = [ln for ln in out.strip().splitlines() if ln.strip()][-2:]
        for ln in tail:
            print(f"  {ln}")
        return True

    def close(self) -> None:
        self.log.close()


def main() -> int:
    parser = argparse.ArgumentParser(description="一键出报告")
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--only", default=None, help="只跑指定步骤，逗号分隔")
    parser.add_argument("--skip", default=None, help="跳过指定步骤，逗号分隔")
    args = parser.parse_args()

    with open(args.manifest, encoding="utf-8") as fh:
        plan = json.load(fh)
    out_dir = os.path.join(ROOT, plan["out_dir"])
    os.makedirs(out_dir, exist_ok=True)

    steps = set(plan.get("steps", ALL_STEPS))
    if args.only:
        steps &= {s.strip() for s in args.only.split(",") if s.strip()}
    if args.skip:
        steps -= {s.strip() for s in args.skip.split(",") if s.strip()}
    order = [s for s in ALL_STEPS if s in steps]

    runner = Runner(os.path.join(out_dir, "run.log"))
    started = time.perf_counter()
    produced: list[str] = []
    print(f"步骤顺序：{' → '.join(order)}")

    def tool(name: str) -> str:
        return os.path.join(ROOT, "tools", name)

    # ---- 批量素材组
    for item in plan.get("batches", []):
        name = item["name"]
        batch_dir = os.path.join(out_dir, "batches", name)
        if "batch" in steps:
            cmd = [PY, "-u", tool("verify_stage6.py"), "--config",
                   os.path.join(ROOT, item["config"]), "--batch",
                   os.path.join(ROOT, item["dir"]), "--out-dir", batch_dir]
            if item.get("cache"):
                cmd += ["--cache", os.path.join(ROOT, item["cache"])]
            if item.get("exclude"):
                cmd += ["--exclude", os.path.join(ROOT, item["exclude"])]
            if item.get("adaptive"):
                cmd += ["--adaptive"]
            runner.run(f"batch:{name}", cmd)
        if "dashboard" in steps:
            produced.append(os.path.join(batch_dir, "..", name))

    # ---- 单段素材
    clip_summaries: list[dict] = []
    for item in plan.get("clips", []):
        name = item["name"]
        raw_dir = item.get("raw_dir", "data/raw")
        video = os.path.join(ROOT, raw_dir, f"{name}.mp4")
        clip_dir = os.path.join(out_dir, "clips", name)
        os.makedirs(clip_dir, exist_ok=True)
        adaptive = bool(item.get("adaptive"))
        config = os.path.join(ROOT, item["config"])
        cache = os.path.join(ROOT, item["cache"]) if item.get("cache") else None

        if "clip" in steps:
            cmd = [PY, "-u", tool("verify_stage6.py"), "--config", config,
                   "--out-dir", clip_dir]
            if adaptive:
                cmd += ["--adaptive"]
            if cache:
                cmd += ["--cache", cache]
            cmd.append(video)
            runner.run(f"clip:{name}", cmd)
            produced.append(os.path.join(clip_dir, f"{name}_quality.png"))

        if "video" in steps:
            cmd = [PY, "-u", tool("render_analysis_video.py"), "--video", video,
                   "--config", config, "--out", os.path.join(clip_dir, f"{name}_analysis.mp4")]
            if adaptive:
                cmd += ["--adaptive"]
            if cache:
                cmd += ["--cache", cache]
            runner.run(f"video:{name}", cmd)
            produced.append(os.path.join(clip_dir, f"{name}_analysis.mp4"))

        if "heatmap" in steps:
            cmd = [PY, "-u", tool("make_confidence_heatmap.py"), "--config", config,
                   "--out", os.path.join(clip_dir, f"{name}_confidence.png")]
            if cache:
                cmd += ["--video", video, "--cache", cache]
            else:
                csv_path = os.path.join(ROOT, "data", "processed", raw_dir.split("/")[-1],
                                        f"{name}_landmarks.csv")
                cmd += ["--csv", csv_path]
            runner.run(f"heatmap:{name}", cmd)
            produced.append(os.path.join(clip_dir, f"{name}_confidence.png"))

        if "compare" in steps:
            cmd = [PY, "-u", tool("make_compare_card.py"), "--video", video,
                   "--config", config, "--out", os.path.join(clip_dir, f"{name}_compare.mp4")]
            if adaptive:
                cmd += ["--adaptive"]
            if cache:
                cmd += ["--cache", cache]
            runner.run(f"compare:{name}", cmd)
            produced.append(os.path.join(clip_dir, f"{name}_compare.mp4"))

        if "fatigue" in steps:
            reps = os.path.join(clip_dir, f"{name}_reps{'_adaptive' if adaptive else ''}.csv")
            if os.path.isfile(reps):
                runner.run(f"fatigue:{name}",
                           [PY, "-u", tool("make_fatigue_trend.py"), reps,
                            "--out-dir", clip_dir])
                produced.append(os.path.join(clip_dir, f"{name}_fatigue.png"))

        clip_summaries.append({"name": name, "adaptive": adaptive,
                               "config": os.path.relpath(config, ROOT)})

    # ---- 计数统计（若清单给了真值文件）
    if "clip" in steps and plan.get("truth"):
        items = []
        for item in plan.get("clips", []):
            if item.get("truth", True):
                items += ["--clip", f'{item["name"]}:{item["config"]}']
        if items:
            runner.run("count_statistics",
                       [PY, "-u", tool("count_statistics.py"),
                        "--cache", os.path.join(ROOT, plan.get("stats_cache",
                                                               "data/processed/sample/landmarks_cache")),
                        "--truth", os.path.join(ROOT, plan["truth"]),
                        "--out", os.path.join(out_dir, "count_stats.csv")] + items)
            produced.append(os.path.join(out_dir, "count_stats.csv"))

    # ---- 看板
    if "dashboard" in steps:
        cmd = [PY, "-u", tool("make_dashboard.py"), "--title", plan["title"],
               "--out", os.path.join(out_dir, "dashboard.html")]
        for item in plan.get("batches", []):
            batch_dir = os.path.join(out_dir, "batches", item["name"])
            summary = os.path.join(batch_dir, f'{item["name"]}_quality_summary.csv')
            if os.path.isfile(summary):
                cmd += ["--summary", summary]
                reps_dir = os.path.join(batch_dir, f'{item["name"]}_reps')
                if os.path.isdir(reps_dir):
                    cmd += ["--reps-dir", reps_dir]
                grid = os.path.join(batch_dir, f'{item["name"]}_quality_grid.png')
                if os.path.isfile(grid):
                    cmd += ["--grid", grid]
        runner.run("dashboard", cmd)
        produced.append(os.path.join(out_dir, "dashboard.html"))

    # ---- 可视化报告（图形版，与看板互补）
    if "visual" in steps:
        runner.run("visual",
                   [PY, "-u", tool("make_visual_report.py"),
                    "--manifest", os.path.join(ROOT, args.manifest),
                    "--out", os.path.join(out_dir, "visual_report.html")])
        produced.append(os.path.join(out_dir, "visual_report.html"))

    # ---- 动作总览（配置、成绩与局限的横向对照）
    if "overview" in steps:
        runner.run("overview",
                   [PY, "-u", tool("make_actions_overview.py"),
                    "--out", os.path.join(out_dir, "actions_overview.html")])
        produced.append(os.path.join(out_dir, "actions_overview.html"))

    # ---- 交付说明
    elapsed = time.perf_counter() - started
    index = [
        f"# {plan['title']}",
        "",
        f"生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}    耗时 {elapsed:.1f} s",
        f"清单：`{os.path.relpath(os.path.join(ROOT, args.manifest), ROOT)}`",
        "",
        "## 步骤",
        "",
        "| 步骤 | 说明 |",
        "|---|---|",
        "| batch | 批量素材的逐次质量评分、汇总表、网格图 |",
        "| clip | 单段素材的逐次质量评分与曲线图 |",
        "| video | 带次数统计的成片（骨架 + 状态 + 计数 + 评分 + 角度曲线 + 尾卡） |",
        "| heatmap | 关键点置信度热力图 |",
        "| compare | 最好/最差单次并排慢放对比卡 |",
        "| fatigue | 组内疲劳趋势 |",
        "| dashboard | HTML 汇总看板（表：可排序、可筛选） |",
        "| visual | 可视化报告（图：角度曲线、逐次评分、等级构成、置信度热力、批量总览） |",
        "| overview | 动作总览（已接入动作的配置对照、实测成绩、计数精度与已知局限） |",
        "",
        "## 本次实际执行",
        "",
        f"- 步骤：{'、'.join(order) if order else '（无）'}",
        f"- 成功步骤：{len(produced)} 项产物已登记",
        f"- 失败：{len(runner.failures)} 项"
        + ("".join(f"\n  - `{tag}`：{msg}" for tag, msg in runner.failures) if runner.failures else ""),
        "",
        "## 产物",
        "",
    ]
    for path in produced:
        rel = os.path.relpath(path, out_dir)
        index.append(f"- `{rel}`")
    index += [
        "",
        "## 目录结构",
        "",
        "```",
        os.path.relpath(out_dir, ROOT) + "/",
        "  batches/<组名>/          批量汇总表、网格图、逐次表目录",
        "  clips/<段名>/            单段逐次表、曲线、成片、热力图、对比卡、疲劳趋势",
        "  count_stats.csv          计数统计（四种阈值/口径组合）",
        "  actions_overview.html     动作总览（配置对照·实测成绩·计数精度·已知局限）",
        "  dashboard.html           汇总看板（表，自包含，离线可开）",
        "  visual_report.html       可视化报告（图，自包含，离线可开）",
        "  run.log                  完整运行日志",
        "  index.md                 本文件",
        "```",
        "",
        "所有命令一律使用工程虚拟环境的解释器：`.venv\\Scripts\\python.exe`。",
    ]
    with open(os.path.join(out_dir, "index.md"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(index) + "\n")
    runner.close()

    print(f"\n耗时 {elapsed:.1f} s    失败 {len(runner.failures)} 项")
    print(f"交付目录：{os.path.relpath(out_dir, ROOT)}")
    print(f"说明文件：{os.path.relpath(os.path.join(out_dir, 'index.md'), ROOT)}")
    return 1 if runner.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
