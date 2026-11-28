# 架构说明

这份文档写给"接下这个项目的人"。读完应当能回答三个问题：数据怎么流动、改动该落在哪个文件、哪些地方不能随便动。

---

## 一、一句话架构

**每台机器在自己的进程里完成摄像头采集、手势识别和画面编码；网络上只传输"石头/剪刀/布"一个字符串和比分。浏览器只作显示终端。**

```
                        ┌──────────── 主机进程 ────────────┐
 摄像头 ──> GestureCamera ──> HostSession ──> aiohttp ──> 浏览器(127.0.0.1:8000)
              │  (线程)          │  (asyncio)      │
              │                  │                 └─ MJPEG /video、WebSocket /ws
              │                  └─ GameServer :9527  ──TCP──┐
              └─ JPEG 帧缓冲                                      │
                                                          {"t":"choice","g":"rock"}
                                                                  │
                        ┌──────────── 从机进程 ────────────┐        │
 摄像头 ──> GestureCamera ──> GuestSession <── GameClient :9527 <──┘
                                  └──> aiohttp ──> 浏览器(127.0.0.1:8000)
```

一回合全部网络流量不到 200 字节。

---

## 二、进程与线程模型

| 执行体 | 归属 | 职责 | 注意事项 |
|---|---|---|---|
| 摄像头线程 | `vision.GestureCamera` | `cap.read()` → MediaPipe 推理 → 叠加绘制 → JPEG 编码 | 全程不阻塞事件循环；`_lock` 保护帧缓冲 |
| asyncio 主循环 | `main.app_main` | aiohttp 服务、TCP 联机、回合状态机 | 所有状态变更都在这里发生 |
| Tkinter 主线程 | `launcher` | 启动面板（选角色 / 填地址） | 选完即 `destroy()`，之后才进 asyncio，两者不共存 |

**跨线程边界只有一个**：`GestureCamera` 的读写方法。它暴露给事件循环的都是普通方法或属性，内部用 `threading.Lock` 保护。因此不要在摄像头线程里直接改 `session` 的任何字段。

---

## 三、模块职责

| 文件 | 负责 | 明确不负责 |
|---|---|---|
| `main.py` | 参数/面板 → 配置 → 组装相机、会话、联机、Web 服务 → 起事件循环 | 不含任何游戏规则 |
| `entry_host.py` / `entry_guest.py` | 固定角色入口，只调 `main.run(role=...)` | 不重复业务逻辑 |
| `rps/vision.py` | 抓帧、21 关键点、手势判定、稳定帧过滤、JPEG 编码、冻结检测 | 不关心回合与比分 |
| `rps/game.py` | 回合状态机、胜负判定、比分、快照结构 | 不碰 socket，不认识 IP |
| `rps/net.py` | TCP 行分隔 JSON、握手、断线重连 | 不解析业务语义 |
| `rps/server.py` | 路由、MJPEG 推流、WebSocket 广播、静态资源定位 | 不产生游戏状态，只转发 `snapshot()` |
| `rps/launcher.py` | Tkinter 面板、本机 IP 枚举、置顶 | 不启动服务 |
| `web/` | 渲染 `snapshot()`，发 `ready` 指令 | 不认识 Python；不知道对手 IP |

依赖方向是单向的：`main → {game, net, server, launcher} → vision`。`game` 不 import `net`，`net` 不 import `server`，因此任何一层都可以单独测试（`tools/` 里正是这么做的）。

---

## 四、联机协议

TCP，UTF-8，**一行一个 JSON**，`\n` 结尾。单条上限 64 KB。

### 消息表

| `t` | 方向 | 字段 | 含义 |
|---|---|---|---|
| `hello` | 从机 → 主机 | `name` | 连接后的第一句，报名字（截断 16 字） |
| `welcome` | 主机 → 从机 | `name` | 回主机自己的名字 |
| `ready` | 从机 → 主机 | `v: bool` | 准备 / 取消准备 |
| `round_start` | 主机 → 从机 | `round`, `seconds` | 新回合开始，从收到此刻起自行倒计时 |
| `choice` | 双向 | `g` | 己方定格的手势：`rock` / `scissors` / `paper` / `none` |
| `state` | 主机 → 从机 | `s` | 全量快照，从机据此镜像整个界面 |

主机→从机的 `state` 是**唯一的状态真相**。从机不自己算比分、不自己判胜负，只做视角翻转（主机的 `me` 即本机的 `peer`）。

### 时序

```
从机                         主机
 │── hello{name} ───────────>│
 │<───────── welcome{name} ──│
 │<───────── state(lobby) ───│
 │── ready{v:true} ─────────>│
 │                           │  双方都准备 → 起回合
 │<── round_start{3.0} ──────│  两边各自 sleep(3.0)
 │        (3 秒倒计时)        │
 │── choice{g} ─────────────>│  主机先定格，只把自己的拳发出去
 │<───────── choice{g} ──────│  主机收齐后才回发
 │<───────── state(reveal) ──│  比分与结果都在这里
```

### 超时约定

| 项 | 值 | 常量 |
|---|---|---|
| 倒计时 | 3.0 s | `game.COUNTDOWN` |
| 等待对方定格的最长宽限 | 2.0 s | `game.LOCK_GRACE`（超时按 `none` 处理） |
| 揭晓展示 | 3.2 s | `game.REVEAL_HOLD` |
| 读超时 | 120 s | `net.GameServer._handle` |

---

## 五、回合状态机

主机是唯一权威。从机只跟随，收到 `state` 就整块覆盖本地视图。

```
waiting ──对手接入──> lobby ──双方 ready──> countdown ──3s──> locked ──收到对方 choice──> reveal
   ^                    ^                                          │                        │
   │                    └────────── 3.2s 后自动回到 lobby ─────────┴────────────────────────┘
   └──对手断开──────────────────────────────────────────────────────┘
```

| 状态 | 谁在等 | 界面表现 |
|---|---|---|
| `waiting` | 主机等 TCP 连接 | 显示本机地址，提示对手填入 |
| `lobby` | 等双方点准备 | 准备按钮可点 |
| `countdown` | 等 3 秒走完 | 大数字倒计时 |
| `locked` | 本机已定格，等对方 | 己方手势已固定显示 |
| `reveal` | 展示结果 | 两边手势 + 胜负 + 比分变化 |

`void`（双方都没出手）不计分，直接回到 lobby。

---

## 六、关键设计决策

### 为什么不传视频

传视频要解决编码、带宽、抖动缓冲三个问题，每个都会把延迟推到几百毫秒。而石头剪刀布只需要"倒计时归零那一刻的手势"这一个符号。把它算在本地，网络上就只剩几十字节。代价是**两端必须各自有一份能跑 MediaPipe 的 Python 环境**，这也是为什么要打包成 exe。

### 为什么用"距离比"判手指

指尖的 y 坐标会随手抬高、手翻转而改变，不可靠。改为比较两个距离：

```
ratio = |指尖 − 手腕| / |指节(MCP) − 手腕|
ratio > 1.08  →  该手指伸直
```

这是相似变换下的不变量，所以手正着、斜着、远近都成立。阈值取 1.08 是在"握拳时拇指偶翘"和"伸直但没完全张开"之间取的折中。

### 为什么倒计时不用绝对时钟

两台机器的系统时间可能差几秒。主机只发"3.0 秒后开局"，两边各从**收到消息那一刻**开始数。误差等于单程网络延迟，局域网与 Tailscale 下都在几十毫秒，小于人类的反应精度。

### 防偷看做了两层

1. **主机侧**：`HostSession.broadcast_state()` 在己方已定格、对方未定格（`phase == locked and peer choice is None`）时，把快照里的 `me.choice` 抹成 `None` 再发。
2. **从机侧**：`GuestSession._adopt()` 在己方尚未定格时，主动把对方的手势丢弃不显示。

两层都必要：第一层防主机泄露，第二层防网络乱序或旧帧造成的短暂可见。

### 为什么网页不走 HTTPS

浏览器只在"安全上下文"（HTTPS 或 localhost）下允许用摄像头。本方案里网页根本不需要摄像头，只做显示，所以把 HTTP 服务**只绑 `127.0.0.1`** 就天然满足安全上下文，不需要证书。对外只开 TCP 9527 一个端口。

---

## 七、前端快照字段

`snapshot()` 是整个 UI 的数据契约，改字段要同步改 `web/app.js`：

| 字段 | 类型 | 说明 |
|---|---|---|
| `role` | `host`/`guest` | 决定顶栏显示什么 |
| `connected` | bool | 是否已与对手连通 |
| `phase` | 见状态机 | 决定按钮可用性与倒计时显示 |
| `round` | int | 第几回合 |
| `countdownMs` / `countdownTotalMs` | int | 剩余与总时长，前端据此画环 |
| `me` / `peer` | object | 各含 `name` `score` `ready` `choice` |
| `result` | object/null | `{winner: me\|peer\|draw\|void, me, peer}` |
| `toast` | str | 一行提示文案 |
| `live` | str | 当前实时识别到的手势（画面角标用） |
| `fps` | float | 识别帧率 |
| `camOk` / `camError` / `camFrozen` | bool/str/bool | 摄像头健康度，用于遮罩提示 |
| `advertise` | object/null | 主机的 `{ip, port}`，显示在顶栏供对方抄写 |

Push 频率 10 Hz（`server.websocket` 里 `await asyncio.sleep(0.1)`）。

---

## 八、接力指引：想改什么，动哪里

| 需求 | 改这里 | 备注 |
|---|---|---|
| 加"蜥蜴 / 斯波克" | `vision.GESTURE_*` + `vision.classify()` + `game.BEATS` + 前端图标 | 判定表与前端 `ICON` 映射两处都要加 |
| 调识别灵敏度 | `vision.FINGER_RATIO`（默认 1.08）、`vision.MIN_TIP_REACH`（默认 0.12）、`stable_frames`（默认 5） | 更灵敏就降阈值；更稳就加帧数，代价是延迟 |
| 提高识别精度 | `vision.py` 里 `model_complexity=0` → `1` | 帧耗时约翻三倍，`0` 在 480p 下约 16 ms |
| 改倒计时 / 揭晓时长 | `game.COUNTDOWN`、`game.LOCK_GRACE`、`game.REVEAL_HOLD` | 前端从快照读，无需改 JS |
| 改端口 | `main.py` 的默认 `--game-port` / `--web-port` | 面板显示会自动跟随 |
| 换成别的识别算法 | 只需让新类暴露 `current` / `fps` / `error` / `frozen` / `freeze()` / `reset()` / `get_jpeg()` | `game.py` 不依赖 MediaPipe |
| 加观战端 | `server.py` 加一条只读 WebSocket 路由，推 `state` 即可 | 注意别推 `me.choice` 提前泄露 |
| 加录像回放 | `vision.py` 的帧缓冲改环形队列，定格时落盘 | 现在是单帧缓冲，要扩成队列 |
| 换前端框架 | `web/` 整个替换，只要消费同一套 `snapshot` 并向后端发 `{"t":"ready"}` | 协议不变 |
| 支持三人以上 | 把 `HostSession` 的 `peer` 单数字段改成 `players: dict` | 改动面较大，`net.GameServer` 的"单人房间"假设要一起换 |

---

## 九、踩过的坑（别重踩）

| 坑 | 现象 | 原因与解法 |
|---|---|---|
| `display:grid` 盖掉 `hidden` | 摄像头遮罩永远盖在画面上 | `[hidden]{display:none}` 优先级低，需显式写 `.cam-mask[hidden]{display:none}` |
| `numpy` 版本 | `import mediapipe` 报 `_ARRAY_API not found` | mediapipe 0.10.21 要求 `numpy<2`，requirements 里已钉死；`matplotlib` 会偷偷把 numpy 拉到 2.x，故同时钉 `matplotlib<3.10` |
| PyInstaller 找不到网页 | 打包版首页 500「web/index.html 缺失」 | 静态资源用 `--add-data "web;web"`，读取走 `server.web_root()` 里的 `sys._MEIPASS` 分支 |
| Tk 窗口被浏览器压住 | 双击后"没反应" | 全屏浏览器抢占前台。`launcher._raise_once()` 短暂置顶 1.4 秒解决 |
| 窗口高度算少 | 从机"开始对战"按钮被切掉 | Tk 的 `geometry` 要按控件总和留余量，改布局后必须实测截图 |
| 系统相机权限关闭 | 拿到灰底带锁的静止占位图 | `GestureCamera` 统计帧差，连续约 1.5 秒不变即 `frozen=True`，前端弹出去哪开权限的提示 |
| 测试桩属性不全 | 单测显示"定格阶段广播 0 条"，日志一条错都没有 | `snapshot()` 会读相机的 `fps`/`error`/`current`/`frozen`，测试替身少一个就抛 `AttributeError`，被 `broadcast_state` 的 `except` 吞掉。给替身补齐全部成员；该异常现已改为 `debug` 日志留痕 |
| 打包后首次启动慢 | 十秒黑屏 | `--onefile` 要先把 168 MB 解到临时目录，属正常，README 已注明 |

---

## 十、自检与构建

```bash
# 逻辑单测（无需摄像头）
.venv\Scripts\python.exe tools\check_syntax.py  # 全量语法检查，不加载依赖
.venv\Scripts\python.exe tools\test_logic.py    # 手势判定分支 + 胜负矩阵
.venv\Scripts\python.exe tools\test_host.py     # 比分累积 + 定格前不透拳

# 联机冒烟（需先起主机与从机两个进程；端口非默认时照传）
.venv\Scripts\python.exe tools\smoke_test.py --host-port 8000 --guest-port 8001

# 打包
build.bat                                        # 产出 dist/RPS-Host.exe、dist/RPS-Guest.exe
```

CI 见 `.github/workflows/ci.yml`：每次 push 自动跑语法检查与两个单测。
