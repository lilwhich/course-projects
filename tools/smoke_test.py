"""联机流程冒烟测试：用两个 WebSocket 客户端各代表一方，跑一整个回合。

不需要真人做手势，识别结果会是 none，用于验证状态机、广播、判定与比分。
"""
import asyncio, json, sys
import aiohttp


async def drive(session, port, name, log):
    ws = await session.ws_connect(f"http://127.0.0.1:{port}/ws")
    ready = asyncio.Event()
    reveal = asyncio.Event()

    async def reader():
        async for msg in ws:
            if msg.type != aiohttp.WSMsgType.TEXT:
                continue
            d = json.loads(msg.data)
            if d.get("t") != "state":
                continue
            s = d["s"]
            log[name] = s
            if s["phase"] == "lobby" and not ready.is_set():
                ready.set()
                await ws.send_json({"t": "ready"})
            if s["phase"] == "reveal" and not reveal.is_set():
                reveal.set()

    task = asyncio.create_task(reader())
    try:
        await asyncio.wait_for(reveal.wait(), timeout=20)
    finally:
        task.cancel()
        await ws.close()
    return log[name]


async def main():
    async with aiohttp.ClientSession() as sess:
        log = {}
        a, b = await asyncio.gather(
            drive(sess, 8000, "host", log),
            drive(sess, 8001, "guest", log),
        )
        for who, s in (("主机视角", a), ("从机视角", b)):
            print(f"\n--- {who} ---")
            print("  回合", s["round"], "阶段", s["phase"])
            print("  比分  我", s["me"]["score"], ": 对手", s["peer"]["score"])
            print("  出拳  我", s["me"]["choice"], ": 对手", s["peer"]["choice"])
            print("  结果", s["result"])
            print("  提示", s["toast"])

        # 交叉校验：两个视角应互为镜像
        ok = (a["me"]["choice"] == b["peer"]["choice"]
              and a["peer"]["choice"] == b["me"]["choice"]
              and a["result"]["winner"] ==
              {"me": "peer", "peer": "me"}.get(b["result"]["winner"], b["result"]["winner"]))
        print("\n视角镜像一致:", ok)
        return 0 if ok else 1


sys.exit(asyncio.run(main()))
