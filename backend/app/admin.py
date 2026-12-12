"""管理者設定、AI 模型、推播、即時影片、進度工項的 API。"""
import hashlib
import hmac
import json
import os
from datetime import timedelta
from urllib.parse import parse_qs

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import push, settings, wbs, weather
from .auth import EDGE_API_KEY, current_user, edge_key, require, user_from_token
from .db import DATA_DIR, get_db
from .hub import hub
from .models import Camera, Detection, Event, LineTarget, MetricSnapshot, PushSub, Site, User, WorkItem, now

MONTH_RE = r"^\d{4}-(0[1-9]|1[0-2])$"

router = APIRouter()
MODEL_DIR = DATA_DIR / "models"
MODEL_DIR.mkdir(parents=True, exist_ok=True)
MODEL_FILE = MODEL_DIR / "model.bin"
MAX_MODEL = 1024 * 1024 * 1024  # 1 GB
LIVE_HOLD = 90  # 觀看者每 30 秒續約一次，90 秒沒續約即停止推流


def cam_path(c: Camera) -> str:
    return f"cam{c.id}"


# ---------- 設定總覽 ----------
@router.get("/api/settings", dependencies=[Depends(require("admin"))])
def all_settings(db: Session = Depends(get_db)):
    last_det = db.scalar(select(func.max(Detection.ts)))
    last_met = db.scalar(select(func.max(MetricSnapshot.ts)))
    return {
        "general": settings.public("general", settings.get(db, "general")),
        "ai": settings.get(db, "ai"),
        "notify": settings.public("notify", settings.get(db, "notify")),
        "live": settings.get(db, "live"),
        "weather": settings.public("weather", settings.get(db, "weather")),
        "line_targets": [{"id": t.id, "kind": t.kind, "name": t.name, "target_id": t.target_id, "selected": t.selected,
                          "last_seen": t.last_seen.isoformat()} for t in db.scalars(select(LineTarget).order_by(LineTarget.id)).all()],
        "push_devices": db.scalar(select(func.count()).select_from(PushSub)),
        "edge": {"last_detection": last_det.isoformat() if last_det else None,
                 "last_metrics": last_met.isoformat() if last_met else None,
                 "key_set": bool(EDGE_API_KEY)},
        "activity_hours": wbs.activity_hours(db),
    }


@router.put("/api/settings/{section}", dependencies=[Depends(require("admin"))])
def put_settings(section: str, body: dict, db: Session = Depends(get_db)):
    try:
        data = settings.put(db, section, body)
    except (ValueError, TypeError) as e:
        raise HTTPException(400, str(e))
    db.add(Event(level="info", message=f"管理者更新設定：{ {'general': '一般', 'ai': 'AI 模型', 'notify': '推播', 'live': '即時影片', 'weather': '天氣'}.get(section, section)}"))
    db.commit()
    if section == "weather":
        weather.kick()
    hub.poke()
    return settings.public(section, data)


# ---------- AI 模型 ----------
@router.post("/api/settings/ai/model", dependencies=[Depends(require("admin"))])
async def upload_model(file: UploadFile = File(...), db: Session = Depends(get_db)):
    name = os.path.basename(file.filename or "model.pt")
    if not name.lower().endswith((".pt", ".onnx", ".engine")):
        raise HTTPException(400, "模型檔需為 .pt、.onnx 或 .engine")
    tmp = MODEL_DIR / "upload.tmp"
    h, size = hashlib.sha256(), 0
    with tmp.open("wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_MODEL:
                f.close()
                tmp.unlink(missing_ok=True)
                raise HTTPException(400, "模型檔超過 1 GB")
            h.update(chunk)
            f.write(chunk)
    tmp.replace(MODEL_FILE)
    info = {"model_name": name, "model_sha": h.hexdigest(), "model_size": size, "model_uploaded_at": now().isoformat()}
    settings.put(db, "ai", info, internal=True)
    db.add(Event(level="info", message=f"上傳 AI 模型 {name}（{size / 1e6:.1f} MB），邊緣主機將自動更新"))
    db.commit()
    return info


@router.get("/api/edge/model", dependencies=[Depends(edge_key)])
def edge_model(db: Session = Depends(get_db)):
    ai = settings.get(db, "ai")
    if not MODEL_FILE.exists() or not ai.get("model_sha"):
        raise HTTPException(404, "尚未上傳模型")
    return FileResponse(MODEL_FILE, filename=ai["model_name"], headers={"X-Model-Sha": ai["model_sha"]})


@router.get("/api/edge/config", dependencies=[Depends(edge_key)])
def edge_config(db: Session = Depends(get_db)):
    """邊緣主機每 30 秒讀取：鏡頭、AI 參數、模型版本、即時影片設定。"""
    cams = db.scalars(select(Camera).where(Camera.enabled.is_(True)).order_by(Camera.sort, Camera.id)).all()
    ai = settings.get(db, "ai")
    live = settings.get(db, "live")
    return {
        "cameras": [{"id": c.id, "code": c.code, "name": c.name, "rtsp_url": c.rtsp_url, "live_url": c.live_url,
                     "ai_enabled": c.ai_enabled, "zones": c.zones or []} for c in cams],
        "ai": {k: ai[k] for k in ("conf", "interval", "blur_faces", "max_width", "class_map", "model_name", "model_sha")},
        "live": {k: live[k] for k in ("enabled", "publish_url", "encoder", "bitrate")},
    }


# ---------- 即時影片 ----------
@router.post("/api/cameras/{cid}/live")
def request_live(cid: int, u: User = Depends(current_user), db: Session = Depends(get_db)):
    """觀看者請求即時影片（每 30 秒續約）。邊緣主機只推有人在看的鏡頭，節省工地上傳頻寬。"""
    cfg = settings.get(db, "live")
    if not cfg["enabled"]:
        raise HTTPException(400, "管理員尚未開啟即時影片")
    c = db.get(Camera, cid)
    if not c or not c.enabled:
        raise HTTPException(404, "找不到鏡頭")
    t = now()
    active = db.scalar(select(func.count()).select_from(Camera).where(Camera.live_until > t, Camera.id != cid))
    if not (c.live_until and c.live_until > t) and active >= cfg["max_streams"]:
        raise HTTPException(429, f"同時觀看已達上限 {cfg['max_streams']} 路，請稍後再試")
    c.live_until = t + timedelta(seconds=LIVE_HOLD)
    db.commit()
    base = cfg["play_base"].rstrip("/")
    return {"path": cam_path(c), "whep": f"{base}/{cam_path(c)}/whep", "hold": LIVE_HOLD}


@router.get("/api/edge/live", dependencies=[Depends(edge_key)])
def edge_live(db: Session = Depends(get_db)):
    cfg = settings.get(db, "live")
    if not cfg["enabled"]:
        return {"streams": []}
    cams = db.scalars(select(Camera).where(Camera.live_until > now(), Camera.enabled.is_(True))).all()
    return {"publish_url": cfg["publish_url"], "encoder": cfg["encoder"], "bitrate": cfg["bitrate"],
            "streams": [{"id": c.id, "code": c.code, "path": cam_path(c), "source": c.live_url or c.rtsp_url} for c in cams]}


@router.post("/api/mediamtx/auth")
async def mediamtx_auth(req: Request, db: Session = Depends(get_db)):
    """MediaMTX 外部驗證：邊緣主機以 edge / EDGE_API_KEY 推流；瀏覽器以登入 token 觀看。"""
    try:
        b = await req.json()
    except json.JSONDecodeError:
        raise HTTPException(400)
    action = b.get("action")
    if action == "publish":
        if b.get("user") == "edge" and EDGE_API_KEY and hmac.compare_digest(str(b.get("password", "")), EDGE_API_KEY):
            return Response(status_code=200)
        raise HTTPException(401)
    if action in ("read", "playback"):
        tok = b.get("token") or (parse_qs(b.get("query") or "").get("token") or [""])[0] or b.get("password") or ""
        try:
            user_from_token(tok, db)
        except HTTPException:
            raise HTTPException(401)
        return Response(status_code=200)
    raise HTTPException(401)


# ---------- 推播 ----------
@router.get("/api/push/key")
def push_key(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return {"public_key": push.vapid_keys(db)["public"], "enabled": settings.get(db, "notify")["push_enabled"]}


class SubIn(BaseModel):
    endpoint: str = Field(max_length=1024, pattern=r"^https://")
    keys: dict
    levels: list[str] = ["h", "m"]
    device: str = Field(default="", max_length=128)


@router.post("/api/push/subscribe")
def push_subscribe(body: SubIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not {"p256dh", "auth"} <= set(body.keys):
        raise HTTPException(400, "訂閱資料不完整")
    levels = ",".join(x for x in body.levels if x in ("h", "m", "l")) or "h"
    s = db.scalars(select(PushSub).where(PushSub.endpoint == body.endpoint)).first()
    if not s:
        s = PushSub(endpoint=body.endpoint, user_id=u.id)
        db.add(s)
    s.user_id, s.keys, s.levels, s.device = u.id, {"p256dh": body.keys["p256dh"], "auth": body.keys["auth"]}, levels, body.device
    db.commit()
    return {"ok": True, "levels": levels}


class UnsubIn(BaseModel):
    endpoint: str


@router.post("/api/push/unsubscribe")
def push_unsubscribe(body: UnsubIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    s = db.scalars(select(PushSub).where(PushSub.endpoint == body.endpoint, PushSub.user_id == u.id)).first()
    if s:
        db.delete(s)
        db.commit()
    return {"ok": True}


@router.post("/api/push/test")
async def push_test(u: User = Depends(current_user), db: Session = Depends(get_db)):
    n = await push.send_webpush(db, {"title": "測試通知", "body": "收到這則訊息，代表這台裝置的推播設定成功。", "level": "m", "url": "/"},
                                None, user_id=u.id)
    if not n:
        raise HTTPException(400, "這個帳號沒有可用的推播裝置，請先在此裝置開啟通知")
    return {"sent": n}


@router.post("/api/notify/test", dependencies=[Depends(require("admin"))])
async def notify_test():
    return await push.dispatch("h", "測試告警", "【測試】工地即時資訊儀表板推播測試，收到代表設定成功。", {"test": True}, force=True)


@router.post("/api/line/webhook")
async def line_webhook(req: Request, db: Session = Depends(get_db)):
    body = await req.body()
    secret = settings.get(db, "notify")["line_secret"]
    if not push.line_signature_ok(secret, body, req.headers.get("x-line-signature", "")):
        raise HTTPException(401, "簽章錯誤")
    events = json.loads(body or b"{}").get("events") or []
    await push.line_webhook(db, events)
    return {"ok": True}


class TargetPatch(BaseModel):
    selected: bool | None = None
    name: str | None = Field(default=None, max_length=128)


@router.patch("/api/line/targets/{tid}", dependencies=[Depends(require("admin"))])
def line_target(tid: int, body: TargetPatch, db: Session = Depends(get_db)):
    t = db.get(LineTarget, tid)
    if not t:
        raise HTTPException(404, "找不到對象")
    if body.selected is not None:
        t.selected = body.selected
    if body.name is not None:
        t.name = body.name
    db.commit()
    return {"ok": True}


@router.delete("/api/line/targets/{tid}", dependencies=[Depends(require("admin"))])
def line_target_del(tid: int, db: Session = Depends(get_db)):
    t = db.get(LineTarget, tid)
    if t:
        db.delete(t)
        db.commit()
    return {"ok": True}


# ---------- 進度工項 ----------
class ItemIn(BaseModel):
    id: int | None = None
    name: str = Field(min_length=1, max_length=64)
    weight: float = Field(ge=0, le=1000)
    unit: str = Field(default="式", max_length=16)
    plan_qty: float = Field(gt=0)
    done_qty: float = Field(default=0, ge=0)
    start_month: str = Field(pattern=MONTH_RE)
    end_month: str = Field(pattern=MONTH_RE)
    source: str = Field(default="manual", pattern="^(manual|concrete|ai)$")
    activity: str = Field(default="", max_length=64)
    rate: float = Field(default=0, ge=0)


@router.get("/api/wbs")
def get_wbs(_: User = Depends(current_user), db: Session = Depends(get_db)):
    return wbs.status(db)


@router.put("/api/wbs", dependencies=[Depends(require("admin"))])
def put_wbs(items: list[ItemIn], db: Session = Depends(get_db)):
    for it in items:
        if it.end_month < it.start_month:
            raise HTTPException(400, f"「{it.name}」結束月份早於開始月份")
        if it.source == "ai" and (not it.activity or it.rate <= 0):
            raise HTTPException(400, f"「{it.name}」使用 AI 概估時需填工序名稱與生產力")
    # 同一自動來源的工項：開始月份不可相同，系統依開始月份切分累計期間，避免同一筆澆置量或人時重複計入
    seen = {}
    for it in items:
        key = "concrete" if it.source == "concrete" else ("act:" + it.activity) if it.source == "ai" else None
        if key and (key, it.start_month) in seen:
            raise HTTPException(400, f"「{seen[(key, it.start_month)]}」與「{it.name}」使用相同的自動來源且同月開始，"
                                     "請合併為一項或錯開開始月份（系統依開始月份分段累計，避免重複計算）")
        if key:
            seen[(key, it.start_month)] = it.name
    old = {w.id: w for w in db.scalars(select(WorkItem)).all()}
    keep = set()
    for i, it in enumerate(items):
        w = old.get(it.id) if it.id else None
        if not w:
            w = WorkItem()
            db.add(w)
        for k, v in it.model_dump(exclude={"id"}).items():
            setattr(w, k, v)
        w.sort, w.updated_at = i, now()
        if w.id:
            keep.add(w.id)
    for wid, w in old.items():
        if wid not in keep:
            db.delete(w)
    db.flush()
    wbs.sync_progress(db, db.get(Site, 1))
    db.add(Event(level="info", message=f"更新進度工項（{len(items)} 項）"))
    db.commit()
    hub.poke()
    return wbs.status(db)


class QtyIn(BaseModel):
    done_qty: float = Field(ge=0)


@router.patch("/api/wbs/{wid}")
def report_qty(wid: int, body: QtyIn, u: User = Depends(require("manager")), db: Session = Depends(get_db)):
    w = db.get(WorkItem, wid)
    if not w:
        raise HTTPException(404, "找不到工項")
    w.done_qty, w.updated_at = body.done_qty, now()
    db.flush()
    wbs.sync_progress(db, db.get(Site, 1))
    db.add(Event(level="info", message=f"{u.display_name or u.username} 回報「{w.name}」完成量 {body.done_qty:g} {w.unit}"))
    db.commit()
    hub.poke()
    return wbs.status(db)


class ActualIn(BaseModel):
    actual: float | None = Field(default=None, ge=0, le=100)


@router.patch("/api/progress/{month}", dependencies=[Depends(require("manager"))])
def patch_month(month: str, body: ActualIn, db: Session = Depends(get_db)):
    """補登過去月份的實際累計進度（例如估驗結果）。"""
    import re
    from .models import ProgressPoint
    if not re.match(MONTH_RE, month):
        raise HTTPException(400, "月份格式需為 YYYY-MM")
    p = db.scalars(select(ProgressPoint).where(ProgressPoint.month == month)).first()
    if not p:
        raise HTTPException(404, "找不到該月份")
    p.actual = body.actual
    db.commit()
    hub.poke()
    return {"ok": True}

