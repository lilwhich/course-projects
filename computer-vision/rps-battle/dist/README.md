# dist —— 打包产物

这个目录**不进 git**。里面的两个 exe 各约 168 MB，超过 GitHub 单文件 100 MiB 的上限，
推不上去，也不该进版本历史。

需要可执行文件，两条路：

## 一、下载现成的

到仓库的 **Releases** 页面取最新版本：

```
RPS-Host.exe     主机那台
RPS-Guest.exe    从机那台
SHA256SUMS.txt   校验单，可选
```

## 二、自己构建

```bat
build.bat
```

约 4~8 分钟，产出 `dist\RPS-Host.exe` 与 `dist\RPS-Guest.exe`。
构建后如需发布，再跑：

```bat
.venv\Scripts\python.exe tools\release.py
```

会生成 `SHA256SUMS.txt` 与 `RELEASE_NOTES.md`，上传步骤见 `../PUBLISH.md`。
