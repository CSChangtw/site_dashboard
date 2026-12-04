"""工地邊緣 AI 主機程式。

1. 從伺服器取得鏡頭清單（名稱、RTSP 位址、是否啟用 AI、禁區）
2. 每支鏡頭一個執行緒持續讀取最新畫面（斷線自動重連）
3. 每 INTERVAL 秒對每支鏡頭推論一次（YOLO 物件偵測），人臉區域模糊後上傳畫面與判識結果
4. 定時上傳門禁 / IoT 數據（示範模式下為模擬值）

環境變數見 README 或 .env.example。
"""
import json
import logging
import os
import threading
import time

import cv2
import httpx
import numpy as np

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s edge: %(message)s")
log = logging.getLogger("edge")

SERVER = os.getenv("SERVER_URL", "http://localhost:8000").rstrip("/")
KEY = os.getenv("EDGE_API_KEY", "")
INTERVAL = float(os.getenv("INTERVAL", "2"))
DEMO = os.getenv("DEMO", "0") == "1"
MODEL_PATH = os.getenv("MODEL_PATH", "")
CONF = float(os.getenv("CONF", "0.4"))
BLUR_FACES = os.getenv("BLUR_FACES", "1") == "1"
MAX_W = int(os.getenv("MAX_WIDTH", "1280"))
METRICS_FILE = os.getenv("METRICS_FILE", "")  # 外部程式（門禁、IoT 閘道）寫入的 JSON，定時轉傳
# 模型類別名稱 → 系統類別。helmet / head 用於判斷人員是否戴安全帽。
CLASS_MAP = {
    "person": "person", "worker": "person",
    "helmet": "helmet", "hardhat": "helmet", "hard-hat": "helmet",
    "head": "head", "no-helmet": "head", "no_helmet": "head", "no-hardhat": "head", "NO-Hardhat": "head",
    "vest": "vest", "safety-vest": "vest", "Safety Vest": "vest",
    "excavator": "excavator", "truck": "truck", "dump truck": "truck", "mixer": "mixer", "concrete mixer truck": "mixer",
    "forklift": "forklift", "load": "crane_load", "crane_load": "crane_load", "lift": "lift",
    "rebar": "rebar", "formwork": "formwork", "fire": "fire", "smoke": "smoke",
    **json.loads(os.getenv("CLASS_MAP", "{}")),
}

client = httpx.Client(base_url=SERVER, headers={"X-Edge-Key": KEY}, timeout=15)


# ---------- 讀取串流 ----------
class Reader(threading.Thread):
    """持續讀取，只保留最新一張，避免緩衝累積造成延遲。"""

    def __init__(self, url: str):
        super().__init__(daemon=True)
        self.url, self.frame, self.ts, self.stop = url, None, 0.0, False
        self.lock = threading.Lock()

    def run(self):
        backoff = 2
        while not self.stop:
            cap = cv2.VideoCapture(self.url, cv2.CAP_FFMPEG)
            if not cap.isOpened():
                log.warning("無法連線 %s，%d 秒後重試", self.url, backoff)
                time.sleep(backoff)
                backoff = min(60, backoff * 2)
                continue
            backoff = 2
            while not self.stop:
                ok, f = cap.read()
                if not ok:
                    log.warning("串流中斷 %s", self.url)
                    break
                with self.lock:
                    self.frame, self.ts = f, time.time()
            cap.release()

    def latest(self):
        with self.lock:
            if self.frame is None or time.time() - self.ts > 10:
                return None
            return self.frame.copy()


# ---------- 推論 ----------
class Detector:
    def __init__(self, path: str):
        from ultralytics import YOLO  # 延遲載入，示範模式不需要
        self.model = YOLO(path)
        self.names = self.model.names
        log.info("模型已載入：%s，類別：%s", path, list(self.names.values()))

    def __call__(self, frame) -> list[dict]:
        h, w = frame.shape[:2]
        res = self.model.predict(frame, conf=CONF, verbose=False)[0]
        raw = []
        for b in res.boxes:
            name = self.names[int(b.cls)]
            cls = CLASS_MAP.get(name)
            if not cls:
                continue
            x1, y1, x2, y2 = b.xyxy[0].tolist()
            raw.append({"cls": cls, "conf": round(float(b.conf), 3), "box": [x1 / w, y1 / h, (x2 - x1) / w, (y2 - y1) / h]})
        return associate(raw)


def _center(b):
    return b[0] + b[2] / 2, b[1] + b[3] / 2


def associate(raw: list[dict]) -> list[dict]:
    """把安全帽 / 頭部 / 背心框對應到人員框；模型若沒有 person 類別，則由頭部框推估人員。"""
    persons = [o for o in raw if o["cls"] == "person"]
    heads = [o for o in raw if o["cls"] in ("helmet", "head")]
    vests = [o for o in raw if o["cls"] == "vest"]
    if not persons and heads:
        for hd in heads:
            x, y, bw, bh = hd["box"]
            persons.append({"cls": "person", "conf": hd["conf"], "box": [x - bw * 0.5, y, bw * 2, min(1 - y, bh * 6)]})
    for p in persons:
        x, y, bw, bh = p["box"]
        top = [x - bw * 0.1, y - bh * 0.05, bw * 1.2, bh * 0.35]
        for hd in heads:
            cx, cy = _center(hd["box"])
            if top[0] <= cx <= top[0] + top[2] and top[1] <= cy <= top[1] + top[3]:
                p["helmet"] = hd["cls"] == "helmet"
                break
        for v in vests:
            cx, cy = _center(v["box"])
            if x <= cx <= x + bw and y <= cy <= y + bh:
                p["vest"] = True
                break
    others = [o for o in raw if o["cls"] not in ("person", "helmet", "head", "vest")]
    return persons + others


def blur_heads(frame, objects):
    """個資保護：人員框上方 22% 高斯模糊後才上傳。"""
    h, w = frame.shape[:2]
    for o in objects:
        if o["cls"] != "person":
            continue
        x, y, bw, bh = o["box"]
        x1, y1 = max(0, int(x * w)), max(0, int(y * h))
        x2, y2 = min(w, int((x + bw) * w)), min(h, int((y + bh * 0.22) * h))
        if x2 - x1 > 2 and y2 - y1 > 2:
            frame[y1:y2, x1:x2] = cv2.GaussianBlur(frame[y1:y2, x1:x2], (0, 0), max(2, (x2 - x1) / 6))
    return frame


def encode(frame) -> bytes:
    h, w = frame.shape[:2]
    if w > MAX_W:
        frame = cv2.resize(frame, (MAX_W, int(h * MAX_W / w)), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 72])
    return buf.tobytes() if ok else b""


def post_detection(cam: dict, frame, objects: list[dict]):
    if BLUR_FACES:
        frame = blur_heads(frame, objects)
    meta = {"camera_id": cam["id"], "objects": objects}
    r = client.post("/api/ingest/detections", data={"meta": json.dumps(meta)},
                    files={"image": ("frame.jpg", encode(frame), "image/jpeg")})
    if r.status_code != 200:
        log.warning("上傳失敗 %s：%s %s", cam["code"], r.status_code, r.text[:200])


def post_metrics(data: dict):
    r = client.post("/api/ingest/metrics", json=data)
    if r.status_code != 200:
        log.warning("數據上傳失敗：%s %s", r.status_code, r.text[:200])


# ---------- 主迴圈 ----------
def main():
    if not KEY:
        raise SystemExit("請設定 EDGE_API_KEY")
    detector = None
    if not DEMO:
        if MODEL_PATH:
            detector = Detector(MODEL_PATH)
        else:
            log.warning("未設定 MODEL_PATH：只上傳畫面，不做 AI 判識")
    demo_metrics = None
    if DEMO:
        from demo import DemoMetrics, scene
        demo_metrics = DemoMetrics()
        log.info("示範模式：使用模擬畫面與數據")
    readers: dict[int, Reader] = {}
    cams: list[dict] = []
    last_cfg = last_metrics = 0.0
    while True:
        t0 = time.time()
        try:
            if t0 - last_cfg > 30:
                cams = client.get("/api/edge/cameras").raise_for_status().json()
                last_cfg = t0
                if not DEMO:
                    want = {c["id"]: c["rtsp_url"] for c in cams if c["rtsp_url"]}
                    for cid in list(readers):
                        if cid not in want or readers[cid].url != want[cid]:
                            readers.pop(cid).stop = True
                    for cid, url in want.items():
                        if cid not in readers:
                            readers[cid] = Reader(url)
                            readers[cid].start()
            for i, cam in enumerate(cams):
                if DEMO:
                    frame, objects = scene(i % 4, t0 + i * 7)
                else:
                    rd = readers.get(cam["id"])
                    frame = rd.latest() if rd else None
                    if frame is None:
                        continue
                    objects = detector(frame) if (detector and cam["ai_enabled"]) else []
                if not cam["ai_enabled"]:
                    objects = []
                post_detection(cam, frame, objects)
            if t0 - last_metrics > 15:
                last_metrics = t0
                if demo_metrics:
                    post_metrics(demo_metrics.sample())
                elif METRICS_FILE and os.path.exists(METRICS_FILE):
                    with open(METRICS_FILE, encoding="utf-8") as f:
                        post_metrics(json.load(f))
        except httpx.HTTPError as e:
            log.warning("伺服器連線失敗：%s", e)
        except Exception:  # noqa: BLE001
            log.exception("處理失敗")
        time.sleep(max(0.2, INTERVAL - (time.time() - t0)))


if __name__ == "__main__":
    main()
