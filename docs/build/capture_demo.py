"""錄製示範版資料：示範伺服器（SEED_DEMO=1）與示範邊緣主機（DEMO=1）執行中時，每 4 秒錄一格儀表板與 4 支鏡頭快照。
用法：python build/capture_demo.py 輸出.json [格數]，再執行 python build/build_demo.py 輸出.json
"""
import base64, io, json, sys, time
import httpx
from PIL import Image
B = "http://localhost:8000"
for _ in range(100):
    try:
        if httpx.get(B + "/api/health").status_code == 200: break
    except Exception: pass
    time.sleep(0.3)
c = httpx.Client(base_url=B, timeout=20)
tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin1234"}).json()["token"]
c.headers["Authorization"] = "Bearer " + tok
# 等邊緣主機送幾輪資料、天氣抓到
for _ in range(60):
    d = c.get("/api/dashboard").json()
    if all(x["last_seen"] for x in d["cameras"]) and d.get("metrics_at") and d.get("meteo") and d["meteo"].get("current"):
        break
    time.sleep(1)
print("meteo:", bool(d.get("meteo") and d["meteo"].get("current")), "risks:", len(d["risks"]))
time.sleep(12)
def jpg(b, w=640):
    im = Image.open(io.BytesIO(b)).convert("RGB")
    if im.width > w: im = im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
    # 蓋掉右下角的錄製時間（以左側同列的地面補上）
    W, H = im.size
    box = (int(W * 0.78), int(H * 0.93), W, H)
    im.paste(im.crop((box[0] - int(W * 0.3), box[1], box[2] - int(W * 0.3), box[3])), box[:2])
    o = io.BytesIO(); im.save(o, "JPEG", quality=62, optimize=True, progressive=True)
    return "data:image/jpeg;base64," + base64.b64encode(o.getvalue()).decode()
frames = []
N = int(sys.argv[2]) if len(sys.argv) > 2 else 12
for i in range(N):
    d = c.get("/api/dashboard").json()
    snaps = {}
    for cam in d["cameras"]:
        r = c.get(f"/api/cameras/{cam['id']}/snapshot", params={"token": tok})
        if r.status_code == 200: snaps[cam["id"]] = jpg(r.content)
    frames.append({"dash": d, "snaps": snaps})
    time.sleep(4)
static = {k: c.get(p).json() for k, p in {
    "me": "/api/me", "site": "/api/site", "cameras": "/api/cameras", "settings": "/api/settings", "wbs": "/api/wbs",
    "users": "/api/users", "report": "/api/reports/daily"}.items()}
static["geocode"] = c.get("/api/geocode", params={"q": "新北市板橋區"}).json() if True else []
json.dump({"captured": time.strftime("%Y-%m-%d %H:%M"), "frames": frames, "static": static},
          open(sys.argv[1], "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
print("frames", len(frames), "size KB", round(len(open(sys.argv[1], encoding="utf-8").read().encode()) / 1024))
