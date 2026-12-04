"""WebSocket 連線管理。資料更新時通知前端重新抓取，最多每 2 秒一次，避免多鏡頭同時上傳時洗版。"""
import asyncio

from fastapi import WebSocket


class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.dirty = False

    async def send(self, msg: dict):
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(msg)
            except Exception:  # noqa: BLE001
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    def poke(self):
        self.dirty = True

    async def loop(self):
        while True:
            await asyncio.sleep(2)
            if self.dirty:
                self.dirty = False
                await self.send({"type": "update"})


hub = Hub()
