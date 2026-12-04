"""告警推播：LINE Messaging API 與通用 Webhook（可接 Teams、Slack、簡訊閘道）。
未設定任何通道時不推播。推播失敗只記錄，不影響主流程。"""
import logging
import os

import httpx

log = logging.getLogger("notify")
LINE_TOKEN = os.getenv("LINE_CHANNEL_TOKEN", "")
LINE_TO = [t for t in os.getenv("LINE_TO", "").split(",") if t]  # 使用者或群組 ID
WEBHOOK_URL = os.getenv("NOTIFY_WEBHOOK_URL", "")
NOTIFY_LEVELS = set(os.getenv("NOTIFY_LEVELS", "h").split(","))  # 預設只推高風險


async def send(level: str, text: str, payload: dict) -> None:
    if level not in NOTIFY_LEVELS:
        return
    async with httpx.AsyncClient(timeout=8) as c:
        if LINE_TOKEN and LINE_TO:
            for to in LINE_TO:
                try:
                    r = await c.post(
                        "https://api.line.me/v2/bot/message/push",
                        headers={"Authorization": f"Bearer {LINE_TOKEN}"},
                        json={"to": to, "messages": [{"type": "text", "text": text[:4900]}]},
                    )
                    r.raise_for_status()
                except Exception as e:  # noqa: BLE001
                    log.warning("LINE 推播失敗：%s", e)
        if WEBHOOK_URL:
            try:
                (await c.post(WEBHOOK_URL, json={"text": text, **payload})).raise_for_status()
            except Exception as e:  # noqa: BLE001
                log.warning("Webhook 推播失敗：%s", e)
