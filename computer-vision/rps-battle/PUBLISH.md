# 发布到 GitHub

这份文档解决一件事：**源码进仓库，exe 进 Release**。照做即可，不需要额外理解。

---

## 一、为什么 exe 不能直接 push

| 事实 | 数值 |
|---|---|
| GitHub 单文件硬上限 | 100 MiB，超过直接拒绝推送 |
| 本项目 exe 体积 | 每个约 168 MB |
| GitHub Release 单个附件上限 | 2 GB |

168 MB 的 exe 既推不进仓库，也不该推：二进制一进 git 历史就永久留在那里，仓库体积翻倍且无法靠删除当前文件瘦身，之后每个 clone 的人都要拉这 336 MB。

所以仓库只放源码（约 200 KB），exe 作为 **Release 附件**分发。`dist/` 已在 `.gitignore` 中排除。

**不要用 Git LFS 托管这两个 exe**：免费额度是 1 GB 存储 + 1 GB/月流量，一次 clone 就吃掉三分之一，第二个人 clone 直接超限。Release 附件才是正解，没有流量计费。

---

## 二、首次推送

### 1. 在 GitHub 上建空仓库

网页打开 <https://github.com/new>，填仓库名（例如 `rps-battle`），**不要**勾选 "Add a README"、".gitignore"、"license"——本地已经有了，勾了会造成首次 push 冲突。

### 2. 本地初始化并推送

在项目根目录（`README.md` 所在那一层）执行：

```bash
git init -b main
git add -A
git commit -m "feat: 石头剪刀布双人实时对战 v1.0.0"
git remote add origin https://github.com/<你的用户名>/<仓库名>.git
git push -u origin main
```

推送前建议先自查将要提交什么：

```bash
git status --short          # 确认没有 .venv/ dist/ build/ 混进来
git ls-files | wc -l        # 文件数，正常在 20~30 个
```

如果 `git ls-files` 里出现 `dist/RPS-Host.exe`，说明 `.gitignore` 没生效，先执行 `git rm --cached -r dist` 再提交。

### 3. 打标签

```bash
git tag -a v1.0.0 -m "首个可玩版本"
git push origin v1.0.0
```

---

## 三、发布 exe（Release）

### 方式 A：网页上传（推荐，无需装任何工具）

1. 先生成校验单：

   ```bash
   .venv\Scripts\python.exe tools\release.py --version v1.0.0
   ```

   会在 `dist/` 下产出 `SHA256SUMS.txt` 和 `RELEASE_NOTES.md`。

2. 打开 `https://github.com/<用户名>/<仓库名>/releases/new`。
3. Tag 选刚推的 `v1.0.0`，标题填 `v1.0.0 · 可玩版本`。
4. 正文把 `dist/RELEASE_NOTES.md` 的内容粘进去。
5. 附件区把 `dist/RPS-Host.exe`、`dist/RPS-Guest.exe`、`dist/SHA256SUMS.txt` 三个文件拖进去。
6. 点 **Publish release**。

上传 336 MB 视网速约需数分钟，页面关掉会中断，耐心等进度条走完。

### 方式 B：命令行（装了 gh 才可用）

```bash
gh release create v1.0.0 dist/RPS-Host.exe dist/RPS-Guest.exe dist/SHA256SUMS.txt \
  --title "v1.0.0 · 可玩版本" --notes-file dist/RELEASE_NOTES.md
```

`gh` 未安装时，方式 A 完全等价。

---

## 四、接手的人怎么开始

别人 clone 之后的标准动作：

```bash
git clone https://github.com/<用户名>/<仓库名>.git
cd rps-battle

# 1) 装环境（需 Python 3.12，mediapipe 不支持 3.13）
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2) 自查，确认代码本身健康
.venv\Scripts\python.exe tools\check_syntax.py
.venv\Scripts\python.exe tools\test_logic.py
.venv\Scripts\python.exe tools\test_host.py

# 3) 跑起来
.venv\Scripts\python.exe main.py

# 4) 要 exe 就重新打包（不必依赖 Release 附件）
build.bat
```

**接力阅读顺序**：`README.md`（怎么玩）→ `ARCHITECTURE.md`（怎么改）→ `rps/game.py`（核心规则）→ `rps/vision.py`（识别）。

改动前先读 `ARCHITECTURE.md` 第八节「想改什么，动哪里」，第九节「踩过的坑」能省掉大半调试时间。

---

## 五、后续版本怎么发

```bash
# 改完代码
git add -A
git commit -m "fix: 剪刀识别在弱光下误判为石头"
git push

# 同步版本号：rps/__init__.py 的 __version__
# 更新 CHANGELOG.md，然后
git tag -a v1.0.1 -m "修复弱光识别"
git push origin v1.0.1
```

再去 Releases 页面按第三节流程传新 exe。旧版本 Release 保留不动，方便回退。

---

## 六、CI 会做什么

`.github/workflows/ci.yml` 在每次 push 与 PR 时于 `windows-latest` 上：

1. 装 `requirements.txt` 里的依赖；
2. 全量语法检查；
3. 跑手势判定与胜负矩阵单测；
4. 跑比分累积与防偷看单测。

不跑摄像头相关部分——GitHub 的 runner 没有摄像头，这部分只能本地验。

手动触发（Actions 页面点 `Run workflow`）时会额外构建两个 exe 并作为 artifact 上传，保留 7 天，用于验证"改了代码还能打包成功"。
