"""工地邊緣 AI 主機程式。

1. 每 30 秒從伺服器取得設定：鏡頭清單、AI 參數（管理者在設定介面修改）、模型版本
2. 模型有新版時自動下載並重新載入
3. 每支鏡頭一個執行緒持續讀取最新畫面（斷線自動重連）
4. 每隔設定秒數對每支鏡頭推論一次（YOLO 物件偵測），人臉區域模糊後上傳畫面與判識結果
5. 有人在儀表板觀看即時影片時，以 ffmpeg 把該鏡頭推流到 MediaMTX；沒人看就停止
6. 定時上傳門禁 / IoT 數據（示範模式下為模擬值）

環境變數見 README 或 .env.example。
"""
import hashlib
import json
import logging
import os
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import quote, urlsplit, urlunsplit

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
METRICS_MAX_AGE = float(os.getenv("METRICS_MAX_AGE", "180"))  # 檔案超過幾秒沒更新就不再轉傳（閘道程式可能已停止）
MODEL_DIR = Path(os.getenv("MODEL_DIR", "./models"))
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
BASE_CLASS_MAP = dict(CLASS_MAP)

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
            if not self.stop:
                time.sleep(2)  # 連上後立刻斷線時，避免不停重連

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
        res = self.model.predict(frame, conf=CONF, verbose=False)[0]  # CONF 由伺服器設定更新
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


def post_detection(cam: dict, frame, objects: list[dict], blur_objs: list[dict] | None = None):
    """blur_objs：用來模糊人員頭部的偵測結果（鏡頭關閉 AI 判識時仍會偵測，只用於模糊、不上傳）。"""
    if BLUR_FACES:
        frame = blur_heads(frame, objects if blur_objs is None else blur_objs)
    meta = {"camera_id": cam["id"], "objects": objects}
    r = client.post("/api/ingest/detections", data={"meta": json.dumps(meta)},
                    files={"image": ("frame.jpg", encode(frame), "image/jpeg")})
    if r.status_code != 200:
        log.warning("上傳失敗 %s：%s %s", cam["code"], r.status_code, r.text[:200])


def post_metrics(data: dict):
    r = client.post("/api/ingest/metrics", json=data)
    if r.status_code != 200:
        log.warning("數據上傳失敗：%s %s", r.status_code, r.text[:200])


# ---------- 模型自動更新 ----------
def sync_model(ai: dict, current: "Detector | None", current_sha: str):
    """伺服器有新模型時下載並載入；回傳 (detector, sha)。"""
    sha = ai.get("model_sha") or ""
    if not sha or sha == current_sha:
        return current, current_sha
    MODEL_DIR.mkdir(parents=True, exist_ok=True)
    ext = os.path.splitext(ai.get("model_name") or "model.pt")[1] or ".pt"
    path = MODEL_DIR / f"model_{sha[:12]}{ext}"
    if not path.exists():
        log.info("下載新模型 %s …", ai.get("model_name"))
        h = hashlib.sha256()
        tmp = path.with_suffix(".part")
        with client.stream("GET", "/api/edge/model", timeout=600) as r:
            r.raise_for_status()
            with tmp.open("wb") as f:
                for chunk in r.iter_bytes(1 << 20):
                    h.update(chunk)
                    f.write(chunk)
        if h.hexdigest() != sha:
            tmp.unlink(missing_ok=True)
            raise RuntimeError("模型檔校驗碼不符，下載中斷")
        tmp.replace(path)
    try:
        det = Detector(str(path))
    except Exception:  # noqa: BLE001
        log.exception("新模型載入失敗，繼續使用舊模型")
        return current, sha
    return det, sha


# ---------- 即時影片推流 ----------
def with_auth(url: str, path: str) -> str:
    """rtsp://主機:8554 → rtsp://edge:金鑰@主機:8554/cam1"""
    u = urlsplit(url.rstrip("/"))
    host = u.netloc.split("@")[-1]
    return urlunsplit((u.scheme or "rtsp", f"edge:{quote(KEY, safe='')}@{host}", f"{u.path}/{path}", "", ""))


def encode_args(encoder: str, bitrate: int, fps: int = 15) -> list[str]:
    if encoder == "libx264":
        return ["-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency", "-profile:v", "baseline",
                "-pix_fmt", "yuv420p", "-b:v", f"{bitrate}k", "-maxrate", f"{bitrate}k", "-bufsize", f"{bitrate * 2}k",
                "-g", str(fps * 2)]
    if encoder == "h264_nvenc":
        return ["-c:v", "h264_nvenc", "-preset", "p3", "-tune", "ll", "-profile:v", "baseline", "-bf", "0",
                "-b:v", f"{bitrate}k", "-g", str(fps * 2)]
    return ["-c:v", "copy"]


def ffmpeg_cmd(source: str | None, target: str, encoder: str, bitrate: int, size=(960, 540), fps=10) -> list[str]:
    base = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin"]
    if source is None:  # 示範模式：從標準輸入讀原始影格
        base = base[:-1] + ["-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{size[0]}x{size[1]}", "-r", str(fps), "-i", "-"]
        enc = encode_args("libx264" if encoder == "copy" else encoder, bitrate, fps)
    else:
        base += ["-rtsp_transport", "tcp", "-i", source]
        enc = encode_args(encoder, bitrate)
    # 瀏覽器 WebRTC 不支援攝影機常用的 AAC 音訊，因此不帶聲音
    return base + enc + ["-an", "-f", "rtsp", "-rtsp_transport", "tcp", target]


class LiveStream:
    def __init__(self, stream: dict, cfg: dict, demo_index: int | None):
        self.path = stream["path"]
        self.key = (stream["source"], cfg["publish_url"], cfg["encoder"], cfg["bitrate"])
        target = with_auth(cfg["publish_url"], self.path)
        src = None if demo_index is not None else stream["source"]
        self.cmd = ffmpeg_cmd(src, target, cfg["encoder"], cfg["bitrate"])
        self.demo_index = demo_index
        self.proc = None
        self.stopped = False
        self.started = 0.0

    def ensure(self):
        if self.proc and self.proc.poll() is None:
            return
        if time.time() - self.started < 5:
            return  # 避免失敗時快速重試
        if self.proc:
            log.warning("即時影片 %s 中斷（代碼 %s），重新推流", self.path, self.proc.returncode)
        self.started = time.time()
        stdin = subprocess.PIPE if self.demo_index is not None else subprocess.DEVNULL
        self.proc = subprocess.Popen(self.cmd, stdin=stdin)
        log.info("開始推流 %s", self.path)
        if self.demo_index is not None:
            threading.Thread(target=self._feed, daemon=True).start()

    def _feed(self):
        from demo import scene
        proc = self.proc
        while not self.stopped and proc.poll() is None:
            t0 = time.time()
            frame, _ = scene(self.demo_index, t0 + self.demo_index * 7)
            try:
                proc.stdin.write(frame.tobytes())
            except (BrokenPipeError, ValueError):
                break
            time.sleep(max(0, 0.1 - (time.time() - t0)))

    def stop(self):
        self.stopped = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        log.info("停止推流 %s", self.path)


def sync_live(streams: dict[str, LiveStream], cams: list[dict]):
    r = client.get("/api/edge/live")
    if r.status_code != 200:
        return
    cfg = r.json()
    want = {s["path"]: s for s in cfg.get("streams", [])} if cfg.get("publish_url") else {}
    order = {c["id"]: i for i, c in enumerate(cams)}
    for path in list(streams):
        if path not in want or streams[path].key != (want[path]["source"], cfg["publish_url"], cfg["encoder"], cfg["bitrate"]):
            streams.pop(path).stop()
    for path, s in want.items():
        if path not in streams:
            if not DEMO and not s["source"]:
                continue
            streams[path] = LiveStream(s, cfg, order.get(s["id"], 0) % 4 if DEMO else None)
        streams[path].ensure()


# ---------- 主迴圈 ----------
def apply_ai_settings(ai: dict):
    global CONF, INTERVAL, BLUR_FACES, MAX_W, CLASS_MAP
    CONF, INTERVAL = float(ai["conf"]), float(ai["interval"])
    BLUR_FACES, MAX_W = bool(ai["blur_faces"]), int(ai["max_width"])
    CLASS_MAP = {**BASE_CLASS_MAP, **(ai.get("class_map") or {})}


def main():
    if not KEY:
        raise SystemExit("請設定 EDGE_API_KEY")
    detector, model_sha = None, ""
    if not DEMO and MODEL_PATH:
        detector = Detector(MODEL_PATH)  # 伺服器有上傳模型時會被取代
    streams: dict[str, LiveStream] = {}
    demo_metrics = None
    if DEMO:
        from demo import DemoMetrics, scene
        demo_metrics = DemoMetrics()
        log.info("示範模式：使用模擬畫面與數據")
    readers: dict[int, Reader] = {}
    cams: list[dict] = []
    last_cfg = last_metrics = last_infer = last_live = 0.0
    warned_no_model = False
    while True:
        t0 = time.time()
        try:
            if t0 - last_cfg > 30:
                cfg = client.get("/api/edge/config").raise_for_status().json()
                cams = cfg["cameras"]
                apply_ai_settings(cfg["ai"])
                last_cfg = t0
                if not DEMO:
                    try:
                        detector, model_sha = sync_model(cfg["ai"], detector, model_sha)
                    except Exception as e:  # noqa: BLE001
                        log.warning("模型更新失敗：%s", e)
                    if detector is None and not warned_no_model:
                        warned_no_model = True
                        log.warning("尚無 AI 模型：只上傳畫面，且無法模糊人員頭部。請在儀表板「設定 › AI 模型」上傳模型。")
                if not DEMO:
                    want = {c["id"]: c["rtsp_url"] for c in cams if c["rtsp_url"]}
                    for cid in list(readers):
                        if cid not in want or readers[cid].url != want[cid]:
                            readers.pop(cid).stop = True
                    for cid, url in want.items():
                        if cid not in readers:
                            readers[cid] = Reader(url)
                            readers[cid].start()
            if t0 - last_infer >= INTERVAL:
                last_infer = t0
                for i, cam in enumerate(cams):
                    if DEMO:
                        frame, found = scene(i % 4, t0 + i * 7)
                    else:
                        rd = readers.get(cam["id"])
                        frame = rd.latest() if rd else None
                        if frame is None:
                            continue
                        # 關閉 AI 判識的鏡頭仍要偵測人員，才能在上傳前模糊頭部
                        found = detector(frame) if detector and (cam["ai_enabled"] or BLUR_FACES) else []
                    post_detection(cam, frame, found if cam["ai_enabled"] else [], found)
            # 即時影片請求與推論分開排程：推論間隔設得很長時，觀看者也不必久等
            if time.time() - last_live >= 2:
                last_live = time.time()
                sync_live(streams, cams)
            if t0 - last_metrics > 15:
                last_metrics = t0
                if demo_metrics:
                    post_metrics(demo_metrics.sample())
                elif METRICS_FILE and os.path.exists(METRICS_FILE):
                    age = time.time() - os.path.getmtime(METRICS_FILE)
                    if age > METRICS_MAX_AGE:
                        log.warning("%s 已 %.0f 秒沒有更新，暫停轉傳（請檢查閘道程式）", METRICS_FILE, age)
                    else:
                        with open(METRICS_FILE, encoding="utf-8") as f:
                            post_metrics(json.load(f))
        except httpx.HTTPError as e:
            log.warning("伺服器連線失敗：%s", e)
        except Exception:  # noqa: BLE001
            log.exception("處理失敗")
        time.sleep(0.5)


if __name__ == "__main__":
    main()
