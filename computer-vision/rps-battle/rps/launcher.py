"""图形化启动面板。

双击程序后先出这个小窗：选主机还是从机，从机填一个 IP 就走。
窗口关闭时返回配置字典，由 main 接管后续流程。
"""

from __future__ import annotations

import socket
import tkinter as tk
from tkinter import messagebox

BG = "#0b0d12"
CARD = "#151922"
FG = "#e8ecf4"
MUTED = "#7b8496"
ACCENT = "#ff5b5b"
ACCENT2 = "#4d8dff"
LINE = "#242a36"

DEFAULT_GAME_PORT = 9527


def _raise_once(root: tk.Tk) -> None:
    """短暂置顶，避免被全屏浏览器盖住，让人以为程序没启动。"""
    try:
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
        root.after(1400, lambda: root.attributes("-topmost", False))
    except Exception:
        pass


def local_ips() -> list[str]:
    """列出本机所有可用的 IPv4 地址（含 Tailscale 的 100.x 虚拟地址）。"""
    ips: list[str] = []

    def add(ip: str) -> None:
        if ip and not ip.startswith("127.") and ip not in ips:
            ips.append(ip)

    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("223.5.5.5", 80))
        add(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            add(info[4][0])
    except Exception:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            add(ip)
    except Exception:
        pass
    if not ips:
        ips = ["127.0.0.1"]
    return ips


class Launcher:
    def __init__(self, game_port: int = DEFAULT_GAME_PORT):
        self.result: dict | None = None
        self.game_port = game_port

        self.root = tk.Tk()
        self.root.title("石头剪刀布 · 对战")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self.root.geometry("460x660")
        self._center(460, 660)
        self.root.protocol("WM_DELETE_WINDOW", self._cancel)
        _raise_once(self.root)

        self._build()

    def _center(self, w: int, h: int) -> None:
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(20, (sh - h) // 2 - 30)}")

    def _build(self) -> None:
        wrap = tk.Frame(self.root, bg=BG, padx=34, pady=28)
        wrap.pack(fill="both", expand=True)

        tk.Label(wrap, text="石头 · 剪刀 · 布", bg=BG, fg=FG,
                 font=("Microsoft YaHei UI", 21, "bold")).pack(anchor="w")
        tk.Label(wrap, text="两台电脑 · 摄像头实时对战", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 10)).pack(anchor="w", pady=(4, 22))

        # 昵称
        tk.Label(wrap, text="你的名字", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        self.name_var = tk.StringVar(value="玩家")
        tk.Entry(wrap, textvariable=self.name_var, bg=CARD, fg=FG, relief="flat",
                 insertbackground=FG, font=("Microsoft YaHei UI", 12),
                 highlightthickness=1, highlightbackground=LINE,
                 highlightcolor=ACCENT2).pack(fill="x", ipady=8, pady=(6, 18))

        # 主机按钮
        self.host_btn = self._button(wrap, "创建对局（我是主机）", ACCENT, "#ffffff",
                                     self._as_host)
        self.host_btn.pack(fill="x", ipady=11, pady=(0, 8))

        # 本机地址：主地址大字，其余网卡小字，避免一堆 IP 让人无从下手
        ipbox = tk.Frame(wrap, bg=BG)
        ipbox.pack(anchor="w", fill="x", pady=(0, 16))
        tk.Label(ipbox, text="本机地址 · 报给对面填", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        self.ip_main = tk.Label(ipbox, text="", bg=BG, fg="#7ee2b8",
                                font=("Consolas", 17, "bold"))
        self.ip_main.pack(anchor="w", pady=(2, 0))
        self.ip_alt = tk.Label(ipbox, text="", bg=BG, fg="#4e5771", justify="left",
                               wraplength=390, font=("Consolas", 8))
        self.ip_alt.pack(anchor="w")

        # 分割线
        tk.Frame(wrap, bg=LINE, height=1).pack(fill="x", pady=(0, 16))

        # 加入
        tk.Label(wrap, text="对方主机的地址", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        row = tk.Frame(wrap, bg=BG)
        row.pack(fill="x", pady=(6, 10))
        self.ip_var = tk.StringVar(value="")
        tk.Entry(row, textvariable=self.ip_var, bg=CARD, fg=FG, relief="flat",
                 insertbackground=FG, font=("Consolas", 12),
                 highlightthickness=1, highlightbackground=LINE,
                 highlightcolor=ACCENT2).pack(side="left", fill="x", expand=True, ipady=8)
        tk.Label(row, text=":", bg=BG, fg=MUTED,
                 font=("Consolas", 12)).pack(side="left", padx=6)
        self.port_var = tk.StringVar(value=str(self.game_port))
        tk.Entry(row, textvariable=self.port_var, width=6, bg=CARD, fg=FG, relief="flat",
                 insertbackground=FG, font=("Consolas", 12),
                 highlightthickness=1, highlightbackground=LINE,
                 highlightcolor=ACCENT2).pack(side="left", ipady=8)

        self._button(wrap, "加入对局（我是从机）", ACCENT2, "#ffffff",
                     self._as_guest).pack(fill="x", ipady=11, pady=(0, 14))

        tk.Label(wrap, text="同一网络可直接连；连不通就装 Tailscale，用它的 100.x 地址。",
                 bg=BG, fg="#59627a", justify="left", wraplength=390,
                 font=("Microsoft YaHei UI", 8)).pack(anchor="w")

        # 进入即把本机地址亮出来，省得用户去翻设置
        ips = local_ips()
        self.ip_main.config(text=ips[0])
        if len(ips) > 1:
            self.ip_alt.config(text="其他网卡：" + " · ".join(ips[1:]))

    def _button(self, parent, text, bg, fg, cmd) -> tk.Label:
        lbl = tk.Label(parent, text=text, bg=bg, fg=fg, cursor="hand2",
                       font=("Microsoft YaHei UI", 11, "bold"))
        lbl.bind("<Button-1>", lambda _e: cmd())
        lbl.bind("<Enter>", lambda _e: lbl.config(bg=_shade(bg, 1.12)))
        lbl.bind("<Leave>", lambda _e: lbl.config(bg=bg))
        return lbl

    # ---- 动作 ----

    def _name(self) -> str:
        return (self.name_var.get() or "玩家").strip()[:12] or "玩家"

    def _as_host(self) -> None:
        self.result = {"role": "host", "host": None,
                       "game_port": self.game_port, "name": self._name()}
        self.root.destroy()

    def _as_guest(self) -> None:
        ip = (self.ip_var.get() or "").strip()
        if not ip:
            messagebox.showwarning("缺少地址", "请填写对方主机上显示的 IP 地址。")
            return
        try:
            port = int(self.port_var.get())
        except ValueError:
            messagebox.showwarning("端口无效", "端口应为数字，默认 9527。")
            return
        self.result = {"role": "guest", "host": ip,
                       "game_port": port, "name": self._name()}
        self.root.destroy()

    def _cancel(self) -> None:
        self.result = None
        self.root.destroy()

    def run(self) -> dict | None:
        self.root.mainloop()
        return self.result


def _shade(hex_color: str, factor: float) -> str:
    hex_color = hex_color.lstrip("#")
    r, g, b = (int(hex_color[i:i + 2], 16) for i in (0, 2, 4))
    clamp = lambda v: max(0, min(255, int(v * factor)))
    return f"#{clamp(r):02x}{clamp(g):02x}{clamp(b):02x}"


def run_launcher(game_port: int = DEFAULT_GAME_PORT) -> dict | None:
    return Launcher(game_port).run()


class JoinPrompt:
    """从机专用：只要一个地址就能开局。"""

    def __init__(self, game_port: int = DEFAULT_GAME_PORT):
        self.result: dict | None = None
        self.game_port = game_port

        self.root = tk.Tk()
        self.root.title("加入对局")
        self.root.configure(bg=BG)
        self.root.resizable(False, False)
        self._size(470, 545)
        self.root.protocol("WM_DELETE_WINDOW", self._cancel)

        wrap = tk.Frame(self.root, bg=BG, padx=34, pady=28)
        wrap.pack(fill="both", expand=True)

        tk.Label(wrap, text="加入对局", bg=BG, fg=FG,
                 font=("Microsoft YaHei UI", 20, "bold")).pack(anchor="w")
        tk.Label(wrap, text="填对方主机上显示的地址", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 10)).pack(anchor="w", pady=(4, 24))

        tk.Label(wrap, text="主机地址", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        self.ip_var = tk.StringVar(value="")
        ip_entry = tk.Entry(wrap, textvariable=self.ip_var, bg=CARD, fg=FG,
                            relief="flat", insertbackground=FG,
                            font=("Consolas", 17), justify="center",
                            highlightthickness=1, highlightbackground=LINE,
                            highlightcolor=ACCENT2)
        ip_entry.pack(fill="x", ipady=12, pady=(6, 18))
        ip_entry.focus_set()

        tk.Label(wrap, text="端口", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        self.port_var = tk.StringVar(value=str(self.game_port))
        tk.Entry(wrap, textvariable=self.port_var, bg=CARD, fg=FG, relief="flat",
                 insertbackground=FG, font=("Consolas", 13), justify="center",
                 highlightthickness=1, highlightbackground=LINE,
                 highlightcolor=ACCENT2).pack(fill="x", ipady=8, pady=(6, 18))

        tk.Label(wrap, text="你的名字", bg=BG, fg=MUTED,
                 font=("Microsoft YaHei UI", 9)).pack(anchor="w")
        self.name_var = tk.StringVar(value="玩家")
        tk.Entry(wrap, textvariable=self.name_var, bg=CARD, fg=FG, relief="flat",
                 insertbackground=FG, font=("Microsoft YaHei UI", 12),
                 highlightthickness=1, highlightbackground=LINE,
                 highlightcolor=ACCENT2).pack(fill="x", ipady=7, pady=(6, 24))

        btn = tk.Label(wrap, text="开始对战", bg=ACCENT2, fg="#ffffff", cursor="hand2",
                       font=("Microsoft YaHei UI", 12, "bold"))
        btn.pack(fill="x", ipady=12)
        btn.bind("<Button-1>", lambda _e: self._go())
        btn.bind("<Enter>", lambda _e: btn.config(bg=_shade(ACCENT2, 1.12)))
        btn.bind("<Leave>", lambda _e: btn.config(bg=ACCENT2))

        tk.Label(wrap, text="主机端双击 RPS-Host.exe，界面顶部会显示地址。",
                 bg=BG, fg="#59627a", font=("Microsoft YaHei UI", 8),
                 wraplength=400, justify="left").pack(anchor="w", pady=(14, 0))

        self.root.bind("<Return>", lambda _e: self._go())
        _raise_once(self.root)

    def _size(self, w: int, h: int) -> None:
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(20, (sh - h) // 2 - 40)}")

    def _go(self) -> None:
        ip = (self.ip_var.get() or "").strip()
        if not ip:
            messagebox.showwarning("缺少地址", "请填写对方主机上显示的 IP 地址。")
            return
        # 容忍「ip:端口」一起粘进来
        if ":" in ip and ip.count(":") == 1:
            ip, _, tail = ip.partition(":")
            if tail.isdigit():
                self.port_var.set(tail)
        try:
            port = int(self.port_var.get())
        except ValueError:
            messagebox.showwarning("端口无效", "端口应为数字，默认 9527。")
            return
        self.result = {"role": "guest", "host": ip, "game_port": port,
                       "name": (self.name_var.get() or "玩家").strip()[:12] or "玩家"}
        self.root.destroy()

    def _cancel(self) -> None:
        self.result = None
        self.root.destroy()

    def run(self) -> dict | None:
        self.root.mainloop()
        return self.result


def run_join_prompt(game_port: int = DEFAULT_GAME_PORT) -> dict | None:
    return JoinPrompt(game_port).run()
