"""主机权威逻辑测试：比分累积 + 定格前不透拳。"""
import asyncio, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from rps import game, vision


class FakeCam:
    """假装摄像头，永远出一个固定手势。

    必须实现 snapshot() 会读到的全部成员（fps / error / current / frozen 与
    get_jpeg / reset / freeze）。少一个，broadcast_state 会抛异常并被吞掉，
    表现为"一条状态都发不出去"，很难查。
    """
    fps = 30.0
    error = None
    current = vision.ROCK
    frozen = False

    def __init__(self, gesture):
        self.gesture = gesture

    def get_jpeg(self):
        return b"x"

    def reset(self):
        pass

    def freeze(self):
        return self.gesture


async def main() -> int:
    sent = []

    async def fake_send(msg):
        sent.append(msg)

    cam = FakeCam(vision.ROCK)
    s = game.HostSession(cam, "甲")
    s.send = fake_send
    await s.on_connect("乙")
    s.ready["peer"] = True

    task = asyncio.create_task(s.toggle_ready())

    await asyncio.sleep(3.3)                       # 等倒计时走完
    locked = [m for m in sent if m.get("t") == "state"
              and m["s"]["phase"] == "locked"]
    leaked = [m for m in locked if m["s"]["me"]["choice"] is not None]
    print("定格阶段广播条数:", len(locked), "泄露自己出拳的条数:", len(leaked))

    await s.handle({"t": "choice", "g": vision.SCISSORS})
    await asyncio.sleep(0.2)
    await task

    print("比分 甲 : 乙 =", s.score["me"], ":", s.score["peer"])
    print("结果", s.result)
    ok = (len(locked) > 0 and len(leaked) == 0
          and s.score["me"] == 1 and s.score["peer"] == 0)
    print("通过" if ok else "未通过")
    return 0 if ok else 1


sys.exit(asyncio.run(main()))
