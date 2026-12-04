"""程式清查後修正項目的回歸測試。"""
import json
from datetime import date

from .conftest import EDGE


def test_invalid_month_rejected(client, admin):
    assert client.put("/api/site", headers=admin, json={"start_month": "2026-13"}).status_code == 422
    assert client.put("/api/progress", headers=admin, json=[{"month": "2026-00", "plan": 1}]).status_code == 422
    assert client.patch("/api/progress/2026-13", headers=admin, json={"actual": 1}).status_code == 400
    bad = {"name": "x", "weight": 1, "plan_qty": 1, "start_month": "2026-01", "end_month": "2026-14"}
    assert client.put("/api/wbs", headers=admin, json=[bad]).status_code == 422
    assert client.get("/api/dashboard", headers=admin).status_code == 200


def test_site_null_fields_ignored(client, admin):
    assert client.put("/api/site", headers=admin, json={"name": None, "last_incident": None}).status_code == 200
    s = client.get("/api/site", headers=admin).json()
    assert s["name"] and s["last_incident"] is None


def test_near_machine_picks_highest_risk():
    from app.rules import evaluate
    person = lambda x: {"cls": "person", "box": [x, 0.5, 0.05, 0.2], "helmet": True}  # noqa: E731
    objs = [{"cls": "mixer", "box": [0.1, 0.5, 0.2, 0.2]}, person(0.15),
            {"cls": "excavator", "box": [0.6, 0.5, 0.2, 0.2]}, person(0.65)]
    f = [x for x in evaluate(objs) if x.kind == "near_machine"]
    assert len(f) == 1 and f[0].level == "h" and "怪手" in f[0].detail


def test_two_zones_open_two_risks(client, admin):
    zones = [{"name": "A 區開口", "box": [0, 0, 0.5, 1], "level": "h"}, {"name": "B 區開口", "box": [0.5, 0, 0.5, 1], "level": "m"}]
    cid = client.post("/api/cameras", headers=admin, json={"name": "禁區測試", "zones": zones}).json()["id"]
    objs = [{"cls": "person", "box": [0.1, 0.4, 0.05, 0.2], "helmet": True}, {"cls": "person", "box": [0.8, 0.4, 0.05, 0.2], "helmet": True}]
    client.post("/api/ingest/detections", headers=EDGE, data={"meta": json.dumps({"camera_id": cid, "objects": objs})})
    titles = {r["title"] for r in client.get("/api/risks", headers=admin).json() if r["camera_id"] == cid}
    assert titles == {"人員進入禁區（A 區開口）", "人員進入禁區（B 區開口）"}
    # 移除鏡頭：未結風險自動結案，不再顯示在待處置清單
    assert client.delete(f"/api/cameras/{cid}", headers=admin).status_code == 200
    assert not [r for r in client.get("/api/risks", headers=admin).json() if r["title"].endswith("開口）") and r["camera"] == ""]


def test_bad_metrics_do_not_break_dashboard(client, admin):
    bad = {"workers_gate": "很多", "materials": ["鋼筋", {"name": "模板", "stock": "x", "daily_use": 2}], "equipment": [1, {"name": "塔吊", "util": 500}],
           "concrete": 5, "weather": {"wind": "強", "temp": 20}, "trades": {"鋼筋": "十"}, "events": "x"}
    assert client.post("/api/ingest/metrics", headers=EDGE, json=bad).status_code == 200
    d = client.get("/api/dashboard", headers=admin)
    assert d.status_code == 200
    j = d.json()
    assert j["materials"] == [{"name": "模板", "stock": 0, "unit": "", "daily_use": 2, "days": 0.0}]
    assert j["equipment"][0]["util"] == 100 and j["people"]["gate"] is None
    for bad_meta in ("not json", json.dumps({"camera_id": "abc"}), json.dumps([1])):
        assert client.post("/api/ingest/detections", headers=EDGE, data={"meta": bad_meta}).status_code == 400


def test_last_admin_protected(client, admin):
    me = client.get("/api/me", headers=admin).json()
    assert client.patch(f"/api/users/{me['id']}", headers=admin, json={"role": "viewer"}).status_code == 400
    assert client.patch(f"/api/users/{me['id']}", headers=admin, json={"active": False}).status_code == 400
    u = client.post("/api/users", headers=admin, json={"username": "admin2", "password": "password-2", "role": "admin"}).json()
    assert client.patch(f"/api/users/{u['id']}", headers=admin, json={"role": "viewer"}).status_code == 200


def test_overdue_project_keeps_updating(client):
    """工期已過仍未完工：本月實際進度要持續更新，預測完工日在計畫之後。"""
    from app.db import SessionLocal
    from app.metrics import progress
    from app.models import Site, WorkItem
    from app import wbs
    with SessionLocal() as db:
        from sqlalchemy import delete
        db.execute(delete(WorkItem))  # 只在這個交易內，結束時復原
        site = Site(id=99, name="逾期", start_month="2024-01", months=12)
        db.add(WorkItem(name="結構", weight=1, unit="%", plan_qty=100, done_qty=80, start_month="2024-01", end_month="2024-12"))
        db.flush()
        today = date(2025, 3, 15)
        wbs.sync_progress(db, site, today)
        pg = progress(db, site, today)
        months = [p["month"] for p in pg["points"]]
        assert months[-1] == "2025-03" and pg["actual"] == 80.0
        assert pg["planned_end"] == "2024-12-31" and pg["delay_days"] > 0 and pg["elapsed"] > 14
        db.rollback()


def test_camera_stale_follows_interval(client, admin):
    from app.metrics import stale_seconds
    assert stale_seconds(2) == 30 and stale_seconds(60) == 130


# ---------- 第二輪：已知限制的改善 ----------
def test_shared_concrete_source_split_by_period(client):
    """地下室、地上兩項都以混凝土計量時，各自只累計自己期間內的澆置量。"""
    from sqlalchemy import delete
    from app.db import SessionLocal
    from app.models import DailyStat, WorkItem
    from app import wbs
    with SessionLocal() as db:
        db.execute(delete(WorkItem))
        db.execute(delete(DailyStat).where(DailyStat.key == "concrete"))
        a = WorkItem(name="地下室", weight=1, unit="m³", plan_qty=1000, start_month="2024-01", end_month="2024-06", source="concrete")
        b = WorkItem(name="地上", weight=1, unit="m³", plan_qty=1000, start_month="2024-07", end_month="2024-12", source="concrete")
        db.add_all([a, b, DailyStat(day=date(2024, 3, 1), key="concrete", value=100), DailyStat(day=date(2024, 8, 1), key="concrete", value=40),
                    DailyStat(day=date(2025, 2, 1), key="concrete", value=5)])  # 逾期後的澆置仍算入最後一項
        db.flush()
        today = date(2025, 3, 1)
        assert wbs.estimate(db, a, today)[0] == 100 and wbs.estimate(db, b, today)[0] == 45
        db.rollback()


def test_same_source_same_month_rejected(client, admin):
    it = {"name": "結構A", "weight": 1, "plan_qty": 10, "start_month": "2026-01", "end_month": "2026-06", "source": "concrete"}
    r = client.put("/api/wbs", headers=admin, json=[it, {**it, "name": "結構B"}])
    assert r.status_code == 400 and "重複" in r.json()["detail"]


def test_camera_offline_auto_closed(client, admin):
    from app.db import SessionLocal
    from app.models import Risk
    cid = client.post("/api/cameras", headers=admin, json={"name": "離線測試"}).json()["id"]
    with SessionLocal() as db:
        db.add(Risk(camera_id=cid, kind="camera_offline", level="l", title="監視器離線", detail="", fix="", owner=""))
        db.commit()
    client.post("/api/ingest/detections", headers=EDGE, data={"meta": json.dumps({"camera_id": cid, "objects": []})})
    assert not [r for r in client.get("/api/risks", headers=admin).json() if r["camera_id"] == cid and r["status"] == "open"]
    client.delete(f"/api/cameras/{cid}", headers=admin)


def test_excavator_operator_ignored():
    from app.rules import evaluate
    ex = {"cls": "excavator", "box": [0.4, 0.4, 0.3, 0.3]}
    cab = {"cls": "person", "box": [0.45, 0.45, 0.04, 0.08], "helmet": True}  # 駕駛室內、只見上半身
    assert not [f for f in evaluate([ex, cab]) if f.kind == "near_machine"]
    walker = {"cls": "person", "box": [0.72, 0.45, 0.05, 0.2], "helmet": True}
    f = [f for f in evaluate([ex, cab, walker]) if f.kind == "near_machine"]
    assert len(f) == 1 and "1 人" in f[0].detail


def test_login_rate_limited(client):
    from app import main
    for _ in range(5):
        assert client.post("/api/auth/login", json={"username": "ghost", "password": "x"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "ghost", "password": "x"})
    assert r.status_code == 429 and "分鐘" in r.json()["detail"]
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin-pass-1"}).status_code == 200
    main._fails.clear()


def test_vapid_created_once(client):
    from concurrent.futures import ThreadPoolExecutor
    from app.db import SessionLocal
    from app import push

    def get(_):
        with SessionLocal() as db:
            return push.vapid_keys(db)["public"]
    from app.models import Setting
    with SessionLocal() as db:  # 清掉啟動時產生的金鑰，模擬第一次使用時多個請求同時要金鑰
        db.delete(db.get(Setting, "vapid"))
        db.commit()
    with ThreadPoolExecutor(8) as ex:
        assert len(set(ex.map(get, range(16)))) == 1
