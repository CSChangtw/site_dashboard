"""示範影像來源：沒有實體監視器時，產生會動的工地畫面與對應的判識結果，
讓整套系統（風險規則、推播、儀表板）可以端到端測試。"""
import math
import random
import time

import numpy as np
from PIL import Image, ImageDraw

W, H = 960, 540


def _worker(d: ImageDraw.ImageDraw, x, y, helmet=True, s=1.0):
    """x, y 為腳底中心（像素）。回傳正規化 box。"""
    h = 78 * s
    bw = 26 * s
    d.rectangle([x - bw / 2, y - h * 0.62, x + bw / 2, y - h * 0.22], fill=(255, 138, 31) if helmet else (47, 93, 138))
    d.rectangle([x - bw / 2 + 2, y - h * 0.22, x - 2, y], fill=(50, 50, 50))
    d.rectangle([x + 2, y - h * 0.22, x + bw / 2 - 2, y], fill=(50, 50, 50))
    d.ellipse([x - 11 * s, y - h * 0.86, x + 11 * s, y - h * 0.62], fill=(224, 180, 140))
    if helmet:
        d.pieslice([x - 14 * s, y - h * 0.93, x + 14 * s, y - h * 0.68], 180, 360, fill=(255, 255, 255))
    bx = [x - bw / 2 - 4, y - h * 0.95, bw + 8, h * 0.95]
    return {"cls": "person", "conf": round(random.uniform(0.82, 0.97), 2), "box": [bx[0] / W, bx[1] / H, bx[2] / W, bx[3] / H],
            "helmet": helmet}


def _box(cls, x, y, w, h, **kw):
    return {"cls": cls, "conf": round(random.uniform(0.8, 0.95), 2), "box": [x / W, y / H, w / W, h / H], **kw}


def _sky(d):
    for i in range(0, H, 6):
        t = i / H
        d.rectangle([0, i, W, i + 6], fill=(int(143 + 60 * t), int(169 + 42 * t), int(191 + 25 * t)))


def scene(kind: int, t: float):
    img = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(img)
    objs = []
    ph = lambda p, a=1.0: math.sin(t / p) * a  # noqa: E731
    if kind == 0:  # 樓板鋼筋綁紮
        _sky(d)
        d.rectangle([0, 220, W, H], fill=(154, 154, 148))
        for i in range(0, W + 200, 46):
            d.line([i, 220, i - 90, H], fill=(107, 75, 46), width=3)
        for j in range(240, H, 42):
            d.line([0, j, W, j], fill=(107, 75, 46), width=3)
        for x0, y0 in ((90, 410), (640, 380)):
            for k in range(6):
                d.rectangle([x0, y0 + k * 7, x0 + 160, y0 + k * 7 + 5], fill=(138, 82, 50) if k % 2 else (107, 61, 34))
            objs.append(_box("rebar", x0 - 6, y0 - 8, 172, 54, label="鋼筋"))
        for i, bx in enumerate((180, 280, 380, 480, 580)):
            objs.append(_worker(d, bx + ph(3 + i, 25), 330 + (i % 2) * 25))
        # 偶爾有人走進右側 5F 樓板開口禁區（0.82–0.98）
        wx = 700 + (ph(9, 1) + 1) * 110
        objs.append(_worker(d, wx, 360))
    elif kind == 1:  # 出入口卸貨
        _sky(d)
        d.rectangle([0, 90, 300, 300], fill=(185, 182, 173))
        for i in range(4):
            for j in range(2):
                d.rectangle([30 + i * 66, 120 + j * 75, 72 + i * 66, 156 + j * 75], fill=(90, 100, 112))
        d.rectangle([0, 300, W, H], fill=(123, 123, 118))
        for i in range(0, W, 48):
            d.rectangle([i, 285, i + 24, 300], fill=(255, 198, 26))
            d.rectangle([i + 24, 285, i + 48, 300], fill=(23, 24, 27))
        tx = 380 + ph(20, 60)
        d.rectangle([tx, 300, tx + 255, 405], fill=(217, 214, 207))
        d.rounded_rectangle([tx + 255, 330, tx + 337, 405], 8, fill=(47, 93, 138))
        d.ellipse([tx + 40, 395, tx + 80, 435], fill=(34, 34, 34))
        d.ellipse([tx + 270, 395, tx + 310, 435], fill=(34, 34, 34))
        objs.append(_box("truck", tx - 6, 292, 350, 148))
        no_hat = math.sin(t / 15) > 0.3
        objs.append(_worker(d, 220 + ph(4, 30), 380))
        objs.append(_worker(d, 300 + ph(5, 20), 395, helmet=not no_hat))
        objs.append(_worker(d, 840 + ph(6, 30), 390))
    elif kind == 2:  # 吊掛區
        _sky(d)
        d.rectangle([90, 30, 111, 410], fill=(255, 198, 26))
        d.rectangle([60, 45, 900, 60], fill=(255, 198, 26))
        lx = 480 + ph(12, 120)
        d.line([lx, 60, lx, 140], fill=(34, 34, 34), width=3)
        d.rectangle([lx - 60, 140, lx + 60, 190], fill=(160, 106, 58))
        objs.append(_box("crane_load", lx - 66, 134, 132, 62, label="模板"))
        d.rectangle([0, 410, W, H], fill=(141, 138, 128))
        d.rectangle([640, 180, W, 410], fill=(169, 166, 156))
        ex = 700
        d.rounded_rectangle([ex, 345, ex + 165, 378], 14, fill=(51, 51, 51))
        d.rectangle([ex + 15, 300, ex + 135, 348], fill=(255, 198, 26))
        d.rectangle([ex + 75, 272, ex + 129, 304], fill=(255, 198, 26))
        arm = ph(4, 30)
        d.line([ex + 15, 315, ex - 75, 255 + arm, ex - 105, 345], fill=(224, 168, 0), width=14)
        objs.append(_box("excavator", ex - 120, 240, 300, 145))
        objs.append(_worker(d, 180 + ph(7, 20), 470))
        objs.append(_worker(d, 420 + ph(6, 200), 480))  # 會走到吊物下方
        objs.append(_worker(d, 560 + ph(8, 40), 470))
    else:  # B1 機電
        d.rectangle([0, 0, W, H], fill=(59, 62, 68))
        d.rectangle([0, 105, W, 135], fill=(86, 89, 95))
        d.rectangle([0, 405, W, H], fill=(74, 77, 82))
        for x in (120, 360, 600, 840):
            d.rectangle([x, 135, x + 39, 405], fill=(109, 112, 118))
        d.line([0, 165, W, 165], fill=(181, 107, 44), width=7)
        d.line([0, 188, W, 188], fill=(181, 107, 44), width=7)
        lx = 560
        lh = 60 + ph(10, 30)
        d.rectangle([lx, 255 - lh, lx + 135, 279 - lh], fill=(255, 198, 26))
        d.line([lx + 15, 279 - lh, lx + 120, 360], fill=(85, 85, 85), width=7)
        d.line([lx + 120, 279 - lh, lx + 15, 360], fill=(85, 85, 85), width=7)
        d.rectangle([lx - 8, 360, lx + 143, 393], fill=(47, 93, 138))
        objs.append(_box("lift", lx - 12, 245 - lh, 160, 155 + lh))
        objs.append(_worker(d, 260 + ph(5, 40), 370))
        objs.append(_worker(d, 360 + ph(6, 30), 365))
        objs.append(_worker(d, 790 + ph(7, 20), 380))
    d.text((W - 190, H - 26), time.strftime("%Y-%m-%d %H:%M:%S"), fill=(255, 255, 255))
    frame = np.asarray(img)[:, :, ::-1].copy()  # RGB → BGR
    return frame, objs


class DemoMetrics:
    """模擬門禁、IoT、機具、材料數據。"""

    def __init__(self):
        self.wind = 7.0
        self.concrete = 60.0
        self.workers = 86

    def sample(self) -> dict:
        self.wind = min(13, max(2, self.wind + random.uniform(-0.8, 0.9)))
        self.concrete = min(180, self.concrete + random.uniform(0, 2.5))
        self.workers = max(70, min(95, self.workers + random.randint(-2, 2)))
        rnd = lambda v, a: max(0, min(100, round(v + random.uniform(-a, a))))  # noqa: E731
        return {
            "workers_gate": self.workers,
            "trades": {"鋼筋": 24, "模板": 21, "混凝土": 12, "水電": 11, "泥作": 8, "機具操作": 6, "管理/職安": 4},
            "equipment": [
                {"name": "塔吊 1", "util": rnd(88, 3), "status": "running"},
                {"name": "塔吊 2", "util": rnd(81, 3), "status": "running" if self.wind < 10 else "stopped"},
                {"name": "混凝土泵車", "util": rnd(74, 4), "status": "running"},
                {"name": "怪手", "util": rnd(62, 5), "status": "running"},
                {"name": "高空工作車", "util": rnd(55, 5), "status": "running"},
                {"name": "堆高機", "util": rnd(31, 5), "status": "idle"},
                {"name": "發電機", "util": 0, "status": "idle"},
            ],
            "materials": [
                {"name": "鋼筋 #5", "stock": 48, "unit": "t", "daily_use": 4},
                {"name": "鋼筋 #8", "stock": 9, "unit": "t", "daily_use": 3},
                {"name": "模板", "stock": 1800, "unit": "m²", "daily_use": 200},
                {"name": "磚", "stock": 21000, "unit": "塊", "daily_use": 3000},
                {"name": "電線管", "stock": 1500, "unit": "m", "daily_use": 300},
                {"name": "防水材", "stock": 40, "unit": "桶", "daily_use": 20},
            ],
            "concrete": {"done": round(self.concrete), "plan": 180},
            "weather": {"wind": round(self.wind, 1)},  # 示範：只有塔吊風速計；氣溫與天氣由 Open-Meteo 提供
        }
