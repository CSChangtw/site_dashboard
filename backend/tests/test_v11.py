import base64
import hashlib
import hmac
import json

from .conftest import EDGE


def tok(h):
    return h["Authorization"][7:]


def test_settings_mask_and_validate(client, admin):
    r = client.put("/api/settings/notify", headers=admin, json={"line_token": "secret-token", "line_enabled": True, "levels": ["h", "m", "x"]})
    assert r.status_code == 200
    j = r.json()
    assert "line_token" not in j and j["line_token_set"] is True and j["levels"] == ["h", "m"]
    # 前端送 null 代表不修改密碼
    j = client.put("/api/settings/notify", headers=admin, json={"line_token": None}).json()
    assert j["line_token_set"] is True
    assert client.put("/api/settings/ai", headers=admin, json={"conf": 2}).status_code == 400
    assert client.put("/api/settings/ai", headers=admin, json={"model_sha": "x"}).status_code == 400
    assert client.put("/api/settings/nope", headers=admin, json={}).status_code == 400
    s = client.get("/api/settings", headers=admin).json()
    assert s["notify"]["line_token_set"] and "line_token" not in s["notify"]


def test_model_upload_and_edge_config(client, admin):
    data = b"fake-model-bytes" * 100
    r = client.post("/api/settings/ai/model", headers=admin, files={"file": ("ppe.pt", data, "application/octet-stream")})
    assert r.status_code == 200 and r.json()["model_sha"] == hashlib.sha256(data).hexdigest()
    assert client.post("/api/settings/ai/model", headers=admin, files={"file": ("x.exe", b"1")}).status_code == 400
    cfg = client.get("/api/edge/config", headers=EDGE).json()
    assert cfg["ai"]["model_sha"] == hashlib.sha256(data).hexdigest() and cfg["cameras"]
    m = client.get("/api/edge/model", headers=EDGE)
    assert m.content == data
    assert client.get("/api/edge/model").status_code == 401


def test_live_flow(client, admin):
    assert client.post("/api/cameras/1/live", headers=admin).status_code == 400  # 尚未開啟
    client.put("/api/settings/live", headers=admin, json={"enabled": True, "max_streams": 1, "publish_url": "rtsp://mtx:8554"})
    r = client.post("/api/cameras/1/live", headers=admin)
    assert r.status_code == 200 and r.json()["whep"] == "/live/cam1/whep"
    assert client.post("/api/cameras/1/live", headers=admin).status_code == 200  # 續約不算新的一路
    assert client.post("/api/cameras/2/live", headers=admin).status_code == 429  # 超過上限
    lv = client.get("/api/edge/live", headers=EDGE).json()
    assert lv["publish_url"] == "rtsp://mtx:8554" and [s["path"] for s in lv["streams"]] == ["cam1"]
    a = lambda b: client.post("/api/mediamtx/auth", json=b).status_code  # noqa: E731
    assert a({"action": "publish", "user": "edge", "password": "edge-test", "path": "cam1"}) == 200
    assert a({"action": "publish", "user": "edge", "password": "bad", "path": "cam1"}) == 401
    assert a({"action": "read", "path": "cam1", "query": "token=" + tok(admin)}) == 200
    assert a({"action": "read", "path": "cam1", "query": "token=bad"}) == 401
    assert a({"action": "api"}) == 401
    client.put("/api/settings/live", headers=admin, json={"enabled": False})


def test_push_subscribe_and_dispatch(client, admin, monkeypatch):
    from app import push
    k = client.get("/api/push/key", headers=admin).json()
    assert len(base64.urlsafe_b64decode(k["public_key"] + "==")) == 65
    sub = {"endpoint": "https://push.example.com/abc", "keys": {"p256dh": "p", "auth": "a"}, "levels": ["h"]}
    assert client.post("/api/push/subscribe", headers=admin, json=sub).status_code == 200
    assert client.post("/api/push/subscribe", headers=admin, json={**sub, "endpoint": "http://x"}).status_code == 422
    sent = []

    def fake(subs, data, pem, claims):
        sent.append((subs, data))
        return len(subs), []
    monkeypatch.setattr(push, "_webpush_all", fake)
    assert client.post("/api/push/test", headers=admin).json()["sent"] == 1
    # 中風險不送給只訂閱高風險的裝置
    meta = {"camera_code": "CAM-04", "objects": [{"cls": "person", "box": [0.1, 0.5, 0.05, 0.2], "helmet": False}]}
    client.put("/api/settings/notify", headers=admin, json={"levels": ["h", "m"], "line_enabled": False})
    n0 = len(sent)
    client.post("/api/ingest/detections", headers=EDGE, data={"meta": json.dumps(meta)})
    import time
    time.sleep(0.3)
    assert len(sent) == n0
    client.post("/api/push/unsubscribe", headers=admin, json={"endpoint": sub["endpoint"]})
    assert client.post("/api/push/test", headers=admin).status_code == 400


def test_line_webhook(client, admin):
    client.put("/api/settings/notify", headers=admin, json={"line_secret": "line-secret", "line_token": ""})
    body = json.dumps({"events": [{"type": "join", "source": {"type": "group", "groupId": "Cgroup1"}}]}).encode()
    bad = client.post("/api/line/webhook", content=body, headers={"x-line-signature": "nope"})
    assert bad.status_code == 401
    sig = base64.b64encode(hmac.new(b"line-secret", body, hashlib.sha256).digest()).decode()
    assert client.post("/api/line/webhook", content=body, headers={"x-line-signature": sig}).status_code == 200
    t = client.get("/api/settings", headers=admin).json()["line_targets"]
    assert t[0]["target_id"] == "Cgroup1" and t[0]["selected"] is False
    assert client.patch(f"/api/line/targets/{t[0]['id']}", headers=admin, json={"selected": True, "name": "工地群組"}).status_code == 200


def test_wbs(client, admin):
    st = client.get("/api/wbs", headers=admin).json()
    assert st["items"] and st["actual"] is not None
    items = st["items"]
    bad = [{**items[0], "end_month": "2000-01"}]
    assert client.put("/api/wbs", headers=admin, json=bad).status_code == 400
    ai_bad = [{**items[0], "source": "ai", "activity": "", "rate": 0}]
    assert client.put("/api/wbs", headers=admin, json=ai_bad).status_code == 400
    wid = next(i["id"] for i in items if i["name"] == "外牆及門窗")
    r = client.patch(f"/api/wbs/{wid}", headers=admin, json={"done_qty": 50})
    assert next(i for i in r.json()["items"] if i["id"] == wid)["pct"] == 50.0
    assert r.json()["actual"] > st["actual"]
    # 刪除一項、保留其他
    keep = [i for i in r.json()["items"] if i["name"] != "景觀及驗收"]
    j = client.put("/api/wbs", headers=admin, json=keep).json()
    assert len(j["items"]) == len(items) - 1


def test_activity_hours_recorded(client, admin):
    meta = {"camera_code": "CAM-03", "activity": "鋼筋作業", "objects": [{"cls": "person", "box": [0.1, 0.5, 0.05, 0.2], "helmet": True}] * 3}
    from datetime import timedelta

    from app.db import SessionLocal
    from app.models import Detection
    client.post("/api/ingest/detections", headers=EDGE, data={"meta": json.dumps(meta)})
    with SessionLocal() as db:  # 模擬 2 秒後才收到下一張
        for d in db.query(Detection).all():
            d.ts = d.ts - timedelta(seconds=2)
        db.commit()
    client.post("/api/ingest/detections", headers=EDGE, data={"meta": json.dumps(meta)})
    hrs = client.get("/api/settings", headers=admin).json()["activity_hours"]
    h = next(h for h in hrs if h["activity"] == "鋼筋作業")
    assert h["hours"] == round(3 * 2 / 3600, 1)
