"""風險規則引擎：把一次影像判識結果轉成風險事件。

物件格式（邊緣主機上傳）：
  {"cls": "person", "conf": 0.91, "box": [x, y, w, h], "helmet": true, "vest": false}
  box 為 0–1 正規化座標，x、y 為左上角。
可辨識類別：person、excavator、truck、mixer、forklift、crane_load、lift、rebar、formwork、fire、smoke。
"""
from dataclasses import dataclass

MACHINES = {"excavator": "怪手", "truck": "卡車", "mixer": "預拌車", "forklift": "堆高機"}

# 每種風險的標題、等級與標準處置措施（可依公司職安規範修改）
PLAYBOOK = {
    "no_helmet": ("m", "人員未戴安全帽", "推播該區領班現場糾正並廣播提醒；累計 3 次列入承包商考核。", "工區領班"),
    "under_load": ("h", "吊物下方有人員", "立即廣播淨空、塔吊暫停下放；信號手確認淨空後續吊，檢討吊運路線避開通道。", "工地主任"),
    "near_machine": ("h", "人員進入機具作業半徑", "機具停止作業並鳴笛警示；設置指揮人員與警戒線後再復工。", "機具操作手"),
    "zone": ("h", "人員進入禁區", "通知人員離開並查明原因；補強圍籬與警示標誌。", "職安人員"),
    "fire": ("h", "偵測到火焰或煙霧", "立即確認現場、啟動滅火器材；必要時疏散並通報 119。", "工地主任"),
    "wind": ("m", "風速超過塔吊停機值", "塔吊停止吊掛、收整輕質材料與帆布、檢查施工架繫牆。", "塔吊組"),
    "wind_forecast": ("m", "預報強風（陣風達停機值）", "提前收整吊掛作業與輕質材料、帆布；塔吊依現場風速計判斷停機，檢查施工架繫牆與防墜網。", "塔吊組"),
    "rain_forecast": ("m", "預報豪雨", "暫緩混凝土澆置與開挖；檢查排水、抽水機與擋土設施，覆蓋材料與開口，電氣設備防水。", "工地主任"),
    "camera_offline": ("l", "監視器離線", "檢查鏡頭電源與網路；離線期間由職安人員加強巡查該區。", "機電組"),
}


@dataclass
class Finding:
    kind: str
    level: str
    title: str
    detail: str
    fix: str
    owner: str


def finding(kind: str, detail: str, level: str | None = None, title: str | None = None) -> Finding:
    lv, t, fix, owner = PLAYBOOK[kind]
    return Finding(kind, level or lv, title or t, detail, fix, owner)


def _center(b):
    return b[0] + b[2] / 2, b[1] + b[3] / 2


def _inside(pt, box, pad=0.0):
    x, y = pt
    return box[0] - pad * box[2] <= x <= box[0] + box[2] * (1 + pad) and box[1] - pad * box[3] <= y <= box[1] + box[3] * (1 + pad)


def _overlap(a, b) -> float:
    """a 有多少比例的面積落在 b 裡面。"""
    w = min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])
    h = min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1])
    return max(0.0, w) * max(0.0, h) / (a[2] * a[3]) if a[2] > 0 and a[3] > 0 else 0.0


def _operator(persons: list[dict], mbox) -> dict | None:
    """機具框內、幾乎整個人都在機具輪廓中，且只看得到上半身（框高不到機具一半）的人，視為駕駛室內的操作手。
    每台機具最多排除一人。"""
    cands = [p for p in persons if _overlap(p["box"], mbox) >= 0.85 and p["box"][3] < mbox[3] * 0.5]
    return max(cands, key=lambda p: _overlap(p["box"], mbox)) if cands else None


def evaluate(objects: list[dict], zones: list[dict] | None = None) -> list[Finding]:
    out: list[Finding] = []
    persons = [o for o in objects if o.get("cls") == "person"]

    no_hat = [p for p in persons if p.get("helmet") is False]
    if no_hat:
        out.append(finding("no_helmet", f"{len(no_hat)} 人未戴安全帽"))

    loads = [o for o in objects if o.get("cls") == "crane_load"]
    for ld in loads:
        b = ld["box"]
        # 吊物投影危險區：左右各外擴 25%，吊物底部以下
        x0, x1, bottom = b[0] - b[2] * 0.25, b[0] + b[2] * 1.25, b[1] + b[3]
        under = [p for p in persons if x0 <= _center(p["box"])[0] <= x1 and p["box"][1] >= bottom]
        if under:
            out.append(finding("under_load", f"吊物下方 {len(under)} 人"))
            break

    # 畫面中有多台機具時，取風險最高的一台（怪手為高風險），避免被先偵測到的低風險機具蓋掉
    worst = None
    for m in (o for o in objects if o.get("cls") in MACHINES):
        near = [p for p in persons if _inside(_center(p["box"]), m["box"], pad=0.5)]
        op = _operator(near, m["box"])
        if op is not None:
            near.remove(op)  # 駕駛室內的操作手不算闖入作業半徑
        if near:
            cand = ("h" if m["cls"] == "excavator" else "m", len(near), MACHINES[m["cls"]])
            if worst is None or (cand[0] == "h", cand[1]) > (worst[0] == "h", worst[1]):
                worst = cand
    if worst:
        out.append(finding("near_machine", f"{worst[2]}周邊 {worst[1]} 人", level=worst[0]))

    for z in zones or []:
        inside = [p for p in persons if _inside(_center(p["box"]), z["box"])]
        if inside:
            out.append(finding("zone", f"{z.get('name', '禁區')}：{len(inside)} 人", level=z.get("level", "h"),
                               title=f"人員進入禁區（{z.get('name', '禁區')}）"))

    if any(o.get("cls") in ("fire", "smoke") and o.get("conf", 1) >= 0.5 for o in objects):
        out.append(finding("fire", "影像偵測到火焰或煙霧"))
    return out


def evaluate_metrics(data: dict, wind_limit: float) -> list[Finding]:
    out = []
    wind = (data.get("weather") or {}).get("wind")
    if isinstance(wind, (int, float)) and wind >= wind_limit:
        out.append(finding("wind", f"陣風 {wind:.1f} m/s（停機值 {wind_limit:g} m/s）"))
    return out


ACTIVITY_HINTS = [
    ("mixer", "混凝土澆置"),
    ("crane_load", "吊掛作業"),
    ("excavator", "土方開挖"),
    ("rebar", "鋼筋作業"),
    ("formwork", "模板作業"),
    ("lift", "高空作業"),
    ("truck", "材料進出"),
]


def guess_activity(objects: list[dict]) -> str:
    """邊緣主機沒有提供工序判讀時的簡易推估。"""
    classes = {o.get("cls") for o in objects}
    for cls, name in ACTIVITY_HINTS:
        if cls in classes:
            return name
    return "一般作業" if "person" in classes else "無人作業"
