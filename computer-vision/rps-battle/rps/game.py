"""对局状态机。

主机（host）掌握权威状态：比分、回合、倒计时起点、胜负判定。
从机（guest）只跟随主机广播的状态，并在本地独立跑倒计时。

防偷看的关键：主机在收到从机的出拳之前，绝不广播自己的出拳。
两边都定格之后，才一起揭晓。
"""

from __future__ import annotations

import asyncio
import logging
import time

from . import vision

log = logging.getLogger("rps.game")

COUNTDOWN = 3.0      # 倒计时秒数
LOCK_GRACE = 2.0     # 等对方出拳的最长宽限
REVEAL_HOLD = 3.2    # 揭晓展示时长

PHASE_WAITING = "waiting"      # 等对手连接
PHASE_LOBBY = "lobby"          # 已连接，等双方点准备
PHASE_COUNTDOWN = "countdown"  # 倒计时中
PHASE_LOCKED = "locked"        # 本机已定格，等对方
PHASE_REVEAL = "reveal"        # 揭晓

BEATS = {vision.ROCK: vision.SCISSORS,
         vision.SCISSORS: vision.PAPER,
         vision.PAPER: vision.ROCK}


def judge(a: str, b: str) -> str:
    """返回 'a' / 'b' / 'draw' / 'void'。"""
    if a == vision.NONE and b == vision.NONE:
        return "void"
    if a == vision.NONE:
        return "b"
    if b == vision.NONE:
        return "a"
    if a == b:
        return "draw"
    return "a" if BEATS[a] == b else "b"


class BaseSession:
    role = "base"

    def __init__(self, cam: vision.GestureCamera, name: str = "玩家"):
        self.cam = cam
        self.name = name
        self.round = 0
        self.score = {"me": 0, "peer": 0}
        self.phase = PHASE_WAITING
        self.ready = {"me": False, "peer": False}
        self.choice = {"me": None, "peer": None}     # None=未出，'none'=出了但没识别到
        self.result = None                            # {'winner','me','peer'}
        self.toast = "等待对手接入…"
        self.connected = False
        self.peer_name = "对手"
        self.countdown_end: float | None = None
        self.advertise: dict | None = None            # 主机把自己地址挂在这里
        self.send = None                              # 由 net 层注入：async def send(dict)

    # ---- 对外视图 ----

    def snapshot(self) -> dict:
        remain = 0
        if self.countdown_end is not None:
            remain = max(0, int((self.countdown_end - time.monotonic()) * 1000))
        return {
            "role": self.role,
            "connected": self.connected,
            "phase": self.phase,
            "round": self.round,
            "countdownMs": remain,
            "countdownTotalMs": int(COUNTDOWN * 1000),
            "me": {"name": self.name, "score": self.score["me"],
                   "ready": self.ready["me"], "choice": self.choice["me"]},
            "peer": {"name": self.peer_name, "score": self.score["peer"],
                     "ready": self.ready["peer"], "choice": self.choice["peer"]},
            "result": self.result,
            "toast": self.toast,
            "live": self.cam.current,
            "fps": round(self.cam.fps, 1),
            "camOk": self.cam.error is None and self.cam.get_jpeg() is not None,
            "camError": self.cam.error,
            "camFrozen": self.cam.frozen,
            "advertise": self.advertise,
        }

    def reset_round_state(self) -> None:
        self.choice = {"me": None, "peer": None}
        self.result = None
        self.countdown_end = None


class HostSession(BaseSession):
    role = "host"

    def __init__(self, cam, name="玩家"):
        super().__init__(cam, name)
        self._peer_arrived = asyncio.Event()
        self._peer_choice = asyncio.Event()
        self._task: asyncio.Task | None = None
        self._closing = False

    # ---- 连接生命周期 ----

    async def on_connect(self, peer_name: str) -> None:
        self.connected = True
        self.peer_name = peer_name or "对手"
        self.phase = PHASE_LOBBY
        self.toast = f"{self.peer_name} 已接入"
        self._peer_arrived.set()
        self.reset_round_state()
        await self.broadcast_state()

    async def on_disconnect(self) -> None:
        self.connected = False
        self.phase = PHASE_WAITING
        self.ready = {"me": False, "peer": False}
        self.reset_round_state()
        self.countdown_end = None
        self.toast = "对手已断开"
        if self._task and not self._task.done():
            self._task.cancel()
        self._peer_choice.set()

    # ---- 消息入口 ----

    async def handle(self, msg: dict) -> None:
        t = msg.get("t")
        if t == "ready":
            self.ready["peer"] = bool(msg.get("v"))
            if self.ready["me"] and self.ready["peer"] and self.phase == PHASE_LOBBY:
                self._start_round()
            else:
                await self.broadcast_state()
        elif t == "choice":
            self.choice["peer"] = msg.get("g") or vision.NONE
            self._peer_choice.set()
            await self.broadcast_state()

    # ---- 玩家操作 ----

    async def toggle_ready(self) -> None:
        if self.phase not in (PHASE_LOBBY,):
            return
        self.ready["me"] = not self.ready["me"]
        self.cam.reset()
        if self.ready["me"] and self.ready["peer"]:
            self._start_round()
        else:
            self.toast = "已就绪，等对手" if self.ready["me"] else "取消准备"
            await self.broadcast_state()

    # ---- 回合流程 ----

    def _start_round(self) -> None:
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self._round_flow())

    async def _round_flow(self) -> None:
        try:
            self.round += 1
            self.reset_round_state()
            self.ready = {"me": True, "peer": True}
            self.cam.reset()
            self.phase = PHASE_COUNTDOWN
            self.toast = "出拳！"
            start = time.monotonic()
            self.countdown_end = start + COUNTDOWN
            await self.send({"t": "round_start", "round": self.round,
                             "seconds": COUNTDOWN})
            await self.broadcast_state()

            await asyncio.sleep(COUNTDOWN)

            # 定格：取本机此刻的稳定手势，立刻锁死
            self.choice["me"] = self.cam.freeze()
            self.phase = PHASE_LOCKED
            self.countdown_end = None
            self.toast = "已定格" if self.choice["me"] != vision.NONE else "没看清你的手势"
            await self.send({"t": "choice", "g": self.choice["me"]})
            await self.broadcast_state()

            # 等对方（不把自己的拳透出去，广播里 peer choice 仍为 None）
            try:
                await asyncio.wait_for(self._peer_choice.wait(), timeout=LOCK_GRACE)
            except asyncio.TimeoutError:
                self.choice["peer"] = vision.NONE
                self.toast = "对手没有出拳"

            if self.choice["peer"] is None:
                self.choice["peer"] = vision.NONE

            await self._reveal()
        except asyncio.CancelledError:
            raise
        except Exception as exc:                      # 不让单回合异常拖死整局
            self.toast = f"回合异常：{exc}"
            self.phase = PHASE_LOBBY
            await self.broadcast_state()

    async def _reveal(self) -> None:
        verdict = judge(self.choice["me"], self.choice["peer"])
        if verdict == "void":
            self.toast = "双方都没出手，本回合重来"
            self.phase = PHASE_REVEAL
            self.result = {"winner": "void", "me": self.choice["me"],
                           "peer": self.choice["peer"]}
        else:
            winner = "me" if verdict == "a" else ("peer" if verdict == "b" else "draw")
            if winner != "draw":
                self.score[winner] += 1
            self.result = {"winner": winner, "me": self.choice["me"],
                           "peer": self.choice["peer"]}
            self.toast = {"me": "你赢下这回合", "peer": "对手赢下这回合",
                          "draw": "平局"}[winner]
        self.phase = PHASE_REVEAL
        await self.broadcast_state()

        await asyncio.sleep(REVEAL_HOLD)
        self.ready = {"me": False, "peer": False}
        if self.phase == PHASE_REVEAL:
            self.phase = PHASE_LOBBY
            self.reset_round_state()
            self.toast = "点准备开始下一回合"
            await self.broadcast_state()

    # ---- 广播 ----

    async def broadcast_state(self) -> None:
        if not self.send:
            return
        try:
            s = self.snapshot()
            # 对方尚未定格时不把自己的拳透出去，避免被瞥见
            if self.phase == PHASE_LOCKED and self.choice["peer"] is None:
                s["me"]["choice"] = None
            await self.send({"t": "state", "s": s})
        except Exception as exc:
            # 不打断回合，但必须留痕：早期 FakeCam 少一个属性时，
            # 这里静默吞掉异常，表现为"界面一直不动"却毫无报错。
            log.debug("状态广播失败：%s", exc)


class GuestSession(BaseSession):
    role = "guest"

    def __init__(self, cam, name="玩家"):
        super().__init__(cam, name)
        self._task: asyncio.Task | None = None
        self._host_ready = False

    async def on_connected(self, host_name: str) -> None:
        self.connected = True
        self.peer_name = host_name or "对手"
        self.phase = PHASE_LOBBY
        self.toast = "已连接主机"
        await self.broadcast_state()

    async def on_disconnect(self) -> None:
        self.connected = False
        self.phase = PHASE_WAITING
        self.toast = "与主机断开"
        self.countdown_end = None
        if self._task and not self._task.done():
            self._task.cancel()

    async def handle(self, msg: dict) -> None:
        t = msg.get("t")
        if t == "state":
            self._adopt(msg["s"])
        elif t == "round_start":
            self.round = msg.get("round", self.round)
            self.ready = {"me": True, "peer": True}
            self.reset_round_state()
            self.cam.reset()
            self.phase = PHASE_COUNTDOWN
            self.toast = "出拳！"
            self.countdown_end = time.monotonic() + float(msg.get("seconds", COUNTDOWN))
            if self._task and not self._task.done():
                self._task.cancel()
            self._task = asyncio.create_task(self._lock_after(float(msg.get("seconds", COUNTDOWN))))
        elif t == "choice":
            self.choice["peer"] = msg.get("g") or vision.NONE
            if self.phase == PHASE_LOCKED:
                self.toast = "对手已定格"

    def _adopt(self, s: dict) -> None:
        """把主机视角的状态翻译成本机视角。

        主机广播里 me 指主机自己，对本机而言恰好是 peer。
        """
        self.round = s.get("round", 0)
        self.score = {"me": s["peer"]["score"], "peer": s["me"]["score"]}
        self.ready = {"me": s["peer"]["ready"], "peer": s["me"]["ready"]}
        self.peer_name = s["me"]["name"]
        self.phase = s.get("phase", self.phase)
        if self.phase != PHASE_COUNTDOWN:
            self.countdown_end = None

        my_choice = self.choice["me"]
        peer_choice = s["me"]["choice"]
        # 自己还没定格，就先不看对方的拳
        if my_choice is None and self.phase in (PHASE_COUNTDOWN, PHASE_LOCKED):
            peer_choice = None
        self.choice = {"me": my_choice, "peer": peer_choice}

        # 结果换位
        r = s.get("result")
        if r:
            flip = {"me": "peer", "peer": "me", "draw": "draw", "void": "void"}
            self.result = {"winner": flip.get(r["winner"], "draw"),
                           "me": r["peer"], "peer": r["me"]}
        else:
            self.result = None
        self.toast = s.get("toast", "")
        if self.phase == PHASE_LOBBY:
            self.choice = {"me": None, "peer": None}
            self.result = None

    async def _lock_after(self, seconds: float) -> None:
        try:
            await asyncio.sleep(seconds)
            self.choice["me"] = self.cam.freeze()
            self.phase = PHASE_LOCKED
            self.countdown_end = None
            self.toast = "已定格" if self.choice["me"] != vision.NONE else "没看清你的手势"
            if self.send:
                await self.send({"t": "choice", "g": self.choice["me"]})
            await self.broadcast_state()
        except asyncio.CancelledError:
            raise

    async def toggle_ready(self) -> None:
        if self.phase != PHASE_LOBBY or not self.connected:
            return
        want = not self.ready["me"]
        self.ready["me"] = want
        self.cam.reset()
        if self.send:
            await self.send({"t": "ready", "v": want})
        self.toast = "已就绪，等对手" if want else "取消准备"
        await self.broadcast_state()

    async def broadcast_state(self) -> None:
        # 从机不需要往主机推完整状态，snapshot 由 web 层直接读
        return
