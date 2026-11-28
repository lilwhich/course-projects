"""生成发布附件：SHA256 校验单 + Release 正文。

用法：
    .venv\\Scripts\\python.exe tools\\release.py                 # 版本取 rps.__version__
    .venv\\Scripts\\python.exe tools\\release.py --version v1.0.0

产出（都在 dist/ 下）：
    SHA256SUMS.txt     校验单，可直接被 sha256sum -c 消费
    RELEASE_NOTES.md   Release 正文，粘到 GitHub 页面即可
"""
from __future__ import annotations

import argparse
import hashlib
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"

# 本项目收录在课程合集仓库的 computer-vision/rps-battle 子目录下
# 改了远端仓库就同步这一行，生成的下载链接才会对
REPO_SLUG = "lilwhich/course-projects"

TARGETS = [("RPS-Host.exe", "主机那台"), ("RPS-Guest.exe", "从机那台")]


def human_size(n: int) -> str:
    return f"{n / 1024 / 1024:.1f} MB"


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def collect() -> list[dict]:
    arts = []
    for name, role in TARGETS:
        p = DIST / name
        if not p.exists():
            print(f"缺少 {p.relative_to(ROOT)}，先跑 build.bat 打包")
            sys.exit(1)
        arts.append({"name": name, "role": role, "path": p,
                     "size": p.stat().st_size, "sha256": digest(p)})
    return arts


def write_sums(arts: list[dict]) -> Path:
    out = DIST / "SHA256SUMS.txt"
    lines = [f"{a['sha256']}  {a['name']}" for a in arts]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return out


def notes(version: str, arts: list[dict]) -> str:
    base = f"https://github.com/{REPO_SLUG}/releases/download/{version}"
    today = date.today().isoformat()
    rows = "\n".join(
        f"| `{a['name']}` | {a['role']} | {human_size(a['size'])} | "
        f"[下载]({base}/{a['name']}) |" for a in arts
    )
    sums = "\n".join(f"{a['sha256']}  {a['name']}" for a in arts)
    return f"""# 石头 · 剪刀 · 布 · 双人实时对战 {version}

两台电脑各接一个摄像头，隔着网络同时出手。网络上只传"石头/剪刀/布"一个词，
视频不出本机，单回合网络流量不到 200 字节。

发布日期：{today}

## 下载

| 文件 | 给谁 | 体积 | 链接 |
|---|---|---|---|
{rows}

主机先双击，把界面顶栏那串绿色地址报给对方；从机再双击，填进去。两个程序都**不需要安装 Python**。

## 校验（可选）

Windows 命令行执行：

```cmd
certutil -hashfile RPS-Host.exe SHA256
```

与下面的值比对：

```
{sums}
```

## 首次运行会遇到的三件事

1. Windows 弹"已保护你的电脑"→ 点 **更多信息 → 仍要运行**。程序未做代码签名，属正常提示。
2. 防火墙弹窗 → 勾选"专用网络" → **允许访问**。不点允许，对手连不进来。
3. 单文件首次启动要解包，等 5~10 秒才出画面，期间没有提示是正常的，别重复双击。

## 系统要求

- Windows 10 / 11，64 位
- 一个可用的摄像头
- 相机权限已开：`设置 → 隐私和安全性 → 相机 → 允许桌面应用访问相机`

## 已知限制

- 只识别单手；手距镜头超过约 1.2 米时判定会落到"无效"。
- 光线过暗识别率下降，正对光源效果最好。
- 无观战与回放；比分仅本次运行内累计。
- 未做代码签名，杀毒软件可能误报，加白名单即可。
"""


def main() -> int:
    try:
        from rps import __version__ as pkg_version
    except Exception:
        pkg_version = "v0.0.0"

    ap = argparse.ArgumentParser(description="生成发布附件与 Release 正文")
    ap.add_argument("--version", default=pkg_version, help=f"版本号，默认 {pkg_version}")
    args = ap.parse_args()

    arts = collect()
    sums_path = write_sums(arts)
    notes_path = DIST / "RELEASE_NOTES.md"
    notes_path.write_text(notes(args.version, arts), encoding="utf-8", newline="\n")

    print(f"版本     {args.version}")
    for a in arts:
        print(f"  {a['name']:<16} {human_size(a['size']):>9}  {a['sha256'][:16]}…")
    print(f"\n已生成：")
    print(f"  {sums_path.relative_to(ROOT)}")
    print(f"  {notes_path.relative_to(ROOT)}")
    print(f"""
下一步，二者选一：

A. 网页上传（无需额外工具）
   打开 https://github.com/{REPO_SLUG}/releases/new
   把 dist/RELEASE_NOTES.md 粘进正文，把下面三个文件拖进附件区：
     dist/RPS-Host.exe  dist/RPS-Guest.exe  dist/SHA256SUMS.txt

B. 命令行（需已装 gh 并登录）
   gh release create {args.version} dist/RPS-Host.exe dist/RPS-Guest.exe dist/SHA256SUMS.txt ^
     --title "{args.version}" --notes-file dist/RELEASE_NOTES.md
""")
    return 0


if __name__ == "__main__":
    sys.exit(main())
