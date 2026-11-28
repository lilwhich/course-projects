# 变更记录

格式遵循 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/)。

## [1.0.0] - 2026-11-28

首个入库版本。

### 新增

- 基于 faster-whisper 的本地离线转写，音频不出本机，不需要 API Key。
- 用 PyAV 直接解码，不依赖外部 ffmpeg 可执行文件。
- 双份输出：同名 `.txt`（纯文字）与同名 `.srt`（带时间轴字幕）。
- 提示词纠错：读取同目录 `提示词.txt` 作为识别上下文，写入人名、班级、专业术语可减少同音字错认；命令行 `--prompt` 优先。
- 批量处理：支持多文件、整个文件夹、通配符。
- 模型默认从 ModelScope（魔搭）下载，国内网络可用。
- 现场录音转写：`--mic` 参数录指定秒数的麦克风音频后直接转写。
- Windows 双击入口：`启动.bat`、`安装依赖.bat`。

### 已知限制

- 首次运行需联网下载模型权重，之后可全程断网。
- `av` 必须小于 19：av 19 删掉了 faster-whisper 依赖的 `metadata_errors` 参数，装最新版会报 `TypeError`。
- 无需显卡，CPU 即可运行；精度与速度随所选模型档位（tiny ~ large）变化。
