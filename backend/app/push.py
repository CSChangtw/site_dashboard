"""告警推播：手機 / 電腦瀏覽器 Web Push、LINE 官方帳號、通用 Webhook。
設定由管理者在設定介面維護（settings.notify）。推播失敗只記錄，不影響主流程。"""
import asyncio
import base64
import hashlib
import hmac
import json
import logging
import os
import threading

import httpx
from cryptography.hazmat.primitives import serialization
from py_vapid import Vapid02
from pywebpush import WebPushException, webpush
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings
from .db import SessionLocal
from .models import LineTarget, PushSub, User, now

log = logging.getLogger("push")
LINE_API = "https://api.line.me/v2/bot"
ENV_LINE_TO = [t for t in os.getenv("LINE_TO", "").split(",") if t]


# ---------- Web Push 金鑰 ----------
_vapid_lock = threading.Lock()


def vapid_keys(db: Session) -> dict:
    """第一次使用時產生 VAPID 金鑰並存入資料庫。金鑰變更會讓所有手機需重新開啟通知。
    以鎖避免兩個請求同時產生兩組金鑰；伺服器啟動時也會先產生一次（見 main.seed）。"""
    k = settings.get(db, "vapid")
    if k.get("private"):
        return k
    with _vapid_lock:
        db.expire_all()
        k = settings.get(db, "vapid")
        if k.get("private"):
            return k
        v = Vapid02()
        v.generate_keys()
        pub = v.public_key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        k = {"private": v.private_pem().decode(), "public": base64.urlsafe_b64encode(pub).rstrip(b"=").decode()}
        settings.put(db, "vapid", k, internal=True)
        db.commit()
    return k


def _claims(db: Session) -> dict:
    g = settings.get(db, "general")
    sub = g.get("contact_email") or ""
    if sub and not sub.startswith(("mailto:", "https://")):
        sub = "mailto:" + sub
    return {"sub": sub or g.get("public_url") or "mailto:admin@example.com"}


def _webpush_all(subs: list[dict], data: dict, priv_pem: str, claims: dict) -> tuple[int, list[str]]:
    """同步送出（pywebpush 為同步函式庫，於執行緒中呼叫）。回傳成功數與失效的訂閱。"""
    vapid = Vapid02.from_pem(priv_pem.encode())
    ok, gone = 0, []
    for s in subs:
        try:
            webpush({"endpoint": s["endpoint"], "keys": s["keys"]}, json.dumps(data, ensure_ascii=False),
                    vapid_private_key=vapid, vapid_claims=dict(claims), ttl=3600, timeout=10,
                    headers={"Urgency": "high" if data.get("level") == "h" else "normal"})
            ok += 1
        except WebPushException as e:
            code = getattr(e.response, "status_code", None)
            if code in (404, 410):
                gone.append(s["endpoint"])
            log.warning("Web Push 失敗（%s）：%s", code, str(e)[:200])
        except Exception as e:  # noqa: BLE001
            log.warning("Web Push 失敗：%s", e)
    return ok, gone


async def send_webpush(db: Session, data: dict, level: str | None, user_id: int | None = None) -> int:
    q = select(PushSub).join(User, User.id == PushSub.user_id).where(User.active.is_(True))
    if user_id:
        q = q.where(PushSub.user_id == user_id)
    subs = [{"endpoint": s.endpoint, "keys": s.keys} for s in db.scalars(q).all()
            if level is None or level in s.levels.split(",")]
    if not subs:
        return 0
    k = vapid_keys(db)
    ok, gone = await asyncio.to_thread(_webpush_all, subs, data, k["private"], _claims(db))
    for ep in gone:
        s = db.scalars(select(PushSub).where(PushSub.endpoint == ep)).first()
        if s:
            db.delete(s)
    db.commit()
    return ok


# ---------- LINE ----------
async def send_line(db: Session, text: str) -> str:
    cfg = settings.get(db, "notify")
    if not cfg["line_token"]:
        return "未設定 Channel access token"
    to = [t.target_id for t in db.scalars(select(LineTarget).where(LineTarget.selected.is_(True))).all()] or ENV_LINE_TO
    if not to:
        return "尚未勾選接收的群組或使用者"
    ok, err = 0, ""
    async with httpx.AsyncClient(timeout=8) as c:
        for t in to:
            try:
                r = await c.post(f"{LINE_API}/message/push", headers={"Authorization": f"Bearer {cfg['line_token']}"},
                                 json={"to": t, "messages": [{"type": "text", "text": text[:4900]}]})
                r.raise_for_status()
                ok += 1
            except Exception as e:  # noqa: BLE001
                err = str(e)[:160]
                log.warning("LINE 推播失敗：%s", e)
    return f"成功 {ok} / {len(to)}" + (f"（{err}）" if err else "")


def line_signature_ok(secret: str, body: bytes, sig: str) -> bool:
    mac = base64.b64encode(hmac.new(secret.encode(), body, hashlib.sha256).digest()).decode()
    return bool(secret) and hmac.compare_digest(mac, sig or "")


async def line_webhook(db: Session, events: list[dict]) -> None:
    """記錄官方帳號被加入的群組 / 加好友的使用者，並回覆設定提示。"""
    cfg = settings.get(db, "notify")
    token = cfg["line_token"]
    async with httpx.AsyncClient(timeout=8) as c:
        for ev in events:
            src = ev.get("source") or {}
            kind = src.get("type")
            tid = src.get("groupId") or src.get("roomId") or src.get("userId")
            if kind not in ("group", "room", "user") or not tid:
                continue
            if ev.get("type") in ("leave", "unfollow"):
                t = db.scalars(select(LineTarget).where(LineTarget.target_id == tid)).first()
                if t:
                    db.delete(t)
                continue
            t = db.scalars(select(LineTarget).where(LineTarget.target_id == tid)).first()
            if not t:
                t = LineTarget(target_id=tid, kind=kind)
                db.add(t)
            t.last_seen = now()
            if token and not t.name:
                try:
                    url = f"{LINE_API}/group/{tid}/summary" if kind == "group" else f"{LINE_API}/profile/{tid}" if kind == "user" else ""
                    if url:
                        r = await c.get(url, headers={"Authorization": f"Bearer {token}"})
                        if r.status_code == 200:
                            j = r.json()
                            t.name = (j.get("groupName") or j.get("displayName") or "")[:128]
                except Exception as e:  # noqa: BLE001
                    log.warning("LINE 名稱查詢失敗：%s", e)
            if token and ev.get("type") in ("join", "follow") and ev.get("replyToken"):
                try:
                    await c.post(f"{LINE_API}/message/reply", headers={"Authorization": f"Bearer {token}"},
                                 json={"replyToken": ev["replyToken"], "messages": [{"type": "text", "text":
                                       "已登記這個聊天室。請系統管理員到儀表板「設定 › 推播通知」勾選後，即可收到工地風險告警。"}]})
                except Exception as e:  # noqa: BLE001
                    log.warning("LINE 回覆失敗：%s", e)
    db.commit()


# ---------- Webhook ----------
async def send_webhook(db: Session, text: str, payload: dict) -> str:
    url = settings.get(db, "notify")["webhook_url"]
    if not url:
        return "未設定網址"
    try:
        async with httpx.AsyncClient(timeout=8) as c:
            (await c.post(url, json={"text": text, **payload})).raise_for_status()
        return "成功"
    except Exception as e:  # noqa: BLE001
        log.warning("Webhook 推播失敗：%s", e)
        return "失敗：" + str(e)[:160]


# ---------- 總入口 ----------
async def dispatch(level: str, title: str, text: str, payload: dict, force: bool = False) -> dict:
    """依管理者設定的等級與通道送出。force=True 用於「傳送測試通知」。"""
    result = {}
    try:
        with SessionLocal() as db:
            cfg = settings.get(db, "notify")
            if not force and level not in cfg["levels"]:
                return {"skipped": "等級未設定推播"}
            if cfg["push_enabled"]:
                url = (settings.get(db, "general")["public_url"] or "").rstrip("/") + "/"
                n = await send_webpush(db, {"title": title, "body": text, "level": level, "url": url, **payload},
                                       None if force else level)
                result["push"] = f"送出 {n} 台裝置"
            if cfg["line_enabled"]:
                result["line"] = await send_line(db, text)
            if cfg["webhook_enabled"]:
                result["webhook"] = await send_webhook(db, text, payload)
    except Exception as e:  # noqa: BLE001
        log.exception("推播失敗")
        result["error"] = str(e)[:200]
    return result
