"""儀表板數據彙整與進度預測。"""
import os
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Camera, Detection, Event, MetricSnapshot, ProgressPoint, Risk, Site

STALE_SECONDS = int(os.getenv("CAMERA_STALE_SECONDS", "30"))
LEVEL_ORDER = {"h": 0, "m": 1, "l": 2}


def month_start(ym: str) -> date:
    y, m = map(int, ym.split("-"))
    return date(y, m, 1)


def add_months(d: date, t: float) -> date:
    return d + timedelta(days=round(t * 30.4375))


def elapsed_months(start: date, today: date) -> float:
    return (today - start).days / 30.4375


def _interp(xs, ys, x):
    if x <= xs[0]:
        return ys[0]
    for i in range(1, len(xs)):
        if x <= xs[i]:
            f = (x - xs[i - 1]) / ((xs[i] - xs[i - 1]) or 1)
            return ys[i - 1] + f * (ys[i] - ys[i - 1])
    return ys[-1]


def progress(db: Session, site: Site, today: date | None = None) -> dict:
    """以「進度時間差（Earned Schedule）」估算：
    ES＝計畫曲線達到目前實際進度的時間點；SPI(t)＝ES / 已過時間；預測工期＝計畫工期 / SPI(t)。"""
    today = today or date.today()
    pts = db.scalars(select(ProgressPoint).order_by(ProgressPoint.month)).all()
    start = month_start(site.start_month)
    if not pts:
        return {"points": [], "start": site.start_month}
    t_plan = [0.0] + [float(i + 1) for i in range(len(pts))]
    plan = [0.0] + [p.plan for p in pts]
    PD = float(len(pts))
    AT = max(0.0, min(elapsed_months(start, today), PD))
    plan_now = _interp(t_plan, plan, AT)
    acts = [(i + 1, p.actual) for i, p in enumerate(pts) if p.actual is not None]
    out = {
        "start": site.start_month,
        "points": [{"month": p.month, "plan": p.plan, "actual": p.actual} for p in pts],
        "elapsed": round(AT, 2),
        "plan_now": round(plan_now, 1),
        "actual": None, "gap": None, "spi": None, "forecast_end": None, "planned_end": None,
        "delay_days": None, "forecast": [],
    }
    planned_end = add_months(start, PD) - timedelta(days=1)
    out["planned_end"] = planned_end.isoformat()
    if not acts:
        return out
    k, actual = acts[-1]
    at = min(float(k), AT) if AT > 0 else float(k)
    if at <= 0:
        return out
    # ES：計畫曲線上的反查
    es = 0.0
    for i in range(1, len(plan)):
        if plan[i] >= actual:
            f = (actual - plan[i - 1]) / ((plan[i] - plan[i - 1]) or 1)
            es = t_plan[i - 1] + f
            break
    else:
        es = PD
    spi = es / at if at else 1.0
    pn = _interp(t_plan, plan, at)
    out.update(actual=round(actual, 1), gap=round(actual - pn, 1), spi=round(spi, 3))
    if spi > 0.05:
        fd = PD / spi
        end = add_months(start, fd) - timedelta(days=1)
        out.update(forecast_end=end.isoformat(), delay_days=(end - planned_end).days)
        # 預測曲線：剩餘工作依 SPI(t) 的速度沿計畫曲線推進
        t = at
        step = max(0.5, (fd - at) / 12)
        curve = [[round(at, 2), round(actual, 1)]]
        while t < fd - 1e-6:
            t = min(fd, t + step)
            curve.append([round(t, 2), round(_interp(t_plan, plan, es + (t - at) * spi), 1)])
        out["forecast"] = curve
    return out


def latest_detection(db: Session, cam_id: int) -> Detection | None:
    return db.scalars(select(Detection).where(Detection.camera_id == cam_id).order_by(Detection.ts.desc()).limit(1)).first()


def camera_status(db: Session, c: Camera, ts_now: datetime) -> dict:
    d = latest_detection(db, c.id)
    online = bool(d and (ts_now - d.ts).total_seconds() <= STALE_SECONDS)
    return {
        "id": c.id, "code": c.code, "name": c.name, "ai_enabled": c.ai_enabled, "enabled": c.enabled,
        "online": online, "last_seen": d.ts.isoformat() if d else None,
        "objects": d.objects if (d and c.ai_enabled) else [],
        "activity": d.activity if d else "", "activity_conf": d.activity_conf if d else 0,
        "persons": d.persons if d else 0, "no_helmet": d.no_helmet if d else 0,
        "zones": c.zones or [],
    }


def risk_dict(r: Risk, cams: dict[int, Camera]) -> dict:
    c = cams.get(r.camera_id) if r.camera_id else None
    return {
        "id": r.id, "kind": r.kind, "level": r.level, "title": r.title, "detail": r.detail, "fix": r.fix,
        "owner": r.owner, "status": r.status, "hits": r.hits, "note": r.note,
        "camera": f"{c.code} {c.name}" if c else "", "camera_id": r.camera_id,
        "created_at": r.created_at.isoformat(), "updated_at": r.updated_at.isoformat(),
        "resolved_at": r.resolved_at.isoformat() if r.resolved_at else None, "resolved_by": r.resolved_by,
    }


def dashboard(db: Session, site: Site) -> dict:
    ts_now = datetime.now()
    cams = db.scalars(select(Camera).where(Camera.enabled.is_(True)).order_by(Camera.sort, Camera.id)).all()
    cam_map = {c.id: c for c in db.scalars(select(Camera)).all()}
    cstat = [camera_status(db, c, ts_now) for c in cams]
    live = [c for c in cstat if c["online"] and c["ai_enabled"]]
    persons = sum(c["persons"] for c in live)
    no_helmet = sum(c["no_helmet"] for c in live)

    snap = db.scalars(select(MetricSnapshot).order_by(MetricSnapshot.ts.desc()).limit(1)).first()
    m = snap.data if snap else {}
    equipment = m.get("equipment") or []
    materials = []
    for x in m.get("materials") or []:
        use = x.get("daily_use") or 0
        materials.append({**x, "days": round(x.get("stock", 0) / use, 1) if use else None})

    open_risks = db.scalars(select(Risk).where(Risk.status == "open")).all()
    open_risks = sorted(open_risks, key=lambda r: (LEVEL_ORDER.get(r.level, 3), -r.updated_at.timestamp()))
    day0 = datetime.combine(date.today(), datetime.min.time())
    resolved = db.scalars(select(Risk).where(Risk.status == "resolved", Risk.resolved_at >= day0)
                          .order_by(Risk.resolved_at.desc()).limit(10)).all()
    since = ts_now - timedelta(hours=24)
    by_cam = dict(db.execute(select(Risk.camera_id, func.count()).where(Risk.created_at >= since)
                             .group_by(Risk.camera_id)).all())
    events = db.scalars(select(Event).order_by(Event.ts.desc()).limit(40)).all()

    return {
        "now": ts_now.isoformat(),
        "site": {"name": site.name, "address": site.address, "months": site.months, "start_month": site.start_month,
                 "wind_limit": site.wind_limit, "max_cameras": site.max_cameras,
                 "safe_days": (date.today() - site.last_incident).days if site.last_incident else None},
        "cameras": cstat,
        "people": {"camera": persons, "gate": m.get("workers_gate"), "no_helmet": no_helmet,
                   "helmet_rate": round((persons - no_helmet) / persons * 100, 1) if persons else None},
        "trades": m.get("trades") or {},
        "equipment": equipment,
        "equipment_running": sum(1 for e in equipment if e.get("status") == "running"),
        "materials": materials,
        "concrete": m.get("concrete"),
        "weather": m.get("weather"),
        "metrics_at": snap.ts.isoformat() if snap else None,
        "progress": progress(db, site),
        "risks": [risk_dict(r, cam_map) for r in open_risks],
        "resolved_today": [risk_dict(r, cam_map) for r in resolved],
        "risk_by_camera": [{"camera": f"{c.code} {c.name}", "count": by_cam.get(c.id, 0)} for c in cams],
        "events": [{"ts": e.ts.isoformat(), "level": e.level, "message": e.message} for e in events],
    }
