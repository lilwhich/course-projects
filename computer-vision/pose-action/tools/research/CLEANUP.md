# 一次性调研脚本的临时依赖说明

`tools/research/` 下四个脚本由本会话的一次性调研产生，其输入源位于系统临时目录，**已随临时区清理删除**，直接运行会因缺少输入而失败。它们不是项目主链路的组成部分，可复跑条件如下。

| 脚本 | 缺失的输入 | 复现方式 |
|---|---|---|
| `unzip_ref.py` | `%TEMP%\mfc.zip` | 重新下载 `https://codeload.github.com/MichistaLin/mediapipe-Fitness-counter/zip/refs/heads/master` 存为 `%TEMP%\mfc.zip`。其产物已归档至 `reference/michistalin_fitness_counter/`，通常无需重跑 |
| `gh_probe.py` | 输出到 `%TEMP%\gh_report.txt` | 直接重跑即可（仅消耗 GitHub API 配额，未认证 60 次/小时） |
| `gh_fetch.py` | 运行期写 `%TEMP%` 中间文件 | 直接重跑即可 |
| `gh_find_videos.py` | 输出到 `%TEMP%\gh_videos.txt` | 直接重跑即可 |

项目主链路的脚本（`tools/verify_stage2.py`、`tools/verify_stage3.py`、`tools/check_env.py`、`tools/check_models.py`、`tools/probe_io.py`，以及 `tools/research/` 下的 `train_compare.py`、`squat_multivideo.py`、`squat_threshold_sweep.py`、`rule_vs_ml.py`、`make_confusions.py`、`check_datasets.py`、`diagnose_cross_source.py`、`analyze_material.py`、`bench_models.py`、`threshold_sweep.py`）**全部只读写项目目录内文件**，与临时区无关。
