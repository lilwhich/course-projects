"""联机层：行分隔 JSON over TCP。

只传手势结果和比分，不传视频。一回合的全部网络流量不到 200 字节。
"""

from __future__ import annotations

import asyncio
import json
import logging

log = logging.getLogger("rps.net")

MAX_LINE = 64 * 1024


async def send_json(writer: asyncio.StreamWriter, obj: dict) -> None:
    writer.write(json.dumps(obj, ensure_ascii=False).encode("utf-8") + b"\n")
    await writer.drain()


async def read_json(reader: asyncio.StreamReader) -> dict | None:
    try:
        line = await reader.readline()
    except (asyncio.LimitOverrunError, ValueError):
        return None
    if not line:
        return None
    try:
        return json.loads(line.decode("utf-8", "replace"))
    except json.JSONDecodeError:
        return None


class GameServer:
    """主机端：监听端口，只服务一位对手。"""

    def __init__(self, session, port: int = 9527):
        self.session = session
        self.port = port
        self._server: asyncio.AbstractServer | None = None
        self._writer: asyncio.StreamWriter | None = None

    async def start(self) -> None:
        self._server = await asyncio.start_server(self._handle, "0.0.0.0", self.port)
        log.info("对战服务监听 0.0.0.0:%s", self.port)

    async def _handle(self, reader: asyncio.StreamReader,
                      writer: asyncio.StreamWriter) -> None:
        peer = writer.get_extra_info("peername")
        log.info("对手接入 %s", peer)

        # 单人房间：新连接顶掉旧连接
        if self._writer is not None:
            try:
                self._writer.close()
            except Exception:
                pass

        self._writer = writer
        await self.session.on_connect("对手")
        self.session.send = lambda msg: send_json(writer, msg)
        await self.session.broadcast_state()

        try:
            while True:
                msg = await asyncio.wait_for(read_json(reader), timeout=120)
                if msg is None:
                    break
                if msg.get("t") == "hello":
                    name = (msg.get("name") or "对手").strip()[:16]
                    await self.session.on_connect(name)
                    await send_json(writer, {"t": "welcome", "name": self.session.name})
                    continue
                await self.session.handle(msg)
        except (asyncio.TimeoutError, ConnectionResetError, asyncio.IncompleteReadError):
            pass
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("连接异常：%s", exc)
        finally:
            log.info("对手断开 %s", peer)
            self._writer = None
            self.session.send = None
            await self.session.on_disconnect()
            try:
                writer.close()
            except Exception:
                pass

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            await self._server.wait_closed()


class GameClient:
    """从机端：连接主机，断线自动重试。"""

    def __init__(self, session, host: str, port: int = 9527):
        self.session = session
        self.host = host
        self.port = port
        self._writer: asyncio.StreamWriter | None = None
        self._stop = asyncio.Event()

    async def run(self) -> None:
        backoff = 1.0
        while not self._stop.is_set():
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(self.host, self.port), timeout=6)
                self._writer = writer
                self.session.send = lambda msg: send_json(writer, msg)
                await send_json(writer, {"t": "hello", "name": self.session.name})

                msg = await asyncio.wait_for(read_json(reader), timeout=8)
                host_name = (msg or {}).get("name") or "对手"
                await self.session.on_connected(host_name)
                backoff = 1.0
                self.session.toast = f"已连接 {host_name}"

                while True:
                    incoming = await asyncio.wait_for(read_json(reader), timeout=120)
                    if incoming is None:
                        raise ConnectionResetError("主机断开")
                    await self.session.handle(incoming)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.info("连接中断：%s", exc)
                self.session.connected = False
                self.session.phase = "waiting"
                self.session.toast = f"重连中… ({self.host})"
                self.session.send = None
                try:
                    if self._writer:
                        self._writer.close()
                except Exception:
                    pass
                self._writer = None
                try:
                    await asyncio.wait_for(self._stop.wait(), timeout=backoff)
                except asyncio.TimeoutError:
                    pass
                backoff = min(backoff * 1.6, 5.0)

    def stop(self) -> None:
        self._stop.set()
