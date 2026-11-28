# 石头 · 剪刀 · 布 · 双人实时对战

[![CI](https://github.com/lilwhich/rps-battle/actions/workflows/ci.yml/badge.svg)](https://github.com/lilwhich/rps-battle/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

> **只想玩**：去 Releases 下载两个 exe，双击即可，无需安装 Python。
> **想改代码**：先读 [ARCHITECTURE.md](ARCHITECTURE.md)，发布流程见 [PUBLISH.md](PUBLISH.md)。

两台电脑，各接自己的摄像头，隔着网络同时出手。网络里只传"石头/剪刀/布"这一个词，视频不出本机。

---

## 一、怎么玩

1. 双方各开一个程序，**主机**点"创建对局"，把屏幕上绿色的大字地址报给对方。
2. **从机**在地址栏填进去，点"加入对局"。
3. 浏览器自动打开对战界面，两边各点一次"准备好了"。
4. 三秒倒计时结束的那一瞬间，摄像头定格你的手势，两边同时揭晓。

一局打完自动回到准备状态，继续点下一回合。比分一直累计。

---

## 二、快速开始

### 打包版（两台电脑各放一个 exe）

到 **Releases** 页面下载（exe 不进 git 仓库，缘由见 [PUBLISH.md](PUBLISH.md) 第一节）：

| 文件 | 给谁 | 双击之后 |
|---|---|---|
| `RPS-Host.exe` | 主机那台 | 直接进对战界面，顶栏用绿色字显示本机地址 |
| `RPS-Guest.exe` | 从机那台 | 弹出地址输入框，填完即进 |

两个文件各约 168 MB。是同一个程序的两个入口，只拷需要的那一个即可。

不想下载、想自己构建，见下面「重新打包」。

**顺序**：主机先双击，把顶栏那串绿色地址报给对方；从机再双击，粘进去。

首次运行会遇到三件事：

1. Windows 弹"已保护你的电脑" → 点 **更多信息 → 仍要运行**。程序没做代码签名，属正常提示。
2. 防火墙弹窗 → 勾选"专用网络" → **允许访问**。不点允许，对手连不进来。
3. 单文件首次启动要解包，等 5~10 秒才出画面，期间没有任何提示是正常的。

### 源码版（一键脚本）

双击 **`一键安装并启动.bat`**。脚本自己找 Python 3.12、建虚拟环境、装依赖、启动。
首次约 5~10 分钟，之后直接秒开。

手动方式：

```bash
# 需要 Python 3.12（mediapipe 目前不支持 3.13）
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt -i https://mirrors.aliyun.com/pypi/simple
.venv\Scripts\python.exe main.py
```

也可以跳过面板直接指定角色：

```bash
python main.py --host                                  # 主机
python main.py --join 192.168.1.20 --name 我的名字      # 从机
python main.py --host --cam 1 --game-port 9527         # 指定摄像头和端口
```

### 重新打包

```bash
build.bat
```

产出 `dist\RPS-Host.exe` 与 `dist\RPS-Guest.exe`。首次约 4~8 分钟。

---

## 三、联机

对战只走 **TCP 9527** 一个端口，网页界面只在本机 `127.0.0.1` 上跑，不对外暴露。

### 情况 A：同一局域网

两台电脑连同一个路由器，主机面板上的 `192.168.x.x` 直接能用。

### 情况 B：校园网不同账户 / 跨网

学校网络常做客户端隔离，同网段也可能互相 ping 不通。用 **Tailscale** 打通：

1. 两台电脑都装 [Tailscale](https://tailscale.com/download)，登录**同一个账号**。
2. 两端的状态都变成 Connected 后，各自会得到一个 `100.x.x.x` 地址。
3. 主机面板上如果显示了 `100.x` 开头的地址，直接报给对方；
   没显示的话，从 Tailscale 托盘图标里抄那个 IP。
4. 从机填这个 `100.x` 地址，端口仍是 `9527`。

Tailscale 走 P2P 打洞，直连成功时延迟通常低于 30 ms。

### 连不上时的排查顺序

| 现象 | 原因 | 处理 |
|---|---|---|
| 从机一直"重连中" | 主机防火墙拦截 | 主机上允许该程序的专用网络访问 |
| 能 ping 通但连不上 | 校园网客户端隔离 | 改用 Tailscale |
| 主机面板没显示 100.x | Tailscale 未登录 | 检查托盘图标状态 |
| 网页打不开 | 端口被占用 | 程序会自动往后顺延一个端口，看地址栏实际端口 |

---

## 四、它是怎么做到的

### 不用浏览器摄像头

浏览器有硬性限制：非 HTTPS 页面禁止调用摄像头。本程序绕开了这条限制——
画面由 Python 直接抓取，浏览器只接收一路 JPEG 流用来显示。

所以**在浏览器里禁用摄像头，不影响对战**。真正的开关在 Windows 设置：
`隐私和安全性 → 相机 → 允许桌面应用访问相机`。这里关掉了，程序才会报"摄像头打不开"。

### 识别

MediaPipe Hands 取 21 个手部关键点，用**指尖到手腕的距离**与**指节到手腕的距离**做比值判断手指是否伸直，阈值 1.08。这个判据不受手的旋转和位置影响。

| 判定 | 条件 |
|---|---|
| 布 | 食指、中指、无名指、小指全部伸直 |
| 剪刀 | 食指中指伸直，无名指小指弯曲 |
| 石头 | 四指全部弯曲（拇指翘起也算） |
| 无效 | 其余组合，本回合按"未出手"处理 |

连续 5 帧判定一致才算"稳定"，倒计时归零时取这个稳定值定格。

### 同步

主机是权威方，维护比分和回合。从机只跟随主机广播的状态。

倒计时不用绝对时钟同步——主机发一句"三秒后开局"，两边各自从收到的那一刻开始数。局域网与 Tailscale 下单程延迟都在几十毫秒内。

### 为什么不能偷看

主机在收到从机的出拳之前，**不会把自己的出拳广播出去**。两边都定格了才一起揭晓。想赢只能靠猜。

---

## 五、目录

```
rps-battle/
├── main.py              入口：参数解析、组装各模块、起服务
├── entry_host.py        RPS-Host.exe 的入口
├── entry_guest.py       RPS-Guest.exe 的入口
├── rps/
│   ├── vision.py        摄像头线程 + MediaPipe 识别 + JPEG 编码
│   ├── game.py          回合状态机（主机权威 / 从机跟随）
│   ├── net.py           TCP 行分隔 JSON 联机
│   ├── server.py        本地 Web：页面、MJPEG 视频流、WebSocket
│   └── launcher.py      Tkinter 面板（角色选择 / 地址输入）
├── web/                 前端界面
├── tools/
│   ├── check_syntax.py  全量语法检查
│   ├── test_logic.py    手势判定分支 + 胜负矩阵
│   ├── test_host.py     比分累积 + 防偷看
│   ├── smoke_test.py    联机冒烟（模拟双方跑完一回合）
│   └── release.py       生成 SHA256 校验单与 Release 正文
├── .github/workflows/   CI：语法检查 + 单测（手动触发可打包）
├── build.bat            打包脚本（一次产出两个 exe）
├── 一键安装并启动.bat     源码版一键装环境并运行
├── ARCHITECTURE.md      架构、协议、状态机、接力指引
├── PUBLISH.md           推 GitHub 与发布 exe 的完整步骤
├── CHANGELOG.md         变更记录
└── requirements.txt
```

自检（提交前跑一遍，CI 做的也是这三件）：

```bash
.venv\Scripts\python.exe tools\check_syntax.py  # 全量语法检查
.venv\Scripts\python.exe tools\test_logic.py    # 手势判定 + 胜负矩阵
.venv\Scripts\python.exe tools\test_host.py     # 比分累积 + 防偷看
```

---

## 六、已知限制

- **相机权限**：Windows 把相机权限关掉时，程序拿到的是系统给的占位图（深灰底上一个锁），画面完全不动。界面上会直接提示，按提示去 `设置 → 隐私和安全性 → 相机` 打开「允许桌面应用访问相机」即可。
- 只认**单手**。两只手入镜时，取画面里第一只。
- 手离镜头太远（超过约 1.2 米）关键点会飘，判定会掉到"无效"。
- 光线太暗时识别率明显下降，正对光源效果最好。
- 没有观战和回放。比分只在本次对局内累计，关掉即清零。
- 浏览器关掉后，程序会在 2 分钟后自行退出；也可以点界面上的「退出程序」。

---

## 七、接手与发布

这个项目按"换个人也能接着改"的标准整理，三份文档各管一段：

| 文档 | 什么时候看 |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | 想知道数据怎么流动、改某个功能该动哪个文件、哪些坑踩过 |
| [PUBLISH.md](PUBLISH.md) | 要推到 GitHub、要发新版本、要传 exe |
| [CHANGELOG.md](CHANGELOG.md) | 想确认某个版本改了什么 |

三条约定：

1. **exe 不进 git**。单文件超 GitHub 的 100 MiB 上限，一律走 Release 附件；`dist/` 已在忽略列表里。
2. **发布前跑自检**。`check_syntax` + 两个单测全绿再打 tag，CI 会复核一遍。
3. **改判定阈值只动 `rps/vision.py` 顶部的 `FINGER_RATIO`**，别把裸数字写回函数体。
