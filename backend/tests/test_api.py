import json

from .conftest import EDGE

JPEG = b"\xff\xd8\xff\xe0" + b"0" * 100


def test_login_fail(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "x"}).status_code == 401


def test_requires_auth(client):
    assert client.get("/api/dashboard").status_code == 401


def test_dashboard_demo(client, admin):
    d = client.get("/api/dashboard", headers=admin).json()
    assert len(d["cameras"]) == 4
    pg = d["progress"]
    assert len(pg["points"]) == 24 and pg["actual"] is not None
    assert pg["spi"] < 1 and pg["delay_days"] > 0


def test_camera_crud_and_limit(client, admin):
    r = client.post("/api/cameras", headers=admin, json={"name": "西側施工架", "rtsp_url": "rtsp://x"})
    assert r.status_code == 200 and r.json()["code"] == "CAM-05"
    cid = r.json()["id"]
    assert client.put(f"/api/cameras/{cid}", headers=admin, json={"ai_enabled": False}).json()["ai_enabled"] is False
    client.put("/api/site", headers=admin, json={"max_cameras": 5})
    assert client.post("/api/cameras", headers=admin, json={"name": "x"}).status_code == 400
    client.put("/api/site", headers=admin, json={"max_cameras": 16})
    assert client.delete(f"/api/cameras/{cid}", headers=admin).status_code == 200


def test_viewer_cannot_see_rtsp_or_resolve(client, admin):
    client.post("/api/users", headers=admin, json={"username": "owner", "password": "viewer-pass", "role": "viewer"})
    t = client.post("/api/auth/login", json={"username": "owner", "password": "viewer-pass"}).json()["token"]
    h = {"Authorization": "Bearer " + t}
    assert "rtsp_url" not in client.get("/api/cameras", headers=h).json()[0]
    assert client.post("/api/cameras", headers=h, json={"name": "x"}).status_code == 403
    assert client.patch("/api/risks/1", headers=h, json={"status": "resolved"}).status_code == 403


def test_ingest_creates_and_merges_risk(client, admin):
    assert client.post("/api/ingest/detections", data={"meta": "{}"}).status_code == 401
    meta = {"camera_code": "CAM-02", "objects": [
        {"cls": "person", "box": [0.1, 0.5, 0.05, 0.2], "helmet": False},
        {"cls": "person", "box": [0.3, 0.5, 0.05, 0.2], "helmet": True},
        {"cls": "bogus", "box": [0, 0, 1, 1]}]}
    r = client.post("/api/ingest/detections", headers=EDGE, data={"meta": json.dumps(meta)},
                    files={"image": ("f.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 200 and len(r.json()["new_risks"]) == 1
    r2 = client.post("/api/ingest/detections", headers=EDGE, data={"meta": json.dumps(meta)})
    assert r2.json()["new_risks"] == []  # 合併，不重複開單
    d = client.get("/api/dashboard", headers=admin).json()
    cam = next(c for c in d["cameras"] if c["code"] == "CAM-02")
    assert cam["online"] and cam["persons"] == 2 and len(cam["objects"]) == 2
    assert d["people"]["helmet_rate"] == 50.0
    risk = next(x for x in d["risks"] if x["kind"] == "no_helmet")
    assert risk["hits"] == 2
    snap = client.get(f"/api/cameras/{cam['id']}/snapshot?token=" + admin["Authorization"][7:])
    assert snap.status_code == 200 and snap.content == JPEG
    assert client.patch(f"/api/risks/{risk['id']}", headers=admin, json={"status": "resolved", "note": "已糾正"}).status_code == 200
    assert all(x["id"] != risk["id"] for x in client.get("/api/dashboard", headers=admin).json()["risks"])


def test_bad_image_rejected(client):
    r = client.post("/api/ingest/detections", headers=EDGE, data={"meta": json.dumps({"camera_code": "CAM-01"})},
                    files={"image": ("f.jpg", b"GIF89a", "image/jpeg")})
    assert r.status_code == 400


def test_metrics_and_wind(client, admin):
    body = {"workers_gate": 88, "trades": {"鋼筋": 24}, "weather": {"wind": 12.5, "temp": 24, "desc": "多雲"},
            "equipment": [{"name": "塔吊 1", "util": 80, "status": "running"}, {"name": "怪手", "util": 0, "status": "idle"}],
            "materials": [{"name": "鋼筋 #8", "stock": 6, "unit": "t", "daily_use": 2}],
            "concrete": {"done": 126, "plan": 180}}
    assert client.post("/api/ingest/metrics", headers=EDGE, json=body).status_code == 200
    d = client.get("/api/dashboard", headers=admin).json()
    assert d["people"]["gate"] == 88 and d["equipment_running"] == 1
    assert d["materials"][0]["days"] == 3.0
    assert any(r["kind"] == "wind" for r in d["risks"])


def test_daily_report(client, admin):
    t = client.get("/api/reports/daily", headers=admin).json()["text"]
    assert "施工日誌" in t and "風險事件" in t


def test_progress_put_validation(client, admin):
    bad = [{"month": "2026-02", "plan": 10}, {"month": "2026-01", "plan": 5}]
    assert client.put("/api/progress", headers=admin, json=bad).status_code == 400


def test_websocket_auth(client, admin):
    import pytest
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws?token=bad") as w:
            w.receive_text()
    with client.websocket_connect("/ws?token=" + admin["Authorization"][7:]) as w:
        w.send_text("ping")
