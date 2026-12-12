"""Open-Meteo 天氣資料：工地座標的即時觀測（約每 15 分鐘更新）與未來 24 小時逐時預報。

- 免費版不需金鑰（限非商業使用、每日 1 萬次）；商業使用請向 Open-Meteo 購買 API 方案，
  在「系統設定 › 工地資料 › 天氣」填入金鑰，系統會改用 customer-api 網址。
- 預報風險：未來 3 小時陣風達塔吊停機值、或時雨量達設定值，各開一筆風險；條件解除後自動結案。
- 現場有塔吊風速計時，以風速計為準（風速計的強風風險由 IoT 數據觸發），Open-Meteo 為地面 10 公尺高的預估值。
"""
import asyncio
import logging
import re
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import update
from sqlalchemy.orm import Session

from . import settings
from .models import Event, Risk, Site, now
from .rules import Finding, finding

log = logging.getLogger("weather")
CACHE = "weather_cache"  # 存在 settings 表的內部區段
_kick = {"loop": None, "event": None}


def kick() -> None:
    """要求背景工作立即重抓（設定或座標變更時）。可從同步端點（執行緒）呼叫。"""
    loop, ev = _kick["loop"], _kick["event"]
    if loop and ev and not loop.is_closed():
        loop.call_soon_threadsafe(ev.set)


async def wait_kick(seconds: float) -> None:
    if _kick["event"] is None or _kick["loop"] is not asyncio.get_running_loop():
        _kick["loop"], _kick["event"] = asyncio.get_running_loop(), asyncio.Event()
    ev = _kick["event"]
    try:
        await asyncio.wait_for(ev.wait(), seconds)
    except asyncio.TimeoutError:
        pass
    ev.clear()


FORECAST_HOURS = 24
ALERT_HOURS = 3

# WMO 天氣代碼 → 中文
WMO = {
    0: "晴", 1: "晴時多雲", 2: "多雲", 3: "陰", 45: "霧", 48: "霧淞",
    51: "毛毛雨", 53: "毛毛雨", 55: "毛毛雨（強）", 56: "凍毛毛雨", 57: "凍毛毛雨",
    61: "小雨", 63: "中雨", 65: "大雨", 66: "凍雨", 67: "凍雨（強）",
    71: "小雪", 73: "中雪", 75: "大雪", 77: "霰",
    80: "短暫陣雨", 81: "陣雨", 82: "強陣雨", 85: "陣雪", 86: "強陣雪",
    95: "雷雨", 96: "雷雨伴有冰雹", 99: "強雷雨伴有冰雹",
}


def desc(code) -> str:
    return WMO.get(int(code), "—") if isinstance(code, (int, float)) else "—"


def _url(key: str, path: str = "forecast") -> str:
    return f"https://{'customer-' if key else ''}api.open-meteo.com/v1/{path}"


def parse(j: dict) -> dict:
    """把 Open-Meteo 回應整理成儀表板用的格式。"""
    c = j.get("current") or {}
    cur = {
        "time": c.get("time"), "temp": c.get("temperature_2m"), "feels": c.get("apparent_temperature"),
        "humidity": c.get("relative_humidity_2m"), "rain": c.get("precipitation"), "code": c.get("weather_code"),
        "desc": desc(c.get("weather_code")), "wind": c.get("wind_speed_10m"), "gust": c.get("wind_gusts_10m"),
        "dir": c.get("wind_direction_10m"),
    }
    h = j.get("hourly") or {}
    times = h.get("time") or []
    col = lambda k: (h.get(k) or [None] * len(times))  # noqa: E731
    hourly = [{"time": t, "temp": a, "pop": b, "rain": r, "code": cd, "desc": desc(cd), "gust": g}
              for t, a, b, r, cd, g in zip(times, col("temperature_2m"), col("precipitation_probability"),
                                           col("precipitation"), col("weather_code"), col("wind_gusts_10m"))]
    return {"current": cur, "hourly": hourly, "lat": j.get("latitude"), "lon": j.get("longitude"),
            "elevation": j.get("elevation"), "utc_offset": j.get("utc_offset_seconds") or 0}


def this_hour(data: dict) -> str:
    """工地當地時間的整點（Open-Meteo 的時間是工地時區；伺服器時區可能是 UTC，不能直接用 datetime.now()）。"""
    t = datetime.now(timezone.utc) + timedelta(seconds=data.get("utc_offset") or 0)
    return t.strftime("%Y-%m-%dT%H:00")


async def fetch(lat: float, lon: float, key: str = "") -> dict:
    params = {
        "latitude": lat, "longitude": lon, "timezone": "auto", "wind_speed_unit": "ms", "forecast_hours": FORECAST_HOURS,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,"
                   "wind_speed_10m,wind_gusts_10m,wind_direction_10m",
        "hourly": "temperature_2m,precipitation_probability,precipitation,weather_code,wind_gusts_10m",
    }
    if key:
        params["apikey"] = key
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(_url(key), params=params)
        if r.status_code != 200:
            reason = ""
            try:
                reason = r.json().get("reason", "")
            except ValueError:
                pass
            raise RuntimeError(f"Open-Meteo 回應 {r.status_code} {reason}".strip())
        return parse(r.json())


def _clean(v: str | None) -> str:
    return (v or "").split(" or ")[-1].strip()  # 地名資料庫偶有「臺灣省 or 台灣省」這類寫法


def _variants(q: str) -> list[str]:
    """台灣地名資料的寫法不一（臺/台、有無「區」「鄉」「鎮」），依序產生幾種寫法來查。"""
    q = q.replace("臺", "台").replace(" ", "")
    out = [q]
    m = re.match(r"^(.{2,3}?[市縣])(.{2,})$", q)
    if m:
        out.append(m.group(2))  # 去掉縣市：新北市板橋區 → 板橋區
    out += [x[:-1] for x in list(out) if len(x) > 2 and x[-1] in "區鄉鎮市"]  # 板橋區 → 板橋
    out += [x.replace("台", "臺") for x in list(out) if "台" in x]
    return list(dict.fromkeys(out))


async def geocode(q: str) -> list[dict]:
    """地名查詢：依序嘗試幾種寫法，查到台灣的結果就停止；有寫縣市時，該縣市的結果排最前面。"""
    m = re.match(r"^(.{2,3}?[市縣])", q.replace("臺", "台").strip())
    county = m.group(1) if m and len(q.strip()) > len(m.group(1)) else ""
    seen, res = set(), []
    async with httpx.AsyncClient(timeout=10) as c:
        for name in _variants(q)[:8]:
            r = await c.get("https://geocoding-api.open-meteo.com/v1/search",
                            params={"name": name, "count": 10, "language": "zh", "format": "json"})
            r.raise_for_status()
            for x in r.json().get("results") or []:
                if x.get("id") not in seen:
                    seen.add(x.get("id"))
                    res.append(x)
            if any(x.get("country_code") == "TW" for x in res):
                break
    out = []
    for x in res:
        tw = x.get("country_code") == "TW"
        parts = [_clean(x.get("admin2")), "台灣"] if tw else [_clean(x.get("admin1")), _clean(x.get("admin2")), _clean(x.get("country"))]
        out.append({"name": x.get("name", ""), "area": "、".join(dict.fromkeys(p for p in parts if p)),
                    "lat": x.get("latitude"), "lon": x.get("longitude"), "country_code": x.get("country_code", "")})
    zh = {"Taichung City": "台中市", "Taipei City": "台北市", "New Taipei City": "新北市", "Taoyuan City": "桃園市",
          "Tainan City": "台南市", "Kaohsiung City": "高雄市"}
    for x in out:
        for en, z in zh.items():
            x["area"] = x["area"].replace(en, z)
    out.sort(key=lambda x: (x["country_code"] != "TW", bool(county) and county not in x["area"].replace("臺", "台")))
    return out


def cached(db: Session) -> dict:
    return settings.get(db, CACHE)


def store(db: Session, data: dict | None, error: str = "") -> dict:
    patch = {"error": error, "checked_at": datetime.now().isoformat(timespec="seconds")}
    if data:
        patch.update(data, fetched_at=patch["checked_at"])
    return settings.put(db, CACHE, patch, internal=True)


def for_dashboard(db: Session, site: Site) -> dict | None:
    cfg = settings.get(db, "weather")
    if not cfg["enabled"] or site.lat is None or site.lon is None:
        return None
    c = cached(db)
    if not c.get("fetched_at"):
        return {"error": c.get("error") or "尚未取得天氣資料", "hourly": [], "current": None}
    age = (datetime.now() - datetime.fromisoformat(c["fetched_at"])).total_seconds()
    nowh = this_hour(c)
    return {"current": c.get("current"), "hourly": [h for h in c.get("hourly", []) if h["time"] >= nowh][:12],
            "fetched_at": c["fetched_at"], "stale": age > cfg["interval_min"] * 60 * 3 + 300,
            "error": c.get("error", ""), "source": "Open-Meteo"}


def evaluate(data: dict, wind_limit: float, rain_mm: float) -> list[Finding]:
    """未來 ALERT_HOURS 小時（含現在）的強風、豪雨預報。"""
    out = []
    nowh = this_hour(data)
    nxt = [h for h in data.get("hourly", []) if h["time"] >= nowh][:ALERT_HOURS]
    cur = data.get("current") or {}
    gusts = [(h["time"][11:16], h["gust"]) for h in nxt if isinstance(h.get("gust"), (int, float))]
    if isinstance(cur.get("gust"), (int, float)):
        gusts.insert(0, ("目前", cur["gust"]))
    over = [(t, g) for t, g in gusts if g >= wind_limit]
    if over:
        t, g = max(over, key=lambda x: x[1])
        when = "目前" if t == "目前" else f"{t} "
        out.append(finding("wind_forecast", f"Open-Meteo 預估{when}陣風 {g:.1f} m/s（停機值 {wind_limit:g} m/s，地面 10 m 高）"))
    rains = [(h["time"][11:16], h["rain"]) for h in nxt if isinstance(h.get("rain"), (int, float)) and h["rain"] >= rain_mm]
    if rains:
        t, r = max(rains, key=lambda x: x[1])
        out.append(finding("rain_forecast", f"Open-Meteo 預估 {t} 時雨量 {r:.1f} mm（警戒值 {rain_mm:g} mm/h）"))
    return out


def resolve_cleared(db: Session, active: set[str]) -> None:
    """預報條件解除：自動結案。"""
    for kind in ("wind_forecast", "rain_forecast"):
        if kind in active:
            continue
        n = db.execute(update(Risk).where(Risk.kind == kind, Risk.camera_id.is_(None), Risk.status == "open")
                       .values(status="resolved", resolved_at=now(), resolved_by="系統", note="預報條件已解除")).rowcount
        if n:
            db.add(Event(level="info", message=f"{'強風' if kind == 'wind_forecast' else '豪雨'}預報解除，風險自動結案"))


async def refresh(db: Session, apply_findings) -> dict:
    """抓取一次並評估預報風險。apply_findings 由 main 傳入（避免循環匯入）。"""
    cfg = settings.get(db, "weather")
    site = db.get(Site, 1)
    if not cfg["enabled"]:
        raise RuntimeError("天氣資料已停用")
    if site.lat is None or site.lon is None:
        raise RuntimeError("尚未設定工地座標")
    try:
        data = await fetch(site.lat, site.lon, cfg.get("api_key", ""))
    except Exception as e:  # noqa: BLE001
        msg = str(e) if isinstance(e, RuntimeError) else f"無法連線 Open-Meteo（{type(e).__name__}）"
        store(db, None, msg)
        db.commit()
        raise RuntimeError(msg) from e
    store(db, data)
    fs = evaluate(data, site.wind_limit, cfg["rain_alert_mm"]) if cfg["alerts"] else []
    await apply_findings(db, fs, None)
    resolve_cleared(db, {f.kind for f in fs})
    db.commit()
    return data

