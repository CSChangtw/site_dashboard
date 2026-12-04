"""進度概估：以工項（WBS）權重與完成量估算整體進度，並自動產生計畫 S 曲線。

各工項完成量來源：
  manual   ：工地主管人工回報
  concrete ：起算量 + 開工後每日混凝土澆置量（門禁 / IoT 上傳的 concrete.done）累計
  ai       ：起算量 + AI 判識該工序的作業人時 × 生產力（每人時完成量）
整體實際進度 = Σ 權重 × min(1, 完成量 / 計畫量) / Σ 權重
計畫進度：各工項在開始月到結束月之間平均分配。
"""
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .metrics import month_index, month_start
from .models import DailyStat, ProgressPoint, Site, WorkItem


def month_end(ym: str) -> date:
    return _next_month(month_start(ym)) - timedelta(days=1)


def _next_month(d: date) -> date:
    return date(d.year + (d.month == 12), d.month % 12 + 1, 1)


def plan_frac(it: WorkItem, d: date) -> float:
    s, e = month_start(it.start_month), month_end(it.end_month)
    if d < s:
        return 0.0
    if d >= e:
        return 1.0
    return ((d - s).days + 1) / ((e - s).days + 1)


def stat_sum(db: Session, key: str, since: date, until: date | None = None) -> float:
    q = select(func.coalesce(func.sum(DailyStat.value), 0)).where(DailyStat.key == key, DailyStat.day >= since)
    if until:
        q = q.where(DailyStat.day <= until)
    return float(db.scalar(q) or 0)


def bump(db: Session, key: str, value: float, mode: str = "add", day: date | None = None) -> None:
    """mode=add 累加；mode=max 取當日最大值（例如當日累計澆置量）。"""
    day = day or date.today()
    row = db.scalars(select(DailyStat).where(DailyStat.day == day, DailyStat.key == key)).first()
    if not row:
        db.add(DailyStat(day=day, key=key, value=value))
    elif mode == "add":
        row.value += value
    else:
        row.value = max(row.value, value)


def stat_key(it: WorkItem) -> str | None:
    if it.source == "concrete":
        return "concrete"
    if it.source == "ai" and it.activity:
        return "act:" + it.activity
    return None


def count_window(db: Session, it: WorkItem, today: date) -> tuple[date, date]:
    """自動計量的累計期間。多個工項共用同一來源（例如地下室、地上兩項混凝土）時，
    各自只計算自己期間內的量，避免重複計入；最後一個工項延續到今天（工程逾期仍持續累計）。"""
    start, end = month_start(it.start_month), today
    key = stat_key(it)
    later = [w for w in db.scalars(select(WorkItem).where(WorkItem.id != it.id)).all()
             if stat_key(w) == key and w.start_month > it.start_month]
    if later:
        end = min(today, month_start(min(w.start_month for w in later)) - timedelta(days=1))
    return start, end


def estimate(db: Session, it: WorkItem, today: date) -> tuple[float, str]:
    if it.source == "concrete":
        start, end = count_window(db, it, today)
        auto = stat_sum(db, "concrete", start, end) if end >= start else 0.0
        return it.done_qty + auto, f"起算 {it.done_qty:g} + 澆置累計 {auto:g} m³"
    if it.source == "ai" and it.activity:
        start, end = count_window(db, it, today)
        hrs = (stat_sum(db, "act:" + it.activity, start, end) if end >= start else 0.0) / 3600
        return it.done_qty + hrs * it.rate, f"起算 {it.done_qty:g} + AI「{it.activity}」{hrs:.0f} 人時 × {it.rate:g}"
    return it.done_qty, "人工回報"


def status(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    items = db.scalars(select(WorkItem).order_by(WorkItem.sort, WorkItem.id)).all()
    tw = sum(max(0.0, i.weight) for i in items) or 1.0
    out, act, plan = [], 0.0, 0.0
    for it in items:
        qty, how = estimate(db, it, today)
        pct = min(1.0, qty / it.plan_qty) if it.plan_qty > 0 else 0.0
        pp = plan_frac(it, today)
        act += it.weight * pct
        plan += it.weight * pp
        out.append({
            "id": it.id, "name": it.name, "weight": it.weight, "unit": it.unit, "plan_qty": it.plan_qty,
            "done_qty": it.done_qty, "start_month": it.start_month, "end_month": it.end_month, "source": it.source,
            "activity": it.activity, "rate": it.rate, "sort": it.sort,
            "qty": round(qty, 2), "pct": round(pct * 100, 1), "plan_pct": round(pp * 100, 1),
            "gap": round((pct - pp) * 100, 1), "how": how, "updated_at": it.updated_at.isoformat(),
        })
    return {"items": out, "actual": round(act / tw * 100, 1) if items else None,
            "plan": round(plan / tw * 100, 1) if items else None}


def sync_progress(db: Session, site: Site, today: date | None = None) -> bool:
    """有工項時：重算每月計畫值，並把本月實際值更新為目前概估值（過去月份保留當時的紀錄）。"""
    today = today or date.today()
    items = db.scalars(select(WorkItem)).all()
    if not items:
        return False
    tw = sum(max(0.0, i.weight) for i in items) or 1.0
    start = month_start(site.start_month)
    existing = {p.month: p for p in db.scalars(select(ProgressPoint)).all()}
    keep = set()
    st = status(db, today)
    # 工期內每月一筆；工程逾期時延伸到本月，實際進度才會持續更新
    n = max(site.months, month_index(start, today.strftime("%Y-%m")) + 1)
    ms = start
    for _ in range(n):
        ym = ms.strftime("%Y-%m")
        me = _next_month(ms) - timedelta(days=1)
        pv = round(sum(i.weight * plan_frac(i, me) for i in items) / tw * 100, 1)
        p = existing.get(ym) or ProgressPoint(month=ym, plan=pv)
        if ym not in existing:
            db.add(p)
        p.plan = pv
        if ms <= today <= me:
            p.actual = st["actual"]
        keep.add(ym)
        ms = _next_month(ms)
    for ym, p in existing.items():
        if ym not in keep:
            db.delete(p)
    return True


def record_activity(db: Session, activity: str, persons: int, seconds: float) -> None:
    if activity and persons > 0 and seconds > 0:
        bump(db, "act:" + activity, persons * seconds)


def activity_hours(db: Session, days: int = 7) -> list[dict]:
    """近 N 天 AI 判識的各工序作業人時，供設定工項時參考。"""
    since = date.today() - timedelta(days=days - 1)
    rows = db.execute(select(DailyStat.key, func.sum(DailyStat.value)).where(DailyStat.key.like("act:%"), DailyStat.day >= since)
                      .group_by(DailyStat.key)).all()
    return sorted(({"activity": k[4:], "hours": round(v / 3600, 1)} for k, v in rows), key=lambda x: -x["hours"])

