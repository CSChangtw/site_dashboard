"""工地即時資訊儀表板：後端 API。"""
import asyncio
import json
import logging
import math
import os
import random
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, inspect, select, text, update
from sqlalchemy.orm import Session

from . import push, settings, wbs, weather
from .admin import router as admin_router
from .hub import hub
from .auth import ROLES, check_pw, current_user, edge_key, hash_pw, make_token, require, user_from_token
from .db import DATA_DIR, Base, SessionLocal, engine, get_db
from .admin import MONTH_RE
from .metrics import add_months, dashboard, elapsed_months, risk_dict, stale_seconds
from .models import Camera, Detection, Event, MetricSnapshot, ProgressPoint, Risk, Site, User, WorkItem, now
from .rules import Finding, evaluate, evaluate_metrics, finding, guess_activity

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

SNAP_DIR = DATA_DIR / "snapshots"
SNAP_DIR.mkdir(parents=True, exist_ok=True)
FRONTEND_DIR = Path(os.getenv("FRONTEND_DIR", Path(__file__).resolve().parents[2] / "frontend"))
MANUAL_DIR = Path(os.getenv("MANUAL_DIR", Path(__file__).resolve().parents[2] / "docs"))  # 說明書與示範版（PWA）
RISK_MERGE_MINUTES = int(os.getenv("RISK_MERGE_MINUTES", "10"))
OFFLINE_AFTER = int(os.getenv("CAMERA_OFFLINE_SECONDS", "120"))
LEVEL_RANK = {"l": 0, "m": 1, "h": 2}
LEVEL_NAME = {"h": "高", "m": "中", "l": "低"}
OBJ_CLASSES = {"person", "excavator", "truck", "mixer", "forklift", "crane_load", "lift", "rebar", "formwork", "fire", "smoke"}
_bg_tasks: set[asyncio.Task] = set()  # 保留背景推播工作的參照，避免執行中被回收


def background(coro) -> None:
    t = asyncio.create_task(coro)
    _bg_tasks.add(t)
    t.add_done_callback(_bg_tasks.discard)


# ---------- 啟動與示範資料 ----------
def migrate():
    """舊版資料庫升級：補上新增的欄位（新資料表由 create_all 建立）。"""
    cols = {c["name"] for c in inspect(engine).get_columns("cameras")}
    with engine.begin() as conn:
        if "live_url" not in cols:
            conn.execute(text("ALTER TABLE cameras ADD COLUMN live_url VARCHAR(512) DEFAULT ''"))
        if "live_until" not in cols:
            conn.execute(text("ALTER TABLE cameras ADD COLUMN live_until TIMESTAMP NULL"))
    site_cols = {c["name"] for c in inspect(engine).get_columns("site")}
    with engine.begin() as conn:
        for c in ("lat", "lon"):
            if c not in site_cols:
                conn.execute(text(f"ALTER TABLE site ADD COLUMN {c} FLOAT NULL"))


def seed():
    Base.metadata.create_all(engine)
    migrate()
    with SessionLocal() as db:
        site = db.get(Site, 1)
        if not site:
            site = Site(id=1, name=os.getenv("SITE_NAME", "工地"), address=os.getenv("SITE_ADDRESS", ""))
            db.add(site)
        if not db.scalars(select(User)).first():
            pw = os.getenv("ADMIN_PASSWORD") or "admin1234"
            if not os.getenv("ADMIN_PASSWORD"):
                log.warning("未設定 ADMIN_PASSWORD，管理員密碼為預設值 admin1234，請登入後立即修改。")
            db.add(User(username=os.getenv("ADMIN_USER", "admin"), display_name="系統管理員", pw_hash=hash_pw(pw), role="admin"))
        if os.getenv("SEED_DEMO") == "1" and not db.scalars(select(Camera)).first():
            seed_demo(db, site)
        db.commit()
        push.vapid_keys(db)  # 啟動時先產生推播金鑰，避免第一次使用時多個請求同時產生


def seed_demo(db: Session, site: Site):
    site.name = "A 棟住宅新建工程（示範）"
    site.address = "新北市"
    site.lat, site.lon = 25.0143, 121.4672  # 示範：新北市板橋區
    today = date.today()
    y, mo = today.year, today.month - 13  # 讓今天落在第 14 個月
    while mo <= 0:
        y, mo = y - 1, mo + 12
    start = date(y, mo, 1)
    site.start_month = start.strftime("%Y-%m")
    site.months = 24
    site.last_incident = today - timedelta(days=213)
    names = ["北側塔吊俯視", "南側出入口", "東側吊掛區", "B1 機電區"]
    for i, n in enumerate(names):
        zones = [{"name": "5F 樓板開口", "box": [0.82, 0.45, 0.16, 0.4], "level": "h"}] if i == 0 else []
        db.add(Camera(code=f"CAM-{i + 1:02d}", name=n, rtsp_url=f"rtsp://192.168.10.{101 + i}:554/stream1", sort=i, zones=zones))
    ym = lambda k: add_months(start, k - 1 + 0.5).strftime("%Y-%m")  # noqa: E731  第 k 個月
    demo_items = [  # 名稱、權重、單位、計畫量、已完成、開始月、結束月、來源、工序、生產力
        ("假設工程", 3, "式", 1, 1, 1, 2, "manual", "", 0),
        ("開挖及擋土", 9, "m³", 18000, 18000, 1, 4, "manual", "", 0),
        ("基礎及地下室結構", 14, "%", 100, 100, 3, 7, "manual", "", 0),
        ("地上結構體混凝土", 22, "m³", 9800, 7150, 6, 16, "concrete", "", 0),
        ("鋼筋組立", 10, "t", 1500, 1000, 6, 16, "ai", "鋼筋作業", 0.05),
        ("模板組立", 8, "m²", 42000, 27500, 6, 16, "ai", "模板作業", 1.2),
        ("機電管線", 10, "%", 100, 36, 8, 22, "manual", "", 0),
        ("外牆及門窗", 10, "%", 100, 5, 13, 21, "manual", "", 0),
        ("室內裝修", 10, "%", 100, 0, 15, 23, "manual", "", 0),
        ("景觀及驗收", 4, "%", 100, 0, 22, 24, "manual", "", 0),
    ]
    for i, (n, w, u, pq, dq, a, b, src, act, rate) in enumerate(demo_items):
        db.add(WorkItem(name=n, weight=w, unit=u, plan_qty=pq, done_qty=dq, start_month=ym(a), end_month=ym(b),
                        source=src, activity=act, rate=rate, sort=i))
    db.flush()
    wbs.sync_progress(db, site, today)
    at = elapsed_months(start, today)
    for k, p in enumerate(db.scalars(select(ProgressPoint).order_by(ProgressPoint.month)).all(), start=1):
        if k <= int(at):  # 過去月份的估驗紀錄（示範：進度逐漸落後）
            p.actual = round(p.plan * (1 - 0.06 * (k / 14) ** 2), 1)
    db.add(Event(level="info", message="系統啟動（示範模式）"))


async def offline_watch():
    """鏡頭超過 CAMERA_OFFLINE_SECONDS 沒有回報，開一筆低風險；每 10 分鐘更新一次進度概估。"""
    n = 0
    while True:
        await asyncio.sleep(30)
        n += 1
        if n % 20 == 1:
            try:
                with SessionLocal() as db:
                    if wbs.sync_progress(db, db.get(Site, 1)):
                        db.commit()
                        hub.poke()
            except Exception:  # noqa: BLE001
                log.exception("進度概估更新失敗")
        try:
            with SessionLocal() as db:
                interval = settings.get(db, "ai")["interval"]
                cut = datetime.now() - timedelta(seconds=max(OFFLINE_AFTER, stale_seconds(interval) * 2))
                recent = datetime.now() - timedelta(hours=1)
                for c in db.scalars(select(Camera).where(Camera.enabled.is_(True))).all():
                    last = db.scalar(select(func.max(Detection.ts)).where(Detection.camera_id == c.id))
                    if last and recent <= last < cut:
                        await apply_findings(db, [finding("camera_offline", f"最後回報 {last:%H:%M:%S}")], c)
                db.commit()
        except Exception:  # noqa: BLE001
            log.exception("離線檢查失敗")


async def weather_loop():
    """依設定間隔抓取 Open-Meteo 天氣；修改座標或天氣設定時立即重抓。"""
    await weather.wait_kick(3)
    while True:
        wait = 900
        try:
            with SessionLocal() as db:
                cfg, site = settings.get(db, "weather"), db.get(Site, 1)
                wait = cfg["interval_min"] * 60
                if cfg["enabled"] and site.lat is not None and site.lon is not None:
                    await weather.refresh(db, apply_findings)
                    hub.poke()
        except RuntimeError as e:
            log.warning("天氣資料更新失敗：%s", e)
        except Exception:  # noqa: BLE001
            log.exception("天氣資料更新失敗")
        await weather.wait_kick(wait)


@asynccontextmanager
async def lifespan(_: FastAPI):
    seed()
    tasks = [asyncio.create_task(hub.loop()), asyncio.create_task(offline_watch()), asyncio.create_task(weather_loop())]
    yield
    for t in tasks:
        t.cancel()


app = FastAPI(title="工地即時資訊儀表板 API", version="1.2.0", lifespan=lifespan)
app.include_router(admin_router)


def get_site(db: Session = Depends(get_db)) -> Site:
    return db.get(Site, 1)


async def apply_findings(db: Session, findings: list[Finding], cam: Camera | None) -> list[Risk]:
    """同一鏡頭同類風險在 RISK_MERGE_MINUTES 內合併計次，不重複開單。"""
    created = []
    cid = cam.id if cam else None
    merge_after = now() - timedelta(minutes=RISK_MERGE_MINUTES)
    for f in findings:
        r = db.scalars(select(Risk).where(Risk.kind == f.kind, Risk.title == f.title,
                                          Risk.camera_id.is_(cid) if cid is None else Risk.camera_id == cid,
                                          Risk.status == "open", Risk.updated_at >= merge_after)).first()
        if r:
            r.hits += 1
            r.updated_at = now()
            r.detail = f.detail
            if LEVEL_RANK[f.level] > LEVEL_RANK[r.level]:
                r.level = f.level
            continue
        r = Risk(camera_id=cid, kind=f.kind, level=f.level, title=f.title, detail=f.detail, fix=f.fix, owner=f.owner)
        db.add(r)
        where = f"{cam.code} {cam.name}" if cam else "全區"
        db.add(Event(level="bad" if f.level == "h" else "warn" if f.level == "m" else "info",
                     message=f"{where}：{f.title}（{f.detail}）"))
        created.append(r)
    if created:
        db.flush()
        for r in created:
            where = f"{cam.code} {cam.name}" if cam else "全區"
            text = f"【{LEVEL_NAME[r.level]}風險】{r.title}\n位置：{where}\n狀況：{r.detail}\n處置：{r.fix}\n負責：{r.owner}"
            background(push.dispatch(r.level, f"{LEVEL_NAME[r.level]}風險：{r.title}", text,
                                     {"risk_id": r.id, "camera": where}))
            await hub.send({"type": "risk", "id": r.id, "level": r.level, "title": r.title, "where": where, "detail": r.detail})
    return created


# ---------- 登入與使用者 ----------
class LoginIn(BaseModel):
    username: str
    password: str


def user_dict(u: User) -> dict:
    return {"id": u.id, "username": u.username, "display_name": u.display_name, "role": u.role, "active": u.active}


# 登入失敗次數限制：同一帳號 15 分鐘內錯 5 次、同一來源 IP 錯 20 次，暫停登入 15 分鐘
LOGIN_WINDOW = int(os.getenv("LOGIN_LOCK_SECONDS", "900"))
LOGIN_MAX_USER, LOGIN_MAX_IP = int(os.getenv("LOGIN_MAX_FAILS", "5")), int(os.getenv("LOGIN_MAX_FAILS_IP", "20"))
_fails: dict[str, list[float]] = {}


def _recent(key: str) -> list[float]:
    t = time.time() - LOGIN_WINDOW
    lst = [x for x in _fails.get(key, []) if x > t]
    if lst:
        _fails[key] = lst
    else:
        _fails.pop(key, None)
    return lst


@app.post("/api/auth/login")
def login(body: LoginIn, request: Request, db: Session = Depends(get_db)):
    ip = request.client.host if request.client else "?"
    ku, ki = "u:" + body.username.lower(), "ip:" + ip
    fu, fi = _recent(ku), _recent(ki)
    if len(fu) >= LOGIN_MAX_USER or len(fi) >= LOGIN_MAX_IP:
        wait = int(min(fu or fi) + LOGIN_WINDOW - time.time()) // 60 + 1
        raise HTTPException(429, f"登入失敗次數過多，請 {wait} 分鐘後再試")
    u = db.scalars(select(User).where(User.username == body.username)).first()
    if not u or not u.active or not check_pw(body.password, u.pw_hash):
        for k in (ku, ki):
            _fails.setdefault(k, []).append(time.time())
        if len(_fails) > 10000:  # 防止大量隨機帳號塞爆記憶體
            for k in list(_fails):
                _recent(k)
        if len(fu) + 1 >= LOGIN_MAX_USER:
            log.warning("帳號 %s 登入失敗次數過多，暫停 %d 分鐘（來源 %s）", body.username, LOGIN_WINDOW // 60, ip)
        raise HTTPException(401, "帳號或密碼錯誤")
    _fails.pop(ku, None)
    return {"token": make_token(u), "user": user_dict(u)}


@app.get("/api/me")
def me(u: User = Depends(current_user)):
    return user_dict(u)


class PasswordIn(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8)


@app.post("/api/me/password")
def change_password(body: PasswordIn, u: User = Depends(current_user), db: Session = Depends(get_db)):
    if not check_pw(body.old_password, u.pw_hash):
        raise HTTPException(400, "舊密碼錯誤")
    db.get(User, u.id).pw_hash = hash_pw(body.new_password)
    db.commit()
    return {"ok": True}


class UserIn(BaseModel):
    username: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=8)
    display_name: str = ""
    role: str = "viewer"


class UserPatch(BaseModel):
    display_name: str | None = None
    role: str | None = None
    active: bool | None = None
    password: str | None = Field(default=None, min_length=8)


@app.get("/api/users", dependencies=[Depends(require("admin"))])
def list_users(db: Session = Depends(get_db)):
    return [user_dict(u) for u in db.scalars(select(User).order_by(User.id)).all()]


@app.post("/api/users", dependencies=[Depends(require("admin"))])
def create_user(body: UserIn, db: Session = Depends(get_db)):
    if body.role not in ROLES:
        raise HTTPException(400, "角色錯誤")
    if db.scalars(select(User).where(User.username == body.username)).first():
        raise HTTPException(409, "帳號已存在")
    u = User(username=body.username, display_name=body.display_name, role=body.role, pw_hash=hash_pw(body.password))
    db.add(u)
    db.commit()
    return user_dict(u)


@app.patch("/api/users/{uid}", dependencies=[Depends(require("admin"))])
def update_user(uid: int, body: UserPatch, db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "找不到使用者")
    losing_admin = u.role == "admin" and u.active and (
        (body.role is not None and body.role != "admin") or body.active is False)
    if losing_admin and not db.scalar(select(func.count()).select_from(User).where(
            User.role == "admin", User.active.is_(True), User.id != u.id)):
        raise HTTPException(400, "至少需保留一位啟用中的管理員")
    if body.role is not None:
        if body.role not in ROLES:
            raise HTTPException(400, "角色錯誤")
        u.role = body.role
    if body.display_name is not None:
        u.display_name = body.display_name
    if body.active is not None:
        u.active = body.active
    if body.password:
        u.pw_hash = hash_pw(body.password)
    db.commit()
    return user_dict(u)


# ---------- 工地設定 ----------
class SiteIn(BaseModel):
    name: str | None = None
    address: str | None = None
    start_month: str | None = Field(default=None, pattern=MONTH_RE)
    months: int | None = Field(default=None, ge=1, le=120)
    last_incident: date | None = None
    wind_limit: float | None = Field(default=None, gt=0, le=40)
    max_cameras: int | None = Field(default=None, ge=1, le=64)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)


@app.get("/api/site")
def get_site_info(_: User = Depends(current_user), site: Site = Depends(get_site)):
    return {"name": site.name, "address": site.address, "start_month": site.start_month, "months": site.months,
            "last_incident": site.last_incident.isoformat() if site.last_incident else None,
            "wind_limit": site.wind_limit, "max_cameras": site.max_cameras, "lat": site.lat, "lon": site.lon}


@app.put("/api/site", dependencies=[Depends(require("admin"))])
def update_site(body: SiteIn, db: Session = Depends(get_db)):
    site = db.get(Site, 1)
    data = body.model_dump(exclude_unset=True)
    if ("lat" in data) != ("lon" in data) or (data.get("lat") is None) != (data.get("lon") is None):
        raise HTTPException(400, "緯度與經度需同時填寫或同時清除")
    moved = "lat" in data and (data["lat"], data["lon"]) != (site.lat, site.lon)
    for k, v in data.items():
        if v is None and k not in ("last_incident", "lat", "lon"):
            continue  # 只有「上次職災日期」與座標可以清空
        setattr(site, k, v)
    if moved:
        weather.store(db, {"current": None, "hourly": [], "fetched_at": ""}, "座標已變更，更新中")
    db.commit()
    if moved or "wind_limit" in data:
        weather.kick()
    hub.poke()
    return {"ok": True}


# ---------- 天氣（Open-Meteo） ----------
@app.post("/api/weather/refresh", dependencies=[Depends(require("admin"))])
async def weather_refresh(db: Session = Depends(get_db)):
    try:
        await weather.refresh(db, apply_findings)
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    hub.poke()
    return weather.for_dashboard(db, db.get(Site, 1))


@app.get("/api/geocode", dependencies=[Depends(require("admin"))])
async def geocode(q: str):
    q = q.strip()
    if not 1 <= len(q) <= 80:
        raise HTTPException(400, "請輸入地名")
    try:
        return await weather.geocode(q)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(502, f"地名查詢失敗（{type(e).__name__}），請改填經緯度或使用手機定位")


# ---------- 鏡頭 ----------
class Zone(BaseModel):
    name: str = "禁區"
    box: list[float] = Field(min_length=4, max_length=4)
    level: str = Field(default="h", pattern="^[hml]$")


class CameraIn(BaseModel):
    name: str | None = Field(default=None, max_length=64)
    rtsp_url: str | None = Field(default=None, max_length=512)
    ai_enabled: bool | None = None
    enabled: bool | None = None
    sort: int | None = None
    zones: list[Zone] | None = None
    live_url: str | None = Field(default=None, max_length=512)


def cam_dict(c: Camera, with_url: bool) -> dict:
    d = {"id": c.id, "code": c.code, "name": c.name, "ai_enabled": c.ai_enabled, "enabled": c.enabled, "sort": c.sort,
         "zones": c.zones or []}
    if with_url:
        d["rtsp_url"] = c.rtsp_url
        d["live_url"] = c.live_url
    return d


@app.get("/api/cameras")
def list_cameras(u: User = Depends(current_user), db: Session = Depends(get_db)):
    # 串流位址常含帳密，只給管理員
    return [cam_dict(c, u.role == "admin") for c in db.scalars(select(Camera).order_by(Camera.sort, Camera.id)).all()]


@app.post("/api/cameras", dependencies=[Depends(require("admin"))])
def create_camera(body: CameraIn, db: Session = Depends(get_db), site: Site = Depends(get_site)):
    n = db.scalar(select(func.count()).select_from(Camera))
    if n >= site.max_cameras:
        raise HTTPException(400, f"已達鏡頭上限 {site.max_cameras} 路")
    codes = set(db.scalars(select(Camera.code)).all())
    i = 1
    while f"CAM-{i:02d}" in codes:
        i += 1
    c = Camera(code=f"CAM-{i:02d}", name=body.name or f"鏡頭 {i}", rtsp_url=body.rtsp_url or "",
               ai_enabled=True if body.ai_enabled is None else body.ai_enabled, sort=body.sort if body.sort is not None else n,
               zones=[z.model_dump() for z in body.zones or []])
    db.add(c)
    db.add(Event(level="info", message=f"新增鏡頭 {c.code} {c.name}"))
    db.commit()
    hub.poke()
    return cam_dict(c, True)


@app.put("/api/cameras/{cid}", dependencies=[Depends(require("admin"))])
def update_camera(cid: int, body: CameraIn, db: Session = Depends(get_db)):
    c = db.get(Camera, cid)
    if not c:
        raise HTTPException(404, "找不到鏡頭")
    data = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if "zones" in data:
        data["zones"] = [z.model_dump() for z in body.zones or []]
    for k, v in data.items():
        setattr(c, k, v)
    db.commit()
    hub.poke()
    return cam_dict(c, True)


@app.delete("/api/cameras/{cid}", dependencies=[Depends(require("admin"))])
def delete_camera(cid: int, db: Session = Depends(get_db)):
    c = db.get(Camera, cid)
    if not c:
        raise HTTPException(404, "找不到鏡頭")
    db.execute(delete(Detection).where(Detection.camera_id == cid))
    db.execute(update(Risk).where(Risk.camera_id == cid, Risk.status == "open")
               .values(status="resolved", resolved_at=now(), resolved_by="系統", note=f"鏡頭 {c.code} 已移除"))
    db.execute(update(Risk).where(Risk.camera_id == cid).values(camera_id=None))
    db.add(Event(level="info", message=f"移除鏡頭 {c.code} {c.name}"))
    db.delete(c)
    db.commit()
    (SNAP_DIR / f"{cid}.jpg").unlink(missing_ok=True)
    hub.poke()
    return {"ok": True}


@app.get("/api/cameras/{cid}/snapshot")
def snapshot(cid: int, _: User = Depends(current_user)):
    p = SNAP_DIR / f"{cid}.jpg"
    if not p.exists():
        raise HTTPException(404, "尚無畫面")
    return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


# ---------- 邊緣主機上傳 ----------
@app.get("/api/edge/cameras", dependencies=[Depends(edge_key)])
def edge_cameras(db: Session = Depends(get_db)):
    return [cam_dict(c, True) for c in db.scalars(select(Camera).where(Camera.enabled.is_(True)).order_by(Camera.sort)).all()]


def clean_objects(raw) -> list[dict]:
    out = []
    for o in raw if isinstance(raw, list) else []:
        try:
            cls = str(o["cls"])
            box = [min(1.0, max(0.0, float(v))) for v in o["box"]][:4]
        except (KeyError, TypeError, ValueError):
            continue
        if cls not in OBJ_CLASSES or len(box) != 4:
            continue
        d = {"cls": cls, "conf": round(float(o.get("conf", 1)), 3), "box": [round(v, 4) for v in box]}
        for k in ("helmet", "vest"):
            if isinstance(o.get(k), bool):
                d[k] = o[k]
        if isinstance(o.get("label"), str):
            d["label"] = o["label"][:32]
        out.append(d)
    return out[:300]


@app.post("/api/ingest/detections", dependencies=[Depends(edge_key)])
async def ingest_detections(meta: str = Form(...), image: UploadFile | None = File(None), db: Session = Depends(get_db)):
    try:
        m = json.loads(meta)
        cid = int(m["camera_id"]) if m.get("camera_id") else None
    except (json.JSONDecodeError, TypeError, ValueError, AttributeError):
        raise HTTPException(400, "meta 格式錯誤")
    cam = db.get(Camera, cid) if cid else \
        db.scalars(select(Camera).where(Camera.code == str(m.get("camera_code")))).first()
    if not cam:
        raise HTTPException(404, "找不到鏡頭")
    try:
        act_conf = min(1.0, max(0.0, float(m.get("activity_conf") or 0)))
    except (TypeError, ValueError):
        act_conf = 0.0
    objects = clean_objects(m.get("objects")) if cam.ai_enabled else []
    persons = [o for o in objects if o["cls"] == "person"]
    prev = db.scalar(select(func.max(Detection.ts)).where(Detection.camera_id == cam.id))
    det = Detection(camera_id=cam.id, objects=objects, persons=len(persons),
                    no_helmet=sum(1 for p in persons if p.get("helmet") is False),
                    activity=str(m.get("activity") or guess_activity(objects))[:64] if cam.ai_enabled else "",
                    activity_conf=act_conf)
    db.add(det)
    if prev and cam.ai_enabled:  # 累計各工序作業人時，供進度概估
        dt = min(10.0, max(0.0, (now() - prev).total_seconds()))
        wbs.record_activity(db, det.activity, det.persons, dt)
    if image is not None:
        data = await image.read(4_000_001)
        if len(data) > 4_000_000 or not data.startswith(b"\xff\xd8"):
            raise HTTPException(400, "影像需為 4 MB 以下的 JPEG")
        tmp = SNAP_DIR / f"{cam.id}.tmp"
        tmp.write_bytes(data)
        tmp.replace(SNAP_DIR / f"{cam.id}.jpg")
    n_back = db.execute(update(Risk).where(Risk.camera_id == cam.id, Risk.kind == "camera_offline", Risk.status == "open")
                        .values(status="resolved", resolved_at=now(), resolved_by="系統", note="鏡頭已恢復回報")).rowcount
    if n_back:
        db.add(Event(level="info", message=f"{cam.code} {cam.name}：鏡頭恢復連線，離線風險自動結案"))
    new = await apply_findings(db, evaluate(objects, cam.zones), cam) if cam.ai_enabled else []
    if random.random() < 0.01:
        db.execute(delete(Detection).where(Detection.ts < datetime.now() - timedelta(hours=24)))
    db.commit()
    hub.poke()
    return {"ok": True, "new_risks": [r.id for r in new]}


def _num(v, lo=None, hi=None):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:  # 排除布林與 NaN
        return None
    if lo is not None:
        v = max(lo, v)
    return min(hi, v) if hi is not None else v


def clean_metrics(d: dict) -> dict:
    """檢查門禁 / IoT 數據的型別，避免一筆格式錯誤的資料讓儀表板無法顯示。"""
    out: dict = {}
    if (n := _num(d.get("workers_gate"), 0)) is not None:
        out["workers_gate"] = int(n)
    if isinstance(d.get("trades"), dict):
        out["trades"] = {str(k)[:32]: int(v) for k, v in d["trades"].items() if _num(v, 0) is not None}
    if isinstance(d.get("equipment"), list):
        out["equipment"] = [{"name": str(e.get("name", ""))[:64], "util": _num(e.get("util"), 0, 100) or 0,
                             "status": e.get("status") if e.get("status") in ("running", "idle", "stopped") else "idle"}
                            for e in d["equipment"] if isinstance(e, dict)]
    if isinstance(d.get("materials"), list):
        out["materials"] = [{"name": str(x.get("name", ""))[:64], "stock": _num(x.get("stock"), 0) or 0,
                             "unit": str(x.get("unit", ""))[:16], "daily_use": _num(x.get("daily_use"), 0) or 0}
                            for x in d["materials"] if isinstance(x, dict)]
    c = d.get("concrete")
    if isinstance(c, dict) and _num(c.get("done"), 0) is not None:
        out["concrete"] = {"done": _num(c["done"], 0), "plan": _num(c.get("plan"), 0) or 0}
    w = d.get("weather")
    if isinstance(w, dict):
        ww = {k: _num(w.get(k)) for k in ("wind", "temp") if _num(w.get(k)) is not None}
        if isinstance(w.get("desc"), str):
            ww["desc"] = w["desc"][:32]
        out["weather"] = ww
    if isinstance(d.get("events"), list):
        out["events"] = [e for e in d["events"] if isinstance(e, dict)][:50]
    return out


@app.post("/api/ingest/metrics", dependencies=[Depends(edge_key)])
async def ingest_metrics(raw: dict, db: Session = Depends(get_db), site: Site = Depends(get_site)):
    """門禁、IoT、機具、材料數據。欄位見說明書第 8 章；格式不符的欄位會被略過。"""
    data = clean_metrics(raw)
    db.add(MetricSnapshot(data=data))
    done = (data.get("concrete") or {}).get("done")
    if isinstance(done, (int, float)) and done >= 0:
        wbs.bump(db, "concrete", float(done), mode="max")
    for e in data.get("events") or []:
        if isinstance(e, dict) and e.get("message"):
            db.add(Event(level=e.get("level", "info") if e.get("level") in ("bad", "warn", "ok", "info") else "info",
                         message=str(e["message"])[:300]))
    await apply_findings(db, evaluate_metrics(data, site.wind_limit), None)
    if random.random() < 0.02:
        db.execute(delete(MetricSnapshot).where(MetricSnapshot.ts < datetime.now() - timedelta(days=30)))
    db.commit()
    hub.poke()
    return {"ok": True}


# ---------- 儀表板、風險、進度 ----------
@app.get("/api/dashboard")
def get_dashboard(_: User = Depends(current_user), db: Session = Depends(get_db), site: Site = Depends(get_site)):
    d = dashboard(db, site, settings.get(db, "ai")["interval"])
    d["wbs"] = wbs.status(db)
    d["live_enabled"] = settings.get(db, "live")["enabled"]
    d["push_enabled"] = settings.get(db, "notify")["push_enabled"]
    return d


@app.get("/api/risks")
def list_risks(status: str = "open", limit: int = 100, _: User = Depends(current_user), db: Session = Depends(get_db)):
    q = select(Risk).order_by(Risk.created_at.desc()).limit(min(limit, 500))
    if status != "all":
        q = q.where(Risk.status == status)
    cams = {c.id: c for c in db.scalars(select(Camera)).all()}
    return [risk_dict(r, cams) for r in db.scalars(q).all()]


class RiskPatch(BaseModel):
    status: str = Field(pattern="^(open|resolved)$")
    note: str = Field(default="", max_length=500)
    owner: str | None = Field(default=None, max_length=64)


@app.patch("/api/risks/{rid}")
def update_risk(rid: int, body: RiskPatch, u: User = Depends(require("manager")), db: Session = Depends(get_db)):
    r = db.get(Risk, rid)
    if not r:
        raise HTTPException(404, "找不到風險")
    r.status = body.status
    if body.note:
        r.note = body.note
    if body.owner is not None:
        r.owner = body.owner
    who = u.display_name or u.username
    if body.status == "resolved":
        r.resolved_at, r.resolved_by = now(), who
        db.add(Event(level="ok", message=f"已處置：{r.title}（{who}）" + (f"：{body.note}" if body.note else "")))
    else:
        r.resolved_at, r.resolved_by = None, ""
        r.updated_at = now()
        db.add(Event(level="warn", message=f"重新開啟：{r.title}（{who}）"))
    db.commit()
    hub.poke()
    return {"ok": True}


@app.get("/api/events")
def list_events(limit: int = 100, _: User = Depends(current_user), db: Session = Depends(get_db)):
    return [{"ts": e.ts.isoformat(), "level": e.level, "message": e.message}
            for e in db.scalars(select(Event).order_by(Event.ts.desc()).limit(min(limit, 1000))).all()]


class ProgressIn(BaseModel):
    month: str = Field(pattern=MONTH_RE)
    plan: float = Field(ge=0, le=100)
    actual: float | None = Field(default=None, ge=0, le=100)


@app.get("/api/progress")
def get_progress(_: User = Depends(current_user), db: Session = Depends(get_db), site: Site = Depends(get_site)):
    from .metrics import progress
    return progress(db, site)


@app.put("/api/progress", dependencies=[Depends(require("manager"))])
def put_progress(rows: list[ProgressIn], db: Session = Depends(get_db)):
    """以整份清單取代進度表（每月月底累計 %）。"""
    months = [r.month for r in rows]
    if len(set(months)) != len(months) or months != sorted(months):
        raise HTTPException(400, "月份需遞增且不可重複")
    db.execute(delete(ProgressPoint))
    for r in rows:
        db.add(ProgressPoint(month=r.month, plan=r.plan, actual=r.actual))
    db.commit()
    hub.poke()
    return {"ok": True, "count": len(rows)}


def weather_line(db: Session, site: Site, day: date, snaps, w: dict) -> str:
    parts = []
    winds = [s.data["weather"]["wind"] for s in snaps if isinstance((s.data.get("weather") or {}).get("wind"), (int, float))]
    if w.get("desc") or w.get("temp") is not None:
        parts.append(f"{w.get('desc') or ''} 氣溫 {w.get('temp', '—')}°C".strip())
    if winds:
        parts.append(f"現場風速計最大陣風 {max(winds):g} m/s")
    mt = weather.for_dashboard(db, site) if day == date.today() else None
    cur = (mt or {}).get("current")
    if cur:
        parts.append(f"Open-Meteo {cur['time'][11:16]} 觀測：{cur['desc']}，{cur['temp']}°C，濕度 {cur['humidity']}%，"
                     f"陣風 {cur['gust']} m/s，時雨量 {cur['rain']} mm")
    return "；".join(parts) or "—"


@app.get("/api/reports/daily")
def daily_report(day: date | None = None, _: User = Depends(current_user), db: Session = Depends(get_db),
                 site: Site = Depends(get_site)):
    """施工日誌草稿：彙整當日人員、天氣、風險與進度。"""
    day = day or date.today()
    d0 = datetime.combine(day, datetime.min.time())
    d1 = d0 + timedelta(days=1)
    snaps = db.scalars(select(MetricSnapshot).where(MetricSnapshot.ts >= d0, MetricSnapshot.ts < d1)
                       .order_by(MetricSnapshot.ts)).all()
    gate_peak = max((s.data.get("workers_gate") or 0 for s in snaps), default=None)
    last = snaps[-1].data if snaps else {}
    w = last.get("weather") or {}
    peaks = db.execute(select(Detection.camera_id, func.max(Detection.persons)).where(Detection.ts >= d0, Detection.ts < d1)
                       .group_by(Detection.camera_id)).all()
    risks = db.scalars(select(Risk).where(Risk.created_at >= d0, Risk.created_at < d1).order_by(Risk.created_at)).all()
    cams = {c.id: c for c in db.scalars(select(Camera)).all()}
    done = [r for r in risks if r.status == "resolved"]
    mins = [(r.resolved_at - r.created_at).total_seconds() / 60 for r in done if r.resolved_at]
    from .metrics import progress
    pg = progress(db, site, day)
    lines = [
        f"{site.name} 施工日誌（{day:%Y/%m/%d}）",
        "",
        "一、天氣：" + weather_line(db, site, day, snaps, w),
        f"二、出工：門禁尖峰 {gate_peak if gate_peak is not None else '—'} 人；影像各鏡頭尖峰合計 {sum(p for _, p in peaks)} 人",
    ]
    trades = last.get("trades") or {}
    if trades:
        lines.append("　　工種：" + "、".join(f"{k} {v} 人" for k, v in trades.items()))
    eq = last.get("equipment") or []
    if eq:
        lines.append("三、機具：" + "、".join(f"{e.get('name')} 稼動 {e.get('util', 0)}%" for e in eq))
    c = last.get("concrete") or {}
    if c:
        lines.append(f"四、混凝土澆置：{c.get('done', 0)} / {c.get('plan', 0)} m³")
    lines.append(f"五、風險事件：共 {len(risks)} 件（高 {sum(r.level == 'h' for r in risks)}、中 {sum(r.level == 'm' for r in risks)}、"
                 f"低 {sum(r.level == 'l' for r in risks)}），已處置 {len(done)} 件"
                 + (f"，平均處置 {sum(mins) / len(mins):.0f} 分鐘" if mins else ""))
    for r in risks:
        cam = cams.get(r.camera_id)
        lines.append(f"　　{r.created_at:%H:%M} [{LEVEL_NAME[r.level]}] {r.title}（{cam.code if cam else '全區'}，{r.detail}）"
                     f"－{'已處置 ' + (r.resolved_by or '') if r.status == 'resolved' else '處理中'}")
    if pg.get("actual") is not None:
        lines.append(f"六、進度：實際 {pg['actual']}%，計畫 {pg['plan_now']}%，差異 {pg['gap']:+}%"
                     + (f"，預測完工 {pg['forecast_end']}" if pg.get("forecast_end") else ""))
    return {"date": day.isoformat(), "text": "\n".join(lines)}


@app.get("/api/health")
def health():
    return {"ok": True}


@app.websocket("/ws")
async def ws(websocket: WebSocket, token: str = ""):
    with SessionLocal() as db:
        try:
            user_from_token(token, db)
        except HTTPException:
            await websocket.close(code=4401)
            return
    await websocket.accept()
    hub.clients.add(websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(websocket)


if MANUAL_DIR.exists():
    app.mount("/manual", StaticFiles(directory=MANUAL_DIR, html=True), name="manual")
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
